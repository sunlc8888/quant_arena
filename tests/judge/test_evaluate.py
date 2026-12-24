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
