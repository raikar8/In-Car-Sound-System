"""Gain structure and dynamic protection: what keeps a loud tune clean and the drivers alive.

Three layers, from slowest to fastest:

1. Gain staging (static, per graph and preset): the largest gain any input can see on its way
   to any output (EQ boosts, bass target, tone, bass-management sums). The engine scales its
   input so that this worst path just reaches full scale: it attenuates when boosts need room,
   and gives back headroom a tune leaves unused (a cut-only calibration otherwise plays many dB
   quieter than it could, clean). Balance between speakers is untouched: one pre-gain for all.
2. Thermal protection (seconds to minutes): the power delivered to each driver is averaged with
   the voice coil's and the magnet's thermal time constants (a first-order model of their
   temperature rise). Each block gets the largest gain that keeps both averages within budget
   (2x the rating for the coil, 1x for the magnet), so a cold driver may take a short burst but
   never more heat than it can shed.
2b. Dynamic bass EQ (tens of milliseconds): when the bass would drive a woofer past 80% of xmax,
   a low shelf at 1.5x its box resonance cuts only the bass, by as much as needed, and recovers
   over ~0.3 s. Without it the excursion limiter below turns the whole speaker down on every bass
   hit, voice included ("pumping"); with it the limiter only catches fast transients. Speaker
   amplifiers with excursion control work this way [Klippel], [LarsenAarts2004].
3. Excursion and peak limiting (milliseconds): a 6 ms look-ahead limiter per output keeps the
   sample peak below -1.5 dBFS and the predicted cone excursion below 90% of xmax. Excursion is
   predicted with a linear closed-box model: displacement is the drive signal through a 2nd-order
   low-pass at the box resonance [Small1973], [Klippel]. Limiter structure after [Giannoulis2012].

The look-ahead limiter uses the "minimum, then moving average" gain computer: the gain ramps down
over 2 ms without a step (no click), then holds the full reduction for the rest of the look-ahead
before the peak arrives, and releases with a one-pole filter.

Why 6 ms and not 2: a cone lags behind its drive. Its excursion at any moment comes mostly from the
drive of the previous few milliseconds (the impulse response of a 55 Hz closed box with Qtc 0.9
peaks after ~3.4 ms and stays positive for ~11 ms). If the gain is still falling while a bass note builds up, that earlier, louder drive has
already set the cone moving, and the excursion overshoots the limit at the note's onset: with a 2 ms
ramp ending at the peak, hard-gated full-scale bass reached 113-114% of xmax. Stopping the cone
within 2 ms would need a large opposing drive (a click), so the reduction must instead be in place
before the build-up: holding it for 4 ms before the peak keeps the same test within 95% (with the
dynamic bass EQ) and 82% (limiter alone). Every output is delayed by the same 6 ms, so timing between
speakers is unchanged.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.signal import bilinear, tf2sos

from .fastfilt import sosfilt_rows

LOOKAHEAD_S = 0.006               # delay of every output; covers the cone's lag (see the module notes)
ATTACK_S = 0.002                  # the gain ramps down over this, then holds until the peak
PEAK_CEILING_DBFS = -1.5
EXCURSION_TARGET = 0.90           # of xmax: the margin covers the cone lagging fast gain changes
EXCURSION_TARGET_ALONE = 0.75     # of xmax, when the limiter works without the dynamic bass EQ: its own gain
                                  # changes ring the cone near resonance, up to ~10% over target
RELEASE_S = 0.15
THERMAL_SHORT_X = 2.0              # short-term (coil) power may reach 2x the rating
THERMAL_FLOOR = 0.1                # never turn a driver down more than 20 dB for heat
THERMAL_SMOOTH_S = 0.2             # input power is judged over this window (no block-rate gain riding)
THERMAL_HORIZON = 0.25             # look ahead a quarter of each time constant
THERMAL_ATTACK = 10 ** (-0.1 / 20)  # at most 0.1 dB more reduction per block (~9 dB/s)
PREGAIN_MIN_DB, PREGAIN_MAX_DB = -24.0, 12.0
DYN_BASS_TARGET = 0.80             # of xmax: the dynamic bass EQ keeps excursion here (limiter at 0.90)
DYN_BASS_CORNER = 1.5              # x box resonance: corner of the bass shelf
DYN_BASS_RELEASE_S = 0.3
DYN_BASS_MAX_CUT_DB = 18.0
DYN_BASS_STEP_DB = 0.25            # shelf gain quantization (fewer coefficient changes)
DYN_BASS_ATTACK = 64               # samples: a cut fades in this fast (the difference is only low bass: no click)


# ---- headroom ----------------------------------------------------------------------------------

@dataclass
class Headroom:
    pregain_db: float                       # applied at the input: -peak, within [MIN, MAX]
    peak_gain_db: float                     # worst case the pre-gain covers
    worst_output: str
    worst_case: str
    per_output_db: dict[str, float]
    all_correlated_db: float                # FL+FR+C in phase: informational, covered by the limiter


def headroom(graph: dict[str, Any], preset: str | None) -> Headroom:
    """Largest input-to-output gain of a graph at a preset.

    Cases covered by the pre-gain: any single channel at full scale, and FL+FR in phase (mono
    content: most music bass is mono, and bass management sums it into the subwoofer). Rarer
    cases (FL+FR+C all in phase) are left to the per-output limiter.
    """
    from ..sim import channel_to_outputs

    f = np.unique(np.concatenate([np.geomspace(10, 400, 160), np.geomspace(400, 20000, 160)]))
    per: dict[str, np.ndarray] = {}
    pair: dict[str, np.ndarray] = {}
    tri: dict[str, np.ndarray] = {}
    for ch in graph["virtualChannels"]:
        for oid, h in channel_to_outputs(graph, ch, f, preset).items():
            a = np.abs(h)
            per[oid] = np.maximum(per.get(oid, 0), a)
            if ch in ("FL", "FR"):
                pair[oid] = pair.get(oid, 0) + h
            if ch in ("FL", "FR", "C"):
                tri[oid] = tri.get(oid, 0) + a
    worst, where, case = 0.0, "", ""
    out_db = {}
    for oid, a in per.items():
        single = float(np.max(a))
        mono = float(np.max(np.abs(pair.get(oid, 0))))
        g = max(single, mono)
        out_db[oid[2:]] = round(20 * math.log10(g + 1e-12), 2)
        if g > worst:
            worst, where, case = g, oid[2:], "one channel" if single >= mono else "FL+FR in phase (mono)"
    peak_db = 20 * math.log10(worst + 1e-12)
    all_db = 20 * math.log10(max(float(np.max(a)) for a in tri.values()) + 1e-12) if tri else peak_db
    pregain = float(np.clip(-peak_db, PREGAIN_MIN_DB, PREGAIN_MAX_DB))
    return Headroom(round(pregain, 2), round(peak_db, 2), where, case, out_db, round(all_db, 2))


# ---- driver models -------------------------------------------------------------------------------

def excursion_sos(fs_hz: float, q: float, fs: int) -> np.ndarray:
    """Normalised displacement of a closed-box driver: x/x_dc = w0^2 / (s^2 + s w0/Q + w0^2)."""
    w0 = 2 * math.pi * fs_hz
    b, a = bilinear([w0 ** 2], [1.0, w0 / q, w0 ** 2], fs)
    return np.ascontiguousarray(tf2sos(b, a), dtype=np.float64)


@dataclass(frozen=True)
class _Driver:
    """Static protection parameters of one output."""
    oid: str
    xmax: float | None
    x_fs: float | None          # excursion (mm) of a full-scale signal at DC through the box model
    sos: np.ndarray | None
    rated_w: float
    amp_w: float
    a_coil: float
    a_mag: float
    fs_hz: float | None = None      # box resonance (corner of the dynamic bass shelf)


@dataclass
class OutputStatus:
    gain_reduction_db: float
    excursion_mm: float | None
    xmax_mm: float | None
    coil_load: float           # short-term power / (2 x rating)
    magnet_load: float         # long-term power / rating
    thermal_db: float
    limiting: int              # blocks with > 0.5 dB reduction since start
    bass_cut_db: float = 0.0   # dynamic bass EQ: current low-shelf cut


@dataclass
class OutputDynamics:
    """Per-output look-ahead limiter with excursion and thermal protection (audio thread only)."""

    fs: int
    block: int
    ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.L = max(1, int(round(LOOKAHEAD_S * self.fs)))
        self.R = max(1, min(self.L, int(round(ATTACK_S * self.fs))))
        self._ceiling = 10 ** (PEAK_CEILING_DBFS / 20)
        self._rel = math.exp(-1 / (RELEASE_S * self.fs))
        self._a_p = math.exp(-self.block / (THERMAL_SMOOTH_S * self.fs))
        self._b = math.exp(-THERMAL_HORIZON)
        self._drivers: dict[str, _Driver] = {}
        self._groups: list[tuple[np.ndarray, np.ndarray]] = []   # (sos, output rows) per distinct driver model
        self.dynamic_bass = True
        self._db_rel = math.exp(-self.block / (DYN_BASS_RELEASE_S * self.fs))
        self._shelf_cache: dict[tuple[float, float], np.ndarray] = {}
        self._alloc(0)

    _STATE = ("_p_coil", "_p_mag", "_p_avg", "_g_th", "_x_peak", "_gr", "_count", "_rel_zi", "_db_g", "_db_q", "_db_zi", "_xzi_pre")

    def _alloc(self, n: int) -> None:
        self._hist = np.zeros((n, self.L))           # input history (the look-ahead delay line)
        self._greq_hist = np.ones((n, self.L + self.R))   # required gain history for the window filters
        self._xzi = np.zeros((n, 1, 2))              # excursion filter state (one biquad per output)
        self._p_coil, self._p_mag, self._p_avg = np.zeros(n), np.zeros(n), np.zeros(n)
        self._g_th, self._x_peak, self._gr = np.ones(n), np.zeros(n), np.zeros(n)
        self._count = np.zeros(n, dtype=int)
        self._rel_zi = np.zeros((n, 1))
        self._db_g = np.ones(n)                      # dynamic bass EQ: smoothed shelf gain (1 = bypass)
        self._db_q = np.zeros(n)                     # the applied gain, quantized (dB, 0 = bypass)
        self._db_zi = np.zeros((n, 1, 2))
        self._xzi_pre = np.zeros((n, 1, 2))          # excursion of the signal before the shelf

    # -- setup --
    def configure(self, outputs: list[dict[str, Any]]) -> None:
        """Match the current output list; keeps state for outputs that stay."""
        ids = [o["id"] for o in outputs]
        if ids == self.ids:
            return
        old = {oid: k for k, oid in enumerate(self.ids)}
        prev = {name: getattr(self, name) for name in ("_hist", "_greq_hist", "_xzi", *self._STATE)}
        self._alloc(len(ids))
        drivers = {}
        for k, o in enumerate(outputs):
            oid = o["id"]
            if oid in old:
                j = old[oid]
                for name, arr in prev.items():
                    getattr(self, name)[k] = arr[j]
                drivers[oid] = self._drivers[oid]
                continue
            p = o["module"].get("protection") or {}
            xmax, xfs = p.get("xmaxMm"), p.get("excursionMmAtFullScale")
            sos = excursion_sos(p["fsHz"], p["qtc"], self.fs) if xmax and xfs else None
            rated = float(p.get("ratedPowerW") or o["module"].get("powerW") or 50.0)
            drivers[oid] = _Driver(
                oid, xmax, xfs, sos, rated, float(p.get("ampPowerW", 1.5 * rated)),
                math.exp(-self.block / (float(p.get("tauCoilS", 4.0)) * self.fs)),
                math.exp(-self.block / (float(p.get("tauMagnetS", 60.0)) * self.fs)),
                float(p["fsHz"]) if sos is not None else None,
            )
        self.ids, self._drivers = ids, drivers
        d = [drivers[oid] for oid in ids]
        self._rated = np.array([x.rated_w for x in d])
        self._amp = np.array([x.amp_w for x in d])
        self._a_coil = np.array([x.a_coil for x in d])
        self._a_mag = np.array([x.a_mag for x in d])
        groups: dict[bytes, list[int]] = {}
        for k, x in enumerate(d):
            if x.sos is not None:
                groups.setdefault(x.sos.tobytes(), []).append(k)
        self._groups = [(d[rows[0]].sos, np.array(rows)) for rows in groups.values()]
        self._x_lim = np.array([EXCURSION_TARGET * x.xmax / x.x_fs if x.sos is not None else np.inf for x in d])
        self._x_fs = np.array([x.x_fs if x.sos is not None else 0.0 for x in d])

    # -- audio thread --
    def process(self, y: np.ndarray) -> np.ndarray:
        """y: (n_out, n) in self.ids order. Returns the protected signal, delayed by L samples.

        Time convention: output sample t is input sample t - L times G[t]. G[t] is computed from
        inputs up to t (causal), and G[t] <= greq[t - L], the gain the delayed sample needs.
        """
        n_out, n = y.shape
        L = self.L
        # 1. Thermal budget. p_coil and p_mag track the power actually delivered, through the coil's and
        #    the magnet's time constants (a first-order model of their temperature rise). The allowed
        #    power D is the steady power that brings a state exactly to its cap over a horizon of a
        #    quarter of its time constant (b = exp(-1/4)):  b*state + (1-b)*D = cap.
        #    Under that rule a state approaches its cap exponentially and never overshoots. The gain
        #    is sqrt(D / input power), with the input power smoothed so the gain rides slowly.
        p_in = self._amp * 2.0 * np.mean(y * y, axis=1) if n else np.zeros(n_out)   # full-scale sine = amp_w
        self._p_avg = self._a_p * self._p_avg + (1 - self._a_p) * p_in
        b = self._b
        allowed = np.minimum(THERMAL_SHORT_X * self._rated - b * self._p_coil, self._rated - b * self._p_mag) / (1 - b)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(self._p_avg > 0, allowed / self._p_avg, 1.0)
        target = np.sqrt(np.clip(ratio, THERMAL_FLOOR ** 2, 1.0))
        g_prev = self._g_th
        g_th = np.where(target < g_prev, np.maximum(target, g_prev * THERMAL_ATTACK),          # gentle attack
                        np.minimum(target, g_prev + 0.05 * (target - g_prev) + 1e-4))          # slower release
        self._g_th = g_th
        if (g_th < 1).any() or (g_prev < 1).any():
            ramp = np.linspace(0, 1, n, endpoint=False)
            env = g_prev[:, None] + (g_th - g_prev)[:, None] * ramp[None, :]
            y = y * env
            delivered = p_in * np.mean(env ** 2, axis=1)
        else:
            delivered = p_in
        self._p_coil = self._a_coil * self._p_coil + (1 - self._a_coil) * delivered
        self._p_mag = self._a_mag * self._p_mag + (1 - self._a_mag) * delivered

        if self.dynamic_bass and self._groups and n:
            y = self._dynamic_bass(y)

        # 2. Required gain per input sample: sample peak and predicted cone excursion (one filter call
        #    per driver model; x is normalised excursion, x * x_fs in mm).
        greq = np.minimum(1.0, self._ceiling / np.maximum(np.abs(y), 1e-12))
        for sos, rows in self._groups:
            zi = self._xzi[rows]                                   # a contiguous copy
            x = sosfilt_rows(sos, y[rows], zi)
            self._xzi[rows] = zi
            ax = np.abs(x)
            self._x_peak[rows] = ax.max(axis=1) * self._x_fs[rows] if n else 0.0
            lim = self._x_lim[rows, None] * (1.0 if self.dynamic_bass else EXCURSION_TARGET_ALONE / EXCURSION_TARGET)
            greq[rows] = np.minimum(greq[rows], np.minimum(1.0, lim / np.maximum(ax, 1e-12)))

        buf = np.concatenate([self._hist, y], axis=1)          # buf[:, i] is input time T0 - L + i
        self._hist = buf[:, -L:].copy()
        R = self.R
        gh = np.concatenate([self._greq_hist, greq], axis=1)    # gh[:, i] is input time T0 - L - R + i
        self._greq_hist = gh[:, -(L + R):].copy()
        if (gh >= 1.0).all() and (self._rel_zi <= 1e-7).all():
            self._rel_zi[:] = 0.0
            self._gr = -20 * np.log10(g_th)
            return buf[:, :n]

        # 3. Attack: H[j] = min(greq[j-L .. j]); the output sample of input time t gets
        #    G_att = mean(H[t+L-R+1 .. t+L]). Every H in that window covers t, so G_att <= greq[t]; the
        #    gain ramps down over R samples and then holds for L - R before the peak arrives.
        win = np.lib.stride_tricks.sliding_window_view(gh, L + 1, axis=1).min(axis=2)   # ends at T0-R .. T0+n-1
        h = win[:, 1:]                                                                   # j = T0-R+1 .. T0+n-1
        c = np.concatenate([np.zeros((n_out, 1)), np.cumsum(h, axis=1)], axis=1)
        g_att = (c[:, R:R + n] - c[:, :n]) / R
        # 4. Release: reduction r decays exponentially, attacks instantly:
        #    r_rel[t] = max(r[t], rel * r_rel[t-1]), vectorised with a cumulative maximum.
        r = 1.0 - g_att
        scale = self._rel ** (-np.arange(n, dtype=float))                 # rel^-t
        acc = np.maximum.accumulate(r * scale[None, :], axis=1)
        acc = np.maximum(acc, self._rel_zi * self._rel)                     # the state at t = -1
        r_rel = acc / scale[None, :]                                        # x rel^t
        self._rel_zi = r_rel[:, -1:].copy()
        g = 1.0 - r_rel
        self._gr = -20 * np.log10(np.maximum(g.min(axis=1) * g_th, 1e-9))
        self._count += self._gr > 0.5
        return buf[:, :n] * g

    def _shelf(self, fc: float, gain_db: float) -> np.ndarray:
        key = (round(fc, 2), gain_db)
        if key not in self._shelf_cache:
            from ..dsp import low_shelf
            b = low_shelf(fc, gain_db, self.fs)
            self._shelf_cache[key] = np.array([[b.b0, b.b1, b.b2, 1.0, b.a1, b.a2]])
        return self._shelf_cache[key]

    def _dynamic_bass(self, y: np.ndarray) -> np.ndarray:
        """Cut only the bass of outputs whose predicted excursion would pass DYN_BASS_TARGET * xmax."""
        n = y.shape[1]
        ramp = None
        copied = False
        for sos, rows in self._groups:
            zi = self._xzi_pre[rows]
            x = sosfilt_rows(sos, y[rows], zi)
            self._xzi_pre[rows] = zi
            peak = np.abs(x).max(axis=1)
            lim = self._x_lim[rows] * (DYN_BASS_TARGET / EXCURSION_TARGET)
            target = np.minimum(1.0, lim / np.maximum(peak, 1e-12))
            g_old = self._db_g[rows]
            g_new = np.where(target < g_old, target, g_old + (1.0 - g_old) * (1.0 - self._db_rel))
            # The smoothed gain is kept exactly; only the filter's gain is quantized (fewer redesigns).
            q_new = np.maximum(np.round(20 * np.log10(np.maximum(g_new, 1e-9)) / DYN_BASS_STEP_DB) * DYN_BASS_STEP_DB,
                               -DYN_BASS_MAX_CUT_DB)
            q_new = np.where(q_new > -DYN_BASS_STEP_DB, 0.0, q_new)
            q_old = self._db_q[rows]
            for j, k in enumerate(rows):
                qo, qn = float(q_old[j]), float(q_new[j])
                if qo == 0.0 and qn == 0.0:
                    continue
                fc = DYN_BASS_CORNER * self._drivers[self.ids[k]].fs_hz
                zi_old = self._db_zi[k:k + 1]
                if qo == qn:
                    out = sosfilt_rows(self._shelf(fc, qn), y[k:k + 1], zi_old)[0]
                    self._db_zi[k:k + 1] = zi_old
                else:
                    zi_new = zi_old.copy()
                    y_old = y[k] if qo == 0.0 else sosfilt_rows(self._shelf(fc, qo), y[k:k + 1], zi_old)[0]
                    if qn == 0.0:
                        y_new, zi_new = y[k], np.zeros_like(zi_old)
                    else:
                        y_new = sosfilt_rows(self._shelf(fc, qn), y[k:k + 1], zi_new)[0]
                    if ramp is None:
                        ramp = (np.arange(n) + 0.5) / n                               # release: over the block
                        attack = np.minimum((np.arange(n) + 0.5) / min(DYN_BASS_ATTACK, n), 1.0)  # cut: ~1.3 ms
                    r = attack if qn < qo else ramp
                    out = r * y_new + (1 - r) * y_old                # correlated signals: linear cross-fade
                    self._db_zi[k:k + 1] = zi_new
                if not copied:
                    y, copied = y.copy(), True
                y[k] = out
            self._db_g[rows] = np.where(g_new > 0.9999, 1.0, g_new)
            self._db_q[rows] = q_new
        return y

    def status(self) -> dict[str, OutputStatus]:
        out = {}
        for k, oid in enumerate(self.ids):
            d = self._drivers[oid]
            out[oid] = OutputStatus(
                round(float(self._gr[k]), 2), None if d.sos is None else round(float(self._x_peak[k]), 2), d.xmax,
                round(float(self._p_coil[k] / (THERMAL_SHORT_X * d.rated_w)), 3), round(float(self._p_mag[k] / d.rated_w), 3),
                round(float(-20 * math.log10(max(self._g_th[k], 1e-9))), 2), int(self._count[k]),
                round(float(-self._db_q[k]), 2))
        return out
