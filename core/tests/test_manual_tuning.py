"""Manual tuning layer (ics_core.manual): engineer edits applied on top of a base graph."""

from __future__ import annotations

import numpy as np
import pytest

from ics_core.engine.processor import check_protection, protection_warnings
from ics_core.graph import build_graph
from ics_core.manual import LIMITS, MAX_FILTERS, ManualTune
from ics_core.sim import _stages_response
from ics_core.topology import solve_topology
from ics_core.tune import safe_default_tune


@pytest.fixture
def graph(full_install):
    topo = solve_topology(full_install.registry, full_install.vehicle)
    return build_graph(topo, safe_default_tune(topo, full_install.vehicle))


def _out(g, slot):
    return next(o for o in g["outputs"] if o["slot"] == slot)


def _hp_stages(o):
    return [i for i, f in enumerate(o["filters"]) if f["type"].endswith("hp") and f.get("role") in ("xo", "band", "bass")]


def test_empty_tune_leaves_graph_unchanged(graph):
    g = ManualTune().apply(graph)
    assert g.pop("tuneSource") == "manual on safe-default"
    assert g == {k: v for k, v in graph.items() if k != "tuneSource"}


def test_apply_does_not_mutate_the_base(graph):
    import copy
    before = copy.deepcopy(graph)
    m = ManualTune()
    m.apply_op("FL_PILLAR", "trim", {"db": -3})
    m.apply_op("FL_PILLAR", "addFilter", {"kind": "peak", "fcHz": 5000, "q": 2, "gainDb": -4})
    m.apply(graph)
    assert graph == before


def test_peq_lands_where_asked(graph):
    m = ManualTune()
    m.apply_op("FL_DASH_MID", "addFilter", {"kind": "peak", "fcHz": 1000, "q": 1.4, "gainDb": -6})
    a, b = _out(graph, "FL_DASH_MID"), _out(m.apply(graph), "FL_DASH_MID")
    f = np.array([1000.0, 4000.0])
    diff = 20 * np.log10(np.abs(_stages_response(b["eq"], f, graph["sampleRate"]))) - \
        20 * np.log10(np.abs(_stages_response(a["eq"], f, graph["sampleRate"])))
    assert diff[0] == pytest.approx(-6, abs=0.05)
    assert abs(diff[1]) < 1.0


def test_trim_delay_invert_reach_the_output(graph):
    m = ManualTune()
    m.apply_op("RL_DOOR", "trim", {"db": -4})
    m.apply_op("RL_DOOR", "delay", {"ms": 1.5})
    m.apply_op("RL_DOOR", "invert", {"invert": True})
    a, b = _out(graph, "RL_DOOR"), _out(m.apply(graph), "RL_DOOR")
    for p in a["presets"]:
        assert b["presets"][p]["gainDb"] == pytest.approx(a["presets"][p]["gainDb"] - 4)
        shift = (b["presets"][p]["delaySamples"] - a["presets"][p]["delaySamples"]) / graph["sampleRate"] * 1000
        assert shift == pytest.approx(1.5, abs=1e-6)
    assert b["polarity"] == -a["polarity"]


def test_negative_delay_never_produces_negative_delays(graph):
    m = ManualTune()
    m.apply_op("FL_PILLAR", "delay", {"ms": -5})
    g = m.apply(graph)
    assert min(o["presets"][p]["delaySamples"] for o in g["outputs"] for p in o["presets"]) >= 0


@pytest.mark.parametrize("name,value", [("trimDb", 50), ("trimDb", -99), ("delayMs", 99), ("fcHz", 5)])
def test_values_are_clipped_to_limits(graph, name, value):
    m = ManualTune()
    op, key = {"trimDb": ("trim", "db"), "delayMs": ("delay", "ms"), "fcHz": ("crossover", "fcHz")}[name]
    args = {key: value}
    if op == "crossover":
        args["stage"] = _hp_stages(_out(graph, "FL_PILLAR"))[0]
    m.apply_op("FL_PILLAR", op, args)
    e = m.outputs["FL_PILLAR"]
    got = {"trim": e.trim_db, "delay": e.delay_ms, "crossover": next(iter(e.crossover_hz.values()), None)}[op]
    lo, hi = LIMITS[name]
    assert lo <= got <= hi


