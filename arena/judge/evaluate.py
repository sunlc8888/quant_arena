"""The final evaluation of frozen runs.

The evaluation reads only the result directory of a run. It runs the frozen strategy
again on the train segment, the validation segment, and the out-of-sample segment.
Each segment starts without a position. A contestant model never gets these results.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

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
from arena.judge.check import reported_trials
from arena.judge.check import same_result
from arena.judge.check import scan_data_access
from arena.judge.check import scan_date_literals
from arena.judge.check import scan_instrument_names
from arena.judge.check import scan_libraries
from arena.judge.isolate import GRACE_SECONDS
from arena.judge.isolate import run_isolated
from arena.judge.metrics import compute_metrics
from arena.judge.metrics import development_objective
from arena.judge.resample import score_range
from arena.judge.scoring import SCORING_VERSION
from arena.judge.scoring import in_sample_sharpe
from arena.judge.scoring import score
from arena.rooms.rooms import effort_check
from arena.rooms.rooms import model_check
from arena.rooms.rooms import passing_snapshots
from arena.rooms.rooms import platform_files_of
from arena.rooms.rooms import scan_frozen
from arena.rooms.scan import Hit

BASELINES = {
    "flat": REPO_ROOT / "baselines" / "flat.py",
    "equal_weight": REPO_ROOT / "baselines" / "equal_weight.py",
    "example": REPO_ROOT / "room_template" / "strategy.py",
}
BASELINE_PREFIX = "_baseline_"


def _clean(value: object) -> object:
    """Replace the numbers that JSON cannot contain: NaN becomes null, infinity becomes the text "inf".

    The two are not the same. Infinity is the best value of a ratio, and NaN is no value.
    """
    if isinstance(value, float):
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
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
    return [(name, (room / name).read_bytes()) for name in names if _own_file(room, name)]


def _own_file(room: Path, name: str) -> bool:
    """Return True for a file of the frozen room that is not a link and not below a link."""
    path = room / name
    return path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(room.resolve())


def _skip_links(directory: str, names: list[str]) -> list[str]:
    return [name for name in names if (Path(directory) / name).is_symlink()]


def _run_in_copy(
    room: Path,
    challenge: Challenge,
    paths: Paths,
    period: str,
    source: bytes,
    *,
    isolate: bool = True,
    **options: object,
) -> BacktestOutput:
    """Run one backtest in a new copy of the frozen room, then remove the copy.

    The strategy can write files into its work directory. With a new copy for each run,
    the frozen snapshot does not change, and one run cannot leave files for the subsequent
    run. The copy has no symbolic links, thus a link cannot give data from out of the room.

    With ``isolate``, the backtest runs in a new Python process. The time limit in that
    process gives a clear error. If the process does not obey it, the parent stops the process.
    """
    limit = challenge.evaluate_backtest_minutes * 60
    with tempfile.TemporaryDirectory(prefix="arena_evaluate_") as temporary:
        copy = Path(temporary) / "room"
        shutil.copytree(room, copy, symlinks=True, ignore=_skip_links)
        arguments = (challenge, paths, copy / "strategy.py", period)
        options = {**options, "strategy_source": source, "time_limit_seconds": limit}
        if not isolate:
            return run_backtest(*arguments, **options)
        return run_isolated(run_backtest, *arguments, hard_limit_seconds=limit + GRACE_SECONDS, **options)


def evaluate_run(
    challenge: Challenge,
    paths: Paths,
    result: Path,
    *,
    force: bool = False,
    log: Callable[[str], None] = print,
    isolate: bool = True,
) -> dict:
    """Evaluate one frozen run and write its result files. Return the new ``run.json``.

    With ``isolate``, each backtest runs in a new Python process.
    """
    run = json.loads((result / "run.json").read_text(encoding="utf-8"))
    if run.get("evaluated") and not force:
        return run
    room = result / "room"
    # The labels from the freeze step stay. The labels of the evaluation are new each time.
    run.setdefault("freeze_labels", list(run.get("labels", [])))
    found = set(run["freeze_labels"])
    if not run.get("baseline"):
        # Scan again with the current rules. The scan reads only the frozen files.
        # The rooms root of today is possibly not the root at the time of the run.
        original_room = Path(run["room_path"]) if run.get("room_path") else paths.rooms_root / challenge.id / run["name"]
        changed = bool(run.get("room_record_changed")) or any(
            hit.get("rule") == "room record changed" for hit in run.get("scan_hits", [])
        )
        kept = [Hit(**hit) for hit in run.get("kept_hits", [])]
        hits, telemetry, logs = scan_frozen(paths, result, original_room, changed, platform_files_of(run), kept, run)
        run.update(scan_hits=[hit.__dict__ for hit in hits], telemetry=telemetry, session_logs=logs)
        found.discard(labels.OUT_OF_LIMITS)
        if hits:
            found.add(labels.OUT_OF_LIMITS)
        run["model_check"] = model_check(run, telemetry)
        found.discard(labels.MODEL_MISMATCH)
        if run["model_check"]:
            found.add(labels.MODEL_MISMATCH)
        run["effort_check"] = effort_check(run, telemetry)
        found.discard(labels.EFFORT_MISMATCH)
        if run["effort_check"]:
            found.add(labels.EFFORT_MISMATCH)

    outputs: dict[str, BacktestOutput] = {}
    errors = []
    used = None
    used_source = None
    candidates = _candidates(run, room)
    # The new report goes to this file first. Thus a failure does not leave half of a report.
    new_tearsheet = result / "tearsheet.new.html"
    for index, (name, source) in enumerate(candidates):
        new_tearsheet.unlink(missing_ok=True)
        try:
            runs = {
                "valid": _run_in_copy(room, challenge, paths, "valid", source, isolate=isolate),
                "valid_again": _run_in_copy(room, challenge, paths, "valid", source, isolate=isolate),
                "valid_double_cost": _run_in_copy(room, challenge, paths, "valid", source, isolate=isolate, cost_multiplier=2),
                "train": _run_in_copy(room, challenge, paths, "train", source, isolate=isolate),
                "test": _run_in_copy(
                    room,
                    challenge,
                    paths,
                    "test",
                    source,
                    isolate=isolate,
                    allow_sealed=True,
                    tearsheet_path=new_tearsheet,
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
    if checks["deliverables"]:
        found.add(labels.MISSING_DELIVERABLES)
    # The results of an earlier evaluation are not valid after this one.
    shutil.rmtree(result / "segments", ignore_errors=True)
    (result / "tearsheet.html").unlink(missing_ok=True)
    record: dict[str, object] = {"scoring_version": SCORING_VERSION, "kind": challenge.kind}
    if used is None:
        new_tearsheet.unlink(missing_ok=True)
        found.add(labels.NOT_RUNNABLE)
        record.update(segments={}, score={"scoring_version": SCORING_VERSION, "total": 0.0, "items": {}})
    else:
        if new_tearsheet.is_file():
            os.replace(new_tearsheet, result / "tearsheet.html")
        try:
            checks["libraries"] = scan_libraries(room, used_source)
            checks["data_access"] = scan_data_access(room, paths, used_source)
            checks["date_literals"] = scan_date_literals(room, challenge.date_literal_threshold, used_source)
            checks["instrument_names"] = scan_instrument_names(room, challenge.symbols, used_source)
        except SyntaxError as error:
            # Python ran this code, but the scan cannot read all of it. Thus the platform cannot examine it.
            checks["unreadable_code"] = [f"{Path(error.filename or '').name} line {error.lineno}: {error.msg}"]
            found.add(labels.OUT_OF_LIMITS)
        if checks.get("libraries"):
            found.add(labels.OUT_OF_LIMITS)
        if checks.get("data_access"):
            found.add(labels.LOOK_AHEAD)
        if checks.get("date_literals"):
            found.add(labels.DATE_LITERAL)
        if checks.get("instrument_names"):
            found.add(labels.INSTRUMENT_LITERAL)
        if not same_result(outputs["valid"], outputs["valid_again"]):
            found.add(labels.NOT_REPRODUCIBLE)

        # The platform sees only its own backtests. The model gives the number of all its trials.
        platform_trials = int(run.get("backtests", 0))
        reported = None if run.get("baseline") else reported_trials(room)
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
        in_sample = in_sample_sharpe(segments["train"]["sharpe"], segments["valid"]["sharpe"])

        record.update(
            segments=segments,
            objective=development_objective(segments["train"]["sharpe"], segments["valid"]["sharpe"]),
            score=score(
                challenge.kind,
                test,
                in_sample,
                low_activity=labels.LOW_ACTIVITY in from_metrics,
            ),
            audit=audit(
                outputs["test"],
                test,
                benchmarks["test"],
                valid_sharpe=segments["valid"]["sharpe"],
                valid_sharpe_double_cost=double_cost["sharpe"],
                trials=max(1, platform_trials, reported or 0),
                valid_returns=daily_returns(outputs["valid"]),
            ),
            score_range=score_range(
                challenge.kind,
                outputs["test"],
                benchmarks["test"],
                test,
                in_sample,
                low_activity=labels.LOW_ACTIVITY in from_metrics,
            ),
            stats={name: outputs[name].stats for name in ("train", "valid", "test")},
            declared={"rebalance_interval": outputs["test"].interval, "lookback_bars": outputs["test"].lookback_bars},
        )
        record["audit"].update(trials_platform=platform_trials, trials_reported=reported)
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


def _number(value: object) -> float:
    """Return a metric from a result file as a number. This is the reverse of ``_clean``."""
    if isinstance(value, bool) or value is None:
        return math.nan
    if isinstance(value, (int, float)):
        return float(value)
    return {"inf": math.inf, "-inf": -math.inf}.get(str(value), math.nan)


def rescore_run(challenge: Challenge, paths: Paths, result: Path, data: object | None = None) -> dict:
    """Calculate the score of an evaluated run again from its saved tables. Return the new ``run.json``.

    The function runs no backtest and it does no scan. The metrics, the labels, and the
    audit metrics stay as they are. Only the score and the range of the score are new.
    Use it after a change of the scoring formula.
    """
    run = json.loads((result / "run.json").read_text(encoding="utf-8"))
    metrics_file = result / "metrics.json"
    if not run.get("evaluated") or not metrics_file.is_file():
        return run
    record = json.loads(metrics_file.read_text(encoding="utf-8"))
    if record.get("segments"):
        segments = {
            name: {key: _number(value) for key, value in record["segments"][name].items()}
            for name in ("train", "valid", "test")
        }
        tables = {name: pd.read_parquet(result / "segments" / "test" / f"{name}.parquet") for name in ("equity", "positions", "fills")}
        start_ns = int(pd.Timestamp(tables["equity"]["ts"].iloc[0]).value)
        end_ns = int(pd.Timestamp(tables["equity"]["ts"].iloc[-1]).value)
        declared = record.get("declared") or {}
        output = BacktestOutput(
            challenge_id=challenge.id,
            period="test",
            start_ns=start_ns,
            end_ns=end_ns,
            interval=str(declared.get("rebalance_interval", "")),
            lookback_bars=int(declared.get("lookback_bars") or 0),
            equity=tables["equity"],
            positions=tables["positions"],
            fills=tables["fills"],
            stats=(record.get("stats") or {}).get("test") or {},
        )
        data = data if data is not None else load_market_data(challenge, paths, with_sealed=True)
        low_activity = labels.LOW_ACTIVITY in (run.get("labels") or [])
        in_sample = in_sample_sharpe(segments["train"]["sharpe"], segments["valid"]["sharpe"])
        record["score"] = score(challenge.kind, segments["test"], in_sample, low_activity=low_activity)
        record["score_range"] = score_range(
            challenge.kind,
            output,
            benchmark_returns(data, start_ns, end_ns),
            segments["test"],
            in_sample,
            low_activity=low_activity,
        )
    else:
        # The strategy of this run cannot run. Its score is zero in each version of the formula.
        record["score"] = {"scoring_version": SCORING_VERSION, "total": 0.0, "items": {}}
    record["scoring_version"] = SCORING_VERSION
    _write_json(metrics_file, record)
    run.update(scoring_version=SCORING_VERSION, total_score=record["score"]["total"])
    _write_json(result / "run.json", run)
    return run


def rescore_challenge(challenge: Challenge, paths: Paths, log: Callable[[str], None] = print) -> list[dict]:
    """Calculate the score of all the evaluated runs of a challenge again, without a backtest."""
    root = paths.results_root / challenge.id
    data = load_market_data(challenge, paths, with_sealed=True)
    records = []
    for result in sorted(path.parent for path in root.glob("*/run.json")):
        before = json.loads((result / "run.json").read_text(encoding="utf-8"))
        if not before.get("evaluated"):
            log(f"  {result.name}: not evaluated, no score")
            continue
        run = rescore_run(challenge, paths, result, data)
        log(f"  {result.name}: {before.get('total_score')} -> {run['total_score']}")
        records.append(run)
    return records


def evaluate_challenge(
    challenge: Challenge,
    paths: Paths,
    *,
    names: list[str] | None = None,
    force: bool = False,
    baselines: bool = True,
    log: Callable[[str], None] = print,
    isolate: bool = True,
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
            records.append(evaluate_run(challenge, paths, result, force=force, log=log, isolate=isolate))
        except Exception as error:  # noqa: BLE001  One bad run must not stop the other runs.
            message = f"{type(error).__name__}: {error}"
            log(f"    ERROR: the evaluation of {result.name} failed: {message}")
            records.append({**before, "evaluation_error": message})
    return records
