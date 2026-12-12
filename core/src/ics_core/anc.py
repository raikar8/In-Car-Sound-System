"""Active road-noise cancellation (RNC): accelerometers on the suspension, anti-noise from the woofers.

Road noise below ~300 Hz is structure-borne: the tyre is excited by the road surface, the force
goes through the suspension into the body, and the body panels (floor, wheel arches, firewall)
radiate it into the cabin. Passive treatment (mass, damping) is heavy at these frequencies, so
production cars cancel it actively [Elliott2001], [Kuo1996], [Sutton1994], [Oh2002]:

    accelerometers at the suspension mounts ──► control filters W ──► woofers / subwoofer
          (reference x: what is coming)                                  (anti-noise y)
    headliner microphones (error e) ──► adapt W to make e small (filtered-x LMS)

Feedforward works because the vibration reaches the accelerometers a few milliseconds before the
sound reaches the heads: bending waves need time to cross the body, and the sound then crosses
the cabin. If the controller (converters, filters, the anti-noise's own trip from the speaker)
is faster than that lead, it can cancel broadband random noise, not only tones.

What this module simulates, and why each piece is there:

- Sources. Each wheel carries K independent force processes (vertical, fore-aft, lateral, a
  rotation), each with its own spectrum; the vertical one carries the tyre cavity resonance
  (~215 Hz, the air ring inside the tyre), a classic RNC target. 4 wheels x K = U processes.
- References: one triaxial accelerometer per wheel (R = 12), each axis a mix of its wheel's
  processes, a little crosstalk from the others, and sensor noise. Three axes cannot see K = 4
  processes completely: the references are only partly coherent with the noise in the cabin, as
  in a real car. The multiple coherence gamma^2 between references and noise sets the best
  possible reduction, NR_max = -10 log10(1 - gamma^2) [Bendat2010], whatever the controller does.
- Primary path: each wheel drives 2 radiating panels through a structural delay (4-5 ms) and a
  few body resonances; each panel radiates into the cabin model (modal below ~250 Hz).
- Secondary path: the speakers that reach low frequencies (door woofers, rear decks, subwoofer),
  with their driver model, protective high-pass, converter and processing latency, and the
  decimation filters of a controller running at FS_ANC = 2 kHz.
- Error microphones: one in the headliner above each seat. The ears are 40 cm lower; at 100 Hz
  that is an eighth of a wavelength, at 300 Hz a third, so cancellation at the microphones only
  partly reaches the ears (the "zone of quiet" [Elliott2001]). Both are reported.
- Disturbance not seen by any accelerometer (airborne tyre noise, wind) is added at every
  microphone and ear: it is in the error signal, it is never cancelled.

The controller is block filtered-x LMS: W[l, r, :] (TAPS taps) from reference r to speaker l is
updated with the reference filtered by the *model* of the secondary path, S_hat. FxLMS converges
when every eigenvalue of S_hat^H S has a positive real part, for uniform phase errors: |error| <
90 deg [Morgan1980], [Elliott2001]; `stability` checks that from the frequency responses and
`simulate` shows it in time. The non-causal Wiener solution and the coherence bound are computed
from the same model, so the adaptive result can be judged against what is possible.

Levels: the structure-borne part at the ears is calibrated per third octave to roadnoise.py's
"road" source (speed, cabin class), so the reduction applies to the noise the app plays.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.signal import butter, oaconvolve, sosfreqz, welch

from .cabin import CabinModel
from .measure import mic_positions, module_chain
from .roadnoise import BANDS, spectrum

FS_ANC = 2000                    # controller rate: the band of interest is < 400 Hz
N_GRID = 1024                    # frequency grid at FS_ANC: 1.95 Hz bins, 0.5 s impulse responses
CAB_NFFT = 48000 // FS_ANC * N_GRID
TAPS = 128                       # control filters: 64 ms
SEC_TAPS = 256                   # secondary-path model: 128 ms
TRUE_SEC_TAPS = 512              # true secondary path in the simulation: 256 ms
BLOCK = 16                       # block LMS: 8 ms per update
STEP = 6.0                       # step re the trace bound (see simulate)
SETTLE = 0.25                    # the step falls to this fraction once converged
LATENCY_S = 0.0015               # converters + processing (both directions)
AA_HZ = 700.0                    # decimation / interpolation filters of the 2 kHz controller
STRUCT_DELAY_S = 0.004           # suspension mount -> radiating panels (bending waves)
K_PER_WHEEL = 4
SENSOR_SNR_DB = 35.0             # accelerometer noise below the signal (40-250 Hz)
LF_SPEAKER_HZ = 60.0             # secondary sources: speakers that reach this low
REPORT_BAND = (40.0, 200.0)
CONTROL_BAND = (20.0, 450.0)     # where the controller adapts
P_REF = 2e-5


def _resonance(f: np.ndarray, fc: float, q: float, gain: float) -> np.ndarray:
    s = 1j * f / fc
    return 1 + gain * (s / q) / (1 + s / q + s ** 2)


def _process_spectra(f: np.ndarray) -> np.ndarray:
    """(K, F) amplitude shape of each force process: vertical (with the tyre cavity peak), fore-aft,
    lateral, rotation (more high-frequency)."""
    s = 1j * f
    vert = 1 / (1 + s / 120.0) ** 2 * _resonance(f, 215.0, 8.0, 3.0)
    fore = (s / 30.0) / (1 + s / 30.0) / (1 + s / 150.0)
    lat = 0.8 * (s / 50.0) / (1 + s / 50.0) / (1 + s / 200.0)
    rot = 0.5 * (s / 100.0) / (1 + s / 100.0) / (1 + s / 400.0)
    return np.array([vert, fore, lat, rot])


def _bands(f: np.ndarray, psd: np.ndarray, bands: np.ndarray = BANDS) -> np.ndarray:
    """Third-octave band power from a one-sided PSD on grid f (per bin)."""
    out = np.full(len(bands), np.nan)
    for i, fc in enumerate(bands):
        m = (f >= fc / 2 ** (1 / 6)) & (f < fc * 2 ** (1 / 6))
        if m.any():
            out[i] = float(np.sum(psd[..., m], axis=-1).mean()) if psd.ndim > 1 else float(np.sum(psd[m]))
    return out


def _band_curve(f: np.ndarray, bands: np.ndarray, vals: np.ndarray) -> np.ndarray:
    ok = np.isfinite(vals)
    return np.interp(np.log2(np.maximum(f, bands[0])), np.log2(bands[ok]), vals[ok])


def _min_phase(mag: np.ndarray) -> np.ndarray:
    """Minimum-phase response with the given magnitude on the N_GRID grid (homomorphic method): a
    causal filter, so shaping every source with it keeps what arrives first, first."""
    c = np.fft.irfft(np.log(np.maximum(mag, 1e-5)), N_GRID)
    fold = np.zeros(N_GRID)
    fold[0], fold[N_GRID // 2] = c[0], c[N_GRID // 2]
    fold[1:N_GRID // 2] = 2 * c[1:N_GRID // 2]
    return np.exp(np.fft.rfft(fold))


def _ir(H: np.ndarray, n: int) -> np.ndarray:
    """Impulse responses (..., n) at FS_ANC from responses on the N_GRID frequency grid."""
    h = np.fft.irfft(H, N_GRID, axis=-1)[..., :n]
    t = n // 8
    h[..., -t:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, t))
    return h


@dataclass
class Rig:
    """Everything the simulation needs, as frequency responses on the FS_ANC grid."""

    freqs: np.ndarray
    seats: list[str]
    speakers: list[str]
    A: np.ndarray                 # (F, R, U) process -> accelerometer
    P_err: np.ndarray             # (F, M, U) process -> error microphone
    P_ear: np.ndarray             # (F, E, U) process -> ear
    S_err: np.ndarray             # (F, M, L) speaker drive -> error microphone
    S_ear: np.ndarray             # (F, E, L)
    S_model: np.ndarray           # (F, M, L) the secondary path as measured (another occupancy)
    sensor_psd: float             # accelerometer noise, per bin
    other_err: np.ndarray         # (F,) PSD of noise no accelerometer sees, per microphone
    ears: list[tuple[str, int]]   # (seat, 0 left / 1 right) per ear row
    lead_ms: dict[str, float] = field(default_factory=dict)


def build(hub, *, speed_kmh: float = 100.0, cabin: str = "typical", seed: int = 0,
          model_occupants: list[str] | None = None) -> Rig:
    """The rig for an install: geometry from the vehicle, speakers from the modules."""
    st = hub.state
    v = st.vehicle
    rng = np.random.default_rng(1000 + seed)
    true_cab = CabinModel(v, occupants=list(v.seats), fs=48000, n_fft=CAB_NFFT, seed=hub.seed)
    f = true_cab.freqs[: N_GRID // 2 + 1]
    nf = len(f)
    lo, hi = true_cab.lo, true_cab.hi
    seats = list(v.seats)
    err_pos = [(v.seats[s].ear[0] + 0.05, v.seats[s].ear[1], hi[2] - 0.04) for s in seats]
    ear_mics = [m for m in mic_positions(v) if m.index in (0, 1)]
    ears = [(m.seat, m.index) for m in ear_mics]
    ear_pos = [m.pos for m in ear_mics]

    # Wheels: front arches near the footwells, rear arches beside the rear seat; 2 panels each.
    xf, xr = hi[0] - 0.15, v.seats[seats[-1]].ear[0] - 0.4
    wheels = [(xf, -1), (xf, 1), (xr, -1), (xr, 1)]
    panels, owner = [], []
    for w, (x, side) in enumerate(wheels):
        y_edge = (hi[1] - 0.08) if side > 0 else (lo[1] + 0.08)
        panels += [(x, y_edge, lo[2] + 0.15), (x - 0.15 * np.sign(x), 0.45 * y_edge, lo[2] + 0.03)]
        owner += [w, w]
    shapes = _process_spectra(f)                                         # (K, F)
    K, W = K_PER_WHEEL, len(wheels)
    U = K * W
    w_k = np.array([1.0, 0.7, 0.45, 0.25])

    # References: a triaxial accelerometer per wheel; 10 % crosstalk through the body.
    R = 3 * W
    mix = np.zeros((R, U))
    for w in range(W):
        for a in range(3):
            row = 0.1 * rng.standard_normal(U)
            row[w * K:(w + 1) * K] = rng.standard_normal(K) * w_k
            mix[3 * w + a] = row
    mount = np.exp(-2j * np.pi * f * 0.0003)                             # sensor at the mount: almost no delay
    A = mix[None, :, :] * mount[:, None, None]

    # Panels: each wheel's processes through a structural delay and three body resonances.
    T = np.zeros((nf, len(panels), U), dtype=complex)
    for p, w in enumerate(owner):
        tau = STRUCT_DELAY_S + 0.001 * rng.random()
        body = np.exp(-2j * np.pi * f * tau) * np.prod(
            [_resonance(f, fc, q, 2.0) for fc, q in zip(rng.uniform(40, 300, 3), rng.uniform(3, 7, 3))], axis=0)
        coef = rng.standard_normal(K) * w_k
        T[:, p, w * K:(w + 1) * K] = body[:, None] * coef[None, :]
    shape_u = np.tile(shapes, (W, 1)).T                                  # (F, U)
    A = A * shape_u[:, None, :]
    T = T * shape_u[:, None, :]

    def cab_tf(cab, src, rcvs):
        return np.array([cab.transfer(src, r)[:nf] for r in rcvs]).T     # (F, n_rcv)

    pan_err = np.stack([cab_tf(true_cab, p, err_pos) for p in panels], axis=2)   # (F, M, n_panels)
    pan_ear = np.stack([cab_tf(true_cab, p, ear_pos) for p in panels], axis=2)
    P_err = np.einsum("fmp,fpu->fmu", pan_err, T)
    P_ear = np.einsum("fep,fpu->feu", pan_ear, T)

    # Calibrate: the mean structure-borne level at the ears is roadnoise.py's "road" source.
    target = spectrum(speed_kmh, cabin)
    road_pa2 = 10 ** (target.by_source["road"] / 10) * P_REF ** 2
    now = _bands(f, np.mean(np.sum(np.abs(P_ear) ** 2, axis=2), axis=1))
    mag = np.sqrt(_band_curve(f, BANDS, road_pa2 / now))
    mag[f < 15] *= (f[f < 15] / 15) ** 4
    g = _min_phase(mag)
    A, P_err, P_ear = A * g[:, None, None], P_err * g[:, None, None], P_ear * g[:, None, None]
    sel = (f >= 40) & (f <= 250)
    sensor_psd = float(np.mean(np.sum(np.abs(A[sel]) ** 2, axis=2))) * 10 ** (-SENSOR_SNR_DB / 10)
    other = 10 ** (np.maximum(target.by_source["tyre"], target.by_source["wind"]) / 10) * P_REF ** 2
    other_err = _band_curve(f, BANDS, other / _bands(f, np.ones(nf)))

    # Secondary: low-reaching speakers; driver + protective high-pass + latency + converters.
    speakers = [s for s, d in hub.modules.items() if (d.f_min_hz or 1e9) <= LF_SPEAKER_HZ]
    aa = sosfreqz(butter(4, AA_HZ, "low", fs=48000, output="sos"), worN=f, fs=48000)[1] ** 2
    lat = np.exp(-2j * np.pi * f * LATENCY_S)
    model_cab = CabinModel(v, occupants=model_occupants if model_occupants is not None else [seats[0]],
                           fs=48000, n_fft=CAB_NFFT, seed=hub.seed)
    cf = true_cab.freqs

    def chain(slot):
        d = hub.modules[slot]
        hp = sosfreqz(butter(4, float(d.hp_min_hz or 20.0), "high", fs=48000, output="sos"), worN=f, fs=48000)[1]
        return module_chain(d, slot, cf, hub.seed, 48000)[:nf] * hp * aa * lat

    S_err, S_ear, S_model = [], [], []
    for s in speakers:
        src = hub.physical.get(s) or v.slots[s].pos
        c = chain(s)
        S_err.append(cab_tf(true_cab, src, err_pos) * c[:, None])
        S_ear.append(cab_tf(true_cab, src, ear_pos) * c[:, None])
        S_model.append(cab_tf(model_cab, src, err_pos) * c[:, None])
    S_err, S_ear, S_model = (np.stack(x, axis=2) for x in (S_err, S_ear, S_model))
    # Scale the drive so anti-noise needs about unit drive (keeps the adaptation well conditioned).
    k = math.sqrt(float(np.mean(np.abs(P_err[sel]) ** 2) * U / np.mean(np.abs(S_err[sel]) ** 2)))
    S_err, S_ear, S_model = S_err * k, S_ear * k, S_model * k
    rig = Rig(f, seats, speakers, A, P_err, P_ear, S_err, S_ear, S_model, sensor_psd, other_err, ears)
    rig.lead_ms = lead_times(rig)
    return rig


def _arrival_ms(H: np.ndarray) -> float:
    """First arrival of an impulse response (10 % of its peak), in ms."""
    h = np.abs(_ir(H, N_GRID // 2))
    return float(np.argmax(h >= 0.1 * h.max()) / FS_ANC * 1000)


def lead_times(rig: Rig) -> dict[str, float]:
    """The causality budget: how early the accelerometers hear what the microphones will hear, against
    how long the anti-noise takes to get there. Positive margin: broadband cancellation is possible."""
    prim = float(np.median([_arrival_ms(rig.P_err[:, m, u] * np.conj(np.exp(-2j * np.pi * rig.freqs * 0.0003)))
                            for m in range(rig.P_err.shape[1]) for u in range(0, rig.P_err.shape[2], K_PER_WHEEL)]))
    sec = float(np.median([_arrival_ms(rig.S_err[:, m, l]) for m in range(rig.S_err.shape[1])
                           for l in range(rig.S_err.shape[2])]))
    return {"primaryMs": round(prim, 1), "secondaryMs": round(sec, 1), "marginMs": round(prim - sec, 1),
            "latencyMs": LATENCY_S * 1000}


# --------------------------------------------------------------------------- limits from spectra

def spectra(rig: Rig) -> dict[str, np.ndarray]:
    """Cross-spectral matrices per frequency (unit-variance white processes)."""
    A, Pm, Pe = rig.A, rig.P_err, rig.P_ear
    R = A.shape[1]
    Sxx = A @ np.conj(np.transpose(A, (0, 2, 1))) + rig.sensor_psd * np.eye(R)[None]
    return {"Sxx": Sxx, "Sdx": Pm @ np.conj(np.transpose(A, (0, 2, 1))), "Sex": Pe @ np.conj(np.transpose(A, (0, 2, 1))),
            "Sdd": Pm @ np.conj(np.transpose(Pm, (0, 2, 1))), "See": Pe @ np.conj(np.transpose(Pe, (0, 2, 1)))}


def coherence(rig: Rig, unseen: bool = False) -> np.ndarray:
    """(F, M) multiple coherence between all references and each error microphone's structure-borne
    noise (unseen=True: its total noise, airborne tyre and wind noise included)."""
    sp = spectra(rig)
    inv = np.linalg.inv(sp["Sxx"])
    num = np.real(np.einsum("fmr,frs,fms->fm", sp["Sdx"], inv, np.conj(sp["Sdx"])))
    den = np.real(np.einsum("fmm->fm", sp["Sdd"])) + (rig.other_err[:, None] if unseen else 0.0)
    return np.clip(num / np.maximum(den, 1e-30), 0, 1)


def wiener(rig: Rig, beta: float = 1e-3) -> dict[str, np.ndarray]:
    """Best possible non-causal controller (per frequency): residual noise PSD at the error mics and at
    the ears, structure-borne part only."""
    sp = spectra(rig)
    S, Se = rig.S_err, rig.S_ear
    SH = np.conj(np.transpose(S, (0, 2, 1)))
    L = S.shape[2]
    scale = np.real(np.trace(SH @ S, axis1=1, axis2=2)) / L
    scale = np.maximum(scale, 1e-9 * scale.max())                  # DC: every speaker's high-pass blocks it
    Wo = -np.linalg.solve(SH @ S + (beta * scale)[:, None, None] * np.eye(L), SH @ sp["Sdx"]) @ np.linalg.inv(sp["Sxx"])

    def resid(Sdd, Sdx, Sp):
        G = Sp @ Wo
        return np.real(np.einsum("fmm->fm", Sdd + G @ np.conj(np.transpose(Sdx, (0, 2, 1)))
                                 + Sdx @ np.conj(np.transpose(G, (0, 2, 1)))
                                 + G @ sp["Sxx"] @ np.conj(np.transpose(G, (0, 2, 1)))))

    return {"err": resid(sp["Sdd"], sp["Sdx"], S), "ear": resid(sp["See"], sp["Sex"], Se),
            "errBefore": np.real(np.einsum("fmm->fm", sp["Sdd"])), "earBefore": np.real(np.einsum("fmm->fm", sp["See"]))}


def rotate(S: np.ndarray, deg: float) -> np.ndarray:
    """A secondary-path model with a uniform phase error."""
    return S * np.exp(1j * np.deg2rad(deg))


# --------------------------------------------------------------------------- time-domain FxLMS

def _signals(rig: Rig, n: int, rng) -> dict[str, np.ndarray]:
    """Reference, disturbance and unseen noise signals (structure-borne parts calibrated)."""
    U = rig.A.shape[2]
    u = rng.standard_normal((U, n + N_GRID))

    def through(H):                                       # H (F, out, U) -> (out, n)
        h = _ir(np.transpose(H, (1, 2, 0)), N_GRID)       # (out, U, N)
        return np.stack([np.sum(oaconvolve(u, h[o], axes=1)[:, N_GRID:N_GRID + n], axis=0) for o in range(h.shape[0])])

    # White noise of variance s has power s in every bin of the model grid (unit-variance processes).
    x = through(rig.A) + math.sqrt(rig.sensor_psd) * rng.standard_normal((rig.A.shape[1], n))

    def unseen(rows):
        z = rng.standard_normal((rows, n + N_GRID))
        hz = _ir(np.sqrt(rig.other_err), N_GRID)
        return oaconvolve(z, hz[None, :], axes=1)[:, N_GRID:N_GRID + n]

    return {"x": x, "d": through(rig.P_err), "dEar": through(rig.P_ear),
            "nErr": unseen(rig.P_err.shape[1]), "nEar": unseen(rig.P_ear.shape[1])}


def whiten(rig: Rig, x: np.ndarray) -> np.ndarray:
    """Pre-whitened references: each through a fixed minimum-phase filter that flattens its spectrum
    inside CONTROL_BAND (and removes what is outside it), then a constant matrix that decorrelates
    them. LMS converges at a rate set by the spread of the reference eigenvalues: coloured,
    correlated accelerometer signals would make the weakest directions take minutes [Elliott2001].
    Both steps are fixed and causal, so the controller is still W after them."""
    f = rig.freqs
    psd = np.real(np.einsum("frr->fr", spectra(rig)["Sxx"]))                           # (F, R)
    band = ((f >= CONTROL_BAND[0]) & (f <= CONTROL_BAND[1])).astype(float)
    edge = np.clip(np.minimum(f / CONTROL_BAND[0], CONTROL_BAND[1] * 1.25 / np.maximum(f, 1e-3)), 0, 1) ** 4
    out = np.empty_like(x)
    for r in range(x.shape[0]):
        sm = np.convolve(psd[:, r], np.ones(9) / 9, mode="same")
        mag = np.maximum(band, edge) / np.sqrt(np.maximum(sm, 1e-12 * sm.max()))
        out[r] = oaconvolve(x[r], _ir(_min_phase(mag), N_GRID // 2))[: x.shape[1]]
    out /= np.sqrt(np.mean(out ** 2)) + 1e-30
    w, V = np.linalg.eigh(out @ out.T / out.shape[1])
    T = V @ np.diag(1 / np.sqrt(np.maximum(w, 1e-3 * w.max()))) @ V.T
    return T @ out


def stability(rig: Rig, model: np.ndarray | None = None, band: tuple[float, float] = (20.0, 500.0)) -> float:
    """FxLMS convergence margin: the smallest real part, relative to magnitude, of the eigenvalues of
    S S_hat^H (the error dynamics; the same non-zero eigenvalues as S_hat^H S) over the band.
    1: perfect model; > 0: converges; <= 0: some direction grows [Elliott2001]. A uniform phase error
    phi rotates every eigenvalue by phi, hence the classic 90-degree limit [Morgan1980]. Directions
    the speakers cannot reach (zero eigenvalues) neither grow nor decay and are left out."""
    Sh = rig.S_model if model is None else model
    m = (rig.freqs >= band[0]) & (rig.freqs <= band[1])
    ev = np.linalg.eigvals(rig.S_err[m] @ np.conj(np.transpose(Sh[m], (0, 2, 1))))
    mag = np.abs(ev)
    keep = mag > 1e-3 * mag.max(axis=1, keepdims=True)
    return float(np.min((np.real(ev) / np.maximum(mag, 1e-30))[keep]))


def equalizers(rig: Rig, S_hat: np.ndarray) -> np.ndarray:
    """(F, L) minimum-phase equalizer per speaker, part of the controller: it flattens that speaker's
    average response to the microphones (smoothed over a sixth of an octave) inside CONTROL_BAND.
    The cabin's pressure-chamber gain makes a woofer ~30 dB more effective at 30 Hz than at 300 Hz;
    LMS adapts each frequency at a rate set by that power, so without this the upper band would take
    minutes. A minimum-phase filter has a causal, stable inverse: it changes how fast W learns, not
    what the controller can do [Elliott2000]."""
    f = rig.freqs
    pw = np.mean(np.abs(S_hat) ** 2, axis=1)                                            # (F, L)
    band = (f >= CONTROL_BAND[0]) & (f <= CONTROL_BAND[1])
    out = np.zeros_like(pw, dtype=complex)
    lf = np.log2(np.maximum(f, 1.0))
    for l in range(pw.shape[1]):
        sm = np.array([np.mean(pw[np.abs(lf - x) <= 1 / 12, l]) for x in lf])
        ref = float(np.mean(sm[band]))
        mag = np.sqrt(ref / np.maximum(sm, 1e-2 * ref))                                 # at most +20 dB of boost
        edge = np.clip(np.minimum(f / CONTROL_BAND[0], CONTROL_BAND[1] * 1.25 / np.maximum(f, 1e-3)), 0, 1) ** 4
        out[:, l] = _min_phase(np.where(band, mag, mag * edge))
    return out


def simulate(rig: Rig, *, seconds: float = 30.0, step: float = STEP, model: np.ndarray | None = None,
             latency_extra_s: float = 0.0, leak: float = 1e-6, seed: int = 0, error_at: str = "headliner",
             prewhiten: bool = True, equalize: bool = True) -> dict[str, Any]:
    """Run block filtered-x LMS. error_at="ears" uses ideal virtual microphones at the ears instead.

    Speaker l plays y_l = EQ_l * sum_r W_lr * x_r. W is updated every BLOCK samples with the
    references filtered by the *model* of the (equalized) secondary path [Elliott2001]. Step:
    `step` / (block x trace of the filtered-reference correlation), an upper bound on its largest
    eigenvalue, so step < 2 always converges with a perfect model.

    Returns the learning curve, the converged reduction per third octave at the error microphones and
    at the ears (structure-borne part), and whether it diverged."""
    rng = np.random.default_rng(seed)
    n = int(seconds * FS_ANC) // BLOCK * BLOCK
    sig = _signals(rig, n, rng)
    extra = np.exp(-2j * np.pi * rig.freqs * latency_extra_s)[:, None, None]
    S_hat = ((rig.S_model if model is None else model) if error_at == "headliner" else rig.S_ear) * extra
    eq = equalizers(rig, S_hat) if equalize else np.ones((len(rig.freqs), S_hat.shape[2]))
    S_true = (rig.S_err if error_at == "headliner" else rig.S_ear) * extra * eq[:, None, :]
    S_hat = S_hat * eq[:, None, :]
    dn = (sig["d"] + sig["nErr"]) if error_at == "headliner" else (sig["dEar"] + sig["nEar"])
    s_true = _ir(np.transpose(S_true, (1, 2, 0)), TRUE_SEC_TAPS)          # (M, L, J)
    s_hat = _ir(np.transpose(S_hat, (1, 2, 0)), SEC_TAPS)
    M, L = s_true.shape[:2]
    x = whiten(rig, sig["x"]) if prewhiten else sig["x"]
    R = x.shape[0]
    rf = np.zeros((L, R, M, n), dtype=np.float32)                         # references filtered by the model
    for l in range(L):
        for m in range(M):
            rf[l, :, m] = oaconvolve(x, s_hat[m, l][None, :], axes=1)[:, :n]
    p_rf = float(np.mean(rf.astype(np.float64) ** 2))
    mu = step / (BLOCK * L * R * M * TAPS * p_rf + 1e-30)
    W = np.zeros((L, R, TAPS))
    pad = max(TAPS, TRUE_SEC_TAPS)
    xp = np.concatenate([np.zeros((R, pad)), x], axis=1)
    rfp = np.concatenate([np.zeros((L, R, M, pad), dtype=np.float32), rf], axis=3)
    Y = np.zeros((L, n + pad))                                            # W's output (before the equalizers)
    E = np.zeros((M, n))
    diverged = False
    for n0 in range(0, n, BLOCK):
        a = n0 + pad
        xw = sliding_window_view(xp[:, a - TAPS + 1:a + BLOCK], TAPS, axis=1)[..., ::-1]           # (R, B, I)
        Y[:, a:a + BLOCK] = np.einsum("lri,rbi->lb", W, xw)
        yw = sliding_window_view(Y[:, a - TRUE_SEC_TAPS + 1:a + BLOCK], TRUE_SEC_TAPS, axis=1)[..., ::-1]
        e = dn[:, n0:n0 + BLOCK] + np.einsum("mlj,lbj->mb", s_true, yw)
        E[:, n0:n0 + BLOCK] = e
        rw = sliding_window_view(rfp[..., a - TAPS + 1:a + BLOCK], TAPS, axis=3)[..., ::-1]       # (L, R, M, B, I)
        # Large steps to converge, smaller ones to settle: the misadjustment (gradient noise left in
        # W) scales with the step [Widrow1985].
        k = mu * float(np.interp(n0 / n, (0.0, 0.4, 0.7), (1.0, 1.0, SETTLE)))
        W = (1 - leak) * W - k * np.einsum("mb,lrmbi->lri", e, rw)
        if not np.isfinite(W).all() or np.abs(e).max() > 1e3 * (np.abs(dn).max() + 1e-12):
            diverged = True
            break
    y = Y[:, pad:]
    win = FS_ANC // 2
    curve = [10 * np.log10(np.sum(E[:, i * win:(i + 1) * win] ** 2) / max(np.sum(dn[:, i * win:(i + 1) * win] ** 2), 1e-30))
             for i in range(n // win)]
    out = {"curveDb": [round(float(c), 2) for c in curve], "diverged": diverged, "speakers": rig.speakers}
    if diverged:
        return out
    tail = slice(n // 2, n)                                              # converged part
    s_ear = _ir(np.transpose(rig.S_ear * extra * eq[:, None, :], (1, 2, 0)), TRUE_SEC_TAPS)
    s_err = _ir(np.transpose(rig.S_err * extra * eq[:, None, :], (1, 2, 0)), TRUE_SEC_TAPS)

    def play(s):
        return np.stack([np.sum([oaconvolve(y[l], s[r, l])[:n] for l in range(L)], axis=0) for r in range(s.shape[0])])

    def psd(z):
        return welch(z[..., tail], fs=FS_ANC, nperseg=1024, axis=-1)

    fw, p_err0 = psd(sig["d"])
    _, p_err1 = psd(sig["d"] + play(s_err))
    _, p_ear0 = psd(sig["dEar"])
    _, p_ear1 = psd(sig["dEar"] + play(s_ear))
    drive = np.stack([oaconvolve(y[l], _ir(eq[:, l], N_GRID // 2))[:n] for l in range(L)])
    _, p_y = psd(drive)
    out.update({"f": fw, "errRoad": (p_err0, p_err1), "earRoad": (p_ear0, p_ear1), "drive": p_y, "W": W})
    return out


def causal_optimum(rig: Rig, *, seconds: float = 15.0, iterations: int = 90, seed: int = 0) -> dict[str, Any]:
    """The best causal controller of the same structure (TAPS taps per reference and speaker, the same
    whitened references and equalized speakers), found by conjugate gradients on recorded signals:
    what FxLMS would reach given unlimited time and a perfect model. The gap to the non-causal Wiener
    limit is the price of causality and filter length."""
    rng = np.random.default_rng(seed + 7)
    n = int(seconds * FS_ANC)
    sig = _signals(rig, n, rng)
    x = whiten(rig, sig["x"])
    eq = equalizers(rig, rig.S_err)
    s = _ir(np.transpose(rig.S_err * eq[:, None, :], (1, 2, 0)), TRUE_SEC_TAPS)
    M, L = s.shape[:2]
    nfft = 1 << (n + TRUE_SEC_TAPS + TAPS).bit_length()
    XF = np.fft.rfft(x, nfft, axis=-1)
    SF = np.fft.rfft(s, nfft, axis=-1)                                     # (M, L, f)
    RF = np.einsum("mlf,rf->lrmf", SF, XF)
    d = sig["d"]

    def apply(Wt):
        return np.fft.irfft(np.einsum("lrmf,lrf->mf", RF, np.fft.rfft(Wt, nfft, axis=-1)), nfft, axis=-1)[:, :n]

    def adjoint(e):
        return np.fft.irfft(np.einsum("mf,lrmf->lrf", np.fft.rfft(e, nfft, axis=-1), np.conj(RF)), nfft, axis=-1)[..., :TAPS]

    Wt = np.zeros((L, x.shape[0], TAPS))
    r = -adjoint(d)
    p = r.copy()
    rs = float(np.sum(r * r))
    for _ in range(iterations):
        Ap = adjoint(apply(p))
        a = rs / float(np.sum(p * Ap))
        Wt += a * p
        r -= a * Ap
        rs2 = float(np.sum(r * r))
        p = r + rs2 / rs * p
        rs = rs2
    e = d + apply(Wt)
    f, p0 = welch(d, fs=FS_ANC, nperseg=1024, axis=-1)
    _, p1 = welch(e, fs=FS_ANC, nperseg=1024, axis=-1)
    return {"f": f, "err": (p0, p1)}


# --------------------------------------------------------------------------- summaries

def band_reduction(f: np.ndarray, before: np.ndarray, after: np.ndarray, bands: np.ndarray = BANDS) -> np.ndarray:
    """(rows, B) reduction in dB per third octave (positive = quieter)."""
    out = np.full((before.shape[0], len(bands)), np.nan)
    for i, fc in enumerate(bands):
        m = (f >= fc / 2 ** (1 / 6)) & (f < fc * 2 ** (1 / 6))
        if m.sum() >= 1:
            out[:, i] = 10 * np.log10(np.sum(before[:, m], axis=1) / np.maximum(np.sum(after[:, m], axis=1), 1e-30))
    return out


def band_mean_db(bands: np.ndarray, red: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Energy-mean reduction over a band range (per row)."""
    m = (bands >= lo) & (bands <= hi)
    return -10 * np.log10(np.nanmean(10 ** (-red[:, m] / 10), axis=1))


