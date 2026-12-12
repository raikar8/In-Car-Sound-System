"""Measuring real speakers with a real microphone: the hub's sweep chain on actual audio I/O.

The simulated calibration (measure.py) never touches a sound card. This module runs the same
exponential-sweep method [Farina2000] through a real (or simulated) audio interface, with the
checks a measurement engineer makes before trusting the numbers (as REW, ARTA and Klippel do):

- Timing reference. Sound cards add an unknown latency that changes every time a stream opens,
  so a single take cannot give a speaker's arrival time. Two standard fixes:
  * acoustic: after each measurement sweep, a short chirp plays from a reference speaker in the
    same take; arrival is measured relative to it (latency cancels). Needs no cable, gives
    relative times, which is what time alignment needs.
  * loopback: the sweep also goes to a spare output wired to a spare input; its arrival is the
    latency. Gives absolute time of flight.
- Noise floor and SNR per third octave: a silent take, processed through the same
  deconvolution, compared with the measurement [ISO18233], [Muller2001].
- Harmonic distortion separated from the linear response: with an exponential sweep the k-th
  harmonic's impulse response arrives T ln(k) / ln(f2/f1) before the linear one, so it can be
  windowed out [Farina2000].
- Level: clipping and too-low recordings are flagged.
- Linearity: a take 10 dB quieter must give the same response. Automatic gain control or noise
  suppression (common on laptop and phone microphones) fails this.
- Repeatability: the same speaker measured several times must agree.
- Microphone calibration file (frequency, dB [, phase]; the format of miniDSP, Dayton and REW
  files): its deviation is subtracted.

SimulatedIO plays the role of the sound card in tests and in the scorecard: known speaker
responses, random latency, noise, distortion and optional AGC, so every number above can be
checked against ground truth. SoundDeviceIO is the real one (sounddevice / PortAudio).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from scipy.signal import butter, fftconvolve, hilbert, sosfiltfilt

from .measure import MeasurementSet, Mic, deconvolve, ess_sweep, log_grid

FS = 48000
PRE_S = 0.3                    # silence before the sweep (device start-up)
GAP_S = 1.0                    # sweep -> timing chirp: longer than the latency spread and the room decay
TAIL_S = 0.6
MAX_LATENCY_S = 0.8            # search window for the direct sound
CHIRP = (1000.0, 16000.0, 0.25)  # timing reference: a band every small speaker plays
IR_PRE_S = 0.002               # analysis window: 2 ms before the direct sound ...
IR_S = 0.2                     # ... to 200 ms after (direct sound plus early room response)
POLARITY_BAND = (300.0, 3000.0)
HARMONICS = (2, 3, 4, 5)
HARMONIC_MARGIN_DB = 6.0       # a harmonic must stand this far above the noise in its window to count
THIRD_OCTAVES = tuple(1000.0 * 2 ** (k / 3) for k in range(-14, 13))     # 40 Hz .. 16 kHz
SNR_OK_DB = 25.0
REPEAT_OK_DB = 0.5
LINEARITY_OK_DB = 1.0
LINEARITY_STEP_DB = 10.0


class AudioIO(Protocol):
    fs: int

    def play_record(self, out: np.ndarray) -> np.ndarray:
        """Play out (n, n_outputs) and record the inputs over the same n samples: (n, n_inputs)."""
        ...


# --------------------------------------------------------------------------- audio interfaces

class SoundDeviceIO:
    """A real sound card through PortAudio. inputs: 1-based input channel numbers to record."""

    def __init__(self, device_in: int | str | None = None, device_out: int | str | None = None,
                 fs: int = FS, inputs: tuple[int, ...] = (1,)) -> None:
        self.fs, self.device_in, self.device_out, self.inputs = fs, device_in, device_out, tuple(inputs)

    def play_record(self, out: np.ndarray) -> np.ndarray:
        import sounddevice as sd

        rec = sd.playrec(np.ascontiguousarray(out, dtype=np.float32), samplerate=self.fs,
                         input_mapping=list(self.inputs), device=(self.device_in, self.device_out),
                         blocking=True, latency="high")
        return np.asarray(rec, dtype=np.float64)

    def describe(self) -> str:
        import sounddevice as sd

        din = sd.query_devices(self.device_in if self.device_in is not None else sd.default.device[0])
        dout = sd.query_devices(self.device_out if self.device_out is not None else sd.default.device[1])
        return f"in: {din['name']} · out: {dout['name']} · {self.fs} Hz"


class SimulatedIO:
    """A sound card, speakers and a microphone with known behaviour, for checking the chain.

    irs: speaker-to-mic impulse response per output channel. Each take gets a random latency (as a
    real stream does). a2, a3: speaker nonlinearity y = s + a2 s^2 + a3 s^3 before the response.
    loopback: (output channel, input index 1) wired directly. agc: the mic's automatic gain control
    pulls the recorded level towards -30 dBFS (what laptop voice processing does).
    mic_ir: the microphone's own response (a calibration file should undo it).
    """

    def __init__(self, irs: list[np.ndarray], fs: int = FS, *, noise_dbfs: float = -80.0, a2: float = 0.0,
                 a3: float = 0.0, loopback: int | None = None, agc: bool = False,
                 mic_ir: np.ndarray | None = None, latency_range: tuple[int, int] = (1500, 20000), seed: int = 0) -> None:
        self.fs, self.irs = fs, [np.asarray(h, dtype=np.float64) for h in irs]
        self.noise = 10 ** (noise_dbfs / 20)
        self.a2, self.a3, self.loopback, self.agc, self.mic_ir = a2, a3, loopback, agc, mic_ir
        self.latency_range = latency_range
        self.rng = np.random.default_rng(seed)
        self.latencies: list[int] = []

    def describe(self) -> str:
        return f"simulated: {len(self.irs)} speakers, noise {20 * math.log10(self.noise):.0f} dBFS" + (
            ", AGC on" if self.agc else "") + (f", loopback on output {self.loopback}" if self.loopback is not None else "")

    def play_record(self, out: np.ndarray) -> np.ndarray:
        n = out.shape[0]
        lat = int(self.rng.integers(*self.latency_range))
        self.latencies.append(lat)
        mic = np.zeros(n + lat)
        for ch, ir in enumerate(self.irs):
            if ch >= out.shape[1]:
                break
            s = out[:, ch]
            if not s.any():
                continue
            s = s + self.a2 * s * s + self.a3 * s ** 3
            mic[lat:] += fftconvolve(s, ir)[:n]
        if self.mic_ir is not None:
            mic = fftconvolve(mic, self.mic_ir)[: n + lat]
        mic = mic[:n] + self.rng.standard_normal(n) * self.noise
        if self.agc:
            block = 1024
            g, target = 1.0, 10 ** (-30 / 20)
            for i in range(0, n, block):
                seg = mic[i:i + block]
                rms = math.sqrt(float(np.mean(seg * seg)) + 1e-20)
                g = 0.9 * g + 0.1 * float(np.clip(target / rms, 0.25, 8.0))
                mic[i:i + block] = seg * g
        cols = [np.clip(mic, -1.0, 1.0)]
        if self.loopback is not None:
            lb = np.zeros(n)
            lb[lat:] = out[: n - lat, self.loopback]
            cols.append(lb + self.rng.standard_normal(n) * 1e-6)
        return np.stack(cols, axis=1)


def demo_io(n_speakers: int = 2, loopback: int | None = None, seed: int = 0) -> SimulatedIO:
    """A laptop-like pair of speakers 1.0 and 1.3 ms from the microphone, with a desk reflection."""
    from scipy.signal import sosfilt

    sos = np.concatenate([butter(2, 250, "high", fs=FS, output="sos"), butter(2, 15000, "low", fs=FS, output="sos")])
    irs = []
    for k in range(n_speakers):
        imp = np.zeros(int(0.3 * FS))
        d = 0.001 + 0.0003 * k
        imp[int(d * FS)] = 0.5
        imp[int((d + 0.0031) * FS)] += 0.15
        irs.append(sosfilt(sos, imp))
    return SimulatedIO(irs, noise_dbfs=-75.0, a2=0.2, a3=0.4, loopback=loopback, seed=seed)


# --------------------------------------------------------------------------- microphone calibration

@dataclass
class MicCal:
    freqs: np.ndarray
    db: np.ndarray
    sens_db: float | None = None
    serial: str | None = None

    def correction_db(self, f: np.ndarray) -> np.ndarray:
        """The microphone's deviation at f (log-frequency interpolation, held at the ends)."""
        return np.interp(np.log(np.maximum(f, 1e-3)), np.log(self.freqs), self.db)


