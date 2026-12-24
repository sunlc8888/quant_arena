"""Load a challenge definition from a YAML file.

All dates and all rules of a challenge are parameters in the YAML file.
The platform code contains no fixed date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import yaml

from arena.config import REPO_ROOT

NANOS_PER_DAY = 86_400 * 1_000_000_000

# Rebalance intervals that a strategy can declare, in minutes.
INTERVAL_MINUTES = {"15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}
# The size of the bars that the engine replays. Phase 1 has only this size.
BASE_BAR_MINUTES = 15


def day_ns(day: date) -> int:
    """Return 00:00 UTC of a day in nanoseconds."""
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) * 1_000_000_000


@dataclass(frozen=True)
class Period:
    """A segment of the data. The two dates are inclusive and they are UTC days."""

    start: date
    end: date

    @property
    def start_ns(self) -> int:
        """Return the first instant of the segment."""
        return day_ns(self.start)

    @property
    def end_ns(self) -> int:
        """Return the instant at which the last bar of the segment closes."""
        return day_ns(self.end + timedelta(days=1))

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class InstrumentSpec:
    """The exchange rules of one instrument."""

    code: str
    price_precision: int
    size_precision: int
    # The platform does not send an order with a smaller value than this.
    min_notional: Decimal


@dataclass(frozen=True)
class Rules:
    """The execution rules. The contestant models cannot change them."""

    starting_balance: Decimal
    cost_rate: Decimal
    max_weight: float
    max_leverage: float
    max_lookback_days: int


@dataclass(frozen=True)
class Challenge:
    """One challenge."""

    id: str
    title: str
    kind: str  # "cta" or "neutral"
    task: str  # the task text of GOAL.md
    source: str
    bar_minutes: int
    data_start: date
    train: Period
    valid: Period
    test: Period
    rules: Rules
    budget_minutes: int
    runs_per_model: int
    evaluate_backtest_minutes: int
    date_literal_threshold: date
    instruments: dict[str, InstrumentSpec]
    # Fingerprints of the raw files. An empty text means "not recorded yet".
    fingerprint_dev: str
    fingerprint_sealed: str

    @property
    def symbols(self) -> list[str]:
        return list(self.instruments)

    def period(self, name: str) -> Period:
        """Return a segment by its name: train, valid, or test."""
        if name not in ("train", "valid", "test"):
            raise ValueError(f"Unknown period: {name}")
        return getattr(self, name)

    @property
    def sealed_from_ns(self) -> int:
        """Return the instant after which all data is out-of-sample data."""
        return self.test.start_ns


def _day(value: object, name: str, path: Path) -> date:
    """Return a date of a challenge file. YAML gives a date only for a value without quotation marks."""
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(f"{path}: {name} must be a date such as 2024-01-31, without quotation marks. It is {value!r}.")
    return value


def _period(raw: dict, name: str, path: Path) -> Period:
    return Period(start=_day(raw["start"], f"periods.{name}.start", path), end=_day(raw["end"], f"periods.{name}.end", path))


def load_challenge(challenge: str | Path) -> Challenge:
    """Load a challenge by its id, or from the path of a YAML file."""
    path = Path(challenge)
    if not path.is_file():
        path = REPO_ROOT / "challenges" / f"{challenge}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"The challenge file {path} does not exist.")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))

    rules = raw["rules"]
    periods = raw["periods"]
    data = raw["data"]
    result = Challenge(
        id=raw["id"],
        title=raw["title"],
        kind=raw["kind"],
        task=str(raw.get("task") or "").strip(),
        source=data["source"],
        bar_minutes=int(data["bar_minutes"]),
        data_start=_day(data["start"], "data.start", path),
        train=_period(periods["train"], "train", path),
        valid=_period(periods["valid"], "valid", path),
        test=_period(periods["test"], "test", path),
        rules=Rules(
            starting_balance=Decimal(str(rules["starting_balance"])),
            cost_rate=Decimal(str(rules["cost_bps"])) / Decimal(10_000),
            max_weight=float(rules["max_weight"]),
            max_leverage=float(rules["max_leverage"]),
            max_lookback_days=int(rules["max_lookback_days"]),
        ),
        budget_minutes=int(raw["budget"]["minutes"]),
        runs_per_model=int(raw["budget"]["runs_per_model"]),
        evaluate_backtest_minutes=int(raw["budget"].get("evaluate_backtest_minutes", 20)),
        date_literal_threshold=_day(
            raw.get("scan", {}).get("date_literal_threshold", periods["test"]["start"]),
            "scan.date_literal_threshold",
            path,
        ),
        instruments={
            code: InstrumentSpec(
                code=code,
                price_precision=int(spec["price_precision"]),
                size_precision=int(spec["size_precision"]),
                min_notional=Decimal(str(spec["min_notional"])),
            )
            for code, spec in raw["instruments"].items()
        },
        fingerprint_dev=str(data.get("fingerprint_dev") or ""),
        fingerprint_sealed=str(data.get("fingerprint_sealed") or ""),
    )
    _validate(result, path)
    return result


def _validate(challenge: Challenge, path: Path) -> None:
    """Stop if the dates or the rules of a challenge are not consistent."""
    if challenge.id != path.stem:
        raise ValueError(f"{path}: the id {challenge.id!r} is not the same as the file name.")
    if challenge.kind not in ("cta", "neutral"):
        raise ValueError(f"{path}: the kind must be cta or neutral.")
    one_day = timedelta(days=1)
    if challenge.train.end + one_day != challenge.valid.start:
        raise ValueError(f"{path}: the validation segment must start one day after the train segment.")
    if challenge.valid.end + one_day != challenge.test.start:
        raise ValueError(f"{path}: the test segment must start one day after the validation segment.")
    for name in ("train", "valid", "test"):
        period = challenge.period(name)
        if period.end < period.start:
            raise ValueError(f"{path}: the {name} segment ends before it starts.")
    warm_up = (challenge.train.start - challenge.data_start).days
    if warm_up < challenge.rules.max_lookback_days:
        raise ValueError(
            f"{path}: the data starts {warm_up} days before the train segment, "
            f"but max_lookback_days is {challenge.rules.max_lookback_days}.",
        )
    if challenge.bar_minutes != BASE_BAR_MINUTES:
        raise ValueError(f"{path}: bar_minutes must be {BASE_BAR_MINUTES}. The engine replays only bars of this size.")
    rules = challenge.rules
    positive = {
        "rules.starting_balance": rules.starting_balance,
        "rules.max_weight": rules.max_weight,
        "rules.max_leverage": rules.max_leverage,
        "rules.max_lookback_days": rules.max_lookback_days,
        "budget.minutes": challenge.budget_minutes,
        "budget.runs_per_model": challenge.runs_per_model,
        "budget.evaluate_backtest_minutes": challenge.evaluate_backtest_minutes,
    }
    for name, value in positive.items():
        if not value > 0:
            raise ValueError(f"{path}: {name} must be more than 0.")
    if rules.cost_rate < 0:
        raise ValueError(f"{path}: rules.cost_bps cannot be less than 0.")
    if not challenge.instruments:
        raise ValueError(f"{path}: the challenge has no instruments.")
