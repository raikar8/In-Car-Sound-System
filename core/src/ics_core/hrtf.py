"""Measured heads: HRTF sets in the SOFA format (AES69), as a drop-in for binaural.HeadModel.

A head-related transfer function (HRTF) is what a head, its outer ears and torso do to sound
arriving from one direction, measured in both ear canals. A measured set carries the cues the
structural model in binaural.py only approximates: the pinna notches that tell front from back
and up from down, and the exact interaural time and level differences [Algazi2001].

SOFA "SimpleFreeFieldHRIR" files store, for each measured direction, a pair of impulse responses
[AES69]. This module:

- reads one with h5py (SOFA is netCDF-4, which is HDF5);
- maps a direction in the car to the set's frame (SOFA: x forward, y LEFT, z up; azimuth
  counter-clockwise from the front, so +90 deg is the left ear) and picks the nearest measured
  direction. With a dense set (SADIE II KEMAR: 8 802 directions, a few degrees apart) the
  error of nearest-neighbour lookup, 2.4 deg on average and at most 7.5 deg between the elevation
  rings near ear height, is of the order of the localisation blur of real listeners (about 3.6 deg
  ahead, about 10 deg to the side, more in elevation) [Blauert1997];
- references every response to the head centre: the common propagation delay of the measurement
  (loudspeaker distance and system latency) is removed using the frontal direction, where both
  ears are as far from the source as the head centre. Interaural differences are kept;
- diffuse-field equalizes the set [Moller1992]: divides by the power average over uniformly spread
  directions, so the head adds no overall colour on headphones, exactly like the structural model.

The default set is SADIE II KEMAR (University of York, 2018, Apache-2.0) [Armstrong2018], downloaded
to out/hrtf/ and not committed.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .binaural import HEAD_RADIUS_M, _sphere, minimum_phase
from .vehicle import Vec3

_SHARED: dict[str, dict] = {}
DEFAULT_SOFA = Path(__file__).resolve().parents[3] / "out" / "hrtf" / "sadie2_kemar_48k.sofa"


@dataclass
class SofaSet:
    """The raw contents of a SimpleFreeFieldHRIR file."""

    path: Path
    title: str
    fs: float
    dirs: np.ndarray            # (M, 3) unit vectors in the SOFA frame: x front, y left, z up
    ir: np.ndarray              # (M, 2, N) left, right
    license: str = ""

    @staticmethod
    def load(path: str | Path) -> SofaSet:
        import h5py

        path = Path(path)
        with h5py.File(path, "r") as f:
            conv = _attr(f, "SOFAConventions")
            if conv not in ("SimpleFreeFieldHRIR", "FreeFieldHRIR", "SimpleFreeFieldSOS"):
                raise ValueError(f"{path.name}: SOFA convention {conv!r} is not a free-field HRIR set")
            if conv == "SimpleFreeFieldSOS":
                raise ValueError(f"{path.name}: SOS-form SOFA files are not supported; use an FIR set")
            pos = np.asarray(f["SourcePosition"][:], dtype=float)
            kind = _attr(f["SourcePosition"], "Type") or "spherical"
            ir = np.asarray(f["Data.IR"][:], dtype=float)
            fs = float(np.asarray(f["Data.SamplingRate"][:]).ravel()[0])
            delay = np.asarray(f["Data.Delay"][:], dtype=float) if "Data.Delay" in f else np.zeros((1, 2))
            rec = np.asarray(f["ReceiverPosition"][:], dtype=float).reshape(2, -1)[:, :3] if "ReceiverPosition" in f else None
            title, lic = _attr(f, "Title"), _attr(f, "License")
        if ir.ndim != 3 or ir.shape[1] != 2:
            raise ValueError(f"{path.name}: expected Data.IR of shape (M, 2, N), got {ir.shape}")
        if rec is not None and rec[0, 1] < rec[1, 1]:          # receiver 0 must be the left ear (+y)
            ir = ir[:, ::-1]
            delay = delay[..., ::-1]
        if np.any(delay):                                      # integer delays per measurement/ear
            n_extra = int(np.ceil(delay.max()))
            out = np.zeros((ir.shape[0], 2, ir.shape[2] + n_extra))
            d = np.broadcast_to(np.round(delay).astype(int).reshape(-1, 2), (ir.shape[0], 2))
            for m in range(ir.shape[0]):
                for e in range(2):
                    out[m, e, d[m, e]: d[m, e] + ir.shape[2]] = ir[m, e]
            ir = out
        if kind.lower().startswith("cart"):
            dirs = pos / np.linalg.norm(pos, axis=1, keepdims=True)
        else:
            az, el = np.radians(pos[:, 0]), np.radians(pos[:, 1])
            dirs = np.stack([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)], axis=1)
        return SofaSet(path, title or path.stem, fs, dirs, ir, lic)


def _attr(obj, name: str) -> str:
    v = obj.attrs.get(name)
    if v is None:
        return ""
    if isinstance(v, np.ndarray):
        v = v.ravel()[0] if v.size else ""
    return v.decode("utf-8", "replace") if isinstance(v, bytes | np.bytes_) else str(v)


@dataclass
class SofaHead:
    """A measured HRTF set with the HeadModel interface (response, ear_positions, yaw_deg)."""

    path: str | Path = DEFAULT_SOFA
    yaw_deg: float = 0.0
    radius_m: float = HEAD_RADIUS_M          # ear positions for the low-frequency (modal) part
    diffuse_field_eq: bool = True
    pinna: bool = True                       # measured pinna: always present (kept for the cache key)
    _set: SofaSet = field(init=False, repr=False)

    def __post_init__(self) -> None:
        # Loaded once per file and shared: turning the head (dataclasses.replace) is then free.
        shared = _SHARED.get(str(Path(self.path).resolve()))
        if shared is None:
            sofa = SofaSet.load(self.path)
            if abs(sofa.fs - 48000) > 1:
                sofa = _resample(sofa, 48000)
            shared = _SHARED[str(Path(self.path).resolve())] = {
                "set": sofa, "t0": _frontal_delay(sofa), "spec": {},
                "digest": hashlib.sha1(Path(self.path).read_bytes()).hexdigest()[:12]}
        self._set, self._t0, self._spec_cache = shared["set"], shared["t0"], shared["spec"]
        self.digest = shared["digest"]
        self._df_cache: dict[tuple, np.ndarray] = {}

    # -- identity --
    @property
    def name(self) -> str:
        return self._set.title

    @property
    def n_directions(self) -> int:
        return len(self._set.dirs)

    @property
    def key(self) -> tuple:
        return ("sofa", self.digest, round(self.yaw_deg, 3), self.diffuse_field_eq)

    # -- HeadModel interface --
    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        psi = math.radians(self.yaw_deg)
        forward = np.array([math.cos(psi), math.sin(psi), 0.0])
        right = np.array([-math.sin(psi), math.cos(psi), 0.0])
        return forward, right, np.array([0.0, 0.0, 1.0])

    def ear_positions(self, head: Vec3) -> tuple[np.ndarray, np.ndarray]:
        _, right, _ = self.axes()
        h = np.asarray(head, dtype=float)
        return h - self.radius_m * right, h + self.radius_m * right

    def nearest(self, dirs: np.ndarray) -> np.ndarray:
        """Index of the nearest measured direction for car-frame unit vectors (head centre -> source)."""
        forward, right, up = self.axes()
        local = np.stack([dirs @ forward, -(dirs @ right), dirs @ up], axis=1)     # SOFA frame: y = left
        out = np.empty(len(local), dtype=int)
        for i in range(0, len(local), 2048):                                      # bounded memory
            out[i:i + 2048] = np.argmax(local[i:i + 2048] @ self._set.dirs.T, axis=1)
        return out

    def _raw_spectra(self, idx: list[int] | np.ndarray, freqs: np.ndarray) -> np.ndarray:
        """(len(idx), 2, F) HRTFs referenced to the head centre (no caching)."""
        ir = self._set.ir[np.asarray(idx, dtype=int)]
        uniform = len(freqs) > 1 and freqs[0] == 0 and np.allclose(np.diff(freqs), freqs[1])
        n = int(round(48000 / freqs[1])) if uniform else 0
        if uniform and n >= ir.shape[-1] and len(freqs) == n // 2 + 1:
            h = np.fft.rfft(ir, n, axis=-1)
        else:                                                   # arbitrary grid: direct DFT
            t = np.arange(ir.shape[-1]) / 48000
            h = ir @ np.exp(-2j * np.pi * np.outer(t, freqs))
        return h * np.exp(2j * np.pi * freqs * self._t0)[None, None, :]

    def _spectra(self, idx: np.ndarray, freqs: np.ndarray) -> np.ndarray:
        """As _raw_spectra, cached per measured direction (a car uses a few hundred of them)."""
        key = (len(freqs), float(freqs[1] - freqs[0]) if len(freqs) > 1 else 0.0, float(freqs[0]))
        cache = self._spec_cache.setdefault(key, {})
        missing = [int(i) for i in np.unique(idx) if int(i) not in cache]
        if missing:
            h = self._raw_spectra(missing, freqs)
            for k, i in enumerate(missing):
                cache[i] = h[k].astype(np.complex64)
        return np.stack([cache[int(i)] for i in idx]).astype(complex)

    def response(self, dirs: np.ndarray, freqs: np.ndarray) -> np.ndarray:
        h = self._spectra(self.nearest(np.asarray(dirs, dtype=float)), freqs)
        if self.diffuse_field_eq:
            h = h * self.diffuse_field_inverse(freqs)[None, None, :]
        return h

    def diffuse_field_inverse(self, freqs: np.ndarray) -> np.ndarray:
        """Minimum-phase inverse of the power average over uniformly spread directions and both ears."""
        self._df_cache = _SHARED[str(Path(self.path).resolve())].setdefault("df", {})
        key = (len(freqs), float(freqs[-1]), self.yaw_deg)
        if key not in self._df_cache:
            near = self.nearest(_sphere(2048))
            idx = np.unique(near)
            # weight each measured direction by how many uniform directions it represents
            counts = np.bincount(near, minlength=self.n_directions)[idx].astype(float)
            power = np.zeros(len(freqs))
            for i in range(0, len(idx), 256):                   # bounded memory
                h = self._raw_spectra(idx[i:i + 256], freqs)
                power += counts[i:i + 256] @ np.mean(np.abs(h) ** 2, axis=1)
            df = np.sqrt(power / counts.sum())
            # Below ~150 Hz a 256-tap HRIR says little; hold the inverse flat there.
            lo = freqs < 150
            if lo.any() and (~lo).any():
                df[lo] = df[np.argmax(~lo)]
            if len(freqs) > 2 and freqs[0] == 0 and np.allclose(np.diff(freqs), freqs[1]):
                self._df_cache[key] = minimum_phase(1 / df)
            else:
                self._df_cache[key] = 1 / df
        return self._df_cache[key]


def _frontal_delay(s: SofaSet) -> float:
    """Arrival time (s) at the head centre: the frontal response's mean group delay, 300 Hz-1.5 kHz."""
    i = int(np.argmax(s.dirs @ np.array([1.0, 0.0, 0.0])))
    n = 8192
    f = np.fft.rfftfreq(n, 1 / 48000)
    h = np.fft.rfft(s.ir[i], n, axis=-1).sum(axis=0)
    band = (f >= 300) & (f <= 1500)
    phase = np.unwrap(np.angle(h))[band]
    slope = np.polyfit(2 * np.pi * f[band], phase, 1)[0]
    return float(-slope)


