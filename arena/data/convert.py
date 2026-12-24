"""Convert the raw files into the two formats of a challenge.

- ``tables/``: plain Parquet tables. The contestant models and the ``market`` object read them.
- ``catalog/``: a NautilusTrader data catalog. The backtest engine reads it.

The development data and the out-of-sample data go into two different roots.
The timestamp of each bar is its close time.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Callable
from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from nautilus_trader.model import Bar
from nautilus_trader.model import Price
from nautilus_trader.model import Quantity
from nautilus_trader.persistence import ParquetDataCatalog

from arena.challenge import INTERVAL_MINUTES
from arena.challenge import Challenge
from arena.challenge import day_ns
from arena.config import Paths
from arena.data.binance_vision import sha256_of
from arena.data.provider import get_provider
from arena.engine.nautilus_ext.instruments import bar_type
from arena.engine.nautilus_ext.instruments import perpetual
from arena.engine.nautilus_ext.venue import funding_update

NANOS_PER_MINUTE = 60 * 1_000_000_000
SUM_FIELDS = ("volume", "quote_volume", "trades", "taker_buy_volume")
BAR_FIELDS = ("open", "high", "low", "close", *SUM_FIELDS, "is_gap")


def raw_root(paths: Paths) -> Path:
    """Return the directory of the raw downloads. It is in the sealed root."""
    return paths.sealed_root / "_raw"


def part_root(paths: Paths, challenge: Challenge, part: str) -> Path:
    """Return the output directory of a part: "dev" or "sealed"."""
    root = paths.data_root if part == "dev" else paths.sealed_root
    return root / challenge.id


def fill_gaps(raw: pd.DataFrame, code: str, first_open_ns: int, end_ns: int, step_ns: int) -> pd.DataFrame:
    """Put the bars of one instrument on a complete time grid.

    Where the source has no bar, the result has a flat bar at the last close. Such a bar,
    and a bar without a trade, has ``is_gap`` set. The platform sends no order on it.
    """
    indexed = raw.set_index("open_ns")
    indexed = indexed[(indexed.index >= first_open_ns) & (indexed.index < end_ns)]
    if np.any((indexed.index.to_numpy() - first_open_ns) % step_ns != 0):
        raise ValueError(f"{code}: a source bar is not on the {step_ns // NANOS_PER_MINUTE}-minute grid.")

    grid = np.arange(first_open_ns, end_ns, step_ns, dtype=np.int64)
    full = indexed.reindex(grid)
    missing = full["close"].isna().to_numpy()
    if missing[0]:
        raise ValueError(f"{code}: the source has no bar at the start of the data range.")

    close = full["close"].ffill()
    columns: dict[str, object] = {"ts_ns": grid + step_ns, "symbol": code}
    for name in ("open", "high", "low"):
        columns[name] = full[name].where(~missing, close).to_numpy()
    columns["close"] = close.to_numpy()
    columns["volume"] = full["volume"].fillna(0.0).to_numpy()
    columns["quote_volume"] = full["quote_volume"].fillna(0.0).to_numpy()
    trades = full["trades"].fillna(0).astype("int64").to_numpy()
    columns["trades"] = trades
    columns["taker_buy_volume"] = full["taker_buy_volume"].fillna(0.0).to_numpy()
    columns["is_gap"] = missing | (trades == 0)
    return pd.DataFrame(columns)


def aggregate(bars: pd.DataFrame, minutes: int, base_minutes: int) -> pd.DataFrame:
    """Make longer bars from the base bars. The buckets align with 00:00 UTC.

    A base bar that closes at time T is the last bar of the bucket that closes at T.
    The result has only complete buckets.
    """
    if minutes == base_minutes:
        return bars
    step = minutes * NANOS_PER_MINUTE
    ts = bars["ts_ns"].to_numpy()
    bucket = ((ts - 1) // step + 1) * step
    grouped = bars.assign(ts_ns=bucket).groupby(["symbol", "ts_ns"], sort=False)
    result = grouped.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        quote_volume=("quote_volume", "sum"),
        trades=("trades", "sum"),
        taker_buy_volume=("taker_buy_volume", "sum"),
        is_gap=("is_gap", "all"),
        count=("close", "size"),
    ).reset_index()
    result = result[result["count"] == minutes // base_minutes].drop(columns="count")
    return result[["ts_ns", "symbol", *BAR_FIELDS]].reset_index(drop=True)


def build_tables(challenge: Challenge, paths: Paths, log: Callable[[str], None]) -> dict[str, pd.DataFrame]:
    """Read the raw files and return all the tables for the full data range.

    The keys are bars_15m, bars_30m, bars_1h, bars_4h, bars_1d, and funding.
    Each table has the column ``ts_ns``. For a bar, it is the close time.
    """
    provider = get_provider(challenge.source)
    raw = raw_root(paths)
    first_open_ns = day_ns(challenge.data_start)
    end_ns = challenge.test.end_ns
    step_ns = challenge.bar_minutes * NANOS_PER_MINUTE

    bar_frames = []
    funding_frames = []
    for code, spec in challenge.instruments.items():
        source = provider.bars(raw, code, challenge.data_start, challenge.test.end, challenge.bar_minutes)
        if source.attrs["price_decimals"] > spec.price_precision:
            raise ValueError(
                f"{code}: the source prices have {source.attrs['price_decimals']} decimals. "
                f"Set price_precision to this value in the challenge file.",
            )
        if source.attrs["size_decimals"] > spec.size_precision:
            raise ValueError(
                f"{code}: the source volumes have {source.attrs['size_decimals']} decimals. "
                f"Set size_precision to this value in the challenge file.",
            )
        bars = fill_gaps(source, code, first_open_ns, end_ns, step_ns)
        bar_frames.append(bars)

        funding = provider.funding(raw, code, challenge.data_start, challenge.test.end)
        funding = funding[(funding["settle_ns"] > first_open_ns) & (funding["settle_ns"] <= end_ns)]
        if np.any(funding["settle_ns"].to_numpy() % step_ns != 0):
            raise ValueError(f"{code}: a funding settlement is not on the bar grid.")
        funding_frames.append(funding.assign(symbol=code))
        log(f"  {code}: {len(bars)} bars, {int(bars['is_gap'].sum())} gap bars, {len(funding)} funding settlements")

    base = pd.concat(bar_frames, ignore_index=True)
    order = {code: index for index, code in enumerate(challenge.symbols)}

    def by_time(table: pd.DataFrame) -> pd.DataFrame:
        keys = table.assign(_order=table["symbol"].map(order))
        return keys.sort_values(["ts_ns", "_order"], ignore_index=True).drop(columns="_order")

    tables = {
        f"bars_{label}": by_time(aggregate(base, minutes, challenge.bar_minutes))
        for label, minutes in INTERVAL_MINUTES.items()
        if minutes >= challenge.bar_minutes
    }
    funding_all = pd.concat(funding_frames, ignore_index=True)
    tables["funding"] = by_time(funding_all.rename(columns={"settle_ns": "ts_ns"}))[
        ["ts_ns", "symbol", "rate", "rate_text", "interval_hours"]
    ]
    return tables


def split(table: pd.DataFrame, boundary_ns: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Divide a table into the development part and the out-of-sample part.

    A bar that closes exactly at the boundary opened before it. Thus it is development data.
    """
    dev = table[table["ts_ns"] <= boundary_ns].reset_index(drop=True)
    sealed = table[table["ts_ns"] > boundary_ns].reset_index(drop=True)
    return dev, sealed


