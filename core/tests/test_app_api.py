"""The headphone app's HTTP API, end to end on a local port, without an audio device."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ics_core.app import App, serve

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

pytestmark = pytest.mark.slow       # builds a full hub with binaural responses


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("app")
    app = App(EXAMPLES / "installs" / "sedan-full.yaml", audio=False, cache_dir=REPO_CACHE, tunes_dir=tmp / "tunes")
    server = serve(app, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if r.headers.get_content_type() == "application/json" else raw.decode()

    yield call
    server.shutdown()
    app.close()


REPO_CACHE = EXAMPLES.parent / "out" / "cache"


def test_pages_are_served(api):
    assert "ICS Studio" in api("/")
    assert "Monitor" in api("/monitor")


def test_state_describes_the_install(api):
    s = api("/api/state")
    assert len(s["outputs"]) == 20
    assert {"default", "calibrated", "manual"} <= set(s["tunes"])


def test_every_view_has_data(api):
    assert all(t["seats"] for t in api("/api/response")["tunes"].values())
    assert api("/api/eq")["outputs"]
    m = api("/api/map?band=63")
    assert m["db"] and m["seats"]


def test_edit_switches_to_your_tune_and_bumps_rev(api):
    rev = api("/api/state")["rev"]
    api("/api/control", {"action": "tuneEdit", "slot": "FL_DASH_MID", "op": "trim", "db": -2})
    s = api("/api/state")
    assert s["settings"]["tune"] == "manual" and s["rev"] > rev
    assert s["manual"]["outputs"]["FL_DASH_MID"]["trimDb"] == -2


def test_unsafe_edit_is_refused_and_rolled_back(api):
    s = api("/api/state")
    tw = next(o for o in s["outputs"] if o["kind"] == "tweeter")
    stages = [f["index"] for f in tw["filters"] if f["type"].endswith("hp") and f["role"] in ("xo", "band", "bass")]
    # Move every high-pass stage to 300 Hz, one edit at a time: the edit that leaves the tweeter
    # unprotected must be refused, and the engine keeps the last safe graph.
    refused = None
    for st in stages:
        try:
            api("/api/control", {"action": "tuneEdit", "slot": tw["slot"], "op": "crossover", "stage": st, "fcHz": 300})
        except urllib.error.HTTPError as exc:
            refused = (st, exc.code)
            break
    assert refused is not None and refused[1] == 400
    after = api("/api/state")["manual"]["outputs"].get(tw["slot"], {})
    assert str(refused[0]) not in after.get("crossoverHz", {})
    api("/api/control", {"action": "tuneEdit", "slot": tw["slot"], "op": "reset"})


def test_save_and_load_round_trip(api):
    api("/api/control", {"action": "tuneEdit", "slot": "RL_DOOR", "op": "delay", "ms": 0.5})
    api("/api/control", {"action": "saveTune", "name": "test tune"})
    api("/api/control", {"action": "tuneEdit", "slot": "RL_DOOR", "op": "reset"})
    assert "RL_DOOR" not in api("/api/state")["manual"]["outputs"]
    api("/api/control", {"action": "loadTune", "name": "test tune"})
    assert api("/api/state")["manual"]["outputs"]["RL_DOOR"]["delayMs"] == 0.5


def test_bad_requests_are_rejected(api):
    for body in ({"action": "tune", "tune": "nope"}, {"action": "no-such-action"}):
        with pytest.raises(urllib.error.HTTPError):
            api("/api/control", body)


def test_level_match_trims_louder_tunes(api):
    api("/api/control", {"action": "match", "on": True})
    s = api("/api/state")
    off = s["match"]["offsets"]
    assert off and min(off.values()) < 0 and max(off.values()) == 0        # quieter tunes are the reference; never boosted
    api("/api/control", {"action": "tune", "tune": "default"})
    assert api("/api/state")["headroom"]["trimDb"] == off["default"]
    api("/api/control", {"action": "match", "on": False})
    assert api("/api/state")["headroom"]["trimDb"] == 0
    api("/api/control", {"action": "match", "on": True})


def test_blind_test_hides_the_answer_until_it_ends(api):
    api("/api/control", {"action": "blindStart", "mode": "abx", "tunes": ["default", "calibrated"], "trials": 3})
    s = api("/api/state")
    assert s["settings"]["tune"] == "hidden" and s["headroom"] is None
    assert s["match"]["on"] and not s["match"]["offsets"]
    assert "default" not in json.dumps(s["blind"]) and "calibrated" not in json.dumps(s["blind"])
    with pytest.raises(urllib.error.HTTPError):                           # no peeking by name, no edits
        api("/api/control", {"action": "tune", "tune": "default"})
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", {"action": "tuneEdit", "slot": "FL_DASH_MID", "op": "trim", "db": -1})
    api("/api/control", {"action": "blindPlay", "label": "X"})
    for _ in range(3):
        api("/api/control", {"action": "blindAnswer", "choice": "A"})
    b = api("/api/state")["blind"]
    assert b["done"] and b["result"]["tunes"] == ["default", "calibrated"] and 0 < b["result"]["p"] <= 1
    api("/api/control", {"action": "blindStop"})
    assert api("/api/state")["blind"] is None


def test_live_frame_reports_protection(api):
    import time
    time.sleep(0.5)
    f = api("/api/live")
    p = f["protection"]["SUB_TRUNK"]
    assert p["xmax"] == 13 and p["x"] is not None and p["gr"] >= 0
    assert f["protection"]["FL_PILLAR"]["x"] is None                     # tweeters: no excursion model


def test_listening_conditions_round_trip(api):
    s = api("/api/state")["listening"]
    assert s["head"]["id"] in ("model", "sadie")
    assert {"none"} <= {o["id"] for o in s["headphone"]["options"]}
    api("/api/control", {"action": "headphone", "id": "none"})
    api("/api/control", {"action": "volume", "db": -30})
    api("/api/control", {"action": "loudness", "on": True, "refPhon": 80})
    api("/api/control", {"action": "drive", "speedKmh": 100, "noise": True, "cabin": "typical", "sdvc": "medium"})
    st = api("/api/state")
    L = st["listening"]
    assert L["headphone"]["id"] == "none" and L["headphone"]["profile"]["bands"] == []
    assert L["loudness"]["on"] and L["loudness"]["fitErrorDb"] <= 1.0
    assert L["drive"]["laeq"] == pytest.approx(67.0, abs=0.1)
    assert L["volume"]["knobDb"] == -30 and L["volume"]["speedOffsetDb"] > 5
    assert st["settings"]["effectiveVolumeDb"] == pytest.approx(L["volume"]["effectiveDb"], abs=0.01)
    api("/api/control", {"action": "volume", "db": -2})          # knob + speed offset is held at 0 dB
    assert api("/api/state")["listening"]["volume"]["effectiveDb"] == 0
    api("/api/control", {"action": "drive", "speedKmh": 0, "noise": False, "sdvc": "off"})
    api("/api/control", {"action": "loudness", "on": False})
    api("/api/control", {"action": "volume", "db": -18})


@pytest.mark.parametrize("cmd", [{"action": "headphone", "id": "nope"}, {"action": "drive", "cabin": "bus"},
                                 {"action": "drive", "sdvc": "max"}, {"action": "hrtf", "hrtf": "alien"}])
def test_bad_listening_settings_are_rejected(api, cmd):
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", cmd)


def test_programme_and_alerts_round_trip(api):
    api("/api/control", {"action": "source", "kind": "scene"})
    api("/api/control", {"action": "upmix", "mode": "spatial", "centre": 0.5, "surround": 0.2})
    p = api("/api/state")["program"]
    assert p["upmix"] == {"mode": "spatial", "centre": 0.5, "surround": 0.2} and p["latencyMs"] == pytest.approx(5.33, abs=0.01)
    api("/api/control", {"action": "source", "kind": "immersive"})
    api("/api/control", {"action": "layout", "layout": "5.1"})
    p = api("/api/state")["program"]
    assert p["layout"] == "5.1" and len(p["objects"]) == 6
    a = api("/api/state")["alerts"]
    assert a["routes"]["driver"]["outputs"] and {k["id"] for k in a["kinds"]} >= {"collision", "seatbelt", "nav", "indicator"}
    api("/api/control", {"action": "alertLevel", "db": -20})
    api("/api/control", {"action": "alert", "kind": "indicator"})
    assert any(p["id"] == "indicator" for p in api("/api/state")["alerts"]["playing"])
    api("/api/control", {"action": "alert", "kind": "indicator", "stop": True})
    s = api("/api/state")["alerts"]
    assert s["levelDb"] == -20 and not any(p["id"] == "indicator" for p in s["playing"])
    api("/api/control", {"action": "source", "kind": "pink", "channels": ["FL", "FR"]})


@pytest.mark.parametrize("cmd", [{"action": "alert", "kind": "fire"}, {"action": "alert", "kind": "collision", "side": "up"},
                                 {"action": "upmix", "mode": "quad"}, {"action": "layout", "layout": "9.1.6"},
                                 {"action": "source", "kind": "file", "path": "no-such-file.ec3"}])
def test_bad_programme_settings_are_rejected(api, cmd):
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", cmd)


def test_dsp_core_linear_phase_and_error_listen(api):
    d = api("/api/state")["dsp"]
    assert d["core"] == "python" and not d["linearPhase"]["on"] and not d["errorListen"]
    assert {c["id"] for c in d["cores"]} >= {"python", "f64", "q8.24", "q8.24-ef"}
    with pytest.raises(urllib.error.HTTPError):                     # nothing to hear in float64
        api("/api/control", {"action": "errorListen", "on": True})
    api("/api/control", {"action": "crossoverPhase", "linear": True})
    d = api("/api/state")["dsp"]
    assert d["linearPhase"]["on"] and d["linearPhase"]["latencyMs"] > 0
    if d["nativeReason"] is None:
        api("/api/control", {"action": "dspCore", "core": "q8.24-ef"})
        api("/api/control", {"action": "errorListen", "on": True})
        d = api("/api/state")["dsp"]
        assert d["core"] == "q8.24-ef" and d["errorListen"]
        api("/api/control", {"action": "errorListen", "on": False})
        api("/api/control", {"action": "dspCore", "core": "python"})
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", {"action": "dspCore", "core": "q3.13"})
    api("/api/control", {"action": "crossoverPhase", "linear": False})
    d = api("/api/state")["dsp"]
    assert d["core"] == "python" and not d["linearPhase"]["on"]


def _wait_idle(api, timeout=300):      # generous: the full suite runs many reports at once
    import time
    t0 = time.time()
    while api("/api/state")["busy"]:
        assert time.time() - t0 < timeout, "report never finished"
        time.sleep(0.2)


def test_imaging_report_centring_and_image_test(api):
    api("/api/control", {"action": "imaging"})
    _wait_idle(api)
    v = api("/api/state")["imaging"]
    r = v["report"]
    assert r["available"] and set(r["seats"]) == {"driver", "passenger", "rearLeft", "rearRight"}
    assert {"stereo", "matrix", "spatial"} <= set(r["modes"])
    api("/api/control", {"action": "imageCentring", "on": True})
    _wait_idle(api)
    c = api("/api/state")["imaging"]["centring"]
    assert c["on"] and c["computed"] and c["adjustments"]["calibrated"][0]["preset"] == "driver"
    # The image test hides tune names and the imaging view, then restores the source.
    before = api("/api/state")["settings"]["source"]
    api("/api/control", {"action": "imageTestStart", "repeats": 1})
    s = api("/api/state")
    assert s["settings"]["tune"] == "hidden" and s["imaging"] is None and s["imageTest"]["trials"] == 4
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", {"action": "tune", "tune": "default"})
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", {"action": "imageAnswer", "azimuthDeg": 120})
    for a in (-10, 0, 10, 20):
        api("/api/control", {"action": "imageAnswer", "azimuthDeg": a})
    s = api("/api/state")
    res = s["imageTest"]["result"]
    assert s["imageTest"]["done"] and len(res["conditions"]) == 4 and res["meanAbsDifferenceDeg"] is not None
    assert s["settings"]["source"] == before and s["settings"]["tune"] != "hidden"
    api("/api/control", {"action": "imageTestStop"})
    api("/api/control", {"action": "imageCentring", "on": False})
    assert api("/api/state")["imageTest"] is None


def test_sound_zones_modes_report_and_guards(api):
    api("/api/control", {"action": "zones", "mode": "seat", "seat": "driver"})
    _wait_idle(api)
    z = api("/api/state")["zones"]
    assert z["playing"] and z["ready"] == ["driver"] and not api("/api/state")["error"]
    api("/api/control", {"action": "zonesReport"})
    _wait_idle(api)
    r = api("/api/state")["zones"]["report"]
    assert r["summary"]["movedZone"] > r["summary"]["movedOwn"] + 6 and r["summary"]["levelErrorDb"] <= 3
    assert len(r["bands"]) == len(r["zone"]) == len(r["tune"]) == len(r["levelDb"])
    # Two programmes: designs the passenger zone, plays the second programme on its own channel.
    api("/api/control", {"action": "zones", "mode": "split"})
    _wait_idle(api)
    z = api("/api/state")["zones"]
    assert z["playing"] and z["ready"] == ["driver", "passenger"]
    api("/api/control", {"action": "zones", "mode": "volumes", "levels": {"passenger": -40}})
    assert api("/api/state")["zones"]["levels"]["passenger"] == -30          # clipped
    with pytest.raises(urllib.error.HTTPError):                            # every tune would sound the same
        api("/api/control", {"action": "blindStart", "tunes": ["default", "calibrated"]})
    with pytest.raises(urllib.error.HTTPError):
        api("/api/control", {"action": "zones", "mode": "stadium"})
    api("/api/control", {"action": "zones", "mode": "off"})
    assert not api("/api/state")["zones"]["playing"]


def test_road_noise_cancellation_is_simulated_and_applied(api):
    api("/api/control", {"action": "drive", "speedKmh": 100, "noise": True})
    api("/api/control", {"action": "anc", "on": True})
    _wait_idle(api)
    a = api("/api/state")["anc"]
    assert a["on"] and a["ready"] and not api("/api/state")["error"]
    assert a["laeq"]["linOn"] < a["laeq"]["linOff"]
    assert a["report"]["seats"]["driver"]["micDb"] > 2
    api("/api/control", {"action": "anc", "on": False})
    assert "laeq" in api("/api/state")["anc"] and not api("/api/state")["anc"]["on"]
    api("/api/control", {"action": "drive", "speedKmh": 0, "noise": False})