def _resample(s: SofaSet, fs: int) -> SofaSet:
    from scipy.signal import resample_poly

    g = math.gcd(int(round(s.fs)), fs)
    ir = resample_poly(s.ir, fs // g, int(round(s.fs)) // g, axis=-1)
    return SofaSet(s.path, s.title, float(fs), s.dirs, ir, s.license)


def write_sofa(path: str | Path, dirs_sofa: np.ndarray, ir: np.ndarray, fs: float = 48000, title: str = "synthetic") -> None:
    """Write a minimal SimpleFreeFieldHRIR file (used by the tests to check the reader)."""
    import h5py

    az = np.degrees(np.arctan2(dirs_sofa[:, 1], dirs_sofa[:, 0])) % 360
    el = np.degrees(np.arcsin(np.clip(dirs_sofa[:, 2], -1, 1)))
    with h5py.File(path, "w") as f:
        f.attrs["Conventions"] = np.bytes_("SOFA")
        f.attrs["SOFAConventions"] = np.bytes_("SimpleFreeFieldHRIR")
        f.attrs["SOFAConventionsVersion"] = np.bytes_("1.0")
        f.attrs["DataType"] = np.bytes_("FIR")
        f.attrs["Title"] = np.bytes_(title)
        sp = f.create_dataset("SourcePosition", data=np.stack([az, el, np.full(len(az), 1.2)], axis=1))
        sp.attrs["Type"] = np.bytes_("spherical")
        sp.attrs["Units"] = np.bytes_("degree, degree, metre")
        f.create_dataset("ReceiverPosition", data=np.array([[[0], [0.09], [0]], [[0], [-0.09], [0]]], dtype=float))
        f.create_dataset("Data.IR", data=ir)
        f.create_dataset("Data.SamplingRate", data=np.array([fs]))
        f.create_dataset("Data.Delay", data=np.zeros((1, 2)))
