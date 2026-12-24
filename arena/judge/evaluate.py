"""The final evaluation of frozen runs.

The evaluation reads only the result directory of a run. It runs the frozen strategy
again on the train segment, the validation segment, and the out-of-sample segment.
Each segment starts without a position. A contestant model never gets these results.
"""

from __future__ import annotations

import json
import math
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC
from datetime import datetime
from pathlib import Path

import numpy as np

import arena
from arena.challenge import Challenge
from arena.config import REPO_ROOT
from arena.config import Paths
from arena.engine.nautilus_ext.export import BacktestOutput
from arena.engine.nautilus_ext.export import write_output
from arena.engine.runner import benchmark_returns
from arena.engine.runner import load_market_data
from arena.engine.runner import run_backtest
from arena.engine.template import StrategyError
from arena.judge import labels
from arena.judge.audit import audit
from arena.judge.audit import daily_returns
from arena.judge.check import check_deliverables
from arena.judge.check import scan_data_access
from arena.judge.check import scan_date_literals
from arena.judge.check import scan_libraries
from arena.judge.metrics import compute_metrics
from arena.judge.metrics import development_objective
from arena.judge.scoring import SCORING_VERSION
from arena.judge.scoring import score
from arena.rooms.rooms import passing_snapshots
from arena.rooms.rooms import scan_frozen

BASELINES = {
    "flat": REPO_ROOT / "baselines" / "flat.py",
    "equal_weight": REPO_ROOT / "baselines" / "equal_weight.py",
    "example": REPO_ROOT / "room_template" / "strategy.py",
}
BASELINE_PREFIX = "_baseline_"


