"""Headphone app: sit in any seat of the virtual car, and see what each seat is made of.

Runs locally: audio to the default (or chosen) output device through the binaural renderer,
and a web UI on http://127.0.0.1:<port>. The server binds to localhost only.

API (JSON):
  GET  /api/state            installation, seats, slots, modules, presets, settings, issues,
                             headroom, level match, blind test (labels only while it runs)
  GET  /api/live             the latest live frame: meters, ears, DSP load, driver protection
  GET  /api/static           pink-noise seat analysis for the current tune/preset/channels
  GET  /api/response         1/12-octave frequency response at every seat, A and B tunes
  GET  /api/eq               every speaker's filters: crossover, cabin EQ, preset EQ, tone, total
  GET  /api/map?band=63&tune=calibrated&slot=   spatial sound-pressure map of one band at ear height
  GET  /api/stream           server-sent events: meters + live seat analysis (~6 per second)
  POST /api/control          {"action": ..., ...}: seat, preset, tune, volume, mute, source,
                             solo, tone, tuneEdit, manualBase, target, saveTune, loadTune,
                             attach, detach, headYaw, match, blindStart, blindPlay, blindAnswer,
                             blindStop, hrtf, headphone, loudness, drive, imaging, imageCentring,
                             imageTestStart, imageAnswer, imageTestStop
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import numpy as np

from . import anc, imaging, iso226, zones
from . import headphones as hp
from .analysis import SeatAnalyzer
from .binaural import HeadModel
from .calibrate import CalibrationConfig, TargetCurve
from .dsp import high_shelf, low_shelf, response
from .engine.alerts import KINDS as ALERT_KINDS
from .engine.audio import HeadphoneOutput, VirtualClock
from .engine.auralizer import BinauralRenderer
from .engine.processor import protection_warnings
from .engine.runtime import Engine, FileSource, SceneSource, SilenceSource, TestSignal, VoiceSource
from .graph import _bq
from .hrtf import DEFAULT_SOFA, SofaHead
from .hub import Hub
from .linphase import linearize
from .listening import BlindTest, ImageTest
from .loudness import ear_spectra, match_offsets, seat_loudness
from .manual import ManualTune
from .objects import LAYOUTS, ObjectSource, get_demo
from .roadnoise import CABINS, RoadNoise, a_weight_db, speed_volume_offset_db
from .roadnoise import spectrum as noise_spectrum
from .sim import _stages_response, channel_to_outputs

STATIC_DIR = Path(__file__).parent / "ui"

SDVC = {"off": 0.0, "low": 0.3, "medium": 0.5, "high": 0.7}     # dB of volume per dB(A) of noise


def _resp(eq: iso226.LoudnessEq, f: np.ndarray, fs: int) -> np.ndarray:
    return response(list(eq.sections), f, fs) if eq.sections else np.ones(len(f))

KIND_ORDER = ("subwoofer", "woofer", "coax2way", "midrange", "fullrange", "tweeter")


class App:
    def __init__(self, install: str | Path, *, audio: bool = True, device: int | str | None = None,
                 cache_dir: str | Path | None = None, seed: int = 0, volume_db: float = -18.0,
                 tunes_dir: str | Path | None = None) -> None:
        self.hub = Hub(install, seed=seed, cache_dir=cache_dir)
        self.target = TargetCurve()
        self.manual = ManualTune()
        self.tunes_dir = Path(tunes_dir) if tunes_dir else (Path(cache_dir).parent / "tunes" if cache_dir else Path("tunes"))
        self.tone = {"bassDb": 0.0, "bassHz": 100.0, "trebleDb": 0.0, "trebleHz": 8000.0}
        # Calibration depth and DSP hardware: crossover phase, which core runs the graph, reports.
        self.linear_phase = False
        self._lin_cache: dict[str, Any] = {}
        self.precision: dict[str, Any] | None = None
        self.robust: dict[str, Any] | None = None
        # Imaging: where a centred voice appears at each seat, per-seat centring, and the listening test.
        self.imaging: dict[str, Any] | None = None
        self.image_centring = False
        self._centring: dict[str, Any] = {}         # {"key": ..., "tunes": {tune: [adjustment, ...]}}
        self.image_test: ImageTest | None = None
        self._before_test: tuple[str, dict[str, Any]] | None = None
        # Personal sound zones: off, one bright seat, two programmes, or a level per front seat.
        self.zone_cfg: dict[str, Any] = {"mode": "off", "seat": "driver", "levels": {"driver": 0.0, "passenger": -12.0}}
        self._zone_filters: dict[str, Any] = {"key": None, "seats": {}}
        self.zone_report: dict[str, Any] | None = None
        # Road-noise cancellation: simulated once per install (FxLMS), applied to the road noise.
        self.anc_on = False
        self._anc: dict[str, Any] = {"key": None, "report": None}
        st = self.hub.state
        self.seat = "driver" if "driver" in st.vehicle.seats else sorted(st.vehicle.seats)[0]
        self.tune = "calibrated" if "calibrated" in st.graphs else "default"
        graph = self._graph(self.tune)
        self.preset = self.seat if self.seat in graph["presets"] else graph["presets"][-1]
        self.source_desc = {"kind": "pink", "channels": ["FL", "FR"], "levelDbfs": -20.0}
        self.solo: set[str] = set()
        self.muted: set[str] = set()
        self.busy = ""
        self.last_error = ""
        self.rev = 0                 # bumped on every change; windows reload state when it moves
        self._lock = threading.RLock()
        self.match = True            # level-match A/B/C at the listening seat
        self.blind: BlindTest | None = None
        self._ears: dict[tuple, tuple] = {}
        self._levels_cache: dict[tuple, dict[str, float]] = {}
        # Listening conditions: headphones, loudness, driving noise (none of them changes a tune).
        self.headphones = hp.available()
        self.headphone = next((k for k in self.headphones if k.endswith("-df")), "none")
        self.volume_db = float(np.clip(volume_db, -60, 0))      # the listener's volume knob
        self.loudness = {"on": False, "refPhon": 80.0}
        self.drive = {"speedKmh": 0.0, "cabin": "typical", "noise": False, "sdvc": "off"}
        self._loud_cache: dict[tuple, iso226.LoudnessEq] = {}
        self.noise = RoadNoise()
        # Programme: how stereo is spread over the car, which layout an object programme renders to.
        self.upmix = {"mode": "spatial", "centre": 1.0, "surround": 0.7}
        self.layout = "7.1.4"
        # Small speakers: dynamic bass EQ (excursion control) and virtual bass where nothing plays low.
        self.small_bass = {"dynamic": True, "virtual": True, "levelDb": -3.0}
        self.media_cache = Path(cache_dir) if cache_dir else Path("out") / "cache"

        self.engine = Engine(graph, self.preset, volume_db=self.volume_db)
        self.engine.set_source(self._make_source(self.source_desc))
        self.engine.set_dynamic_bass(self.small_bass["dynamic"])
        self.engine.set_virtual_bass(self.small_bass["virtual"], self.small_bass["levelDb"])
        self._engage(graph)
        self.engine.alerts.level_dbfs = -24.0
        self._alert_layout()
        self.renderer = BinauralRenderer(st.irs, self.seat, block=self.engine.block)
        self.renderer.noise = self.noise
        self._apply_headphone()
        self.analyzer = SeatAnalyzer(st.vehicle, st.measurements, self.target.db) if st.measurements else None
        self.backend = HeadphoneOutput(self.engine, self.renderer, device) if audio else VirtualClock(self.engine, self.renderer)
        self.audio_note = ""
        try:
            self.backend.start()
        except Exception as exc:                     # no device: keep the monitor running
            self.audio_note = f"audio device unavailable ({exc}); running silently"
            self.backend = VirtualClock(self.engine, self.renderer)
            self.backend.start()
        self._live: dict[str, Any] = {}
        self._static_cache: dict[tuple, Any] = {}
        self._analysis_thread = threading.Thread(target=self._analysis_loop, daemon=True)
        self._running = True
        self._analysis_thread.start()

    # ---- graphs ----------------------------------------------------------------------------------

    def _tunes(self) -> list[str]:
        return sorted(self.hub.state.graphs) + ["manual"]

    def _manual_base(self) -> str:
        return self.manual.base if self.manual.base in self.hub.state.graphs else "default"

    def _graph(self, tune: str) -> dict[str, Any]:
        """The graph for a tune (manual = engineer's edits on its base), with tone as master filters."""
        if tune == "manual":
            g = self.manual.apply(self.hub.state.graphs[self._manual_base()])
        else:
            g = self.hub.state.graphs[tune]
        if self.image_centring:
            adj = self._centring_for(self._manual_base() if tune == "manual" else tune)
            if adj:
                g = imaging.apply_centring(g, adj)
        if self.linear_phase:
            key = id(g) if tune != "manual" else None
            if key is None or self._lin_cache.get("key") != (key, tune):
                lin = linearize(g)
                if key is not None:
                    self._lin_cache = {"key": (key, tune), "graph": lin}
                g = lin
            else:
                g = self._lin_cache["graph"]
        fs, t, stages = g["sampleRate"], self.tone, []
        if t["bassDb"]:
            stages.append({"type": "low-shelf", "role": "tone", "fcHz": t["bassHz"], "gainDb": t["bassDb"],
                           "biquads": [_bq(low_shelf(t["bassHz"], t["bassDb"], fs))]})
        if t["trebleDb"]:
            stages.append({"type": "high-shelf", "role": "tone", "fcHz": t["trebleHz"], "gainDb": t["trebleDb"],
                           "biquads": [_bq(high_shelf(t["trebleHz"], t["trebleDb"], fs))]})
        g = dict(g, master={"filters": g["master"]["filters"] + stages}) if stages else g
        z = self._zones_active()
        return zones.zone_graph(g, z) if z else g

    def _zones_active(self) -> list[dict[str, Any]] | None:
        """The zone list to play, if zones are on and their filters are designed for this install."""
        c = self.zone_cfg
        if c["mode"] == "off" or self._zone_filters["key"] != id(self.hub.state):
            return None
        need = zones.seats_for(c["mode"], c["seat"])
        if not all(s in self._zone_filters["seats"] for s in need):
            return None
        return zones.zone_list(c["mode"], self._zone_filters["seats"], c["seat"], c["levels"])

    def _design_zones(self, seats: list[str]) -> None:
        """Design zone filters for the seats that lack them (a few seconds), then play the zones."""
        self.busy = "designing sound-zone filters (speaker-to-seat transfer functions for every speaker)"
        self.rev += 1
        try:
            key = id(self.hub.state)
            have = self._zone_filters["seats"] if self._zone_filters["key"] == key else {}
            missing = [s for s in seats if s not in have]
            if missing:
                plant = zones.Plant(self.hub)
                for s in missing:
                    have[s] = zones.design(self.hub, s, plant=plant)
            with self._lock:
                self._zone_filters = {"key": key, "seats": have}
                self.engine.set_source(self._make_source(self.source_desc))
                self._levels_cache.clear()
                self._engage()
            self.last_error = ""
        except Exception as exc:                                  # noqa: BLE001
            self.last_error = f"sound zones failed: {exc}"
        finally:
            self.busy = None
            self.rev += 1

    def _compute_anc(self) -> None:
        """Simulate road-noise cancellation for this install (about 30 s), then apply it."""
        self.busy = "simulating road-noise cancellation: accelerometers, cabin paths, adaptive filters"
        self.rev += 1
        try:
            rig = anc.build(self.hub)
            sim = anc.simulate(rig)
            if sim["diverged"]:
                raise RuntimeError("the adaptive filters diverged")
            rep = anc.report(rig, sim, anc.causal_optimum(rig))
            with self._lock:
                self._anc = {"key": id(self.hub.state), "report": rep}
                self._apply_anc()
            self.last_error = ""
        except Exception as exc:                                  # noqa: BLE001
            self.last_error = f"road-noise cancellation failed: {exc}"
        finally:
            self.busy = None
            self.rev += 1

    def _apply_anc(self) -> None:
        rep = self._anc["report"] if self._anc["key"] == id(self.hub.state) else None
        on = self.anc_on and rep is not None and self.seat in rep["seats"]
        self.noise.set_anc(anc.ear_curves(rep, self.seat) if on else None)

    def _anc_view(self) -> dict[str, Any]:
        rep = self._anc["report"] if self._anc["key"] == id(self.hub.state) else None
        out: dict[str, Any] = {"on": self.anc_on, "ready": rep is not None, "seat": self.seat, "report": rep}
        d = self.drive
        if rep is not None and d["speedKmh"] > 0 and self.seat in rep["seats"]:
            ns = noise_spectrum(d["speedKmh"], d["cabin"])
            red = anc.ear_curves(rep, self.seat).mean(axis=0)
            aw = a_weight_db(ns.bands)
            road = ns.by_source["road"] - red
            on = 10 * np.log10(10 ** (road / 10) + 10 ** (ns.by_source["tyre"] / 10) + 10 ** (ns.by_source["wind"] / 10))
            out["laeq"] = {"off": round(ns.laeq, 1), "on": round(float(10 * np.log10(np.sum(10 ** ((on + aw) / 10)))), 1),
                           "linOff": round(ns.lin, 1), "linOn": round(float(10 * np.log10(np.sum(10 ** (on / 10)))), 1)}
        return out

    def _zones_view(self) -> dict[str, Any]:
        c = self.zone_cfg
        ready = sorted(self._zone_filters["seats"]) if self._zone_filters["key"] == id(self.hub.state) else []
        return {**c, "levels": dict(c["levels"]), "ready": ready, "playing": self._zones_active() is not None,
                "seats": [s for s in self.hub.state.vehicle.seats], "report": self.zone_report,
                "controlHz": list(zones.CONTROL_HZ), "modelDelayMs": zones.MODEL_DELAY_S * 1000}

    def _centring_key(self) -> tuple:
        h = self.hub.head
        return (id(self.hub.state), getattr(h, "key", None) or ("model", h.yaw_deg))

    def _centring_for(self, tune: str) -> list[dict[str, Any]]:
        if self._centring.get("key") != self._centring_key():
            return []                                     # computed for another install or head: stale
        return self._centring.get("tunes", {}).get(tune, [])

    def _compute_centring(self) -> dict[str, Any]:
        """Centring offsets for every single-seat preset of every automatic tune (a few seconds each)."""
        st = self.hub.state
        out: dict[str, list[dict[str, Any]]] = {}
        for tune, g in st.graphs.items():
            out[tune] = []
            for preset, seat in imaging.single_seat_presets(g, st.vehicle).items():
                if not st.irs.get(seat):
                    continue
                f, ears = imaging.seat_spectra(st.irs[seat])
                adj = imaging.centre_image(g, preset, f, ears, imaging.localizer(self.hub.head, f), 0.0)
                adj["seat"] = seat
                out[tune].append(adj)
        return {"key": self._centring_key(), "tunes": out}

    def _imaging_report(self) -> dict[str, Any]:
        st = self.hub.state
        g = self._graph(self.tune)
        rep = imaging.report(g, self.preset, st.irs, st.vehicle, st.positions, self.hub.head,
                             centre=self.upmix["centre"], surround=self.upmix["surround"])
        rep["key"] = [self.tune, self.preset, self.image_centring, list(map(str, self._centring_key()))]
        return rep

    def _image_condition(self) -> None:
        """Play the image test's current condition: its tune, and a centred voice through its upmix."""
        c = self.image_test.current()
        self.tune = c["tune"]
        self.engine.set_source(VoiceSource(self.engine.fs, c["mode"]))
        self._engage()

    def _end_image_test(self) -> None:
        if self._before_test is not None:
            self.tune, self.source_desc = self._before_test
            self._before_test = None
            self.engine.set_source(self._make_source(self.source_desc))
            self._engage()

    def _tone_key(self) -> tuple:
        return (tuple(sorted(self.tone.items())), json.dumps(self.manual.as_dict(), sort_keys=True))

    # ---- level matching -------------------------------------------------------------------------

    def _match_channels(self) -> tuple[tuple[str, ...], bool]:
        """Matching signal: pink noise on the test signal's channels; FL+FR for music."""
        src = self.source_desc
        if src.get("kind") in ("pink", "sine"):
            return tuple(src.get("channels", ("FL", "FR"))), bool(src.get("correlated"))
        return ("FL", "FR"), False

    def levels(self) -> dict[str, float]:
        """K-weighted loudness of every tune at the listening seat (dB, relative), with pre-gain."""
        st = self.hub.state
        channels, corr = self._match_channels()
        key = (id(st), self.seat, self.preset, channels, corr, self._tone_key())
        if key not in self._levels_cache:
            irs = st.irs.get(self.seat)
            if not irs:
                return {}
            ek = (id(st), self.seat)
            if ek not in self._ears:
                self._ears = {ek: ear_spectra(irs)}
            f, ears = self._ears[ek]
            out = {}
            for tune in self._tunes():
                g = self._graph(tune)
                if self.preset not in g["presets"]:
                    continue
                from .engine.dynamics import headroom
                pre = headroom(g, self.preset).pregain_db
                out[tune] = seat_loudness(g, self.preset, f, ears, channels, corr, pre)
            self._levels_cache = {key: out}
        return self._levels_cache[key]

    def _trim(self, tune: str) -> float:
        if not (self.match or self.blind):
            return 0.0
        return match_offsets(self.levels()).get(tune, 0.0)

    def _engage(self, graph: dict[str, Any] | None = None) -> None:
        """Swap the engine to the current tune and preset, with its level-match trim (cross-faded)."""
        self.engine.swap(graph or self._graph(self.tune), self.preset, trim_db=self._trim(self.tune))

    def _no_blind(self, what: str) -> None:
        if self.blind and not self.blind.done:
            raise ValueError(f"finish or stop the blind test before you {what}")
        if self.image_test and not self.image_test.done:
            raise ValueError(f"finish or stop the image test before you {what}")

    def _try_graph(self, change) -> None:
        """Apply a change to tone/manual state, swap to the new graph, or roll back if it is refused."""
        old_tone, old_manual = dict(self.tone), ManualTune.from_dict(self.manual.as_dict())
        try:
            change()
            self._engage()                                               # protection-checked
        except Exception:
            self.tone, self.manual = old_tone, old_manual
            raise

    # ---- sources ------------------------------------------------------------------------------

    def _make_source(self, d: dict[str, Any]):
        kind = d.get("kind", "pink")
        fs = self.engine.fs if hasattr(self, "engine") else 48000
        if kind == "silence":
            return self._zone_source(SilenceSource())
        if kind == "file":
            return self._zone_source(self._tune_upmix(FileSource(d["path"], fs=fs, upmix=self.upmix["mode"], cache_dir=self.media_cache)))
        if kind == "scene":
            return self._zone_source(self._tune_upmix(SceneSource(fs, upmix=self.upmix["mode"])))
        if kind == "immersive":
            return self._zone_source(ObjectSource(get_demo(fs), self.layout))
        src = TestSignal(kind, tuple(d.get("channels", ("FL", "FR"))), float(d.get("levelDbfs", -20)),
                         float(d.get("freqHz", 1000)), correlated=bool(d.get("correlated", False)))
        return self._zone_source(src)

    def _zone_source(self, src):
        """In 'two programmes' zone mode the passenger's programme (a voice) rides along on its own channel."""
        if getattr(self, "zone_cfg", {}).get("mode") == "split":
            return zones.SecondProgramme(src, VoiceSource(self.engine.fs, "stereo", -20.0))
        return src

    def _tune_upmix(self, src):
        up = getattr(src, "upmix", None)
        if up is not None and up.spatial is not None:
            up.spatial.centre, up.spatial.surround = self.upmix["centre"], self.upmix["surround"]
        return src

    def _alert_layout(self) -> None:
        """Tell the alert mixer where every speaker is and where the driver's ears are."""
        st = self.hub.state
        v = st.vehicle
        pos = {sid: tuple(p) for sid, s in v.slots.items() if (p := st.positions.get(sid) or s.pos) is not None}
        driver = v.seats.get("driver") or next(iter(v.seats.values()))
        self.engine.set_alert_layout(pos, tuple(driver.ear))

    def _report(self, kind: str) -> None:
        self.busy = {"precision": "measuring every speaker in every number format",
                     "robustness": "re-computing every seat with moved listeners and passengers",
                     "imaging": "locating the centre image at every seat",
                     "centring": "searching delay and level offsets that centre each seat's image",
                     "zones": "measuring zone contrast at every seat, with heads moved"}[kind]
        self.rev += 1
        try:
            if kind == "precision":
                from .engine import native
                with self._lock:
                    graph, preset = self._graph(self.tune), self.preset
                rep = native.precision_report(graph, preset, seconds=1.5)
                rep["coefficientErrorDb"] = {m: native.coefficient_error_db(graph, m, preset) for m in rep["modes"]}
                rep["timing"] = native.timing(graph, preset)
                self.precision = rep
            elif kind == "imaging":
                with self._lock:
                    self.imaging = self._imaging_report()
            elif kind == "zones":
                z = self._zone_filters["seats"][self.zone_cfg["seat"]]
                rep = zones.report(self.hub, z)
                with self._lock:
                    self.zone_report = rep
            elif kind == "centring":
                result = self._compute_centring()
                with self._lock:
                    self._centring = result
                    self.image_centring = True
                    self.imaging = None
                    self._levels_cache.clear()
                    self._engage()
            else:
                from .robustness import evaluate
                self.robust = evaluate(self.hub)
            self.last_error = ""
        except Exception as exc:
            self.last_error = f"{kind} failed: {exc}"
        finally:
            self.busy = ""
            self.rev += 1

    def _dsp_view(self) -> dict[str, Any]:
        from .engine import native
        cal = self.hub.state.calibration
        lp = self._graph(self.tune).get("linearPhase") if self.linear_phase else None
        prec = None
        if self.precision:
            p = self.precision
            prec = {"modes": {m: {"worstErrorDb": max(r["errorDb"] for r in rows.values()),
                                  "worstOutput": max(rows, key=lambda k: rows[k]["errorDb"])[2:],
                                  "minSnrDb": min(r["snrDb"] for r in rows.values()),
                                  "idleDb": max(r["idlePeakDb"] for r in rows.values()),
                                  "coefDb": round(max(p["coefficientErrorDb"][m].values()), 3)}
                              for m, rows in p["modes"].items()},
                    "signal": p["signal"], "timing": p.get("timing")}
        return {"core": self.engine.arithmetic, "nativeReason": native.available(),
                "cores": [{"id": "python", "label": "Python reference (64-bit float)"}]
                         + [{"id": k, "label": v[1]} for k, v in native.ARITHMETIC.items()],
                "errorListen": self.engine.error_listen_db is not None,
                "linearPhase": {"on": self.linear_phase, **(lp or {})},
                "bass": cal.bass if cal is not None else {},
                "precision": prec, "robustness": self.robust}

    def _small_bass_view(self) -> dict[str, Any]:
        from .engine.bassext import COVERED_HZ, channel_cutoffs
        g = self.engine.graph
        cut = channel_cutoffs(g)
        prot = [o["slot"] for o in g["outputs"] if (o["module"].get("protection") or {}).get("xmaxMm")]
        return {**self.small_bass, "coveredHz": COVERED_HZ,
                "virtualChannels": {ch: fc for ch, fc in cut.items() if fc > COVERED_HZ},
                "lowestHz": min(cut.values()) if cut else None, "excursionModels": prot}

    def _imaging_view(self) -> dict[str, Any]:
        rep = self.imaging
        current = [self.tune, self.preset, self.image_centring, list(map(str, self._centring_key()))]
        fresh = rep is not None and rep.get("key") == current
        adj = {t: [{k: a[k] for k in ("preset", "seat", "delayMs", "levelDb", "beforeDeg", "afterDeg", "targetDeg")}
                   for a in v] for t, v in self._centring.get("tunes", {}).items()} \
            if self._centring.get("key") == self._centring_key() else {}
        return {"report": rep if fresh else None, "stale": rep is not None and not fresh,
                "centring": {"on": self.image_centring, "computed": bool(adj), "adjustments": adj}}

    def _program_view(self) -> dict[str, Any]:
        src = self.engine.source
        view: dict[str, Any] = {"upmix": dict(self.upmix), "layout": self.layout, "layouts": list(LAYOUTS)}
        up = getattr(src, "upmix", None)
        if up is not None and up.spatial is not None:
            view["upmixLevels"] = {k: round(v, 1) for k, v in up.spatial.levels.items()}
            view["latencyMs"] = round(up.spatial.latency / self.engine.fs * 1000, 2)
        info = getattr(src, "info", None)
        if info is not None:
            view["media"] = {**info.as_dict(), "path": Path(info.path).name,
                             "upmixed": getattr(src, "upmix", None) is not None}
        demo = self.media_cache.parent / "demo"
        view["demoFiles"] = [str(f.resolve()) for f in sorted(demo.glob("night-drive-*"))
                             if f.suffix in (".wav", ".ec3")] if demo.exists() else []
        if isinstance(src, ObjectSource):
            view["objects"] = src.positions()
            view["title"] = src.scene.title
        return view

    # ---- control --------------------------------------------------------------------------------

    def control(self, cmd: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._control(cmd)
        finally:
            self.rev += 1

    def _control(self, cmd: dict[str, Any]) -> dict[str, Any]:
        action = cmd.get("action")
        with self._lock:
            st = self.hub.state
            if action == "seat":
                self.seat = cmd["seat"]
                self.renderer.set_seat(self.seat)
                self._apply_anc()
                if cmd.get("followPreset", True) and self.seat in self.engine.graph["presets"]:
                    self._set_preset(self.seat)
                else:
                    self._engage()                 # the match is measured at the new seat
            elif action == "preset":
                self._set_preset(cmd["preset"])
            elif action == "tune":
                self._no_blind("switch tunes by name")
                if cmd["tune"] not in self._tunes():
                    raise ValueError(f"tune {cmd['tune']!r} not available")
                self.tune = cmd["tune"]
                self._engage()
            elif action == "match":
                self.match = bool(cmd["on"])
                self._engage()
            elif action == "blindStart":
                if self.zone_cfg["mode"] != "off":
                    raise ValueError("turn sound zones off first: in zone mode every tune plays through the same zone filters")
                tunes = [t for t in cmd.get("tunes", []) if t in self._tunes()]
                self.blind = BlindTest(str(cmd.get("mode", "preference")), tunes, int(cmd.get("trials", 8)))
                self.tune = self.blind.tune_for(self.blind.playing)
                self._engage()
            elif action == "blindPlay":
                if not self.blind or self.blind.done:
                    raise ValueError("no blind test running")
                self.tune = self.blind.tune_for(str(cmd["label"]))
                self._engage()
            elif action == "blindAnswer":
                if not self.blind:
                    raise ValueError("no blind test running")
                self.blind.answer(str(cmd["choice"]))
                if not self.blind.done:
                    self.tune = self.blind.tune_for(self.blind.playing)
                    self._engage()
            elif action == "blindStop":
                self.blind = None
            elif action == "volume":
                self.volume_db = float(np.clip(cmd["db"], -60, 0))
                self._apply_volume()
            elif action == "headphone":
                if cmd["id"] not in self.headphones:
                    raise ValueError(f"unknown headphone profile {cmd['id']!r}")
                self.headphone = cmd["id"]
                self._apply_headphone()
            elif action == "loudness":
                if "on" in cmd:
                    self.loudness["on"] = bool(cmd["on"])
                if "refPhon" in cmd:
                    self.loudness["refPhon"] = float(np.clip(cmd["refPhon"], 60, 90))
                self._apply_volume()
            elif action == "drive":
                d = self.drive
                if "speedKmh" in cmd:
                    d["speedKmh"] = float(np.clip(cmd["speedKmh"], 0, 200))
                if "cabin" in cmd:
                    if cmd["cabin"] not in CABINS:
                        raise ValueError(f"unknown cabin class {cmd['cabin']!r}")
                    d["cabin"] = cmd["cabin"]
                if "noise" in cmd:
                    d["noise"] = bool(cmd["noise"])
                if "sdvc" in cmd:
                    if cmd["sdvc"] not in SDVC:
                        raise ValueError(f"unknown speed-volume setting {cmd['sdvc']!r}")
                    d["sdvc"] = cmd["sdvc"]
                self.noise.set(speed_kmh=d["speedKmh"], cabin=d["cabin"], enabled=d["noise"])
                self._apply_volume()
            elif action == "hrtf":
                if cmd["hrtf"] not in ("model", "sadie"):
                    raise ValueError(f"unknown head {cmd['hrtf']!r}")
                if cmd["hrtf"] == "sadie" and not DEFAULT_SOFA.exists():
                    raise ValueError(f"measured head not downloaded: {DEFAULT_SOFA}")
                threading.Thread(target=self._rebuild, args=(cmd,), daemon=True).start()
                return {"ok": True, "busy": True}
            elif action == "alert":
                if cmd.get("stop"):
                    self.engine.alerts.stop(cmd["kind"])
                else:
                    if cmd.get("kind") not in ALERT_KINDS:
                        raise ValueError(f"unknown alert {cmd.get('kind')!r}")
                    self.engine.alerts.trigger(cmd["kind"], cmd.get("side", ""))
            elif action == "alertLevel":
                self.engine.alerts.level_dbfs = float(np.clip(cmd["db"], -40, -6))
            elif action == "upmix":
                old = dict(self.upmix)
                if "mode" in cmd:
                    if cmd["mode"] not in ("stereo", "matrix", "spatial"):
                        raise ValueError(f"unknown upmix {cmd['mode']!r}")
                    self.upmix["mode"] = cmd["mode"]
                for k in ("centre", "surround"):
                    if k in cmd:
                        self.upmix[k] = float(np.clip(cmd[k], 0, 1))
                if self.upmix["mode"] != old["mode"] and self.source_desc.get("kind") in ("file", "scene"):
                    self.engine.set_source(self._make_source(self.source_desc))
                else:
                    self._tune_upmix(self.engine.source)
            elif action == "layout":
                if cmd["layout"] not in LAYOUTS:
                    raise ValueError(f"unknown layout {cmd['layout']!r}")
                self.layout = cmd["layout"]
                if isinstance(self.engine.source, ObjectSource):
                    self.engine.source.layout = self.layout
            elif action == "crossoverPhase":
                old = self.linear_phase
                self.linear_phase = bool(cmd["linear"])
                try:
                    self._engage()
                except Exception:
                    self.linear_phase = old
                    raise
                self._levels_cache.clear()
                self._static_cache.clear()
            elif action == "dspCore":
                self.engine.set_arithmetic(str(cmd["core"]))
            elif action == "errorListen":
                if cmd.get("on") and self.engine.arithmetic in ("python", "f64"):
                    raise ValueError("pick a reduced-precision core first: with float64 the error is zero")
                self.engine.set_error_listen(60.0 if cmd.get("on") else None)
            elif action == "zones":
                self._no_blind("change sound zones")
                c = self.zone_cfg
                if "mode" in cmd:
                    if cmd["mode"] not in ("off", "seat", "split", "volumes"):
                        raise ValueError("zone mode: off, seat, split or volumes")
                    c["mode"] = cmd["mode"]
                if "seat" in cmd:
                    if cmd["seat"] not in self.hub.state.vehicle.seats:
                        raise ValueError(f"unknown seat {cmd['seat']!r}")
                    c["seat"] = cmd["seat"]
                    self.zone_report = None
                for s, v in (cmd.get("levels") or {}).items():
                    c["levels"][s] = float(np.clip(v, -30.0, 0.0))
                if c["mode"] != "off" and self._zones_active() is None:
                    threading.Thread(target=self._design_zones, args=(zones.seats_for(c["mode"], c["seat"]),),
                                     daemon=True).start()
                else:
                    self.engine.set_source(self._make_source(self.source_desc))
                    self._levels_cache.clear()
                    self._engage()
            elif action == "zonesReport":
                ready = self._zone_filters["key"] == id(self.hub.state)
                if not (ready and self.zone_cfg["seat"] in self._zone_filters["seats"]):
                    raise ValueError("turn the zone on first: its filters are designed then")
                threading.Thread(target=self._report, args=("zones",), daemon=True).start()
            elif action == "anc":
                self.anc_on = bool(cmd.get("on", True))
                if self.anc_on and self._anc["key"] != id(self.hub.state):
                    threading.Thread(target=self._compute_anc, daemon=True).start()
                self._apply_anc()
            elif action == "smallBass":
                for k in ("dynamic", "virtual"):
                    if k in cmd:
                        self.small_bass[k] = bool(cmd[k])
                if "levelDb" in cmd:
                    self.small_bass["levelDb"] = float(np.clip(cmd["levelDb"], -12.0, 3.0))
                self.engine.set_dynamic_bass(self.small_bass["dynamic"])
                self.engine.set_virtual_bass(self.small_bass["virtual"], self.small_bass["levelDb"])
            elif action == "imageCentring":
                self._no_blind("change the image centring")
                if cmd.get("on"):
                    if self._centring.get("key") != self._centring_key():
                        if self.busy:
                            raise ValueError(f"busy: {self.busy}")
                        threading.Thread(target=self._report, args=("centring",), daemon=True).start()
                        return {"ok": True, "busy": True}
                    self.image_centring = True
                else:
                    self.image_centring = False
                self.imaging = None
                self._levels_cache.clear()
                self._engage()
            elif action == "imageTestStart":
                if self.zone_cfg["mode"] != "off":
                    raise ValueError("turn sound zones off first: in zone mode every tune plays through the same zone filters")
                self._no_blind("start an image test")
                st_g = self.hub.state.graphs
                tunes = [t for t in ("default", "calibrated") if t in st_g]
                has_c = "C" in st_g[tunes[-1]]["virtualChannels"]
                modes = ["stereo", "spatial"] if has_c else ["stereo"]
                conds = []
                for tune in tunes:
                    rep_t = imaging.report(self._graph(tune), self.preset, self.hub.state.irs, self.hub.state.vehicle,
                                           self.hub.state.positions, self.hub.head,
                                           centre=self.upmix["centre"], surround=self.upmix["surround"])
                    if not rep_t.get("available") or self.seat not in rep_t["seats"]:
                        raise ValueError("no binaural responses for this seat")
                    for m in modes:
                        conds.append({"id": f"{tune}/{m}", "tune": tune, "mode": m,
                                      "predictedDeg": rep_t["seats"][self.seat]["modes"][m]["azimuthDeg"]})
                self.image_test = ImageTest(conds, int(cmd.get("repeats", 2)))
                self.image_test.seat, self.image_test.preset = self.seat, self.preset
                self._before_test = (self.tune, dict(self.source_desc))
                self._image_condition()
            elif action == "imageAnswer":
                if not self.image_test or self.image_test.done:
                    raise ValueError("no image test running")
                self.image_test.answer(float(cmd["azimuthDeg"]))
                if self.image_test.done:
                    self._end_image_test()
                else:
                    self._image_condition()
            elif action == "imageTestStop":
                if self.image_test and not self.image_test.done:
                    self._end_image_test()
                self.image_test = None
            elif action in ("precision", "robustness", "imaging"):
                if self.busy:
                    raise ValueError(f"busy: {self.busy}")
                threading.Thread(target=self._report, args=(action,), daemon=True).start()
                return {"ok": True, "busy": True}
            elif action == "mute":
                self.engine.muted = bool(cmd["muted"])
            elif action == "source":
                desc = {k: v for k, v in cmd.items() if k != "action"}
                src = self._make_source(desc)          # a rejected source must not replace the playing one
                self.source_desc = desc
                self.engine.set_source(src)
                self._engage()
            elif action == "tone":
                def change():
                    for k in ("bassDb", "trebleDb"):
                        if k in cmd:
                            self.tone[k] = float(np.clip(cmd[k], -6, 6))
                self._try_graph(change)
            elif action == "tuneEdit":
                self._no_blind("edit a tune")
                # Editing always means listening to the edit: switch to the manual tune.
                self.tune = "manual"
                self._try_graph(lambda: self.manual.apply_op(cmd["slot"], cmd["op"], cmd))
            elif action == "manualBase":
                self._no_blind("change the base tune")
                if cmd["base"] not in st.graphs:
                    raise ValueError(f"tune {cmd['base']!r} not available")
                self._try_graph(lambda: setattr(self.manual, "base", cmd["base"]))
            elif action == "saveTune":
                return {"ok": True, "path": str(self._save_tune(str(cmd.get("name") or "tune")))}
            elif action == "loadTune":
                self._no_blind("load a tune")
                data = json.loads((self.tunes_dir / f"{_safe_name(cmd['name'])}.json").read_text(encoding="utf-8"))
                self.tune = "manual"
                self._try_graph(lambda: (setattr(self, "manual", ManualTune.from_dict(data["manual"])),
                                         self.tone.update(data.get("tone", {}))))
            elif action == "target":
                threading.Thread(target=self._rebuild, args=(cmd,), daemon=True).start()
                return {"ok": True, "busy": True}
            elif action == "solo":
                self.solo = set(cmd.get("solo", []))
                self.muted = set(cmd.get("muted", []))
                self._apply_solo()
            elif action in ("attach", "detach", "headYaw"):
                threading.Thread(target=self._rebuild, args=(cmd,), daemon=True).start()
                return {"ok": True, "busy": True}
            else:
                raise ValueError(f"unknown action {action!r}")
        return {"ok": True}

    # ---- listening conditions ----------------------------------------------------------------

    def speed_offset_db(self) -> float:
        d = self.drive
        return speed_volume_offset_db(d["speedKmh"], d["cabin"], SDVC[d["sdvc"]])

    def effective_volume_db(self) -> float:
        """Knob + speed-dependent volume, never above 0 dB (the limit the tune's headroom is set for)."""
        return float(np.clip(self.volume_db + self.speed_offset_db(), -60, 0))

    def _loudness_eq(self, volume_db: float) -> iso226.LoudnessEq:
        key = (round(volume_db * 2) / 2, self.loudness["refPhon"])
        if key not in self._loud_cache:
            if len(self._loud_cache) > 256:
                self._loud_cache.clear()
            self._loud_cache[key] = iso226.design(key[0], key[1], self.engine.fs)
        return self._loud_cache[key]

    def _apply_volume(self) -> None:
        v = self.effective_volume_db()
        self.engine.volume_db = v
        if self.loudness["on"]:
            eq = self._loudness_eq(v)
            self.engine.loudness.set(eq.sos() if eq.sections else None)
        elif not self.engine.loudness.bypass:
            self.engine.loudness.set(None)

    def _apply_headphone(self) -> None:
        prof = self.headphones[self.headphone]
        self.renderer.headphone_eq.set(prof.sos(self.engine.fs), prof.gain())

    def _listening_view(self) -> dict[str, Any]:
        d, v = self.drive, self.effective_volume_db()
        f = np.geomspace(20, 20000, 96)
        prof = self.headphones[self.headphone]
        loud = self._loudness_eq(v) if self.loudness["on"] else None
        ns = noise_spectrum(d["speedKmh"], d["cabin"]) if d["speedKmh"] > 0 else None
        head = self.hub.head
        return {
            "head": {"id": "sadie" if isinstance(head, SofaHead) else "model",
                     "name": f"SADIE II KEMAR ({head.name}, {head.n_directions} directions)" if isinstance(head, SofaHead)
                     else "Spherical head + pinna model",
                     "options": [{"id": "model", "name": "Spherical head + pinna model", "available": True},
                                 {"id": "sadie", "name": "Measured: SADIE II KEMAR", "available": DEFAULT_SOFA.exists()}]},
            "headphone": {"id": self.headphone, "options": [{"id": k, "name": p.name, "target": p.target}
                                                           for k, p in self.headphones.items()],
                          "profile": prof.as_dict(), "freqs": [round(x, 1) for x in f],
                          "curveDb": [round(float(x), 2) for x in prof.response_db(f, self.engine.fs)]},
            "volume": {"knobDb": self.volume_db, "speedOffsetDb": round(self.speed_offset_db(), 2),
                       "effectiveDb": round(v, 2)},
            "loudness": {**self.loudness, "phonNow": iso226.equivalent_phon(v, self.loudness["refPhon"]),
                         "freqs": [round(x, 1) for x in f],
                         "targetDb": [round(float(x), 2) for x in iso226.compensation_db(f, v, self.loudness["refPhon"])],
                         "curveDb": None if loud is None else [
                             round(float(x), 2) for x in 20 * np.log10(np.abs(_resp(loud, f, self.engine.fs)))],
                         "fitErrorDb": None if loud is None else round(loud.max_error_db, 2)},
            "drive": {**d, "laeq": None if ns is None else round(ns.laeq, 1), "cabins": CABINS,
                      "sdvcOptions": list(SDVC),
                      "bands": None if ns is None else [float(b) for b in ns.bands],
                      "bandsDb": None if ns is None else {k: [round(float(x), 1) for x in v_]
                                                          for k, v_ in ({"total": ns.total} | ns.by_source).items()}},
        }

    def _set_preset(self, preset: str) -> None:
        if preset not in self.engine.graph["presets"]:
            raise ValueError(f"unknown preset {preset!r}")
        self.preset = preset
        self._engage(self.engine.graph)

    def _apply_solo(self) -> None:
        ids = self.engine.output_ids
        gains = {}
        for oid in ids:
            slot = oid[2:]
            if (self.solo and slot not in self.solo) or slot in self.muted:
                gains[oid] = 0.0
        self.engine.set_output_gains(gains)

    def _rebuild(self, cmd: dict[str, Any]) -> None:
        action = cmd["action"]
        self.busy = {"attach": f"adding {cmd.get('module')} to {cmd.get('slot')}",
                     "detach": f"removing {cmd.get('slot')}", "headYaw": "turning head",
                     "hrtf": "rendering every seat with the new head",
                     "target": "re-tuning to the new target"}[action]
        try:
            if action == "attach":
                at = tuple(cmd["at"]) if cmd.get("at") else None
                st = self.hub.attach(cmd["slot"], cmd["module"], at)
            elif action == "detach":
                st = self.hub.detach(cmd["slot"])
            elif action == "target":
                t = self.target
                self.target = TargetCurve(bass_db=float(np.clip(cmd.get("bassDb", t.bass_db), 0, 15)),
                                          bass_hz=float(np.clip(cmd.get("bassHz", t.bass_hz), 40, 200)),
                                          tilt_db_per_oct=float(np.clip(cmd.get("tiltDbPerOct", t.tilt_db_per_oct), -3, 1)),
                                          tilt_start_hz=t.tilt_start_hz)
                self.hub.cal_config = CalibrationConfig(target=self.target)
                st = self.hub._commit()
            elif action == "hrtf":
                yaw = self.hub.head.yaw_deg
                self.hub.head = SofaHead(yaw_deg=yaw) if cmd["hrtf"] == "sadie" else HeadModel(yaw_deg=yaw)
                st = self.hub._commit()
            else:
                self.hub.head = replace(self.hub.head, yaw_deg=float(cmd["deg"]))
                st = self.hub._commit()
            with self._lock:
                if self.image_test and not self.image_test.done:
                    self._end_image_test()
                self.image_test = None             # the responses changed under the test
                self.imaging = None
                if self.tune not in self._tunes():
                    self.tune = "default"
                graph = self._graph(self.tune)
                if self.preset not in graph["presets"]:
                    self.preset = graph["presets"][-1]
                self.blind = None                  # the tunes changed under the test
                self._levels_cache.clear()
                self._engage(graph)
                self.renderer.update(st.irs, self.seat)
                self.analyzer = SeatAnalyzer(st.vehicle, st.measurements, self.target.db) if st.measurements else None
                self._static_cache.clear()
                self.solo &= set(st.positions)
                self.muted &= set(st.positions)
                self._apply_solo()
                self._alert_layout()
            self.last_error = ""
        except Exception as exc:
            self.last_error = f"{action} failed: {exc}"
        finally:
            self.busy = ""
            self.rev += 1

    def _save_tune(self, name: str) -> Path:
        self.tunes_dir.mkdir(parents=True, exist_ok=True)
        path = self.tunes_dir / f"{_safe_name(name)}.json"
        t = self.target
        path.write_text(json.dumps({
            "name": name, "vehicle": self.hub.state.vehicle.id, "topologyHash": self.hub.state.topology.hash,
            "manual": self.manual.as_dict(), "tone": self.tone,
            "target": {"bassDb": t.bass_db, "bassHz": t.bass_hz, "tiltDbPerOct": t.tilt_db_per_oct},
            "graph": self._graph("manual"),
        }, indent=1), encoding="utf-8")
        return path

    # ---- views -----------------------------------------------------------------------------------

    def _headroom_view(self) -> dict[str, Any]:
        h = self.engine.headroom
        return {"pregainDb": h.pregain_db, "peakGainDb": h.peak_gain_db, "worstOutput": h.worst_output,
                "worstCase": h.worst_case, "allCorrelatedDb": h.all_correlated_db, "perOutput": h.per_output_db,
                "trimDb": round(self.engine.trim_db, 2)}

    def _headroom_notes(self) -> list[dict[str, str]]:
        h = self.engine.headroom
        if h.pregain_db > -3:
            return []
        return [{"level": "info", "code": "headroom", "where": h.worst_output,
                 "message": f"input turned down {-h.pregain_db:.1f} dB: {h.worst_output} gets +{h.peak_gain_db:.1f} dB "
                            f"({h.worst_case}). EQ boosts and bass sums cost maximum loudness, not clean sound."}]

    def state(self) -> dict[str, Any]:
        hidden = bool(self.blind and not self.blind.done) or bool(self.image_test and not self.image_test.done)
        levels = self.levels()
        st = self.hub.state
        v = st.vehicle
        graph = st.graphs.get(self.tune, st.graphs["default"])
        outputs = {o["slot"]: o for o in graph["outputs"]}
        slots = []
        for sid, s in self.hub.base_vehicle.slots.items():
            placed = v.slots[sid]
            desc = self.hub.modules.get(sid)
            slots.append({
                "id": sid, "free": s.free, "pos": placed.pos, "group": placed.group,
                "allowedKinds": list(s.allowed_kinds) if s.allowed_kinds else None,
                "module": None if desc is None else {"model": desc.model, "kind": desc.kind, "fMinHz": desc.f_min_hz,
                                                     "fMaxHz": desc.f_max_hz},
                "physical": st.positions.get(sid),
                "playing": sid in outputs,
                "location": (lambda loc: None if loc is None else {
                    "pos": loc.pos, "group": loc.group, "reason": loc.reason, "uncertaintyM": loc.uncertainty_m,
                    "confident": loc.confident})(st.locations.get(sid)),
            })
        cal = st.calibration
        return {
            "vehicle": v.id,
            "cabin": {"boxMin": v.cabin["boxMin"], "boxMax": v.cabin["boxMax"]} if v.cabin else None,
            "acoustics": None if not st.measurements or not st.measurements.cabin else st.measurements.cabin.__dict__,
            "seats": [{"name": s.name, "ear": s.ear, "row": s.row, "side": s.side} for s in v.seats.values()],
            "slots": slots,
            "library": {k: {"kind": d.kind, "model": d.model, "fMinHz": d.f_min_hz, "fMaxHz": d.f_max_hz}
                        for k, d in self.hub.library.items()},
            "groups": {g: [m.slot for t in p.tiers for m in t.modules] for g, p in st.topology.groups.items()},
            "presets": graph["presets"],
            "presetSeats": {p: list(v.presets[p]) for p in graph["presets"]},
            "tunes": self._tunes(),
            "manual": self.manual.as_dict(), "manualBase": self._manual_base(),
            "target": {"bassDb": self.target.bass_db, "bassHz": self.target.bass_hz,
                       "tiltDbPerOct": self.target.tilt_db_per_oct},
            "savedTunes": sorted(p.stem for p in self.tunes_dir.glob("*.json")) if self.tunes_dir.exists() else [],
            "outputs": [{"slot": o["slot"], "kind": o["module"]["kind"], "group": o["src"][2:],
                         "filters": [{"index": i, "role": f.get("role"), "type": f["type"], "fcHz": f.get("fcHz"),
                                      "edited": f.get("edited", False)} for i, f in enumerate(o["filters"])],
                         "autoEq": [{"type": f["type"], "fcHz": f.get("fcHz"), "q": f.get("q"), "gainDb": f.get("gainDb"),
                                     "role": f.get("role")} for f in o["eq"] + o["presets"].get(self.preset, {}).get("eq", [])
                                    if f.get("role") != "manual-eq"]}
                        for o in self._graph(self.tune)["outputs"]],
            "channels": graph["virtualChannels"],
            "settings": {"seat": self.seat, "preset": self.preset, "tune": "hidden" if hidden else self.tune,
                         "volumeDb": self.volume_db, "effectiveVolumeDb": self.engine.volume_db,
                         "muted": self.engine.muted, "source": self.source_desc, "solo": sorted(self.solo),
                         "mutedOutputs": sorted(self.muted), "tone": self.tone, "headYaw": self.hub.head.yaw_deg},
            "issues": [{"level": i.level, "code": i.code, "message": i.message, "where": i.where} for i in st.issues]
                      + protection_warnings(self.engine.graph) + ([] if hidden else self._headroom_notes()),
            "match": {"on": self.match or bool(self.blind),
                      "levels": {} if hidden else {t: round(float(v), 2) for t, v in levels.items()},
                      "offsets": {} if hidden else {t: float(v) for t, v in match_offsets(levels).items()}},
            "headroom": None if hidden else self._headroom_view(),
            "blind": None if not self.blind else self.blind.public(),
            "listening": self._listening_view(),
            "program": self._program_view(),
            "dsp": self._dsp_view(),
            "smallBass": self._small_bass_view(),
            "zones": self._zones_view(),
            "anc": self._anc_view(),
            "imaging": None if hidden else self._imaging_view(),
            "imageTest": None if not self.image_test else {**self.image_test.public(), "seat": self.image_test.seat,
                                                            "preset": self.image_test.preset},
            "alerts": {**self.engine.alerts.status(), "levelDb": self.engine.alerts.level_dbfs,
                       "kinds": [{"id": k.id, "name": k.name, "priority": k.priority, "safety": k.safety,
                                  "duckDb": k.music_duck_db, "loop": k.loop} for k in ALERT_KINDS.values()],
                       "routes": {z: {"outputs": o, "why": w} for z, (o, w) in self.engine.alerts.routes().items()}},
            "metrics": [] if not cal else [{"preset": p, "seat": s, **m} for (p, s), m in cal.metrics.items()],
            "topologyHash": st.topology.hash,
            "audio": {"backend": type(self.backend).__name__, "note": self.audio_note},
            "busy": self.busy, "error": self.last_error, "rev": self.rev,
        }

    def static_view(self) -> dict[str, Any]:
        if self.analyzer is None:
            return {}
        src = self.source_desc
        channels = tuple(src.get("channels", ("FL", "FR"))) if src.get("kind") in ("pink", "sine") else ("FL", "FR")
        key = (self.hub.state.topology.hash, self.tune, self.preset, channels, bool(src.get("correlated")),
               tuple(sorted(self.solo)), tuple(sorted(self.muted)), self._tone_key())
        if key not in self._static_cache:
            graph = self._graph(self.tune)
            if self.solo or self.muted:
                graph = dict(graph, outputs=[o for o in graph["outputs"]
                                             if (not self.solo or o["slot"] in self.solo) and o["slot"] not in self.muted])
            views = self.analyzer.static(graph, self.preset, channels, bool(src.get("correlated")))
            self._static_cache[key] = {s: v.as_dict() for s, v in views.items()}
        return self._static_cache[key]

    def response_view(self) -> dict[str, Any]:
        """1/12-octave response at every seat, for every available tune (A/B), current preset/source."""
        if self.analyzer is None:
            return {}
        src = self.source_desc
        channels = tuple(src.get("channels", ("FL", "FR"))) if src.get("kind") in ("pink", "sine") else ("FL", "FR")
        key = ("fine", self.hub.state.topology.hash, self.preset, channels, bool(src.get("correlated")),
               self._tone_key())
        if key not in self._static_cache:
            out: dict[str, Any] = {"preset": self.preset, "channels": list(channels), "tunes": {}}
            for tune in sorted(self.hub.state.graphs) + (["manual"] if self.manual.outputs else []):
                graph = self._graph(tune)
                if self.preset in graph["presets"]:
                    out["tunes"][tune] = self.analyzer.fine(graph, self.preset, channels, bool(src.get("correlated")))
            self._static_cache[key] = out
        return self._static_cache[key]

    def eq_view(self) -> dict[str, Any]:
        """What every output's filters do, for the current tune and preset (electrical, not acoustic)."""
        key = ("eq", self.hub.state.topology.hash, self.tune, self.preset, self._tone_key())
        if key in self._static_cache:
            return self._static_cache[key]
        graph = self._graph(self.tune)
        fs, preset = graph["sampleRate"], self.preset
        f = np.geomspace(20, 20000, 241)                              # 24 points per octave
        db = lambda h: [round(float(v), 2) for v in 20 * np.log10(np.maximum(np.abs(h), 1e-6))]  # noqa: E731
        tone = _stages_response(graph["master"]["filters"], f, fs)
        outs = []
        for o in graph["outputs"]:
            p = o["presets"].get(preset)
            if p is None:
                continue
            xo = _stages_response(o["filters"], f, fs)
            auto = [st for st in o["eq"] + p["eq"] if st.get("role") != "manual-eq"]
            man = [st for st in o["eq"] if st.get("role") == "manual-eq"]
            cab = _stages_response(auto, f, fs)
            pre = _stages_response(man, f, fs)
            gain = 10 ** (p["gainDb"] / 20)
            listed = [{"role": st.get("role", ""), "type": st["type"], "fcHz": st.get("fcHz"), "q": st.get("q"),
                       "gainDb": st.get("gainDb")} for st in o["filters"] + o["eq"] + p["eq"]]
            outs.append({
                "slot": o["slot"], "group": o["src"][2:], "kind": o["module"]["kind"], "model": o["module"]["model"],
                "gainDb": p["gainDb"], "delayMs": round(1000 * p["delaySamples"] / fs, 3), "polarity": o["polarity"],
                "crossover": db(xo), "autoEq": db(cab), "manualEq": db(pre), "eq": db(cab * pre),
                "total": db(xo * cab * pre * tone * gain), "filters": listed,
            })
        out = {"tune": self.tune, "preset": preset, "freqs": [round(float(x), 2) for x in f],
               "tone": db(tone), "toneSettings": self.tone, "outputs": outs}
        self._static_cache[key] = out
        return out

    def map_view(self, band_hz: float, tune: str | None = None, slot: str | None = None) -> dict[str, Any]:
        """Sound-pressure map of one 1/3-octave band on a plane at ear height (dB vs the cabin average)."""
        from . import fieldmap
        from .analysis import BANDS_HZ
        from .cabin import CabinModel
        from .measure import module_chain

        st = self.hub.state
        if not st.vehicle.cabin:
            return {}
        band = float(BANDS_HZ[int(np.argmin(np.abs(np.log(BANDS_HZ / band_hz))))])
        tune = tune if tune in self._tunes() else self.tune
        src = self.source_desc
        channels = tuple(src.get("channels", ("FL", "FR"))) if src.get("kind") in ("pink", "sine") else ("FL", "FR")
        key = ("map", st.topology.hash, band, tune, self.preset, channels, bool(src.get("correlated")), slot or "",
               self._tone_key())
        if key in self._static_cache:
            return self._static_cache[key]
        if getattr(self, "_map_cabin_id", None) != st.vehicle.id:
            self._map_cabin = CabinModel(st.vehicle, seed=self.hub.seed)
            self._map_cabin_id, self._greens = st.vehicle.id, {}
        cabin = self._map_cabin
        ear_z = float(np.mean([s.ear[2] for s in st.vehicle.seats.values()]))
        pts, xs, ys = fieldmap.grid(cabin, ear_z)
        fr = fieldmap.band_freqs(band)
        graph = self._graph(tune)
        outs = [o for o in graph["outputs"] if self.preset in o["presets"] and (not slot or o["slot"] == slot)]
        feeds = []
        for ch in channels:
            if ch not in graph["virtualChannels"]:
                continue
            h = channel_to_outputs(graph, ch, fr, self.preset)
            feed = {}
            for o in outs:
                if o["id"] in h:
                    feed[o["slot"]] = h[o["id"]] * module_chain(self.hub.modules[o["slot"]], o["slot"], fr, self.hub.seed)
            feeds.append(feed)
        if src.get("correlated") and feeds:
            keys = set().union(*feeds)
            feeds = [{k: sum(f.get(k, 0) for f in feeds) for k in keys}]
        feeds = [f for f in feeds if f]
        sources = {sl: np.asarray(st.positions[sl], dtype=float) for sl in set().union(*feeds)} if feeds else {}
        if not feeds:
            return {"bandHz": band, "tune": tune, "empty": True,
                    "note": "the selected speaker does not play from the current source channels"}
        greens = {}
        for sl, pos in sources.items():
            gk = (sl, tuple(np.round(pos, 3)), band)
            if gk not in self._greens:
                self._greens[gk] = fieldmap.green(cabin, pos, pts, fr)
            greens[sl] = self._greens[gk]
        power = fieldmap.band_map(cabin, sources, feeds, pts, fr, greens)
        out = fieldmap.summarize(power, xs, ys, {n: s.ear[:2] for n, s in st.vehicle.seats.items()})
        out.update({"bandHz": band, "tune": tune, "preset": self.preset, "channels": list(channels),
                    "slot": slot or None, "earZ": round(ear_z, 2),
                    "regime": "modes (standing waves)" if band <= 160 else "transition" if band <= 315 else
                              "direct sound + reflections"})
        self._static_cache[key] = out
        return out

    def _analysis_loop(self) -> None:
        while self._running:
            t0 = time.perf_counter()
            try:
                with self._lock:
                    analyzer, graph, preset = self.analyzer, self.engine.graph, self.preset
                if analyzer is not None:
                    views = analyzer.live(graph, preset, self.engine.taps(), self.engine.fs)
                    meters = {oid[2:]: {"peak": round(m.peak_dbfs, 1), "rms": round(m.rms_dbfs, 1), "clips": m.clips}
                              for oid, m in self.engine.meters.items() if oid in self.engine.output_ids}
                    self._live = {
                        "t": time.time(),
                        "seats": {s: {"total": v.total_db, "contributions": v.contributions_db, "summation": v.summation_db}
                                  for s, v in views.items()},
                        "meters": meters,
                        "ears": [round(x, 1) for x in self.renderer.ear_peak_dbfs],
                        "cpu": round(self.engine.cpu_load * 100, 1),
                        "protection": {oid[2:]: {"gr": p.gain_reduction_db, "x": p.excursion_mm, "xmax": p.xmax_mm,
                                                 "coil": p.coil_load, "magnet": p.magnet_load, "thermalDb": p.thermal_db,
                                                 "events": p.limiting, "bassCut": p.bass_cut_db}
                                       for oid, p in self.engine.protection().items()},
                        "xruns": self.backend.xruns,
                        "busy": self.busy,
                        "rev": self.rev,
                        "seat": self.seat,
                        "alerts": self.engine.alerts.status(),
                        "program": self._program_view(),
                    }
            except Exception as exc:          # keep the monitor alive; surface the error
                self.last_error = f"analysis: {exc}"
            time.sleep(max(0.0, 0.16 - (time.perf_counter() - t0)))

    def live(self) -> dict[str, Any]:
        return self._live

    def close(self) -> None:
        self._running = False
        self.backend.stop()


# ---- HTTP ------------------------------------------------------------------------------------------

_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".svg": "image/svg+xml"}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:   # quiet
            pass

        def _json(self, obj: Any, status: int = 200) -> None:
            body = json.dumps(obj, default=_jsonable).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/state":
                return self._json(app.state())
            if path == "/api/live":
                return self._json(app.live())
            if path == "/api/static":
                return self._json(app.static_view())
            if path == "/api/response":
                return self._json(app.response_view())
            if path == "/api/eq":
                return self._json(app.eq_view())
            if path == "/api/map":
                q = parse_qs(urlparse(self.path).query)
                return self._json(app.map_view(float(q.get("band", ["63"])[0]), q.get("tune", [None])[0],
                                               q.get("slot", [None])[0] or None))
            if path == "/api/stream":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while app._running:
                        self.wfile.write(f"data: {json.dumps(app.live(), default=_jsonable)}\n\n".encode())
                        self.wfile.flush()
                        time.sleep(0.16)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return
                return
            name = {"/": "index.html", "": "index.html", "/monitor": "monitor.html"}.get(path, path.lstrip("/"))
            file = (STATIC_DIR / name).resolve()
            if STATIC_DIR.resolve() not in file.parents or not file.is_file():
                self.send_error(404)
                return
            body = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", _TYPES.get(file.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            if urlparse(self.path).path != "/api/control":
                self.send_error(404)
                return
            try:
                cmd = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                self._json(app.control(cmd))
            except Exception as exc:
                self._json({"ok": False, "error": str(exc)}, 400)

    return Handler


def _jsonable(o: Any) -> Any:
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, tuple):
        return list(o)
    return str(o)


def serve(app: App, port: int = 8765) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    server.daemon_threads = True
    return server


def _safe_name(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in "-_ " else "_" for c in name).strip()
    return keep[:60] or "tune"
