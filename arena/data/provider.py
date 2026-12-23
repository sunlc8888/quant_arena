"""The interface between the platform and a data source.

Phase 1 has one data source: Binance Vision. Phase 2 can add a source for US stocks
without a change to the conversion code.
"""

from __future__ import annotations

from collections.abc import Callable
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Protocol

import pandas as pd


class DataProvider(Protocol):
    """A data source."""

    # The value of `data.source` in a challenge file.
    name: str

    def fetch(
        self,
        codes: Sequence[str],
        start: date,
        end: date,
        bar_minutes: int,
        raw_root: Path,
        log: Callable[[str], None],
    ) -> dict[str, str]:
        """Download the raw files and return {relative path: SHA-256}."""
        ...

    def bars(self, raw_root: Path, code: str, start: date, end: date, bar_minutes: int) -> pd.DataFrame:
        """Return the bars of one instrument, as the source gives them.

        Columns: open_ns (the open time), open, high, low, close, volume, quote_volume,
        trades, taker_buy_volume. The attributes `price_decimals` and `size_decimals`
        give the largest number of decimals in the source text.
        """
        ...

    def funding(self, raw_root: Path, code: str, start: date, end: date) -> pd.DataFrame:
        """Return the funding settlements of one instrument.

        Columns: settle_ns, rate (number), rate_text (the exact source text), interval_hours.
        """
        ...


def get_provider(name: str) -> DataProvider:
    """Return the data source for a `data.source` value."""
    if name == "binance_um":
        from arena.data.binance_vision import BinanceVisionProvider

        return BinanceVisionProvider()
    raise ValueError(f"Unknown data source: {name}")
