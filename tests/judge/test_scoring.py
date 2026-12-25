"""Tests of the score, the labels, and the audit metrics, with values that a person calculated."""

from __future__ import annotations

import math

import numpy as np
import pytest

from arena.judge import labels
from arena.judge.audit import best_sharpe_without_skill
from arena.judge.audit import deflated_sharpe
from arena.judge.scoring import consistency
from arena.judge.scoring import in_sample_sharpe
from arena.judge.scoring import neutral_factor
from arena.judge.scoring import norm
from arena.judge.scoring import score


def metrics(**changes: float) -> dict[str, float]:
    """Return out-of-sample metrics that are in the middle of each scoring range for a CTA run."""
    base = {
        "sharpe": 1.25,  # range -0.5 to 3.0
        "annual_return": 0.25,  # CTA range 0 to 50 %
        "max_drawdown": -0.225,  # CTA range -40 % to -5 %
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


def test_in_sample_sharpe_and_consistency() -> None:
    assert in_sample_sharpe(1.5, 2.5) == 2.0
    assert in_sample_sharpe(math.nan, 3.0) == 1.5  # a segment without a value counts as 0

    assert consistency(1.0, 2.0) == 0.5
    assert consistency(0.8, 0.5) == 0.8  # the divisor is not less than 1.0
    assert consistency(3.0, 2.0) == 1.0  # a better result out of the sample gets no more than the full value
    assert consistency(-0.3, 2.0) == 0.0
    assert consistency(math.nan, 2.0) == 0.0
    assert consistency(1.0, math.nan) == 1.0


def test_cta_score_in_the_middle_of_each_range() -> None:
    result = score("cta", metrics(), in_sample=2.5)

    # Each item is at half of its range. The out-of-sample segment keeps 1.25 / 2.5 of the Sharpe ratio.
    assert result["items"] == {"annual_return": 12.5, "max_drawdown": 12.5, "sharpe": 12.5, "consistency": 12.5}
    assert result["total"] == 50.0
    assert (result["consistency_ratio"], result["in_sample_sharpe"]) == (0.5, 2.5)
    assert result["scoring_version"] == 5


def test_a_run_that_is_not_neutral_gets_a_discount() -> None:
    assert neutral_factor(0.10, -0.20) == 1.0  # at the two limits
    assert neutral_factor(0.0, 0.0) == 1.0
    assert neutral_factor(0.125, 0.0) == pytest.approx(0.8)
    assert neutral_factor(0.0, -0.40) == pytest.approx(0.5)
    assert neutral_factor(0.125, 0.40) == pytest.approx(0.5)  # only the worse violation counts
    assert neutral_factor(math.nan, 0.0) == neutral_factor(0.0, math.nan) == 0.0

    usual = score("neutral", metrics(), in_sample=2.5)
    assert usual["neutral_factor"] == 1.0 and usual["total"] == pytest.approx(sum(usual["items"].values()))
    # The items stay the same. Only the total changes.
    long = score("neutral", metrics(net_exposure=0.40), in_sample=2.5)
    assert long["items"] == usual["items"] and long["neutral_factor"] == 0.25
    assert long["total"] == pytest.approx(usual["total"] * 0.25, abs=1e-3)
    # The CTA challenge has no such rule.
    assert score("cta", metrics(net_exposure=0.90, beta=1.0), in_sample=2.5)["total"] == 50.0


def test_neutral_score_uses_smaller_ranges_for_return_and_drawdown() -> None:
    result = score("neutral", metrics(annual_return=0.15, max_drawdown=-0.135), in_sample=2.5)

    assert result["items"]["annual_return"] == pytest.approx(12.5)  # 0.15 / 0.30
    assert result["items"]["max_drawdown"] == pytest.approx(12.5)  # (-0.135 + 0.25) / 0.23 = 0.5
    assert result["total"] == pytest.approx(50.0)
    # The same return gets fewer points in a CTA challenge: its range goes to 50 %.
    assert score("cta", metrics(annual_return=0.15), in_sample=2.5)["items"]["annual_return"] == pytest.approx(7.5)


def test_score_limits() -> None:
    best = metrics(sharpe=5, annual_return=2.0, max_drawdown=-0.01)
    assert score("cta", best, in_sample=1.0)["total"] == 100.0

    nothing = dict.fromkeys(metrics(), math.nan)
    assert score("cta", nothing, in_sample=math.nan)["total"] == 0.0
    # A loss gets no points for the return, and no points for the agreement.
    loss = score("cta", metrics(sharpe=-0.2, annual_return=-0.3, max_drawdown=-0.6), in_sample=2.0)
    assert (loss["items"]["annual_return"], loss["items"]["max_drawdown"], loss["items"]["consistency"]) == (0.0, 0.0, 0.0)


def test_low_activity_gets_no_points_for_the_drawdown() -> None:
    # A strategy that does nothing: no return, no drawdown, and no Sharpe ratio.
    flat = dict.fromkeys(metrics(), math.nan) | {"max_drawdown": 0.0, "annual_return": 0.0, "net_exposure": 0.0, "beta": 0.0}

    # Without the rule, such a run gets the full 25 points of the drawdown.
    assert score("cta", flat, in_sample=math.nan)["total"] == 25.0
    assert score("neutral", flat, in_sample=math.nan)["total"] == 25.0
    # With the rule, it gets 0 points.
    assert score("cta", flat, in_sample=math.nan, low_activity=True)["total"] == 0.0
    assert score("neutral", flat, in_sample=math.nan, low_activity=True)["total"] == 0.0

    # The other items of an active run with few trades stay as they are.
    result = score("cta", metrics(), in_sample=2.5, low_activity=True)
    assert result["items"]["max_drawdown"] == 0.0
    assert result["total"] == 50.0 - 12.5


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
