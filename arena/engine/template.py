"""The strategy template and the ``market`` object.

A contestant model writes a class ``Strategy`` in ``strategy.py``. The class does not use
NautilusTrader. It gets the market data only through the ``market`` object.
"""

from __future__ import annotations

import contextlib
import math
import os
import sys
import types
import uuid
from collections.abc import Callable
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from arena.challenge import INTERVAL_MINUTES
from arena.challenge import Challenge

NANOS_PER_MINUTE = 60 * 1_000_000_000
# Each run of a strategy file gets a module name with this prefix.
STRATEGY_MODULE_PREFIX = "arena_strategy_"

# The fields that ``market.history`` can return.
FIELDS = ("open", "high", "low", "close", "volume", "quote_volume", "trades", "taker_buy_volume")


class StrategyError(Exception):
    """The strategy file does not obey the template, or the strategy code failed."""


class StrategyTimeout(StrategyError):
    """The backtest of a strategy took more time than the limit."""


@dataclass(frozen=True)
class BarArrays:
    """The bars of one interval for all instruments, as arrays."""

    ts_ns: np.ndarray  # the close times, in increasing sequence
    index: pd.DatetimeIndex  # the same times as UTC timestamps
    values: dict[str, np.ndarray]  # field -> array [bars, instruments]
    is_gap: np.ndarray  # array [bars, instruments] of bool


def _to_ns(column: pd.Series) -> np.ndarray:
    return column.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy(dtype="datetime64[ns]").astype("int64")


