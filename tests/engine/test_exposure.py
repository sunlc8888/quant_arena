"""Tests of the exposure records, the stop in the last bar, and the weight limits."""

from __future__ import annotations

from pathlib import Path

import pytest
from synthetic import END
from synthetic import STEP
from synthetic import make_challenge
from synthetic import run

from arena.engine.template import clean_weights

INTRADAY = """
class Strategy:
    rebalance_interval = "15m"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        # Buy at 00:15 and sell at 23:45. At 00:00 the account has no position.
        if (ts.hour, ts.minute) in ((0, 0), (23, 45)):
            return {}
        return {"BTC": 0.2}
"""


def test_the_exposure_uses_each_bar_and_not_only_the_position_at_midnight(tmp_path: Path) -> None:
    output = run(tmp_path, INTRADAY, lambda _ts: 40000.0)

    # The segment has 192 bars. The account holds BTC through 94 bars of each day.
    assert output.stats["exposure_bars"] == 192
    assert output.stats["time_in_market"] == pytest.approx(188 / 192)
    assert output.stats["net_exposure"] == pytest.approx(0.2 * 188 / 192, rel=5e-3)
    assert output.stats["gross_exposure"] == pytest.approx(output.stats["net_exposure"])
    # The daily table shows the position at 00:00. It has no position on any day.
    assert output.positions["quantity"].abs().sum() == 0.0


def test_equity_of_zero_in_the_last_bar_stops_the_run(tmp_path: Path) -> None:
    code = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        return {"BTC": 1.0, "ETH": 1.0}
"""
    # The two prices go down by 60 % in the last bar. No timer event comes after that bar.
    last = END - STEP
    output = run(
        tmp_path,
        code,
        lambda ts: 40000.0 if ts <= last else 16000.0,
        lambda ts: 2000.0 if ts <= last else 800.0,
        challenge=make_challenge(max_weight=1.0, max_leverage=2.0),
    )

    assert output.stats["busted"] is True
    assert output.stats["busted_at"] == "2024-01-03T00:00:00+00:00"
    assert output.equity["equity"].tolist() == [100000.0, 99880.0, 0.0]
    assert output.stats["unrealized_pnl_end"] == 0.0


def test_twenty_weights_of_one_tenth_are_not_more_than_the_limit() -> None:
    symbols = [f"S{number}" for number in range(20)]
    # Float arithmetic gives 2.0000000000000004 for this sum. The limit is 2.0.
    weights, invalid, limited = clean_weights(dict.fromkeys(symbols, 0.1), symbols, 0.25, 2.0)
    assert (invalid, limited) == (0, 0)
    assert weights.tolist() == [0.1] * 20

    weights, invalid, limited = clean_weights(dict.fromkeys(symbols, 0.11), symbols, 0.25, 2.0)
    assert limited == 1
    assert float(abs(weights).sum()) == pytest.approx(2.0)


def test_true_and_false_are_not_weights() -> None:
    weights, invalid, limited = clean_weights({"BTC": True, "ETH": False}, ["BTC", "ETH"], 0.25, 2.0)
    assert weights.tolist() == [0.0, 0.0]
    assert invalid == 2
