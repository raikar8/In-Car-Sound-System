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
