"""Stereo to the channel bed: direct/ambience decomposition and centre extraction.

Most music is stereo, but a car has a centre speaker, surrounds, heights and headrests. A
passive matrix (L+R to the centre, L-R to the rear) only spreads the sound: the centre gets
everything, including what was panned hard left, and the rear gets a mix of direct and
reverberant sound. A real upmixer separates the two kinds of content first, per frequency
and moment in time [AvendanoJot2004], [Faller2006], [Merimaa2007]:

- **Direct (primary) sound:** a source panned between L and R. In each frequency bin it
  appears in both channels with a fixed level ratio a: L = S, R = a*S.
- **Ambience:** reverberation and diffuse sound, uncorrelated between L and R, equal power.

With the smoothed powers PLL, PRR and cross-power PLR of one bin, that model gives the direct
power P_D in L as the positive root of

    P_D^2 + (PRR - PLL) * P_D - |PLR|^2 = 0,         a = |PLR| / P_D,   P_A = PLL - P_D

(the primary/ambient model of [Faller2006]: three moment equations, solved exactly). Then, per bin:

- Ambient fraction g_A = sqrt(P_A / P) of each channel goes to the surrounds, rears and heights,
  delayed 10 ms so the precedence effect keeps the image in front [Litovsky1999].
- The direct part is re-panned over three speakers. Its pan angle atan(a) places it between L
  (0 deg) and R (90 deg); a source near the middle and in phase goes mostly to the centre with
  constant-power pairwise panning, one panned hard left stays in FL. This is what keeps a
  singer on the centre speaker for every seat, instead of a phantom image that collapses
  towards the nearer door [Toole2018].

"Centre" (0..1) scales how much of the direct sound moves to the centre; "Surround" (0..1)
how much ambience moves out of the front speakers. Each component is redistributed at equal
power, so the total is kept: Centre = 0 and Surround = 0 gives back L and R exactly (delayed).

STFT: 512-point sqrt-Hann window, hop 256, weighted overlap-add (perfect reconstruction).
Latency 256 samples = 5.3 ms, inside the architecture's 15 ms main-path budget (with the 6 ms output limiter).
"""

from __future__ import annotations

import math

import numpy as np

N_FFT = 512
HOP = 256
LATENCY = N_FFT - HOP
TAU_S = 0.04                       # smoothing of the bin statistics
SURROUND_DELAY_S = 0.010
REAR_DELAY_S = 0.015

# Share of the ambient power sent out of the front at Surround = 1 (the rest stays in front).
AMBIENT_SHARE = {"SL": 0.24, "SR": 0.24, "BL": 0.14, "BR": 0.14, "TFL": 0.06, "TFR": 0.06, "TBL": 0.04, "TBR": 0.04}
HEADREST_GAIN = 0.5                # headrests are seat-local: ambience, not counted in the total


