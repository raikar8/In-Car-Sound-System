"""The verification scorecard as tests: one test per check (see ics_core/evals and `ics-core verify`).

Slow checks are marked slow and perf checks perf; the default run skips both (pyproject addopts).
Run everything with:  uv run pytest -m ""
"""

from __future__ import annotations

import pytest

from ics_core import evals

CTX = evals.Context()


def _param(c):
    marks = [pytest.mark.slow] if c.slow else []
    if c.perf:
        marks.append(pytest.mark.perf)
    return pytest.param(c, id=c.id, marks=marks)


@pytest.mark.parametrize("check", [_param(c) for c in evals.CHECKS])
def test_scorecard(check):
    result = evals.run(CTX, only=[check.id])[0]
    if result.skipped:
        pytest.skip(result.details)
    assert result.passed, f"{result.title}: {result.value} {result.unit} (pass if {result.threshold}). {result.details}"


def test_report_is_written(tmp_path):
    results = [evals.Result("x", "engine", "Example", True, 1.0, "dB", "≤ 2 dB", "because")]
    md, js = evals.write_report(results, tmp_path)
    assert "1 of 1 checks pass" in md.read_text(encoding="utf-8")
    assert js.exists()


def test_unknown_check_is_an_error():
    with pytest.raises(ValueError):
        evals.run(CTX, only=["no-such-check"])
