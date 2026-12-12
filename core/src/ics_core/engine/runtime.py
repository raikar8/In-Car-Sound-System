"""Real-time engine: sources -> upmix -> graph -> safety -> outputs, with live graph swaps.

Threading: the audio backend calls Engine.render() from its own thread. Everything else
(swap, preset, volume, mute, monitor taps) is called from other threads and only exchanges
whole objects under a lock, so render() never waits on slow work: new graphs are compiled
and safety-checked before they are handed over.

Bench safety, in this order:
- A graph is refused unless check_protection() passes (no bass into small drivers).
- Graph and preset changes cross-fade (default 60 ms) instead of switching abruptly, so a
  topology change cannot produce a click or a burst through a tweeter.
- Volume changes ramp per block. Mute ramps to silence.
- Gain staging: the input is scaled by the graph's worst-case gain, so EQ boosts and bass sums
  cannot overload the DSP, and a cut-only tune is not needlessly quiet (engine/dynamics.py).
- Per output: a 6 ms look-ahead limiter (sample peak -1.5 dBFS and predicted cone excursion
  below 90% of xmax) and a thermal limiter (power vs the driver's rating over its coil and
  magnet time constants). A soft clipper at -1 dBFS stays as the last backstop; its
  activations are counted as clips.
- Start-up begins muted and fades in.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from scipy.signal import butter, sosfilt, tf2sos

from .alerts import AlertMixer, outputs_from_graph
from .cascade import SwitchableCascade
from .dynamics import Headroom, OutputDynamics, OutputStatus, headroom
from .fastfilt import new_state, sosfilt_rows
from .processor import GraphError, GraphProcessor, check_protection
from .upmix import SpatialUpmix, demo_scene

LIMIT_DBFS = -1.0


# ---- sources ----------------------------------------------------------------------------------

class Source(Protocol):
    def read(self, n: int) -> dict[str, np.ndarray]:
        """Next n samples for some virtual channels (missing channels are silent)."""


class SilenceSource:
    def read(self, n: int) -> dict[str, np.ndarray]:
        return {}


class TestSignal:
    """Pink noise, a sine or silence on chosen virtual channels.

    Pink noise is the standard tuning signal: equal energy per octave, like music on average.
    correlated=True plays the same noise on every channel (a phantom image); False plays
    independent noise per channel (like a diffuse, decorrelated mix).
    """

    def __init__(self, kind: str = "pink", channels: tuple[str, ...] = ("FL", "FR"), level_dbfs: float = -20.0,
                 freq_hz: float = 1000.0, fs: int = 48000, correlated: bool = False, seed: int = 0) -> None:
        if kind not in ("pink", "sine", "silence"):
            raise ValueError(f"unknown test signal {kind!r}")
        self.kind, self.channels, self.fs, self.freq = kind, tuple(channels), fs, freq_hz
        self.gain = 10 ** (level_dbfs / 20)
        self.correlated = correlated
        self._rng = np.random.default_rng(seed)
        self._phase = 0.0
        # 3-pole/3-zero "pinking" filter [SmithSASP]: within about 0.3 dB of
        # -3 dB/octave over the audio band at 44.1-48 kHz.
        self._pink_sos = tf2sos([0.049922035, -0.095993537, 0.050612699, -0.004408786],
                                [1.0, -2.494956002, 2.017265875, -0.522189400])
        impulse = np.zeros(1 << 16)
        impulse[0] = 1.0
        self._pink_norm = 1.0 / float(np.sqrt(np.sum(sosfilt(self._pink_sos, impulse) ** 2)))
        n_streams = 1 if correlated else len(self.channels)
        self._pink_sos = np.ascontiguousarray(self._pink_sos, dtype=np.float64)
        self._zi = new_state(n_streams, len(self._pink_sos))

    def read(self, n: int) -> dict[str, np.ndarray]:
        if self.kind == "silence":
            return {}
        if self.kind == "sine":
            t = self._phase + 2 * np.pi * self.freq / self.fs * np.arange(n)
            self._phase = float((t[-1] + 2 * np.pi * self.freq / self.fs) % (2 * np.pi))
            s = self.gain * np.sqrt(2) * np.sin(t)
            return {ch: s for ch in self.channels}
        white = self._rng.standard_normal((self._zi.shape[0], n))
        pink = sosfilt_rows(self._pink_sos, white, self._zi)
        pink *= self.gain * self._pink_norm          # RMS = requested level
        if self.correlated:
            return {ch: pink[0] for ch in self.channels}
        return {ch: pink[i] for i, ch in enumerate(self.channels)}


class FileSource:
    """An audio file, looped. Stereo goes through the upmix; multichannel maps to the bed.

    WAV/FLAC channel positions come from the file's channel mask; Dolby Digital, Dolby Digital
    Plus and TrueHD are decoded with FFmpeg (media.py).
    """

    def __init__(self, path: str | Path, fs: int = 48000, upmix: str = "matrix", loop: bool = True,
                 bed_order: tuple[str, ...] | None = None, cache_dir: str | Path | None = None) -> None:
        from ..media import load, to_bed

        data, labels, self.info = load(path, fs, cache_dir)
        if bed_order:
            labels = list(bed_order[: data.shape[0]])
        self.data, self.fs, self.loop, self.pos = data, fs, loop, 0
        self.upmix = Upmix(upmix, fs) if data.shape[0] <= 2 else None
        self.labels = labels
        if self.upmix is None:
            _, notes = to_bed(data[:, :1], labels)
            self.info.notes += [x for x in notes if x not in self.info.notes]
        self.info.layout = self.info.layout or f"{data.shape[0]} ch"

    def read(self, n: int) -> dict[str, np.ndarray]:
        from ..media import to_bed

        total = self.data.shape[1]
        idx = (self.pos + np.arange(n)) % total if self.loop else np.clip(self.pos + np.arange(n), 0, total - 1)
        block = self.data[:, idx]
        if not self.loop and self.pos + n > total:
            block[:, max(total - self.pos, 0):] = 0
        self.pos = (self.pos + n) % total if self.loop else self.pos + n
        if self.upmix is not None:
            left = block[0]
            right = block[1] if block.shape[0] > 1 else block[0]
            return self.upmix(left, right)
        return to_bed(block, self.labels)[0]


class SceneSource:
    """A stereo test scene with known positions (voice centre, string left, shaker right, room), upmixed."""

    def __init__(self, fs: int = 48000, upmix: str = "spatial", level_dbfs: float = -18.0) -> None:
        self.data = demo_scene(fs) * 10 ** ((level_dbfs + 18.0) / 20)
        self.upmix = Upmix(upmix, fs)
        self.pos = 0

    def read(self, n: int) -> dict[str, np.ndarray]:
        idx = (self.pos + np.arange(n)) % self.data.shape[1]
        self.pos = (self.pos + n) % self.data.shape[1]
        block = self.data[:, idx]
        return self.upmix(block[0], block[1])


class VoiceSource:
    """A centred voice (the same speech-like signal in L and R), through the chosen upmix: the signal
    of the image test, where a listener points to where the voice appears."""

    def __init__(self, fs: int = 48000, upmix: str = "stereo", level_dbfs: float = -20.0, seconds: float = 6.0) -> None:
        from .upmix import speech_like

        v = speech_like(fs, seconds, np.random.default_rng(5))
        self.data = v * 10 ** (level_dbfs / 20) / (np.sqrt(np.mean(v ** 2)) + 1e-12)
        self.upmix = Upmix(upmix, fs)
        self.pos = 0

    def read(self, n: int) -> dict[str, np.ndarray]:
        idx = (self.pos + np.arange(n)) % len(self.data)
        self.pos = (self.pos + n) % len(self.data)
        x = self.data[idx]
        return self.upmix(x, x.copy())


class Upmix:
    """Stereo to the channel bed.

    'stereo': L/R to FL/FR only.
    'matrix': a basic passive matrix: centre from the sum, surrounds and heights from the
    delayed, band-limited difference, headrests from the surrounds. It does not steer: it
    only spreads the image. Zero latency; kept for comparison.
    'spatial': direct/ambience decomposition with centre extraction (upmix.py), 5.3 ms latency.
    """

    def __init__(self, mode: str, fs: int) -> None:
        if mode not in ("stereo", "matrix", "spatial"):
            raise ValueError(f"unknown upmix {mode!r}")
        self.mode = mode
        self.spatial = SpatialUpmix(fs) if mode == "spatial" else None
        self._amb_sos = butter(2, [100, 7000], btype="band", fs=fs, output="sos")
        self._amb_zi = np.zeros((len(self._amb_sos), 2))
        self._delay = np.zeros(int(0.012 * fs))   # 12 ms: precedence keeps the image in front

    def __call__(self, left: np.ndarray, right: np.ndarray) -> dict[str, np.ndarray]:
        if self.mode == "stereo":
            return {"FL": left, "FR": right}
        if self.spatial is not None:
            return self.spatial(left, right)
        mid, side = 0.5 * (left + right), 0.5 * (left - right)
        amb, self._amb_zi = sosfilt(self._amb_sos, side, zi=self._amb_zi)
        buf = np.concatenate([self._delay, amb])
        self._delay, amb = buf[-len(self._delay):], buf[: len(amb)]
        g = 10 ** (-3 / 20)
        out = {"FL": left, "FR": right, "C": 0.35 * mid,            # centre fill only, no extraction
               "SL": g * amb, "SR": -g * amb, "BL": 0.5 * amb, "BR": -0.5 * amb,
               "TFL": 0.35 * amb, "TFR": -0.35 * amb, "TBL": 0.25 * amb, "TBR": -0.25 * amb}
        for seat_side, sign in (("L", 1.0), ("R", -1.0)):
            out[f"HR_*_{seat_side}"] = sign * 0.5 * amb
        return out


def soft_limit(y: np.ndarray, limit: float, knee: float = 0.7) -> tuple[np.ndarray, np.ndarray]:
    """Pass below knee*limit; above it, a tanh curve that approaches the limit and never exceeds it.

    Returns (limited signal, per-row flag: did the input exceed the limit).
    """
    k = knee * limit
    a = np.abs(y)
    over_rows = (a > limit).any(axis=-1)
    if not (a > k).any():
        return y, over_rows
    shaped = k + (limit - k) * np.tanh((a - k) / (limit - k))
    return np.where(a > k, np.sign(y) * shaped, y), over_rows


# ---- engine ---------------------------------------------------------------------------------------

@dataclass
class Meter:
    peak_dbfs: float = -120.0
    rms_dbfs: float = -120.0
    clips: int = 0


class Engine:
    """Owns the running graph. Thread-safe controls; render() is called by the audio backend."""

    def __init__(self, graph: dict[str, Any], preset: str | None = None, *, block: int = 512,
                 crossfade_ms: float = 60.0, volume_db: float = -12.0, tap_len: int = 8192) -> None:
        self.block = block
        self.fs = int(graph["sampleRate"])
        self._lock = threading.Lock()
        self.trim_db = 0.0                      # extra input gain (level matching), <= 0
        # Which core runs the graph: "python" (reference, float64) or a native arithmetic
        # (engine/native.py: f64, f32-df1, q8.24-ef, ...), in 64-sample blocks like a DSP chip.
        self.arithmetic = "python"
        self.native_block = 64
        # Listen to the rounding error: output (native - float64 reference) turned up by this many dB.
        self.error_listen_db: float | None = None
        self._proc = self._compile(graph, preset, self.trim_db)
        self.dynamics = OutputDynamics(self.fs, block)
        self._old: GraphProcessor | None = None
        self._fade_pos = 0
        self._fade_len = max(int(crossfade_ms / 1000 * self.fs), 1)
        self.source: Source = SilenceSource()
        self._gain = 0.0                         # start silent, ramp to the volume
        self.volume_db = volume_db
        self.muted = False
        self._limit = 10 ** (LIMIT_DBFS / 20)
        self.meters: dict[str, Meter] = {oid: Meter() for oid in self._proc.output_ids}
        self._tap_len = tap_len
        self._taps: dict[str, np.ndarray] = {oid: np.zeros(tap_len) for oid in self._proc.output_ids}
        self._out_gain: dict[str, float] = {}       # solo / mute per output (linear)
        self._out_applied: dict[str, float] = {}
        self.frames = 0
        self.cpu_load = 0.0
        self.events: list[str] = []
        self.loudness = SwitchableCascade()       # volume-dependent loudness EQ on the source channels
        # Small speakers: virtual bass on channels no speaker can play low (off: bit-transparent).
        from .bassext import VirtualBass
        self.vbass = VirtualBass(self.fs)
        self._vb_graph: int | None = None
        # Safety / priority mixer: alerts are added after the music chain, before the limiters.
        self.alerts = AlertMixer(self.fs)
        self._alert_layout: tuple[dict, tuple | None, set] = ({}, None, set())
        self._configure_alerts(self._proc.graph)

    # -- control (any thread) --
    def _compile(self, graph: dict[str, Any], preset: str | None, trim_db: float = 0.0) -> GraphProcessor:
        problems = check_protection(graph)
        if problems:
            raise GraphError("graph refused by module protection:\n  " + "\n  ".join(problems))
        if self.arithmetic == "python" or graph.get("zones"):       # zone graphs: FIRs on edges, Python core
            proc = GraphProcessor(graph, preset)
        else:
            from .native import NativeProcessor
            proc = NativeProcessor(graph, preset, self.arithmetic, max_block=self.native_block)
            if self.error_listen_db is not None:
                proc.shadow = GraphProcessor(graph, preset)         # float64 reference, same input
        proc.headroom = headroom(graph, proc.preset)
        proc.input_gain = 10 ** ((proc.headroom.pregain_db + min(trim_db, 0.0)) / 20)
        return proc

    @property
    def headroom(self) -> Headroom:
        return self._proc.headroom

    def set_virtual_bass(self, on: bool, level_db: float | None = None) -> None:
        if level_db is not None:
            self.vbass.level_db = float(np.clip(level_db, -12.0, 3.0))
        self.vbass.enabled = bool(on)

    def set_dynamic_bass(self, on: bool) -> None:
        self.dynamics.dynamic_bass = bool(on)

    def protection(self) -> dict[str, OutputStatus]:
        """Per-output limiter, excursion and thermal state (last block)."""
        return self.dynamics.status()

    @property
    def graph(self) -> dict[str, Any]:
        return self._proc.graph

    @property
    def preset(self) -> str:
        return self._proc.preset

    @property
    def output_ids(self) -> list[str]:
        return self._proc.output_ids

    def swap(self, graph: dict[str, Any] | None = None, preset: str | None = None,
             trim_db: float | None = None) -> None:
        """Cross-fade to a new graph, preset and/or input trim. Compiles and checks before touching audio."""
        graph = graph or self._proc.graph
        if preset is None or preset not in graph["presets"]:
            preset = self._proc.preset if self._proc.preset in graph["presets"] else None
        trim = self.trim_db if trim_db is None else float(trim_db)
        new = self._compile(graph, preset, trim)
        self.trim_db = trim
        with self._lock:
            self._old, self._proc, self._fade_pos = self._proc, new, 0
            for oid in new.output_ids:
                self.meters.setdefault(oid, Meter())
                self._taps.setdefault(oid, np.zeros(self._tap_len))
            self.events.append(f"{time.strftime('%H:%M:%S')} graph {graph['topologyHash'][:8]} preset {new.preset}")
        if [o.id for o in self.alerts.outputs] != new.output_ids:
            self._configure_alerts(graph)

    def set_arithmetic(self, arithmetic: str) -> None:
        """Run the graph on another core / number format (cross-faded like any graph change)."""
        from .native import ARITHMETIC
        if arithmetic != "python" and arithmetic not in ARITHMETIC:
            raise ValueError(f"unknown arithmetic {arithmetic!r}")
        old = self.arithmetic
        self.arithmetic = arithmetic
        try:
            self.swap()
        except Exception:
            self.arithmetic = old
            raise

    def set_error_listen(self, gain_db: float | None) -> None:
        """Hear only the native core's rounding error, gain_db louder (None: normal playback)."""
        self.error_listen_db = None if gain_db is None else float(gain_db)
        self.swap()

    def set_alert_layout(self, positions: dict[str, tuple], driver_ear: tuple | None,
                         exclude: set[str] | None = None) -> None:
        """Where each speaker is and where the driver sits, for routing alerts (any thread)."""
        self._alert_layout = (dict(positions), driver_ear, set(exclude or ()))
        self._configure_alerts(self._proc.graph)

    def _configure_alerts(self, graph: dict[str, Any]) -> None:
        positions, ear, exclude = self._alert_layout
        self.alerts.configure(outputs_from_graph(graph, positions), ear, exclude)

    def set_output_gains(self, gains: dict[str, float]) -> None:
        """Linear gain per output id for solo/mute; unlisted outputs play at 1. Ramped per block."""
        with self._lock:
            self._out_gain = dict(gains)

    def set_source(self, source: Source) -> None:
        with self._lock:
            self.source = source

    def taps(self) -> dict[str, np.ndarray]:
        """Copy of the last tap_len samples of every current output (for the monitor)."""
        with self._lock:
            return {oid: self._taps[oid].copy() for oid in self._proc.output_ids}

    # -- audio thread --
    def _gain_ramp(self, n: int) -> np.ndarray:
        """Smooth volume/mute changes: ~50 ms one-pole ramp, linear within the block."""
        target = 0.0 if self.muted else 10 ** (self.volume_db / 20)
        alpha = min(1.0, n / (0.05 * self.fs))
        new = self._gain + (target - self._gain) * alpha
        if abs(new - target) < 1e-5:
            new = target
        ramp = np.linspace(self._gain, new, n, endpoint=False)
        self._gain = new
        return ramp

    def _inputs(self, proc: GraphProcessor, sig: dict[str, np.ndarray], n: int) -> np.ndarray:
        x = np.zeros((len(proc.channels), n))
        for i, ch in enumerate(proc.channels):
            s = sig.get(ch)
            if s is None and ch.startswith("HR_"):
                s = sig.get(f"HR_*_{ch[-1]}")
            if s is not None:
                x[i] = s
        return x

    @staticmethod
    def _outputs_of(proc: GraphProcessor, ids: list[str]) -> list[dict[str, Any]]:
        by_id = getattr(proc, "_by_id", None)
        if by_id is None:
            by_id = proc._by_id = {o["id"]: o for o in proc.graph["outputs"]}
        return [by_id[oid] for oid in ids]

    def render(self, n: int | None = None) -> tuple[list[str], np.ndarray]:
        """Produce the next n samples for every current output. Returns (output ids, (n_out, n))."""
        t0 = time.perf_counter()
        n = n or self.block
        with self._lock:
            proc, old, source = self._proc, self._old, self.source
            fade_pos = self._fade_pos
        sig = source.read(n)
        if not self.loudness.idle and sig:
            keys = sorted(sig)
            z = self.loudness.process(np.stack([np.asarray(sig[k], dtype=np.float64) for k in keys]))
            sig = dict(zip(keys, z))
        if self.vbass.enabled and sig:
            if self._vb_graph != id(proc.graph):
                self.vbass.configure(proc.graph)
                self._vb_graph = id(proc.graph)
            sig = self.vbass.process(sig)
        xin = self._inputs(proc, sig, n) * proc.input_gain
        y = proc.process(xin)
        shadow = getattr(proc, "shadow", None)
        if shadow is not None and self.error_listen_db is not None:
            y = (y - shadow.process(xin)) * 10 ** (self.error_listen_db / 20)
        ids = proc.output_ids
        if old is not None:
            fade_in = np.clip((fade_pos + np.arange(n)) / self._fade_len, 0, 1)
            w_in = np.sin(0.5 * np.pi * fade_in)              # equal-power cross-fade
            w_out = np.cos(0.5 * np.pi * fade_in)
            y_old = old.process(self._inputs(old, sig, n) * old.input_gain)
            y = y * w_in
            for k, oid in enumerate(old.output_ids):
                if oid in ids:
                    y[ids.index(oid)] += w_out * y_old[k]
            with self._lock:
                self._fade_pos = fade_pos + n
                if self._fade_pos >= self._fade_len:
                    self._old = None

        with self._lock:
            out_gain = self._out_gain
        for k, oid in enumerate(ids):
            g_new, g_old = out_gain.get(oid, 1.0), self._out_applied.get(oid, 1.0)
            if g_new != 1.0 or g_old != 1.0:
                y[k] *= g_new if g_new == g_old else np.linspace(g_old, g_new, n, endpoint=False)
        self._out_applied = {oid: out_gain.get(oid, 1.0) for oid in ids}
        y = y * self._gain_ramp(n)
        if self.alerts.active:                    # after volume/mute/solo: alerts always play
            duck, alert = self.alerts.process(ids, n)
            y = y * duck + alert
        self.dynamics.configure(self._outputs_of(proc, ids))
        y = self.dynamics.process(y)
        y, over = soft_limit(y, self._limit)

        with self._lock:
            for k, oid in enumerate(ids):
                m = self.meters[oid]
                peak = float(np.max(np.abs(y[k]))) if n else 0.0
                rms = float(np.sqrt(np.mean(y[k] ** 2))) if n else 0.0
                m.peak_dbfs = max(20 * np.log10(peak + 1e-9), m.peak_dbfs - 0.3 * n / 512)   # peak hold with decay
                m.rms_dbfs = 0.8 * m.rms_dbfs + 0.2 * 20 * np.log10(rms + 1e-9)
                m.clips += int(over[k])
                tap = self._taps[oid]
                if n >= len(tap):
                    tap[:] = y[k, -len(tap):]
                else:
                    tap[:-n] = tap[n:]
                    tap[-n:] = y[k]
            self.frames += n
        self.cpu_load = 0.9 * self.cpu_load + 0.1 * (time.perf_counter() - t0) / (n / self.fs)
        return ids, y


def render_offline(engine: Engine, seconds: float) -> tuple[list[str], np.ndarray]:
    """Render without a device (tests, files). The output set is that of the final graph."""
    blocks = []
    ids: list[str] = []
    for _ in range(int(np.ceil(seconds * engine.fs / engine.block))):
        ids, y = engine.render()
        blocks.append((ids, y))
    final = blocks[-1][0]
    out = np.zeros((len(final), sum(b[1].shape[1] for b in blocks)))
    pos = 0
    for b_ids, y in blocks:
        for k, oid in enumerate(b_ids):
            if oid in final:
                out[final.index(oid), pos: pos + y.shape[1]] = y[k]
        pos += y.shape[1]
    return final, out
