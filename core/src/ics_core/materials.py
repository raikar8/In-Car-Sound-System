"""Interior materials: absorption coefficients in octave bands.

Values are representative textbook-style figures (random-incidence absorption, octave bands
125 Hz - 4 kHz) for the kinds of materials found in car interiors. They are starting points
for simulation, not measurements of any particular vehicle; replace them with measured data
(e.g. ISO 354 / impedance-tube results from a supplier) when available.

The orders of magnitude follow published absorption tables and in-car studies, not any single
table copied verbatim: [Long2014], [Everest2015], [Kuttruff2016]. Seats and occupants as
absorbing objects follow the usual treatment of audience/seat absorption [Beranek2004].
See docs/references.md.

Surfaces use absorption *coefficients* (0..1). Seats and people are objects inside the
volume, so they use absorption *area* per item (m^2 Sabine).
"""

from __future__ import annotations

import numpy as np

OCTAVE_BANDS_HZ = np.array([125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0])

# Absorption coefficients, octave bands 125 .. 4k Hz.
SURFACE_MATERIALS: dict[str, tuple[float, ...]] = {
    # Glass: very reflective at mid/high frequencies; thin panes absorb a little at LF by flexing.
    "windshield": (0.18, 0.06, 0.04, 0.03, 0.02, 0.02),          # laminated, heavy
    "side-glass": (0.30, 0.20, 0.12, 0.08, 0.05, 0.04),          # thinner tempered pane
    "rear-glass": (0.28, 0.18, 0.10, 0.07, 0.05, 0.04),
    # Hard trims.
    "dashboard-plastic": (0.06, 0.05, 0.05, 0.05, 0.06, 0.07),
    "pillar-trim": (0.08, 0.10, 0.15, 0.25, 0.35, 0.40),         # plastic with fabric wrap
    "door-trim": (0.10, 0.10, 0.12, 0.15, 0.18, 0.20),           # plastic with cloth/leather inserts
    "door-trim-leather": (0.08, 0.08, 0.08, 0.10, 0.10, 0.10),
    "parcel-shelf": (0.10, 0.20, 0.40, 0.55, 0.60, 0.60),        # fibre board with felt
    "trunk-trim": (0.12, 0.30, 0.55, 0.65, 0.70, 0.70),          # needle felt
    # Soft surfaces.
    "carpet-automotive": (0.08, 0.24, 0.57, 0.69, 0.71, 0.73),   # carpet on felt underlay
    "headliner": (0.10, 0.30, 0.60, 0.75, 0.80, 0.80),           # fabric over foam / fibre
    "headliner-alcantara": (0.08, 0.25, 0.50, 0.65, 0.70, 0.70),
    "panoramic-glass-roof": (0.25, 0.12, 0.06, 0.04, 0.03, 0.02),
    "metal-bare": (0.02, 0.02, 0.03, 0.03, 0.04, 0.05),
}

# Absorption area per seat or person, m^2 Sabine, octave bands 125 .. 4k Hz.
SEAT_AREA_M2: dict[str, tuple[float, ...]] = {
    "cloth": (0.10, 0.25, 0.40, 0.50, 0.55, 0.55),
    "leather": (0.06, 0.10, 0.13, 0.16, 0.18, 0.18),
}
OCCUPANT_AREA_M2: tuple[float, ...] = (0.15, 0.25, 0.35, 0.42, 0.46, 0.46)


def band_curve(values: tuple[float, ...] | list[float], freqs: np.ndarray) -> np.ndarray:
    """Interpolate octave-band values onto arbitrary frequencies (log-frequency, held flat outside)."""
    f = np.clip(np.asarray(freqs, dtype=float), OCTAVE_BANDS_HZ[0], OCTAVE_BANDS_HZ[-1])
    return np.interp(np.log2(f), np.log2(OCTAVE_BANDS_HZ), np.asarray(values, dtype=float))


def resolve_surface(spec: str | dict[str, float], extra: dict[str, list[float]] | None = None) -> tuple[float, ...]:
    """Area-weighted absorption coefficients of a surface given as a material or {material: fraction}."""
    library = {**SURFACE_MATERIALS, **{k: tuple(v) for k, v in (extra or {}).items()}}
    mix = {spec: 1.0} if isinstance(spec, str) else dict(spec)
    total = sum(mix.values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"surface fractions must sum to 1, got {total:.3f} for {mix}")
    unknown = [m for m in mix if m not in library]
    if unknown:
        raise ValueError(f"unknown materials {unknown}; known: {sorted(library)}")
    return tuple(
        float(sum(frac * library[m][b] for m, frac in mix.items())) for b in range(len(OCTAVE_BANDS_HZ))
    )
