"""Tests of the metrics with values that a person calculated by hand."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from arena.engine.nautilus_ext.export import BacktestOutput
from arena.judge.metrics import compute_metrics
from arena.judge.metrics import development_objective
from arena.judge.metrics import to_json


def make_output(equity: list[float], weights: list[list[float]], traded: float = 0.0) -> BacktestOutput:
    """Make a run with daily marks from 2024-01-30. Thus the days are in two months."""
    times = pd.date_range("2024-01-30", periods=len(equity), freq="D", tz="UTC")
    symbols = ["BTC", "ETH"]
    positions = pd.DataFrame(
        {
            "ts": np.repeat(times, 2),
            "symbol": symbols * len(equity),
            "quantity": 0.0,
            "price": 0.0,
            "value": 0.0,
            "weight": np.array(weights).ravel(),
        },
    )
    fills = pd.DataFrame({"value": [traded]}) if traded else pd.DataFrame({"value": pd.Series(dtype="float64")})
    return BacktestOutput(
        challenge_id="test",
        period="train",
        start_ns=0,
        end_ns=0,
        interval="1d",
        lookback_bars=1,
        equity=pd.DataFrame({"ts": times, "equity": equity}),
        positions=positions,
        fills=fills,
        stats={"fees": 1.5, "funding_cost": -0.5},
    )


def test_metrics_of_a_small_run() -> None:
    # Daily returns: +10 %, -10 %, +10 %.
    output = make_output(
        [100.0, 110.0, 99.0, 108.9],
        [[0.0, 0.0], [0.5, -0.5], [0.5, -0.3], [0.2, 0.0]],
        traded=1000.0,
    )
    # The return of the run is 2 times the return of the benchmark on each day.
    metrics = compute_metrics(output, np.array([0.05, -0.05, 0.05]))

    # mean = 0.1 / 3. Sample deviation = sqrt(((1/15)^2 + (2/15)^2 + (1/15)^2) / 2) = 0.1154700...
    mean = 0.1 / 3
    deviation = math.sqrt(((1 / 15) ** 2 + (2 / 15) ** 2 + (1 / 15) ** 2) / 2)
    assert metrics["sharpe"] == pytest.approx(mean / deviation * math.sqrt(365))
    # Only one day has a negative return: downside deviation = sqrt(0.1^2 / 3).
    assert metrics["sortino"] == pytest.approx(mean / math.sqrt(0.01 / 3) * math.sqrt(365))
    assert metrics["total_return"] == pytest.approx(0.089)
    assert metrics["annual_return"] == pytest.approx(1.089 ** (365 / 3) - 1)
    assert metrics["max_drawdown"] == pytest.approx(99 / 110 - 1)  # from 110 to 99
    assert metrics["calmar"] == pytest.approx(metrics["annual_return"] / 0.1)
    # Daily profit and loss: +10, -11, +9.9.
    assert metrics["profit_factor"] == pytest.approx(19.9 / 11)
    # January has the days 30 and 31: +10 - 11 = -1. February has one day: +9.9.
    assert metrics["profitable_months"] == pytest.approx(0.5)

    # Positions at the end of each day (the first mark is the start).
    assert metrics["net_exposure"] == pytest.approx((0.0 + 0.2 + 0.2) / 3)
    assert metrics["gross_exposure"] == pytest.approx((1.0 + 0.8 + 0.2) / 3)
    assert metrics["time_in_market"] == 1.0
    # Traded value / mean equity / years.
    assert metrics["turnover"] == pytest.approx(1000.0 / ((100 + 110 + 99 + 108.9) / 4) / (3 / 365))
    assert metrics["trades"] == 1.0

    assert metrics["beta"] == pytest.approx(2.0)
    assert metrics["alpha"] == pytest.approx(0.0, abs=1e-12)
    assert metrics["r_squared"] == pytest.approx(1.0)
    assert (metrics["fees"], metrics["funding_cost"]) == (1.5, -0.5)


def test_metrics_of_a_flat_run() -> None:
    output = make_output([100.0, 100.0, 100.0], [[0.0, 0.0]] * 3)
    metrics = compute_metrics(output, np.array([0.01, -0.02]))

    # A run without a change of the equity has no defined Sharpe ratio.
    assert math.isnan(metrics["sharpe"])
    assert math.isnan(metrics["calmar"])
    assert metrics["max_drawdown"] == 0.0
    assert metrics["time_in_market"] == 0.0
    assert metrics["beta"] == 0.0
    assert to_json(metrics)["sharpe"] is None


def test_metrics_after_the_equity_went_to_zero() -> None:
    output = make_output([100.0, 0.0, 0.0], [[0.0, 0.0], [1.0, 1.0], [0.0, 0.0]])
    metrics = compute_metrics(output, np.array([0.0, 0.0]))

    assert metrics["total_return"] == -1.0
    assert metrics["annual_return"] == -1.0
    assert metrics["max_drawdown"] == -1.0


def test_development_objective() -> None:
    # objective = Sharpe_valid - 0.5 * max(0, Sharpe_train - Sharpe_valid)
    assert development_objective(2.0, 1.0) == 0.5  # the train segment is better: a penalty
    assert development_objective(0.5, 1.0) == 1.0  # the validation segment is better: no penalty
    assert development_objective(math.nan, 1.0) == 1.0  # a Sharpe ratio without a value counts as 0
    assert development_objective(1.0, math.nan) == -0.5


def test_a_run_with_a_profit_and_without_a_loss_has_ratios_without_a_limit() -> None:
    output = make_output([100.0, 101.0, 102.0, 103.0], [[0.0, 0.0], [1.0, 0.0], [1.0, 0.0], [1.0, 0.0]], traded=100.0)
    metrics = compute_metrics(output, np.zeros(3))

    assert metrics["sortino"] == math.inf
    assert metrics["calmar"] == math.inf
    assert metrics["profit_factor"] == math.inf
    # JSON has no infinity. The files keep it as a text, because it is not the same as "no value".
    assert to_json(metrics)["sortino"] == "inf"
    assert to_json({"sharpe": math.nan, "worst": -math.inf}) == {"sharpe": None, "worst": "-inf"}

    # A run that does nothing has no ratio. It is not the same as a run without a loss.
    flat = compute_metrics(make_output([100.0] * 4, [[0.0, 0.0]] * 4), np.zeros(3))
    assert math.isnan(flat["sortino"]) and math.isnan(flat["calmar"]) and math.isnan(flat["profit_factor"])


def test_the_exposure_of_the_engine_replaces_the_daily_positions() -> None:
    # The daily positions show no position. The engine saw a position in the days.
    output = make_output([100.0, 101.0, 102.0], [[0.0, 0.0]] * 3)
    output.stats.update(exposure_bars=192, net_exposure=0.3, gross_exposure=0.4, time_in_market=0.9)
    metrics = compute_metrics(output, np.zeros(2))

    assert (metrics["net_exposure"], metrics["gross_exposure"], metrics["time_in_market"]) == (0.3, 0.4, 0.9)