def load_mic_cal(path: str | Path) -> MicCal:
    """Read a microphone calibration file: lines of 'freq dB [phase]'; quoted or * lines are headers."""
    freqs, dbs, sens, serial = [], [], None, None
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.search(r"Sens(?:itivity)?\s*Factor\s*=\s*([-+]?\d+(?:\.\d+)?)", line, re.I)
        if m:
            sens = float(m.group(1))
        m = re.search(r"SERNO:\s*([\w-]+)", line, re.I)
        if m:
            serial = m.group(1)
        if line[0] in "\"*#;":
            continue
        parts = re.split(r"[\s,;]+", line)
        try:
            f, d = float(parts[0]), float(parts[1])
        except (ValueError, IndexError):
            continue
        if f > 0:
            freqs.append(f)
            dbs.append(d)
    if len(freqs) < 2:
        raise ValueError(f"{path}: no 'frequency dB' lines found")
    order = np.argsort(freqs)
    return MicCal(np.array(freqs)[order], np.array(dbs)[order], sens, serial)


# --------------------------------------------------------------------------- analysis helpers

def _onset(h: np.ndarray, band: tuple[float, float], fs: int, search: int) -> tuple[float, int]:
    """Direct sound: first envelope point within 6 dB of the maximum (zero-phase band-pass), refined
    to the envelope peak in the next millisecond. Returns (index with sub-sample part, polarity)."""
    seg = h[:search]
    sos = butter(4, [band[0], min(band[1], 0.45 * fs)], btype="band", fs=fs, output="sos")
    b = sosfiltfilt(sos, seg)
    env = np.abs(hilbert(b))
    first = int(np.argmax(env >= 0.5 * env.max()))
    win = env[first:first + int(0.001 * fs)]
    p = first + int(np.argmax(win))
    frac = 0.0
    if 0 < p < len(env) - 1:
        y0, y1, y2 = env[p - 1], env[p], env[p + 1]
        d = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / d if d else 0.0
    pb = sosfiltfilt(butter(2, POLARITY_BAND, btype="band", fs=fs, output="sos"), seg)
    lo, hi = max(0, p - int(0.0005 * fs)), p + int(0.0015 * fs)
    k = lo + int(np.argmax(np.abs(pb[lo:hi])))
    return p + frac, 1 if pb[k] >= 0 else -1


