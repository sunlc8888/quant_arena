"""Read the local session logs of an AI tool: tokens, cost, and the actions of the model.

Two formats are known: Claude Code and Codex. The platform reads the logs after a run.
It does not follow a run in real time. A tool without a known log gets "unavailable".

The scan for access out of the limits of a room reads only the actions of the model
(its tool calls and their results). A raw log also contains the system prompt and the
tool definitions of the AI tool, and these contain many words that the scan looks for.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

import yaml

from arena.config import REPO_ROOT

PRICES_FILE = REPO_ROOT / "models.yaml"
# cache_write_1h: cache writes with a lifetime of 1 hour. Only Claude Code logs give them apart.
TOKEN_KINDS = ("input", "cache_read", "cache_write", "cache_write_1h", "output")


@dataclass
class SessionSummary:
    """What the session logs of one run contain."""

    format: str  # "claude-code" or "codex"
    files: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    cwds: list[str] = field(default_factory=list)
    api_calls: int = 0
    tool_calls: int = 0
    # input: input tokens that did not come from the cache.
    tokens: dict[str, int] = field(default_factory=lambda: dict.fromkeys(TOKEN_KINDS, 0))
    first_utc: str | None = None
    last_utc: str | None = None
    # (source, text) for each tool call of the model and for each tool result.
    actions: list[tuple[str, str]] = field(default_factory=list)


def _records(path: Path) -> Iterator[tuple[int, dict]]:
    """Give the JSON records of a log file with their line numbers. The function ignores bad lines."""
    with path.open(encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                yield number, record


def detect_format(path: Path) -> str | None:
    """Return the format of a session log: "claude-code", "codex", or None."""
    # A log can start with many records of the AI tool itself. Read up to the first known record.
    for _, record in _records(path):
        kind = record.get("type")
        if kind in ("session_meta", "turn_context", "response_item", "event_msg") and "payload" in record:
            return "codex"
        if kind in ("assistant", "user") and isinstance(record.get("message"), dict):
            return "claude-code"
    return None


def _text(value: object) -> str:
    """Return the text of a tool input or a tool result."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_text(item) for item in value)
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        if "content" in value and set(value) <= {"type", "content", "tool_use_id", "is_error"}:
            return _text(value["content"])
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def _note_time(summary: SessionSummary, stamp: object) -> None:
    if isinstance(stamp, str) and stamp:
        summary.first_utc = min(summary.first_utc or stamp, stamp)
        summary.last_utc = max(summary.last_utc or stamp, stamp)


def _add(items: list[str], value: object) -> None:
    if isinstance(value, str) and value and value not in items:
        items.append(value)


def parse_claude(paths: list[Path]) -> SessionSummary:
    """Read Claude Code session logs (also the logs of its subagents)."""
    summary = SessionSummary("claude-code")
    usage_by_message: dict[str, dict] = {}
    for path in paths:
        summary.files.append(path.name)
        for number, record in _records(path):
            kind = record.get("type")
            message = record.get("message")
            if kind not in ("assistant", "user") or not isinstance(message, dict):
                # Other records hold the system prompt, the tool list, and internal state.
                continue
            _add(summary.cwds, record.get("cwd"))
            _note_time(summary, record.get("timestamp"))
            content = message.get("content")
            blocks = content if isinstance(content, list) else []
            source = f"{path.name}:{number}"
            if kind == "assistant":
                _add(summary.models, message.get("model"))
                # One message can be in more than one record. Count its usage one time.
                if isinstance(message.get("usage"), dict):
                    key = str(message.get("id") or record.get("requestId") or f"{path.name}:{number}")
                    usage_by_message[key] = message["usage"]
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        summary.tool_calls += 1
                        summary.actions.append((source, f"{block.get('name')} {_text(block.get('input'))}"))
            else:
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        summary.actions.append((source, _text(block.get("content"))))

    summary.api_calls = len(usage_by_message)
    for usage in usage_by_message.values():
        summary.tokens["input"] += int(usage.get("input_tokens") or 0)
        summary.tokens["cache_read"] += int(usage.get("cache_read_input_tokens") or 0)
        written = int(usage.get("cache_creation_input_tokens") or 0)
        detail = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
        long_lived = min(written, int(detail.get("ephemeral_1h_input_tokens") or 0))
        summary.tokens["cache_write_1h"] += long_lived
        summary.tokens["cache_write"] += written - long_lived
        summary.tokens["output"] += int(usage.get("output_tokens") or 0)
    return summary


