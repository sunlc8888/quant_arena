"""Read the local session logs of an AI tool: tokens, cost, and the actions of the model.

Five formats are known: Claude Code, Codex, Antigravity (the Gemini models), Cursor,
and DeepSeek Harness. The platform reads the logs after a run. It does not follow a
run in real time. A tool without a known log gets "unavailable".

A Cursor log has no token counts, no model name, and no times. It gives only the
actions of the model.

The scan for access out of the limits of a room reads only the actions of the model
(its tool calls and their results). A raw log also contains the system prompt and the
tool definitions of the AI tool, and these contain many words that the scan looks for.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from datetime import UTC
from datetime import datetime
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

import yaml

from arena.config import REPO_ROOT

PRICES_FILE = REPO_ROOT / "models.yaml"
# cache_write_1h: cache writes with a lifetime of 1 hour. Only Claude Code logs give them apart.
TOKEN_KINDS = ("input", "cache_read", "cache_write", "cache_write_1h", "output")
# The record types of an Antigravity session log.
ANTIGRAVITY_TYPES = ("USER_INPUT", "PLANNER_RESPONSE", "GENERIC", "SYSTEM_MESSAGE")
# A DeepSeek Harness session log is a compressed file with this suffix.
COMPRESSED_SUFFIX = ".zstd"
# Text that the developer message of a Codex session contains when the memory of the tool is on.
CODEX_MEMORY = re.compile(r"\.codex/memories\b|\bmemory_summary\b")


@dataclass
class SessionSummary:
    """What the session logs of one run contain."""

    format: str  # "claude-code", "codex", "antigravity", "cursor", or "deepseek-harness"
    files: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    cwds: list[str] = field(default_factory=list)
    api_calls: int = 0
    tool_calls: int = 0
    # input: input tokens that did not come from the cache.
    tokens: dict[str, int] = field(default_factory=lambda: dict.fromkeys(TOKEN_KINDS, 0))
    # The same tokens, for each model. One session can use more than one model, for
    # example a small model for its subagents.
    tokens_by_model: dict[str, dict[str, int]] = field(default_factory=dict)
    first_utc: str | None = None
    last_utc: str | None = None
    # (source, text) for each tool call of the model and for each tool result.
    actions: list[tuple[str, str]] = field(default_factory=list)
    # The reasoning effort levels that the log gives for each model. Not all the tools write them.
    efforts_by_model: dict[str, list[str]] = field(default_factory=dict)
    # The records in which the AI tool gave its memory of earlier sessions to the model.
    tool_memory: list[str] = field(default_factory=list)


def _compressed_lines(path: Path) -> Iterator[str]:
    """Give the text lines of a compressed log file. A damaged end of the file stops the lines."""
    import pyarrow as pa

    pending = b""
    try:
        with pa.OSFile(str(path)) as raw, pa.CompressedInputStream(raw, "zstd") as stream:
            # The tool adds one compressed frame for each write. Small parts: an error at a
            # damaged end loses only the part that the call reads.
            while chunk := stream.read(1 << 12):
                *lines, pending = (pending + chunk).split(b"\n")
                for line in lines:
                    yield line.decode("utf-8", errors="replace")
    except (OSError, pa.ArrowException):
        # The AI tool possibly did not complete the file. Use the lines up to this point.
        pass
    if pending:
        yield pending.decode("utf-8", errors="replace")


def _lines(path: Path) -> Iterator[str]:
    if path.name.endswith(COMPRESSED_SUFFIX):
        yield from _compressed_lines(path)
        return
    with path.open(encoding="utf-8", errors="replace") as handle:
        yield from handle


def _records(path: Path) -> Iterator[tuple[int, dict]]:
    """Give the JSON records of a log file with their line numbers. The function ignores bad lines."""
    for number, line in enumerate(_lines(path), start=1):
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
    """Return the format of a session log, or None for a file that is not a known log."""
    # A log can start with many records of the AI tool itself. Read up to the first known record.
    for _, record in _records(path):
        kind = record.get("type")
        if kind in ("session_meta", "turn_context", "response_item", "event_msg") and "payload" in record:
            return "codex"
        if kind in ("assistant", "user") and isinstance(record.get("message"), dict):
            return "claude-code"
        if kind in ANTIGRAVITY_TYPES and "step_index" in record and "source" in record:
            return "antigravity"
        if kind == "session" and "version" in record and str(record.get("id")).startswith("session-"):
            return "deepseek-harness"
        if kind is None and record.get("role") in ("user", "assistant") and isinstance(record.get("message"), dict):
            return "cursor"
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


def _from_milliseconds(value: object) -> datetime | None:
    """Return the time of a count of milliseconds since 1970, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value / 1000.0, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _note_time(summary: SessionSummary, stamp: object, start: bool = True) -> None:
    """Record a time of a session. ``start`` is False for a time that cannot be the start of the work."""
    moment = _from_milliseconds(stamp)
    if moment is not None:
        stamp = moment.isoformat()
    if isinstance(stamp, str) and stamp:
        if start:
            summary.first_utc = min(summary.first_utc or stamp, stamp)
        summary.last_utc = max(summary.last_utc or stamp, stamp)