def _window(n: int, fs: int) -> np.ndarray:
    w = np.ones(n)
    a = max(2, int(0.001 * fs))
    w[:a] = 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, a))
    b = max(2, n // 4)
    w[-b:] = 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, b))
    return w


def _segment(h: np.ndarray, start: int, n: int) -> np.ndarray:
    idx = (start + np.arange(n)) % len(h)
    return h[idx]


def _spectrum(seg: np.ndarray, n_fft: int) -> np.ndarray:
    return np.fft.rfft(seg * _window(len(seg), FS), n_fft)


def _band_power(P: np.ndarray, f: np.ndarray, centres=THIRD_OCTAVES) -> np.ndarray:
    out = []
    for fc in centres:
        m = (f >= fc / 2 ** (1 / 6)) & (f < fc * 2 ** (1 / 6))
        out.append(float(np.mean(P[m])) if m.any() else np.nan)
    return np.array(out)


def smooth_db(freqs: np.ndarray, db: np.ndarray, fraction: int = 6) -> np.ndarray:
    """Fractional-octave smoothing of a log-spaced response (power average)."""
    p = 10 ** (db / 10)
    out = np.empty_like(db)
    lf = np.log2(freqs)
    half = 0.5 / fraction
    for i, x in enumerate(lf):
        m = np.abs(lf - x) <= half
        out[i] = 10 * np.log10(np.mean(p[m]))
    return out


