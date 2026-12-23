"""Golden tests for the execution rules on nautilus_trader 2.0.0rc11.

Each expected value comes from a calculation by hand. The comments show the arithmetic.
If one of these tests fails after a change of the engine version, examine the execution
rules again before you use the new version.
"""

from __future__ import annotations

from decimal import Decimal as D

from harness import BTC_CLOSES
from harness import ETH_CLOSES
from harness import FIRST_CLOSE
from harness import at
from harness import run_scenario
from nautilus_trader.backtest import BacktestEngine
from nautilus_trader.backtest import BacktestEngineConfig
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.model import AccountType
from nautilus_trader.model import Money
from nautilus_trader.model import OmsType

from arena.engine.nautilus_ext.instruments import BAR_NANOS
from arena.engine.nautilus_ext.instruments import USDT
from arena.engine.nautilus_ext.instruments import VENUE
from arena.engine.nautilus_ext.instruments import perpetual
from arena.engine.nautilus_ext.venue import ExecutionRules

POOL = "BTC ETH SOL BNB XRP DOGE ADA LINK LTC BCH AVAX DOT UNI ATOM NEAR FIL ETC TRX XLM AAVE".split()

# ---------------------------------------------------------------------------------------
# Main scenario. The cost rate is 6 bps for each side. The initial balance is 100000 USDT.
# ---------------------------------------------------------------------------------------
SCRIPT = {
    (at(7, 30), "BTC"): D("1.000"),    # open a long position
    (at(7, 30), "ETH"): D("-10.000"),  # open a short position
    (at(8, 30), "BTC"): D("-0.500"),   # close a part of the long position
    (at(10, 0), "ETH"): D("5.000"),    # close a part of the short position
    (at(11, 0), "BTC"): D("-1.000"),   # go from long 0.5 to short 0.5
}  # fmt: skip
FUNDING = [
    ("BTC", "0.0001", at(8, 0), 8),    # interval of 8 hours
    ("ETH", "-0.0002", at(8, 0), 4),   # interval of 4 hours
    ("ETH", "0.0003", at(12, 0), 4),
]  # fmt: skip


def test_market_order_fills_at_close_of_decision_bar() -> None:
    result = run_scenario(SCRIPT, FUNDING)

    # (code, side, quantity, price = close of the decision bar, time = close time of that bar)
    expected = [
        ("BTC", "BUY", D("1.000"), D("40100.00"), at(7, 30)),
        ("ETH", "SELL", D("10.000"), D("2010.00"), at(7, 30)),
        ("BTC", "SELL", D("0.500"), D("40500.00"), at(8, 30)),
        ("ETH", "BUY", D("5.000"), D("2120.00"), at(10, 0)),
        ("BTC", "SELL", D("1.000"), D("40800.00"), at(11, 0)),
    ]
    actual = [(f.code, f.side, f.quantity, f.price, f.ts_event) for f in result.fills]
    assert actual == expected


def test_fee_is_cost_rate_times_notional() -> None:
    result = run_scenario(SCRIPT, FUNDING)

    expected = [
        D("24.06"),  # 1.0 * 40100 * 0.0006
        D("12.06"),  # 10 * 2010 * 0.0006
        D("12.15"),  # 0.5 * 40500 * 0.0006
        D("6.36"),   # 5 * 2120 * 0.0006
        D("24.48"),  # 1.0 * 40800 * 0.0006
    ]  # fmt: skip
    assert [f.fee for f in result.fills] == expected


def test_funding_amount_and_direction() -> None:
    result = run_scenario(SCRIPT, FUNDING)

    # 08:00. The settlement price is the 08:00 close.
    #   BTC: long 1.0, rate +0.0001. The long position pays 1.0 * 40400 * 0.0001 = 4.04.
    #   ETH: short 10, rate -0.0002. The short position pays 10 * 2040 * 0.0002 = 4.08.
    assert sorted(result.balance_changes_at(at(8, 0))) == [D("-4.08"), D("-4.04")]

    # 12:00. Only ETH has a boundary, because its interval is 4 hours.
    #   ETH: short 5, rate +0.0003. The short position receives 5 * 2150 * 0.0003 = 3.225.
    #   BTC: short 0.5, but no boundary at 12:00 for an interval of 8 hours. No payment.
    assert result.balance_changes_at(at(12, 0)) == [D("3.225")]


