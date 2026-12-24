"""Tests of the bridge with values that a person calculated by hand.

The synthetic segment is 2024-01-01 and 2024-01-02. The initial balance is 100000 USDT.
The cost rate is 6 bps. BTC and ETH have a quantity step of 0.001.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from synthetic import END
from synthetic import HOUR
from synthetic import START
from synthetic import make_challenge
from synthetic import run

from arena.challenge import NANOS_PER_DAY
from arena.engine.template import StrategyError

DAY1 = START + NANOS_PER_DAY


def constant(price: float):
    return lambda _ts: price


def step(before: float, after: float, at_ns: int):
    """Return a price that changes one time, for the bars that close after ``at_ns``."""
    return lambda ts: before if ts <= at_ns else after


HALF_BTC = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        return {"BTC": 0.5}
"""


def test_target_weights_become_orders_and_funding_uses_the_old_position(tmp_path: Path) -> None:
    # BTC is 40000 until 12:00 on day 1, then 44000.
    output = run(
        tmp_path,
        HALF_BTC,
        step(40000.0, 44000.0, START + 12 * HOUR),
        funding=[("BTC", "0.0001", START + 8 * HOUR, 8), ("BTC", "0.0002", DAY1, 8), ("BTC", "0.0001", END, 8)],
        challenge=make_challenge(max_weight=1.0),
    )

    # Start: the target quantity is 0.5 * 100000 / 40000 = 1.250. Fee: 50000 * 0.0006 = 30.
    # Day 1: the price is 44000. The equity before the rebalance is
    #   100000 - 30 (fee) - 5 (funding at 08:00: 1.25 * 40000 * 0.0001)
    #   - 11 (funding at 00:00: the OLD position 1.25 * 44000 * 0.0002) + 1.25 * 4000 = 104954.
    #   The target quantity is trunc(0.5 * 104954 / 44000, 3 decimals) = 1.192.
    #   The order is a sale of 0.058 at 44000: value 2552, fee 1.5312.
    # End: the last settlement uses the new position: 1.192 * 44000 * 0.0001 = 5.2448.
    #   The equity is 104954 - 1.5312 - 5.2448 = 104947.224.
    fills = output.fills
    assert fills["ts"].astype("int64").tolist() == [START + 1, DAY1 + 1]  # 1 ns after the close
    assert fills["side"].tolist() == ["BUY", "SELL"]
    assert fills["quantity"].tolist() == pytest.approx([1.25, 0.058])
    assert fills["price"].tolist() == [40000.0, 44000.0]
    assert fills["fee"].tolist() == pytest.approx([30.0, 1.5312])

    # Daily marks: the start, day 1 (before its rebalance), and the end.
    assert output.equity["ts"].astype("int64").tolist() == [START, DAY1, END]
    assert output.equity["equity"].tolist() == pytest.approx([100000.0, 104954.0, 104947.224])

    btc = output.positions[output.positions["symbol"] == "BTC"]
    assert btc["quantity"].tolist() == pytest.approx([0.0, 1.25, 1.192])
    assert btc["weight"].tolist() == pytest.approx([0.0, 1.25 * 44000 / 104954.0, 1.192 * 44000 / 104947.224])

    assert output.stats["rebalances"] == 2  # at the start and at day 1, not at the end
    # The records contain all three settlements, also the one at the last instant.
    assert output.stats["funding_cost"] == pytest.approx(5.0 + 11.0 + 5.2448)
    assert output.stats["fees"] == pytest.approx(31.5312)
    assert output.stats["rejected_orders"] == 0
    # The position was long at all times. The price went from 40000 to 44000 with 1.25 BTC.
    assert output.stats["long_profit"] == pytest.approx(1.25 * 4000.0)
    assert output.stats["short_profit"] == 0.0
    # Identity: price profit - fees - funding = change of the equity.
    change = output.stats["long_profit"] + output.stats["short_profit"] - output.stats["fees"] - output.stats["funding_cost"]
    assert change == pytest.approx(104947.224 - 100000.0)
    # The same values for each instrument. ETH had no position.
    by_instrument = output.stats["instrument_profit"]
    assert by_instrument["BTC"]["price_profit"] == pytest.approx(1.25 * 4000.0)
    assert by_instrument["BTC"]["fees"] == pytest.approx(31.5312)
    assert by_instrument["BTC"]["funding_cost"] == pytest.approx(5.0 + 11.0 + 5.2448)
    assert by_instrument["BTC"]["net_profit"] == pytest.approx(104947.224 - 100000.0)
    assert by_instrument["ETH"] == {"price_profit": 0.0, "fees": 0.0, "funding_cost": 0.0, "net_profit": 0.0}