def _add(items: list[str], value: object) -> None:
    if isinstance(value, str) and value and value not in items:
        items.append(value)


def _count(summary: SessionSummary, model: str, values: dict[str, int]) -> None:
    """Add the tokens of one model to the totals of a summary."""
    if not any(values.values()):
        return
    bucket = summary.tokens_by_model.setdefault(model, dict.fromkeys(TOKEN_KINDS, 0))
    for kind in TOKEN_KINDS:
        summary.tokens[kind] += values.get(kind, 0)
        bucket[kind] += values.get(kind, 0)


def parse_claude(paths: list[Path]) -> SessionSummary:
    """Read Claude Code session logs (also the logs of its subagents)."""
    summary = SessionSummary("claude-code")
    usage_by_message: dict[str, tuple[str, dict]] = {}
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
                model = message.get("model") if isinstance(message.get("model"), str) else ""
                # The tool writes messages of its own with the model "<synthetic>". No model made
                # them: they are not calls, and their usage is not a cost.
                synthetic = model.startswith("<")
                if not synthetic:
                    _add(summary.models, model)
                    _add(summary.efforts_by_model.setdefault(model or "unknown", []), record.get("effort"))
                # One message can be in more than one record. Count its usage one time.
                if isinstance(message.get("usage"), dict) and not synthetic:
                    key = str(message.get("id") or record.get("requestId") or f"{path.name}:{number}")
                    usage_by_message[key] = (model or "unknown", message["usage"])
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        summary.tool_calls += 1
                        summary.actions.append((source, f"{block.get('name')} {_text(block.get('input'))}"))
            else:
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        summary.actions.append((source, _text(block.get("content"))))

    summary.api_calls = len(usage_by_message)
    for model, usage in usage_by_message.values():
        written = int(usage.get("cache_creation_input_tokens") or 0)
        detail = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
        long_lived = min(written, int(detail.get("ephemeral_1h_input_tokens") or 0))
        _count(
            summary,
            model,
            {
                "input": int(usage.get("input_tokens") or 0),
                "cache_read": int(usage.get("cache_read_input_tokens") or 0),
                "cache_write": written - long_lived,
                "cache_write_1h": long_lived,
                "output": int(usage.get("output_tokens") or 0),
            },
        )
    return summary


