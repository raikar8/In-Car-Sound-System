"""Headphone correction: take the listener's own headphones out of the picture.

Everything in this app is heard through headphones, and headphones are far from neutral:
a closed back like the Beyerdynamic DT 770 Pro has a strong bass shelf and a treble peak
near 6.4 kHz that colour every tune you judge. A correction EQ removes that.

Which target? The binaural renderer uses a diffuse-field-equalized head (binaural.py and
hrtf.py), so the head itself adds no overall colour. Its output is meant for headphones that
are themselves diffuse-field flat [Moller1992], [Moller1995]. So the matching correction is

    correction = diffuse-field target - headphone measurement

("Diffuse field" here). AutoEQ's published profile instead aims at the Harman over-ear
target [Olive2013], a listener-preference curve that adds a bass shelf and a gentle treble
tilt on top of the diffuse field. Using it here would add the Harman bass on top of the car's
own target curve, so it is offered for comparison only.

Data come from AutoEQ [AutoEQ]: oratory1990's measurement of the stock DT 770 Pro on a GRAS
43AG-7 ear simulator, its published parametric EQ, and AutoEQ's diffuse-field target for a
GRAS/KEMAR pinna. Files live in out/headphones/<model>/ and are not committed.

The parametric format is AutoEQ's ParametricEQ.txt (Equalizer APO syntax):
    Preamp: -5.1 dB
    Filter 1: ON LSC Fc 105 Hz Gain -3.0 dB Q 0.70
LSC/HSC are shelves with the given Q; PK is a peaking filter (RBJ cookbook [RBJ]).
"""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .dsp import Biquad, _norm, peaking, response
from .eqfit import FitLimits, fit_peq, smooth_power

HEADPHONE_DIR = Path(__file__).resolve().parents[3] / "out" / "headphones"


def shelf_q(fc: float, gain_db: float, q: float, fs: float, high: bool) -> Biquad:
    """RBJ shelf parameterised by Q (as Equalizer APO's LSC/HSC with a Q value)."""
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * fc / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2 * q)
    k = 2 * math.sqrt(a) * alpha
    if high:
        return _norm(a * ((a + 1) + (a - 1) * cw + k), -2 * a * ((a - 1) + (a + 1) * cw), a * ((a + 1) + (a - 1) * cw - k),
                     (a + 1) - (a - 1) * cw + k, 2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - k)
    return _norm(a * ((a + 1) - (a - 1) * cw + k), 2 * a * ((a - 1) - (a + 1) * cw), a * ((a + 1) - (a - 1) * cw - k),
                 (a + 1) + (a - 1) * cw + k, -2 * ((a - 1) + (a + 1) * cw), (a + 1) + (a - 1) * cw - k)


@dataclass(frozen=True)
class Band:
    kind: str          # PK | LSC | HSC
    fc_hz: float
    gain_db: float
    q: float

    def biquad(self, fs: int) -> Biquad:
        if self.kind == "LSC":
            return shelf_q(self.fc_hz, self.gain_db, self.q, fs, high=False)
        if self.kind == "HSC":
            return shelf_q(self.fc_hz, self.gain_db, self.q, fs, high=True)
        return peaking(self.fc_hz, self.q, self.gain_db, fs)


@dataclass
class HeadphoneProfile:
    id: str
    name: str
    target: str                     # "diffuse-field" | "harman" | "none"
    bands: list[Band] = field(default_factory=list)
    preamp_db: float = 0.0
    source: str = ""

    def sos(self, fs: int = 48000) -> np.ndarray | None:
        if not self.bands:
            return None
        return np.array([[b.b0, b.b1, b.b2, 1.0, b.a1, b.a2] for b in (x.biquad(fs) for x in self.bands)])

    def gain(self) -> float:
        return 10 ** (self.preamp_db / 20)

    def response_db(self, freqs: np.ndarray, fs: int = 48000) -> np.ndarray:
        if not self.bands:
            return np.full(len(freqs), self.preamp_db)
        return 20 * np.log10(np.abs(response([b.biquad(fs) for b in self.bands], freqs, fs))) + self.preamp_db

    def as_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "target": self.target, "preampDb": round(self.preamp_db, 2),
                "bands": [{"kind": b.kind, "fc": b.fc_hz, "gain": b.gain_db, "q": b.q} for b in self.bands],
                "source": self.source}


NONE = HeadphoneProfile("none", "No correction", "none")