class MarketData:
    """All the market data of one run, in memory.

    The data comes from the plain Parquet tables. Each table has one row for each
    instrument at each time, in the sequence of the instruments of the challenge.
    """

    def __init__(
        self,
        symbols: list[str],
        bars: dict[str, pd.DataFrame],
        funding: pd.DataFrame,
        readers: dict[str, Callable[[], pd.DataFrame]] | None = None,
    ) -> None:
        self.symbols = list(symbols)
        self._frames = dict(bars)
        self._readers = dict(readers or {})
        self._arrays: dict[str, BarArrays] = {}

        # Funding: one row for each settlement time. NaN means "no settlement for this instrument".
        column = {code: index for index, code in enumerate(self.symbols)}
        times = _to_ns(funding["ts"]) if len(funding) else np.array([], dtype="int64")
        self.funding_ts_ns = np.unique(times)
        self.funding_rates = np.full((len(self.funding_ts_ns), len(self.symbols)), np.nan)
        rows = np.searchsorted(self.funding_ts_ns, times)
        columns = funding["symbol"].map(column).to_numpy() if len(funding) else np.array([], dtype="int64")
        self.funding_rates[rows, columns] = funding["rate"].to_numpy() if len(funding) else []
        self.funding_index = pd.to_datetime(self.funding_ts_ns, utc=True)

    @classmethod
    def load(cls, table_dirs: list[Path], symbols: list[str]) -> MarketData:
        """Load the tables from one or more directories and join them in time sequence."""

        def read(name: str) -> pd.DataFrame:
            frames = [pd.read_parquet(directory / f"{name}.parquet") for directory in table_dirs]
            return pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]

        available = [
            label for label in INTERVAL_MINUTES if all((d / f"bars_{label}.parquet").is_file() for d in table_dirs)
        ]
        # The bar tables are large. Read each one only when a strategy uses it.
        readers = {label: (lambda label=label: read(f"bars_{label}")) for label in available}
        return cls(symbols, {}, read("funding"), readers)

    def bars(self, interval: str) -> BarArrays:
        """Return the bars of an interval, for example "15m" or "1d"."""
        if interval in self._arrays:
            return self._arrays[interval]
        if interval not in self._frames:
            if interval not in self._readers:
                raise StrategyError(f"Unknown interval {interval!r}. Use one of: {', '.join(INTERVAL_MINUTES)}.")
            self._frames[interval] = self._readers[interval]()
        frame = self._frames.pop(interval)

        count = len(self.symbols)
        if len(frame) % count != 0:
            raise ValueError(f"The {interval} table does not have one row for each instrument at each time.")
        shape = (len(frame) // count, count)
        names = frame["symbol"].to_numpy().reshape(shape)
        if not (names == np.array(self.symbols, dtype=object)).all():
            raise ValueError(f"The {interval} table is not in the sequence of the instruments.")
        ts_ns = _to_ns(frame["ts"]).reshape(shape)
        if not (ts_ns == ts_ns[:, :1]).all() or not np.all(np.diff(ts_ns[:, 0]) > 0):
            raise ValueError(f"The times of the {interval} table are not correct.")

        arrays = BarArrays(
            ts_ns=ts_ns[:, 0].copy(),
            index=pd.to_datetime(ts_ns[:, 0], utc=True),
            values={name: frame[name].to_numpy(dtype="float64").reshape(shape) for name in FIELDS},
            is_gap=frame["is_gap"].to_numpy(dtype=bool).reshape(shape),
        )
        self._arrays[interval] = arrays
        return arrays


def make_market(
    data: MarketData,
    default_interval: str,
    default_bars: int,
    max_lookback_days: int,
) -> tuple[object, Callable[[int, dict[str, float], float], None]]:
    """Make the ``market`` object of one run, and the function that sets its decision time.

    The object has no attribute that refers to the market data. The data is only in the
    closures of its methods. Thus a strategy cannot get the full arrays by accident.
    ``arena check`` reports code that reads the internals of an object.
    """
    symbols = tuple(data.symbols)
    state: dict[str, object] = {
        "now_ns": 0,
        "ts": pd.Timestamp(0, tz="UTC"),
        "positions": dict.fromkeys(symbols, 0.0),
        "equity": 0.0,
    }

    class Market:
        """The view of the market that a strategy gets at one decision time.

        All the data that this object returns is from bars that closed at ``ts`` or before it.
        """

        __slots__ = ()

        @property
        def symbols(self) -> list[str]:
            """The instrument codes, for example ["BTC", "ETH", ...]. Each read gives a new list."""
            return list(symbols)

        @property
        def ts(self) -> pd.Timestamp:
            """The decision time (UTC). It is the close time of the newest bar."""
            return state["ts"]

        @property
        def positions(self) -> dict[str, float]:
            """The current weight of each instrument: position value / equity."""
            return dict(state["positions"])

        @property
        def equity(self) -> float:
            """The current equity in USDT."""
            return state["equity"]

        def history(self, field: str = "close", interval: str | None = None, bars: int | None = None) -> pd.DataFrame:
            """Return the last ``bars`` bars of a field as a table.

            The index is the close time of each bar. The columns are the instrument codes.
            The last row is the newest bar that closed at ``ts`` or before it.
            If ``interval`` or ``bars`` is not given, the values that the strategy declares apply.
            """
            if field not in FIELDS:
                raise StrategyError(f"Unknown field {field!r}. Use one of: {', '.join(FIELDS)}.")
            interval = interval or default_interval
            if interval not in INTERVAL_MINUTES:
                raise StrategyError(f"Unknown interval {interval!r}. Use one of: {', '.join(INTERVAL_MINUTES)}.")
            bars = default_bars if bars is None else int(bars)
            if bars <= 0:
                raise StrategyError("bars must be a positive number.")
            if bars * INTERVAL_MINUTES[interval] > max_lookback_days * 1440:
                raise StrategyError(
                    f"{bars} bars of {interval} is more than the limit of {max_lookback_days} days of history.",
                )
            arrays = data.bars(interval)
            stop = int(np.searchsorted(arrays.ts_ns, state["now_ns"], side="right"))
            start = max(0, stop - bars)
            # The copy makes sure that a strategy cannot change the arrays of the platform.
            return pd.DataFrame(
                arrays.values[field][start:stop].copy(),
                index=arrays.index[start:stop],
                columns=list(symbols),
            )

        def funding(self, bars: int = 1) -> pd.DataFrame:
            """Return the last ``bars`` funding settlements at ``ts`` or before it.

            The index is the settlement time. The columns are the instrument codes.
            A value is NaN if the instrument had no settlement at that time.
            """
            bars = int(bars)
            if bars <= 0:
                raise StrategyError("bars must be a positive number.")
            if bars > max_lookback_days * 24:
                raise StrategyError(f"{bars} settlements is more than the limit of history.")
            stop = int(np.searchsorted(data.funding_ts_ns, state["now_ns"], side="right"))
            start = max(0, stop - bars)
            return pd.DataFrame(
                data.funding_rates[start:stop].copy(),
                index=data.funding_index[start:stop],
                columns=list(symbols),
            )

    def set_state(now_ns: int, positions: dict[str, float], equity: float) -> None:
        state["now_ns"] = now_ns
        state["ts"] = pd.Timestamp(now_ns, tz="UTC")
        state["positions"] = positions
        state["equity"] = equity

    return Market(), set_state


def _is_inside(path: str | None, directory: Path) -> bool:
    if not path:
        return False
    try:
        return Path(path).resolve().is_relative_to(directory)
    except (OSError, ValueError):
        return False


def purge_strategy_modules(directory: Path) -> None:
    """Remove the modules of a strategy directory from the module cache.

    Without this step, a helper module of one run stays in memory for the subsequent run,
    and the helper module of one room can replace that of a different room.
    """
    directory = Path(directory).resolve()
    # The environment can be in the strategy directory, for example a strategy file in the
    # repository root. The modules of the environment and of the platform must stay.
    libraries = [Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()]

    def is_strategy_file(path: str | None) -> bool:
        if not _is_inside(path, directory):
            return False
        resolved = Path(path).resolve()
        return "site-packages" not in resolved.parts and not any(resolved.is_relative_to(root) for root in libraries)

    for name, module in list(sys.modules.items()):
        if name == "__main__" or name == "arena" or name.startswith("arena."):
            continue
        spec = getattr(module, "__spec__", None)
        locations = list(getattr(spec, "submodule_search_locations", None) or [])
        if (
            name.startswith(STRATEGY_MODULE_PREFIX)
            or is_strategy_file(getattr(module, "__file__", None))
            or any(is_strategy_file(location) for location in locations)
        ):
            del sys.modules[name]


@contextlib.contextmanager
def strategy_environment(directory: Path) -> Iterator[None]:
    """Prepare the process for the code of one strategy directory, and clean it afterward.

    The work directory is the strategy directory, thus the code can load files from its room.
    The directory is on the import path only during the run.
    """
    directory = Path(directory).resolve()
    previous = Path.cwd()
    purge_strategy_modules(directory)
    sys.path.insert(0, str(directory))
    os.chdir(directory)
    try:
        yield
    finally:
        os.chdir(previous)
        with contextlib.suppress(ValueError):
            sys.path.remove(str(directory))
        purge_strategy_modules(directory)


@dataclass
class LoadedStrategy:
    """A strategy instance and the values that it declares."""

    instance: object
    interval: str
    interval_minutes: int
    lookback_bars: int
    path: Path


def load_strategy(path: Path, challenge: Challenge, source: bytes | None = None) -> LoadedStrategy:
    """Run the code of ``strategy.py``, make a new ``Strategy`` instance, and examine its declarations.

    Each call runs the code again. Thus each backtest run starts with a clean state.
    If ``source`` is given, the function runs that text and does not read the file. A command
    reads the file one time and uses the same text for all its runs and for the snapshot.
    Call this function in ``strategy_environment`` if the strategy has helper modules.
    """
    path = Path(path).resolve()
    if source is None:
        if not path.is_file():
            raise StrategyError(f"The strategy file {path} does not exist.")
        source = path.read_bytes()
    name = f"{STRATEGY_MODULE_PREFIX}{uuid.uuid4().hex}"
    module = types.ModuleType(name)
    module.__file__ = str(path)
    # Some libraries, for example dataclasses and pickle, look for the module in this table.
    sys.modules[name] = module
    try:
        exec(compile(source, str(path), "exec"), module.__dict__)  # noqa: S102
    except Exception as error:
        sys.modules.pop(name, None)
        raise StrategyError(f"The import of {path.name} failed: {type(error).__name__}: {error}") from error

    cls = getattr(module, "Strategy", None)
    if cls is None:
        raise StrategyError(f"{path.name} must define a class with the name Strategy.")
    try:
        instance = cls()
    except Exception as error:
        raise StrategyError(f"Strategy() failed: {type(error).__name__}: {error}") from error
    if not callable(getattr(instance, "on_rebalance", None)):
        raise StrategyError("The Strategy class must have the method on_rebalance(self, ts, market).")

    interval = getattr(instance, "rebalance_interval", None)
    permitted = [label for label, minutes in INTERVAL_MINUTES.items() if minutes >= challenge.bar_minutes]
    if interval not in permitted:
        raise StrategyError(f"rebalance_interval must be one of: {', '.join(permitted)}. It is {interval!r}.")
    minutes = INTERVAL_MINUTES[interval]

    lookback = getattr(instance, "lookback_bars", None)
    if isinstance(lookback, bool) or not isinstance(lookback, int) or lookback <= 0:
        raise StrategyError(f"lookback_bars must be a positive whole number. It is {lookback!r}.")
    limit = challenge.rules.max_lookback_days * 1440 // minutes
    if lookback > limit:
        raise StrategyError(
            f"lookback_bars is {lookback}, but {challenge.rules.max_lookback_days} days of {interval} bars "
            f"is {limit} bars.",
        )
    return LoadedStrategy(instance, interval, minutes, lookback, path)


def clean_weights(
    raw: object,
    symbols: list[str],
    max_weight: float,
    max_leverage: float,
) -> tuple[np.ndarray, int, int]:
    """Convert the result of ``on_rebalance`` into an array of permitted weights.

    Return (weights, number of values that were not numbers, 1 if a limit applied else 0).
    An instrument that the result does not contain gets the weight 0.
    """
    if not isinstance(raw, dict):
        raise StrategyError(f"on_rebalance must return a dict or None. It returned {type(raw).__name__}.")
    unknown = [key for key in raw if key not in symbols]
    if unknown:
        raise StrategyError(f"on_rebalance returned unknown instruments: {unknown[:5]}")

    weights = np.zeros(len(symbols))
    invalid = 0
    for index, code in enumerate(symbols):
        value = raw.get(code, 0.0)
        try:
            # True and False are not weights, although Python can convert them to numbers.
            number = math.nan if isinstance(value, (bool, np.bool_)) else float(value)
        except (TypeError, ValueError):
            number = math.nan
        if math.isfinite(number):
            weights[index] = number
        else:
            invalid += 1

    clipped = np.clip(weights, -max_weight, max_weight)
    gross = float(np.abs(clipped).sum())
    # Float arithmetic gives 2.0000000000000004 for 20 weights of 0.1. That is not more than 2.0.
    if gross > max_leverage * (1.0 + 1e-9):
        clipped = clipped * (max_leverage / gross)
    limited = int(not np.allclose(clipped, weights, rtol=0.0, atol=1e-12))
    return clipped, invalid, limited