def test_balance_after_each_event() -> None:
    result = run_scenario(SCRIPT, FUNDING)

    assert result.balances[0][1] == D("100000")
    # 07:30  100000 - 24.06 - 12.06
    assert result.balance_after(at(7, 30)) == D("99963.88")
    # 08:00  99963.88 - 4.04 - 4.08 (funding)
    assert result.balance_after(at(8, 0)) == D("99955.76")
    # 08:30  99955.76 - 12.15 + 0.5 * (40500 - 40100) = 99955.76 - 12.15 + 200
    assert result.balance_after(at(8, 30)) == D("100143.61")
    # 10:00  100143.61 - 6.36 + 5 * (2010 - 2120) = 100143.61 - 6.36 - 550
    assert result.balance_after(at(10, 0)) == D("99587.25")
    # 11:00  99587.25 - 24.48 + 0.5 * (40800 - 40100) = 99587.25 - 24.48 + 350
    assert result.balance_after(at(11, 0)) == D("99912.77")
    # 12:00  99912.77 + 3.225 (funding)
    assert result.balance_after(at(12, 0)) == D("99915.995")
    assert result.final_balance == D("99915.995")


def test_engine_keeps_open_positions_at_the_end() -> None:
    result = run_scenario(SCRIPT, FUNDING)

    # The engine does not close the positions when the data stops.
    assert result.open_positions == {
        "BTC": (D("-0.5"), D("40800")),  # the remainder of the sell order at 11:00
        "ETH": (D("-5"), D("2010")),     # the remainder of the short position from 07:30
    }  # fmt: skip
    # The equity uses the last closes (BTC 41600, ETH 2160) without a cost to close.
    #   BTC: -0.5 * (41600 - 40800) = -400
    #   ETH: -5 * (2160 - 2010) = -750
    #   99915.995 - 400 - 750
    assert result.final_equity == D("98765.995")


def test_bar_timestamps_are_close_times() -> None:
    result = run_scenario({})

    assert len(result.bars_seen) == len(BTC_CLOSES) + len(ETH_CLOSES)
    for code in ("BTC", "ETH"):
        seen = [bar for bar in result.bars_seen if bar.code == code]
        expected_times = [FIRST_CLOSE + i * BAR_NANOS for i in range(len(seen))]
        # The strategy gets each bar when the clock is at the close time of the bar.
        assert [bar.clock_ns for bar in seen] == expected_times
        assert [bar.ts_init for bar in seen] == expected_times
        assert [bar.ts_event for bar in seen] == expected_times


# ---------------------------------------------------------------------------------------
# A rebalance at a funding boundary. The engine permits two sequences.
# ---------------------------------------------------------------------------------------
BOUNDARY_SCRIPT = {
    (at(7, 30), "BTC"): D("1.000"),
    (at(8, 0), "BTC"): D("1.000"),  # this bar closes at the funding boundary
}
BOUNDARY_FUNDING = [("BTC", "0.0001", at(8, 0), 8)]


def test_order_in_bar_callback_fills_before_funding() -> None:
    result = run_scenario(BOUNDARY_SCRIPT, BOUNDARY_FUNDING, submit_mode="on_bar")

    assert result.fills[1].ts_event == at(8, 0)
    assert result.fills[1].price == D("40400.00")
    # The new position (2.0) pays: fee 24.24, then funding 2.0 * 40400 * 0.0001 = 8.08.
    assert result.balance_changes_at(at(8, 0)) == [D("-24.24"), D("-8.08")]


