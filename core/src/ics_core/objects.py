"""Object-based immersive audio: a channel bed plus moving objects, rendered to any layout.

This is the model behind Dolby Atmos, DTS:X, MPEG-H and the ITU Audio Definition Model
[ITU-R-BS2076], [ITU-R-BS2127]. A programme is not a fixed set of speaker feeds. It is

- a **bed**: channels mixed for fixed positions (here 7.1.4, ITU-R BS.2051 System J), and
- **objects**: mono sounds with metadata, at least a position (x, y, z) that changes over time
  and a size.

A **renderer** in the playback device turns that into feeds for the speakers that are actually
there. The same programme plays on 2.0, 5.1, 7.1 or 7.1.4, and in a car on 20+ speakers at
places no home layout has. Bed channels the layout lacks are rendered as objects fixed at their
nominal position, so nothing is lost; height falls back to the ear layer.

Panning uses room-centric ("allocentric") coordinates, as cinema and Dolby Atmos mixing do
[ITU-R-BS2127 §7.3.11]: the listening area is a cube, x from left (-1) to right (+1), y from
back (-1) to front (+1), z from ear height (0) to the ceiling (1). Speakers sit on its faces.
An object's gain on each speaker is the product of constant-power pairwise pans along z
(between layers), y (between rows of a layer) and x (between speakers of a row). Positions
mean the same place in the room for every seat, which suits a car, where no one sits in the
middle.

The demo scene ("Night drive", 32 s) is synthesized here, so it is free to use and its true
positions are known: rain on the roof (bed), a bird circling overhead, a passing vehicle from
front left to back right, a voice at the centre, bell notes bouncing around the car, a
thunder roll from behind and above, with sub-bass in the LFE channel.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# Allocentric speaker positions (x, y, z) for the bed layouts.
LAYOUTS: dict[str, dict[str, tuple[float, float, float]]] = {
    "2.0": {"FL": (-1, 1, 0), "FR": (1, 1, 0)},
    "5.1": {"FL": (-1, 1, 0), "FR": (1, 1, 0), "C": (0, 1, 0), "SL": (-1, -1, 0), "SR": (1, -1, 0)},
    "7.1": {"FL": (-1, 1, 0), "FR": (1, 1, 0), "C": (0, 1, 0), "SL": (-1, 0, 0), "SR": (1, 0, 0),
            "BL": (-1, -1, 0), "BR": (1, -1, 0)},
    "7.1.4": {"FL": (-1, 1, 0), "FR": (1, 1, 0), "C": (0, 1, 0), "SL": (-1, 0, 0), "SR": (1, 0, 0),
              "BL": (-1, -1, 0), "BR": (1, -1, 0),
              "TFL": (-1, 1, 1), "TFR": (1, 1, 1), "TBL": (-1, -1, 1), "TBR": (1, -1, 1)},
}
LFE_LAYOUTS = {"5.1", "7.1", "7.1.4"}
BED_714 = ("FL", "FR", "C", "LFE", "SL", "SR", "BL", "BR", "TFL", "TFR", "TBL", "TBR")
# WAVE_FORMAT_EXTENSIBLE storage order and mask for each layout (see media.SPEAKER_BITS)
WAV_ORDER = {"2.0": ("FL", "FR"), "5.1": ("FL", "FR", "C", "LFE", "SL", "SR"),
             "7.1": ("FL", "FR", "C", "LFE", "BL", "BR", "SL", "SR"),
             "7.1.4": ("FL", "FR", "C", "LFE", "BL", "BR", "SL", "SR", "TFL", "TFR", "TBL", "TBR")}


def _pair(v: float, a: float, b: float) -> tuple[float, float]:
    t = 0.0 if b == a else min(max((v - a) / (b - a), 0.0), 1.0)
    return math.cos(t * math.pi / 2), math.sin(t * math.pi / 2)


def _bracket(v: float, values: list[float]) -> tuple[float, float]:
    vs = sorted(set(values))
    if v <= vs[0]:
        return vs[0], vs[0]
    if v >= vs[-1]:
        return vs[-1], vs[-1]
    for a, b in zip(vs, vs[1:], strict=False):
        if a <= v <= b:
            return a, b
    return vs[-1], vs[-1]


def pan_gains(pos: tuple[float, float, float], layout: str | dict, size: float = 0.0) -> dict[str, float]:
    """Constant-power allocentric gains for one position on a layout (sum of squares = 1)."""
    spk = LAYOUTS[layout] if isinstance(layout, str) else layout
    x, y, z = (float(v) for v in pos)
    layers = sorted({p[2] for p in spk.values()})
    z0, z1 = _bracket(z, layers)
    gz = dict(zip((z0, z1), _pair(z, z0, z1), strict=False)) if z0 != z1 else {z0: 1.0}
    g = dict.fromkeys(spk, 0.0)
    for zl, wz in gz.items():
        layer = {n: p for n, p in spk.items() if p[2] == zl}
        y0, y1 = _bracket(y, [p[1] for p in layer.values()])
        gy = dict(zip((y0, y1), _pair(y, y0, y1), strict=False)) if y0 != y1 else {y0: 1.0}
        for yr, wy in gy.items():
            row = {n: p for n, p in layer.items() if p[1] == yr}
            x0, x1 = _bracket(x, [p[0] for p in row.values()])
            gx = dict(zip((x0, x1), _pair(x, x0, x1), strict=False)) if x0 != x1 else {x0: 1.0}
            for n, p in row.items():
                if p[0] in gx:
                    g[n] += wz * wy * gx[p[0]]
    if size > 0:                                   # spread: blend towards equal power everywhere
        s = min(float(size), 1.0)
        e = 1.0 / len(g)
        g = {n: math.sqrt((1 - s) * v * v + s * e) for n, v in g.items()}
    norm = math.sqrt(sum(v * v for v in g.values())) or 1.0
    return {n: v / norm for n, v in g.items()}


# ---- scene ------------------------------------------------------------------------------------------

@dataclass
class AudioObject:
    name: str
    signal: np.ndarray                              # mono, scene length (float32)
    path: list[tuple[float, float, float, float]]   # keyframes (t, x, y, z), linear in between
    size: float = 0.0
    loop_path: float | None = None                  # path repeats with this period (s)

    def position(self, t: float) -> tuple[float, float, float]:
        if self.loop_path:
            t = t % self.loop_path
        ts = [k[0] for k in self.path]
        if t <= ts[0]:
            return self.path[0][1:]
        if t >= ts[-1]:
            return self.path[-1][1:]
        i = int(np.searchsorted(ts, t)) - 1
        a, b = self.path[i], self.path[i + 1]
        u = (t - a[0]) / (b[0] - a[0])
        return tuple(a[j] + u * (b[j] - a[j]) for j in (1, 2, 3))


@dataclass
class Scene:
    fs: int
    length: int
    bed: dict[str, np.ndarray]                      # bed channel -> signal (looped if shorter than the scene)
    objects: list[AudioObject] = field(default_factory=list)
    title: str = ""

    def metadata(self, step_s: float = 0.25) -> dict:
        """Object metadata, ADM-like: positions sampled every step_s (for docs and the app)."""
        secs = self.length / self.fs
        return {"title": self.title, "fs": self.fs, "seconds": round(secs, 3), "bed": list(self.bed),
                "objects": [{"name": o.name, "size": o.size,
                             "path": [[round(t, 3), *[round(v, 3) for v in o.position(t)]]
                                      for t in np.arange(0, secs, step_s)]} for o in self.objects]}


def _bed_block(sig: np.ndarray, start: int, n: int) -> np.ndarray:
    idx = (start + np.arange(n)) % len(sig)
    return sig[idx]


def render(scene: Scene, layout: str, start: int, n: int, prev: dict | None = None) -> tuple[dict[str, np.ndarray], dict]:
    """Render samples [start, start+n) of the scene (looped) to a layout.

    prev holds the gains at the end of the last block (pass the returned dict back), so moving
    objects glide smoothly. Returns (channel -> signal, gains state).
    """
    spk = LAYOUTS[layout]
    out = {ch: np.zeros(n) for ch in spk}
    if layout in LFE_LAYOUTS:
        out["LFE"] = np.zeros(n)
    state = {}
    for ch, sig in scene.bed.items():
        x = _bed_block(sig, start, n)
        if ch == "LFE":
            if "LFE" in out:
                out["LFE"] += x
            continue
        if ch in spk:
            out[ch] += x
        else:                                       # bed channel the layout lacks: render it as an object
            for k, g in pan_gains(LAYOUTS["7.1.4"][ch], spk).items():
                if g > 1e-6:
                    out[k] += g * x
    t1 = ((start + n) % scene.length) / scene.fs
    for o in scene.objects:
        x = _bed_block(o.signal, start, n)
        g1 = pan_gains(o.position(t1), spk, o.size)
        g0 = (prev or {}).get(o.name) or pan_gains(o.position((start % scene.length) / scene.fs), spk, o.size)
        ramp = np.linspace(0.0, 1.0, n, endpoint=False)
        for k in spk:
            a, b = g0.get(k, 0.0), g1.get(k, 0.0)
            if a > 1e-6 or b > 1e-6:
                out[k] += x * (a + (b - a) * ramp)
        state[o.name] = g1
    return out, state


def render_all(scene: Scene, layout: str, block: int = 512) -> np.ndarray:
    """The whole scene as (channels in WAV_ORDER[layout], n)."""
    order = WAV_ORDER[layout]
    y = np.zeros((len(order), scene.length))
    state = None
    for s in range(0, scene.length, block):
        n = min(block, scene.length - s)
        out, state = render(scene, layout, s, n, state)
        for i, ch in enumerate(order):
            if ch in out:
                y[i, s:s + n] = out[ch]
    return y


class ObjectSource:
    """Engine source: renders a scene live. Set .layout at any time to hear it on another layout."""

    def __init__(self, scene: Scene, layout: str = "7.1.4", level_db: float = 0.0) -> None:
        if layout not in LAYOUTS:
            raise ValueError(f"unknown layout {layout!r}")
        self.scene, self.layout, self.pos = scene, layout, 0
        self.gain = 10 ** (level_db / 20)
        self._state: dict | None = None
        self._layout_now = layout

    def read(self, n: int) -> dict[str, np.ndarray]:
        if self.layout != self._layout_now:         # new layout: gains restart from the new speakers
            self._layout_now, self._state = self.layout, None
        out, self._state = render(self.scene, self._layout_now, self.pos, n, self._state)
        self.pos = (self.pos + n) % self.scene.length
        return {k: v * self.gain for k, v in out.items()}

    def positions(self) -> list[dict]:
        t = self.pos / self.scene.fs
        res = []
        for o in self.scene.objects:
            x = _bed_block(o.signal, self.pos, 2048)
            res.append({"name": o.name, "pos": [round(v, 3) for v in o.position(t)],
                        "levelDb": round(10 * math.log10(float(np.mean(x * x)) + 1e-12), 1)})
        return res


# ---- the demo scene ---------------------------------------------------------------------------------

def _env(n: int, fs: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / fs
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t / decay)


def _place(dst: np.ndarray, src: np.ndarray, start: int) -> None:
    e = min(len(dst), start + len(src))
    if start < len(dst):
        dst[start:e] += src[: e - start]


def demo_scene(fs: int = 48000, seconds: float = 32.0, seed: int = 7) -> Scene:
    from scipy.signal import butter, sosfilt

    from .engine.upmix import speech_like

    rng = np.random.default_rng(seed)
    n = int(seconds * fs)

    def bp(x, lo, hi, order=2):
        return sosfilt(butter(order, [lo, hi], btype="band", fs=fs, output="sos"), x)

    # Bed: rain, decorrelated in every channel, brighter and denser above (6 s loop each)
    loop = 6 * fs
    bed = {}
    for ch in BED_714:
        if ch == "LFE":
            continue
        drops = np.zeros(loop)
        dens = 220 if ch.startswith("T") else 90
        for t0 in rng.integers(0, loop - 2000, size=int(dens * 6)):
            m = 600
            drops[t0:t0 + m] += rng.uniform(0.2, 1) * _env(m, fs, 0.0003, 0.002) * rng.standard_normal(m)
        hiss = bp(rng.standard_normal(loop), 2000, 9000) * 0.08
        x = bp(drops, 800, 12000) + hiss
        fade = np.minimum(1, np.minimum(np.arange(loop), loop - 1 - np.arange(loop)) / (0.05 * fs))
        bed[ch] = (x * fade * (0.6 if ch.startswith("T") else 0.35)).astype(np.float32)
    # LFE: sub drops with the thunder and a pulse under the vehicle pass
    lfe = np.zeros(n)
    t = np.arange(int(1.2 * fs)) / fs
    drop = np.sin(2 * np.pi * (55 * t - 15 * t * t)) * _env(len(t), fs, 0.01, 0.4)
    for s in (9.5, 24.0, 25.2):
        _place(lfe, drop, int(s * fs))

    objs: list[AudioObject] = []
    # 1. Bird circling overhead (period 8 s)
    bird = np.zeros(n)
    for s in np.arange(0.3, seconds, 0.9) + rng.uniform(0, 0.25, int(seconds / 0.9) + 1)[: len(np.arange(0.3, seconds, 0.9))]:
        m = int(0.09 * fs)
        tt = np.arange(m) / fs
        f = 3200 + 1400 * np.sin(np.pi * tt / tt[-1]) + rng.uniform(-200, 200)
        chirp = np.sin(2 * np.pi * np.cumsum(f) / fs) * np.sin(np.pi * tt / tt[-1]) ** 2
        _place(bird, 0.5 * chirp, int(s * fs))
        if rng.random() < 0.6:
            _place(bird, 0.35 * chirp[::-1], int((s + 0.13) * fs))
    circle = [(k * 0.5, 0.75 * math.sin(2 * math.pi * k / 16), 0.75 * math.cos(2 * math.pi * k / 16), 1.0) for k in range(17)]
    objs.append(AudioObject("Bird (overhead circle)", bird.astype(np.float32), circle, 0.0, loop_path=8.0))
    # 2. Passing vehicle: front left to back right, 6..13 s, Doppler drop
    car = np.zeros(n)
    s0, s1 = int(6 * fs), int(13 * fs)
    tt = np.arange(s1 - s0) / fs
    u = tt / tt[-1]
    f0 = 95 * (1 + 0.06 * np.tanh(-(u - 0.5) * 8))          # pitch falls as it passes
    ph = np.cumsum(f0) / fs
    tone = sum(np.sin(2 * np.pi * k * ph) / k for k in range(1, 9))
    roar = bp(rng.standard_normal(len(tt)), 300, 3000) * 0.6
    amp = np.exp(-((u - 0.5) / 0.25) ** 2)
    car[s0:s1] = (0.35 * tone + roar) * amp
    objs.append(AudioObject("Passing vehicle", car.astype(np.float32),
                            [(0, -1, 1, 0.1), (6.0, -1, 1, 0.1), (9.5, 0, 0, 0.2), (13.0, 1, -1, 0.1), (seconds, 1, -1, 0.1)], 0.2))
    # 3. Voice, centre front, 14..21 s
    voice = np.zeros(n)
    _place(voice, 0.6 * speech_like(fs, 7.0, np.random.default_rng(5), f0=120.0), int(14 * fs))
    objs.append(AudioObject("Voice", voice.astype(np.float32), [(0, 0, 1, 0)], 0.0))
    # 4. Bell notes bouncing round the cabin, one every 0.5 s
    bells = np.zeros(n)
    path = []
    spots = [(-1, 1, 0), (1, 1, 0), (1, -1, 0), (-1, -1, 0), (0, 0, 1)]
    notes = [523.25, 659.25, 783.99, 659.25, 1046.5]
    for k, s in enumerate(np.arange(0.25, seconds, 0.5)):
        if 14 <= s < 21:                                     # quiet under the voice
            continue
        m = int(0.45 * fs)
        tt = np.arange(m) / fs
        f = notes[k % 5]
        ding = (np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(2 * np.pi * 2.76 * f * tt)) * _env(m, fs, 0.002, 0.15)
        _place(bells, 0.3 * ding, int(s * fs))
        p = spots[k % 5]
        path += [(s - 0.01, *p), (s + 0.48, *p)]
    objs.append(AudioObject("Bells (moving around the cabin)", bells.astype(np.float32), path, 0.0))
    # 5. Thunder, back and above, 24 s
    thunder = np.zeros(n)
    m = int(5 * fs)
    th = sosfilt(butter(2, 400, fs=fs, output="sos"), rng.standard_normal(m)) * _env(m, fs, 0.05, 1.3)
    th *= 1 + 0.8 * np.abs(np.sin(2 * np.pi * 1.7 * np.arange(m) / fs))
    _place(thunder, 2.5 * th, int(24 * fs))
    objs.append(AudioObject("Thunder", thunder.astype(np.float32), [(0, 0, -1, 0.8)], 0.6))
    # 6. Pad: a slow chord, wide (size), front
    pad = np.zeros(n)
    tt = np.arange(n) / fs
    for f in (110.0, 164.81, 220.0, 277.18, 329.63):
        pad += np.sin(2 * np.pi * f * tt + rng.uniform(0, 6)) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.05 * tt + f))
    pad = bp(pad, 80, 2000) * 0.05
    objs.append(AudioObject("Pad (wide, front)", pad.astype(np.float32), [(0, 0, 0.6, 0.2)], 0.6))

    bed["LFE"] = (0.5 * lfe).astype(np.float32)
    scene = Scene(fs, n, bed, objs, "Night drive (7.1.4 + 6 objects)")
    # scale the whole scene so its 7.1.4 render sits at about -20 dBFS RMS per channel, peaks < -3 dBFS
    y = render_all(scene, "7.1.4", 4096)
    rms = math.sqrt(float(np.mean(y[[0, 1, 2]] ** 2)))
    g = min(10 ** (-20 / 20) / (rms + 1e-12), 10 ** (-3 / 20) / (float(np.max(np.abs(y))) + 1e-12))
    scene.bed = {k: (v * g).astype(np.float32) for k, v in scene.bed.items()}
    for o in scene.objects:
        o.signal = (o.signal * g).astype(np.float32)
    return scene


_CACHE: dict[int, Scene] = {}


def get_demo(fs: int = 48000) -> Scene:
    if fs not in _CACHE:
        _CACHE[fs] = demo_scene(fs)
    return _CACHE[fs]


def write_demo(out_dir: str | Path, fs: int = 48000, eac3: bool = True) -> list[Path]:
    """Write the demo as 7.1.4 / 7.1 / 5.1 WAV (with channel masks), its object metadata, and,
    if FFmpeg is installed, a Dolby Digital Plus (E-AC-3) 5.1 encode of the 5.1 render."""
    import subprocess

    from .media import BIT, ffmpeg_available, write_wav

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    scene = get_demo(fs)
    files = []
    for lay in ("7.1.4", "7.1", "5.1"):
        y = render_all(scene, lay)
        mask = sum(BIT[c] for c in WAV_ORDER[lay])
        p = out / f"night-drive-{lay}.wav"
        write_wav(p, y, fs, mask)
        files.append(p)
    meta = out / "night-drive-objects.json"
    meta.write_text(json.dumps(scene.metadata(), indent=1), encoding="utf-8")
    files.append(meta)
    if eac3 and ffmpeg_available():
        p = out / "night-drive-5.1.ec3"
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(out / "night-drive-5.1.wav"),
                            "-c:a", "eac3", "-b:a", "640k", "-f", "eac3", str(p)], capture_output=True, text=True,
                           timeout=300, check=False)
        if r.returncode == 0:
            files.append(p)
    return files
