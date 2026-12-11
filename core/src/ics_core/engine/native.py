"""Native graph processor (C++, core/native/ics_dsp.cpp) and the arithmetic of real DSP chips.

The Python processor (processor.py) is the reference: float64, 512-sample blocks, simple to
read and check. A product runs the same graph on a DSP chip or an automotive SoC with:

- **Smaller blocks.** 32–64 samples (0.7–1.3 ms) or sample by sample, so that the whole chain
  from input to amplifier stays inside a few milliseconds. Python's per-block overhead makes
  that impossible here; the C++ core does a 64-sample block of the full 20-speaker graph in a
  few microseconds per speaker.
- **Shorter words.** 32-bit float (ARM, SHARC) or fixed point (SigmaDSP: 8.24 in 32 bits, 5.23
  in 28 bits). Rounding inside a recursive filter is fed back through the poles. A low,
  narrow filter at 48 kHz has poles very close to the unit circle, so its round-off noise is
  amplified by a large factor, and its coefficients need many bits to be represented: the
  classic low-frequency problem of audio IIR filters [Jackson1970], [Dattorro1988].
  The structure matters as much as the word length: direct form II (transposed) stores
  internal states that can be much larger than the signal; direct form I stores only past
  inputs and outputs, and with a wide accumulator rounds once per output sample.

ARITHMETIC lists the modes; `precision_report()` measures each speaker's error against the
float64 reference: noise floor, coefficient error, and limit cycles with no input.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

CORE = Path(__file__).resolve().parents[3]                 # .../core
SOURCE = CORE / "native" / "ics_dsp.cpp"
BUILD = CORE / "build"
LIB = BUILD / ("ics_dsp.dll" if os.name == "nt" else "libics_dsp.dylib" if platform.system() == "Darwin" else "libics_dsp.so")

PROGRAM_VERSION = 2

ARITHMETIC = {
    "f64": (0, "64-bit float, direct form II transposed (reference)"),
    "f32-df2t": (1, "32-bit float, direct form II transposed"),
    "f32-df1": (2, "32-bit float, direct form I"),
    "q8.24": (3, "fixed 8.24 (32-bit), direct form I, 64-bit accumulator"),
    "q5.23": (4, "fixed 5.23 (28-bit), direct form I, 64-bit accumulator"),
    "q8.24-ef": (5, "fixed 8.24, direct form I, 64-bit accumulator, 2nd-order error feedback"),
    "q5.23-ef": (6, "fixed 5.23, direct form I, 64-bit accumulator, 2nd-order error feedback"),
}


class NativeUnavailable(RuntimeError):
    pass


# ---- build ------------------------------------------------------------------------------------------

def _vcvars() -> str | None:
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if vswhere.exists():
        r = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-find",
                            r"VC\Auxiliary\Build\vcvars64.bat"], capture_output=True, text=True, check=False)
        found = [x for x in r.stdout.splitlines() if x.strip()]
        if found:
            return found[0]
    return None


def build(force: bool = False) -> Path:
    """Compile the native library if it is missing or older than its source. Returns its path."""
    if LIB.exists() and not force and LIB.stat().st_mtime >= SOURCE.stat().st_mtime:
        return LIB
    BUILD.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        vc = _vcvars()
        if vc is None:
            raise NativeUnavailable("no C++ compiler: install Visual Studio Build Tools (C++ workload)")
        obj = BUILD / "ics_dsp.obj"
        cmd = (f'call "{vc}" >nul && cl /nologo /O2 /fp:precise /EHsc /std:c++17 /LD "{SOURCE}" '
               f'/Fo"{obj}" /Fe"{LIB}" /link /NOLOGO')
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=False)
    else:
        cxx = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
        if cxx is None:
            raise NativeUnavailable("no C++ compiler (c++, g++ or clang++) on PATH")
        r = subprocess.run([cxx, "-O2", "-ffp-contract=off", "-std=c++17", "-shared", "-fPIC", str(SOURCE), "-o", str(LIB)],
                           capture_output=True, text=True, check=False)
    if r.returncode != 0 or not LIB.exists():
        raise NativeUnavailable(f"build failed: {(r.stdout + r.stderr).strip()[-600:]}")
    return LIB


_lib: ctypes.CDLL | None = None


def load(build_if_needed: bool = True) -> ctypes.CDLL:
    global _lib
    if _lib is not None:
        return _lib
    path = build() if build_if_needed else LIB
    if not path.exists():
        raise NativeUnavailable(f"{path} is not built (run: ics-core native)")
    lib = ctypes.CDLL(str(path))
    dp = ctypes.POINTER(ctypes.c_double)
    lib.ics_create.argtypes = [dp, ctypes.c_int, ctypes.c_int]
    lib.ics_create.restype = ctypes.c_void_p
    lib.ics_process.argtypes = [ctypes.c_void_p, dp, dp, ctypes.c_int]
    lib.ics_process.restype = ctypes.c_int
    lib.ics_destroy.argtypes = [ctypes.c_void_p]
    lib.ics_destroy.restype = None
    lib.ics_version.restype = ctypes.c_int
    if lib.ics_version() != PROGRAM_VERSION:
        raise NativeUnavailable(f"{path} is version {lib.ics_version()}, expected {PROGRAM_VERSION}: rebuild (ics-core native)")
    _lib = lib
    return lib


def available() -> str | None:
    """None if the native core can be used here, else why not."""
    try:
        load()
        return None
    except (NativeUnavailable, OSError) as exc:
        return str(exc)


# ---- graph to program -------------------------------------------------------------------------------

def _coefs(stages: list[dict[str, Any]]) -> list[float]:
    rows = [(b["b0"], b["b1"], b["b2"], b["a1"], b["a2"]) for st in stages for b in st["biquads"]]
    return [float(len(rows))] + [float(v) for r in rows for v in r]


def compile_program(graph: dict[str, Any], preset: str | None = None, max_block: int = 4096) -> np.ndarray:
    """The graph as the flat program ics_dsp.cpp executes (see the layout in its header)."""
    import json

    preset = preset or graph["presets"][-1]
    channels = list(graph["virtualChannels"])
    buses = list(dict.fromkeys(list(graph["busOrder"]) + [e["dst"] for e in graph["edges"]] + [o["src"] for o in graph["outputs"]]))
    bi = {b: i for i, b in enumerate(buses)}
    db = lambda x: 10 ** (x / 20)  # noqa: E731
    p: list[float] = [PROGRAM_VERSION, graph["sampleRate"], len(channels), len(buses), len(graph["outputs"]), max_block]
    p += _coefs(graph["master"]["filters"])
    ins = [e for e in graph["edges"] if e["src"].startswith("v:")]
    p.append(len(ins))
    for e in ins:
        p += [channels.index(e["src"][2:]), bi[e["dst"]], db(e["gainDb"])] + _coefs(e["filters"])
    # redirects: one filter per (source, filter set), shared by its targets, in bus order (as processor.py)
    shared: dict[tuple[str, str], tuple[list, list]] = {}
    for e in graph["edges"]:
        if e["src"].startswith("g:"):
            key = (e["src"], json.dumps(e["filters"], sort_keys=True))
            shared.setdefault(key, (e["filters"], []))[1].append((e["dst"], db(e["gainDb"])))
    groups = [(src, f, t) for src in graph["busOrder"] for (s, _), (f, t) in shared.items() if s == src]
    p.append(len(groups))
    for src, filters, targets in groups:
        p += [bi[src]] + _coefs(filters) + [len(targets)]
        for dst, g in targets:
            p += [bi[dst], g]
    for o in graph["outputs"]:
        pr = o["presets"][preset]
        # FIR stages: a one-tap FIR is a pure delay and joins the output delay; the rest are
        # convolved together into one FIR (linear-phase crossovers)
        delay, fir = int(pr["delaySamples"]), np.ones(1)
        for st in o["filters"]:
            taps = st.get("fir")
            if not taps:
                continue
            taps = np.asarray(taps, dtype=float)
            nz = np.flatnonzero(taps)
            if len(nz) == 1 and taps[nz[0]] == 1.0:
                delay += int(nz[0])
            else:
                fir = np.convolve(fir, taps)
        p += [bi.get(o["src"], -1), db(pr["gainDb"]) * o["polarity"], delay]
        p += _coefs(o["filters"] + o.get("eq", []) + pr.get("eq", []))
        p += [0.0] if len(fir) == 1 and fir[0] == 1.0 else [float(len(fir))] + [float(v) for v in fir]
    return np.asarray(p, dtype=np.float64)


class NativeProcessor:
    """Same interface as processor.GraphProcessor, run by the C++ core in a chosen arithmetic."""

    def __init__(self, graph: dict[str, Any], preset: str | None = None, arithmetic: str = "f64", max_block: int = 4096) -> None:
        if arithmetic not in ARITHMETIC:
            raise ValueError(f"unknown arithmetic {arithmetic!r}; one of {list(ARITHMETIC)}")
        self._lib = load()
        self.graph = graph
        self.preset = preset or graph["presets"][-1]
        self.arithmetic = arithmetic
        self.channels = list(graph["virtualChannels"])
        self.output_ids = [o["id"] for o in graph["outputs"]]
        self.fs = int(graph["sampleRate"])
        self.max_block = max_block
        prog = compile_program(graph, self.preset, max_block)
        self._h = self._lib.ics_create(prog.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), len(prog), ARITHMETIC[arithmetic][0])
        if not self._h:
            raise ValueError("native core refused the program")

    @property
    def n_outputs(self) -> int:
        return len(self.output_ids)

    def process(self, x: np.ndarray) -> np.ndarray:
        x = np.ascontiguousarray(x, dtype=np.float64)
        if x.shape[0] != len(self.channels):
            raise ValueError(f"expected {len(self.channels)} input channels, got {x.shape[0]}")
        n = x.shape[1]
        out = np.empty((len(self.output_ids), n))
        dp = ctypes.POINTER(ctypes.c_double)
        for s in range(0, n, self.max_block):
            m = min(self.max_block, n - s)
            xi = np.ascontiguousarray(x[:, s:s + m])
            yo = np.empty((len(self.output_ids), m))
            if self._lib.ics_process(self._h, xi.ctypes.data_as(dp), yo.ctypes.data_as(dp), m) != 0:
                raise RuntimeError("native process failed")
            out[:, s:s + m] = yo
        return out

    def close(self) -> None:
        if getattr(self, "_h", None):
            self._lib.ics_destroy(self._h)
            self._h = None

    def __del__(self) -> None:          # pragma: no cover - interpreter shutdown order
        try:
            self.close()
        except Exception:
            pass


# ---- precision analysis -----------------------------------------------------------------------------

def _rms_db(x: np.ndarray) -> float:
    return 10 * np.log10(float(np.mean(np.square(x))) + 1e-30)


def precision_report(graph: dict[str, Any], preset: str | None = None, seconds: float = 2.0,
                     modes: tuple[str, ...] = ("f32-df2t", "f32-df1", "q8.24", "q5.23", "q8.24-ef", "q5.23-ef"), seed: int = 0) -> dict[str, Any]:
    """Each speaker's error against float64, per arithmetic, for a quiet music-like signal.

    Input: pink noise at -40 dBFS on every channel (quiet passages are where round-off shows),
    then 0.5 s of digital silence to catch limit cycles (a recursive filter that keeps
    oscillating at a tiny level after its input stops).
    """
    from .runtime import TestSignal

    fs = int(graph["sampleRate"])
    chans = tuple(graph["virtualChannels"])
    src = TestSignal("pink", chans, level_dbfs=-40.0, seed=seed)
    n = int(seconds * fs) // 512 * 512
    blocks = [src.read(512) for _ in range(n // 512)]
    x = np.stack([np.concatenate([b[c] for b in blocks]) for c in chans])
    tail = int(0.5 * fs)
    x = np.concatenate([x, np.zeros((len(chans), tail))], axis=1)
    ref = NativeProcessor(graph, preset, "f64").process(x)
    settle = int(0.25 * fs)
    ids = [o["id"] for o in graph["outputs"]]
    kinds = {o["id"]: o["module"]["kind"] for o in graph["outputs"]}
    lowest = {}
    for o in graph["outputs"]:
        pr = o["presets"][preset or graph["presets"][-1]]
        fcs = [st.get("fcHz") for st in o["filters"] + o.get("eq", []) + pr.get("eq", []) if st.get("fcHz")]
        lowest[o["id"]] = min(fcs) if fcs else None
    out: dict[str, Any] = {"signal": "pink noise -40 dBFS, then 0.5 s silence", "outputs": ids, "kinds": kinds,
                           "lowestFcHz": lowest, "modes": {}}
    for m in modes:
        y = NativeProcessor(graph, preset, m).process(x)
        err = y - ref
        rows = {}
        for i, oid in enumerate(ids):
            sig = _rms_db(ref[i, settle:-tail])
            noise = _rms_db(err[i, settle:-tail])
            idle = float(np.max(np.abs(y[i, -tail // 2:])))
            rows[oid] = {"signalDb": round(sig, 1), "errorDb": round(noise, 1), "snrDb": round(sig - noise, 1),
                         "idlePeakDb": round(20 * np.log10(idle + 1e-30), 1)}
        out["modes"][m] = rows
    return out


def coefficient_error_db(graph: dict[str, Any], arithmetic: str, preset: str | None = None,
                         freqs: np.ndarray | None = None) -> dict[str, float]:
    """Largest change of each output's filter response, within 30 dB of its peak (its pass band and
    the crossover region), when its coefficients are rounded to the format. Deep in the stop band a
    0.1 dB change of a -60 dB response is inaudible, so it is not counted."""
    from ..dsp import Biquad, response

    f = np.geomspace(15, 20000, 400) if freqs is None else freqs
    fs = int(graph["sampleRate"])
    frac = {"f64": None, "f32-df2t": "f32", "f32-df1": "f32", "q8.24": 24, "q5.23": 23,
            "q8.24-ef": 24, "q5.23-ef": 23}[arithmetic]
    res = {}
    for o in graph["outputs"]:
        pr = o["presets"][preset or graph["presets"][-1]]
        stages = o["filters"] + o.get("eq", []) + pr.get("eq", [])
        rows = np.array([[b["b0"], b["b1"], b["b2"], 1.0, b["a1"], b["a2"]] for st in stages for b in st["biquads"]])
        if not len(rows):
            res[o["id"]] = 0.0
            continue
        if frac is None:
            q = rows
        elif frac == "f32":
            q = rows.astype(np.float32).astype(np.float64)
        else:
            q = np.round(rows * 2.0 ** frac) / 2.0 ** frac
        h0 = np.abs(response([Biquad(r[0], r[1], r[2], r[4], r[5]) for r in rows], f, fs))
        h1 = np.abs(response([Biquad(r[0], r[1], r[2], r[4], r[5]) for r in q], f, fs))
        passband = h0 >= np.max(h0) * 10 ** (-30 / 20)          # where the speaker actually plays
        res[o["id"]] = float(np.max(np.abs(20 * np.log10((h1[passband] + 1e-15) / (h0[passband] + 1e-15)))))
    return res


def timing(graph: dict[str, Any], preset: str | None = None, arithmetic: str = "f32-df1",
           blocks: tuple[int, ...] = (32, 64, 128), repeats: int = 400) -> dict[str, Any]:
    """Time per block of the whole graph on the native core, against the block's real-time budget."""
    import time

    rng = np.random.default_rng(0)
    res = {}
    for n in blocks:
        p = NativeProcessor(graph, preset, arithmetic, max_block=n)
        x = rng.standard_normal((len(p.channels), n)) * 0.05
        for _ in range(20):
            p.process(x)
        t0 = time.perf_counter()
        for _ in range(repeats):
            p.process(x)
        dt = (time.perf_counter() - t0) / repeats
        budget = n / p.fs
        res[str(n)] = {"us": round(dt * 1e6, 1), "budgetUs": round(budget * 1e6, 1), "loadPct": round(dt / budget * 100, 2),
                       "latencyMs": round(2 * budget * 1000, 2)}
        p.close()
    return {"arithmetic": arithmetic, "outputs": len(graph["outputs"]), "blocks": res,
            "note": "per block, including ctypes call overhead; latency = input + output buffer (2 blocks)"}