class SpatialUpmix:
    """Streaming upmixer. Call with blocks of L, R; returns bed channels for the same number of samples."""

    def __init__(self, fs: int = 48000, centre: float = 1.0, surround: float = 0.7) -> None:
        self.fs = fs
        self.centre = float(centre)
        self.surround = float(surround)
        self._win = np.sqrt(0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT))   # periodic sqrt-Hann
        self._in = np.zeros((2, N_FFT))
        self._fifo = np.zeros((2, 0))
        nb = N_FFT // 2 + 1
        self._pll = np.full(nb, 1e-12)
        self._prr = np.full(nb, 1e-12)
        self._plr = np.zeros(nb, dtype=complex)
        self._lam = math.exp(-HOP / (fs * TAU_S))
        self._names = ("FL", "FR", "C", "AL", "AR")
        self._ola = np.zeros((5, N_FFT))
        self._out = np.zeros((5, 0))
        self._dly_s = np.zeros((2, int(SURROUND_DELAY_S * fs)))
        self._dly_r = np.zeros((2, int(REAR_DELAY_S * fs)))
        self.levels = {k: -120.0 for k in ("FL", "FR", "C", "ambience")}   # smoothed output levels (dBFS)
        self._extra: int | None = None     # set on the first call: one more hop if blocks are not hop multiples

    @property
    def latency(self) -> int:
        """Samples of delay: 256 (5.3 ms) for blocks that are multiples of the hop, else 512."""
        return LATENCY + (self._extra or 0)

    def _frame(self, frame: np.ndarray) -> np.ndarray:
        X = np.fft.rfft(frame * self._win, axis=-1)
        L, R = X[0], X[1]
        lam = self._lam
        self._pll = lam * self._pll + (1 - lam) * (L.real ** 2 + L.imag ** 2)
        self._prr = lam * self._prr + (1 - lam) * (R.real ** 2 + R.imag ** 2)
        self._plr = lam * self._plr + (1 - lam) * L * np.conj(R)
        pll, prr = self._pll + 1e-20, self._prr + 1e-20
        # Recursive averaging over ~(1+lam)/(1-lam) frames leaves a bias: uncorrelated channels show
        # E|PLR|^2 = (1-lam)/(1+lam) PLL PRR. Remove it, so ambience is not mistaken for a centred source.
        bias = (1 - lam) / (1 + lam)
        cross = np.sqrt(np.clip(np.abs(self._plr) ** 2 - bias * pll * prr, 0, None))
        d = prr - pll
        pd = 0.5 * (-d + np.sqrt(d * d + 4 * cross * cross))           # direct power in L
        pd = np.clip(pd, 0, pll)
        pa = np.clip(pll - pd, 0, None)                                  # ambient power (same in both)
        ga_l = np.sqrt(np.clip(pa / pll, 0, 1))
        ga_r = np.sqrt(np.clip(pa / prr, 0, 1))
        gd_l2, gd_r2 = 1 - ga_l ** 2, 1 - ga_r ** 2
        # Pan of the direct part: level ratio a = |R|/|L|; in-phase content only goes to the centre.
        a = np.where(pd > 1e-20, cross / np.maximum(pd, 1e-20), 0.0)
        theta = np.arctan(a)                                             # 0 = left, pi/2 = right
        p = theta / (np.pi / 4) - 1                                      # -1 .. 1
        g_c2 = np.sin((1 - np.abs(p)) * np.pi / 2) ** 2                  # centre share, constant power
        inphase = np.clip(np.cos(np.angle(self._plr)), 0, 1)
        fc = np.clip(self.centre, 0, 1) * g_c2 * inphase                 # fraction of direct energy to C
        s = np.clip(self.surround, 0, 1)
        share = s * sum(AMBIENT_SHARE.values())
        front_l = np.sqrt(gd_l2 * (1 - fc) + ga_l ** 2 * (1 - share))
        front_r = np.sqrt(gd_r2 * (1 - fc) + ga_r ** 2 * (1 - share))
        e_direct = gd_l2 * np.abs(L) ** 2 + gd_r2 * np.abs(R) ** 2
        sumlr = L + R
        phase_c = np.where(np.abs(sumlr) > 1e-12, sumlr / np.maximum(np.abs(sumlr), 1e-12), 1.0)
        C = np.sqrt(fc * e_direct) * phase_c
        Y = np.stack([front_l * L, front_r * R, C, ga_l * L, ga_r * R])
        return np.fft.irfft(Y, N_FFT, axis=-1) * self._win

    def _process_hop(self, x: np.ndarray) -> np.ndarray:
        self._in[:, :-HOP] = self._in[:, HOP:]
        self._in[:, -HOP:] = x
        self._ola += self._frame(self._in)
        out = self._ola[:, :HOP].copy()
        self._ola[:, :-HOP] = self._ola[:, HOP:]
        self._ola[:, -HOP:] = 0
        return out

    def __call__(self, left: np.ndarray, right: np.ndarray) -> dict[str, np.ndarray]:
        n = len(left)
        if self._extra is None:
            self._extra = 0 if n % HOP == 0 else HOP
            self._out = np.zeros((5, self._extra))
        self._fifo = np.concatenate([self._fifo, np.stack([left, right])], axis=1)
        chunks = []
        while self._fifo.shape[1] >= HOP:
            chunks.append(self._process_hop(self._fifo[:, :HOP]))
            self._fifo = self._fifo[:, HOP:]
        if chunks:
            self._out = np.concatenate([self._out, *chunks], axis=1)
        if self._out.shape[1] < n:                                       # block size changed: never stall
            self._out = np.concatenate([self._out, np.zeros((5, n - self._out.shape[1]))], axis=1)
        y, self._out = self._out[:, :n], self._out[:, n:]
        fl, fr, c, al, ar = y
        s = float(np.clip(self.surround, 0, 1))
        amb = np.stack([al, ar])
        sur, self._dly_s = _delay(amb, self._dly_s)
        rear, self._dly_r = _delay(amb, self._dly_r)
        out = {"FL": fl, "FR": fr, "C": c}
        for ch, sh in AMBIENT_SHARE.items():
            src = sur if ch[0] in "ST" and not ch.startswith("TB") else rear
            out[ch] = math.sqrt(s * sh) * src[0 if ch.endswith("L") else 1]
        out["HR_*_L"] = HEADREST_GAIN * s * sur[0]
        out["HR_*_R"] = HEADREST_GAIN * s * sur[1]
        for k, v in (("FL", fl), ("FR", fr), ("C", c), ("ambience", np.concatenate([al, ar]))):
            lvl = 10 * math.log10(float(np.mean(v * v)) + 1e-12) if n else -120.0
            self.levels[k] = 0.8 * self.levels[k] + 0.2 * lvl
        return out