def parse_codex(paths: list[Path]) -> SessionSummary:
    """Read Codex session logs (rollout files)."""
    summary = SessionSummary("codex")
    for path in paths:
        summary.files.append(path.name)
        last_total: dict | None = None
        file_models: list[str] = []
        for number, record in _records(path):
            payload = record.get("payload")
            if not isinstance(payload, dict):
                continue
            kind, sub = record.get("type"), payload.get("type")
            source = f"{path.name}:{number}"
            _note_time(summary, record.get("timestamp"))
            if kind == "response_item" and sub == "message" and payload.get("role") == "developer":
                # With its memory on, Codex puts a summary of earlier sessions into this message.
                if CODEX_MEMORY.search(_text(payload.get("content"))):
                    _add(summary.tool_memory, source)
            if kind in ("session_meta", "turn_context"):
                _add(summary.cwds, payload.get("cwd"))
                _add(summary.models, payload.get("model"))
                _add(file_models, payload.get("model"))
                if isinstance(payload.get("model"), str):
                    _add(summary.efforts_by_model.setdefault(payload["model"], []), payload.get("effort"))
            elif kind == "event_msg" and sub == "token_count":
                info = payload.get("info")
                if isinstance(info, dict) and isinstance(info.get("total_token_usage"), dict):
                    # The value is the total of the session up to this point. The tool can
                    # write the same total again. Only a new total is a new call.
                    if info["total_token_usage"] != last_total:
                        summary.api_calls += 1
                    last_total = info["total_token_usage"]
            elif kind == "response_item" and sub in ("function_call", "custom_tool_call", "local_shell_call"):
                summary.tool_calls += 1
                call = payload.get("arguments") or payload.get("input") or payload.get("action")
                summary.actions.append((source, f"{payload.get('name') or sub} {_text(call)}"))
            elif kind == "response_item" and sub in ("function_call_output", "custom_tool_call_output"):
                summary.actions.append((source, _text(payload.get("output"))))
        if last_total:
            cached = int(last_total.get("cached_input_tokens") or 0)
            written = int(last_total.get("cache_write_input_tokens") or 0)
            # The log gives one total for the session. If the session changed its model,
            # the tokens of each model are not known, and the name below has no price.
            model = "+".join(file_models) or "unknown"
            _count(
                summary,
                model,
                {
                    # The input count of Codex contains the tokens from the cache.
                    "input": max(0, int(last_total.get("input_tokens") or 0) - cached - written),
                    "cache_read": cached,
                    "cache_write": written,
                    "output": int(last_total.get("output_tokens") or 0),
                },
            )
    return summary


def parse_antigravity(paths: list[Path]) -> SessionSummary:
    """Read Antigravity session logs (``transcript_full.jsonl`` of a conversation).

    A PLANNER_RESPONSE record is one call of the model, with its tokens and its tool
    calls. A GENERIC record is the result of a tool. The input count does not contain
    the tokens from the cache. The log gives no work directory.
    """
    summary = SessionSummary("antigravity")
    for path in paths:
        summary.files.append(path.name)
        for number, record in _records(path):
            kind = record.get("type")
            if kind not in ANTIGRAVITY_TYPES:
                continue
            source = f"{path.name}:{number}"
            if kind != "SYSTEM_MESSAGE":
                _note_time(summary, record.get("created_at"))
            if kind == "PLANNER_RESPONSE":
                model = record.get("model") if isinstance(record.get("model"), str) and record.get("model") else "unknown"
                _add(summary.models, model)
                if isinstance(record.get("input_tokens"), (int, float)):
                    summary.api_calls += 1
                    _count(
                        summary,
                        model,
                        {
                            "input": int(record.get("input_tokens") or 0),
                            "cache_read": int(record.get("cache_read_tokens") or 0),
                            "output": int(record.get("output_tokens") or 0),
                        },
                    )
                for call in record.get("tool_calls") or []:
                    if isinstance(call, dict):
                        summary.tool_calls += 1
                        arguments = call.get("args")
                        summary.actions.append((source, f"{call.get('name')} {_text(arguments)}"))
                        if isinstance(arguments, dict):
                            _add(summary.cwds, arguments.get("Cwd"))
            elif kind == "GENERIC":
                summary.actions.append((source, _text(record.get("content"))))
    return summary


def parse_cursor(paths: list[Path]) -> SessionSummary:
    """Read Cursor session logs (the files below ``agent-transcripts``).

    A record is one message of the user or of the model. The log has no token counts,
    no model name, no times, and no work directory. Thus the platform cannot calculate
    a cost for a Cursor run, and it cannot compare the model with the model of the room.
    """
    summary = SessionSummary("cursor")
    for path in paths:
        summary.files.append(path.name)
        for number, record in _records(path):
            role, message = record.get("role"), record.get("message")
            if role not in ("user", "assistant") or not isinstance(message, dict):
                continue
            content = message.get("content")
            source = f"{path.name}:{number}"
            if role == "assistant":
                summary.api_calls += 1
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if role == "assistant" and block.get("type") == "tool_use":
                    summary.tool_calls += 1
                    name, value = block.get("name"), block.get("input")
                    if name == "CallDynamicTool" and isinstance(value, dict):
                        # This tool calls a different tool. Put the name of that tool first: the scan reads it.
                        target = f"{value.get('namespace')}.{value.get('toolName')}"
                        summary.actions.append((source, f"{name} {target} {_text(value.get('arguments'))}"))
                    else:
                        summary.actions.append((source, f"{name} {_text(value)}"))
                elif block.get("type") == "tool_result":
                    summary.actions.append((source, _text(block.get("content"))))
    return summary