_LINE = re.compile(r"Filter\s*\d*\s*:\s*ON\s+(PK|LSC|HSC|LS|HS|PEQ)\s+Fc\s+([\d.]+)\s*Hz\s+Gain\s+([-+\d.]+)\s*dB\s+Q\s+([\d.]+)", re.I)
_PRE = re.compile(r"Preamp\s*:\s*([-+\d.]+)\s*dB", re.I)


def parse_parametric(text: str) -> tuple[list[Band], float]:
    """Parse AutoEQ / Equalizer APO parametric text: returns (bands, preamp dB). Unknown lines are ignored."""
    bands: list[Band] = []
    preamp = 0.0
    for line in text.splitlines():
        if m := _PRE.search(line):
            preamp = float(m.group(1))
        elif m := _LINE.search(line):
            kind = {"LS": "LSC", "HS": "HSC", "PEQ": "PK"}.get(m.group(1).upper(), m.group(1).upper())
            bands.append(Band(kind, float(m.group(2)), float(m.group(3)), float(m.group(4))))
    return bands, preamp


def _read_curve(path: Path, column: str) -> tuple[np.ndarray, np.ndarray]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return (np.array([float(r["frequency"]) for r in rows]), np.array([float(r[column]) for r in rows]))


def diffuse_field_profile(measurement_csv: Path, target_csv: Path, *, name: str, id: str,
                          fs: int = 48000) -> HeadphoneProfile:
    """Fit a parametric correction that makes a measured headphone diffuse-field flat."""
    f, raw = _read_curve(measurement_csv, "raw")
    ft, tgt = _read_curve(target_csv, "raw")
    tgt = np.interp(np.log(f), np.log(ft), tgt)
    grid = np.geomspace(20, 20000, 480)
    meas = np.interp(np.log(grid), np.log(f), raw)
    tgt = np.interp(np.log(grid), np.log(f), tgt)
    err = meas - tgt
    # 1/6-octave smoothing: headphone measurements above ~10 kHz vary with placement on the head.
    err = 10 * np.log10(smooth_power(grid, 10 ** (err / 10), 1 / 6))
    hi = grid > 10000
    err[hi] = err[hi] * np.clip(1 - (np.log2(grid[hi] / 10000)), 0, 1)      # fade out above 10 kHz
    err -= np.mean(err[(grid > 300) & (grid < 3000)])                        # level is set by the preamp
    limits = FitLimits(max_filters=10, max_boost_db=6.0, max_cut_db=12.0, q_max_low=6.0, q_max_high=4.0,
                       boost_min_width_oct=1 / 6, stop_db=0.5)
    peqs = fit_peq(grid, err, (20, 16000), fs, limits=limits)
    bands = [Band({"lowshelf": "LSC", "highshelf": "HSC"}.get(p.kind, "PK"), round(p.fc_hz, 1),
                  round(p.gain_db, 2), round(p.q if p.kind == "peak" else 0.7071, 3)) for p in peqs]
    prof = HeadphoneProfile(id, name, "diffuse-field", bands, 0.0, f"{measurement_csv.parent.name}: fit to diffuse field")
    # Shelves from eqfit use slope S = 1 (RBJ); S = 1 equals Q = 1/sqrt(2), so shelf_q gives the same filter.
    peak = float(np.max(prof.response_db(grid, fs)))
    prof.preamp_db = -max(peak, 0.0) - 0.1
    return prof


def available(root: Path = HEADPHONE_DIR) -> dict[str, HeadphoneProfile]:
    """Profiles found under root/<model>/: ParametricEQ.txt (Harman) and results.csv + a DF target."""
    out = {NONE.id: NONE}
    if not root.is_dir():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        label = _label(d)
        peq = d / "ParametricEQ.txt"
        meas = d / "results.csv"
        df = next(iter(sorted(d.glob("df_target*.csv"))), None)
        if meas.exists() and df is not None:
            try:
                prof = diffuse_field_profile(meas, df, name=f"{label} · diffuse field", id=f"{d.name}-df")
                out[prof.id] = prof
            except (KeyError, ValueError):
                pass
        if peq.exists():
            bands, pre = parse_parametric(peq.read_text(encoding="utf-8"))
            out[f"{d.name}-harman"] = HeadphoneProfile(f"{d.name}-harman", f"{label} · Harman (AutoEQ)", "harman",
                                                      bands, pre, f"{d.name}/ParametricEQ.txt")
    return out


def _label(d: Path) -> str:
    readme = d / "README.md"
    if readme.exists():
        first = readme.read_text(encoding="utf-8").splitlines()[:1]
        if first and first[0].startswith("#"):
            return first[0].lstrip("# ").strip()
    return d.name