def _write_table(table: pd.DataFrame, path: Path) -> None:
    """Write a plain Parquet table. The column ``ts`` is a UTC timestamp."""
    out = table.drop(columns=[name for name in ("ts_ns", "rate_text") if name in table.columns])
    out.insert(0, "ts", pd.to_datetime(table["ts_ns"], utc=True))
    out.to_parquet(path, index=False, compression="zstd")


def _write_catalog(directory: Path, challenge: Challenge, bars: pd.DataFrame, funding: pd.DataFrame) -> None:
    """Write the instruments, the base bars, and the funding data as NautilusTrader objects."""
    directory.mkdir(parents=True, exist_ok=True)
    catalog = ParquetDataCatalog(str(directory))
    instruments = {
        code: perpetual(code, spec.price_precision, spec.size_precision)
        for code, spec in challenge.instruments.items()
    }
    catalog.write_instruments(list(instruments.values()))

    for code, group in bars.groupby("symbol", sort=False):
        instrument = instruments[code]
        kind = bar_type(instrument.id)
        price_precision, size_precision = instrument.price_precision, instrument.size_precision
        objects = [
            Bar(
                kind,
                Price(open_, price_precision),
                Price(high, price_precision),
                Price(low, price_precision),
                Price(close, price_precision),
                Quantity(volume, size_precision),
                ts,
                ts,
            )
            for open_, high, low, close, volume, ts in zip(
                group["open"].tolist(),
                group["high"].tolist(),
                group["low"].tolist(),
                group["close"].tolist(),
                group["volume"].tolist(),
                group["ts_ns"].tolist(),
                strict=True,
            )
        ]
        catalog.write_bars(objects)

    for code, group in funding.groupby("symbol", sort=False):
        updates = [
            funding_update(instruments[code].id, Decimal(rate_text), ts, hours)
            for rate_text, ts, hours in zip(
                group["rate_text"].tolist(),
                group["ts_ns"].tolist(),
                group["interval_hours"].tolist(),
                strict=True,
            )
        ]
        if updates:
            catalog.write_funding_rate_updates(updates)


def fingerprint(hashes: dict[str, str]) -> str:
    """Return one SHA-256 for a set of files and their hashes."""
    text = "\n".join(f"{path} {hashes[path]}" for path in sorted(hashes))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_bounds(relative_path: str) -> tuple[int, int]:
    """Return the first instant and the end instant of the month or the day in a raw file name."""
    match = re.search(r"-(\d{4})-(\d{2})(?:-(\d{2}))?\.zip$", relative_path)
    if match is None:
        raise ValueError(f"The raw file name has no date: {relative_path}")
    year, month = int(match.group(1)), int(match.group(2))
    if match.group(3) is not None:
        start = date(year, month, int(match.group(3)))
        return day_ns(start), day_ns(start + timedelta(days=1))
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return day_ns(date(year, month, 1)), day_ns(end)


