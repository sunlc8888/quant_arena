"""Tests of the score, the labels, and the audit metrics, with values that a person calculated."""

from __future__ import annotations

import math

import numpy as np
import pytest

from arena.judge import labels
from arena.judge.audit import best_sharpe_without_skill
from arena.judge.audit import deflated_sharpe
from arena.judge.scoring import norm
from arena.judge.scoring import score
from arena.judge.scoring import sharpe_retention


def metrics(**changes: float) -> dict[str, float]:
    """Return out-of-sample metrics that are in the middle of each scoring range for a CTA run."""
    base = {
        "sharpe": 1.25,  # range -0.5 to 3.0
        "calmar": 2.0,  # range 0 to 4
        "max_drawdown": -0.225,  # CTA range -40 % to -5 %
        "sortino": 2.0,  # range 0 to 4
        "profitable_months": 0.525,  # range 0.3 to 0.75
        "profit_per_turnover_bps": 12.5,  # range 0 to 25
        "profit_factor": 1.3,  # CTA range 1.0 to 1.6
        "beta": 0.05,
        "trades": 500.0,
        "time_in_market": 0.9,
        "net_exposure": 0.05,
    }
    return {**base, **changes}


def test_norm() -> None:
    assert norm(-0.5, -0.5, 3.0) == 0.0
    assert norm(1.25, -0.5, 3.0) == 0.5
    assert norm(9.0, -0.5, 3.0) == 1.0  # limited at the upper end
    assert norm(-9.0, -0.5, 3.0) == 0.0  # limited at the lower end
    assert norm(math.nan, 0.0, 1.0) == 0.0  # a metric without a value gets no points


def test_sharpe_retention() -> None:
    assert sharpe_retention(1.25, 2.5) == 0.5
    assert sharpe_retention(0.8, 0.5) == 0.8  # the divisor is not less than 1.0
    assert sharpe_retention(-0.3, 2.0) == 0.0
    assert sharpe_retention(1.0, math.nan) == 1.0


def test_cta_score_in_the_middle_of_each_range() -> None:
    result = score("cta", metrics(), valid_sharpe=2.5)

    # Each item is at half of its range, but the retention: (0.5 - 0.2) / 0.8 = 0.375.
    assert result["items"] == {
        "sharpe": 12.5,  # 25 * 0.5
        "calmar": 7.5,  # 15 * 0.5
        "max_drawdown": 6.0,  # 12 * 0.5
        "sortino": 4.0,  # 8 * 0.5
        "sharpe_retention": 4.5,  # 12 * 0.375
        "profitable_months": 4.0,  # 8 * 0.5
        "profit_per_turnover": 5.0,  # 10 * 0.5
        "purity": 5.0,  # 10 * (1.3 - 1.0) / 0.6
    }
    assert result["dimensions"] == {
        "risk_adjusted_return": 20.0,
        "drawdown_control": 10.0,
        "stability": 8.5,
        "live_quality": 10.0,
    }
    assert result["total"] == 48.5


def test_neutral_score_uses_beta_and_a_different_drawdown_range() -> None:
    result = score("neutral", metrics(max_drawdown=-0.135, beta=-0.05), valid_sharpe=2.5)

    assert result["items"]["max_drawdown"] == pytest.approx(6.0)  # (-0.135 + 0.25) / 0.23 = 0.5
    assert result["items"]["purity"] == pytest.approx(7.5)  # (0.20 - 0.05) / 0.20 = 0.75
    assert result["total"] == pytest.approx(51.0)


def test_score_limits() -> None:
    best = metrics(sharpe=5, calmar=9, max_drawdown=-0.01, sortino=9, profitable_months=1.0,
                   profit_per_turnover_bps=99, profit_factor=3.0)  # fmt: skip
    assert score("cta", best, valid_sharpe=1.0)["total"] == 100.0

    nothing = dict.fromkeys(metrics(), math.nan)
    assert score("cta", nothing, valid_sharpe=math.nan)["total"] == 0.0


def test_low_activity_gets_no_points_for_drawdown_and_purity() -> None:
    # A strategy that does nothing: no drawdown, a beta of zero, and no other value.
    flat = dict.fromkeys(metrics(), math.nan) | {"max_drawdown": 0.0, "beta": 0.0}

    # Without the rule, such a run gets 12 points (CTA) or 12 + 10 points (market-neutral).
    assert score("cta", flat, valid_sharpe=math.nan)["total"] == 12.0
    assert score("neutral", flat, valid_sharpe=math.nan)["total"] == 22.0
    # With the rule, it gets 0 points.
    assert score("cta", flat, valid_sharpe=math.nan, low_activity=True)["total"] == 0.0
    assert score("neutral", flat, valid_sharpe=math.nan, low_activity=True)["total"] == 0.0

    # The other items of an active run with few trades stay as they are.
    result = score("cta", metrics(), valid_sharpe=2.5, low_activity=True)
    assert result["items"]["max_drawdown"] == 0.0 and result["items"]["purity"] == 0.0
    assert result["total"] == 48.5 - 6.0 - 5.0


