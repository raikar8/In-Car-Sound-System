"""Acoustic localization of modules in free slots, and role assignment from position.

Every calibration sweep gives the direct-sound arrival time of a module at 24 microphones
around the four heads. With the module's known latency and acoustic offset, each arrival is a
range measurement, so the module's position is the point whose distances best explain them:
multilateration, solved as robust non-linear least squares [Kay1993], [Gustafsson2003].
A soft-L1 loss keeps a single reflection-corrupted arrival from pulling the solution, and
the search is restricted to the cabin box.

The position then decides the role: which channel group the module joins (front, centre,
side, back, height, headrest) and therefore what it plays, how it is delayed, and how it
is crossed over with its neighbours.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

from .cabin import SPEED_OF_SOUND_M_S
from .descriptor import ModuleDescriptor
from .vehicle import Vec3, VehicleProfile


@dataclass(frozen=True)
class Location:
    pos: Vec3
    rms_residual_ms: float
    uncertainty_m: float          # 1-sigma radius from the solver's covariance
    group: str
    reason: str
    confident: bool = True        # False: bass-only module or poor fit; position is a rough guess


def locate(arrival_s: np.ndarray, mic_pos: np.ndarray, desc: ModuleDescriptor, fs: int,
           box: tuple[Vec3, Vec3]) -> tuple[np.ndarray, float, float]:
    """Position, RMS timing residual (ms) and 1-sigma position uncertainty (m)."""
    c = SPEED_OF_SOUND_M_S
    t0 = desc.latency_samples / fs + desc.acoustic_offset_mm / 1000 / c
    ranges = (np.asarray(arrival_s) - t0) * c
    lo, hi = np.asarray(box[0], float), np.asarray(box[1], float)

    def residual(p: np.ndarray) -> np.ndarray:
        return np.linalg.norm(mic_pos - p, axis=1) - ranges

    best = None
    starts = [lo + (hi - lo) * np.array(f) for f in itertools.product((0.2, 0.5, 0.8), repeat=3)]
    for p0 in starts:
        sol = least_squares(residual, p0, bounds=(lo, hi), loss="soft_l1", f_scale=0.02)
        if best is None or sol.cost < best.cost:
            best = sol
    r = residual(best.x)
    rms_ms = float(np.sqrt(np.mean(r ** 2)) / c * 1000)
    try:
        sigma2 = float(np.sum(r ** 2) / max(len(r) - 3, 1))
        cov = np.linalg.inv(best.jac.T @ best.jac) * sigma2
        unc = float(np.sqrt(np.trace(cov)))
    except np.linalg.LinAlgError:
        unc = float("inf")
    return best.x, rms_ms, unc


def assign_group(pos: Vec3, kind: str, vehicle: VehicleProfile) -> tuple[str, str]:
    """Channel group for a module at pos, with a short human-readable reason."""
    x, y, z = pos
    if kind == "subwoofer":
        return "LFE", "subwoofers play the LFE/bass-managed signal wherever they are"
    seats = list(vehicle.seats.values())
    ear_z = max(s.ear[2] for s in seats)
    # Headrest: within 25 cm of a head, behind or level with the ears.
    for s in seats:
        d = math.dist(pos, s.ear)
        if d < 0.25 and x <= s.ear[0] + 0.05:
            side = "L" if y < s.ear[1] else "R"
            group = f"HR_{s.name}_{side}"
            return group, f"{d * 100:.0f} cm from the {s.name} head, on its {'left' if side == 'L' else 'right'}"
    front_x = np.mean([s.ear[0] for s in seats if s.row == "front"])
    rear = [s.ear[0] for s in seats if s.row == "rear"]
    rear_x = np.mean(rear) if rear else front_x - 0.9
    mid_x = 0.5 * (front_x + rear_x)
    side = "L" if y < 0 else "R"
    if z >= ear_z + 0.25:
        fb = "F" if x >= mid_x else "B"
        return f"T{fb}{side}", f"{(z - ear_z) * 100:.0f} cm above ear height, {'front' if fb == 'F' else 'rear'} half"
    if abs(y) < 0.12 and x > front_x + 0.3:
        return "C", "on the centre line, ahead of the front seats"
    if x > front_x - 0.15:
        return f"F{side}", f"ahead of the front seats, {'left' if side == 'L' else 'right'} side"
    if x > rear_x - 0.3:
        return f"S{side}", "beside the rear seats"
    return f"B{side}", "behind the rear seats"


def locate_module(slot: str, desc: ModuleDescriptor, arrival_s: np.ndarray, mic_pos: np.ndarray,
                  vehicle: VehicleProfile, fs: int) -> Location:
    cab = vehicle.cabin or {}
    box = (tuple(cab.get("boxMin", (-3, -1.5, 0))), tuple(cab.get("boxMax", (3, 1.5, 2))))
    p, rms, unc = locate(arrival_s, mic_pos, desc, fs, box)
    pos = tuple(round(float(v), 3) for v in p)
    group, reason = assign_group(pos, desc.kind, vehicle)
    # Bass-only modules have no sharp direct-sound arrival, so their range measurements are
    # unreliable; a large timing residual means reflections dominated the fit.
    confident = desc.f_max_hz > 1000 and rms < 0.1 and unc < 0.10
    return Location(pos, round(rms, 3), round(unc, 3) if math.isfinite(unc) else 99.0, group, reason, confident)