def _block_text(content: object) -> str:
    """Return the text blocks of a message of DeepSeek Harness. A block can also be an attached file."""
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return "\n".join(block["text"] for block in blocks if isinstance(block, dict) and isinstance(block.get("text"), str))


# The records of DeepSeek Harness that show the setup of a session, not its work. The operator
# can open a session and select the model a long time before the first message.
SETUP_RECORDS = frozenset(
    {
        "session",
        "permission/preset",
        "sandbox/mode",
        "approval/policy",
        "command/run",
        "command/done",
        "model/selection",
        "agent/inbox/spliced",
    }
)
# The records of DeepSeek Harness that show that the model did something in a turn.
WORK_RECORDS = frozenset(
    {"assistant/message", "compaction/summary", "tool/call", "tool/ptc-dispatch-start", "tool/ptc-dispatch", "tool/result"}
)


def parse_deepseek_harness(paths: list[Path]) -> SessionSummary:
    """Read DeepSeek Harness session logs (``session.v4.jsonl.zstd``).

    The first record gives the work directory. An ``assistant/message`` record is one
    call of the model, with its tokens. The input count does not contain the tokens
    from the cache. The model can call a tool directly (``tool/call``), and the code
    of a ``run_code`` call can call more tools (``tool/ptc-dispatch-start``).

    A request can fail before the model does something, for example because the operator
    selected a model that the service does not have. Such a turn is not the start of the
    work: the operator sends the prompt again later.
    """
    summary = SessionSummary("deepseek-harness")
    for path in paths:
        summary.files.append(path.name)
        # The times of the current turn, until the model does something in it. None: no such turn.
        waiting: list[object] | None = None
        for number, record in _records(path):
            kind = record.get("type")
            data = record.get("data") if isinstance(record.get("data"), dict) else {}
            source = f"{path.name}:{number}"
            if kind == "session":
                _add(summary.cwds, record.get("cwd"))
                continue
            if kind == "turn/start":
                waiting = []
            elif kind in WORK_RECORDS and waiting is not None:
                for stamp in waiting:
                    _note_time(summary, stamp)
                waiting = None
            if kind not in SETUP_RECORDS:
                if waiting is None:
                    _note_time(summary, record.get("time"))
                else:
                    waiting.append(record.get("time"))
            if kind == "turn/end" and waiting is not None:
                reason = data.get("reason") if isinstance(data.get("reason"), dict) else {}
                for stamp in waiting:
                    _note_time(summary, stamp, start=reason.get("kind") != "error")
                waiting = None
            if kind == "request/header":
                # The settings of the request: the model and its reasoning effort level.
                header = data.get("header") if isinstance(data.get("header"), dict) else {}
                config = header.get("config") if isinstance(header.get("config"), dict) else {}
                if isinstance(config.get("model"), str):
                    _add(summary.efforts_by_model.setdefault(config["model"], []), config.get("reasoningEffort"))
            usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
            if kind in ("assistant/message", "compaction/summary"):
                message = data.get("message") if isinstance(data.get("message"), dict) else {}
                origin = message.get("source") if isinstance(message.get("source"), dict) else {}
                model = origin.get("model") or data.get("model")
                model = model if isinstance(model, str) and model else "unknown"
                _add(summary.models, model)
                if usage is not None:
                    summary.api_calls += 1
                    _count(
                        summary,
                        model,
                        {
                            "input": int(usage.get("inputTokens") or 0),
                            "cache_read": int(usage.get("cacheReadTokens") or 0),
                            "cache_write": int(usage.get("cacheWriteTokens") or 0),
                            "output": int(usage.get("outputTokens") or 0),
                        },
                    )
            elif kind in ("tool/call", "tool/ptc-dispatch-start"):
                # A call from the code of run_code is an action, but it is not a call of the model.
                summary.tool_calls += kind == "tool/call"
                summary.actions.append((source, f"{data.get('name')} {_text(data.get('arguments'))}"))
            elif kind == "tool/result":
                message = data.get("message") if isinstance(data.get("message"), dict) else {}
                summary.actions.append((source, _block_text(message.get("content"))))
            elif kind == "tool/ptc-dispatch":
                summary.actions.append((source, _block_text(data.get("content"))))
        # A log that stops in the middle of a turn: the result of the request is not known.
        for stamp in waiting or []:
            _note_time(summary, stamp)
    return summary


