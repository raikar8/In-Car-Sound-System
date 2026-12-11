"""Calibration report figure (needs the optional 'plot' extra: matplotlib)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .calibrate import CalibrationResult
from .eqfit import peq_db


def plot_calibration(result: CalibrationResult, path: str | Path, title: str = "") -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    curves = result.curves
    f, target = curves["freqs"], curves["target"]
    # One panel per seat, each in the preset that best represents it.
    preferred = {}
    for (preset, seat), entry in curves["seats"].items():
        rank = {"driver": 0, "front": 1, "all": 2}.get(preset, 3)
        if seat not in preferred or rank < preferred[seat][0]:
            preferred[seat] = (rank, preset, entry)
    seats = list(preferred)
    n = len(seats) + 1
    cols = 2
    rows = (n + 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(13, 3.6 * rows), squeeze=False)
    colors = {"before": "#9aa0a6", "after": "#1a73e8", "target": "#e8710a"}

    for ax, seat in zip(axes.flat, seats):
        _, preset, entry = preferred[seat]
        m = result.metrics[(preset, seat)]
        ax.semilogx(f, target, color=colors["target"], lw=1.5, ls="--", label="target")
        ax.semilogx(f, entry["before"], color=colors["before"], lw=1.2, label=f"safe default ({m['before']:.1f} dB rms)")
        ax.semilogx(f, entry["after"], color=colors["after"], lw=1.6, label=f"calibrated ({m['after']:.1f} dB rms)")
        ax.set_title(f"{seat} seat, '{preset}' preset: FL+FR, 6-mic average, 1/6 oct")
        _style(ax)

    ax = axes.flat[len(seats)]
    fs = result.tune.sample_rate
    for slot, filters in sorted(result.tune.eq.items()):
        if filters:
            ax.semilogx(f, peq_db(filters, f, fs), lw=1, label=slot)
    for preset, per_slot in sorted(result.tune.preset_eq.items()):
        for slot, filters in sorted(per_slot.items()):
            if filters:
                ax.semilogx(f, peq_db(filters, f, fs), lw=1.4, ls=":", label=f"{slot} ({preset})")
    ax.set_title("Cabin EQ per output")
    _style(ax, ylim=(-14, 6), legend_cols=2, legend_size=6)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")

    if title:
        fig.suptitle(title)
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def _style(ax, ylim=(-15, 20), legend_cols=1, legend_size=8):
    ax.set_xlim(20, 20000)
    ax.set_ylim(*ylim)
    ax.grid(True, which="both", alpha=0.25)
    ax.set_xlabel("Hz")
    ax.set_ylabel("dB")
    ax.legend(fontsize=legend_size, ncol=legend_cols, loc="lower left")
