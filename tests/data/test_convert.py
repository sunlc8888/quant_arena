"""Tests for the data conversion. They use small synthetic data and no network."""

from __future__ import annotations

import zipfile
from datetime import date

import pandas as pd
import pytest

from arena.challenge import day_ns
from arena.data.binance_vision import missing_days
from arena.data.binance_vision import months_between
from arena.data.binance_vision import read_funding
from arena.data.binance_vision import read_klines
from arena.data.convert import _file_bounds
from arena.data.convert import aggregate
from arena.data.convert import fill_gaps
from arena.data.convert import fingerprint
from arena.data.convert import split
from arena.data.convert import split_raw_hashes

STEP = 15 * 60 * 1_000_000_000
START = day_ns(date(2024, 1, 1))


def source_bars(closes: dict[int, float], trades: int = 10) -> pd.DataFrame:
    """Make source bars. The keys are bar numbers from the start; a missing key is a hole."""
    rows = [
        {
            "open_ns": START + number * STEP,
            "open": close - 1,
            "high": close + 2,
            "low": close - 3,
            "close": close,
            "volume": 5.0,
            "quote_volume": 5.0 * close,
            "trades": trades,
            "taker_buy_volume": 2.0,
        }
        for number, close in closes.items()
    ]
    return pd.DataFrame(rows)


def test_fill_gaps_uses_close_time_and_marks_holes() -> None:
    # Bars 0, 1, 3 are in the source. Bar 2 is a hole.
    bars = fill_gaps(source_bars({0: 100, 1: 110, 3: 130}), "BTC", START, START + 4 * STEP, STEP)

    # The timestamp of a bar is its close time.
    assert bars["ts_ns"].tolist() == [START + STEP, START + 2 * STEP, START + 3 * STEP, START + 4 * STEP]
    assert bars["is_gap"].tolist() == [False, False, True, False]
    # The hole becomes a flat bar at the last close, without volume.
    hole = bars.iloc[2]
    assert (hole["open"], hole["high"], hole["low"], hole["close"]) == (110, 110, 110, 110)
    assert (hole["volume"], hole["trades"]) == (0.0, 0)


def test_fill_gaps_marks_bars_without_trades() -> None:
    source = source_bars({0: 100, 1: 100})
    source.loc[1, "trades"] = 0
    bars = fill_gaps(source, "BTC", START, START + 2 * STEP, STEP)
    assert bars["is_gap"].tolist() == [False, True]


def test_fill_gaps_stops_if_the_first_bar_is_missing() -> None:
    with pytest.raises(ValueError, match="no bar at the start"):
        fill_gaps(source_bars({1: 100}), "BTC", START, START + 2 * STEP, STEP)


def test_aggregate_makes_complete_hourly_bars() -> None:
    # Six 15-minute bars: one complete hour and one hour with only two bars.
    closes = {0: 100, 1: 120, 2: 90, 3: 110, 4: 111, 5: 112}
    base = fill_gaps(source_bars(closes), "BTC", START, START + 6 * STEP, STEP)
    hourly = aggregate(base, 60, 15)

    assert len(hourly) == 1  # the second hour is not complete
    bar = hourly.iloc[0]
    assert bar["ts_ns"] == START + 4 * STEP  # closes at 01:00
    assert bar["open"] == 99  # the open of the first base bar (100 - 1)
    assert bar["high"] == 122  # the largest high (120 + 2)
    assert bar["low"] == 87  # the smallest low (90 - 3)
    assert bar["close"] == 110  # the close of the last base bar
    assert bar["volume"] == 20.0  # 4 * 5.0
    assert bar["trades"] == 40


def test_split_puts_the_boundary_bar_into_the_development_part() -> None:
    base = fill_gaps(source_bars({0: 100, 1: 101, 2: 102}), "BTC", START, START + 3 * STEP, STEP)
    boundary = START + 2 * STEP
    dev, sealed = split(base, boundary)

    # The bar that closes exactly at the boundary opened before it.
    assert dev["ts_ns"].tolist() == [START + STEP, START + 2 * STEP]
    assert sealed["ts_ns"].tolist() == [START + 3 * STEP]