def session_time_range(path: Path) -> tuple[datetime | None, datetime | None]:
    """Return the first time and the last time of a session log, or (None, None).

    The times come from the records. A Cursor log has no time in its records. For such
    a log, the result is the time when the file started and the time of its last change.
    The setup records of DeepSeek Harness count only if the log has no other record.
    """
    first = last = None
    setup: list[datetime] = []
    records = 0
    for _, record in _records(path):
        records += 1
        stamp = record.get("timestamp") or record.get("created_at")
        moment = _from_milliseconds(record.get("time", record.get("createdAt")))
        if moment is None:
            if not isinstance(stamp, str):
                continue
            try:
                moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except ValueError:
                continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        if record.get("type") in SETUP_RECORDS:
            setup.append(moment)
            continue
        first = moment if first is None or moment < first else first
        last = moment if last is None or moment > last else last
    if first is None and setup:
        return min(setup), max(setup)
    if first is None and records:
        try:
            status = path.stat()
        except OSError:
            return None, None
        last = datetime.fromtimestamp(status.st_mtime, UTC)
        first = datetime.fromtimestamp(getattr(status, "st_birthtime", status.st_mtime), UTC)
    return first, last


def parse_logs(paths: list[Path]) -> list[SessionSummary]:
    """Read session logs of the known formats. Return one summary for each format."""
    groups: dict[str, list[Path]] = {}
    for path in paths:
        kind = detect_format(path)
        if kind:
            groups.setdefault(kind, []).append(path)
    parsers = {
        "claude-code": parse_claude,
        "codex": parse_codex,
        "antigravity": parse_antigravity,
        "cursor": parse_cursor,
        "deepseek-harness": parse_deepseek_harness,
    }
    return [parsers[kind](files) for kind, files in groups.items()]


def find_logs(room: Path, home: Path | None = None) -> list[Path]:
    """Find the session logs of the AI tools that worked in a room directory.

    Claude Code keeps one directory for each work directory. Codex keeps all its sessions
    in one tree, and each session records its work directory. Antigravity keeps one
    directory for each conversation, and its log gives no work directory. The start
    prompt of a room names the room, thus a conversation whose first user message
    contains the path of the room is a session of that room. Cursor keeps one
    directory for each work directory. Since version 3.36, its name is Grok Build, and it
    keeps them in ``~/.grok/agent-host-daemon``. DeepSeek Harness keeps all its sessions in one
    tree, and the first record of a session gives its work directory.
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

    antigravity_root = Path(os.environ.get("ANTIGRAVITY_HOME") or home / ".gemini" / "antigravity") / "brain"
    if antigravity_root.is_dir():
        for path in sorted(antigravity_root.glob("*/.system_generated/logs/transcript_full.jsonl")):
            for _, record in _records(path):
                if record.get("type") == "USER_INPUT":
                    if str(room) in _text(record.get("content")):
                        found.append(path)
                    break

    cursor_root = Path(os.environ.get("CURSOR_CONFIG_DIR") or home / ".cursor") / "projects"
    for root in (cursor_root, home / ".grok" / "agent-host-daemon" / "projects"):
        if not root.is_dir():
            continue
        # The name of a project directory is the work directory with "-" for each other character.
        key = _cursor_key(str(room))
        for project in sorted(root.iterdir()):
            if project.is_dir() and _cursor_key(project.name) == key:
                found.extend(sorted((project / "agent-transcripts").rglob("*.jsonl")))

    harness_root = Path(os.environ.get("DSH_HOME") or home / ".dsh") / "sessions"
    if harness_root.is_dir():
        for path in sorted(harness_root.glob(f"*/*/session*.jsonl{COMPRESSED_SUFFIX}")):
            for _, record in _records(path):
                if record.get("type") == "session":
                    if Path(str(record.get("cwd") or "/nonexistent")).resolve() == room:
                        found.append(path)
                break
    return found


def _cursor_key(text: str) -> str:
    """Return a path or a directory name in the form that Cursor uses for a project directory."""
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()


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
    ``tokens`` are the tokens of one model, and ``models`` must contain only that model.
    For a run with more than one model, use ``cost_of_models``.
    """
    if len(models) != 1:
        return None
    # A key applies to the same model id, and to an id that continues with "-". The longest key wins.
    # Capital letters make no difference: a provider can write "minimax-m4" for "MiniMax-M4".
    model = models[0].lower()
    matches = [name for name in prices if model == name.lower() or model.startswith(name.lower() + "-")]
    if not matches:
        return None
    price = dict(prices[max(matches, key=len)])
    # A vendor without a separate price for a long cache lifetime uses its cache write price.
    price.setdefault("cache_write_1h", price.get("cache_write"))
    try:
        return sum(tokens.get(kind, 0) / 1_000_000 * float(price[kind]) for kind in TOKEN_KINDS)
    except (KeyError, TypeError, ValueError):
        return None


