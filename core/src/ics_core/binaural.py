"""Binaural rendering: what each seat hears, for headphone listening.

Each module's sound reaches a listener's two ears through the cabin. Per ear:

- Low frequencies (modal region): cabin pressure at the two ear positions. Below ~250 Hz
  the head is small compared with the wavelength, so it barely changes the sound.
- Direct sound and early reflections: every image source [AllenBerkley1979] arrives from
  its own direction and is filtered by a head model for that direction:
    * spherical-head shadow and interaural time delay [BrownDuda1998], [Woodworth1938];
    * pinna echoes for elevation cues (height speakers) [BrownDuda1998].
- Late reverberation: the diffuse tail, decorrelated between the ears.

The head model is diffuse-field equalized [Moller1992] so that the model itself adds no
overall colouration on headphones: tone changes come from the car, not from the model.
It is a structural model, not a measured HRTF set; front/back and elevation cues are
weaker than with an individual HRTF. A measured set (e.g. SOFA) can replace HeadModel later.

Reference keys point to docs/references.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .cabin import SPEED_OF_SOUND_M_S, CabinModel
from .measure import FS, module_chain
from .registry import InstalledModule
from .vehicle import Vec3, VehicleProfile

HEAD_RADIUS_M = 0.0875

# Pinna echo parameters from [BrownDuda1998]: reflection coefficient, and delay
# tau = A cos(azimuth/2) sin(D (90 deg - elevation)) + B, in samples at 44.1 kHz.
_PINNA = ((0.5, 1.0, 2.0, 1.0), (-1.0, 5.0, 4.0, 0.5), (0.5, 5.0, 7.0, 0.5),
          (-0.25, 5.0, 11.0, 0.5), (0.25, 5.0, 13.0, 0.5))


def minimum_phase(magnitude: np.ndarray) -> np.ndarray:
    """Minimum-phase spectrum with the given magnitude on an rfft grid (homomorphic method)."""
    n = 2 * (len(magnitude) - 1)
    cep = np.fft.irfft(np.log(np.maximum(magnitude, 1e-8)), n)
    fold = np.zeros(n)
    fold[0] = cep[0]
    fold[1: n // 2] = 2 * cep[1: n // 2]
    fold[n // 2] = cep[n // 2]
    return np.exp(np.fft.rfft(fold))


def _sphere(n: int) -> np.ndarray:
    """n nearly uniform unit vectors (Fibonacci sphere)."""
    i = np.arange(n) + 0.5
    z = 1 - 2 * i / n
    phi = math.pi * (1 + 5 ** 0.5) * i
    r = np.sqrt(1 - z ** 2)
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], axis=1)


@dataclass
class HeadModel:
    """Structural head model. yaw_deg: head rotation (0 = facing forward, + = towards the right)."""

    radius_m: float = HEAD_RADIUS_M
    yaw_deg: float = 0.0
    pinna: bool = True
    diffuse_field_eq: bool = True

    def __post_init__(self) -> None:
        self._df_cache: dict[int, np.ndarray] = {}

    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Unit vectors: forward, right, up (vehicle frame: x forward, y right, z up)."""
        psi = math.radians(self.yaw_deg)
        forward = np.array([math.cos(psi), math.sin(psi), 0.0])
        right = np.array([-math.sin(psi), math.cos(psi), 0.0])
        return forward, right, np.array([0.0, 0.0, 1.0])

    def ear_positions(self, head: Vec3) -> tuple[np.ndarray, np.ndarray]:
        _, right, _ = self.axes()
        h = np.asarray(head, dtype=float)
        return h - self.radius_m * right, h + self.radius_m * right

    def _raw(self, dirs: np.ndarray, freqs: np.ndarray) -> np.ndarray:
        """(K, 2, F) response for unit direction vectors (head centre -> source), without DF EQ."""
        forward, right, up = self.axes()
        a, c = self.radius_m, SPEED_OF_SOUND_M_S
        w = 2 * np.pi * freqs
        w0 = c / a
        lateral, front, vert = dirs @ right, dirs @ forward, dirs @ up
        azimuth = np.degrees(np.arctan2(lateral, front))
        elevation = np.degrees(np.arcsin(np.clip(vert, -1, 1)))
        out = np.empty((len(dirs), 2, len(freqs)), dtype=complex)
        for e, sign in enumerate((-1.0, 1.0)):                     # left ear, right ear
            # Angle between the source and this ear's axis.
            theta = np.arccos(np.clip(sign * lateral, -1, 1))
            alpha = (1 + 0.1 / 2) + (1 - 0.1 / 2) * np.cos(theta / math.radians(150) * math.pi)
            shadow = (1 + 1j * alpha[:, None] * w[None, :] / (2 * w0)) / (1 + 1j * w[None, :] / (2 * w0))
            # Woodworth: delay relative to the head centre.
            tau = np.where(theta < math.pi / 2, -a / c * np.cos(theta), a / c * (theta - math.pi / 2))
            h = shadow * np.exp(-1j * w[None, :] * tau[:, None])
            if self.pinna:
                az = sign * azimuth                                   # mirror for the left ear
                p = np.ones((len(dirs), len(freqs)), dtype=complex)
                for rho, A, B, D in _PINNA:
                    t = (A * np.cos(np.radians(az) / 2) * np.sin(np.radians(D * (90 - elevation))) + B) / 44100
                    p += rho * np.exp(-1j * w[None, :] * np.maximum(t, 0)[:, None])
                h = h * p
            out[:, e] = h
        return out

    def response(self, dirs: np.ndarray, freqs: np.ndarray) -> np.ndarray:
        h = self._raw(dirs, freqs)
        if self.diffuse_field_eq:
            h = h * self.diffuse_field_inverse(freqs)[None, None, :]
        return h

    def diffuse_field_inverse(self, freqs: np.ndarray) -> np.ndarray:
        """Minimum-phase inverse of the power average over all directions and both ears."""
        key = len(freqs)
        if key not in self._df_cache:
            h = self._raw(_sphere(256), freqs)
            df = np.sqrt(np.mean(np.abs(h) ** 2, axis=(0, 1)))
            self._df_cache[key] = minimum_phase(1 / df)
        return self._df_cache[key]