# --------------------------------------------------------------------------- the procedure

@dataclass
class ChannelResult:
    channel: int
    db: np.ndarray                    # mean response on the log grid (mic calibration applied)
    db_takes: list[np.ndarray]
    complex_h: np.ndarray             # last take, phase relative to the window start
    arrival_ms: list[float]           # per take: relative to the timing reference (or raw latency)
    polarity: list[int]
    harmonics_db: dict[int, np.ndarray]   # k -> level of the k-th harmonic re the fundamental, per grid freq
    thd_pct: np.ndarray
    snr_bands_db: np.ndarray          # per third octave
    peak_dbfs: float
    ir: np.ndarray                    # last take, windowed


@dataclass
class FieldResult:
    fs: int
    freqs: np.ndarray
    timing: str
    level_dbfs: float
    sweep: tuple[float, float, float]
    device: str
    channels: dict[int, ChannelResult]
    noise_bands_db: np.ndarray
    linearity_db: float | None
    checks: list[tuple[str, bool, str]] = field(default_factory=list)
    mic_cal: str | None = None
    notes: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(ok for _, ok, _ in self.checks)

    def relative_arrival_ms(self) -> dict[int, float]:
        return {c: float(np.median(r.arrival_ms)) for c, r in self.channels.items()}

    def as_dict(self) -> dict[str, Any]:
        r3 = lambda a: [None if not np.isfinite(x) else round(float(x), 3) for x in a]  # noqa: E731
        return {
            "fs": self.fs, "timing": self.timing, "levelDbfs": self.level_dbfs, "sweep": list(self.sweep),
            "device": self.device, "micCal": self.mic_cal, "freqs": r3(self.freqs),
            "thirdOctaves": r3(THIRD_OCTAVES), "noiseBandsDb": r3(self.noise_bands_db),
            "linearityDb": self.linearity_db, "passed": self.passed,
            "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in self.checks],
            "channels": {str(c): {
                "db": r3(r.db), "arrivalMs": r3(r.arrival_ms), "polarity": r.polarity, "thdPct": r3(r.thd_pct),
                "harmonicsDb": {str(k): r3(v) for k, v in r.harmonics_db.items()},
                "snrBandsDb": r3(r.snr_bands_db), "peakDbfs": round(r.peak_dbfs, 2)} for c, r in self.channels.items()},
            "notes": self.notes,
        }


