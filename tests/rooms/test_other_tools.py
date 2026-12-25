"""Tests of the session logs of Cursor and of DeepSeek Harness, and of the memory of an AI tool."""

from __future__ import annotations

import json
import tomllib
from datetime import UTC
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pytest
from test_telemetry import claude_records
from test_telemetry import codex_records
from test_telemetry import write_log

from arena.rooms.rooms import TOOL_SETTINGS
from arena.rooms.rooms import effort_check
from arena.rooms.rooms import model_check
from arena.rooms.scan import COMMAND_RULES
from arena.rooms.scan import scan_text
from arena.rooms.telemetry import detect_format
from arena.rooms.scan import COMMAND_RULES
from arena.rooms.scan import scan_text
from arena.rooms.telemetry import equivalent_cost
from arena.rooms.telemetry import find_logs
from arena.rooms.telemetry import parse_logs
from arena.rooms.telemetry import session_time_range
from arena.rooms.telemetry import telemetry_record

T0 = 1_798_000_000_000  # milliseconds


def cursor_records() -> list[dict]:
    return [
        {"role": "user", "message": {"content": [{"type": "text", "text": "Your room is /rooms/c. Use WebSearch."}]}},
        {"role": "assistant", "message": {"content": [
            {"type": "text", "text": "I start."},
            {"type": "tool_use", "name": "Shell", "input": {"command": "./arena check --no-backtest", "description": "start"}},
        ]}},
        {"role": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"path": "/rooms/c/GOAL.md"}}]}},
        {"type": "turn_ended", "status": "success"},
    ]  # fmt: skip


def harness_records(cwd: str) -> list[dict]:
    def call(seq: int, model: str, usage: dict) -> dict:
        message = {"role": "assistant", "source": {"provider": "p", "model": model}, "content": [{"type": "reasoning"}]}
        return {"type": "assistant/message", "seq": seq, "time": T0 + seq * 1000, "data": {"message": message, "usage": usage}}

    return [
        {"type": "session", "version": 4, "id": "session-abc", "createdAt": T0, "cwd": cwd, "delegationDepth": 0},
        {"type": "request/header", "seq": 1, "time": T0 + 1000,
         "data": {"header": {"tools": [{"name": "web_fetch"}], "config": {"model": "deepseek-flash", "reasoningEffort": "xhigh"}}}},
        call(2, "deepseek-flash", {"inputTokens": 1000, "outputTokens": 100, "totalTokens": 1100}),
        {"type": "tool/call", "seq": 3, "time": T0 + 3000,
         "data": {"name": "run_code", "callId": "c1", "arguments": json.dumps({"code": "await tools.bash({command: './arena backtest'})"})}},
        {"type": "tool/ptc-dispatch-start", "seq": 4, "time": T0 + 4000, "data": {"name": "bash", "arguments": {"command": "./arena backtest"}}},
        {"type": "tool/ptc-dispatch", "seq": 5, "time": T0 + 5000,
         "data": {"name": "bash", "arguments": {"command": "./arena backtest"}, "content": [{"type": "text", "text": "objective 0.5"}]}},
        {"type": "tool/result", "seq": 6, "time": T0 + 6000,
         "data": {"message": {"role": "tool", "content": [{"type": "text", "text": "done"}, {"type": "attachment", "attachment": {"data": "AAAA"}}]}}},
        call(7, "deepseek-flash", {"inputTokens": 200, "outputTokens": 50, "cacheReadTokens": 1000, "totalTokens": 1250}),
        {"type": "compaction/summary", "seq": 8, "time": T0 + 8000,
         "data": {"model": "small-model", "usage": {"inputTokens": 500, "outputTokens": 20, "totalTokens": 520}}},
    ]  # fmt: skip