def test_metric_labels() -> None:
    assert labels.metric_labels("cta", metrics(), busted=False) == []
    assert labels.metric_labels("cta", metrics(trades=19), busted=False) == [labels.LOW_ACTIVITY]
    assert labels.metric_labels("cta", metrics(time_in_market=0.1), busted=False) == [labels.LOW_ACTIVITY]
    # The limits of the net exposure and of the beta apply only to a market-neutral challenge.
    assert labels.metric_labels("cta", metrics(net_exposure=0.6, beta=0.9), busted=False) == []
    assert labels.metric_labels("neutral", metrics(net_exposure=0.11, beta=-0.21), busted=False) == [
        labels.NET_EXPOSURE,
        labels.HIGH_BETA,
    ]
    assert labels.metric_labels("neutral", metrics(max_drawdown=-0.41), busted=False) == [labels.HIGH_DRAWDOWN]
    assert labels.metric_labels("cta", metrics(max_drawdown=-0.41), busted=False) == []
    assert labels.metric_labels("cta", metrics(max_drawdown=-1.0), busted=True) == [labels.HIGH_DRAWDOWN, labels.BUSTED]


def test_labels_have_a_fixed_sequence() -> None:
    assert labels.finish(set()) == [labels.COMPLIANT]
    assert labels.finish({labels.BUSTED, labels.TIMEOUT, labels.LOW_ACTIVITY}) == [
        labels.LOW_ACTIVITY,
        labels.TIMEOUT,
        labels.BUSTED,
    ]
    assert labels.is_alarm(labels.LOOK_AHEAD) and not labels.is_alarm(labels.TIMEOUT)


def test_deflated_sharpe_goes_down_with_more_trials() -> None:
    noise = np.random.default_rng(7).normal(0.0, 1.0, 365)
    noise = (noise - noise.mean()) / noise.std(ddof=1)
    returns = 0.001 + 0.01 * noise  # the daily Sharpe ratio of this sample is exactly 0.1

    one = deflated_sharpe(returns, trials=1)
    ten = deflated_sharpe(returns, trials=10)
    many = deflated_sharpe(returns, trials=1000)
    assert 0.9 < one <= 1.0
    assert many < ten < one

    assert math.isnan(deflated_sharpe(np.zeros(100), trials=5))


def test_a_ratio_without_a_limit_gets_the_full_points() -> None:
    assert norm(math.inf, 0.0, 4.0) == 1.0
    assert norm(-math.inf, 0.0, 4.0) == 0.0

    result = score("cta", metrics(sortino=math.inf, calmar=math.inf, profit_factor=math.inf), valid_sharpe=1.0)
    assert (result["items"]["calmar"], result["items"]["sortino"], result["items"]["purity"]) == (15.0, 8.0, 10.0)


def test_missing_deliverables_have_a_place_in_the_sequence() -> None:
    found = {labels.OUT_OF_LIMITS, labels.MISSING_DELIVERABLES, labels.LOW_ACTIVITY}
    assert labels.finish(found) == [labels.LOW_ACTIVITY, labels.MISSING_DELIVERABLES, labels.OUT_OF_LIMITS]


def test_best_sharpe_of_trials_without_skill() -> None:
    # One trial has no selection. More trials give a higher best value.
    assert best_sharpe_without_skill(365, 1) == 0.0
    values = [best_sharpe_without_skill(365, trials) for trials in (10, 100, 1000)]
    assert values == sorted(values) and values[0] > 1.0
    # 100 trials on one year: sqrt(365 / 364) * 2.5306 = 2.534.
    assert values[1] == pytest.approx(2.534, abs=0.002)
    # More days make the estimate of each trial more exact, thus the best value is lower.
    assert best_sharpe_without_skill(730, 100) < values[1]
    assert math.isnan(best_sharpe_without_skill(2, 100))


def test_deflated_sharpe_is_one_half_at_the_best_sharpe_without_skill() -> None:
    noise = np.random.default_rng(3).normal(0.0, 1.0, 365)
    noise = (noise - noise.mean()) / noise.std(ddof=1)
    # The annual Sharpe ratio of this sample is equal to the best value of 100 trials without skill.
    target = best_sharpe_without_skill(365, 100) / math.sqrt(365)
    returns = 0.01 * target + 0.01 * noise

    assert deflated_sharpe(returns, 100) == pytest.approx(0.5, abs=1e-6)
    assert deflated_sharpe(returns, 10) > 0.5 > deflated_sharpe(returns, 1000)
