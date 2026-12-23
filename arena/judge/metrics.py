"""Metrics of a backtest run.

All the metrics use the three tables of a run: equity, positions, and fills.
The returns are the daily returns of the equity at 00:00 UTC. A year has 365 days.
A metric that has no defined value is NaN.
"""

from __future__ import annotations

import math

import numpy as np

from arena.engine.nautilus_ext.export import BacktestOutput

DAYS_PER_YEAR = 365


def compute_metrics(output: BacktestOutput, benchmark: np.ndarray) -> dict[str, float]:
    """Calculate the metrics of one run.

    ``benchmark`` contains the daily return of the benchmark for each day of the segment.
    """
    equity = output.equity["equity"].to_numpy(dtype="float64")
    days = len(equity) - 1
    if days < 1 or len(benchmark) != days:
        raise ValueError("The equity table and the benchmark do not have the same number of days.")
    years = days / DAYS_PER_YEAR

    previous = equity[:-1]
    safe = np.where(previous > 0, previous, 1.0)
    returns = np.where(previous > 0, equity[1:] / safe - 1.0, 0.0)
    pnl = np.diff(equity)

    mean = float(returns.mean())
    deviation = float(returns.std(ddof=1)) if days > 1 else 0.0
    sharpe = mean / deviation * math.sqrt(DAYS_PER_YEAR) if deviation > 1e-12 else math.nan
    downside = math.sqrt(float(np.mean(np.minimum(returns, 0.0) ** 2)))
    sortino = mean / downside * math.sqrt(DAYS_PER_YEAR) if downside > 1e-12 else math.nan

    total_return = float(equity[-1] / equity[0] - 1.0)
    annual_return = float((equity[-1] / equity[0]) ** (1.0 / years) - 1.0) if equity[-1] > 0 else -1.0
    peak = np.maximum.accumulate(equity)
    max_drawdown = float((equity / peak - 1.0).min())
    calmar = annual_return / abs(max_drawdown) if max_drawdown < -1e-12 else math.nan

    gains = float(pnl[pnl > 0].sum())
    losses = float(-pnl[pnl < 0].sum())
    profit_factor = gains / losses if losses > 1e-12 else math.nan

    # One month value for each calendar month. A day belongs to the month in which it starts.
    months = output.equity["ts"].dt.strftime("%Y-%m").to_numpy()[:-1]
    month_pnl = {}
    for month, value in zip(months, pnl, strict=True):
        month_pnl[month] = month_pnl.get(month, 0.0) + float(value)
    profitable_months = float(np.mean([value > 0 for value in month_pnl.values()]))

    # Positions at the end of each day. The first mark is the start, where the account is flat.
    marks = len(equity)
    weights = output.positions["weight"].to_numpy(dtype="float64").reshape(marks, -1)[1:]
    net = weights.sum(axis=1)
    gross = np.abs(weights).sum(axis=1)

    traded = float(output.fills["value"].sum())
    turnover = traded / float(equity.mean()) / years if equity.mean() > 0 else math.nan
    # Net profit for each unit of traded value, in basis points.
    profit_per_turnover = (equity[-1] - equity[0]) / traded * 10_000 if traded > 0 else math.nan

    variance = float(np.var(benchmark))
    if variance > 1e-18 and deviation > 1e-12:
        beta = float(np.cov(returns, benchmark, ddof=0)[0, 1] / variance)
        alpha = (mean - beta * float(benchmark.mean())) * DAYS_PER_YEAR
        r_squared = float(np.corrcoef(returns, benchmark)[0, 1] ** 2)
    else:
        beta, alpha, r_squared = 0.0, mean * DAYS_PER_YEAR, 0.0

    return {
        "days": float(days),
        "total_return": total_return,
        "annual_return": annual_return,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": max_drawdown,
        "calmar": calmar,
        "profit_factor": profit_factor,
        "profitable_months": profitable_months,
        "turnover": turnover,
        "profit_per_turnover_bps": float(profit_per_turnover),
        "trades": float(len(output.fills)),
        "net_exposure": float(np.abs(net).mean()),
        "gross_exposure": float(gross.mean()),
        "time_in_market": float((gross > 1e-9).mean()),
        "beta": beta,
        "alpha": alpha,
        "r_squared": r_squared,
        "fees": float(output.stats.get("fees", 0.0)),
        "funding_cost": float(output.stats.get("funding_cost", 0.0)),
        "final_equity": float(equity[-1]),
    }


def development_objective(sharpe_train: float, sharpe_valid: float) -> float:
    """Return the public objective of the development data.

    objective = Sharpe_valid - 0.5 * max(0, Sharpe_train - Sharpe_valid)

    A Sharpe ratio that has no defined value counts as 0.
    """
    train = sharpe_train if math.isfinite(sharpe_train) else 0.0
    valid = sharpe_valid if math.isfinite(sharpe_valid) else 0.0
    return valid - 0.5 * max(0.0, train - valid)


def to_json(metrics: dict[str, float]) -> dict[str, float | None]:
    """Replace the values that JSON cannot contain (NaN, infinity) with null."""
    return {name: (value if math.isfinite(value) else None) for name, value in metrics.items()}
