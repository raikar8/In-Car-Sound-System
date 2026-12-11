"""Does the tune still work when the listener or the passengers change?

A tune is calibrated with microphones at nominal head positions in one occupancy state. In
real use people sit taller or shorter, slide the seat, lean, and carry passengers: every
person adds absorption and blocks reflections, so the cabin's high-frequency response and
reverberation change [Kuttruff2016], and every head movement moves the ears through a
different part of the standing-wave pattern at low frequencies. A tune that fits one point
too closely (narrow, deep corrections) can make things worse a few centimetres away; that is
why the calibration fits spatially averaged, smoothed responses with cut-biased EQ
[Elliott1989], [Cecchi2011].

This module re-computes the true response at each seat under changed conditions (the
cabin model directly, no measurement noise) and compares the calibrated tune with the safe
default there, using the same deviation-from-target metric as the calibration report.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from .cabin import CabinModel
from .eqfit import db, smooth_power
from .graph import build_graph
from .measure import log_grid, mic_positions, module_chain
from .sim import predict_at_mics
from .tune import safe_default_tune

CONDITIONS: dict[str, dict[str, Any]] = {
    "nominal": {"label": "As calibrated (driver only)"},
    "forward": {"label": "Seats 10 cm forward", "shift": (0.10, 0.0, 0.0)},
    "back": {"label": "Seats 10 cm back", "shift": (-0.10, 0.0, 0.0)},
    "taller": {"label": "Taller listeners (+6 cm)", "shift": (0.0, 0.0, 0.06)},
    "lean": {"label": "Leaning 8 cm towards the door", "lean": 0.08},
    "front-pair": {"label": "Driver and front passenger", "occupants": "front"},
    "full": {"label": "All four seats occupied", "occupants": "all"},
}


def _vehicle_for(vehicle, cond: dict[str, Any]):
    seats = {}
    for name, s in vehicle.seats.items():
        dx, dy, dz = cond.get("shift", (0.0, 0.0, 0.0))
        if "lean" in cond:
            dy += -cond["lean"] if s.side == "left" else cond["lean"]
        seats[name] = replace(s, ear=(s.ear[0] + dx, s.ear[1] + dy, s.ear[2] + dz))
    return replace(vehicle, seats=seats)


def _occupants(vehicle, cond: dict[str, Any]) -> list[str] | None:
    occ = cond.get("occupants")
    if occ == "all":
        return list(vehicle.seats)
    if occ == "front":
        return [s.name for s in vehicle.seats.values() if s.row == "front"]
    return None                                       # the profile's default (as calibrated)


def true_responses(hub, cond: dict[str, Any]) -> tuple[Any, dict[str, np.ndarray], np.ndarray]:
    """(vehicle with moved seats, slot -> (mics, freqs) complex, freqs) for a condition."""
    st = hub.state
    v = _vehicle_for(st.vehicle, cond)
    cabin = CabinModel(v, occupants=_occupants(st.vehicle, cond), fs=48000, seed=hub.seed)
    grid = log_grid()
    bins = np.clip(np.round(grid / cabin.freqs[1]).astype(int), 0, len(cabin.freqs) - 1)
    mics = mic_positions(v)
    H = {}
    for slot, desc in hub.modules.items():
        src = hub.physical.get(slot) or v.slots[slot].pos
        chain = module_chain(desc, slot, cabin.freqs, hub.seed, 48000)
        H[slot] = np.array([(cabin.transfer(src, m.pos) * chain)[bins] for m in mics])
    return v, H, grid


def evaluate(hub, conditions: list[str] | None = None, preset: str = "all") -> dict[str, Any]:
    """Deviation from target (dB RMS, as in the calibration report) per condition and seat,
    for the safe default and the calibrated tune."""
    st = hub.state
    cal = st.calibration
    if cal is None or cal.tune is None:
        raise ValueError("no calibrated tune")
    from .calibrate import CalibrationConfig
    cfg = hub.cal_config or CalibrationConfig()
    target_curve = cfg.target
    graphs = {"default": build_graph(st.topology, safe_default_tune(st.topology, st.vehicle, 48000)),
              "calibrated": st.graphs["calibrated"]}
    mains = [ch for ch in ("FL", "FR") if ch in st.topology.routing]
    out: dict[str, Any] = {"preset": preset, "conditions": {}}
    for name in conditions or list(CONDITIONS):
        cond = CONDITIONS[name]
        v, H, f = true_responses(hub, cond)
        target = target_curve.db(f)
        band = (f >= cfg.metric_band_hz[0]) & (f <= cfg.metric_band_hz[1])
        norm = (f >= 300) & (f <= 3000)
        seats = {}
        mics = mic_positions(v)
        for seat in v.presets[preset]:
            idx = np.array([i for i, m in enumerate(mics) if m.seat == seat])
            row = {}
            for label, g in graphs.items():
                p = predict_at_mics(g, H, f, mains, preset, idx)
                c = db(smooth_power(f, np.mean(np.abs(p) ** 2, axis=0), 1 / 6))
                c = c - np.mean((c - target)[norm])
                dev = c - target
                row[label] = round(float(np.sqrt(np.mean((dev[band] - dev[band].mean()) ** 2))), 2)
            seats[seat] = row
        out["conditions"][name] = {"label": cond["label"], "seats": seats}
    nominal = out["conditions"].get("nominal")
    if nominal:
        worst = 0.0
        for c in out["conditions"].values():
            for seat, row in c["seats"].items():
                worst = max(worst, row["calibrated"] - nominal["seats"][seat]["calibrated"])
        out["worstDegradationDb"] = round(worst, 2)
    out["calibratedAlwaysBetter"] = all(r["calibrated"] < r["default"] for c in out["conditions"].values()
                                        for r in c["seats"].values())
    return out
