"""Tests of the room commands: create, start, freeze, and the time rules."""

from __future__ import annotations

import hashlib
import json
import os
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
from arena.rooms.rooms import passing_snapshots
from arena.rooms.rooms import prompt_path
from arena.rooms.rooms import room_name
from arena.rooms.rooms import seconds_left
from arena.rooms.rooms import start_prompt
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


def add_backtest(room: Path, number: int, at: datetime, ok: bool, code: str, by_platform: bool = True) -> None:
    """Write the record and the snapshot that ``arena backtest`` leaves for a room.

    The command writes them into the records of the platform and into ``logs/`` in the
    room. With ``by_platform=False``, the files are only in the room: the contestant
    model wrote them by hand.
    """
    record = {
        "number": number,
        "utc": at.isoformat(),
        "ok": ok,
        "elapsed_seconds": 10.0,
        "strategy_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
    }
    directories = [room / "logs"]
    if by_platform:
        directories.append(room.parent / ".arena" / f"{room.name}.logs")
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"backtest_{number:04d}.json").write_text(json.dumps(record), encoding="utf-8")
        snapshot = directory / f"strategy_{number:04d}.py"
        snapshot.write_text(code, encoding="utf-8")
        # The platform writes the snapshot when the backtest ends: 10 seconds after its start.
        os.utime(snapshot, (at.timestamp() + 10, at.timestamp() + 10))


def read_run(result: Path) -> dict:
    return json.loads((result / "run.json").read_text(encoding="utf-8"))


def test_room_name() -> None:
    # The effort level is not in the name.
    assert room_name("Claude Code", "claude-fable-5.2", 2) == "claude-code-claude-fable-5.2__run2"
    assert room_name("codex", "gpt/x", 1) == "codex-gpt-x__run1"
    # The name of a contestant from models.yaml replaces the tool and the model.
    assert room_name("claude-code", "Fable 5.2", 1, contestant="claude-fable-5.2") == "claude-fable-5.2__run1"