def report(rig: Rig, sim: dict[str, Any], opt: dict[str, Any] | None = None) -> dict[str, Any]:
    """For the app and the scorecard: reductions per seat (ears) and per error microphone, against the
    limits: coherence bound >= non-causal Wiener >= best causal filter (opt) >= adaptive (sim)."""
    f = sim["f"]
    err = band_reduction(f, *sim["errRoad"])
    ear = band_reduction(f, *sim["earRoad"])
    wn = wiener(rig)
    werr = band_reduction(rig.freqs, wn["errBefore"].T, wn["err"].T)
    wear = band_reduction(rig.freqs, wn["earBefore"].T, wn["ear"].T)
    coh = coherence(rig)
    sdd = wn["errBefore"].T                                              # weight each bin by its noise power
    bound = band_reduction(rig.freqs, sdd, sdd * np.maximum(1 - coh.T, 1e-6))
    copt = band_reduction(opt["f"], *opt["err"]) if opt else None
    keep = BANDS <= 500
    r1 = lambda a: [None if not np.isfinite(x) else round(float(x), 1) for x in a[keep]]  # noqa: E731
    lo, hi = REPORT_BAND
    seats = {}
    for s in rig.seats:
        rows = [i for i, (seat, _) in enumerate(rig.ears) if seat == s]
        m = rig.seats.index(s)
        seats[s] = {"ears": [r1(ear[i]) for i in rows], "earsDb": [round(float(x), 1) for x in band_mean_db(BANDS, ear[rows], lo, hi)],
                    "mic": r1(err[m]), "micDb": round(float(band_mean_db(BANDS, err[m:m + 1], lo, hi)[0]), 1),
                    "wienerMic": r1(werr[m]), "wienerEars": [r1(wear[i]) for i in rows], "bound": r1(bound[m]),
                    "wienerMicDb": round(float(band_mean_db(BANDS, werr[m:m + 1], lo, hi)[0]), 1),
                    "causalMic": r1(copt[m]) if copt is not None else None,
                    "causalMicDb": round(float(band_mean_db(BANDS, copt[m:m + 1], lo, hi)[0]), 1) if copt is not None else None}
    return {"bands": [float(b) for b in BANDS[keep]], "seats": seats, "band": list(REPORT_BAND),
            "speakers": rig.speakers, "references": int(rig.A.shape[1]), "errorMics": int(rig.P_err.shape[1]),
            "fs": FS_ANC, "taps": TAPS, "lead": rig.lead_ms, "curveDb": sim["curveDb"],
            "convergedDb": round(float(np.mean(sim["curveDb"][-6:])), 1),
            "stability": round(stability(rig), 3), "stabilityPhase": {str(d): round(stability(rig, rotate(rig.S_model, d)), 3)
                                                                      for d in (60, 85, 95, 120)}}


def ear_curves(rep: dict[str, Any], seat: str) -> np.ndarray:
    """(2, len(BANDS)) reduction (dB) at a seat's left and right ear on roadnoise.BANDS; 0 above the
    reported range (the controller does nothing there)."""
    out = np.zeros((2, len(BANDS)))
    for e, vals in enumerate(rep["seats"][seat]["ears"][:2]):
        for i, v in enumerate(vals):
            if v is not None:
                out[e, i] = v
    return out
