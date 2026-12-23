"""Run one backtest of a contestant strategy on one segment of a challenge."""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Iterator
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from nautilus_trader.persistence import ParquetDataCatalog
from nautilus_trader.trading import StrategyConfig

from arena.challenge import NANOS_PER_DAY
from arena.challenge import Challenge
from arena.config import Paths
from arena.data.convert import part_root
from arena.engine.nautilus_ext.bridge import WeightBridge
from arena.engine.nautilus_ext.export import BacktestOutput
from arena.engine.nautilus_ext.export import build_tables
from arena.engine.nautilus_ext.export import write_tearsheet
from arena.engine.nautilus_ext.instruments import USDT
from arena.engine.nautilus_ext.instruments import VENUE
from arena.engine.nautilus_ext.instruments import perpetual
from arena.engine.nautilus_ext.venue import ExecutionRules
from arena.engine.nautilus_ext.venue import make_engine
from arena.engine.template import NANOS_PER_MINUTE
from arena.engine.template import Market
from arena.engine.template import MarketData
from arena.engine.template import StrategyError
from arena.engine.template import load_strategy

# The market data of a challenge, kept in memory between the runs of one process.
_DATA_CACHE: dict[tuple[str, bool], MarketData] = {}


@contextlib.contextmanager
def working_directory(directory: Path) -> Iterator[None]:
    """Set the work directory for the strategy code. Thus it can load files from its room."""
    previous = Path.cwd()
    os.chdir(directory)
    try:
        yield
    finally:
        os.chdir(previous)


def load_market_data(challenge: Challenge, paths: Paths, with_sealed: bool = False) -> MarketData:
    """Load the tables of a challenge. Only the final evaluation sets ``with_sealed``."""
    key = (challenge.id, with_sealed)
    if key not in _DATA_CACHE:
        parts = ("dev", "sealed") if with_sealed else ("dev",)
        directories = [part_root(paths, challenge, part) / "tables" for part in parts]
        _DATA_CACHE[key] = MarketData.load(directories, challenge.symbols)
    return _DATA_CACHE[key]


def benchmark_returns(data: MarketData, start_ns: int, end_ns: int) -> np.ndarray:
    """Return the daily returns of the benchmark for a segment.

    The benchmark is the mean of the daily returns of all the instruments, with equal weights.
    """
    daily = data.bars("1d")
    first = int(np.searchsorted(daily.ts_ns, start_ns))
    last = int(np.searchsorted(daily.ts_ns, end_ns))
    if daily.ts_ns[first] != start_ns or daily.ts_ns[last] != end_ns:
        raise ValueError("The daily table does not contain the limits of the segment.")
    close = daily.values["close"][first : last + 1]
    return (close[1:] / close[:-1] - 1.0).mean(axis=1)


