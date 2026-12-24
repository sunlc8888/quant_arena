"""Tests of the session log readers. The logs are small copies of the two real formats."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from arena.rooms.telemetry import detect_format
from arena.rooms.telemetry import equivalent_cost
from arena.rooms.telemetry import find_logs
from arena.rooms.telemetry import parse_logs
from arena.rooms.telemetry import telemetry_record


def write_log(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(record) for record in records) + "\nnot json\n", encoding="utf-8")
    return path


def claude_records(cwd: str) -> list[dict]:
    usage_1 = {"input_tokens": 100, "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 0, "output_tokens": 50,
               "cache_creation": {"ephemeral_1h_input_tokens": 1500, "ephemeral_5m_input_tokens": 500}}
    usage_2 = {"input_tokens": 10, "cache_creation_input_tokens": 300, "cache_read_input_tokens": 2000, "output_tokens": 70}
    return [
        # Records of the AI tool itself: the system prompt and the tool list.
        {"type": "api-request-blob", "blob": "You can use WebSearch and WebFetch. Never run pip install."},
        {"type": "user", "cwd": cwd, "timestamp": "2026-12-24T09:00:00Z", "message": {"role": "user", "content": "start"}},
        # One message in two records: a text block and a tool call. The usage counts one time.
        {"type": "assistant", "cwd": cwd, "timestamp": "2026-12-24T09:00:05Z", "requestId": "r1",
         "message": {"id": "m1", "model": "claude-x-1", "usage": usage_1, "content": [{"type": "text", "text": "I read the files."}]}},
        {"type": "assistant", "cwd": cwd, "timestamp": "2026-12-24T09:00:06Z", "requestId": "r1",
         "message": {"id": "m1", "model": "claude-x-1", "usage": usage_1,
                     "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "./arena backtest --period dev"}}]}},
        {"type": "user", "cwd": cwd, "timestamp": "2026-12-24T09:00:20Z",
         "message": {"role": "user", "content": [{"type": "tool_result", "content": [{"type": "text", "text": "Development objective: 0.5"}]}]}},
        {"type": "assistant", "cwd": cwd, "timestamp": "2026-12-24T09:01:00Z", "requestId": "r2",
         "message": {"id": "m2", "model": "claude-x-1", "usage": usage_2,
                     "content": [{"type": "tool_use", "name": "Write", "input": {"file_path": "design.md", "content": "设计"}}]}},
    ]  # fmt: skip


def codex_records(cwd: str) -> list[dict]:
    def usage(total_input: int, cached: int, output: int) -> dict:
        return {"type": "token_count", "info": {"total_token_usage": {
            "input_tokens": total_input, "cached_input_tokens": cached, "output_tokens": output,
            "reasoning_output_tokens": 5, "total_tokens": total_input + output}}}  # fmt: skip

    return [
        {"timestamp": "2026-12-24T10:00:00Z", "type": "session_meta",
         "payload": {"cwd": cwd, "cli_version": "0.1", "base_instructions": "You have a web_search tool."}},
        {"timestamp": "2026-12-24T10:00:01Z", "type": "turn_context", "payload": {"cwd": cwd, "model": "gpt-x", "effort": "high"}},
        {"timestamp": "2026-12-24T10:00:05Z", "type": "response_item",
         "payload": {"type": "function_call", "name": "shell", "arguments": json.dumps({"command": ["./arena", "check"]})}},
        {"timestamp": "2026-12-24T10:00:09Z", "type": "response_item",
         "payload": {"type": "function_call_output", "output": "Result: all the checks passed"}},
        {"timestamp": "2026-12-24T10:00:10Z", "type": "event_msg", "payload": usage(1000, 600, 40)},
        # The token count is the total of the session. Only the last value counts.
        {"timestamp": "2026-12-24T10:00:30Z", "type": "event_msg", "payload": usage(2500, 1800, 90)},
    ]  # fmt: skip


def test_claude_code_log(tmp_path: Path) -> None:
    log = write_log(tmp_path / "session.jsonl", claude_records("/rooms/a"))
    assert detect_format(log) == "claude-code"
    (summary,) = parse_logs([log])

    assert summary.models == ["claude-x-1"]
    assert summary.cwds == ["/rooms/a"]
    assert (summary.api_calls, summary.tool_calls) == (2, 2)
    # Message m1 is in two records, but its usage counts one time: 100 + 10, 2000 + 300, 0 + 2000, 50 + 70.
    # 1500 of the 2300 cache write tokens have a lifetime of 1 hour.
    assert summary.tokens == {"input": 110, "cache_write": 800, "cache_write_1h": 1500, "cache_read": 2000, "output": 120}
    assert (summary.first_utc, summary.last_utc) == ("2026-12-24T09:00:00Z", "2026-12-24T09:01:00Z")
    # The actions are the tool calls and the tool results. The system prompt is not an action.
    texts = [text for _, text in summary.actions]
    assert len(texts) == 3
    assert "./arena backtest --period dev" in texts[0]
    assert texts[1] == "Development objective: 0.5"
    assert not any("WebSearch" in text or "pip install" in text for text in texts)


def test_codex_log(tmp_path: Path) -> None:
    log = write_log(tmp_path / "rollout-2026.jsonl", codex_records("/rooms/b"))
    assert detect_format(log) == "codex"
    (summary,) = parse_logs([log])

    assert summary.models == ["gpt-x"]
    assert summary.cwds == ["/rooms/b"]
    assert summary.tool_calls == 1
    # The input count of Codex contains the cached tokens: 2500 - 1800 = 700.
    assert summary.tokens == {"input": 700, "cache_read": 1800, "cache_write": 0, "cache_write_1h": 0, "output": 90}
    texts = [text for _, text in summary.actions]
    assert texts == ['shell {"command": ["./arena", "check"]}', "Result: all the checks passed"]


def test_a_file_of_an_unknown_format_is_ignored(tmp_path: Path) -> None:
    log = write_log(tmp_path / "other.jsonl", [{"event": "something"}])
    assert detect_format(log) is None
    assert parse_logs([log]) == []
    assert telemetry_record([], {}) == {"status": "unavailable"}


def test_find_logs_uses_the_work_directory_of_the_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    room = tmp_path / "rooms" / "cta_v1" / "tool-model__run1"
    room.mkdir(parents=True)
    claude_home, codex_home = tmp_path / "claude_home", tmp_path / "codex_home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    # Claude Code names the directory from the work directory: each other character becomes "-".
    project = claude_home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(room.resolve()))
    main = write_log(project / "abc.jsonl", claude_records(str(room)))
    agent = write_log(project / "abc" / "subagents" / "agent-1.jsonl", claude_records(str(room)))
    write_log(claude_home / "projects" / "-some-other-project" / "x.jsonl", claude_records("/other"))
    mine = write_log(codex_home / "sessions" / "2026" / "12" / "24" / "rollout-1.jsonl", codex_records(str(room)))
    write_log(codex_home / "sessions" / "2026" / "12" / "24" / "rollout-2.jsonl", codex_records("/other"))

    assert find_logs(room) == [main, agent, mine]


def test_equivalent_cost() -> None:
    tokens = {"input": 1_000_000, "cache_read": 2_000_000, "cache_write": 500_000, "cache_write_1h": 200_000, "output": 100_000}
    prices = {
        "claude-x": {"input": 3.0, "cache_read": 0.3, "cache_write": 3.75, "output": 15.0},
        "claude-x-1": {"input": 5.0, "cache_read": 0.5, "cache_write": 6.25, "cache_write_1h": 10.0, "output": 25.0},
    }
    # The longest key that applies to the model id is claude-x-1.
    #   1.0 * 5 + 2.0 * 0.5 + 0.5 * 6.25 + 0.2 * 10 + 0.1 * 25 = 13.625
    assert equivalent_cost(tokens, ["claude-x-1-20261201"], prices) == pytest.approx(13.625)
    # The key claude-x has no price for a lifetime of 1 hour. Its cache write price applies: 0.2 * 3.75.
    assert equivalent_cost(tokens, ["claude-x-0"], prices) == pytest.approx(3.0 + 0.6 + 1.875 + 0.75 + 1.5)
    assert equivalent_cost(tokens, ["claude-x1"], prices) is None  # not the same id, and no "-" after the key
    assert equivalent_cost(tokens, ["gpt-x"], prices) is None  # no price
    assert equivalent_cost(tokens, ["claude-x-1", "claude-x"], prices) is None  # two models


def test_format_is_found_after_many_records_of_the_tool(tmp_path: Path) -> None:
    preamble = [{"type": "attachment", "attachment": {"index": index}} for index in range(300)]
    log = write_log(tmp_path / "long.jsonl", preamble + claude_records("/rooms/a"))
    assert detect_format(log) == "claude-code"


def test_tokens_and_cost_for_each_model(tmp_path: Path) -> None:
    # The main session uses claude-x-1. A subagent uses a small model.
    subagent = [
        {"type": "assistant", "cwd": "/rooms/a", "timestamp": "2026-12-24T09:02:00Z", "requestId": "s1",
         "message": {"id": "s1", "model": "claude-small", "usage": {"input_tokens": 1_000_000, "output_tokens": 0}, "content": []}},
        # A message that the tool wrote itself. No model made it.
        {"type": "assistant", "cwd": "/rooms/a", "timestamp": "2026-12-24T09:02:01Z",
         "message": {"id": "e1", "model": "<synthetic>", "usage": {"input_tokens": 0, "output_tokens": 0}, "content": []}},
    ]  # fmt: skip
    logs = [
        write_log(tmp_path / "session.jsonl", claude_records("/rooms/a")),
        write_log(tmp_path / "session" / "subagents" / "agent-1.jsonl", subagent),
    ]
    summaries = parse_logs(logs)
    prices = {
        "claude-x-1": {"input": 5.0, "cache_read": 0.5, "cache_write": 6.25, "cache_write_1h": 10.0, "output": 25.0},
        "claude-small": {"input": 1.0, "cache_read": 0.1, "cache_write": 1.25, "output": 5.0},
    }
    record = telemetry_record(summaries, prices)

    assert record["models"] == ["claude-x-1", "claude-small"]
    assert record["tokens_by_model"]["claude-small"]["input"] == 1_000_000
    assert record["tokens"]["input"] == 110 + 1_000_000
    # claude-x-1: (110 * 5 + 2000 * 0.5 + 800 * 6.25 + 1500 * 10 + 120 * 25) / 1e6 = 0.02455
    assert record["equivalent_cost_by_model"] == {"claude-x-1": pytest.approx(0.02455), "claude-small": pytest.approx(1.0)}
    assert record["equivalent_cost_usd"] == pytest.approx(1.02455)

    # Without the price of one model, the total is not known. The cost of the other model stays.
    del prices["claude-small"]
    record = telemetry_record(summaries, prices)
    assert record["equivalent_cost_usd"] is None
    assert record["equivalent_cost_by_model"] == {"claude-x-1": pytest.approx(0.02455), "claude-small": None}


def test_codex_counts_a_total_that_repeats_one_time(tmp_path: Path) -> None:
    records = codex_records("/rooms/b")
    records.append(records[-1])  # the tool wrote the same total again
    summary = parse_logs([write_log(tmp_path / "rollout-1.jsonl", records)])[0]

    assert summary.api_calls == 2
    assert summary.tokens_by_model == {
        "gpt-x": {"input": 700, "cache_read": 1800, "cache_write": 0, "cache_write_1h": 0, "output": 90},
    }


def test_a_message_of_the_tool_itself_is_not_a_call_and_not_a_cost(tmp_path: Path) -> None:
    records = [
        {"type": "assistant", "cwd": "/rooms/a", "timestamp": "2026-12-24T09:00:00Z",
         "message": {"id": "m1", "model": "claude-x-1", "usage": {"input_tokens": 1000, "output_tokens": 500}, "content": []}},
        # The tool wrote this message. It has a token count, but no model made it.
        {"type": "assistant", "cwd": "/rooms/a", "timestamp": "2026-12-24T09:00:01Z",
         "message": {"id": "e1", "model": "<synthetic>", "usage": {"input_tokens": 1, "output_tokens": 0}, "content": []}},
    ]  # fmt: skip
    summary = parse_logs([write_log(tmp_path / "session.jsonl", records)])[0]
    prices = {"claude-x-1": {"input": 2.0, "cache_read": 0.1, "cache_write": 2.5, "output": 10.0}}
    record = telemetry_record([summary], prices)

    assert summary.api_calls == 1
    assert record["models"] == ["claude-x-1"]
    assert record["equivalent_cost_by_model"] == {"claude-x-1": pytest.approx(0.007)}
    assert record["equivalent_cost_usd"] == pytest.approx(0.007)


def antigravity_records(room: str) -> list[dict]:
    """A small copy of an Antigravity session log (transcript_full.jsonl)."""
    return [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE", "created_at": "2026-12-24T04:06:02Z",
         "content": f"<USER_REQUEST>\n你的运行文件夹是 `{room}`。请先运行 `./arena check --no-backtest`。\n</USER_REQUEST>"},
        {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-24T04:06:05Z",
         "model": "gemini-x-neon-xhigh", "input_tokens": 18000, "cache_read_tokens": 0, "output_tokens": 300, "thinking": "I must examine the directory.",
         "tool_calls": [{"name": "run_command", "args": {"CommandLine": "pwd && ./arena check --no-backtest", "toolSummary": "start"}}]},
        {"step_index": 2, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 1, "created_at": "2026-12-24T04:06:10Z",
         "content": f"Command output:\n{room}\nThe time of this room starts now.\nTime left: 60 min 0 s"},
        # A message of the tool itself, not of the user and not of the model.
        {"step_index": 3, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "status": "DONE", "created_at": "2026-12-24T04:07:00Z", "content": "a task ended"},
        {"step_index": 4, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-24T04:30:33Z",
         "model": "gemini-x-neon-xhigh", "input_tokens": 2000, "cache_read_tokens": 16000, "output_tokens": 700,
         "tool_calls": [{"name": "write_file", "args": {"Path": f"{room}/design.md", "Content": "设计"}},
                        {"name": "search_web", "args": {"query": "crypto momentum"}}]},
    ]  # fmt: skip


def test_antigravity_log(tmp_path: Path) -> None:
    log = write_log(tmp_path / "transcript_full.jsonl", antigravity_records("/rooms/c"))
    assert detect_format(log) == "antigravity"
    summary = parse_logs([log])[0]

    assert summary.format == "antigravity"
    assert summary.models == ["gemini-x-neon-xhigh"]
    assert (summary.api_calls, summary.tool_calls) == (2, 3)
    # The input count of this tool does not contain the tokens from the cache.
    assert summary.tokens == {"input": 20000, "cache_read": 16000, "cache_write": 0, "cache_write_1h": 0, "output": 1000}
    assert (summary.first_utc, summary.last_utc) == ("2026-12-24T04:06:02Z", "2026-12-24T04:30:33Z")
    texts = [text for _, text in summary.actions]
    assert texts[0].startswith("run_command ") and "./arena check --no-backtest" in texts[0]
    assert "The time of this room starts now." in texts[1]
    assert any(text.startswith("search_web ") for text in texts)
    assert not any("a task ended" in text or "I must examine" in text for text in texts)

    # The model id has the effort level at its end. The price of the model without it applies.
    prices = {"gemini-x-neon": {"input": 3.0, "cache_read": 0.15, "cache_write": 3.0, "output": 15.0}}
    record = telemetry_record([summary], prices)
    # (20000 * 3 + 16000 * 0.15 + 1000 * 15) / 1e6 = 0.0774
    assert record["equivalent_cost_usd"] == pytest.approx(0.0774)


def test_find_logs_of_antigravity_uses_the_room_in_the_first_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTIGRAVITY_HOME", raising=False)  # use the home directory of this test
    room = tmp_path / "quant_arena_rooms" / "crypto_cta_v1" / "gemini__run1"
    room.mkdir(parents=True)
    brain = tmp_path / "home" / ".gemini" / "antigravity" / "brain"
    mine = write_log(brain / "aaa" / ".system_generated" / "logs" / "transcript_full.jsonl", antigravity_records(str(room)))
    write_log(brain / "bbb" / ".system_generated" / "logs" / "transcript_full.jsonl", antigravity_records("/another/room"))

    assert find_logs(room, home=tmp_path / "home") == [mine]