def test_missing_days_finds_days_that_are_not_complete() -> None:
    # Day 1 is complete (96 bars). Day 2 has 95 bars. Day 3 has no bar.
    numbers = list(range(96)) + list(range(96, 191))
    source = source_bars(dict.fromkeys(numbers, 100.0))
    assert missing_days(source, date(2024, 1, 1), date(2024, 1, 3), 15) == [date(2024, 1, 2), date(2024, 1, 3)]


def test_months_between() -> None:
    assert months_between(date(2021, 11, 15), date(2022, 2, 1)) == ["2021-11", "2021-12", "2022-01", "2022-02"]


def test_raw_files_divide_at_the_boundary() -> None:
    hashes = {
        "binance_um/klines/15m/BTCUSDT/BTCUSDT-15m-2025-06.zip": "a",
        "binance_um/klines/15m/BTCUSDT/BTCUSDT-15m-2025-07.zip": "b",
        "binance_um/klines_daily/15m/SOLUSDT/SOLUSDT-15m-2022-02-26.zip": "c",
    }
    boundary = day_ns(date(2025, 7, 1))
    dev, sealed = split_raw_hashes(hashes, boundary)

    assert sorted(dev.values()) == ["a", "c"]
    assert sorted(sealed.values()) == ["b"]
    assert _file_bounds("x/SOLUSDT-15m-2022-02-26.zip") == (day_ns(date(2022, 2, 26)), day_ns(date(2022, 2, 27)))
    assert fingerprint(hashes) == fingerprint(dict(reversed(hashes.items())))


def test_read_klines_with_and_without_header(tmp_path: object) -> None:
    row = "1704067200000,42000.10,42100.00,41900.00,42050.25,12.345,1704068099999,518000.5,321,6.1,256000.1,0\n"
    header = (
        "open_time,open,high,low,close,volume,close_time,quote_volume,count,"
        "taker_buy_volume,taker_buy_quote_volume,ignore\n"
    )
    for name, text in (("old.zip", row), ("new.zip", header + row)):
        with zipfile.ZipFile(tmp_path / name, "w") as archive:
            archive.writestr("data.csv", text)
        frame = read_klines(tmp_path / name)
        assert len(frame) == 1
        assert frame["open_ns"].iloc[0] == 1_704_067_200_000 * 1_000_000
        assert frame["close"].iloc[0] == 42050.25
        assert frame["trades"].iloc[0] == 321
        assert frame.attrs == {"price_decimals": 2, "size_decimals": 3}


def test_read_funding_rounds_the_time_to_the_settlement(tmp_path: object) -> None:
    text = "calc_time,funding_interval_hours,last_funding_rate\n1704096000007,8,0.00010000\n1704110400000,4,-0.00025000\n"
    with zipfile.ZipFile(tmp_path / "funding.zip", "w") as archive:
        archive.writestr("data.csv", text)
    frame = read_funding(tmp_path / "funding.zip")

    # The source time is 7 ms after 2024-01-01 08:00:00 UTC.
    assert frame["settle_ns"].tolist() == [1_704_096_000_000 * 1_000_000, 1_704_110_400_000 * 1_000_000]
    assert frame["rate_text"].tolist() == ["0.00010000", "-0.00025000"]
    assert frame["interval_hours"].tolist() == [8, 4]


def test_the_funding_file_of_the_boundary_is_in_the_two_groups() -> None:
    hashes = {
        "binance_um/klines/15m/BTCUSDT/BTCUSDT-15m-2025-06.zip": "a",
        "binance_um/klines/15m/BTCUSDT/BTCUSDT-15m-2025-07.zip": "b",
        "binance_um/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2025-06.zip": "c",
        # The settlement at 2025-07-01 00:00 is in this file, and it is development data.
        "binance_um/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2025-07.zip": "d",
        "binance_um/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2025-08.zip": "e",
    }
    dev, sealed = split_raw_hashes(hashes, day_ns(date(2025, 7, 1)))

    assert sorted(dev.values()) == ["a", "c", "d"]
    assert sorted(sealed.values()) == ["b", "d", "e"]