def run_engine(
    *,
    challenge: Challenge,
    strategy_path: Path,
    data: MarketData,
    bars: Sequence[object],
    funding: Sequence[object],
    period: str,
    start_ns: int,
    end_ns: int,
    cost_multiplier: int = 1,
    tearsheet_path: Path | None = None,
) -> BacktestOutput:
    """Run one backtest with data that is in memory.

    ``bars`` must contain the base bars that close from ``start_ns`` to ``end_ns``.
    ``funding`` must contain the settlements after ``start_ns`` up to ``end_ns``.
    The run starts without a position.
    """
    started = time.perf_counter()
    strategy_path = Path(strategy_path).resolve()
    rules = challenge.rules
    instruments = {
        code: perpetual(code, spec.price_precision, spec.size_precision)
        for code, spec in challenge.instruments.items()
    }
    engine = make_engine(
        ExecutionRules(
            starting_balance=rules.starting_balance,
            cost_rate=rules.cost_rate * cost_multiplier,
            leverage_limit=Decimal(str(rules.max_leverage)),
        ),
        list(instruments.values()),
        run_analysis=tearsheet_path is not None,
    )
    try:
        engine.add_data([*bars, *funding])
        with working_directory(strategy_path.parent):
            loaded = load_strategy(strategy_path, challenge)
            market = Market(data, loaded.interval, loaded.lookback_bars, rules.max_lookback_days)
            bridge = WeightBridge(
                StrategyConfig(),
                contestant=loaded,
                market=market,
                data=data,
                instruments=instruments,
                specs=challenge.instruments,
                rules=rules,
                start_ns=start_ns,
                end_ns=end_ns,
                bar_minutes=challenge.bar_minutes,
            )
            engine.add_strategy(bridge)
            engine.run()
        if bridge.error is not None:
            error, trace = bridge.error
            if isinstance(error, StrategyError):
                raise error
            raise StrategyError(f"The strategy code failed: {type(error).__name__}: {error}\n{trace}")

        final_equity = engine.portfolio.equity(VENUE)[USDT].as_double()
        # The bridge follows the positions from the fills. Compare them with those of the engine.
        held = dict.fromkeys(challenge.symbols, 0.0)
        for position in engine.cache.positions_open():
            held[str(position.instrument_id).split("USDT")[0]] = float(position.signed_qty)
        if not np.allclose(bridge.quantities, [held[code] for code in challenge.symbols], atol=1e-9):
            raise RuntimeError("The positions of the bridge and of the engine are not the same.")

        base = data.bars(f"{challenge.bar_minutes}m")
        row0 = int(np.searchsorted(base.ts_ns, start_ns))
        equity, positions, fills = build_tables(
            bridge,
            challenge.symbols,
            base.values["close"],
            row0,
            challenge.bar_minutes * NANOS_PER_MINUTE,
            start_ns,
            end_ns,
            final_equity,
        )
        if tearsheet_path is not None:
            write_tearsheet(engine, tearsheet_path, f"{challenge.id} {period}")
    finally:
        engine.dispose()

    stats = {
        "rebalances": bridge.rebalances,
        "invalid_weights": bridge.invalid_weights,
        "limited_rebalances": bridge.limited_rebalances,
        "skipped_gap_orders": bridge.skipped_gap,
        "skipped_small_orders": bridge.skipped_small,
        "rejected_orders": len(bridge.rejected),
        "rejected_reasons": sorted(set(bridge.rejected))[:5],
        "fees": bridge.fees,
        "funding_cost": bridge.funding_cost,
        "busted": bridge.busted_at is not None,
        "busted_at": None if bridge.busted_at is None else pd.Timestamp(bridge.busted_at, tz="UTC").isoformat(),
        "cost_multiplier": cost_multiplier,
        "days": (end_ns - start_ns) // NANOS_PER_DAY,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    return BacktestOutput(
        challenge_id=challenge.id,
        period=period,
        start_ns=start_ns,
        end_ns=end_ns,
        interval=loaded.interval,
        lookback_bars=loaded.lookback_bars,
        equity=equity,
        positions=positions,
        fills=fills,
        stats=stats,
    )


def run_backtest(
    challenge: Challenge,
    paths: Paths,
    strategy_path: Path,
    period: str,
    *,
    allow_sealed: bool = False,
    cost_multiplier: int = 1,
    tearsheet_path: Path | None = None,
) -> BacktestOutput:
    """Run one backtest on a segment: "train", "valid", or "test".

    The "test" segment uses the out-of-sample data. Only the final evaluation can use it.
    """
    if period == "test" and not allow_sealed:
        raise PermissionError("Only the final evaluation can use the out-of-sample data.")
    segment = challenge.period(period)
    start_ns, end_ns = segment.start_ns, segment.end_ns
    with_sealed = period == "test"

    bars: list[object] = []
    funding: list[object] = []
    for part in ("dev", "sealed") if with_sealed else ("dev",):
        catalog = ParquetDataCatalog(str(part_root(paths, challenge, part) / "catalog"))
        bars.extend(catalog.query_bars(start=start_ns, end=end_ns))
        funding.extend(catalog.query_funding_rate_updates(start=start_ns + 1, end=end_ns))

    return run_engine(
        challenge=challenge,
        strategy_path=strategy_path,
        data=load_market_data(challenge, paths, with_sealed),
        bars=bars,
        funding=funding,
        period=period,
        start_ns=start_ns,
        end_ns=end_ns,
        cost_multiplier=cost_multiplier,
        tearsheet_path=tearsheet_path,
    )
