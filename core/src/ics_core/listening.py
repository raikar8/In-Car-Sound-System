"""Blind listening tests between tunes: preference (A/B/C hidden) and ABX (can you hear a difference?).

Rules that make a listening test mean something [ITU-R-BS1116], [Toole2018]; ABX after [Clark1982]:
- level-matched: the louder version wins otherwise (the app forces matching during a test);
- blind: the listener sees labels, never tune names; the mapping is reshuffled every trial;
- repeated: one answer is a coin toss. ABX scores are tested against guessing with a one-sided
  binomial test; p < 0.05 means "very unlikely to be luck".

The session lives in the app process; the browser only ever receives labels.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

PREF_LABELS = ("X", "Y", "Z")
ABX_LABELS = ("A", "B", "X")


def _sig(p: float) -> float:
    """Three significant figures: small p-values stay readable instead of rounding to 0."""
    return float(f"{p:.3g}")


def binomial_p(correct: int, trials: int) -> float:
    """P(at least `correct` right out of `trials` by guessing at 50%)."""
    if trials <= 0:
        return 1.0
    return sum(math.comb(trials, k) for k in range(correct, trials + 1)) / 2 ** trials


def needed_for_significance(trials: int, alpha: float = 0.05) -> int | None:
    """Smallest number correct that gives p < alpha (None if impossible with this many trials)."""
    for c in range(trials + 1):
        if binomial_p(c, trials) < alpha:
            return c
    return None


@dataclass
class BlindTest:
    mode: str                       # "preference" or "abx"
    tunes: list[str]
    trials: int
    seed: int | None = None
    trial: int = 0
    playing: str | None = None      # label currently playing
    answers: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.mode not in ("preference", "abx"):
            raise ValueError(f"unknown test {self.mode!r}")
        n = len(self.tunes)
        if (self.mode == "abx" and n != 2) or (self.mode == "preference" and not 2 <= n <= 3):
            raise ValueError("ABX compares 2 tunes; a preference test 2 or 3")
        if len(set(self.tunes)) != n:
            raise ValueError("pick different tunes")
        if not 1 <= self.trials <= 40:
            raise ValueError("trials must be 1-40")
        self._rng = random.Random(self.seed) if self.seed is not None else random.SystemRandom()
        self._new_trial()

    # -- mapping (server side only) --
    def _new_trial(self) -> None:
        if self.mode == "preference":
            order = list(self.tunes)
            self._rng.shuffle(order)
            self._map = dict(zip(PREF_LABELS, order))
        else:
            a, b = self.tunes
            self._map = {"A": a, "B": b, "X": self._rng.choice((a, b))}
        self.playing = self.labels[0]

    @property
    def labels(self) -> list[str]:
        return list(PREF_LABELS[: len(self.tunes)]) if self.mode == "preference" else list(ABX_LABELS)

    @property
    def done(self) -> bool:
        return self.trial >= self.trials

    def tune_for(self, label: str) -> str:
        if label not in self._map:
            raise ValueError(f"unknown label {label!r}")
        self.playing = label
        return self._map[label]

    def answer(self, choice: str) -> None:
        """preference: the label you prefer. abx: 'A' or 'B' (which one X is)."""
        if self.done:
            raise ValueError("the test is finished")
        if self.mode == "preference":
            if choice not in self._map:
                raise ValueError(f"choose one of {self.labels}")
            self.answers.append({"trial": self.trial + 1, "chose": self._map[choice]})
        else:
            if choice not in ("A", "B"):
                raise ValueError("answer A or B")
            truth = "A" if self._map["X"] == self._map["A"] else "B"
            self.answers.append({"trial": self.trial + 1, "answer": choice, "correct": choice == truth})
        self.trial += 1
        if not self.done:
            self._new_trial()

    # -- what the browser may see --
    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {"mode": self.mode, "labels": self.labels, "trial": min(self.trial + 1, self.trials),
                               "trials": self.trials, "playing": self.playing, "done": self.done,
                               "answered": len(self.answers), "tuneCount": len(self.tunes)}
        if self.done:
            out["result"] = self.result()
        return out

    def result(self) -> dict[str, Any]:
        if self.mode == "abx":
            correct = sum(a["correct"] for a in self.answers)
            n = len(self.answers)
            p = binomial_p(correct, n)
            need = needed_for_significance(n)
            verdict = ("You can hear the difference (p < 0.05)." if p < 0.05 else
                       "Not shown: this score is consistent with guessing." if need is not None else
                       "Too few trials to show anything; use at least 5 (10-16 is better).")
            return {"tunes": self.tunes, "correct": correct, "trials": n, "p": _sig(p), "needed": need,
                    "verdict": verdict, "answers": self.answers}
        counts = {t: 0 for t in self.tunes}
        for a in self.answers:
            counts[a["chose"]] += 1
        n = len(self.answers)
        best = max(counts, key=counts.get)
        # Did the favourite win more often than chance (1/k per trial)? Exact one-sided binomial, times k
        # (Bonferroni): the favourite is picked after the fact, and with k tunes one of them often
        # leads by luck alone.
        k = len(self.tunes)
        wins = counts[best]
        tail = sum(math.comb(n, j) * (1 / k) ** j * (1 - 1 / k) ** (n - j) for j in range(wins, n + 1)) if n else 1.0
        p = min(1.0, k * tail)
        return {"tunes": self.tunes, "counts": counts, "favourite": best, "trials": n, "p": _sig(p),
                "verdict": (f"Consistent preference for {best} (p < 0.05)." if p < 0.05 else
                            "No consistent preference: the tunes may sound alike to you, or more trials are needed."),
                "answers": self.answers}
