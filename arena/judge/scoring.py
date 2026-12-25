"""The score of a run: four items of 25 points each, 100 points in total.

The operator set the four items on 2026-12-24: the return, the drawdown, the Sharpe
ratio, and the agreement between the in-sample results and the out-of-sample results.
The first three use only the out-of-sample segment. The score has no item for the
trading cost: the results of a backtest are net of all costs already.

In a market-neutral challenge, the total gets a discount if the strategy is not neutral
out of the sample. The operator set this rule on 2026-12-25, before the first neutral run.

The contestant models do not see this formula. If the formula changes, increase
SCORING_VERSION. The saved equity lets the platform calculate the score again without
a new backtest.
"""

from __future__ import annotations

import math

from arena.judge.labels import MAX_NEUTRAL_BETA
from arena.judge.labels import MAX_NEUTRAL_NET_EXPOSURE

SCORING_VERSION = 5

# (points, lower limit, upper limit). A value at the lower limit or below gets 0 points.
SHARPE = (25.0, -0.5, 3.0)
# The annual return. A market-neutral strategy has less risk, thus its range is smaller.
ANNUAL_RETURN = {"neutral": (25.0, 0.0, 0.30), "cta": (25.0, 0.0, 0.50)}
MAX_DRAWDOWN = {"neutral": (25.0, -0.25, -0.02), "cta": (25.0, -0.40, -0.05)}
CONSISTENCY = (25.0, 0.0, 1.0)


def norm(value: float, low: float, high: float) -> float:
    """Map a value to the range 0 to 1 with a straight line, and limit it at the two ends.

    A value that is not a number gives 0. Positive infinity is the best possible value:
    it gives 1. It comes from a ratio whose divisor is zero, for example a profit
    without a loss.
    """
    if math.isnan(value):
        return 0.0
    if math.isinf(value):
        return 1.0 if value > 0 else 0.0
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _points(value: float, rule: tuple[float, float, float]) -> float:
    points, low, high = rule
    return points * norm(value, low, high)


def in_sample_sharpe(train_sharpe: float, valid_sharpe: float) -> float:
    """Return the mean of the Sharpe ratios of the two in-sample segments.

    A Sharpe ratio that has no defined value counts as 0.
    """
    train = train_sharpe if math.isfinite(train_sharpe) else 0.0
    valid = valid_sharpe if math.isfinite(valid_sharpe) else 0.0
    return (train + valid) / 2.0


def consistency(test_sharpe: float, in_sample: float) -> float:
    """Return how much of the in-sample Sharpe ratio the out-of-sample segment keeps, from 0 to 1.

    The value is the out-of-sample Sharpe ratio divided by max(in-sample Sharpe ratio, 1.0).
    The divisor is not less than 1.0: a strategy that is weak in the two periods does
    not get the points for that agreement. A result above 1 counts as 1. The value is 0
    if the out-of-sample Sharpe ratio is zero, negative, or not a number.
    """
    if not math.isfinite(test_sharpe) or test_sharpe <= 0:
        return 0.0
    base = in_sample if math.isfinite(in_sample) else 0.0
    return min(1.0, test_sharpe / max(base, 1.0))


def neutral_factor(net_exposure: float, beta: float) -> float:
    """Return the part of the total that a run of a market-neutral challenge keeps, from 0 to 1.

    Each limit of the task gives a ratio: the limit divided by the real value. A value
    within its limit gives 1. The result is the smaller of the two ratios, thus only the
    worse of the two violations counts. A value that is not a number gives 0.
    """
    ratios = [1.0]
    for value, limit in ((net_exposure, MAX_NEUTRAL_NET_EXPOSURE), (beta, MAX_NEUTRAL_BETA)):
        if math.isnan(value):
            return 0.0
        if abs(value) > limit:
            ratios.append(limit / abs(value))
    return min(ratios)


def score(kind: str, test: dict[str, float], in_sample: float, low_activity: bool = False) -> dict[str, object]:
    """Return the points of each item and the total.

    ``test`` is the metrics of the out-of-sample segment. ``in_sample`` is the result of
    ``in_sample_sharpe`` for the train segment and the validation segment.

    A run with low activity gets no points for the maximum drawdown. Without this rule,
    a strategy that does nothing gets the full points of that item, because it has no
    drawdown.

    In a market-neutral challenge, ``neutral_factor`` multiplies the sum of the items.
    """
    kept = consistency(test["sharpe"], in_sample)
    items = {
        "annual_return": _points(test["annual_return"], ANNUAL_RETURN[kind]),
        "max_drawdown": _points(test["max_drawdown"], MAX_DRAWDOWN[kind]),
        "sharpe": _points(test["sharpe"], SHARPE),
        "consistency": _points(kept, CONSISTENCY),
    }
    if low_activity:
        items["max_drawdown"] = 0.0
    factor = neutral_factor(test["net_exposure"], test["beta"]) if kind == "neutral" else 1.0
    return {
        "scoring_version": SCORING_VERSION,
        "total": round(sum(items.values()) * factor, 4),
        "items": {name: round(value, 4) for name, value in items.items()},
        "neutral_factor": round(factor, 6),
        "consistency_ratio": round(kept, 6),
        "in_sample_sharpe": round(in_sample, 6) if math.isfinite(in_sample) else None,
        "low_activity": low_activity,
    }