def test_create_writes_the_template_and_the_record(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)

    # The effort level "high" is in the record, not in the name of the directory.
    assert room == paths.rooms_root / "crypto_cta_v1" / "claude-code-claude-x__run1"
    names = sorted(path.name for path in room.iterdir())
    assert names == [
        ".claude", ".codex", ".gemini", "GOAL.md", "README_FOR_MODEL.md", "arena", "logs", "room.json", "strategy.py",
    ]  # fmt: skip
    # The settings files of the AI tools turn off the web tools.
    claude = json.loads((room / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert {"WebFetch", "WebSearch"} <= set(claude["permissions"]["deny"])
    # A session of the desktop app also gets tools of connected servers, for example a browser.
    assert {"mcp__*", "mcp__Claude_Browser", "mcp__computer-use", "mcp__terminal"} <= set(claude["permissions"]["deny"])
    assert 'web_search = "disabled"' in (room / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "google_web_search" in (room / ".gemini" / "settings.json").read_text(encoding="utf-8")
    assert (room / "arena").stat().st_mode & 0o111  # the start script can run

    goal = (room / "GOAL.md").read_text(encoding="utf-8")
    assert "$" not in goal  # all the template values are there
    assert "2022-01-01 到 2024-06-30" in goal and "2024-07-01 到 2025-06-30" in goal
    assert "CTA 策略" in goal and "60 分钟" in goal
    assert "每一段回测最多运行 20 分钟" in goal  # the time limit of the final evaluation

    # The start prompt names the directory of this room. The platform keeps a copy that is not in the room.
    prompt = start_prompt(room)
    assert f"你的运行文件夹是 `{room}`" in prompt and "$" not in prompt
    assert prompt_path(paths, room).read_text(encoding="utf-8").strip() == prompt
    assert room not in prompt_path(paths, room).parents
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


def test_a_late_freeze_of_a_run_that_ended_in_time_uses_strategy_py(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)

    def frozen_run(number: int, last_message: float, last_change: float) -> dict:
        room = new_room(paths, run=number)
        start_room(paths, room, now=T0)
        add_backtest(room, 1, minutes(20), ok=True, code="VERSION = 1\n")
        (room / "strategy.py").write_text("VERSION = 2  # the last change, without a backtest\n", encoding="utf-8")
        os.utime(room / "strategy.py", (minutes(last_change).timestamp(),) * 2)
        records = [
            {
                "type": "assistant",
                "cwd": str(room),
                "timestamp": moment.isoformat().replace("+00:00", "Z"),
                "message": {"id": f"m{index}", "model": "claude-x", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": []},
            }
            for index, moment in enumerate([T0, minutes(last_message)])
        ]
        log = tmp_path / f"session_{number}.jsonl"
        log.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
        # The operator freezes the room the next morning.
        return read_run(freeze_room(paths, room, session_logs=[log], now=minutes(600)))

    in_time = frozen_run(1, last_message=30, last_change=25)
    assert in_time["final_strategy"] == "strategy.py" and in_time["labels"] == []
    assert (in_time["finished_utc"], in_time["duration_seconds"]) == (minutes(30).isoformat(), 1800)
    # The session continued after the deadline.
    late = frozen_run(2, last_message=70, last_change=25)
    assert late["final_strategy"] == "logs/strategy_0001.py" and late["labels"] == [labels.TIMEOUT]
    # The session ended in time, but a process changed the strategy after the deadline.
    changed = frozen_run(3, last_message=30, last_change=65)
    assert changed["final_strategy"] == "logs/strategy_0001.py" and changed["labels"] == [labels.TIMEOUT]
    assert changed["duration_seconds"] == 3900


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
    records = [
        # A record of the AI tool itself. It names web tools, but it is not an action of the model.
        {"type": "attachment", "attachment": {"tools": ["WebSearch", "WebFetch"], "hint": "pip install x"}},
        {
            "type": "assistant",
            "cwd": str(room),
            "timestamp": "2026-12-24T09:10:00Z",
            "message": {
                "id": "m1",
                "model": "claude-x",
                "usage": {"input_tokens": 10, "output_tokens": 5},
                "content": [{"type": "tool_use", "name": "Bash", "input": {"command": f"ls {paths.sealed_root}"}}],
            },
        },
    ]
    session.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    result = freeze_room(paths, room, session_logs=[session], now=minutes(30))
    run = read_run(result)

    assert run["labels"] == [labels.OUT_OF_LIMITS]
    assert sorted((hit["source"], hit["rule"]) for hit in run["scan_hits"]) == [
        ("get.sh", "network command"),
        ("session_log/01_session.jsonl:2", "out-of-sample data"),
    ]
    assert (result / "session_log" / "01_session.jsonl").is_file()
    assert run["telemetry"]["status"] == "ok"
    assert run["telemetry"]["tokens"] == {"input": 10, "cache_read": 0, "cache_write": 0, "cache_write_1h": 0, "output": 5}


def test_freeze_reports_a_session_that_did_not_work_in_the_room(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    session = tmp_path / "session.jsonl"
    record = {
        "type": "assistant",
        "cwd": str(tmp_path / "some_other_project"),
        "message": {"id": "m1", "content": [{"type": "text", "text": "hello"}]},
    }
    session.write_text(json.dumps(record) + "\n", encoding="utf-8")

    run = read_run(freeze_room(paths, room, session_logs=[session], now=minutes(30)))
    assert run["labels"] == [labels.OUT_OF_LIMITS]
    assert [hit["rule"] for hit in run["scan_hits"]] == ["session out of the room"]
    assert run["telemetry"]["work_directories"] == [str(tmp_path / "some_other_project")]


def test_freeze_without_a_session_log_has_no_telemetry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "no_claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "no_codex"))
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)

    run = read_run(freeze_room(paths, room, now=minutes(30)))
    assert run["telemetry"] == {"status": "unavailable"}
    assert run["labels"] == []


def test_only_complete_and_true_backtest_records_count(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    logs = room / "logs"
    add_backtest(room, 1, minutes(10), ok=True, code="GOOD = 1\n")
    # Files that the contestant model wrote by hand, in the same directory.
    (logs / "backtest_notes.json").write_text('{"ok": true}', encoding="utf-8")  # no number
    (logs / "backtest_0002.json").write_text('{"ok": true}', encoding="utf-8")  # no start time
    (logs / "strategy_0002.py").write_text("X = 2\n", encoding="utf-8")
    (logs / "backtest_0003.json").write_text("[1, 2, 3]", encoding="utf-8")  # not a record
    (logs / "backtest_0004.json").write_text("not json", encoding="utf-8")
    add_backtest(room, 5, minutes(20), ok=True, code="CHANGED = 1\n")
    (logs / "strategy_0005.py").write_text("CHANGED = 2  # not the text that ran\n", encoding="utf-8")

    assert passing_snapshots(room) == ["logs/strategy_0001.py"]
    assert passing_snapshots(room, before=minutes(60)) == ["logs/strategy_0001.py"]


def test_a_snapshot_that_is_newer_than_its_backtest_does_not_count(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    add_backtest(room, 1, minutes(30), ok=True, code="REAL = 1\n")
    # After the deadline, the model writes a record with an early start time and a new strategy.
    add_backtest(room, 2, minutes(55), ok=True, code="LATE = 1\n", by_platform=False)
    late = minutes(75).timestamp()
    os.utime(room / "logs" / "strategy_0002.py", (late, late))

    # The file time alone already shows that the snapshot is not from that backtest.
    assert passing_snapshots(room, before=minutes(60)) == ["logs/strategy_0001.py"]
    # The platform has no record of the second backtest. Thus the freeze also reports it.
    run = read_run(freeze_room(paths, room, now=minutes(80)))
    assert run["final_strategy"] == "logs/strategy_0001.py"
    assert run["labels"] == [labels.TIMEOUT, labels.OUT_OF_LIMITS]
    assert sorted(hit["source"] for hit in run["scan_hits"]) == ["logs/backtest_0002.json", "logs/strategy_0002.py"]


def test_a_failed_freeze_leaves_nothing_and_a_new_freeze_is_possible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from arena.rooms import rooms

    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    result = paths.results_root / "crypto_cta_v1" / room.name

    with pytest.raises(RoomError, match="session log does not exist"):
        freeze_room(paths, room, session_logs=[tmp_path / "wrong_name.jsonl"], now=minutes(30))
    assert not result.exists()

    # A failure after the copy also removes the result directory.
    def broken_scan(*_arguments: object) -> None:
        raise OSError("the scan failed")

    with monkeypatch.context() as patched:
        patched.setattr(rooms, "scan_frozen", broken_scan)
        with pytest.raises(OSError, match="the scan failed"):
            freeze_room(paths, room, now=minutes(30))
    assert not result.exists()

    assert read_run(freeze_room(paths, room, now=minutes(31)))["final_strategy"] == "strategy.py"


def test_tool_settings_are_not_a_hit_but_a_change_to_them_is(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = new_room(paths)
    start_room(paths, room, now=T0)
    # The settings files name the web tools. As the platform wrote them, they are not a hit.
    assert read_run(freeze_room(paths, room, now=minutes(10)))["labels"] == []

    second = new_room(paths, run=2)
    start_room(paths, second, now=T0)
    (second / ".claude" / "settings.json").write_text("{}", encoding="utf-8")  # the web tools are back
    (second / ".gemini" / "settings.json").unlink()
    run = read_run(freeze_room(paths, second, now=minutes(10)))

    assert run["labels"] == [labels.OUT_OF_LIMITS]
    assert sorted((hit["source"], hit["rule"]) for hit in run["scan_hits"]) == [
        (".claude/settings.json", "tool settings changed"),
        (".gemini/settings.json", "tool settings changed"),
    ]