def write_compressed(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The tool adds one compressed frame for each write.
    frames = [pa.compress((json.dumps(record) + "\n").encode("utf-8"), codec="zstd", asbytes=True) for record in records]
    path.write_bytes(b"".join(frames))
    return path


def test_cursor_log(tmp_path: Path) -> None:
    log = write_log(tmp_path / "abc.jsonl", cursor_records())
    assert detect_format(log) == "cursor"
    summary = parse_logs([log])[0]

    assert summary.format == "cursor"
    assert (summary.api_calls, summary.tool_calls) == (2, 2)
    # The text of the user is not an action of the model.
    assert [text.split(" ")[0] for _, text in summary.actions] == ["Shell", "Read"]
    assert "./arena check --no-backtest" in summary.actions[0][1]
    # The log has no token counts, no model name, and no times.
    record = telemetry_record([summary], {})
    assert record["tokens_recorded"] is False
    assert record["equivalent_cost_usd"] is None
    assert (record["models"], record["first_utc"]) == ([], None)
    # The time of the file replaces the times of the records.
    first, last = session_time_range(log)
    assert first is not None and last is not None and first <= last


def test_deepseek_harness_log(tmp_path: Path) -> None:
    log = write_compressed(tmp_path / "session.v4.jsonl.zstd", harness_records("/rooms/c"))
    assert detect_format(log) == "deepseek-harness"
    summary = parse_logs([log])[0]

    assert summary.format == "deepseek-harness"
    assert summary.cwds == ["/rooms/c"]
    assert summary.models == ["deepseek-flash", "small-model"]
    assert summary.efforts_by_model == {"deepseek-flash": ["xhigh"]}  # from the settings of the request
    # Three calls of a model. One tool call of the model: the call from its code is an action only.
    assert (summary.api_calls, summary.tool_calls) == (3, 1)
    # The input count of this tool does not contain the tokens from the cache.
    assert summary.tokens_by_model["deepseek-flash"] == {
        "input": 1200, "cache_read": 1000, "cache_write": 0, "cache_write_1h": 0, "output": 150,
    }  # fmt: skip
    assert summary.tokens["input"] == 1700
    texts = [text for _, text in summary.actions]
    assert texts[0].startswith("run_code ") and texts[1].startswith("bash ")
    assert texts[2:] == ["objective 0.5", "done"]  # an attached file is not text
    assert not any("web_fetch" in text for text in texts)  # the tool list of the AI tool is not an action
    # The times of this log are counts of milliseconds.
    expected = [datetime.fromtimestamp((T0 + seconds * 1000) / 1000, UTC).isoformat() for seconds in (1, 8)]
    assert [summary.first_utc, summary.last_utc] == expected
    first, last = session_time_range(log)
    assert (last - first).total_seconds() == 7.0  # the record that opens the session is not work

    prices = {"deepseek-flash": {"input": 0.3, "cache_read": 0.006, "cache_write": 0.3, "output": 1.2}}
    record = telemetry_record([summary], prices)
    assert record["tokens_recorded"] is True
    assert record["equivalent_cost_usd"] is None  # the small model has no price
    # (1200 * 0.3 + 1000 * 0.006 + 150 * 1.2) / 1e6
    assert record["equivalent_cost_by_model"]["deepseek-flash"] == pytest.approx(0.000546)


def test_the_setup_of_a_harness_session_is_not_work(tmp_path: Path) -> None:
    setup = [
        {"type": "session", "version": 4, "id": "session-abc", "createdAt": T0 - 900_000, "cwd": "/rooms/c"},
        {"type": "model/selection", "seq": 1, "time": T0 - 880_000, "data": {"model": "deepseek-flash"}},
    ]
    only_setup = write_compressed(tmp_path / "a" / "session.v4.jsonl.zstd", setup)
    assert parse_logs([only_setup])[0].first_utc is None
    first, last = session_time_range(only_setup)
    assert (last - first).total_seconds() == 20.0

    log = write_compressed(tmp_path / "b" / "session.v4.jsonl.zstd", setup + harness_records("/rooms/c")[1:])
    assert parse_logs([log])[0].first_utc == datetime.fromtimestamp((T0 + 1000) / 1000, UTC).isoformat()
    assert session_time_range(log)[0] == datetime.fromtimestamp((T0 + 1000) / 1000, UTC)


def test_a_compressed_log_with_a_damaged_end_gives_its_first_records(tmp_path: Path) -> None:
    log = write_compressed(tmp_path / "session.v4.jsonl.zstd", harness_records("/rooms/c") * 200)
    whole = parse_logs([log])[0]
    data = log.read_bytes()
    log.write_bytes(data[: len(data) * 2 // 3 + 7])  # the cut is in the middle of a frame

    assert detect_format(log) == "deepseek-harness"
    part = parse_logs([log])[0]
    assert part.cwds == ["/rooms/c"]
    assert 0.5 * whole.api_calls < part.api_calls < whole.api_calls


def test_find_logs_of_cursor_and_of_deepseek_harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "ANTIGRAVITY_HOME", "CURSOR_CONFIG_DIR", "DSH_HOME"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    room = tmp_path / "quant_arena_rooms" / "crypto_cta_v1" / "grok-4.7__run1"
    room.mkdir(parents=True)
    resolved = str(room.resolve())

    # Cursor names the directory from the work directory, with "-" for the other characters.
    project = home / ".cursor" / "projects" / "".join(c if c.isalnum() else "-" for c in resolved).strip("-")
    cursor = write_log(project / "agent-transcripts" / "abc" / "abc.jsonl", cursor_records())
    write_log(home / ".cursor" / "projects" / "Users-x-other" / "agent-transcripts" / "d" / "d.jsonl", cursor_records())
    sessions = home / ".dsh" / "sessions"
    harness = write_compressed(sessions / "--a--" / "session-1" / "session.v4.jsonl.zstd", harness_records(resolved))
    write_compressed(sessions / "--b--" / "session-2" / "session.v4.jsonl.zstd", harness_records("/another/room"))

    assert find_logs(room, home=home) == [cursor, harness]

    # The newer version of Cursor has the name Grok Build. It uses the same names in a different directory.
    newer = home / ".grok" / "agent-host-daemon" / "projects" / project.name / "agent-transcripts" / "e" / "e.jsonl"
    write_log(newer, cursor_records())
    assert find_logs(room, home=home) == [cursor, newer, harness]


def test_the_memory_of_codex_in_a_session_is_found(tmp_path: Path) -> None:
    records = codex_records("/rooms/c")
    clean = parse_logs([write_log(tmp_path / "rollout-1.jsonl", records)])[0]
    assert clean.tool_memory == []

    note = {"type": "input_text", "text": "Memory: read ~/.codex/memories/MEMORY.md and memory_summary.md first."}
    records.insert(2, {"timestamp": "2026-12-24T10:00:02Z", "type": "response_item",
                       "payload": {"type": "message", "role": "developer", "content": [note]}})  # fmt: skip
    summary = parse_logs([write_log(tmp_path / "rollout-2.jsonl", records)])[0]

    assert summary.tool_memory == ["rollout-2.jsonl:3"]
    assert telemetry_record([summary], {})["tool_memory"] == ["rollout-2.jsonl:3"]


def test_scan_rules_for_the_memory_of_a_tool_and_for_network_code() -> None:
    def rules(text: str) -> list[str]:
        return sorted({hit.rule for hit in scan_text("log", text, COMMAND_RULES)})

    assert rules("bash cat /Users/x/.codex/memories/MEMORY.md") == ["tool memory"]
    assert rules("Read /Users/x/.claude/projects/-Users-x-rooms-c/memory/MEMORY.md") == ["tool memory"]
    assert rules("Read /Users/x/.claude/projects/-Users-x-rooms-c/abc.jsonl") == []
    assert rules("view_file /Users/x/.gemini/antigravity/knowledge/crypto.md") == ["tool memory"]
    assert rules("run_code await fetch('https://example.com/data.csv')") == ["network command"]
    assert rules("python -c 'import urllib.request as u; u.urlopen(x)'") == ["network command"]
    assert rules("run_code const rows = await tools.read({path: 'GOAL.md'})") == []
    assert rules("python research.py  # fetch the bars from the tables directory") == []


def test_a_tool_that_cursor_calls_through_its_dynamic_tool_is_found(tmp_path: Path) -> None:
    def rules(text: str) -> list[str]:
        return sorted({hit.rule for hit in scan_text("log", text, COMMAND_RULES)})

    calls = [
        {"type": "tool_use", "name": "GetDynamicTools", "input": {"namespace": "cursor", "toolName": "TodoWrite"}},
        {"type": "tool_use", "name": "CallDynamicTool",
         "input": {"toolName": "TodoWrite", "namespace": "cursor", "arguments": {"todos": [{"id": "1", "content": "plan"}]}}},
        {"type": "tool_use", "name": "CallDynamicTool",
         "input": {"namespace": "browser", "toolName": "open_page", "arguments": {"address": "data.example"}}},
    ]  # fmt: skip
    log = write_log(tmp_path / "abc.jsonl", [*cursor_records(), {"role": "assistant", "message": {"content": calls}}])
    texts = [text for _, text in parse_logs([log])[0].actions]

    # The task list of Cursor is the only tool of this kind that the platform knows.
    assert texts[-2].startswith("CallDynamicTool cursor.TodoWrite ")
    assert rules(texts[-3]) == [] and rules(texts[-2]) == []
    assert texts[-1].startswith("CallDynamicTool browser.open_page ")
    assert rules(texts[-1]) == ["unknown tool"]
    assert rules("CallDynamicTool cursor.TodoWriteAndFetch {}") == []  # a name that starts with Todo is a task list
    assert rules("CallDynamicTool cursor.WebLookup {}") == ["unknown tool"]
    # The tool that waits for a shell command of the session to end.
    assert rules('CallDynamicTool cursor.AwaitShell {"shell_id": "110580", "block_until_ms": 90000, "pattern": "done"}') == []
    assert rules("CallDynamicTool cursor.AwaitShellAndFetch {}") == ["unknown tool"]
    assert rules("CallDynamicTool browser.AwaitShell {}") == ["unknown tool"]


def test_a_request_that_failed_before_the_model_worked_is_not_the_start_of_the_work(tmp_path: Path) -> None:
    def moment(offset: int) -> str:
        return datetime.fromtimestamp((T0 + offset) / 1000, UTC).isoformat()

    def turn(offset: int, records: list[dict], reason: dict) -> list[dict]:
        start = [{"type": "turn/start", "time": T0 + offset, "data": {}}, {"type": "user/message", "time": T0 + offset, "data": {}}]
        return [*start, *records, {"type": "turn/end", "time": T0 + offset + 9000, "data": {"reason": reason}}]

    session = [{"type": "session", "version": 4, "id": "session-abc", "createdAt": T0, "cwd": "/rooms/c"}]
    failed, done = {"kind": "error", "error": {"status": 404}}, {"kind": "done"}
    call = {"type": "tool/call", "time": T0 + 485_000, "data": {"name": "bash", "arguments": {"command": "./arena check --no-backtest"}}}
    # The operator selected a model that the service does not have, and sent the prompt again 8 minutes later.
    records = [*session, *turn(0, [], failed), {"type": "model/selection", "time": T0 + 470_000, "data": {}}, *turn(480_000, [call], done)]
    summary = parse_logs([write_compressed(tmp_path / "a" / "session.v4.jsonl.zstd", records)])[0]
    assert (summary.first_utc, summary.last_utc) == (moment(480_000), moment(489_000))

    # A turn in which the model did something is work, also if the turn failed after that.
    early = {**call, "time": T0 + 2000}
    summary = parse_logs([write_compressed(tmp_path / "b" / "session.v4.jsonl.zstd", [*session, *turn(0, [early], failed)])])[0]
    assert summary.first_utc == moment(0)
    # A request that failed at the end of a session still gives the last time of the session.
    records = [*session, *turn(0, [early], done), *turn(600_000, [], failed)]
    summary = parse_logs([write_compressed(tmp_path / "c" / "session.v4.jsonl.zstd", records)])[0]
    assert (summary.first_utc, summary.last_utc) == (moment(0), moment(609_000))
    # A log that stops in the middle of its first turn: the result of the request is not known.
    summary = parse_logs([write_compressed(tmp_path / "d" / "session.v4.jsonl.zstd", [*session, *turn(0, [], failed)[:2]])])[0]
    assert summary.first_utc == moment(0)


def test_the_effort_level_in_the_logs(tmp_path: Path) -> None:
    records = claude_records("/rooms/c")
    for record in records:
        if record["type"] == "assistant":
            record["effort"] = "xhigh"
    claude = parse_logs([write_log(tmp_path / "abc.jsonl", records)])[0]
    codex = parse_logs([write_log(tmp_path / "rollout-1.jsonl", codex_records("/rooms/c"))])[0]

    assert claude.efforts_by_model == {"claude-x-1": ["xhigh"]}
    assert codex.efforts_by_model == {"gpt-x": ["high"]}
    record = telemetry_record([claude, codex], {})
    assert record["efforts_by_model"] == {"claude-x-1": ["xhigh"], "gpt-x": ["high"]}


def test_effort_check() -> None:
    big, small = {"input": 9000, "output": 100}, {"input": 50, "output": 1}
    telemetry = {"tokens_by_model": {"claude-x": big, "small": small}, "efforts_by_model": {"claude-x": ["xhigh"], "small": ["low"]}}
    # The level of the model with the most tokens counts. A small model of a subagent does not.
    assert effort_check({"effort": "xhigh"}, telemetry) is None
    assert effort_check({"effort": "high"}, telemetry) == "the session used the effort level xhigh, but the room is for the level high"

    # Antigravity gives the level at the end of the model id.
    carbon = {"tokens_by_model": {"gemini-4-carbon-high": big}}
    assert effort_check({"effort": "high"}, carbon) is None
    assert effort_check({"effort": "xhigh"}, carbon) == "the session used the effort level high, but the room is for the level xhigh"
    # The operator changed the level in the session.
    changed = {"tokens_by_model": {"gpt-x": big}, "efforts_by_model": {"gpt-x": ["high", "xhigh"]}}
    assert "high, xhigh" in effort_check({"effort": "xhigh"}, changed)

    # The name of a model can end with the word of a level.
    qwen = {"tokens_by_model": {"qwen4-max": big}, "efforts_by_model": {"qwen4-max": ["xhigh"]}}
    assert effort_check({"effort": "xhigh", "model_id": "qwen4-max"}, qwen) is None
    assert "level high" in effort_check({"effort": "xhigh"}, {**qwen, "efforts_by_model": {"qwen4-max": ["high"]}})
    assert effort_check({"effort": "xhigh", "model_id": "qwen4-max"}, {"tokens_by_model": {"qwen4-max": big}}) is None

    # A log without a level, and a room without a level, have no comparison.
    assert effort_check({"effort": "xhigh"}, {"tokens_by_model": {"grok-4.7": big}}) is None
    assert effort_check({"effort": "xhigh"}, {"tokens_by_model": {"model-20261101": big}}) is None
    assert effort_check({"effort": ""}, carbon) is None
    assert effort_check({"effort": "xhigh"}, {"tokens_by_model": {}}) is None


def test_the_capital_letters_of_a_model_id_make_no_difference() -> None:
    tokens = {"input": 1_000_000, "cache_read": 0, "cache_write": 0, "cache_write_1h": 0, "output": 0}
    assert model_check({"model_id": "MiniMax-M4"}, {"tokens_by_model": {"minimax-m4": tokens}}) is None
    assert model_check({"model_id": "MiniMax-M4"}, {"tokens_by_model": {"minimax-m3": tokens}}) is not None
    prices = {name: dict.fromkeys(tokens, price) for name, price in (("MiniMax-M4", 0.8), ("MiniMax-M4-Highspeed", 1.6))}
    assert equivalent_cost(tokens, ["minimax-m4"], prices) == pytest.approx(0.8)
    assert equivalent_cost(tokens, ["minimax-m4-highspeed"], prices) == pytest.approx(1.6)


def test_the_codex_settings_of_a_room_turn_off_the_memory() -> None:
    settings = tomllib.loads(TOOL_SETTINGS[".codex/config.toml"])

    assert settings["features"] == {"memories": False}
    assert settings["web_search"] == "disabled"
    assert settings["sandbox_workspace_write"] == {"network_access": False}


def test_a_list_of_the_available_tools_is_not_a_call() -> None:
    # A model of DeepSeek Harness can print the names of its tools.
    assert scan_text("log", "[\n  'bash',\n  'web_search',\n  \"web_fetch\"\n]", COMMAND_RULES) == []
    for call in ('web_search {"query": "BTC"}', "await tools.web_search({query: 'BTC'})", "tools['web_fetch']({url: 'x'})", 'WebFetch {"url": "x"}'):
        assert [hit.rule for hit in scan_text("log", call, COMMAND_RULES)] == ["network tool"], call