def test_weight_limits(tmp_path: Path) -> None:
    code = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def __init__(self):
        self.done = False

    def on_rebalance(self, ts, market):
        if self.done:
            return None
        self.done = True
        return {"BTC": 0.9, "ETH": -0.9}
"""
    output = run(tmp_path, code, constant(40000.0), challenge=make_challenge(max_weight=0.25, max_leverage=0.4))

    # The limit of one instrument makes the weights +0.25 and -0.25. Their sum is 0.5.
    # The leverage limit is 0.4, thus the two weights become +0.2 and -0.2.
    #   BTC: 0.2 * 100000 / 40000 = 0.500.  ETH: 0.2 * 100000 / 2000 = 10.000 (short).
    last = output.positions[output.positions["ts"] == output.positions["ts"].max()]
    assert dict(zip(last["symbol"], last["quantity"], strict=True)) == pytest.approx({"BTC": 0.5, "ETH": -10.0})
    assert output.stats["limited_rebalances"] == 1
    assert len(output.fills) == 2  # None at the second rebalance keeps the positions


def test_no_order_on_a_gap_bar(tmp_path: Path) -> None:
    code = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        return {"BTC": 0.2, "ETH": 0.2}
"""
    # ETH did not trade in the bar that closes at the start.
    output = run(tmp_path, code, constant(40000.0), gaps={(START, "ETH")})

    assert output.stats["skipped_gap_orders"] == 1
    first = output.fills[output.fills["ts"].astype("int64") == START + 1]
    assert first["symbol"].tolist() == ["BTC"]
    # The platform sends the ETH order at the subsequent rebalance.
    second = output.fills[output.fills["ts"].astype("int64") == DAY1 + 1]
    assert "ETH" in second["symbol"].tolist()


def test_small_order_is_not_sent(tmp_path: Path) -> None:
    # Start: buy 1.250 BTC, fee 30. Day 1: the equity is 99970 and the price did not change.
    #   The target quantity is trunc(0.5 * 99970 / 40000, 3 decimals) = 1.249.
    #   The change is 0.001 BTC = 40 USDT. This is less than the minimum of 50 USDT.
    output = run(tmp_path, HALF_BTC, constant(40000.0), challenge=make_challenge(max_weight=1.0))

    assert len(output.fills) == 1
    assert output.stats["skipped_small_orders"] == 1


def test_full_close_is_always_permitted(tmp_path: Path) -> None:
    code = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def __init__(self):
        self.calls = 0

    def on_rebalance(self, ts, market):
        self.calls += 1
        return {"BTC": 0.0008} if self.calls == 1 else {}
