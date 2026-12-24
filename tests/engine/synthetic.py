"""Synthetic data for the tests of the bridge: two instruments and two days of 15-minute bars.

The prices are simple functions of the time. Thus a person can calculate each expected value.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from nautilus_trader.model import Bar
from nautilus_trader.model import Price
from nautilus_trader.model import Quantity

from arena.challenge import NANOS_PER_DAY
from arena.challenge import Challenge
from arena.challenge import InstrumentSpec
from arena.challenge import Period
from arena.challenge import Rules
from arena.challenge import day_ns
from arena.data.convert import aggregate
from arena.engine.nautilus_ext.export import BacktestOutput
from arena.engine.nautilus_ext.instruments import bar_type
from arena.engine.nautilus_ext.instruments import perpetual
from arena.engine.nautilus_ext.venue import funding_update
from arena.engine.runner import run_engine
from arena.engine.template import MarketData

HOUR = 3600 * 1_000_000_000
STEP = 15 * 60 * 1_000_000_000
# The segment is 2024-01-01 and 2024-01-02. The data starts one day before it.
START = day_ns(date(2024, 1, 1))
END = START + 2 * NANOS_PER_DAY
FIRST_CLOSE = START - NANOS_PER_DAY + STEP
SYMBOLS = ["BTC", "ETH"]

Price_fn = Callable[[int], float]


def make_challenge(
    max_weight: float = 0.25,
    max_leverage: float = 2.0,
    starting_balance: str = "100000",
) -> Challenge:
    """Make a challenge with two instruments. The cost rate is 6 bps for each side."""
    return Challenge(
        id="synthetic",
        title="synthetic",
        kind="cta",
        task="A task for tests.",
        source="synthetic",
        bar_minutes=15,
        data_start=date(2023, 6, 1),
        train=Period(date(2024, 1, 1), date(2024, 1, 2)),
        valid=Period(date(2024, 1, 3), date(2024, 1, 3)),
        test=Period(date(2024, 1, 4), date(2024, 1, 4)),
        rules=Rules(Decimal(starting_balance), Decimal("0.0006"), max_weight, max_leverage, 200),
        budget_minutes=60,
        runs_per_model=2,
        evaluate_backtest_minutes=20,
        date_literal_threshold=date(2024, 1, 4),
        instruments={
            "BTC": InstrumentSpec("BTC", 2, 3, Decimal("50")),
            "ETH": InstrumentSpec("ETH", 2, 3, Decimal("20")),
        },
        fingerprint_dev="",
        fingerprint_sealed="",
    )


def _table(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert a frame with ``ts_ns`` into the format of the plain tables."""
    table = frame.drop(columns="ts_ns")
    table.insert(0, "ts", pd.to_datetime(frame["ts_ns"], utc=True))
    return table


def make_data(
    btc: Price_fn,
    eth: Price_fn,
    funding: list[tuple[str, str, int, int]] | None = None,
    gaps: set[tuple[int, str]] | None = None,
) -> tuple[MarketData, list[Bar], list[object]]:
    """Make the market data, the engine bars, and the engine funding data.

    ``btc`` and ``eth`` give the close price for a close time in nanoseconds.
    ``funding`` is a list of (code, rate, settlement time, interval in hours).
    ``gaps`` is a set of (close time, code) for bars without a trade.
    """
    times = np.arange(FIRST_CLOSE, END + STEP, STEP, dtype=np.int64)
    rows = []
    for code, price in (("BTC", btc), ("ETH", eth)):
        previous = price(int(times[0]))
        for ts in times.tolist():
            close = price(ts)
            rows.append(
                {
                    "ts_ns": ts,
                    "symbol": code,
                    "open": previous,
                    "high": max(previous, close),
                    "low": min(previous, close),
                    "close": close,
                    "volume": 100.0,
                    "quote_volume": 100.0 * close,
                    "trades": 10,
                    "taker_buy_volume": 50.0,
                    "is_gap": (ts, code) in (gaps or set()),
                },
            )
            previous = close
    base = pd.DataFrame(rows)
    order = {"BTC": 0, "ETH": 1}

    def by_time(frame: pd.DataFrame) -> pd.DataFrame:
        keys = frame.assign(_order=frame["symbol"].map(order))
        return keys.sort_values(["ts_ns", "_order"], ignore_index=True).drop(columns="_order")

    tables = {
        label: _table(by_time(aggregate(base, minutes, 15)))
        for label, minutes in (("15m", 15), ("30m", 30), ("1h", 60), ("4h", 240), ("1d", 1440))
    }
    funding = funding or []
    funding_table = pd.DataFrame(
        {
            "ts": pd.to_datetime(np.array([ts for _, _, ts, _ in funding], dtype="int64"), utc=True),
            "symbol": [code for code, _, _, _ in funding],
            "rate": [float(rate) for _, rate, _, _ in funding],
            "interval_hours": [hours for _, _, _, hours in funding],
        },
    )
    data = MarketData(SYMBOLS, tables, funding_table)

    instruments = {code: perpetual(code, 2, 3) for code in SYMBOLS}
    bars = []
    segment = base[(base["ts_ns"] >= START) & (base["ts_ns"] <= END)]
    for row in by_time(segment).itertuples():
        kind = bar_type(instruments[row.symbol].id)
        bars.append(
            Bar(
                kind,
                Price(row.open, 2),
                Price(row.high, 2),
                Price(row.low, 2),
                Price(row.close, 2),
                Quantity(row.volume, 3),
                row.ts_ns,
                row.ts_ns,
            ),
        )
    updates = [funding_update(instruments[code].id, Decimal(rate), ts, hours) for code, rate, ts, hours in funding]
    return data, bars, updates


def run(
    tmp_path: Path,
    strategy_code: str,
    btc: Price_fn,
    eth: Price_fn = lambda _ts: 2000.0,
    *,
    funding: list[tuple[str, str, int, int]] | None = None,
    gaps: set[tuple[int, str]] | None = None,
    challenge: Challenge | None = None,
    time_limit_seconds: float | None = None,
) -> BacktestOutput:
    """Write a strategy file and run it on the synthetic segment."""
    path = tmp_path / "strategy.py"
    path.write_text(strategy_code, encoding="utf-8")
    data, bars, updates = make_data(btc, eth, funding, gaps)
    return run_engine(
        challenge=challenge or make_challenge(),
        strategy_path=path,
        data=data,
        bars=bars,
        funding=updates,
        period="train",
        start_ns=START,
        end_ns=END,
        time_limit_seconds=time_limit_seconds,
    )
