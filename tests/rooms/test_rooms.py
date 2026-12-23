"""Tests of the room commands: create, start, freeze, and the time rules."""

from __future__ import annotations

import json
from datetime import UTC
from datetime import datetime
from datetime import timedelta
from pathlib import Path

import pytest

from arena.challenge import load_challenge
from arena.config import Paths
from arena.judge import labels
from arena.rooms.rooms import RoomError
from arena.rooms.rooms import create_room
from arena.rooms.rooms import freeze_room
from arena.rooms.rooms import room_name
from arena.rooms.rooms import seconds_left
from arena.rooms.rooms import start_room

T0 = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
CHALLENGE = load_challenge("crypto_cta_v1")


def minutes(count: float) -> datetime:
    return T0 + timedelta(minutes=count)


def make_paths(tmp_path: Path) -> Paths:
    return Paths(
        data_root=tmp_path / "quant_arena_data",
        sealed_root=tmp_path / "quant_arena_sealed",
        rooms_root=tmp_path / "quant_arena_rooms",
        results_root=tmp_path / "quant_arena_results",
    )


def new_room(paths: Paths, run: int = 1, tool: str = "Claude Code") -> Path:
    return create_room(CHALLENGE, paths, tool=tool, model="claude-x", effort="high", run=run, offline=True, now=T0)


def add_backtest(room: Path, number: int, at: datetime, ok: bool, code: str) -> None:
    """Write the record and the snapshot that ``arena backtest`` leaves in a room."""
    record = {"number": number, "utc": at.isoformat(), "ok": ok}
    (room / "logs" / f"backtest_{number:04d}.json").write_text(json.dumps(record), encoding="utf-8")
    (room / "logs" / f"strategy_{number:04d}.py").write_text(code, encoding="utf-8")


def read_run(result: Path) -> dict:
    return json.loads((result / "run.json").read_text(encoding="utf-8"))


def test_room_name() -> None:
    assert room_name("Claude Code", "claude-fable-5.2", "high", 2) == "claude-code-claude-fable-5.2-high__run2"
    assert room_name("codex", "gpt/x", "", 1) == "codex-gpt-x__run1"


def test_create_writes_the_template_and_the_record(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)

    assert room == paths.rooms_root / "crypto_cta_v1" / "claude-code-claude-x-high__run1"
    names = sorted(path.name for path in room.iterdir())
    assert names == ["GOAL.md", "README_FOR_MODEL.md", "arena", "logs", "room.json", "strategy.py"]
    assert (room / "arena").stat().st_mode & 0o111  # the start script can run

    goal = (room / "GOAL.md").read_text(encoding="utf-8")
    assert "$" not in goal  # all the template values are there
    assert "2022-01-01 到 2024-06-30" in goal and "2024-07-01 到 2025-06-30" in goal
    assert "CTA 策略" in goal and "60 分钟" in goal
    # The room does not tell the model where the out-of-sample data is, or when it starts and ends.
    for text in (goal, (room / "README_FOR_MODEL.md").read_text(encoding="utf-8")):
        assert "sealed" not in text and "2026" not in text and "2025-07" not in text

    record = json.loads((room / "room.json").read_text(encoding="utf-8"))
    assert record["tool"] == "Claude Code" and record["offline_declared"] is True
    assert record["verified"] is False and record["started_utc"] is None

    with pytest.raises(RoomError, match="exists already"):
        new_room(paths)


def test_all_the_rooms_of_a_challenge_are_the_same_before_the_start(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    first = json.loads((new_room(paths, run=1) / "room.json").read_text(encoding="utf-8"))
    second = json.loads((new_room(paths, run=1, tool="codex") / "room.json").read_text(encoding="utf-8"))
    assert first["template_sha256"] == second["template_sha256"]


def test_start_sets_the_deadline_and_the_time_runs_down(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    with pytest.raises(RoomError, match="did not start"):
        seconds_left(paths, room, now=T0)

    record = start_room(paths, room, now=minutes(5))
    assert record["deadline_utc"] == minutes(65).isoformat()
    assert seconds_left(paths, room, now=minutes(15)) == 50 * 60
    assert seconds_left(paths, room, now=minutes(66)) == -60
    with pytest.raises(RoomError, match="started already"):
        start_room(paths, room, now=minutes(6))


def test_the_model_cannot_get_more_time_with_a_change_to_room_json(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)

    copy = json.loads((room / "room.json").read_text(encoding="utf-8"))
    copy["deadline_utc"] = minutes(600).isoformat()
    (room / "room.json").write_text(json.dumps(copy), encoding="utf-8")

    # The timing uses the record of the platform, which is not in the room.
    assert seconds_left(paths, room, now=minutes(59)) == 60
    run = read_run(freeze_room(paths, room, now=minutes(59)))
    assert labels.OUT_OF_LIMITS in run["labels"]
    assert run["scan_hits"][0]["rule"] == "room record changed"


def test_freeze_in_time_uses_strategy_py(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    add_backtest(room, 1, minutes(10), ok=True, code="A = 1\n")
    (room / "design.md").write_text("设计\n", encoding="utf-8")

    result = freeze_room(paths, room, now=minutes(40))
    run = read_run(result)

    assert result == paths.results_root / "crypto_cta_v1" / room.name
    assert (result / "room" / "design.md").read_text(encoding="utf-8") == "设计\n"
    assert run["final_strategy"] == "strategy.py"
    assert run["labels"] == []
    assert (run["duration_seconds"], run["backtests"], run["backtests_passed"]) == (2400, 1, 1)
    assert run["evaluated"] is False and len(run["room_sha256"]) == 64
    with pytest.raises(RoomError, match="frozen"):
        freeze_room(paths, room, now=minutes(41))


def test_late_freeze_uses_the_last_passing_snapshot_before_the_deadline(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    add_backtest(room, 1, minutes(20), ok=True, code="VERSION = 1\n")
    add_backtest(room, 2, minutes(50), ok=True, code="VERSION = 2\n")
    add_backtest(room, 3, minutes(55), ok=False, code="VERSION = 3  # this backtest failed\n")
    add_backtest(room, 4, minutes(61), ok=True, code="VERSION = 4  # after the deadline\n")

    run = read_run(freeze_room(paths, room, interrupted=True, now=minutes(75)))

    assert run["final_strategy"] == "logs/strategy_0002.py"
    assert run["labels"] == [labels.TIMEOUT, labels.INTERRUPTED]


def test_late_freeze_without_a_passing_snapshot_has_no_final_strategy(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    add_backtest(room, 1, minutes(30), ok=False, code="broken\n")

    run = read_run(freeze_room(paths, room, now=minutes(90)))
    assert run["final_strategy"] is None
    assert run["labels"] == [labels.TIMEOUT]


def test_freeze_scans_the_room_and_the_session_logs(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    (room / "notes.md").write_text(f"my own room: {room}\n", encoding="utf-8")  # not a hit
    (room / "get.sh").write_text("wget https://example.com/data.zip\n", encoding="utf-8")
    session = tmp_path / "session.jsonl"
    session.write_text(f'{{"command": "ls {paths.sealed_root}"}}\n', encoding="utf-8")

    result = freeze_room(paths, room, session_logs=[session], now=minutes(30))
    run = read_run(result)

    assert run["labels"] == [labels.OUT_OF_LIMITS]
    assert sorted((hit["source"], hit["rule"]) for hit in run["scan_hits"]) == [
        ("get.sh", "network command"),
        ("session_log/session.jsonl", "out-of-sample data"),
    ]
    assert (result / "session_log" / "session.jsonl").is_file()
