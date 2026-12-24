"""Tests of the range of a score."""

from __future__ import annotations

import math

import numpy as np
from test_metrics import make_output

from arena.judge.metrics import compute_metrics
from arena.judge.resample import score_range
from arena.judge.scoring import score


def run_of(days: int, mean: float, deviation: float, seed: int = 1):
    generator = np.random.default_rng(seed)
    returns = generator.normal(mean, deviation, size=days)
    equity = 100.0 * np.concatenate(([1.0], np.cumprod(1.0 + returns)))
    output = make_output(equity.tolist(), [[0.0, 0.0]] + [[0.5, 0.5]] * days, traded=5000.0)
    benchmark = generator.normal(0.0, 0.02, size=days)
    return output, benchmark, compute_metrics(output, benchmark)


def test_the_range_contains_the_typical_score_and_is_the_same_each_time() -> None:
    output, benchmark, metrics = run_of(400, 0.002, 0.02)
    first = score_range("cta", output, benchmark, metrics, 1.0, low_activity=False, samples=300)
    again = score_range("cta", output, benchmark, metrics, 1.0, low_activity=False, samples=300)

    assert first == again  # the seed is fixed
    assert len(first["scores"]) == 300  # the score of each sample, for the comparison of two runs
    assert 0.0 <= first["low"] <= first["median"] <= first["high"] <= 100.0
    assert first["high"] - first["low"] > 1.0  # 400 days do not fix a score
    total = score("cta", metrics, 1.0)["total"]
    assert first["low"] - 15.0 <= total <= first["high"] + 15.0


def test_a_run_without_a_trade_has_a_range_of_zero() -> None:
    output = make_output([100.0] * 61, [[0.0, 0.0]] * 61)
    benchmark = np.zeros(60)
    metrics = compute_metrics(output, benchmark)
    result = score_range("neutral", output, benchmark, metrics, 0.0, low_activity=True, samples=50)

    assert (result["low"], result["median"], result["high"]) == (0.0, 0.0, 0.0)


def test_a_segment_that_is_too_short_has_no_range() -> None:
    output, benchmark, metrics = run_of(12, 0.001, 0.01)
    result = score_range("cta", output, benchmark, metrics, 1.0, low_activity=False)

    assert math.isnan(result["low"]) and math.isnan(result["high"])


def test_a_stable_strategy_has_a_smaller_range_than_an_unstable_strategy() -> None:
    stable = run_of(500, 0.002, 0.004)
    unstable = run_of(500, 0.002, 0.04)
    widths = []
    for output, benchmark, metrics in (stable, unstable):
        result = score_range("cta", output, benchmark, metrics, 1.0, low_activity=False, samples=300)
        widths.append(result["high"] - result["low"])

    assert widths[0] < widths[1]