def parse_codex(paths: list[Path]) -> SessionSummary:
    """Read Codex session logs (rollout files)."""
    summary = SessionSummary("codex")
    for path in paths:
        summary.files.append(path.name)
        last_total: dict | None = None
        for number, record in _records(path):
            payload = record.get("payload")
            if not isinstance(payload, dict):
                continue
            kind, sub = record.get("type"), payload.get("type")
            source = f"{path.name}:{number}"
            _note_time(summary, record.get("timestamp"))
            if kind in ("session_meta", "turn_context"):
                _add(summary.cwds, payload.get("cwd"))
                _add(summary.models, payload.get("model"))
            elif kind == "event_msg" and sub == "token_count":
                info = payload.get("info")
                if isinstance(info, dict) and isinstance(info.get("total_token_usage"), dict):
                    # The value is the total of the session up to this point.
                    last_total = info["total_token_usage"]
                    summary.api_calls += 1
            elif kind == "response_item" and sub in ("function_call", "custom_tool_call", "local_shell_call"):
                summary.tool_calls += 1
                call = payload.get("arguments") or payload.get("input") or payload.get("action")
                summary.actions.append((source, f"{payload.get('name') or sub} {_text(call)}"))
            elif kind == "response_item" and sub in ("function_call_output", "custom_tool_call_output"):
                summary.actions.append((source, _text(payload.get("output"))))
        if last_total:
            cached = int(last_total.get("cached_input_tokens") or 0)
            written = int(last_total.get("cache_write_input_tokens") or 0)
            # The input count of Codex contains the tokens from the cache.
            summary.tokens["input"] += max(0, int(last_total.get("input_tokens") or 0) - cached - written)
            summary.tokens["cache_read"] += cached
            summary.tokens["cache_write"] += written
            summary.tokens["output"] += int(last_total.get("output_tokens") or 0)
    return summary


def parse_logs(paths: list[Path]) -> list[SessionSummary]:
    """Read session logs of the known formats. Return one summary for each format."""
    groups: dict[str, list[Path]] = {}
    for path in paths:
        kind = detect_format(path)
        if kind:
            groups.setdefault(kind, []).append(path)
    parsers = {"claude-code": parse_claude, "codex": parse_codex}
    return [parsers[kind](files) for kind, files in groups.items()]


def find_logs(room: Path, home: Path | None = None) -> list[Path]:
    """Find the session logs of the AI tools that worked in a room directory.

    Claude Code keeps one directory for each work directory. Codex keeps all its sessions
    in one tree, and each session records its work directory.
    """
    home = home or Path.home()
    room = room.resolve()
    found: list[Path] = []

    claude_root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "projects"
    project = claude_root / re.sub(r"[^A-Za-z0-9]", "-", str(room))
    if project.is_dir():
        found.extend(sorted(project.glob("*.jsonl")))
        found.extend(sorted(project.glob("*/subagents/*.jsonl")))

    codex_root = Path(os.environ.get("CODEX_HOME") or home / ".codex") / "sessions"
    if codex_root.is_dir():
        for path in sorted(codex_root.rglob("rollout-*.jsonl")):
            for _, record in _records(path):
                payload = record.get("payload")
                if record.get("type") == "session_meta" and isinstance(payload, dict):
                    if Path(str(payload.get("cwd") or "/nonexistent")).resolve() == room:
                        found.append(path)
                    break
    return found


def load_prices(path: Path | None = None) -> dict[str, dict[str, float]]:
    """Load the price table: USD for one million tokens, for each model id."""
    path = path or PRICES_FILE
    if not path.is_file():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(model): dict(price) for model, price in (raw.get("prices") or {}).items() if price}


def equivalent_cost(tokens: dict[str, int], models: list[str], prices: dict[str, dict[str, float]]) -> float | None:
    """Return the cost of the tokens at the public prices, or None if a price is not available.

    A subscription has no bill for each call. Thus this value is an equivalent cost.
    If a run used more than one model, the result is None, because the logs do not
    give the tokens of each model in the two formats.
    """
    if len(models) != 1:
        return None
    # A key applies to the same model id, and to an id that continues with "-". The longest key wins.
    model = models[0]
    matches = [name for name in prices if model == name or model.startswith(name + "-")]
    if not matches:
        return None
    price = dict(prices[max(matches, key=len)])
    # A vendor without a separate price for a long cache lifetime uses its cache write price.
    price.setdefault("cache_write_1h", price.get("cache_write"))
    try:
        return sum(tokens.get(kind, 0) / 1_000_000 * float(price[kind]) for kind in TOKEN_KINDS)
    except (KeyError, TypeError, ValueError):
        return None


def telemetry_record(summaries: list[SessionSummary], prices: dict[str, dict[str, float]]) -> dict:
    """Return the telemetry part of ``run.json``."""
    if not summaries:
        return {"status": "unavailable"}
    tokens = dict.fromkeys(TOKEN_KINDS, 0)
    models: list[str] = []
    for summary in summaries:
        for kind in TOKEN_KINDS:
            tokens[kind] += summary.tokens[kind]
        for model in summary.models:
            _add(models, model)
    return {
        "status": "ok",
        "formats": [summary.format for summary in summaries],
        "files": sorted({name for summary in summaries for name in summary.files}),
        "models": models,
        "work_directories": sorted({cwd for summary in summaries for cwd in summary.cwds}),
        "api_calls": sum(summary.api_calls for summary in summaries),
        "tool_calls": sum(summary.tool_calls for summary in summaries),
        "tokens": tokens,
        "equivalent_cost_usd": equivalent_cost(tokens, models, prices),
        "first_utc": min((s.first_utc for s in summaries if s.first_utc), default=None),
        "last_utc": max((s.last_utc for s in summaries if s.last_utc), default=None),
    }