def test_order_after_close_fills_after_funding() -> None:
    result = run_scenario(BOUNDARY_SCRIPT, BOUNDARY_FUNDING, submit_mode="after_close")

    # The old position (1.0) pays the funding: 1.0 * 40400 * 0.0001 = 4.04.
    assert result.balance_changes_at(at(8, 0)) == [D("-4.04")]
    # The order fills 1 nanosecond later, at the same close.
    assert result.fills[1].ts_event == at(8, 0) + 1
    assert result.fills[1].price == D("40400.00")
    assert result.balance_changes_at(at(8, 0) + 1) == [D("-24.24")]


# ---------------------------------------------------------------------------------------
# Facts about the engine that the adapter layer must know.
# ---------------------------------------------------------------------------------------
def test_large_order_fills_completely_at_the_close() -> None:
    # Each bar of the small data set has a volume of 100. This order is 5 times larger.
    result = run_scenario({(at(7, 30), "ETH"): D("500.000")})

    # The cost rate contains the slippage. Thus the fill price does not change with the order size.
    #   One fill: 500 at 2010.00. Fee: 500 * 2010 * 0.0006 = 603.
    assert [(f.quantity, f.price, f.fee) for f in result.fills] == [(D("500.000"), D("2010.00"), D("603"))]


def test_bars_with_the_same_timestamp_arrive_in_data_sequence() -> None:
    btc_first = run_scenario({})
    eth_first = run_scenario({}, eth_first=True)

    # The engine does not sort bars of the same timestamp by instrument. Thus the adapter
    # layer must count the bars of a timestamp before it rebalances.
    assert [bar.code for bar in btc_first.bars_seen[:4]] == ["BTC", "ETH", "BTC", "ETH"]
    assert [bar.code for bar in eth_first.bars_seen[:4]] == ["ETH", "BTC", "ETH", "BTC"]


def test_leverage_is_set_explicitly() -> None:
    result = run_scenario({})
    assert result.leverage == D("2")

    # If the leverage is not given, the engine uses 10 for a margin account.
    engine = BacktestEngine(BacktestEngineConfig(bypass_logging=True, run_analysis=False))
    engine.add_venue(
        venue=VENUE,
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        starting_balances=[Money.from_str("100000 USDT")],
        base_currency=USDT,
        # Version 2.0.0rc11 refuses a venue that has no fee model.
        fee_model=MakerTakerFeeModel(D("0"), D("0")),
    )
    engine.add_instrument(perpetual("BTC", 2, 3))
    engine.run()
    assert engine.cache.account_for_venue(VENUE).default_leverage == D("10")
    engine.dispose()


def test_engine_does_not_stop_when_equity_is_negative() -> None:
    result = run_scenario(
        {(at(7, 30), "BTC"): D("1.000"), (at(8, 30), "BTC"): D("1.000")},
        rules=ExecutionRules(starting_balance=D("1000")),
        btc_closes=[40000, 40100, 40200, 39000, 38000, 37000, 37500, 37000],
        eth_closes=ETH_CLOSES[:8],
    )

    # 07:30  buy 1.0 at 40100, fee 24.06. Balance 975.94.
    # 08:15  close 38000. Equity 975.94 - 2100 = -1124.06, which is less than zero.
    # 08:30  the engine still fills a new order: buy 1.0 at 37000, fee 22.20. Balance 953.74.
    assert [(f.price, f.fee) for f in result.fills] == [
        (D("40100.00"), D("24.06")),
        (D("37000.00"), D("22.20")),
    ]
    # End   close 37000. Equity 953.74 + 1.0 * (37000 - 40100) + 1.0 * (37000 - 37000).
    assert result.final_equity == D("-2146.26")


def test_instrument_definitions_for_the_pool() -> None:
    for code in POOL:
        instrument = perpetual(code, 2, 3)
        assert str(instrument.id) == f"{code}USDT-PERP.BINANCE"
        assert str(instrument.settlement_currency) == "USDT"


def test_tearsheet_is_written(tmp_path: object) -> None:
    path = tmp_path / "tearsheet.html"
    run_scenario(SCRIPT, FUNDING, tearsheet_path=str(path))

    assert path.stat().st_size > 10_000
    assert "<html" in path.read_text(encoding="utf-8").lower()