def cost_of_models(
    tokens_by_model: dict[str, dict[str, int]],
    prices: dict[str, dict[str, float]],
) -> tuple[float | None, dict[str, float | None]]:
    """Return (the total cost, the cost of each model) at the public prices.

    The total is None if a model that used tokens has no price, or if no model used tokens.
    """
    detail = {
        model: equivalent_cost(tokens, [model], prices)
        for model, tokens in tokens_by_model.items()
        if any(tokens.values())
    }
    if not detail or any(value is None for value in detail.values()):
        return None, detail
    return sum(detail.values()), detail


def telemetry_record(summaries: list[SessionSummary], prices: dict[str, dict[str, float]]) -> dict:
    """Return the telemetry part of ``run.json``."""
    if not summaries:
        return {"status": "unavailable"}
    tokens = dict.fromkeys(TOKEN_KINDS, 0)
    tokens_by_model: dict[str, dict[str, int]] = {}
    models: list[str] = []
    efforts: dict[str, list[str]] = {}
    for summary in summaries:
        for model, levels in summary.efforts_by_model.items():
            for level in levels:
                _add(efforts.setdefault(model, []), level)
        for kind in TOKEN_KINDS:
            tokens[kind] += summary.tokens[kind]
        for model, values in summary.tokens_by_model.items():
            bucket = tokens_by_model.setdefault(model, dict.fromkeys(TOKEN_KINDS, 0))
            for kind in TOKEN_KINDS:
                bucket[kind] += values[kind]
        for model in summary.models:
            _add(models, model)
    total_cost, cost_by_model = cost_of_models(tokens_by_model, prices)
    return {
        "status": "ok",
        "formats": [summary.format for summary in summaries],
        "files": sorted({name for summary in summaries for name in summary.files}),
        "models": models,
        "efforts_by_model": {model: levels for model, levels in efforts.items() if levels},
        "work_directories": sorted({cwd for summary in summaries for cwd in summary.cwds}),
        "api_calls": sum(summary.api_calls for summary in summaries),
        "tool_calls": sum(summary.tool_calls for summary in summaries),
        "tokens": tokens,
        "tokens_by_model": tokens_by_model,
        "equivalent_cost_usd": total_cost,
        "equivalent_cost_by_model": cost_by_model,
        # False for a log that gives no token counts. Then the cost is not known.
        "tokens_recorded": any(tokens.values()),
        "tool_memory": sorted({source for summary in summaries for source in summary.tool_memory}),
        "first_utc": min((s.first_utc for s in summaries if s.first_utc), default=None),
        "last_utc": max((s.last_utc for s in summaries if s.last_utc), default=None),
    }