class FieldMeasurement:
    """Sweep measurements of output channels at one microphone, with the engineer's checks."""

    def __init__(self, io: AudioIO, *, sweep_s: float = 2.0, f1: float = 20.0, f2: float = 20000.0,
                 level_dbfs: float = -12.0, timing: str = "acoustic", ref_channel: int = 0,
                 loopback_out: int | None = None, loopback_in: int = 1, mic_cal: MicCal | None = None) -> None:
        if timing not in ("acoustic", "loopback", "none"):
            raise ValueError("timing: acoustic, loopback or none")
        if timing == "loopback" and loopback_out is None:
            raise ValueError("loopback timing needs loopback_out (the output wired to an input)")
        self.io, self.fs = io, io.fs
        self.f1, self.f2, self.T = f1, min(f2, 0.45 * io.fs), sweep_s
        self.level = 10 ** (level_dbfs / 20)
        self.level_dbfs = level_dbfs
        self.timing, self.ref_channel = timing, ref_channel
        self.loopback_out, self.loopback_in = loopback_out, loopback_in
        self.mic_cal = mic_cal
        fs = self.fs
        self.sweep = ess_sweep(self.f1, self.f2, sweep_s, fs)
        self.chirp = ess_sweep(CHIRP[0], CHIRP[1], CHIRP[2], fs, fade_s=0.005)
        self.pre = int(PRE_S * fs)
        self.ref_at = self.pre + len(self.sweep) + int(GAP_S * fs)
        self.n = self.ref_at + len(self.chirp) + int(TAIL_S * fs)
        self.N = 1 << int(math.ceil(math.log2(self.n)))
        self.grid = log_grid(self.f1, self.f2, 48)
        self.n_ir = int(IR_S * fs)
        self.n_fft = 1 << int(math.ceil(math.log2(self.n_ir * 4)))
        self.fft_f = np.fft.rfftfreq(self.n_fft, 1 / fs)
        self.search = int((MAX_LATENCY_S + PRE_S) * fs)
        self._played_sweep = np.zeros(self.n)
        self._played_sweep[self.pre:self.pre + len(self.sweep)] = self.sweep
        self._played_chirp = np.zeros(self.n)
        self._played_chirp[self.ref_at:self.ref_at + len(self.chirp)] = self.chirp

    # one take -----------------------------------------------------------------------------
    def _schedule(self, channel: int, gain: float, n_out: int) -> np.ndarray:
        out = np.zeros((self.n, n_out))
        out[:, channel] = self._played_sweep * gain
        if self.timing == "acoustic":
            out[:, self.ref_channel] += self._played_chirp * self.level
        if self.timing == "loopback":
            out[:, self.loopback_out] = self._played_sweep * gain
        return out

    def _n_out(self, channels: list[int]) -> int:
        used = list(channels) + [self.ref_channel] + ([self.loopback_out] if self.loopback_out is not None else [])
        return max(2, max(used) + 1)

    def _take(self, channel: int, gain: float, n_out: int) -> dict[str, Any]:
        rec = self.io.play_record(self._schedule(channel, gain, n_out))
        mic = rec[:, 0]
        h = deconvolve(mic, self._played_sweep * gain, self.N, self.f1, self.f2, self.fs) * 1.0
        idx, pol = _onset(h, (max(self.f1, 200.0), min(self.f2, 16000.0)), self.fs, self.search)
        t_band = (CHIRP[0], CHIRP[1])
        idx_t, _ = _onset(h, t_band, self.fs, self.search)
        if self.timing == "acoustic":
            hc = deconvolve(mic, self._played_chirp * self.level, self.N, CHIRP[0], CHIRP[1], self.fs)
            ref, _ = _onset(hc, t_band, self.fs, self.search)
            arrival = (idx_t - ref) / self.fs
        elif self.timing == "loopback":
            hl = deconvolve(rec[:, self.loopback_in], self._played_sweep * gain, self.N, self.f1, self.f2, self.fs)
            ref = float(np.argmax(np.abs(hl[:self.search])))
            arrival = (idx_t - ref) / self.fs
        else:
            arrival = idx_t / self.fs
        start = int(round(idx)) - int(IR_PRE_S * self.fs)
        seg = _segment(h, start, self.n_ir)
        H1 = _spectrum(seg, self.n_fft)
        return {"h": h, "idx": idx, "start": start, "pol": pol, "arrival": arrival, "seg": seg, "H1": H1,
                "peak": float(20 * math.log10(max(np.max(np.abs(mic)), 1e-12)))}

    def _on_grid(self, H: np.ndarray) -> np.ndarray:
        mag = np.abs(H)
        return np.interp(self.grid, self.fft_f, mag)

    def _harmonics(self, tk: dict[str, Any], hn: np.ndarray | None = None) -> dict[int, np.ndarray]:
        """Level of each harmonic re the fundamental. With hn (the silent take's deconvolution), points
        where a harmonic is not HARMONIC_MARGIN_DB above the noise in the same window are NaN:
        that would be noise, not distortion."""
        L = math.log(self.f2 / self.f1)
        dt = {k: self.T * math.log(k) / L for k in (1, *HARMONICS)}
        dt[1] = 0.0
        H1 = self._on_grid(tk["H1"])
        out = {}
        for k in HARMONICS:
            n_k = int(min(IR_S, 0.9 * (dt[k] - dt[k - 1])) * self.fs)
            start = tk["start"] - int(round(dt[k] * self.fs))
            Hk = _spectrum(_segment(tk["h"], start, n_k), self.n_fft)
            mk = np.interp(k * self.grid, self.fft_f, np.abs(Hk), right=np.nan)
            ratio = mk / np.maximum(H1, 1e-15)
            ratio[k * self.grid > self.f2] = np.nan
            if hn is not None:
                Nk = np.abs(_spectrum(_segment(hn, start, n_k), self.n_fft)) ** 2
                # noise power, smoothed over 1/3 octave so the comparison is not bin-by-bin luck
                floor = np.sqrt(np.interp(np.log(k * self.grid), np.log(np.array(THIRD_OCTAVES)),
                                          _band_power(Nk, self.fft_f)))
                sm = np.sqrt(np.interp(np.log(k * self.grid), np.log(np.array(THIRD_OCTAVES)),
                                       _band_power(np.abs(Hk) ** 2, self.fft_f)))
                ratio[sm < floor * 10 ** (HARMONIC_MARGIN_DB / 20)] = np.nan
            out[k] = 20 * np.log10(np.maximum(ratio, 1e-12))
        return out

    # the whole procedure -------------------------------------------------------------------
    def run(self, channels: list[int], repeats: int = 3, linearity: bool = True, progress=None) -> FieldResult:
        say = progress or (lambda *_: None)
        n_out = self._n_out(channels)
        fs = self.fs
        say("noise floor (silent take)")
        rec0 = self.io.play_record(np.zeros((self.n, n_out)))
        hn = deconvolve(rec0[:, 0], self._played_sweep * self.level, self.N, self.f1, self.f2, fs)
        noise_seg = {}

        results: dict[int, ChannelResult] = {}
        cal = self.mic_cal.correction_db(self.grid) if self.mic_cal else 0.0
        for ch in channels:
            takes = []
            for r in range(repeats):
                say(f"output {ch}: take {r + 1} of {repeats}")
                takes.append(self._take(ch, self.level, n_out))
            dbs = [20 * np.log10(np.maximum(self._on_grid(t["H1"]), 1e-15)) - cal for t in takes]
            last = takes[-1]
            harm = self._harmonics(last, hn)
            thd = 100 * np.sqrt(np.nansum([10 ** (harm[k] / 10) for k in HARMONICS], axis=0))   # harmonics in range
            thd[np.isnan(harm[2]) & np.isnan(harm[3])] = np.nan          # nothing above the noise
            nseg = _segment(hn, last["start"], self.n_ir)
            noise_seg[ch] = nseg
            Ps = _band_power(np.abs(last["H1"]) ** 2, self.fft_f)
            Pn = _band_power(np.abs(_spectrum(nseg, self.n_fft)) ** 2, self.fft_f)
            results[ch] = ChannelResult(
                channel=ch, db=10 * np.log10(np.mean([10 ** (d / 10) for d in dbs], axis=0)), db_takes=dbs,
                complex_h=np.interp(self.grid, self.fft_f, last["H1"].real) + 1j * np.interp(self.grid, self.fft_f, last["H1"].imag),
                arrival_ms=[1000 * t["arrival"] for t in takes], polarity=[t["pol"] for t in takes],
                harmonics_db=harm, thd_pct=thd, snr_bands_db=10 * np.log10(Ps / np.maximum(Pn, 1e-30)),
                peak_dbfs=max(t["peak"] for t in takes), ir=last["seg"])
        noise_bands = 10 * np.log10(np.maximum(
            _band_power(np.abs(_spectrum(next(iter(noise_seg.values())), self.n_fft)) ** 2, self.fft_f), 1e-30))

        lin = None
        if linearity:
            ch = channels[0]
            say(f"output {ch}: linearity take ({LINEARITY_STEP_DB:.0f} dB quieter)")
            q = self._take(ch, self.level * 10 ** (-LINEARITY_STEP_DB / 20), n_out)
            dq = 20 * np.log10(np.maximum(self._on_grid(q["H1"]), 1e-15)) - cal
            band = self._good_band(results[ch])
            lin = float(np.median(np.abs(dq[band] - results[ch].db[band]))) if band.any() else None

        res = FieldResult(fs=fs, freqs=self.grid, timing=self.timing, level_dbfs=self.level_dbfs,
                          sweep=(self.f1, self.f2, self.T), device=getattr(self.io, "describe", lambda: "")(),
                          channels=results, noise_bands_db=noise_bands, linearity_db=lin,
                          mic_cal=(f"serial {self.mic_cal.serial}" if self.mic_cal and self.mic_cal.serial else
                                   ("applied" if self.mic_cal else None)))
        res.checks = self._checks(res, repeats)
        return res

    def _good_band(self, r: ChannelResult) -> np.ndarray:
        """Grid points where the speaker plays (within 20 dB of its 1/3-octave-smoothed maximum) and SNR is fine."""
        sm = smooth_db(self.grid, r.db, 3)
        snr = np.interp(self.grid, THIRD_OCTAVES, np.nan_to_num(r.snr_bands_db, nan=-99))
        return (sm >= sm.max() - 20) & (snr >= SNR_OK_DB) & (self.grid >= 100) & (self.grid <= 12000)

    def _checks(self, res: FieldResult, repeats: int) -> list[tuple[str, bool, str]]:
        out = []
        peaks = {c: r.peak_dbfs for c, r in res.channels.items()}
        hi = max(peaks.values())
        lo = min(peaks.values())
        out.append(("level", hi < -1.0 and lo > -50.0,
                    f"recording peaks {lo:.1f} to {hi:.1f} dBFS (want below −1 dBFS: no clipping; above −50 dBFS: enough signal)"))
        for c, r in res.channels.items():
            band = (np.array(THIRD_OCTAVES) >= 200) & (np.array(THIRD_OCTAVES) <= 8000)
            plays = r.snr_bands_db[band]
            good = np.nanmedian(plays)
            out.append((f"snr-{c}", bool(good >= SNR_OK_DB),
                        f"output {c}: median SNR {good:.0f} dB over 200 Hz–8 kHz (want ≥ {SNR_OK_DB:.0f} dB)"))
            if repeats > 1:
                g = self._good_band(r)
                spread = float(np.max(np.ptp(np.array([smooth_db(self.grid, d, 3) for d in r.db_takes])[:, g], axis=0))) if g.any() else float("nan")
                arr = float(np.ptp(r.arrival_ms)) * 1000
                ok_t = self.timing == "none" or arr <= 1e6 / self.fs * 1.01
                out.append((f"repeat-{c}", bool(spread <= REPEAT_OK_DB and ok_t),
                            f"output {c}: takes agree within {spread:.2f} dB (want ≤ {REPEAT_OK_DB}); arrival spread "
                            f"{arr:.0f} µs" + (" (no timing reference: this is the sound card's latency changing)"
                                                if self.timing == "none" else f" (want ≤ one sample, {1e6 / self.fs:.0f} µs)")))
            pols = set(r.polarity)
            out.append((f"polarity-{c}", len(pols) == 1,
                        f"output {c}: polarity {'+' if r.polarity[0] > 0 else '−'} in every take" if len(pols) == 1
                        else f"output {c}: polarity changes between takes (too little signal in 300 Hz–3 kHz?)"))
        if res.linearity_db is not None:
            out.append(("linearity", res.linearity_db <= LINEARITY_OK_DB,
                        f"a take {LINEARITY_STEP_DB:.0f} dB quieter differs by {res.linearity_db:.2f} dB (want ≤ {LINEARITY_OK_DB}); "
                        "more means automatic gain control, noise suppression or compression in the recording path"))
        return out