"""
    # Start: 0.0008 * 100000 / 40000 = 0.002 BTC = 80 USDT. The price then goes to 20000.
    # Day 1: the position has a value of 40 USDT, less than the minimum. The close still goes out.
    output = run(tmp_path, code, step(40000.0, 20000.0, START + 12 * HOUR))

    assert output.fills["quantity"].tolist() == pytest.approx([0.002, 0.002])
    assert output.fills["side"].tolist() == ["BUY", "SELL"]
    assert output.stats["skipped_small_orders"] == 0


def test_run_stops_when_the_equity_is_zero_or_less(tmp_path: Path) -> None:
    code = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        return {"BTC": 1.0, "ETH": 1.0}
"""
    # Start: buy 2.5 BTC and 50 ETH, 200000 USDT in total. Fee: 120.
    # At 06:15 the two prices go down by 60 %: the loss is 120000. Equity: -20120.
    drop = START + 6 * HOUR
    output = run(
        tmp_path,
        code,
        step(40000.0, 16000.0, drop),
        step(2000.0, 800.0, drop),
        challenge=make_challenge(max_weight=1.0, max_leverage=2.0),
    )

    assert output.stats["busted"] is True
    assert output.stats["busted_at"] == "2024-01-01T06:15:00+00:00"
    # After the stop, the equity is zero and the account has no position.
    assert output.equity["equity"].tolist() == [100000.0, 0.0, 0.0]
    assert output.fills["side"].tolist() == ["BUY", "BUY", "SELL", "SELL"]
    last = output.positions[output.positions["ts"] == output.positions["ts"].max()]
    assert last["quantity"].tolist() == [0.0, 0.0]


def test_strategy_sees_no_bar_after_the_decision_time(tmp_path: Path) -> None:
    code = """
class Strategy:
    rebalance_interval = "4h"
    lookback_bars = 6

    def on_rebalance(self, ts, market):
        for interval in ("15m", "1h", "4h", "1d"):
            close = market.history("close", interval, 3)
            assert close.index[-1] <= ts, (interval, close.index[-1], ts)
        newest = market.history("close", "15m", 1)
        assert newest.index[-1] == ts
        # The price is the number of 15-minute bars from the start. Thus the newest value shows the time.
        assert newest["BTC"].iloc[-1] == 1000 + (ts.value - %d) // %d
        assert market.history().shape == (6, 2)  # the declared interval and lookback
        return {}
""" % (START, 15 * 60 * 1_000_000_000)
    output = run(tmp_path, code, lambda ts: 1000.0 + (ts - START) // (15 * 60 * 1_000_000_000))

    assert output.stats["rebalances"] == 12  # each 4 hours for 2 days


def test_strategy_errors_are_reported(tmp_path: Path) -> None:
    template = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        %s
"""
    with pytest.raises(StrategyError, match="ZeroDivisionError"):
        run(tmp_path, template % "return {'BTC': 1 / 0}", constant(40000.0))
    with pytest.raises(StrategyError, match="unknown instruments"):
        run(tmp_path, template % "return {'XYZ': 0.1}", constant(40000.0))
    with pytest.raises(StrategyError, match="200 days"):
        run(tmp_path, template % "return market.history('close', '1d', 201)", constant(40000.0))

    # A weight that is not a number becomes 0, and the run continues.
    output = run(tmp_path, template % "return {'BTC': float('nan'), 'ETH': 0.1}", constant(40000.0))
    assert output.stats["invalid_weights"] == 2  # one for each of the two rebalances
    assert set(output.fills["symbol"]) == {"ETH"}


def test_time_limit_stops_a_slow_strategy(tmp_path: Path) -> None:
    slow = """
import time


class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        time.sleep(0.4)
        return {}
"""
    with pytest.raises(StrategyError, match="time limit|more time than the limit"):
        run(tmp_path, slow, constant(40000.0), time_limit_seconds=0.2)
    # The same strategy runs without a limit.
    assert run(tmp_path, slow, constant(40000.0)).stats["rebalances"] == 2


def test_time_limit_stops_code_that_does_not_return(tmp_path: Path) -> None:
    endless = """
class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        while True:
            pass
"""
    with pytest.raises(StrategyError, match="time limit"):
        run(tmp_path, endless, constant(40000.0), time_limit_seconds=0.3)
    # After a stop, the subsequent run has no timer and no error.
    assert run(tmp_path, HALF_BTC, constant(40000.0)).stats["rebalances"] == 2
