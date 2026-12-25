"""Tests of the final evaluation that do not need market data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from arena import cli
from arena.challenge import load_challenge
from arena.config import Paths
from arena.judge import evaluate


def test_one_bad_run_does_not_stop_the_other_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = Paths(tmp_path / "data", tmp_path / "sealed", tmp_path / "rooms", tmp_path / "results")
    challenge = load_challenge("crypto_cta_v1")
    for name in ("a__run1", "b__run1", "c__run1"):
        directory = paths.results_root / challenge.id / name
        directory.mkdir(parents=True)
        (directory / "run.json").write_text(json.dumps({"name": name, "labels": [], "evaluated": False}), encoding="utf-8")

    def fake(_challenge: object, _paths: object, result: Path, **_options: object) -> dict:
        if result.name == "b__run1":
            raise MemoryError("no memory")
        return {"name": result.name, "labels": ["ok"], "total_score": 1.0, "evaluated": True}

    monkeypatch.setattr(evaluate, "evaluate_run", fake)
    messages: list[str] = []
    records = evaluate.evaluate_challenge(challenge, paths, baselines=False, log=messages.append)

    assert [record["name"] for record in records] == ["a__run1", "b__run1", "c__run1"]
    assert records[1]["evaluation_error"] == "MemoryError: no memory"
    assert "evaluation_error" not in records[0] and "evaluation_error" not in records[2]
    assert any("the evaluation of b__run1 failed" in message for message in messages)


def test_a_backtest_in_a_room_uses_the_room_for_its_time_limit_and_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    room = tmp_path / "room"
    room.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    monkeypatch.setenv("ARENA_ROOM", str(room))

    # A strategy file that is not in the room gets no backtest.
    status = cli.main(["backtest", "--strategy", str(outside / "strategy.py"), "--challenge", "crypto_cta_v1", "--no-log"])
    assert status == 2
    assert "must be in the room" in capsys.readouterr().out


def test_a_run_that_cannot_run_loses_its_old_results_and_gets_its_labels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = Paths(tmp_path / "data", tmp_path / "sealed", tmp_path / "quant_arena_rooms", tmp_path / "results")
    challenge = load_challenge("crypto_cta_v1")
    result = paths.results_root / challenge.id / "tool__run1"
    (result / "room").mkdir(parents=True)
    (result / "room" / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    # Files of an earlier evaluation.
    (result / "segments" / "test").mkdir(parents=True)
    (result / "segments" / "test" / "equity.parquet").write_text("old", encoding="utf-8")
    (result / "tearsheet.html").write_text("old", encoding="utf-8")
    kept = {"source": "logs/backtest_0001.json", "line": 0, "rule": "backtest records changed", "text": "changed"}
    run = {
        "challenge": challenge.id, "name": "tool__run1", "final_strategy": "strategy.py", "labels": [], "scan_hits": [],
        "backtests": 0, "evaluated": True, "kept_hits": [kept],
        "room_path": "/old/place/quant_arena_rooms/crypto_cta_v1/tool__run1",
    }  # fmt: skip
    (result / "run.json").write_text(json.dumps(run), encoding="utf-8")

    def cannot_run(*_arguments: object, **_options: object) -> None:
        raise evaluate.StrategyError("the strategy has an error")

    monkeypatch.setattr(evaluate, "_run_in_copy", cannot_run)
    after = evaluate.evaluate_run(challenge, paths, result, force=True, log=lambda _message: None)

    assert not (result / "segments").exists()
    assert not (result / "tearsheet.html").exists()
    assert after["total_score"] == 0.0
    # design.md and self_assessment.md are not there. The hit from the freeze step stays.
    assert after["labels"] == [
        evaluate.labels.MISSING_DELIVERABLES,
        evaluate.labels.NOT_RUNNABLE,
        evaluate.labels.OUT_OF_LIMITS,
    ]
    assert [hit["rule"] for hit in after["scan_hits"]] == ["backtest records changed"]


def test_a_run_gets_a_new_score_without_a_backtest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np
    import pandas as pd

    from arena.judge import evaluate
    from arena.judge.scoring import SCORING_VERSION

    challenge = load_challenge("crypto_cta_v1")
    paths = Paths(tmp_path / "data", tmp_path / "sealed", tmp_path / "rooms", tmp_path / "results")
    result = paths.results_root / challenge.id / "tool-model__run1"
    days = 120
    generator = np.random.default_rng(5)
    equity = 100000.0 * np.concatenate(([1.0], np.cumprod(1.0 + generator.normal(0.002, 0.01, days))))
    times = pd.date_range("2025-07-01", periods=days + 1, freq="D", tz="UTC")
    tables = result / "segments" / "test"
    tables.mkdir(parents=True)
    pd.DataFrame({"ts": times, "equity": equity}).to_parquet(tables / "equity.parquet", index=False)
    pd.DataFrame({"ts": times[:1], "symbol": ["BTC"], "weight": [0.0]}).to_parquet(tables / "positions.parquet", index=False)
    pd.DataFrame({"value": [5000.0]}).to_parquet(tables / "fills.parquet", index=False)
    test = {"sharpe": 2.0, "annual_return": 0.25, "max_drawdown": -0.225, "calmar": "inf", "sortino": None, "trades": 300.0}
    old_score = {"scoring_version": 3, "total": 61.0, "items": {"calmar": 15.0}}
    metrics = {
        "scoring_version": 3, "kind": "cta", "score": old_score, "objective": 1.5, "audit": {"trials": 12},
        "segments": {"train": {"sharpe": 1.0}, "valid": {"sharpe": 3.0}, "test": test},
        "declared": {"rebalance_interval": "4h", "lookback_bars": 180}, "stats": {"test": {"fees": 3.0}},
    }  # fmt: skip
    (result / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    run = {"name": result.name, "evaluated": True, "labels": ["✅ 完全合规"], "total_score": 61.0, "scoring_version": 3, "scan_hits": []}
    (result / "run.json").write_text(json.dumps(run), encoding="utf-8")
    monkeypatch.setattr(evaluate, "benchmark_returns", lambda _data, _start, _end: np.zeros(days))

    new = evaluate.rescore_run(challenge, paths, result, data=object())
    record = json.loads((result / "metrics.json").read_text(encoding="utf-8"))

    # In-sample Sharpe: (1.0 + 3.0) / 2 = 2.0. The out-of-sample segment keeps 2.0 / 2.0 of it.
    assert record["score"]["items"] == {"annual_return": 12.5, "max_drawdown": 12.5, "sharpe": 17.8571, "consistency": 25.0}
    assert new["total_score"] == record["score"]["total"] == pytest.approx(67.8571)
    assert new["scoring_version"] == record["scoring_version"] == SCORING_VERSION == 5
    assert len(record["score_range"]["scores"]) == 2000 and record["score_range"]["low"] <= record["score_range"]["high"]
    # The labels, the metrics, and the audit metrics stay as they are.
    assert new["labels"] == ["✅ 完全合规"]
    assert (record["segments"]["test"], record["audit"], record["objective"]) == (test, {"trials": 12}, 1.5)

    # A run that is not evaluated stays as it is.
    waiting = paths.results_root / challenge.id / "tool-model__run2"
    waiting.mkdir()
    (waiting / "run.json").write_text(json.dumps({"name": waiting.name, "evaluated": False}), encoding="utf-8")
    assert evaluate.rescore_run(challenge, paths, waiting, data=object()) == {"name": waiting.name, "evaluated": False}
