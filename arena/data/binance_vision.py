"""Download and read the monthly files of Binance Vision (USDT-margined futures)."""

from __future__ import annotations

import hashlib
import os
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

BASE_URL = "https://data.binance.vision/data/futures/um/monthly"
DAILY_URL = "https://data.binance.vision/data/futures/um/daily"


class RemoteFileMissing(RuntimeError):
    """The source does not have a file."""


KLINE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_volume",
    "taker_buy_quote_volume",
    "ignore",
]
NANOS_PER_MS = 1_000_000


@dataclass(frozen=True)
class RawFile:
    """One monthly file of the source."""

    kind: str  # "klines" or "fundingRate"
    symbol: str  # for example BTCUSDT
    month: str  # for example 2021-06
    relative_path: str  # the path below the raw root
    url: str


def months_between(start: date, end: date) -> list[str]:
    """Return all the months from the month of `start` to the month of `end`."""
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def raw_files(codes: Sequence[str], start: date, end: date, bar_minutes: int) -> list[RawFile]:
    """Return the monthly files that are necessary for a date range."""
    interval = f"{bar_minutes}m"
    files = []
    for code in codes:
        symbol = f"{code}USDT"
        for month in months_between(start, end):
            name = f"{symbol}-{interval}-{month}.zip"
            path = f"binance_um/klines/{interval}/{symbol}/{name}"
            files.append(RawFile("klines", symbol, month, path, f"{BASE_URL}/klines/{symbol}/{interval}/{name}"))
            name = f"{symbol}-fundingRate-{month}.zip"
            path = f"binance_um/fundingRate/{symbol}/{name}"
            files.append(RawFile("fundingRate", symbol, month, path, f"{BASE_URL}/fundingRate/{symbol}/{name}"))
    return files


def daily_file(symbol: str, bar_minutes: int, day: date) -> RawFile:
    """Return the daily kline file of one day. It repairs a hole in a monthly file."""
    interval = f"{bar_minutes}m"
    name = f"{symbol}-{interval}-{day.isoformat()}.zip"
    path = f"binance_um/klines_daily/{interval}/{symbol}/{name}"
    return RawFile("klines_daily", symbol, day.isoformat(), path, f"{DAILY_URL}/klines/{symbol}/{interval}/{name}")


