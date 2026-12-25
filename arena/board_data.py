"""Read the result files for the leaderboard. This module has no user interface code."""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from arena.config import Paths
from arena.judge import labels

SEGMENTS = ("test", "valid", "train")
MAX_SERIES = 8


def challenges_with_results(paths: Paths) -> list[str]:
    """Return the challenges that have a result directory with a run."""
    if not paths.results_root.is_dir():
        return []
    return sorted(path.name for path in paths.results_root.iterdir() if any(path.glob("*/run.json")))


def load_runs(paths: Paths, challenge_id: str) -> list[dict]:
    """Return the records of all the frozen runs of a challenge.

    Each record is ``run.json`` with the keys ``metrics`` (``metrics.json`` or None) and
    ``directory``.
    """
    runs = []
    for run_file in sorted((paths.results_root / challenge_id).glob("*/run.json")):
        # One damaged result directory must not stop the page.
        record = _read_json(run_file)
        if not isinstance(record, dict) or "name" not in record:
            continue
        metrics = _read_json(run_file.parent / "metrics.json")
        record["metrics"] = metrics if isinstance(metrics, dict) else None
        record["directory"] = str(run_file.parent)
        runs.append(record)
    return runs


def _read_json(path: Path) -> object:
    """Return the content of a JSON file, or None if the file is not there or not readable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def as_number(value: object) -> float:
    """Return a value of a result file as a number. The files write infinity as the text "inf"."""
    if isinstance(value, bool):
        return math.nan
    if isinstance(value, (int, float)):
        return float(value)
    return {"inf": math.inf, "-inf": -math.inf}.get(value, math.nan) if isinstance(value, str) else math.nan


def work_minutes(run: dict) -> float:
    """Return the minutes from the start of a run to the end of its session.

    An earlier version of the platform counted the time to the freeze. The operator can
    freeze a room a long time after the end, thus the time of the session log comes first.
    """
    last = (run.get("telemetry") or {}).get("last_utc")
    try:
        gap = datetime.fromisoformat(last.replace("Z", "+00:00")) - datetime.fromisoformat(run["started_utc"])
        return max(0.0, gap.total_seconds()) / 60.0
    except (AttributeError, KeyError, TypeError, ValueError):
        return as_number(run.get("duration_seconds")) / 60.0


def runs_table(runs: list[dict]) -> pd.DataFrame:
    """Return one row for each run, with the values that the leaderboard shows."""
    rows = []
    for run in runs:
        metrics = run.get("metrics") or {}
        segments = metrics.get("segments") or {}
        test, valid = segments.get("test") or {}, segments.get("valid") or {}
        telemetry = run.get("telemetry") or {}
        tokens = telemetry.get("tokens") or {}
        run_labels = run.get("labels") or []
        score_range = metrics.get("score_range") or {}
        audit = metrics.get("audit") or {}
        rows.append(
            {
                "name": run["name"],
                "participant": participant_name(run),
                "run": run.get("run"),
                "baseline": bool(run.get("baseline")),
                "evaluated": bool(run.get("evaluated")),
                "score": as_number((metrics.get("score") or {}).get("total")),
                "score_low": as_number(score_range.get("low")),
                "score_high": as_number(score_range.get("high")),
                "labels": "  ".join(run_labels),
                "alarm": any(labels.is_alarm(label) for label in run_labels),
                "test_return": as_number(test.get("total_return")),
                "test_sharpe": as_number(test.get("sharpe")),
                "test_max_drawdown": as_number(test.get("max_drawdown")),
                "valid_sharpe": as_number(valid.get("sharpe")),
                "objective": as_number(metrics.get("objective")),
                "duration_min": work_minutes(run),
                "backtest_min": as_number(run.get("backtest_seconds")) / 60.0,
                "backtests": as_number(run.get("backtests")),
                "cost_usd": as_number(telemetry.get("equivalent_cost_usd")),
                # A log without token counts gives zero. Zero tokens is not a real value.
                "tokens": float(sum(tokens.values())) if tokens and sum(tokens.values()) else math.nan,
                "top_instrument": audit.get("top_instrument") or "",
                "top_instrument_share": as_number(audit.get("top_instrument_share")),
            },
        )
    columns = [
        "name", "participant", "run", "baseline", "evaluated", "score", "score_low", "score_high", "labels", "alarm",
        "test_return", "test_sharpe", "test_max_drawdown", "valid_sharpe", "objective", "duration_min", "backtest_min",
        "backtests", "cost_usd", "tokens", "top_instrument", "top_instrument_share",
    ]  # fmt: skip
    return pd.DataFrame(rows, columns=columns)


def participant_table(table: pd.DataFrame) -> pd.DataFrame:
    """Return the mean score and the range of the scores for each contestant model.

    Two runs show only how far the results are apart. They cannot give a confidence interval.
    """
    own = table[~table["baseline"] & table["evaluated"]]
    grouped = own.groupby("participant", sort=True)["score"]
    result = grouped.agg(runs="count", mean="mean", lowest="min", highest="max").reset_index()
    return result.sort_values("mean", ascending=False, ignore_index=True)


def participant_name(run: dict) -> str:
    """Return the name of the contestant model of a run: its tool, its model, and its effort level."""
    return " / ".join(part for part in (run.get("tool"), run.get("model"), run.get("effort")) if part)


def sample_scores(run: dict) -> np.ndarray | None:
    """Return the score of each resample of a run, or None if the run has none."""
    values = ((run.get("metrics") or {}).get("score_range") or {}).get("scores")
    if not isinstance(values, list) or not values or not all(isinstance(value, (int, float)) for value in values):
        return None
    return np.asarray(values, dtype="float64")


def _pair_table(scores: dict[str, np.ndarray]) -> pd.DataFrame:
    """Return, for each pair of names, the part of the resamples in which the first has the higher score.

    A sample with equal scores counts as a half.
    """
    names = list(scores)
    table = pd.DataFrame(index=names, columns=names, dtype="float64")
    for first in names:
        for second in names:
            if first != second:
                higher = float(np.mean(scores[first] > scores[second]))
                table.loc[first, second] = higher + 0.5 * float(np.mean(scores[first] == scores[second]))
    return table


def win_probability(runs: list[dict], names: list[str]) -> pd.DataFrame:
    """Return, for each pair of runs, the part of the resamples in which the first run has the higher score.

    The evaluation gives all the runs the same samples of out-of-sample days. Thus the
    two scores of one sample are a pair. A value near 0.5 shows that the sequence of the
    two runs can be luck. The table has a row and a column for each run that has the
    scores of its samples.
    """
    by_name = {run["name"]: run for run in runs}
    scores = {name: sample_scores(by_name[name]) for name in names if name in by_name}
    scores = {name: values for name, values in scores.items() if values is not None}
    # Only runs with the same number of samples have the same samples.
    size = max((len(values) for values in scores.values()), default=0)
    return _pair_table({name: values for name, values in scores.items() if len(values) == size})


def participant_win_probability(runs: list[dict], show_alarm: bool = False) -> tuple[pd.DataFrame, dict[str, int]]:
    """Compare the contestant models: all the runs of a model count together.

    For each resample, the score of a model is the mean of the scores of its runs. The
    runs can come from more than one challenge: the challenges have the same
    out-of-sample days, thus they have the same samples. Return (the table of the pairs,
    the number of runs of each model). The best model is first. A baseline is a model too.
    """
    groups: dict[str, list[np.ndarray]] = {}
    for run in runs:
        if not run.get("evaluated"):
            continue
        if not show_alarm and any(labels.is_alarm(label) for label in run.get("labels") or []):
            continue
        values = sample_scores(run)
        if values is not None:
            # A baseline is not a contestant model. It keeps the name of its run.
            key = run["name"] if run.get("baseline") else participant_name(run)
            groups.setdefault(key, []).append(values)
    size = max((len(values) for vectors in groups.values() for values in vectors), default=0)
    means, counts = {}, {}
    for name, vectors in groups.items():
        usable = [values for values in vectors if len(values) == size]
        if usable:
            means[name] = np.mean(usable, axis=0)
            counts[name] = len(usable)
    order = sorted(means, key=lambda name: -float(means[name].mean()))
    return _pair_table({name: means[name] for name in order}), {name: counts[name] for name in order}


def load_equity(directory: Path, segment: str) -> pd.DataFrame | None:
    """Return the daily equity of one segment of a run, or None if the file is not there."""
    path = Path(directory) / "segments" / segment / "equity.parquet"
    return pd.read_parquet(path) if path.is_file() else None


def equity_curves(directories: dict[str, str], segment: str) -> pd.DataFrame:
    """Return the equity curves of several runs in one long table.

    Columns: ts, run, equity_index (the equity divided by its first value), drawdown.
    """
    frames = []
    for name, directory in directories.items():
        equity = load_equity(Path(directory), segment)
        if equity is None or equity.empty:
            continue
        values = equity["equity"].astype("float64")
        if not values.iloc[0] > 0:
            # A curve cannot start at zero: the division has no result.
            continue
        index = values / values.iloc[0]
        frames.append(
            pd.DataFrame({"ts": equity["ts"], "run": name, "equity_index": index, "drawdown": index / index.cummax() - 1.0}),
        )
    if not frames:
        return pd.DataFrame(columns=["ts", "run", "equity_index", "drawdown"])
    return pd.concat(frames, ignore_index=True)


def assign_slots(selected: list[str], previous: dict[str, int], limit: int = MAX_SERIES) -> dict[str, int]:
    """Give each selected run a color slot. A run keeps its slot while it stays selected.

    The color follows the run, not its position in the list. A new run gets the lowest
    slot that is free. The result has at most ``limit`` runs.
    """
    slots = {name: slot for name, slot in previous.items() if name in selected and slot < limit}
    free = [slot for slot in range(limit) if slot not in slots.values()]
    for name in selected:
        if name not in slots and free:
            slots[name] = free.pop(0)
    return slots


def read_text(directory: str, relative: str, limit: int = 200_000) -> str | None:
    """Return the text of a file of a frozen room, or None if the file is not there."""
    room = (Path(directory) / "room").resolve()
    path = Path(directory) / "room" / relative
    # A link in a frozen room can point at a file of this machine. Do not show such a file.
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(room):
        return None
    return path.read_text(encoding="utf-8", errors="replace")[:limit]