def test_filter_count_is_limited():
    m = ManualTune()
    for _ in range(MAX_FILTERS):
        m.apply_op("X", "addFilter", {"kind": "peak", "fcHz": 1000, "q": 1, "gainDb": -1})
    with pytest.raises(ValueError):
        m.apply_op("X", "addFilter", {"kind": "peak", "fcHz": 1000, "q": 1, "gainDb": -1})


def test_failed_operation_changes_nothing():
    m = ManualTune()
    m.apply_op("X", "trim", {"db": -2})
    with pytest.raises(ValueError):
        m.apply_op("X", "explode", {})
    assert m.outputs["X"].trim_db == -2


def test_reset_removes_the_edit():
    m = ManualTune()
    m.apply_op("X", "trim", {"db": -2})
    m.apply_op("X", "reset", {})
    assert "X" not in m.outputs


def test_editing_a_missing_stage_is_an_error(graph):
    m = ManualTune()
    m.apply_op("FL_PILLAR", "crossover", {"stage": 99, "fcHz": 2000})
    with pytest.raises(ValueError):
        m.apply(graph)


def test_round_trip_through_json(graph):
    import json
    m = ManualTune()
    m.apply_op("FL_PILLAR", "addFilter", {"kind": "highshelf", "fcHz": 8000, "q": 0.7, "gainDb": -2})
    m.apply_op("FL_PILLAR", "crossover", {"stage": _hp_stages(_out(graph, "FL_PILLAR"))[0], "fcHz": 3000})
    m2 = ManualTune.from_dict(json.loads(json.dumps(m.as_dict())))
    assert m2.apply(graph) == m.apply(graph)


# ---- protection: the rule that keeps drivers alive ---------------------------------------------

def _tweeter_xo(graph, fc):
    tw = next(o for o in graph["outputs"] if o["module"]["kind"] == "tweeter")
    m = ManualTune()
    for i in _hp_stages(tw):
        m.apply_op(tw["slot"], "crossover", {"stage": i, "fcHz": fc})
    return m, tw


def test_shipped_graph_is_safe(graph):
    assert check_protection(graph) == []


def test_tweeter_fed_bass_is_refused(graph):
    m, tw = _tweeter_xo(graph, 400)
    problems = check_protection(m.apply(graph))
    assert any(tw["slot"] in p for p in problems)


def test_trim_does_not_make_an_unsafe_crossover_safe(graph):
    m, tw = _tweeter_xo(graph, 400)
    m.apply_op(tw["slot"], "trim", {"db": -24})
    assert check_protection(m.apply(graph)), "a level trim must not bypass the filter-shape rule"


def test_crossover_below_rating_warns_but_is_allowed(graph):
    tw = next(o for o in graph["outputs"] if o["module"]["kind"] == "tweeter")
    hp_min = tw["module"]["hpMinHz"]
    m, _ = _tweeter_xo(graph, 0.5 * hp_min)          # allowed, but only a few dB down at 0.8 x rating
    g = m.apply(graph)
    assert check_protection(g) == []
    assert any(w["code"] == "below-rated-hp" and w["where"] == tw["slot"] for w in protection_warnings(g))


def test_random_edits_never_fool_protection(graph):
    """Property: for random tweeter crossovers, refusal matches the filter's actual attenuation."""
    rng = np.random.default_rng(0)
    tw = next(o for o in graph["outputs"] if o["module"]["kind"] == "tweeter")
    hp_min = tw["module"]["hpMinHz"]
    for fc in rng.uniform(0.2, 1.5, 12) * hp_min:
        m, _ = _tweeter_xo(graph, fc)
        refused = bool(check_protection(m.apply(graph)))
        if fc < 0.4 * hp_min:
            assert refused, f"{fc:.0f} Hz should be refused"
        if fc > 0.8 * hp_min:
            assert not refused, f"{fc:.0f} Hz should be allowed"