def _delay(x: np.ndarray, state: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    buf = np.concatenate([state, x], axis=1)
    return buf[:, : x.shape[1]], buf[:, x.shape[1]:]


# ---- a stereo test scene ------------------------------------------------------------------------

def demo_scene(fs: int = 48000, seconds: float = 8.0, seed: int = 3) -> np.ndarray:
    """(2, n) stereo loop with known positions, for hearing what the upmixer does.

    - a speech-like voice panned centre (formant-filtered pulse train);
    - a plucked string panned hard left (Karplus-Strong);
    - a shaker panned 70% right;
    - a diffuse room: decorrelated, decaying noise after each note (ambience).
    """
    from scipy.signal import lfilter

    rng = np.random.default_rng(seed)
    n = int(seconds * fs)
    t = np.arange(n) / fs
    voice = speech_like(fs, seconds, rng)
    # plucked string, hard left
    gtr = np.zeros(n)
    for start, f0 in [(0.2, 196.0), (1.2, 247.0), (2.2, 294.0), (3.2, 247.0),
                      (4.2, 196.0), (5.2, 220.0), (6.2, 262.0), (7.0, 196.0)]:
        p = int(fs / f0)
        buf = rng.uniform(-1, 1, p)
        m = int(0.9 * fs)
        out = np.empty(m)
        for i in range(m):
            out[i] = buf[i % p]
            buf[i % p] = 0.996 * 0.5 * (buf[i % p] + buf[(i + 1) % p])
        s0 = int(start * fs)
        e = min(n, s0 + m)
        gtr[s0:e] += 0.5 * out[: e - s0]
    # shaker, 70% right: bursts of high-passed noise on eighth notes
    shk = np.zeros(n)
    env = np.exp(-np.arange(int(0.06 * fs)) / (0.012 * fs))
    for start in np.arange(0.1, seconds, 0.25):
        s0 = int(start * fs)
        e = min(n, s0 + len(env))
        shk[s0:e] += rng.standard_normal(e - s0) * env[: e - s0]
    shk = lfilter([1, -1], [1, -0.6], shk) * 0.15
    # room: decorrelated decaying noise driven by the dry signal's envelope
    dry = voice + gtr + shk
    room = np.stack([lfilter([1.0], [1, -0.9995], rng.standard_normal(n) * np.abs(dry)) for _ in range(2)])
    room *= 0.25 * np.sqrt(np.mean(dry ** 2)) / (np.sqrt(np.mean(room ** 2)) + 1e-12)
    pan_r = math.radians(0.7 * 45 + 45)                                  # 70% right on the sin/cos law
    left = voice * math.cos(math.pi / 4) + gtr + shk * math.cos(pan_r) + room[0]
    right = voice * math.sin(math.pi / 4) + shk * math.sin(pan_r) + room[1]
    x = np.stack([left, right])
    fade = np.minimum(1, np.minimum(t, seconds - t) / 0.02)              # clean loop points
    return (x * fade * (10 ** (-18 / 20)) / (np.sqrt(np.mean(x ** 2)) + 1e-12)).astype(np.float64)


VOWELS = {"a": (730, 1090, 2440), "i": (270, 2290, 3010), "u": (300, 870, 2240), "e": (530, 1840, 2480),
          "o": (570, 840, 2410)}       # formant frequencies of American English vowels, male [PetersonBarney1952]


def speech_like(fs: int, seconds: float, rng: np.random.Generator | None = None, f0: float = 115.0) -> np.ndarray:
    """A speech-like signal: glottal pulses through three formant resonators, ~4 syllables per second."""
    from scipy.signal import lfilter

    rng = rng or np.random.default_rng(0)
    n = int(seconds * fs)
    t = np.arange(n) / fs
    pitch = f0 * (1 + 0.12 * np.sin(2 * np.pi * 0.7 * t) + 0.05 * np.sin(2 * np.pi * 3.1 * t))
    phase = np.cumsum(pitch) / fs
    pulses = np.diff(np.floor(phase), prepend=0.0)
    src = lfilter([1.0], [1, -0.97], pulses)                           # glottal spectral tilt
    syll = 0.26
    out = np.zeros(n)
    names = list(VOWELS)
    for k in range(int(seconds / syll) + 1):
        s0, s1 = int(k * syll * fs), min(n, int((k + 1) * syll * fs))
        if s0 >= n or k % 7 == 6:                                       # a pause between phrases
            continue
        seg = src[s0:s1]
        y = np.zeros(len(seg))
        for fmt, bw in zip(VOWELS[names[rng.integers(len(names))]], (80, 100, 120), strict=True):
            r = math.exp(-math.pi * bw / fs)
            th = 2 * math.pi * fmt / fs
            y += lfilter([1 - r], [1, -2 * r * math.cos(th), r * r], seg)
        win = np.sin(np.pi * np.arange(len(seg)) / len(seg)) ** 0.6
        out[s0:s1] = y * win
    return out / (np.max(np.abs(out)) + 1e-12)
