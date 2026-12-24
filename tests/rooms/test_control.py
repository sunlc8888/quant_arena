"""Tests of the control of a room: the record of the platform, the start script, and the backtest records."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import UTC
from datetime import datetime
from datetime import timedelta
from pathlib import Path

import pytest

from arena import cli
from arena.challenge import load_challenge
from arena.config import Paths
from arena.judge import labels
from arena.rooms.rooms import RoomError
from arena.rooms.rooms import backtest_logs
from arena.rooms.rooms import create_room
from arena.rooms.rooms import find_room
from arena.rooms.rooms import freeze_room
from arena.rooms.rooms import logs_mirror
from arena.rooms.rooms import passing_snapshots
from arena.rooms.rooms import load_record
from arena.rooms.rooms import room_changes
from arena.rooms.rooms import scan_frozen
from arena.rooms.rooms import start_prompt
from arena.rooms.rooms import start_room
from arena.rooms.telemetry import session_time_range

CHALLENGE = load_challenge("crypto_cta_v1")
CODE = b"class Strategy:\n    pass\n"


@pytest.fixture
def paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """Four roots in a temporary directory, and a configuration file that the commands read."""
    base = tmp_path.resolve()
    roots = {f"{name}_root": base / f"quant_arena_{name}" for name in ("data", "sealed", "rooms", "results")}
    config = base / "arena.toml"
    config.write_text("[paths]\n" + "".join(f'{name} = "{root}"\n' for name, root in roots.items()), encoding="utf-8")
    monkeypatch.setenv("ARENA_CONFIG", str(config))
    return Paths(**roots)


def new_room(paths: Paths, started_minutes_ago: float | None = None, run: int = 1) -> Path:
    room = create_room(CHALLENGE, paths, tool="tool", model="model", effort="", run=run, offline=True)
    if started_minutes_ago is not None:
        start_room(paths, room, now=datetime.now(UTC) - timedelta(minutes=started_minutes_ago))
    return room


def in_room(monkeypatch: pytest.MonkeyPatch, room: Path, *arguments: str) -> int:
    """Run a command as the start script of a room runs it."""
    monkeypatch.chdir(room)
    monkeypatch.setenv("ARENA_ROOM", str(room))
    return cli.main(list(arguments))


def read_run(result: Path) -> dict:
    return json.loads((result / "run.json").read_text(encoding="utf-8"))


def hits_of(run: dict) -> list[tuple[str, str]]:
    return sorted((hit["source"], hit["rule"]) for hit in run["scan_hits"])


def test_a_sandbox_that_refuses_the_write_gives_a_clear_message(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    room = new_room(paths)

    def refuse(*_arguments: object) -> None:
        raise PermissionError(1, "Operation not permitted", str(paths.rooms_root / "c" / ".arena" / "x.json"))

    # The sandbox of an AI tool does not let the command write out of the room directory.
    with monkeypatch.context() as patch:
        patch.setattr("arena.rooms.rooms._write_record", refuse)
        assert in_room(patch, room, "check", "--no-backtest") == 2
    output = capsys.readouterr()
    text = output.out + output.err
    assert "the platform cannot write its records of this room" in text
    assert "this session must have full file access" in text and "Do not examine the platform" in text
    # The message gives no path of the platform and no error trace.
    assert str(paths.rooms_root) not in text and "Traceback" not in text
    assert load_record(paths, room)["started_utc"] is None

    # Out of a room, the error stays an error: the operator must see where it comes from.
    monkeypatch.delenv("ARENA_ROOM", raising=False)
    monkeypatch.setattr(cli, "_room_status", refuse)
    monkeypatch.setattr(cli, "build_parser", lambda: type("P", (), {"parse_args": lambda _s, _a: type("A", (), {"command": "room", "handler": refuse})()})())
    with pytest.raises(PermissionError):
        cli.main(["room", "status", "x"])


def test_the_time_limit_and_the_start_do_not_need_room_json(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    late = new_room(paths, started_minutes_ago=61)
    (late / "room.json").unlink()
    assert in_room(monkeypatch, late, "backtest") == 3
    assert "the time budget of this room is used" in capsys.readouterr().out

    # The first command starts the time. A damaged room.json does not prevent that.
    waiting = new_room(paths, run=2)
    (waiting / "room.json").write_text("not json", encoding="utf-8")
    in_room(monkeypatch, waiting, "check", "--no-backtest")
    output = capsys.readouterr().out
    assert "The time of this room starts now." in output and "Time left: " in output
    record = load_record(paths, waiting)
    assert record["started_by"] == "first command"
    assert record["changes_before_start"] == ["room.json is not the same as the record of the platform"]


def test_a_room_cannot_select_a_different_challenge(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    room = new_room(paths, started_minutes_ago=1)
    # A copy of the challenge file without costs would give better results.
    (room / "crypto_cta_v1.yaml").write_text("id: crypto_cta_v1\n", encoding="utf-8")

    assert in_room(monkeypatch, room, "backtest", "--challenge", "crypto_cta_v1.yaml") == 2
    assert "--challenge is not available in a room" in capsys.readouterr().out
    assert in_room(monkeypatch, room, "check", "--no-backtest", "--challenge", "crypto_neutral_v1") == 2
    assert "--challenge is not available in a room" in capsys.readouterr().out


def test_freeze_does_not_need_room_json(paths: Paths) -> None:
    room = new_room(paths, started_minutes_ago=5)
    (room / "room.json").unlink()

    assert find_room(paths, room.name) == room
    assert find_room(paths, room) == room
    run = read_run(freeze_room(paths, room))

    assert run["room_record_changed"] is True
    assert run["room_path"] == str(room)
    assert hits_of(run) == [("room.json", "room record changed")]
    assert run["labels"] == [labels.OUT_OF_LIMITS]


def test_a_changed_start_script_is_a_hit(paths: Paths) -> None:
    room = new_room(paths, started_minutes_ago=5)
    assert read_run(freeze_room(paths, room))["scan_hits"] == []

    second = new_room(paths, started_minutes_ago=5, run=2)
    # Without the variable ARENA_ROOM, the command is not in the room mode.
    (second / "arena").write_text('#!/bin/sh\nexec arena "$@"\n', encoding="utf-8")
    run = read_run(freeze_room(paths, second))

    assert hits_of(run) == [("arena", "start script changed")]
    assert run["labels"] == [labels.OUT_OF_LIMITS]


def test_the_backtest_records_of_the_platform_replace_those_of_the_room(paths: Paths) -> None:
    room = new_room(paths, started_minutes_ago=5)
    mirror = logs_mirror(paths, room)
    base = {"utc": datetime.now(UTC).isoformat(timespec="seconds"), "ok": True, "elapsed_seconds": 2.5}
    first = cli._write_backtest_log(room, CODE, dict(base), mirror)
    cli._write_backtest_log(room, CODE + b"# 2\n", dict(base), mirror)

    assert first == room / "logs" / "backtest_0001.json"
    assert first.read_bytes() == (mirror / "backtest_0001.json").read_bytes()
    assert mirror not in (room, *room.parents) and room not in mirror.parents

    # The model changes a record, removes a snapshot, and adds a record of its own.
    first.write_text(first.read_text(encoding="utf-8").replace("2.5", "0.1"), encoding="utf-8")
    (room / "logs" / "strategy_0002.py").unlink()
    (room / "logs" / "backtest_0009.json").write_text(json.dumps({**base, "number": 9}), encoding="utf-8")
    (room / "logs" / "strategy_0009.py").write_text("forged", encoding="utf-8")
    (room / "logs" / "backtest_notes.json").write_text("my notes", encoding="utf-8")  # not a record

    result = freeze_room(paths, room)
    run = read_run(result)
    frozen = result / "room" / "logs"

    assert hits_of(run) == [
        ("logs/backtest_0001.json", "backtest records changed"),
        ("logs/backtest_0009.json", "backtest records changed"),
        ("logs/strategy_0002.py", "backtest records changed"),
        ("logs/strategy_0009.py", "backtest records changed"),
    ]
    assert len(run["kept_hits"]) == 4
    assert sorted(path.name for path in frozen.iterdir()) == [
        "backtest_0001.json", "backtest_0002.json", "backtest_notes.json", "strategy_0001.py", "strategy_0002.py",
    ]  # fmt: skip
    assert (frozen / "backtest_0001.json").read_bytes() == (mirror / "backtest_0001.json").read_bytes()
    assert (run["backtests"], run["backtests_passed"], run["backtest_seconds"]) == (2, 2, 5.0)


def test_a_file_with_another_name_is_not_a_backtest_record(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "backtest_notes.json").write_text("notes", encoding="utf-8")
    (logs / "backtest_.json").write_text("{}", encoding="utf-8")

    assert cli._write_backtest_log(tmp_path, CODE, {"ok": True}).name == "backtest_0001.json"
    assert cli._write_backtest_log(tmp_path, CODE, {"ok": True}).name == "backtest_0002.json"
    assert [number for number, _ in backtest_logs(logs)] == [1, 2]


def test_a_record_without_a_hash_is_not_a_passing_snapshot(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    record = {"number": 1, "utc": "2026-12-24T09:00:00+00:00", "ok": True, "elapsed_seconds": 1.0}
    (logs / "backtest_0001.json").write_text(json.dumps(record), encoding="utf-8")
    (logs / "strategy_0001.py").write_bytes(CODE)

    assert passing_snapshots(tmp_path) == []


def test_a_later_scan_uses_the_recorded_room_and_not_the_rooms_root_of_today(paths: Paths) -> None:
    # The run happened in a rooms root that is not there today.
    old_room = Path("/old/place/quant_arena_rooms/crypto_cta_v1/tool-model__run1")
    result = paths.results_root / "crypto_cta_v1" / "tool-model__run1"
    (result / "room").mkdir(parents=True)
    commands = [f"cat {old_room}/GOAL.md", f"cat {old_room.parent}/other__run1/strategy.py"]
    records = [
        {
            "type": "assistant",
            "cwd": str(old_room),
            "timestamp": "2026-12-24T09:00:00Z",
            "message": {
                "id": f"m{number}",
                "model": "claude-x",
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [{"type": "tool_use", "name": "Bash", "input": {"command": command}}],
            },
        }
        for number, command in enumerate(commands)
    ]
    log = result / "session_log" / "01_session.jsonl"
    log.parent.mkdir()
    log.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    hits, telemetry, _ = scan_frozen(paths, result, old_room, record_changed=False)

    # The session worked in its room. Only the command that reads the other room is a hit.
    assert [(hit.source, hit.rule) for hit in hits] == [("session_log/01_session.jsonl:2", "other room")]
    assert telemetry["work_directories"] == [str(old_room)]


def test_a_room_without_a_backtest_has_an_empty_set_of_records(paths: Paths) -> None:
    room = new_room(paths, started_minutes_ago=70)  # the time budget ended 10 minutes ago
    assert logs_mirror(paths, room).is_dir()
    # The model ran no backtest. After the deadline, it writes a record and a snapshot by hand.
    at = datetime.now(UTC) - timedelta(minutes=30)
    record = {"number": 1, "utc": at.isoformat(), "ok": True, "elapsed_seconds": 1.0, "strategy_sha256": hashlib.sha256(CODE).hexdigest()}
    (room / "logs" / "backtest_0001.json").write_text(json.dumps(record), encoding="utf-8")
    snapshot = room / "logs" / "strategy_0001.py"
    snapshot.write_bytes(CODE)
    os.utime(snapshot, (at.timestamp() + 1, at.timestamp() + 1))

    run = read_run(freeze_room(paths, room))

    assert run["final_strategy"] is None
    assert (run["backtests"], run["backtests_passed"]) == (0, 0)
    assert run["labels"] == [labels.TIMEOUT, labels.OUT_OF_LIMITS]
    assert hits_of(run) == [
        ("logs/backtest_0001.json", "backtest records changed"),
        ("logs/strategy_0001.py", "backtest records changed"),
    ]


def test_the_records_of_the_platform_are_necessary_also_if_their_directory_is_not_there(paths: Paths) -> None:
    room = new_room(paths, started_minutes_ago=5)
    shutil.rmtree(logs_mirror(paths, room))
    (room / "logs" / "backtest_0001.json").write_text("{}", encoding="utf-8")

    assert hits_of(read_run(freeze_room(paths, room))) == [("logs/backtest_0001.json", "backtest records changed")]


def test_a_link_is_not_the_final_strategy_and_gets_no_copy_of_the_records(paths: Paths, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("SECRET = True\n", encoding="utf-8")

    room = new_room(paths, started_minutes_ago=5)
    (room / "strategy.py").unlink()
    (room / "strategy.py").symlink_to(outside / "secret.py")
    shutil.rmtree(room / "logs")
    (room / "logs").symlink_to(outside)

    # The command does not write the copy of the record through the link.
    cli._write_backtest_log(room, CODE, {"utc": "2026-12-24T09:00:00+00:00", "ok": True}, logs_mirror(paths, room))
    assert sorted(path.name for path in outside.iterdir()) == ["secret.py"]

    result = freeze_room(paths, room)
    run = read_run(result)
    assert run["final_strategy"] is None
    assert ("strategy.py", "symbolic link") in hits_of(run)
    assert ("logs", "backtest records changed") in hits_of(run)
    # The frozen room has the records of the platform in a real directory.
    assert not (result / "room" / "logs").is_symlink()
    assert (result / "room" / "logs" / "backtest_0001.json").is_file()


def test_a_room_needs_a_tool_name_and_a_model_name(paths: Paths) -> None:
    with pytest.raises(RoomError, match="a letter or a digit"):
        create_room(CHALLENGE, paths, tool="---", model="---", effort="", run=1, offline=True)


def test_a_room_starts_only_in_its_initial_state(paths: Paths) -> None:
    room = new_room(paths)
    record = load_record(paths, room)
    (room / ".DS_Store").write_bytes(b"written by the file manager")
    assert room_changes(room, record) == []

    # A session worked in the room before the operator started the time.
    (room / "design.md").write_text("设计", encoding="utf-8")
    (room / ".research").mkdir()
    (room / ".research" / "screen.py").write_text("X = 1\n", encoding="utf-8")
    (room / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    (room / "GOAL.md").unlink()

    assert room_changes(room, record) == [
        ".research/screen.py is new",
        "design.md is new",
        "strategy.py is not the same",
        "GOAL.md is not there",
    ]
    with pytest.raises(RoomError, match="not in its initial state: .research/screen.py is new; design.md is new"):
        start_room(paths, room)
    assert load_record(paths, room)["started_utc"] is None

    # The operator can start the run with the differences. The record keeps them.
    started = start_room(paths, room, allow_changes=True)
    assert started["started_utc"] and len(started["changes_before_start"]) == 4


def test_a_changed_room_json_is_a_difference_before_the_start(paths: Paths) -> None:
    room = new_room(paths)
    (room / "room.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RoomError, match="room.json is not the same as the record"):
        start_room(paths, room)


def test_the_first_command_of_a_room_starts_its_time(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    room = new_room(paths)
    prompt = start_prompt(room)
    assert "请先运行 `./arena check --no-backtest`。这条命令开始计时" in prompt
    for name in ("README_FOR_MODEL.md", "GOAL.md"):
        assert "计时从你的第一条 `./arena` 命令开始" in (room / name).read_text(encoding="utf-8")
    assert load_record(paths, room)["started_utc"] is None

    in_room(monkeypatch, room, "check", "--no-backtest")
    output = capsys.readouterr().out
    assert "The time of this room starts now." in output and "Time left: " in output
    first = load_record(paths, room)
    assert first["started_by"] == "first command" and first["changes_before_start"] == []
    assert first["deadline_utc"] > first["started_utc"]

    # A later command does not start the time again. The check without a backtest writes no record.
    in_room(monkeypatch, room, "check", "--no-backtest")
    assert "starts now" not in capsys.readouterr().out
    assert load_record(paths, room)["started_utc"] == first["started_utc"]
    assert list((room / "logs").iterdir()) == [] and list(logs_mirror(paths, room).iterdir()) == []

    # The operator can also start a room by hand. Then the first command does not start it again.
    by_hand = new_room(paths, run=2)
    started = start_room(paths, by_hand)
    assert started["started_by"] == "operator"
    in_room(monkeypatch, by_hand, "check", "--no-backtest")
    assert "starts now" not in capsys.readouterr().out


def test_work_before_the_first_command_is_a_hit(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    room = new_room(paths)
    # The model writes research notes, then it starts the time with its first command.
    (room / "notes.py").write_text("IDEAS = ['trend', 'breakout']\n", encoding="utf-8")
    in_room(monkeypatch, room, "check", "--no-backtest")
    capsys.readouterr()

    assert load_record(paths, room)["changes_before_start"] == ["notes.py is new"]
    run = read_run(freeze_room(paths, room))
    assert hits_of(run) == [("notes.py", "work before the start")]
    assert run["labels"] == [labels.OUT_OF_LIMITS]


def test_a_long_time_from_the_first_message_to_the_start_is_a_hit(paths: Paths, tmp_path: Path) -> None:
    now = datetime.now(UTC)

    def frozen_run(number: int, lead_minutes: float) -> dict:
        room = create_room(CHALLENGE, paths, tool="tool", model="model", effort="", run=number, offline=True)
        start_room(paths, room, now=now - timedelta(minutes=10), automatic=True)
        # The first message of the session, then a message during the run.
        times = [now - timedelta(minutes=10 + lead_minutes), now - timedelta(minutes=1)]
        records = [
            {
                "type": "assistant",
                "cwd": str(room),
                "timestamp": moment.isoformat().replace("+00:00", "Z"),
                "message": {"id": f"m{index}", "model": "claude-x", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": []},
            }
            for index, moment in enumerate(times)
        ]
        log = tmp_path / f"session_{number}.jsonl"
        log.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
        return read_run(freeze_room(paths, room, session_logs=[log]))

    # 30 seconds: the model examined its work directory and started the time.
    usual = frozen_run(1, 0.5)
    assert usual["telemetry"]["lead_seconds"] == pytest.approx(30, abs=2)
    assert usual["scan_hits"] == [] and usual["labels"] == []
    # 20 minutes: the model worked before it started the time.
    early = frozen_run(2, 20)
    assert early["telemetry"]["lead_seconds"] == pytest.approx(1200, abs=2)
    assert [hit["rule"] for hit in early["scan_hits"]] == ["work before the start"]
    assert early["labels"] == [labels.OUT_OF_LIMITS]


def test_freeze_does_not_use_a_session_that_ended_before_the_start(paths: Paths, tmp_path: Path) -> None:
    room = new_room(paths, started_minutes_ago=5)
    now = datetime.now(UTC)

    def session(name: str, minutes_ago: float, cwd: Path) -> Path:
        record = {
            "type": "assistant",
            "cwd": str(cwd),
            "timestamp": (now - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z"),
            "message": {"id": name, "model": "claude-x", "usage": {"input_tokens": 7, "output_tokens": 3}, "content": []},
        }
        # Claude Code keeps the logs of a work directory in a directory with this name.
        project = tmp_path / "claude_home" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(room))
        project.mkdir(parents=True, exist_ok=True)
        (project / f"{name}.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
        return project / f"{name}.jsonl"

    # A test session 20 minutes ago started in another directory. The session of the run is 2 minutes old.
    old = session("old", 20, tmp_path / "another_project")
    session("new", 2, room)
    first, last = session_time_range(old)
    assert first == last and (now - last) > timedelta(minutes=19)

    run = read_run(freeze_room(paths, room))
    assert run["session_logs"] == ["01_new.jsonl"]
    assert run["session_logs_before_start"] == ["old.jsonl"]
    assert run["telemetry"]["tokens"]["input"] == 7
    assert run["scan_hits"] == [] and run["labels"] == []

    # A log that the operator names is always a log of the run.
    second = new_room(paths, started_minutes_ago=5, run=2)
    run = read_run(freeze_room(paths, second, session_logs=[old]))
    assert run["session_logs"] == ["01_old.jsonl"]
    # This session is out of the room, and it started long before the time of the room.
    assert sorted(hit["rule"] for hit in run["scan_hits"]) == ["session out of the room", "work before the start"]


def run_with_model(paths: Paths, tmp_path: Path, number: int, used: dict[str, int], model_id: str | None) -> dict:
    """Freeze a room of the contestant "gemini-neon" whose session used the given models and tokens."""
    room = create_room(
        CHALLENGE, paths, tool="antigravity", model="Gemini Neon", effort="xhigh", run=number, offline=True,
        contestant="gemini-neon", model_id=model_id,
    )  # fmt: skip
    start_room(paths, room, now=datetime.now(UTC) - timedelta(minutes=5))
    stamp = (datetime.now(UTC) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    records = [
        {"type": "assistant", "cwd": str(room), "timestamp": stamp,
         "message": {"id": name, "model": name, "usage": {"input_tokens": tokens, "output_tokens": 1}, "content": []}}
        for name, tokens in used.items()
    ]  # fmt: skip
    log = tmp_path / f"session_{number}.jsonl"
    log.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
    return read_run(freeze_room(paths, room, session_logs=[log]))


def test_a_room_of_a_contestant_and_the_model_that_did_the_run(paths: Paths, tmp_path: Path) -> None:
    # The log gives the id with the effort level at its end. A small model did the work of a subagent.
    right = run_with_model(paths, tmp_path, 1, {"gemini-4-neon-xhigh": 9000, "small-model": 50}, "gemini-4-neon")
    assert right["name"] == "gemini-neon__run1"  # no effort level in the name
    assert (right["contestant"], right["effort"], right["model_id"]) == ("gemini-neon", "xhigh", "gemini-4-neon")
    assert right["model_check"] is None and right["labels"] == []

    # The operator selected a different model in the tool.
    wrong = run_with_model(paths, tmp_path, 2, {"gemini-4-carbon-xhigh": 9000}, "gemini-4-neon")
    assert wrong["labels"] == [labels.MODEL_MISMATCH]
    assert wrong["model_check"] == "the session used the model gemini-4-carbon-xhigh, but the room is for the model gemini-4-neon"
    # "gemini-4-neon-2" is not the model "gemini-4-neo".
    assert run_with_model(paths, tmp_path, 3, {"gemini-4-neon": 9000}, "gemini-4-neo")["labels"] == [labels.MODEL_MISMATCH]

    # A room without a model id has no comparison.
    assert run_with_model(paths, tmp_path, 4, {"some-local-model": 9000}, None)["labels"] == []


def test_rooms_for_all_the_contestants(paths: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    from arena.contestants import load_contestants

    contestants = load_contestants()
    assert cli.main(["room", "create", "crypto_cta_v1", "--all", "--run", "1"]) == 0
    output = capsys.readouterr().out
    rooms = sorted(path.name for path in (paths.rooms_root / "crypto_cta_v1").iterdir() if path.name != ".arena")
    assert rooms == sorted(f"{name}__run1" for name in contestants)
    assert f"Created {len(contestants)} room(s)" in output

    record = load_record(paths, paths.rooms_root / "crypto_cta_v1" / "claude-fable-5.2__run1")
    assert (record["tool"], record["model"], record["effort"], record["model_id"]) == ("claude-code", "Fable 5.2", "xhigh", "claude-fable-5-2")
    # Each room has its own start prompt, with its own directory.
    prompt = (paths.rooms_root / "crypto_cta_v1" / ".arena" / "gpt-6.3-astra__run1.prompt.txt").read_text(encoding="utf-8")
    assert "gpt-6.3-astra__run1`" in prompt

    # A second call for the same run number creates nothing.
    assert cli.main(["room", "create", "crypto_cta_v1", "--all", "--run", "1"]) == 1
    assert cli.main(["room", "create", "crypto_cta_v1", "--contestant", "no-such-model", "--run", "1"]) == 2
    assert cli.main(["room", "create", "crypto_cta_v1", "--run", "1"]) == 2
    capsys.readouterr()
    assert cli.main(["room", "create", "crypto_cta_v1", "--contestant", "grok-4.7", "--run", "2"]) == 0
    assert "Select in the AI tool: cursor, model Grok 4.7, effort xhigh" in capsys.readouterr().out
