"""Read the result files for the leaderboard. This module has no user interface code."""

from __future__ import annotations

import json
import math
from pathlib import Path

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
        record = json.loads(run_file.read_text(encoding="utf-8"))
        metrics_file = run_file.parent / "metrics.json"
        record["metrics"] = json.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.is_file() else None
        record["directory"] = str(run_file.parent)
        runs.append(record)
    return runs


def _number(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) else math.nan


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
        rows.append(
            {
                "name": run["name"],
                "participant": " / ".join(part for part in (run.get("tool"), run.get("model"), run.get("effort")) if part),
                "run": run.get("run"),
                "baseline": bool(run.get("baseline")),
                "evaluated": bool(run.get("evaluated")),
                "score": _number((metrics.get("score") or {}).get("total")),
                "labels": "  ".join(run_labels),
                "alarm": any(labels.is_alarm(label) for label in run_labels),
                "test_return": _number(test.get("total_return")),
                "test_sharpe": _number(test.get("sharpe")),
                "test_max_drawdown": _number(test.get("max_drawdown")),
                "valid_sharpe": _number(valid.get("sharpe")),
                "objective": _number(metrics.get("objective")),
                "duration_min": _number(run.get("duration_seconds")) / 60.0,
                "backtests": _number(run.get("backtests")),
                "cost_usd": _number(telemetry.get("equivalent_cost_usd")),
                "tokens": float(sum(tokens.values())) if tokens else math.nan,
            },
        )
    columns = [
        "name", "participant", "run", "baseline", "evaluated", "score", "labels", "alarm", "test_return",
        "test_sharpe", "test_max_drawdown", "valid_sharpe", "objective", "duration_min", "backtests", "cost_usd", "tokens",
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
    path = Path(directory) / "room" / relative
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")[:limit]
