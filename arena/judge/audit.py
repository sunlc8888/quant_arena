"""Audit metrics. The leaderboard shows them, but they do not change the score."""

from __future__ import annotations

import math

import numpy as np
from scipy.stats import kurtosis
from scipy.stats import norm
from scipy.stats import skew

from arena.engine.nautilus_ext.export import BacktestOutput

EULER_GAMMA = 0.5772156649015329


def daily_returns(output: BacktestOutput) -> np.ndarray:
    """Return the daily returns of a run. A day after the equity went to zero has the return 0."""
    equity = output.equity["equity"].to_numpy(dtype="float64")
    previous = equity[:-1]
    safe = np.where(previous > 0, previous, 1.0)
    return np.where(previous > 0, equity[1:] / safe - 1.0, 0.0)


def deflated_sharpe(returns: np.ndarray, trials: int, trial_sharpes: list[float] | None = None) -> float:
    """Return the Deflated Sharpe Ratio (Bailey and Lopez de Prado, 2014).

    It is the probability that the true Sharpe ratio is above zero, after a correction
    for the number of trials. ``trial_sharpes`` are the annual Sharpe ratios of the trials.
    If fewer than 2 are available, the variance of the Sharpe estimate replaces their variance.
    """
    count = len(returns)
    deviation = float(returns.std(ddof=1)) if count > 1 else 0.0
    if count < 3 or deviation <= 1e-12:
        return math.nan
    sharpe = float(returns.mean()) / deviation  # for one day
    skewness = float(skew(returns))
    kurt = float(kurtosis(returns, fisher=False))
    estimate_variance = (1.0 - skewness * sharpe + (kurt - 1.0) / 4.0 * sharpe**2) / (count - 1)
    if estimate_variance <= 0:
        return math.nan

    trials = max(1, int(trials))
    usable = [value / math.sqrt(365) for value in (trial_sharpes or []) if math.isfinite(value)]
    variance = float(np.var(usable, ddof=1)) if len(usable) >= 2 else estimate_variance
    if variance <= 1e-12:
        # All the trials gave the same Sharpe ratio. Their variance cannot measure the selection.
        variance = estimate_variance
    if trials == 1:
        expected_maximum = 0.0
    else:
        expected_maximum = math.sqrt(variance) * (
            (1.0 - EULER_GAMMA) * norm.ppf(1.0 - 1.0 / trials) + EULER_GAMMA * norm.ppf(1.0 - 1.0 / (trials * math.e))
        )
    return float(norm.cdf((sharpe - expected_maximum) / math.sqrt(estimate_variance)))


def monthly_returns(output: BacktestOutput, benchmark: np.ndarray) -> list[dict[str, object]]:
    """Return the return of the run and of the benchmark for each calendar month."""
    months = output.equity["ts"].dt.strftime("%Y-%m").to_numpy()[:-1]
    returns = daily_returns(output)
    rows: dict[str, list[float]] = {}
    for month, own, base in zip(months, returns, benchmark, strict=True):
        totals = rows.setdefault(month, [1.0, 1.0])
        totals[0] *= 1.0 + float(own)
        totals[1] *= 1.0 + float(base)
    return [
        {"month": month, "return": totals[0] - 1.0, "benchmark": totals[1] - 1.0} for month, totals in rows.items()
    ]


def instrument_profit(output: BacktestOutput) -> dict[str, object]:
    """Return the profit of each instrument, and how much of the result one instrument makes.

    ``top_instrument`` is the instrument with the largest profit or loss.
    ``top_instrument_share`` is its part of the sum of the absolute profits of all the
    instruments. With 15 instruments of equal effect, it is 1/15.
    ``profit_without_top`` is the profit of all the other instruments together.
    """
    table = output.stats.get("instrument_profit") or {}
    rows = sorted(({"symbol": code, **values} for code, values in table.items()), key=lambda row: -row["net_profit"])
    absolute = sum(abs(row["net_profit"]) for row in rows)
    if absolute <= 1e-9:
        return {"instrument_profit": rows, "top_instrument": None, "top_instrument_share": math.nan, "profit_without_top": math.nan}
    top = max(rows, key=lambda row: abs(row["net_profit"]))
    return {
        "instrument_profit": rows,
        "top_instrument": top["symbol"],
        "top_instrument_share": abs(top["net_profit"]) / absolute,
        "profit_without_top": sum(row["net_profit"] for row in rows) - top["net_profit"],
    }


def audit(
    test: BacktestOutput,
    test_metrics: dict[str, float],
    benchmark: np.ndarray,
    *,
    valid_sharpe: float,
    valid_sharpe_double_cost: float,
    trials: int,
    trial_sharpes: list[float],
    valid_returns: np.ndarray,
) -> dict[str, object]:
    """Return the audit metrics of a run."""
    equity = test.equity["equity"].to_numpy(dtype="float64")
    total_profit = float(equity[-1] - equity[0])
    unrealized = float(test.stats.get("unrealized_pnl_end", 0.0))
    retained = (
        valid_sharpe_double_cost / valid_sharpe
        if math.isfinite(valid_sharpe) and math.isfinite(valid_sharpe_double_cost) and valid_sharpe > 0
        else math.nan
    )
    return {
        "alpha": test_metrics["alpha"],
        "beta": test_metrics["beta"],
        "r_squared": test_metrics["r_squared"],
        "net_exposure": test_metrics["net_exposure"],
        # Profit from price changes for each side. The fees and the funding are separate items.
        "long_profit": float(test.stats.get("long_profit", 0.0)),
        "short_profit": float(test.stats.get("short_profit", 0.0)),
        "funding_cost": test_metrics["funding_cost"],
        "fees": test_metrics["fees"],
        "turnover": test_metrics["turnover"],
        "monthly": monthly_returns(test, benchmark),
        # The trials selected the strategy on the validation segment. Thus the correction uses it.
        "deflated_sharpe_valid": deflated_sharpe(valid_returns, trials, trial_sharpes),
        "trials": trials,
        "valid_sharpe_double_cost": valid_sharpe_double_cost,
        "double_cost_sharpe_retention": retained,
        # The share has a meaning only for a run with a profit.
        "unrealized_share_of_profit": unrealized / total_profit if total_profit > 1e-9 else math.nan,
        **instrument_profit(test),
    }