def binaural_transfer(cabin: CabinModel, src: Vec3, head: Vec3, model: HeadModel) -> np.ndarray:
    """(2, F) transfer function on the cabin's rfft grid from a point source to the two ears."""
    c = SPEED_OF_SOUND_M_S
    s, hc = np.asarray(src, dtype=float), np.asarray(head, dtype=float)
    ears = model.ear_positions(head)

    pos, counts = cabin._images(s)
    vec = pos - hc
    r = np.maximum(np.linalg.norm(vec, axis=1), 0.05)
    dirs = vec / r[:, None]
    excess = r - r.min()
    amp = np.exp(counts @ cabin._log_beta - 0.5 * np.outer(excess, cabin._object_m)) / r[:, None]
    step = np.exp(-1j * cabin._omega[1] * r / c)
    phasor = np.empty(amp.shape, dtype=complex)
    phasor[:, 0] = 1.0
    phasor[:, 1:] = step[:, None]
    np.cumprod(phasor, axis=1, out=phasor)
    hrtf = model.response(dirs, cabin.freqs)                              # (K, 2, F)
    early = np.einsum("kf,kef->ef", amp * phasor, hrtf)

    out = np.empty((2, len(cabin.freqs)), dtype=complex)
    t0 = float(np.max(r)) / c
    for e, ear in enumerate(ears):
        hf = early[e] + cabin._tail(s, ear, t0)
        out[e] = cabin._w_lf * cabin._modal(s, ear) + (1 - cabin._w_lf) * hf
    return out


def seat_irs(
    vehicle: VehicleProfile,
    modules: list[InstalledModule],
    seat: str,
    *,
    cabin: CabinModel | None = None,
    head: HeadModel | None = None,
    n_taps: int = 8192,
    seed: int = 0,
    positions: dict[str, Vec3] | None = None,
) -> dict[str, np.ndarray]:
    """Binaural impulse responses (2, n_taps) per slot: module response x cabin x head.

    positions overrides where a slot's module physically is (used for free slots).
    """
    cabin = cabin or CabinModel(vehicle, fs=FS, seed=seed)
    head = head or HeadModel()
    positions = positions or {}
    centre = vehicle.seats[seat].ear
    fade = np.ones(n_taps)
    k = n_taps // 6
    fade[-k:] = 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, k))
    irs = {}
    for m in modules:
        src = positions.get(m.slot) or vehicle.slots[m.slot].pos
        h = binaural_transfer(cabin, src, centre, head) * module_chain(m.descriptor, m.slot, cabin.freqs, seed, cabin.fs)[None, :]
        ir = np.fft.irfft(h, cabin.n_fft)[:, :n_taps] * fade
        irs[m.slot] = ir.astype(np.float32)
    return irs