# --------------------------------------------------------------------------- hand-off and reports

def to_measurement_set(res: FieldResult, slots: dict[int, str], seat: str = "driver",
                       pos: tuple[float, float, float] = (0.0, 0.0, 0.0), base_s: float = 0.010) -> MeasurementSet:
    """The hub's MeasurementSet from real takes, so the calibration solver can use them unchanged.

    Arrival times are relative to the timing reference plus base_s (all positive); the response's
    phase is re-referenced to that common clock."""
    grid = log_grid()
    H, arr, pol, snr = {}, {}, {}, {}
    for c, slot in slots.items():
        r = res.channels[c]
        t = float(np.median(r.arrival_ms)) / 1000 + base_s
        Hc = np.interp(grid, res.freqs, r.complex_h.real, left=0, right=0) + 1j * np.interp(grid, res.freqs, r.complex_h.imag, left=0, right=0)
        H[slot] = (Hc * np.exp(-2j * math.pi * grid * (t - IR_PRE_S)))[None, :].astype(np.complex64)
        arr[slot] = np.array([t])
        pol[slot] = np.array([r.polarity[-1]])
        snr[slot] = np.array([float(np.nanmedian(r.snr_bands_db))])
    return MeasurementSet(fs=res.fs, freqs=grid, mics=[Mic(seat, 0, pos)], H=H, arrival_s=arr, polarity=pol,
                          snr_db=snr, cabin=None, notes={"source": "field", "device": res.device, "timing": res.timing})