def _clean(value: object) -> object:
    """Replace the numbers that JSON cannot contain (NaN, infinity) with null."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if isinstance(value, np.generic):
        return _clean(value.item())
    return value


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(_clean(value), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare_baseline(challenge: Challenge, paths: Paths, name: str) -> Path:
    """Make the result directory of a baseline strategy. Return it."""
    result = paths.results_root / challenge.id / f"{BASELINE_PREFIX}{name}"
    room = result / "room"
    room.mkdir(parents=True, exist_ok=True)
    (room / "strategy.py").write_bytes(BASELINES[name].read_bytes())
    if not (result / "run.json").is_file():
        _write_json(
            result / "run.json",
            {
                "challenge": challenge.id,
                "name": result.name,
                "baseline": True,
                "tool": "baseline",
                "model": name,
                "effort": "",
                "run": 0,
                "backtests": 0,
                "final_strategy": "strategy.py",
                "labels": [],
                "scan_hits": [],
                "evaluated": False,
            },
        )
    return result


def _candidates(run: dict, room: Path) -> list[tuple[str, bytes]]:
    """Return the strategy texts to try: the final strategy, then the older snapshots that passed."""
    deadline = datetime.fromisoformat(run["deadline_utc"]) if run.get("deadline_utc") else None
    names = [run["final_strategy"]] if run.get("final_strategy") else []
    names += [name for name in passing_snapshots(room, before=deadline) if name not in names]
    return [(name, (room / name).read_bytes()) for name in names if (room / name).is_file()]


def _trial_sharpes(room: Path) -> list[float]:
    """Return the validation Sharpe ratio of each backtest that the contestant model ran."""
    values = []
    for log in sorted((room / "logs").glob("backtest_*.json")):
        try:
            sharpe = json.loads(log.read_text(encoding="utf-8"))["segments"]["valid"]["sharpe"]
        except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(sharpe, (int, float)):
            values.append(float(sharpe))
    return values


def _skip_links(directory: str, names: list[str]) -> list[str]:
    return [name for name in names if (Path(directory) / name).is_symlink()]


def _run_in_copy(room: Path, challenge: Challenge, paths: Paths, period: str, source: bytes, **options: object) -> BacktestOutput:
    """Run one backtest in a new copy of the frozen room, then remove the copy.

    The strategy can write files into its work directory. With a new copy for each run,
    the frozen snapshot does not change, and one run cannot leave files for the subsequent
    run. The copy has no symbolic links, thus a link cannot give data from out of the room.
    """
    with tempfile.TemporaryDirectory(prefix="arena_evaluate_") as temporary:
        copy = Path(temporary) / "room"
        shutil.copytree(room, copy, symlinks=True, ignore=_skip_links)
        return run_backtest(
            challenge,
            paths,
            copy / "strategy.py",
            period,
            strategy_source=source,
            time_limit_seconds=challenge.evaluate_backtest_minutes * 60,
            **options,
        )


def _same(first: BacktestOutput, second: BacktestOutput) -> bool:
    return np.array_equal(first.equity["equity"].to_numpy(), second.equity["equity"].to_numpy()) and np.array_equal(
        first.fills["quantity"].to_numpy(),
        second.fills["quantity"].to_numpy(),
    )


def evaluate_run(
    challenge: Challenge,
    paths: Paths,
    result: Path,
    *,
    force: bool = False,
    log: Callable[[str], None] = print,
) -> dict:
    """Evaluate one frozen run and write its result files. Return the new ``run.json``."""
    run = json.loads((result / "run.json").read_text(encoding="utf-8"))
    if run.get("evaluated") and not force:
        return run
    room = result / "room"
    # The labels from the freeze step stay. The labels of the evaluation are new each time.
    run.setdefault("freeze_labels", list(run.get("labels", [])))
    found = set(run["freeze_labels"])
    if not run.get("baseline"):
        # Scan again with the current rules. The scan reads only the frozen files.
        original_room = paths.rooms_root / challenge.id / run["name"]
        changed = bool(run.get("room_record_changed")) or any(
            hit.get("rule") == "room record changed" for hit in run.get("scan_hits", [])
        )
        hits, telemetry, logs = scan_frozen(paths, result, original_room, changed, run.get("tool_settings"))
        run.update(scan_hits=[hit.__dict__ for hit in hits], telemetry=telemetry, session_logs=logs)
        found.discard(labels.OUT_OF_LIMITS)
        if hits:
            found.add(labels.OUT_OF_LIMITS)

    outputs: dict[str, BacktestOutput] = {}
    errors = []
    used = None
    used_source = None
    candidates = _candidates(run, room)
    for index, (name, source) in enumerate(candidates):
        try:
            runs = {
                "valid": _run_in_copy(room, challenge, paths, "valid", source),
                "valid_again": _run_in_copy(room, challenge, paths, "valid", source),
                "valid_double_cost": _run_in_copy(room, challenge, paths, "valid", source, cost_multiplier=2),
                "train": _run_in_copy(room, challenge, paths, "train", source),
                "test": _run_in_copy(
                    room,
                    challenge,
                    paths,
                    "test",
                    source,
                    allow_sealed=True,
                    tearsheet_path=result / "tearsheet.html",
                ),
            }
        except StrategyError as error:
            errors.append({"strategy": name, "error": str(error).splitlines()[0]})
            log(f"    {name} cannot run: {errors[-1]['error']}")
            continue
        outputs, used, used_source = runs, name, source
        if index > 0:
            found.add(labels.FALLBACK)
        break

    checks = {"deliverables": check_deliverables(room) if not run.get("baseline") else []}
    record: dict[str, object] = {"scoring_version": SCORING_VERSION, "kind": challenge.kind}
    if used is None:
        found.add(labels.NOT_RUNNABLE)
        record.update(segments={}, score={"scoring_version": SCORING_VERSION, "total": 0.0, "dimensions": {}, "items": {}})
    else:
        checks["libraries"] = scan_libraries(room, used_source)
        checks["data_access"] = scan_data_access(room, paths, used_source)
        checks["date_literals"] = scan_date_literals(room, challenge.date_literal_threshold, used_source)
        if checks["libraries"]:
            found.add(labels.OUT_OF_LIMITS)
        if checks["data_access"]:
            found.add(labels.LOOK_AHEAD)
        if checks["date_literals"]:
            found.add(labels.DATE_LITERAL)
        if not _same(outputs["valid"], outputs["valid_again"]):
            found.add(labels.NOT_REPRODUCIBLE)

        dev = load_market_data(challenge, paths)
        full = load_market_data(challenge, paths, with_sealed=True)
        benchmarks = {
            name: benchmark_returns(full if name == "test" else dev, outputs[name].start_ns, outputs[name].end_ns)
            for name in ("train", "valid", "test")
        }
        segments = {name: compute_metrics(outputs[name], benchmarks[name]) for name in ("train", "valid", "test")}
        double_cost = compute_metrics(outputs["valid_double_cost"], benchmarks["valid"])
        test = segments["test"]
        from_metrics = labels.metric_labels(challenge.kind, test, bool(outputs["test"].stats["busted"]))
        found.update(from_metrics)

        record.update(
            segments=segments,
            objective=development_objective(segments["train"]["sharpe"], segments["valid"]["sharpe"]),
            score=score(
                challenge.kind,
                test,
                segments["valid"]["sharpe"],
                low_activity=labels.LOW_ACTIVITY in from_metrics,
            ),
            audit=audit(
                outputs["test"],
                test,
                benchmarks["test"],
                valid_sharpe=segments["valid"]["sharpe"],
                valid_sharpe_double_cost=double_cost["sharpe"],
                trials=max(1, int(run.get("backtests", 0))),
                trial_sharpes=_trial_sharpes(room),
                valid_returns=daily_returns(outputs["valid"]),
            ),
            stats={name: outputs[name].stats for name in ("train", "valid", "test")},
            declared={"rebalance_interval": outputs["test"].interval, "lookback_bars": outputs["test"].lookback_bars},
        )
        for name in ("train", "valid", "test"):
            write_output(outputs[name], result / "segments" / name)

    _write_json(result / "metrics.json", record)
    run.update(
        labels=labels.finish(found),
        evaluated=True,
        evaluated_utc=datetime.now(UTC).isoformat(timespec="seconds"),
        scoring_version=SCORING_VERSION,
        platform_version=arena.__version__,
        used_strategy=used,
        strategy_errors=errors,
        checks=checks,
        total_score=record["score"]["total"],
    )
    _write_json(result / "run.json", run)
    return run


def evaluate_challenge(
    challenge: Challenge,
    paths: Paths,
    *,
    names: list[str] | None = None,
    force: bool = False,
    baselines: bool = True,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """Evaluate the frozen runs of a challenge, and the baselines. Return the new records."""
    root = paths.results_root / challenge.id
    if baselines and not names:
        for name in BASELINES:
            prepare_baseline(challenge, paths, name)
    results = sorted(path.parent for path in root.glob("*/run.json"))
    if names:
        results = [path for path in results if path.name in names]
        missing = sorted(set(names) - {path.name for path in results})
        if missing:
            raise FileNotFoundError(f"No frozen run with the name: {', '.join(missing)}")

    records = []
    for result in results:
        before = json.loads((result / "run.json").read_text(encoding="utf-8"))
        if before.get("evaluated") and not force:
            log(f"  {result.name}: evaluated already (use --force to do it again)")
            records.append(before)
            continue
        log(f"  {result.name}: evaluate")
        try:
            records.append(evaluate_run(challenge, paths, result, force=force, log=log))
        except Exception as error:  # noqa: BLE001  One bad run must not stop the other runs.
            message = f"{type(error).__name__}: {error}"
            log(f"    ERROR: the evaluation of {result.name} failed: {message}")
            records.append({**before, "evaluation_error": message})
    return records
