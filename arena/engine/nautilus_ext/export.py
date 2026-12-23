"""Export the results of a backtest run as three tables: equity, positions, and fills.

All the audit functions read only these three tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

import numpy as np
import pandas as pd

from arena.challenge import NANOS_PER_DAY
from arena.engine.nautilus_ext.bridge import WeightBridge


@dataclass
class BacktestOutput:
    """The results of one backtest run on one segment."""

    challenge_id: str
    period: str
    start_ns: int
    end_ns: int
    interval: str
    lookback_bars: int
    # Daily marks at 00:00 UTC: one row for the start and one row for the end of each day.
    equity: pd.DataFrame  # ts, equity
    # The positions at each daily mark, before the rebalance of that moment.
    positions: pd.DataFrame  # ts, symbol, quantity, price, value, weight
    fills: pd.DataFrame  # ts, symbol, side, quantity, price, value, fee
    stats: dict[str, object] = field(default_factory=dict)


def build_tables(
    bridge: WeightBridge,
    symbols: list[str],
    close: np.ndarray,
    row0: int,
    bar_ns: int,
    start_ns: int,
    end_ns: int,
    final_equity: float,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Make the three tables from the records of the bridge.

    ``close`` is the array [bars, instruments] of the base bars. ``row0`` is its row for ``start_ns``.
    """
    day_ts = list(bridge.day_ts)
    day_equity = list(bridge.day_equity)
    day_qty = list(bridge.day_qty)

    if bridge.busted_at is None:
        # The timer does not come at the last instant. Add the mark for the end of the segment.
        day_ts.append(end_ns)
        day_equity.append(final_equity)
        day_qty.append(bridge.quantities)
    # After the equity is zero or less, the run stops and the equity stays at zero.
    day_equity = [max(value, 0.0) for value in day_equity]
    while day_ts[-1] < end_ns:
        day_ts.append(day_ts[-1] + NANOS_PER_DAY)
        day_equity.append(0.0)
        day_qty.append(np.zeros(len(symbols)))

    times = pd.to_datetime(np.array(day_ts, dtype="int64"), utc=True)
    equity = pd.DataFrame({"ts": times, "equity": day_equity})

    rows = row0 + (np.array(day_ts, dtype="int64") - start_ns) // bar_ns
    prices = close[rows]
    quantities = np.vstack(day_qty)
    values = quantities * prices
    equity_column = np.array(day_equity)[:, None]
    weights = np.divide(values, equity_column, out=np.zeros_like(values), where=equity_column > 0)
    count = len(symbols)
    positions = pd.DataFrame(
        {
            "ts": np.repeat(times, count),
            "symbol": np.tile(np.array(symbols, dtype=object), len(day_ts)),
            "quantity": quantities.ravel(),
            "price": prices.ravel(),
            "value": values.ravel(),
            "weight": weights.ravel(),
        },
    )

    if bridge.fills:
        ts, index, signed, price, fee = (np.array(column) for column in zip(*bridge.fills, strict=True))
        fills = pd.DataFrame(
            {
                "ts": pd.to_datetime(ts.astype("int64"), utc=True),
                "symbol": np.array(symbols, dtype=object)[index.astype("int64")],
                "side": np.where(signed > 0, "BUY", "SELL"),
                "quantity": np.abs(signed),
                "price": price,
                "value": np.abs(signed) * price,
                "fee": fee,
            },
        )
    else:
        fills = pd.DataFrame(
            {
                "ts": pd.to_datetime(np.array([], dtype="int64"), utc=True),
                "symbol": np.array([], dtype=object),
                "side": np.array([], dtype=object),
                "quantity": np.array([], dtype="float64"),
                "price": np.array([], dtype="float64"),
                "value": np.array([], dtype="float64"),
                "fee": np.array([], dtype="float64"),
            },
        )
    return equity, positions, fills


def write_output(output: BacktestOutput, directory: Path) -> None:
    """Write the three tables of a run into a directory."""
    directory.mkdir(parents=True, exist_ok=True)
    output.equity.to_parquet(directory / "equity.parquet", index=False)
    output.positions.to_parquet(directory / "positions.parquet", index=False)
    output.fills.to_parquet(directory / "fills.parquet", index=False)


def write_tearsheet(engine: object, path: Path, title: str) -> None:
    """Write the HTML report of NautilusTrader for a completed run."""
    from nautilus_trader.analysis.tearsheet import create_tearsheet

    path.parent.mkdir(parents=True, exist_ok=True)
    create_tearsheet(engine, output_path=str(path), title=title)
