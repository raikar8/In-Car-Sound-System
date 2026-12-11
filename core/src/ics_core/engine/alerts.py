"""Safety / priority mixer: alerts always get through, whatever speakers are fitted.

Chimes, warnings and navigation prompts are not music. The architecture (§7) gives them their
own path that does not depend on the topology solver, the upmixer or the tune:

- **Guaranteed output set.** Each alert goes to the speakers nearest its target (the driver, or
  the front left/right for a directional warning) that can reproduce the alert band. It is
  chosen from the speakers that are actually present and healthy, so removing a module, or
  every front module, moves the alert to the next best one instead of silencing it. If no
  speaker covers the band, the one with the highest upper frequency is used: some sound beats
  none.
- **Injected after the music processing**: after routing, crossovers, EQ, volume, mute and
  solo, but before the speaker limiters. So the alert plays even with the music muted or the
  volume at zero, and it cannot damage a driver. Each alert is band-limited to the band of the
  speaker it plays on.
- **Priorities** [ISO15006 §5.2]: time-critical safety warnings always come first. A
  route-guidance prompt that collides with one is held and played again from the start
  afterwards (it may be delayed up to 10 s, then it is dropped as stale). Other lower-priority sounds keep playing,
  20 dB down.
- **Ducking.** While an alert plays, the music is turned down by that alert's depth, within
  30 ms, and back up over 0.5 s after a short hold. A warning reaches full level within 30 ms
  of its trigger [ISO15006 §4.2.5].

The sounds follow ISO 15006 §4.1: energy between 200 Hz and 8 kHz, the main tonal component
between 400 Hz and 2 kHz (age-related hearing loss), and a second component near 3 kHz to
help locate the source. Urgency is coded by pitch, repetition rate and loudness
[Edworthy1991]. The turn indicator ticks at 1.5 Hz, the middle of the 90 +- 30 flashes per
minute of [UNECE-R48].
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter

from .fastfilt import sosfilt_rows

ALERT_BAND = (400.0, 4000.0)
ATTACK_S, HOLD_S, RELEASE_S = 0.03, 0.15, 0.5
LOWER_DUCK_DB = -20.0
MAX_DEFER_S = 10.0


@dataclass(frozen=True)
class AlertKind:
    id: str
    name: str
    priority: int               # 1 = most urgent
    safety: bool                # a safety warning in the sense of ISO 15006 §3.15
    music_duck_db: float        # music gain while it plays
    zone: str                   # driver | front | left | right
    level_db: float = 0.0       # relative to the alert level setting
    deferrable: bool = False    # may wait for a more urgent alert to finish
    loop: bool = False          # plays until stopped (indicator)


KINDS: dict[str, AlertKind] = {
    "collision": AlertKind("collision", "Collision warning", 1, True, -30.0, "front", +6.0),
    "seatbelt": AlertKind("seatbelt", "Seatbelt chime", 2, True, -10.0, "driver"),
    "nav": AlertKind("nav", "Navigation prompt", 3, False, -12.0, "driver", deferrable=True),
    "indicator": AlertKind("indicator", "Turn indicator", 4, False, 0.0, "driver", -6.0, loop=True),
}


# ---- sounds -----------------------------------------------------------------------------------------

def _ramp(n: int, fs: int, rise_s: float) -> np.ndarray:
    k = max(int(rise_s * fs), 1)
    r = np.ones(n)
    r[:k] = np.sin(0.5 * np.pi * np.arange(k) / k) ** 2
    return r


def synth(kind: str, fs: int = 48000, side: str = "") -> np.ndarray:
    """The alert's sound at 0 dBFS RMS-equivalent level (peak-normalised to 0.5)."""
    if kind == "collision":
        # Urgent: fast, high, two components (1 kHz main + 3 kHz), 6 bursts of 90 ms.
        on, off = int(0.09 * fs), int(0.05 * fs)
        t = np.arange(on) / fs
        burst = (np.sin(2 * np.pi * 1000 * t) + 0.6 * np.sin(2 * np.pi * 3000 * t)) * _ramp(on, fs, 0.004)
        burst *= _ramp(on, fs, 0.004)[::-1]
        y = np.concatenate([np.concatenate([burst, np.zeros(off)]) for _ in range(6)])
    elif kind == "seatbelt":
        # Three bell-like dings: 880 Hz main, partials at 2.0x and 3.0x.
        m = int(0.5 * fs)
        t = np.arange(m) / fs
        ding = sum(a * np.exp(-t / tau) * np.sin(2 * np.pi * f * t)
                   for f, a, tau in ((880, 1.0, 0.18), (1760, 0.35, 0.09), (2640, 0.5, 0.07)))
        y = np.concatenate([ding * _ramp(m, fs, 0.003)] * 3)
    elif kind == "nav":
        from scipy.signal import sosfilt

        from .upmix import speech_like
        y = speech_like(fs, 1.9, np.random.default_rng(11), f0=160.0)
        # Voice prompts are band-limited like a phone line: the fundamental goes, the words stay.
        y = sosfilt(butter(4, 250.0, btype="highpass", fs=fs, output="sos"), y)
        y = np.concatenate([np.zeros(int(0.05 * fs)), y])
    elif kind == "indicator":
        # tick (1.6 kHz) and tock (1.1 kHz), one cycle = 1/1.5 s
        cyc = int(fs / 1.5)
        y = np.zeros(cyc)
        for start, f in ((0, 1600.0), (cyc // 2, 1100.0)):
            m = int(0.02 * fs)
            t = np.arange(m) / fs
            y[start:start + m] += np.exp(-t / 0.004) * np.sin(2 * np.pi * f * t)
    else:
        raise ValueError(f"unknown alert {kind!r}")
    return 0.5 * y / (np.max(np.abs(y)) + 1e-12)


# ---- routing ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class OutputInfo:
    id: str
    kind: str
    f_min: float
    f_max: float
    hp_min: float
    pos: tuple[float, float, float] | None
    group: str = ""


def _coverage(o: OutputInfo, band: tuple[float, float] = ALERT_BAND) -> float:
    lo, hi = max(o.f_min, o.hp_min, band[0]), min(o.f_max, band[1])
    return max(0.0, math.log(hi / lo) / math.log(band[1] / band[0])) if hi > lo else 0.0


def choose_outputs(outputs: list[OutputInfo], zone: str, driver_ear: tuple[float, float, float] | None,
                   exclude: set[str] = frozenset()) -> tuple[list[str], str]:
    """Pick the speakers for a zone. Returns (output ids, why). Never empty if any output exists."""
    alive = [o for o in outputs if o.id not in exclude]
    if not alive:
        return [], "no speaker available"
    usable = [o for o in alive if _coverage(o) >= 0.3]
    if not usable:
        best = max(alive, key=lambda o: (o.f_max, _coverage(o)))
        return [best.id], f"fallback: no speaker covers {ALERT_BAND[0]:.0f}–{ALERT_BAND[1]:.0f} Hz well; using {best.id}"
    if driver_ear is None or all(o.pos is None for o in usable):
        best = max(usable, key=_coverage)
        return [best.id], "no positions known: widest-band speaker"
    ear = np.asarray(driver_ear, dtype=float)
    positioned = [o for o in usable if o.pos is not None]

    def nearest(target: np.ndarray, pool: list[OutputInfo]) -> OutputInfo:
        # Prefer good band coverage, then distance (a speaker 0.5 m further but covering the band wins).
        return min(pool, key=lambda o: float(np.linalg.norm(np.asarray(o.pos) - target)) - 0.6 * _coverage(o))

    if zone == "driver":
        o = nearest(ear, positioned)
        if o.group.startswith("g:HR_") and o.group[-2:] in ("_L", "_R"):
            # a headrest speaker: use the pair, so the sound is centred on the driver's head
            pair = next((p for p in positioned if p.group == o.group[:-1] + ("R" if o.group.endswith("L") else "L")), None)
            if pair is not None:
                return [o.id, pair.id], f"driver's headrest (private to the driver): {o.id}, {pair.id}"
        return [o.id], f"nearest to the driver that covers the alert band: {o.id}"
    # front, left, right: in front of the driver's ears, at either side of the cabin
    xs = [o.pos[0] for o in positioned]
    front_x = max(ear[0] + 0.4, float(np.percentile(xs, 75)))
    width = max(abs(o.pos[1]) for o in positioned) or 0.7
    picks = []
    for side, sign in (("left", -1.0), ("right", 1.0)):
        if zone in (side, "front"):
            target = np.array([front_x, sign * width, ear[2]])
            pool = [o for o in positioned if np.sign(o.pos[1]) == sign] or positioned
            picks.append(nearest(target, pool).id)
    picks = list(dict.fromkeys(picks))
    return picks, f"front {zone}: {', '.join(picks)}"


def outputs_from_graph(graph: dict, positions: dict[str, tuple] | None = None) -> list[OutputInfo]:
    """Output facts from a compiled graph (module bands) plus optional slot positions."""
    positions = positions or {}
    out = []
    for o in graph["outputs"]:
        m = o["module"]
        pos = positions.get(o["slot"])
        out.append(OutputInfo(o["id"], m["kind"], float(m["fMinHz"]), float(m["fMaxHz"]), float(m.get("hpMinHz", 0.0)),
                              None if pos is None else tuple(float(v) for v in pos), o.get("src", "")))
    return out


def _band_sos(o: OutputInfo, fs: int) -> np.ndarray:
    lo = max(o.f_min, o.hp_min, 200.0)
    hi = min(o.f_max, 8000.0, 0.45 * fs)
    if hi <= lo * 1.2:
        hi = min(lo * 4, 0.45 * fs)
    return np.ascontiguousarray(butter(4, [lo, hi], btype="bandpass", fs=fs, output="sos"), dtype=np.float64)


# ---- mixer --------------------------------------------------------------------------------------------

@dataclass
class _Playing:
    kind: AlertKind
    sound: np.ndarray
    outputs: list[str]
    pos: int = 0
    gain: float = 1.0           # current lower-priority duck (linear), ramped
    queued_s: float = 0.0       # time spent waiting (deferred)
    started: bool = False
    side: str = ""


@dataclass
class AlertEvent:
    t: float
    text: str


@dataclass
class AlertMixer:
    """Thread-safe: trigger()/stop()/configure() from any thread, process() on the audio thread."""

    fs: int = 48000
    level_dbfs: float = -24.0                     # alert level per speaker (before each alert's offset)
    outputs: list[OutputInfo] = field(default_factory=list)
    driver_ear: tuple[float, float, float] | None = None
    exclude: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._playing: list[_Playing] = []
        self._duck = 1.0
        self._hold = 0
        self._sos: dict[str, np.ndarray] = {}
        self._zi: dict[str, np.ndarray] = {}
        self._routes: dict[str, tuple[list[str], str]] = {}
        self.events: list[AlertEvent] = []
        self.clock = 0
        self._sounds: dict[str, np.ndarray] = {}

    # -- control --
    def configure(self, outputs: list[OutputInfo], driver_ear: tuple | None = None, exclude: set[str] | None = None) -> None:
        with self._lock:
            self.outputs = list(outputs)
            if driver_ear is not None:
                self.driver_ear = tuple(float(v) for v in driver_ear)
            if exclude is not None:
                self.exclude = set(exclude)
            self._routes = {}
            self._sos = {o.id: _band_sos(o, self.fs) for o in self.outputs}
            for p in self._playing:                   # re-route anything playing now
                p.outputs = self._route(p.kind.zone if not p.side else p.side)[0]

    def _route(self, zone: str) -> tuple[list[str], str]:
        if zone not in self._routes:
            self._routes[zone] = choose_outputs(self.outputs, zone, self.driver_ear, self.exclude)
        return self._routes[zone]

    def routes(self) -> dict[str, tuple[list[str], str]]:
        with self._lock:
            return {z: self._route(z) for z in ("driver", "front", "left", "right")}

    def trigger(self, kind: str, side: str = "") -> None:
        k = KINDS[kind]
        if side and side not in ("left", "right"):
            raise ValueError(f"side must be left or right, not {side!r}")
        snd = self._sounds.get(kind)
        if snd is None:
            snd = self._sounds[kind] = synth(kind, self.fs)
        with self._lock:
            # one instance per kind: a re-trigger restarts it
            self._playing = [p for p in self._playing if p.kind.id != kind]
            self._playing.append(_Playing(k, snd, self._route(side or k.zone)[0], side=side))
            self._log(f"{k.name}{f' ({side})' if side else ''} requested")

    def stop(self, kind: str) -> None:
        with self._lock:
            before = len(self._playing)
            self._playing = [p for p in self._playing if p.kind.id != kind]
            if len(self._playing) != before:
                self._log(f"{KINDS[kind].name} stopped")

    def _log(self, text: str) -> None:
        self.events = (self.events + [AlertEvent(self.clock / self.fs, text)])[-12:]

    def status(self) -> dict:
        with self._lock:
            top = min((p.kind.priority for p in self._playing), default=None)
            return {
                "playing": [{"id": p.kind.id, "name": p.kind.name, "side": p.side, "outputs": p.outputs,
                             "state": "held" if (p.kind.deferrable and top is not None and top < p.kind.priority)
                             else "ducked" if (top is not None and top < p.kind.priority) else "playing",
                             "progress": round(p.pos / len(p.sound), 2)} for p in self._playing],
                "musicDuckDb": round(20 * math.log10(max(self._duck, 1e-6)), 1),
                "events": [{"t": round(e.t, 2), "text": e.text} for e in self.events],
            }

    @property
    def active(self) -> bool:
        return bool(self._playing) or self._duck < 0.9999

    # -- audio thread --
    def process(self, ids: list[str], n: int) -> tuple[np.ndarray, np.ndarray]:
        """Returns (music gain ramp (n,), alert signal per output (len(ids), n))."""
        with self._lock:
            playing = list(self._playing)
            sos = self._sos
        alerts = np.zeros((len(ids), n))
        top = min((p.kind.priority for p in playing), default=None)
        target_duck_db = 0.0
        index = {oid: i for i, oid in enumerate(ids)}
        finished = []
        for p in playing:
            outranked = top is not None and top < p.kind.priority
            if outranked and p.kind.deferrable:
                if p.started and p.pos:                      # cut off mid-sentence: say it again later
                    p.pos, p.started = 0, False
                    self._log(f"{p.kind.name} interrupted; it will be repeated")
                p.queued_s += n / self.fs
                if p.queued_s > MAX_DEFER_S:
                    finished.append((p, "dropped: waited more than 10 s"))
                continue
            if not p.started:
                p.started = True
                self._log(f"{p.kind.name} playing on {', '.join(p.outputs) or 'nothing'}")
            target_duck_db = min(target_duck_db, p.kind.music_duck_db)
            # lower-priority sounds that keep playing are ducked; ramp within the block
            g1 = 10 ** (LOWER_DUCK_DB / 20) if outranked else 1.0
            ramp = np.linspace(p.gain, g1, n, endpoint=False) if g1 != p.gain else g1
            p.gain = g1
            seg = np.zeros(n)
            take = min(n, len(p.sound) - p.pos) if not p.kind.loop else n
            if p.kind.loop:
                idx = (p.pos + np.arange(n)) % len(p.sound)
                seg[:] = p.sound[idx]
                p.pos = (p.pos + n) % len(p.sound)
            else:
                seg[:take] = p.sound[p.pos:p.pos + take]
                p.pos += take
                if p.pos >= len(p.sound):
                    finished.append((p, "finished"))
            level = 10 ** ((self.level_dbfs + p.kind.level_db) / 20) / math.sqrt(max(len(p.outputs), 1))
            for oid in p.outputs:
                i = index.get(oid)
                if i is not None:
                    alerts[i] += seg * ramp * level
            if not any(oid in index for oid in p.outputs) and ids:
                # the routed speakers vanished (module removed mid-alert): last-resort path
                alerts[0] += seg * ramp * level
        if finished:
            with self._lock:
                for p, why in finished:
                    if p in self._playing:
                        self._playing.remove(p)
                        self._log(f"{p.kind.name} {why}")
        # band-limit each output's alert to its speaker's band
        for i, oid in enumerate(ids):
            if alerts[i].any() or oid in self._zi:
                s = sos.get(oid)
                if s is None:
                    continue
                zi = self._zi.get(oid)
                if zi is None or zi.shape != (1, s.shape[0], 2):
                    zi = self._zi[oid] = np.zeros((1, s.shape[0], 2))
                alerts[i] = sosfilt_rows(s, alerts[i:i + 1], zi)[0]
                if np.max(np.abs(zi)) < 1e-12 and not np.any(np.abs(alerts[i]) > 1e-12):
                    self._zi.pop(oid, None)
        # music duck: fast down, hold, slow up
        target = 10 ** (target_duck_db / 20)
        if target_duck_db < 0:
            self._hold = int(HOLD_S * self.fs)                   # restarts while any alert ducks
        if target < self._duck:
            a = min(1.0, n / (ATTACK_S * self.fs / 3))           # ~95% of the way within ATTACK_S
        elif target_duck_db < 0:                                 # to a shallower duck: no hold
            a = min(1.0, n / (RELEASE_S * self.fs / 3))
        elif self._hold > 0:
            self._hold -= n
            a = 0.0
        else:
            a = min(1.0, n / (RELEASE_S * self.fs / 3))
        new = self._duck + (target - self._duck) * a
        if abs(new - target) < 1e-5:
            new = target
        duck = np.linspace(self._duck, new, n, endpoint=False)
        self._duck = new
        self.clock += n
        return duck, alerts