def split_raw_hashes(hashes: dict[str, str], boundary_ns: int) -> tuple[dict[str, str], dict[str, str]]:
    """Divide the raw files into those with development data and those with out-of-sample data.

    A bar that closes at the boundary opened before it, thus it is in a file that starts
    before the boundary. A funding settlement at the boundary is in the file that starts
    at the boundary. The development data contains that settlement, thus that funding
    file is in the two groups.
    """
    def has_dev_rows(path: str) -> bool:
        start = _file_bounds(path)[0]
        return start < boundary_ns or (start == boundary_ns and "fundingRate" in path)

    dev = {path: digest for path, digest in hashes.items() if has_dev_rows(path)}
    sealed = {path: digest for path, digest in hashes.items() if _file_bounds(path)[1] > boundary_ns}
    return dev, sealed


def _hash_outputs(root: Path) -> dict[str, str]:
    outputs = {}
    for name in ("tables", "catalog"):
        for path in sorted((root / name).rglob("*")):
            if path.is_file():
                outputs[str(path.relative_to(root))] = sha256_of(path)
    return outputs


def convert(
    challenge: Challenge,
    paths: Paths,
    raw_hashes: dict[str, str],
    log: Callable[[str], None],
) -> dict[str, str]:
    """Write the tables, the catalog, and the manifest for the two parts.

    Return the fingerprints of the raw files: {"dev": ..., "sealed": ...}.
    """
    tables = build_tables(challenge, paths, log)
    boundary_ns = challenge.sealed_from_ns
    if boundary_ns % (1440 * NANOS_PER_MINUTE) != 0:
        raise ValueError("The out-of-sample boundary must be 00:00 UTC.")
    raw_by_part = dict(zip(("dev", "sealed"), split_raw_hashes(raw_hashes, boundary_ns), strict=True))

    fingerprints = {}
    for index, part in enumerate(("dev", "sealed")):
        root = part_root(paths, challenge, part)
        for name in ("tables", "catalog"):
            if (root / name).exists():
                shutil.rmtree(root / name)
        (root / "tables").mkdir(parents=True)

        rows = {}
        parts = {name: split(table, boundary_ns)[index] for name, table in tables.items()}
        for name, table in parts.items():
            _write_table(table, root / "tables" / f"{name}.parquet")
            rows[name] = len(table)
        _write_catalog(root / "catalog", challenge, parts[f"bars_{challenge.bar_minutes}m"], parts["funding"])

        base = parts[f"bars_{challenge.bar_minutes}m"]
        fingerprints[part] = fingerprint(raw_by_part[part])
        manifest = {
            "challenge_id": challenge.id,
            "part": part,
            "source": challenge.source,
            "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "symbols": challenge.symbols,
            "first_close_utc": pd.Timestamp(int(base["ts_ns"].min()), tz="UTC").isoformat(),
            "last_close_utc": pd.Timestamp(int(base["ts_ns"].max()), tz="UTC").isoformat(),
            "rows": rows,
            "raw_fingerprint": fingerprints[part],
            "raw_files": dict(sorted(raw_by_part[part].items())),
            "outputs": _hash_outputs(root),
        }
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        log(f"  {part}: {rows[f'bars_{challenge.bar_minutes}m']} base bars -> {root}")
    return fingerprints


def verify(challenge: Challenge, paths: Paths, log: Callable[[str], None]) -> bool:
    """Calculate all the hashes again and compare them with the manifests."""
    recorded = {"dev": challenge.fingerprint_dev, "sealed": challenge.fingerprint_sealed}
    ok = True
    for part in ("dev", "sealed"):
        root = part_root(paths, challenge, part)
        manifest_path = root / "manifest.json"
        if not manifest_path.is_file():
            log(f"  {part}: FAIL, {manifest_path} does not exist")
            ok = False
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        problems = []
        for path, digest in manifest["raw_files"].items():
            file = raw_root(paths) / path
            if not file.is_file() or sha256_of(file) != digest:
                problems.append(f"raw file {path}")
        if _hash_outputs(root) != manifest["outputs"]:
            problems.append("output files")
        if fingerprint(manifest["raw_files"]) != manifest["raw_fingerprint"]:
            problems.append("raw fingerprint in the manifest")
        if recorded[part] and recorded[part] != manifest["raw_fingerprint"]:
            problems.append("raw fingerprint in the challenge file")
        if problems:
            ok = False
            log(f"  {part}: FAIL, {len(problems)} problem(s): {', '.join(problems[:5])}")
        else:
            checked = len(manifest["raw_files"]) + len(manifest["outputs"])
            log(f"  {part}: ok, {checked} files agree with the manifest")
    return ok
