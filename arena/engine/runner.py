"""Run one backtest of a contestant strategy on one segment of a challenge."""

from __future__ import annotations

import contextlib
import signal
import threading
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
from arena.engine.template import MarketData
from arena.engine.template import StrategyError
from arena.engine.template import StrategyTimeout
from arena.engine.template import load_strategy
from arena.engine.template import make_market
from arena.engine.template import strategy_environment

# The market data of a challenge, kept in memory between the runs of one process.
_DATA_CACHE: dict[tuple[str, bool, Path, Path], MarketData] = {}


@contextlib.contextmanager
def time_limit(seconds: float | None) -> Iterator[None]:
    """Stop the strategy code with an error after a number of seconds.

    The limit uses a timer signal. Thus it also stops code that does not return, for
    example an endless loop. The signal is available only in the main thread. In another
    thread, the bridge still examines the time at each bar.
    """
    usable = bool(seconds) and threading.current_thread() is threading.main_thread() and hasattr(signal, "setitimer")
    if not usable:
        yield
        return

    def stop(_number: int, _frame: object) -> None:
        raise StrategyTimeout(f"The backtest took more than {seconds / 60:g} minutes. That is the time limit.")

    previous = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def load_market_data(challenge: Challenge, paths: Paths, with_sealed: bool = False) -> MarketData:
    """Load the tables of a challenge. Only the final evaluation sets ``with_sealed``."""
    key = (challenge.id, with_sealed, paths.data_root, paths.sealed_root)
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
    if last >= len(daily.ts_ns) or daily.ts_ns[first] != start_ns or daily.ts_ns[last] != end_ns:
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
    strategy_source: bytes | None = None,
    time_limit_seconds: float | None = None,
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
        deadline = time.monotonic() + time_limit_seconds if time_limit_seconds else None
        with strategy_environment(strategy_path.parent), time_limit(time_limit_seconds):
            loaded = load_strategy(strategy_path, challenge, strategy_source)
            market, set_market_state = make_market(
                data,
                loaded.interval,
                loaded.lookback_bars,
                rules.max_lookback_days,
            )
            bridge = WeightBridge(
                StrategyConfig(),
                contestant=loaded,
                market=market,
                set_market_state=set_market_state,
                data=data,
                instruments=instruments,
                specs=challenge.instruments,
                rules=rules,
                start_ns=start_ns,
                end_ns=end_ns,
                bar_minutes=challenge.bar_minutes,
                deadline=deadline,
            )
            engine.add_strategy(bridge)
            engine.run()
        if bridge.error is not None:
            error, trace = bridge.error
            if isinstance(error, StrategyError):
                raise error
            raise StrategyError(f"The strategy code failed: {type(error).__name__}: {error}\n{trace}")

        final_equity = engine.portfolio.equity(VENUE)[USDT].as_double()
        bridge.finish(final_equity)
        # The bridge follows the positions from the fills. Compare them with those of the engine.
        held = dict.fromkeys(challenge.symbols, 0.0)
        entry = dict.fromkeys(challenge.symbols, 0.0)
        codes = {str(instrument.id): code for code, instrument in instruments.items()}
        for position in engine.cache.positions_open():
            code = codes[str(position.instrument_id)]
            held[code] = float(position.signed_qty)
            entry[code] = float(position.avg_px_open)
        if not np.allclose(bridge.quantities, [held[code] for code in challenge.symbols], atol=1e-9):
            raise RuntimeError("The positions of the bridge and of the engine are not the same.")

        base = data.bars(f"{challenge.bar_minutes}m")
        row0 = int(np.searchsorted(base.ts_ns, start_ns))
        last_close = base.values["close"][int(np.searchsorted(base.ts_ns, end_ns))]
        unrealized = sum(
            held[code] * (float(last_close[index]) - entry[code]) for index, code in enumerate(challenge.symbols)
        )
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
        tearsheet_error = None
        if tearsheet_path is not None:
            try:
                write_tearsheet(engine, tearsheet_path, f"{challenge.id} {period}")
            except Exception as error:  # noqa: BLE001  The report is optional. The results are not.
                tearsheet_error = f"{type(error).__name__}: {error}"
    finally:
        engine.dispose()

    fee_costs = np.zeros(len(challenge.symbols))
    for _, index, _, _, fee in bridge.fills:
        fee_costs[index] += fee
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
        # Profit from price changes for each side, without fees and funding.
        "long_profit": bridge.long_profit,
        "short_profit": bridge.short_profit,
        # The profit of each instrument: from price changes, less its fees and its funding cost.
        "instrument_profit": {
            code: {
                "price_profit": float(bridge.price_profit[index]),
                "fees": float(fee_costs[index]),
                "funding_cost": float(bridge.funding_costs[index]),
                "net_profit": float(bridge.price_profit[index] - fee_costs[index] - bridge.funding_costs[index]),
            }
            for index, code in enumerate(challenge.symbols)
        },
        # Profit of the positions that are open at the end, at the last close.
        "unrealized_pnl_end": 0.0 if bridge.busted_at is not None else unrealized,
        # Averages over the base bars of the segment, up to the bar where the run stopped.
        "exposure_bars": bridge.exposure_bars,
        "net_exposure": bridge.net_exposure_sum / bridge.exposure_bars if bridge.exposure_bars else 0.0,
        "gross_exposure": bridge.gross_exposure_sum / bridge.exposure_bars if bridge.exposure_bars else 0.0,
        "time_in_market": bridge.active_bars / bridge.exposure_bars if bridge.exposure_bars else 0.0,
        "busted": bridge.busted_at is not None,
        "busted_at": None if bridge.busted_at is None else pd.Timestamp(bridge.busted_at, tz="UTC").isoformat(),
        "cost_multiplier": cost_multiplier,
        "tearsheet_error": tearsheet_error,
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
    strategy_source: bytes | None = None,
    time_limit_seconds: float | None = None,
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
        strategy_source=strategy_source,
        time_limit_seconds=time_limit_seconds,
    )
