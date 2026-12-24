"""The score of a run: four dimensions, 100 points in total.

The score uses only the out-of-sample metrics, and the validation Sharpe ratio for the
retention. The contestant models do not see this formula. If the formula changes,
increase SCORING_VERSION. The saved equity and fills let the platform calculate the score
again without a new backtest.
"""

from __future__ import annotations

import math

SCORING_VERSION = 3

# (points, lower limit, upper limit). A value at the lower limit or below gets 0 points.
SHARPE = (25.0, -0.5, 3.0)
CALMAR = (15.0, 0.0, 4.0)
MAX_DRAWDOWN = {"neutral": (12.0, -0.25, -0.02), "cta": (12.0, -0.40, -0.05)}
SORTINO = (8.0, 0.0, 4.0)
RETENTION = (12.0, 0.2, 1.0)
PROFITABLE_MONTHS = (8.0, 0.3, 0.75)
PROFIT_PER_TURNOVER = (10.0, 0.0, 25.0)  # basis points
NEUTRAL_PURITY = (10.0, 0.0, 0.20)  # 0.20 - |beta|
CTA_PURITY = (10.0, 1.0, 1.6)  # profit factor of the daily profit and loss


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


def sharpe_retention(test_sharpe: float, valid_sharpe: float) -> float:
    """Return the out-of-sample Sharpe ratio divided by max(validation Sharpe ratio, 1.0).

    The result is 0 if the out-of-sample Sharpe ratio is zero, negative, or not a number.
    """
    if not math.isfinite(test_sharpe) or test_sharpe <= 0:
        return 0.0
    valid = valid_sharpe if math.isfinite(valid_sharpe) else 0.0
    return test_sharpe / max(valid, 1.0)


def score(kind: str, test: dict[str, float], valid_sharpe: float, low_activity: bool = False) -> dict[str, object]:
    """Return the points of each item, the points of each dimension, and the total.

    ``test`` is the metrics of the out-of-sample segment.

    A run with low activity gets no points for the maximum drawdown and for the purity.
    Without this rule, a strategy that does nothing gets the full points of these two
    items, because it has no drawdown and a beta of zero.
    """
    retention = sharpe_retention(test["sharpe"], valid_sharpe)
    if kind == "neutral":
        purity = _points(NEUTRAL_PURITY[2] - abs(test["beta"]), NEUTRAL_PURITY)
    else:
        purity = _points(test["profit_factor"], CTA_PURITY)
    items = {
        "sharpe": _points(test["sharpe"], SHARPE),
        "calmar": _points(test["calmar"], CALMAR),
        "max_drawdown": _points(test["max_drawdown"], MAX_DRAWDOWN[kind]),
        "sortino": _points(test["sortino"], SORTINO),
        "sharpe_retention": _points(retention, RETENTION),
        "profitable_months": _points(test["profitable_months"], PROFITABLE_MONTHS),
        "profit_per_turnover": _points(test["profit_per_turnover_bps"], PROFIT_PER_TURNOVER),
        "purity": purity,
    }
    if low_activity:
        items["max_drawdown"] = 0.0
        items["purity"] = 0.0
    dimensions = {
        "risk_adjusted_return": items["sharpe"] + items["calmar"],
        "drawdown_control": items["max_drawdown"] + items["sortino"],
        "stability": items["sharpe_retention"] + items["profitable_months"],
        "live_quality": items["profit_per_turnover"] + items["purity"],
    }
    return {
        "scoring_version": SCORING_VERSION,
        "total": round(sum(items.values()), 4),
        "dimensions": {name: round(value, 4) for name, value in dimensions.items()},
        "items": {name: round(value, 4) for name, value in items.items()},
        "sharpe_retention_ratio": round(retention, 6),
        "low_activity": low_activity,
    }