def write_report(res: FieldResult, out_dir: str | Path, names: dict[int, str] | None = None) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    names = names or {}
    nm = lambda c: names.get(c, f"output {c}")  # noqa: E731
    js = out / "measurement.json"
    js.write_text(json.dumps(res.as_dict(), indent=1), encoding="utf-8")
    rel = res.relative_arrival_ms()
    lines = ["# Field measurement", "",
             f"- Device: {res.device}", f"- Sweep: {res.sweep[0]:.0f} Hz – {res.sweep[1]:.0f} Hz, {res.sweep[2]:.1f} s at "
             f"{res.level_dbfs:.0f} dBFS", f"- Timing reference: {res.timing}",
             f"- Microphone calibration: {res.mic_cal or 'none (a laptop microphone has its own colouration)'}", "",
             f"**{'All checks pass' if res.passed else 'Some checks fail'}**", "", "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d} |" for n, ok, d in res.checks]
    lines += ["", "| Output | Arrival (ms)" + (" re reference" if res.timing == "acoustic" else "") +
              " | Polarity | THD at 1 kHz | H2 / H3 at 1 kHz | Peak (dBFS) |", "|---|---|---|---|---|---|"]
    i1k = int(np.argmin(abs(res.freqs - 1000)))
    fmt = lambda v, u: "below noise" if not np.isfinite(v) else f"{v:.1f}{u}"  # noqa: E731
    for c, r in res.channels.items():
        lines.append(f"| {nm(c)} | {rel[c]:.3f} | {'+' if r.polarity[-1] > 0 else '−'} | "
                     f"{'below noise' if not np.isfinite(r.thd_pct[i1k]) else f'{r.thd_pct[i1k]:.2f} %'} | "
                     f"{fmt(r.harmonics_db[2][i1k], ' dB')} / {fmt(r.harmonics_db[3][i1k], ' dB')} | {r.peak_dbfs:.1f} |")
    md = out / "measurement.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    files = [md, js]
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return files
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    for c, r in res.channels.items():
        ax[0].semilogx(res.freqs, smooth_db(res.freqs, r.db, 6), lw=1.6, label=nm(c))
        thd = 20 * np.log10(np.maximum(r.thd_pct, 1e-6) / 100)        # NaN (below noise) leaves a gap
        ax[1].semilogx(res.freqs, thd, lw=1.2, label=nm(c))
    top = max(float(np.nanmax(smooth_db(res.freqs, r.db, 6))) for r in res.channels.values())
    ax[0].semilogx(THIRD_OCTAVES, res.noise_bands_db, "k--", lw=1, label="noise floor (same processing)")
    floor = min(top - 60, float(np.nanmin(res.noise_bands_db)) - 6)
    ax[0].set(xlim=(20, 20000), ylim=(floor, top + 6), xlabel="Hz", ylabel="dB re full scale (1/6 octave)",
              title="Frequency response at the microphone")
    ax[1].set(xlim=(20, res.sweep[1] / 2), ylim=(-80, 0), xlabel="fundamental Hz", ylabel="dB re fundamental",
              title="Harmonic distortion H2–H5 (gaps: below the noise)")
    for a in ax:
        a.grid(True, which="both", alpha=0.25)
        a.legend(fontsize=8)
    fig.tight_layout()
    png = out / "measurement.png"
    fig.savefig(png, dpi=110)
    plt.close(fig)
    return [*files, png]
