"""The strategy template and the ``market`` object.

A contestant model writes a class ``Strategy`` in ``strategy.py``. The class does not use
NautilusTrader. It gets the market data only through the ``market`` object.
"""

from __future__ import annotations

import importlib.util
import math
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from arena.challenge import INTERVAL_MINUTES
from arena.challenge import Challenge

NANOS_PER_MINUTE = 60 * 1_000_000_000

# The fields that ``market.history`` can return.
FIELDS = ("open", "high", "low", "close", "volume", "quote_volume", "trades", "taker_buy_volume")


class StrategyError(Exception):
    """The strategy file does not obey the template, or the strategy code failed."""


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


class Market:
    """The view of the market that a strategy gets at one decision time.

    All the data that this object returns is from bars that closed at ``ts`` or before it.
    """

    def __init__(
        self,
        data: MarketData,
        default_interval: str,
        default_bars: int,
        max_lookback_days: int,
    ) -> None:
        self._data = data
        self._default_interval = default_interval
        self._default_bars = default_bars
        self._max_lookback_days = max_lookback_days
        self._now_ns = 0
        #: The instrument codes, for example ["BTC", "ETH", ...].
        self.symbols: list[str] = list(data.symbols)
        #: The decision time (UTC). It is the close time of the newest bar.
        self.ts: pd.Timestamp = pd.Timestamp(0, tz="UTC")
        #: The current weight of each instrument: position value / equity.
        self.positions: dict[str, float] = dict.fromkeys(self.symbols, 0.0)
        #: The current equity in USDT.
        self.equity: float = 0.0

    def _set(self, now_ns: int, positions: dict[str, float], equity: float) -> None:
        self._now_ns = now_ns
        self.ts = pd.Timestamp(now_ns, tz="UTC")
        self.positions = positions
        self.equity = equity

    def history(self, field: str = "close", interval: str | None = None, bars: int | None = None) -> pd.DataFrame:
        """Return the last ``bars`` bars of a field as a table.

        The index is the close time of each bar. The columns are the instrument codes.
        The last row is the newest bar that closed at ``ts`` or before it.
        If ``interval`` or ``bars`` is not given, the values that the strategy declares apply.
        """
        if field not in FIELDS:
            raise StrategyError(f"Unknown field {field!r}. Use one of: {', '.join(FIELDS)}.")
        interval = interval or self._default_interval
        if interval not in INTERVAL_MINUTES:
            raise StrategyError(f"Unknown interval {interval!r}. Use one of: {', '.join(INTERVAL_MINUTES)}.")
        bars = self._default_bars if bars is None else int(bars)
        if bars <= 0:
            raise StrategyError("bars must be a positive number.")
        if bars * INTERVAL_MINUTES[interval] > self._max_lookback_days * 1440:
            raise StrategyError(
                f"{bars} bars of {interval} is more than the limit of {self._max_lookback_days} days of history.",
            )
        arrays = self._data.bars(interval)
        stop = int(np.searchsorted(arrays.ts_ns, self._now_ns, side="right"))
        start = max(0, stop - bars)
        # The copy makes sure that a strategy cannot change or read the full arrays.
        return pd.DataFrame(
            arrays.values[field][start:stop].copy(),
            index=arrays.index[start:stop],
            columns=self.symbols,
        )

    def funding(self, bars: int = 1) -> pd.DataFrame:
        """Return the last ``bars`` funding settlements at ``ts`` or before it.

        The index is the settlement time. The columns are the instrument codes.
        A value is NaN if the instrument had no settlement at that time.
        """
        bars = int(bars)
        if bars <= 0:
            raise StrategyError("bars must be a positive number.")
        if bars > self._max_lookback_days * 24:
            raise StrategyError(f"{bars} settlements is more than the limit of history.")
        stop = int(np.searchsorted(self._data.funding_ts_ns, self._now_ns, side="right"))
        start = max(0, stop - bars)
        return pd.DataFrame(
            self._data.funding_rates[start:stop].copy(),
            index=self._data.funding_index[start:stop],
            columns=self.symbols,
        )


@dataclass
class LoadedStrategy:
    """A strategy instance and the values that it declares."""

    instance: object
    interval: str
    interval_minutes: int
    lookback_bars: int
    path: Path


def load_strategy(path: Path, challenge: Challenge) -> LoadedStrategy:
    """Import ``strategy.py``, make a new ``Strategy`` instance, and examine its declarations.

    Each call imports the file again. Thus each backtest run starts with a clean state.
    The caller must set the work directory to the directory of the file before this call.
    """
    path = Path(path).resolve()
    if not path.is_file():
        raise StrategyError(f"The strategy file {path} does not exist.")
    spec = importlib.util.spec_from_file_location(f"arena_strategy_{uuid.uuid4().hex}", path)
    module = importlib.util.module_from_spec(spec)
    directory = str(path.parent)
    if directory not in sys.path:
        sys.path.insert(0, directory)
    try:
        spec.loader.exec_module(module)
    except Exception as error:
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
            number = float(value)
        except (TypeError, ValueError):
            number = math.nan
        if math.isfinite(number):
            weights[index] = number
        else:
            invalid += 1

    clipped = np.clip(weights, -max_weight, max_weight)
    gross = float(np.abs(clipped).sum())
    if gross > max_leverage:
        clipped = clipped * (max_leverage / gross)
    limited = int(not np.array_equal(clipped, weights))
    return clipped, invalid, limited