def missing_days(frame: pd.DataFrame, start: date, end: date, bar_minutes: int) -> list[date]:
    """Return the days in a date range for which the bars are not complete."""
    nanos_per_day = 86_400 * 1_000_000_000
    first = date(1970, 1, 1).toordinal()
    counts = np.bincount(
        (frame["open_ns"].to_numpy() // nanos_per_day).astype(np.int64),
        minlength=end.toordinal() - first + 1,
    )
    per_day = 1440 // bar_minutes
    return [
        date.fromordinal(ordinal)
        for ordinal in range(start.toordinal(), end.toordinal() + 1)
        if counts[ordinal - first] < per_day
    ]


def sha256_of(path: Path) -> str:
    """Return the SHA-256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _get(url: str, attempts: int = 4) -> bytes:
    """Download a URL. Try again after a network error."""
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "quant-arena"})
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            # A missing file does not appear after a new try.
            if error.code == 404:
                raise RemoteFileMissing(f"The source does not have {url}") from error
            if attempt == attempts - 1:
                raise RuntimeError(f"Download failed with HTTP {error.code}: {url}") from error
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if attempt == attempts - 1:
                raise RuntimeError(f"Download failed: {url}: {error}") from error
        time.sleep(2**attempt)
    raise RuntimeError(f"Download failed: {url}")


def _download_one(file: RawFile, raw_root: Path) -> tuple[str, str, bool]:
    """Download one file and its checksum. Return (relative path, SHA-256, downloaded)."""
    target = raw_root / file.relative_path
    checksum_path = target.with_name(target.name + ".CHECKSUM")
    if target.is_file() and checksum_path.is_file():
        expected = checksum_path.read_text(encoding="utf-8").split()[0]
        if sha256_of(target) == expected:
            return file.relative_path, expected, False

    target.parent.mkdir(parents=True, exist_ok=True)
    checksum_text = _get(file.url + ".CHECKSUM").decode("utf-8")
    expected = checksum_text.split()[0]
    content = _get(file.url)
    actual = hashlib.sha256(content).hexdigest()
    if actual != expected:
        raise RuntimeError(f"Checksum mismatch for {file.url}: expected {expected}, got {actual}")
    temporary = target.with_name(target.name + ".part")
    temporary.write_bytes(content)
    os.replace(temporary, target)
    checksum_path.write_text(checksum_text, encoding="utf-8")
    return file.relative_path, expected, True


def download(
    files: Sequence[RawFile],
    raw_root: Path,
    log: Callable[[str], None],
    workers: int = 16,
    optional: bool = False,
) -> dict[str, str]:
    """Download the files that are not there yet. Return {relative path: SHA-256}.

    Each file must agree with the checksum that Binance publishes for it.
    If ``optional`` is set, a file that the source does not have is not an error.
    """

    def one(file: RawFile) -> tuple[str, str, bool]:
        try:
            return _download_one(file, raw_root)
        except RemoteFileMissing:
            if not optional:
                raise
            return file.relative_path, "", False

    hashes: dict[str, str] = {}
    downloaded = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, (path, digest, fresh) in enumerate(pool.map(one, files), start=1):
            if digest:
                hashes[path] = digest
            else:
                log(f"  the source does not have {path}")
            downloaded += fresh
            if done % 500 == 0 or done == len(files):
                log(f"  raw files: {done}/{len(files)} verified, {downloaded} downloaded")
    return hashes


def _decimals(text: pd.Series) -> int:
    """Return the largest number of decimals in a column of number text."""
    fraction = text.str.partition(".")[2]
    return int(fraction.str.len().max())


def read_klines(path: Path) -> pd.DataFrame:
    """Read one monthly kline file. Old files have no header line."""
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as handle:
        first = handle.readline().decode("utf-8")
        handle.seek(0)
        header = 0 if first.startswith("open_time") else None
        frame = pd.read_csv(handle, header=header, names=KLINE_COLUMNS, dtype=str)

    open_time = frame["open_time"].astype("int64")
    # The source uses milliseconds. If it changes to microseconds, convert them.
    if open_time.iloc[0] > 10**14:
        open_time = open_time // 1000
    result = pd.DataFrame(
        {
            "open_ns": open_time.to_numpy() * NANOS_PER_MS,
            "open": frame["open"].astype("float64"),
            "high": frame["high"].astype("float64"),
            "low": frame["low"].astype("float64"),
            "close": frame["close"].astype("float64"),
            "volume": frame["volume"].astype("float64"),
            "quote_volume": frame["quote_volume"].astype("float64"),
            "trades": frame["count"].astype("int64"),
            "taker_buy_volume": frame["taker_buy_volume"].astype("float64"),
        },
    )
    result.attrs["price_decimals"] = max(_decimals(frame[name]) for name in ("open", "high", "low", "close"))
    result.attrs["size_decimals"] = _decimals(frame["volume"])
    return result


def read_funding(path: Path) -> pd.DataFrame:
    """Read one monthly funding file."""
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as handle:
        frame = pd.read_csv(handle, dtype=str)
    calc_ms = frame["calc_time"].astype("int64").to_numpy()
    # The source time is some milliseconds after the settlement. Round to the minute.
    minute_ms = 60_000
    settle_ms = (calc_ms + minute_ms // 2) // minute_ms * minute_ms
    return pd.DataFrame(
        {
            "settle_ns": settle_ms * NANOS_PER_MS,
            "rate": frame["last_funding_rate"].astype("float64"),
            "rate_text": frame["last_funding_rate"],
            "interval_hours": frame["funding_interval_hours"].astype("int64"),
        },
    )


class BinanceVisionProvider:
    """The data source for Binance USDT-margined perpetual contracts."""

    name = "binance_um"

    def fetch(
        self,
        codes: Sequence[str],
        start: date,
        end: date,
        bar_minutes: int,
        raw_root: Path,
        log: Callable[[str], None],
        workers: int = 16,
    ) -> dict[str, str]:
        hashes = download(raw_files(codes, start, end, bar_minutes), raw_root, log, workers)

        # Some monthly files have holes of full days. The daily files have these days.
        patches = []
        for code in codes:
            monthly = self._monthly_bars(raw_root, code, start, end, bar_minutes)
            for day in missing_days(monthly, start, end, bar_minutes):
                patches.append(daily_file(f"{code}USDT", bar_minutes, day))
        if patches:
            log(f"  the monthly files are not complete for {len(patches)} days; get the daily files")
            hashes.update(download(patches, raw_root, log, workers, optional=True))
        return hashes

    def _monthly_bars(self, raw_root: Path, code: str, start: date, end: date, bar_minutes: int) -> pd.DataFrame:
        frames = [
            read_klines(raw_root / file.relative_path)
            for file in raw_files([code], start, end, bar_minutes)
            if file.kind == "klines"
        ]
        result = pd.concat(frames, ignore_index=True)
        result.attrs["price_decimals"] = max(frame.attrs["price_decimals"] for frame in frames)
        result.attrs["size_decimals"] = max(frame.attrs["size_decimals"] for frame in frames)
        return result

    def bars(self, raw_root: Path, code: str, start: date, end: date, bar_minutes: int) -> pd.DataFrame:
        monthly = self._monthly_bars(raw_root, code, start, end, bar_minutes)
        frames = [monthly]
        for day in missing_days(monthly, start, end, bar_minutes):
            path = raw_root / daily_file(f"{code}USDT", bar_minutes, day).relative_path
            if path.is_file():
                frames.append(read_klines(path))
        result = pd.concat(frames, ignore_index=True)
        result = result.drop_duplicates("open_ns").sort_values("open_ns", ignore_index=True)
        result.attrs["price_decimals"] = max(frame.attrs["price_decimals"] for frame in frames)
        result.attrs["size_decimals"] = max(frame.attrs["size_decimals"] for frame in frames)
        if not np.all(np.diff(result["open_ns"].to_numpy()) > 0):
            raise ValueError(f"{code}: the bar times are not in increasing sequence.")
        return result

    def funding(self, raw_root: Path, code: str, start: date, end: date) -> pd.DataFrame:
        frames = [
            read_funding(raw_root / file.relative_path)
            for file in raw_files([code], start, end, 15)
            if file.kind == "fundingRate"
        ]
        result = pd.concat(frames, ignore_index=True)
        return result.drop_duplicates("settle_ns").sort_values("settle_ns", ignore_index=True)
