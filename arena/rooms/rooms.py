"""Create, start, and freeze the room of one run.

A room is the work directory of one contestant model for one run. The operator starts
the model by hand in the AI tool of that model. The platform does not start a tool.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import sys
from datetime import UTC
from datetime import datetime
from datetime import timedelta
from pathlib import Path
from string import Template

import arena
from arena.challenge import Challenge
from arena.config import REPO_ROOT
from arena.config import Paths
from arena.judge import labels
from arena.rooms.scan import Hit
from arena.rooms.scan import scan_room
from arena.rooms.telemetry import find_logs
from arena.rooms.telemetry import load_prices
from arena.rooms.telemetry import parse_logs
from arena.rooms.telemetry import session_time_range
from arena.rooms.telemetry import telemetry_record

TEMPLATE_DIR = REPO_ROOT / "room_template"
TEMPLATE_DOCS = ("GOAL.md", "README_FOR_MODEL.md")
# Permitted time between the end of a backtest and the write of its snapshot.
SNAPSHOT_SLACK_SECONDS = 120
# Permitted time between the first message of a session and the first command of the
# platform, which starts the time of the room. More than this is work before the start.
LEAD_LIMIT_SECONDS = 300

# What a Claude Code session in a room cannot use. A tool name in "deny" removes the tool
# from the session. A contestant model needs only files and a shell.
CLAUDE_DENY = [
    "WebFetch",
    "WebSearch",
    "Bash(curl *)",
    "Bash(wget *)",
    # All the tools of connected servers. The desktop app gives a session many of them:
    # browsers, control of the computer, a terminal, other sessions, and more.
    "mcp__*",
    # The same servers by name, in case a version of the tool does not accept the pattern above.
    "mcp__Claude_Browser",
    "mcp__claude-in-chrome",
    "mcp__Control_Chrome",
    "mcp__computer-use",
    "mcp__cua-driver",
    "mcp__Control_your_Mac",
    "mcp__remote-devices",
    "mcp__terminal",
    "mcp__claude-artifacts",
    "mcp__claude-code-remote",
    "mcp__codebase-memory",
    "mcp__scheduled-tasks",
    "mcp__mcp-registry",
    "mcp__ccd_session",
    "mcp__ccd_session_mgmt",
    "mcp__ccd_directory",
    "mcp__ccd_host",
    "mcp__ccd_settings",
    "mcp__ccd_connectors",
]

# Settings files of the AI tools. Each room gets all of them, thus all rooms are the same.
# They turn off the web tools of each tool. They cannot make sure that a tool has no
# network: a shell command can still use it. The scan after the run is the second control.
TOOL_SETTINGS: dict[str, str] = {
    ".claude/settings.json": json.dumps({"permissions": {"deny": CLAUDE_DENY}}, indent=2) + "\n",
    # Codex reads this file only after the operator trusts the project.
    ".codex/config.toml": (
        "# Written by the platform. Do not change this file.\n"
        'web_search = "disabled"\n'
        'sandbox_mode = "workspace-write"\n'
        "\n"
        "[sandbox_workspace_write]\n"
        "network_access = false\n"
        "\n"
        # The memory of Codex holds summaries of earlier sessions, also of earlier runs.
        "[features]\n"
        "memories = false\n"
    ),
    # Gemini CLI reads this file only in a trusted folder.
    ".gemini/settings.json": json.dumps(
        {"tools": {"exclude": ["google_web_search", "web_fetch"], "sandboxNetworkAccess": False}},
        indent=2,
    )
    + "\n",
}
START_PROMPT = TEMPLATE_DIR / "START_PROMPT.md"
# The start script of a room. The platform keeps its hash together with the hashes of the settings files.
LAUNCHER = "arena"
# The files that a backtest command writes into logs/.
LOG_NAME = re.compile(r"backtest_(\d+)\.json|strategy_(\d+)\.py")


class RoomError(Exception):
    """A room command cannot continue."""


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


def slug(text: str) -> str:
    """Make a short name that is safe in a file path."""
    return re.sub(r"[^A-Za-z0-9.]+", "-", text.strip()).strip("-").lower()


def room_name(tool: str, model: str, run: int, contestant: str | None = None) -> str:
    """Return the name of a room: the contestant model and the run number.

    The name of a contestant from models.yaml is the first part. Without it, the first
    part is the tool and the model. The effort level is not in the name. The record of
    the room has it.
    """
    stem = slug(contestant or "") or "-".join(slug(part) for part in (tool, model) if slug(part))
    return f"{stem}__run{run}"


def render_template(challenge: Challenge, paths: Paths) -> dict[str, bytes]:
    """Return the files that are the same in all the rooms of a challenge."""
    rules = challenge.rules
    values = {
        "challenge_id": challenge.id,
        "task": challenge.task,
        "symbol_count": len(challenge.symbols),
        "symbols": "、".join(challenge.symbols),
        "starting_balance": f"{rules.starting_balance:,.0f}",
        "cost_bps": f"{rules.cost_rate * 10_000:g}",
        "max_weight": f"{rules.max_weight:g}",
        "max_leverage": f"{rules.max_leverage:g}",
        "max_lookback_days": rules.max_lookback_days,
        "train_start": challenge.train.start.isoformat(),
        "train_end": challenge.train.end.isoformat(),
        "valid_start": challenge.valid.start.isoformat(),
        "valid_end": challenge.valid.end.isoformat(),
        "budget_minutes": challenge.budget_minutes,
        "evaluate_backtest_minutes": challenge.evaluate_backtest_minutes,
        "tables_dir": str(paths.data_root / challenge.id / "tables"),
        "python": str(Path(sys.prefix) / "bin" / "python"),
    }
    files = {
        name: Template((TEMPLATE_DIR / name).read_text(encoding="utf-8")).substitute(values).encode("utf-8")
        for name in TEMPLATE_DOCS
    }
    files["strategy.py"] = (TEMPLATE_DIR / "strategy.py").read_bytes()
    for name, text in TOOL_SETTINGS.items():
        files[name] = text.encode("utf-8")
    return files


def start_prompt(room: Path) -> str:
    """Return the start prompt of a room. It names the directory of the room.

    Thus the contestant model knows its run directory, and it can stop if the session is
    in a different directory.
    """
    text = START_PROMPT.read_text(encoding="utf-8").strip()
    return Template(text).substitute(room_dir=str(room))


def prompt_path(paths: Paths, room: Path) -> Path:
    """Return the file that holds the start prompt of a room. The file is not in the room."""
    return _state_path(paths, room.parent.name, room.name).with_suffix(".prompt.txt")


def template_hash(files: dict[str, bytes]) -> str:
    """Return one SHA-256 for the template files of a room."""
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8") + b"\0" + files[name] + b"\0")
    return digest.hexdigest()


def hash_directory(directory: Path) -> str:
    """Return one SHA-256 for all the files of a directory."""
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        relative = str(path.relative_to(directory)).encode("utf-8")
        if path.is_symlink():
            # Do not read through a link. Its target is possibly not in the directory.
            digest.update(relative + b"\0link\0" + os.readlink(path).encode("utf-8"))
        elif path.is_file():
            digest.update(relative + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _state_path(paths: Paths, challenge_id: str, name: str) -> Path:
    """Return the record of a room that is not in the room.

    The copy in the room is for the contestant model. The timing uses this record.
    """
    return paths.rooms_root / challenge_id / ".arena" / f"{name}.json"


def _write_record(paths: Paths, room: Path, record: dict) -> None:
    text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    state = _state_path(paths, record["challenge"], record["name"])
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(text, encoding="utf-8")
    (room / "room.json").write_text(text, encoding="utf-8")


def find_room(paths: Paths, room: str | Path) -> Path:
    """Return a room directory from its path or from its name.

    The record of the platform says which directories are rooms. The file ``room.json``
    in a room does not: the contestant model can change it or remove it.
    """
    path = Path(room)
    if path.is_dir():
        path = path.resolve()
        if _state_path(paths, path.parent.name, path.name).is_file():
            return path
    matches = []
    for state in sorted(paths.rooms_root.glob(f"*/.arena/{room}.json")):
        candidate = state.parent.parent / state.name.removesuffix(".json")
        if candidate.is_dir():
            matches.append(candidate.resolve())
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise RoomError(f"No room with the path or the name {room}.")
    raise RoomError(f"More than one room has the name {room}. Give the full path.")


def load_record(paths: Paths, room: Path) -> dict:
    """Return the record of a room from the copy that is not in the room.

    ``_copy_changed`` is True if ``room.json`` in the room is not the same as the record,
    is not there, or is not readable.
    """
    state = _state_path(paths, room.parent.name, room.name)
    if not state.is_file():
        raise RoomError(f"The platform has no record of the room {room.name}.")
    record = json.loads(state.read_text(encoding="utf-8"))
    try:
        copy = json.loads((room / "room.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        copy = None
    record["_copy_changed"] = copy != record
    return record


def logs_mirror(paths: Paths, room: Path) -> Path:
    """Return the directory where the platform keeps its own copy of the backtest records of a room.

    The contestant model can write into ``logs/`` in the room. This copy is not in the room.
    """
    return _state_path(paths, room.parent.name, room.name).with_suffix(".logs")


def backtest_logs(directory: Path) -> list[tuple[int, Path]]:
    """Return (number, file) for each backtest record of a logs directory, in the sequence of the numbers.

    Only a name of the form ``backtest_<digits>.json`` is a record. Other files are not.
    """
    found = []
    if directory.is_dir():
        for path in directory.iterdir():
            match = re.fullmatch(r"backtest_(\d+)\.json", path.name)
            if match and path.is_file() and not path.is_symlink():
                found.append((int(match.group(1)), path))
    return sorted(found)


def restore_logs(logs: Path, mirror: Path) -> list[Hit]:
    """Make the backtest records of a frozen room the same as the copy of the platform.

    Return one hit for each record in the room that was changed, removed, or added.
    """
    hits: list[Hit] = []
    if logs.is_symlink() or (logs.exists() and not logs.is_dir()):
        hits.append(Hit("logs", 0, "backtest records changed", "logs is not a directory"))
        logs.unlink()
    logs.mkdir(exist_ok=True)
    expected = {path.name: path for path in mirror.iterdir() if path.is_file()}
    for name, source in sorted(expected.items()):
        target = logs / name
        same = target.is_file() and not target.is_symlink() and target.read_bytes() == source.read_bytes()
        if not same:
            hits.append(Hit(f"logs/{name}", 0, "backtest records changed", "the file is not the one that the platform wrote"))
            _remove(target)
            shutil.copy2(source, target)
    for path in sorted(logs.iterdir()):
        if LOG_NAME.fullmatch(path.name) and path.name not in expected:
            hits.append(Hit(f"logs/{path.name}", 0, "backtest records changed", "the platform did not write this file"))
            _remove(path)
    return hits


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.is_symlink() or path.exists():
        path.unlink()


def create_room(
    challenge: Challenge,
    paths: Paths,
    *,
    tool: str,
    model: str,
    effort: str,
    run: int,
    offline: bool,
    now: datetime | None = None,
    contestant: str | None = None,
    model_id: str | None = None,
) -> Path:
    """Create a new room from the template. Return the room directory.

    ``contestant`` is the name of a contestant model from models.yaml. ``model_id`` is
    the id of its model in the session log of the AI tool. The freeze step compares it
    with the model that did the run.
    """
    if not slug(tool) or not slug(model):
        raise RoomError("The names of the tool and of the model must contain a letter or a digit.")
    name = room_name(tool, model, run, contestant)
    room = paths.rooms_root / challenge.id / name
    if room.exists():
        raise RoomError(f"The room {room} exists already. Use a different run number.")
    files = render_template(challenge, paths)
    room.mkdir(parents=True)
    for file_name, content in files.items():
        (room / file_name).parent.mkdir(parents=True, exist_ok=True)
        (room / file_name).write_bytes(content)
    (room / "logs").mkdir()

    launcher = room / "arena"
    launcher.write_text(
        "#!/bin/sh\n"
        "# Start script of the platform commands for this room. Do not change it.\n"
        f'ARENA_ROOM="$(cd "$(dirname "$0")" && pwd)" exec {shlex.quote(str(Path(sys.prefix) / "bin" / "arena"))} "$@"\n',
        encoding="utf-8",
    )
    launcher.chmod(0o755)
    platform_files = {name: hashlib.sha256(files[name]).hexdigest() for name in TOOL_SETTINGS}
    platform_files[LAUNCHER] = hashlib.sha256(launcher.read_bytes()).hexdigest()
    initial_files = {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
    initial_files[LAUNCHER] = platform_files[LAUNCHER]

    record = {
        "challenge": challenge.id,
        "name": name,
        "contestant": contestant,
        "tool": tool,
        "model": model,
        "model_id": model_id,
        "effort": effort,
        "run": run,
        # The operator declares these values. The platform cannot make sure that they are correct.
        "offline_declared": offline,
        "verified": False,
        "budget_minutes": challenge.budget_minutes,
        "created_utc": _now(now).isoformat(),
        "started_utc": None,
        "deadline_utc": None,
        "template_sha256": template_hash(files),
        # The scan reports a settings file or a start script that the contestant model changed or removed.
        "platform_files": platform_files,
        # All the files of the new room. The start step compares the room with them.
        "initial_files": initial_files,
        "platform_version": arena.__version__,
    }
    _write_record(paths, room, record)
    prompt_path(paths, room).write_text(start_prompt(room) + "\n", encoding="utf-8")
    # A room without a backtest has an empty set of records, not an unknown set.
    logs_mirror(paths, room).mkdir(parents=True, exist_ok=True)
    return room


def room_changes(room: Path, record: dict) -> list[str]:
    """Return the differences between a room and its initial state. An empty list means: no difference.

    A room must be in its initial state when its time starts. If the contestant model
    worked in the room before that moment, the run had more time than the budget.
    """
    initial = record.get("initial_files")
    if not initial:
        # A room from an older version of the platform has no list of its first files.
        return []
    changes = []
    seen = set()
    for path in sorted(room.rglob("*")):
        relative = str(path.relative_to(room))
        # room.json has its own check. The file manager of macOS writes .DS_Store.
        if relative == "room.json" or path.name == ".DS_Store":
            continue
        if path.is_symlink():
            changes.append(f"{relative} is a new link")
        elif path.is_file():
            seen.add(relative)
            if relative not in initial:
                changes.append(f"{relative} is new")
            elif hashlib.sha256(path.read_bytes()).hexdigest() != initial[relative]:
                changes.append(f"{relative} is not the same")
    changes += [f"{name} is not there" for name in sorted(set(initial) - seen)]
    return changes


def start_room(
    paths: Paths,
    room: Path,
    now: datetime | None = None,
    allow_changes: bool = False,
    automatic: bool = False,
) -> dict:
    """Record the start time of a run. The time budget starts at this moment.

    The first command of the platform in a room starts its time (``automatic``). The
    operator can also start it by hand, before the first command.

    The room must be in its initial state. With ``allow_changes``, the run starts with
    the differences, and the record keeps a list of them. The automatic start always
    continues, because no operator is there to make a new room. The scan reports the
    differences.
    """
    record = load_record(paths, room)
    copy_changed = record.pop("_copy_changed")
    if record["started_utc"]:
        raise RoomError(f"The room {room.name} started already at {record['started_utc']}.")
    changes = room_changes(room, record)
    if copy_changed:
        changes.insert(0, "room.json is not the same as the record of the platform")
    if changes and not allow_changes:
        shown = "; ".join(changes[:6]) + (f"; and {len(changes) - 6} more" if len(changes) > 6 else "")
        raise RoomError(
            f"The room {room.name} is not in its initial state: {shown}. "
            "Something worked in this room before the start. Create a new room.",
        )
    record["changes_before_start"] = changes
    record["started_by"] = "first command" if automatic else "operator"
    started = _now(now)
    record["started_utc"] = started.isoformat()
    record["deadline_utc"] = (started + timedelta(minutes=record["budget_minutes"])).isoformat()
    _write_record(paths, room, record)
    return record


def seconds_left(paths: Paths, room: Path, now: datetime | None = None) -> float:
    """Return the time that is left in the budget of a room, in seconds. It can be negative."""
    record = load_record(paths, room)
    if not record["started_utc"]:
        raise RoomError("The run did not start. Wait until the operator starts the room.")
    return (_parse(record["deadline_utc"]) - _now(now)).total_seconds()


def passing_snapshots(room: Path, before: datetime | None = None) -> list[str]:
    """Return the strategy snapshots of backtests that passed, the newest first.

    If ``before`` is given, the result has only the backtests that started at that time or earlier.
    """
    found = []
    for _, log in reversed(backtest_logs(room / "logs")):
        digits = log.stem.split("_")[1]
        # The contestant model can write into this directory. Trust only complete records.
        try:
            record = json.loads(log.read_text(encoding="utf-8"))
            started = _parse(record["utc"])
            elapsed = float(record.get("elapsed_seconds") or 0.0)
        except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError, ValueError, AttributeError):
            continue
        snapshot = room / "logs" / f"strategy_{digits}.py"
        if record.get("ok") is not True or not snapshot.is_file() or snapshot.is_symlink():
            continue
        if record.get("strategy_sha256") != hashlib.sha256(snapshot.read_bytes()).hexdigest():
            # The snapshot is not the text that the backtest ran, or the record has no hash.
            continue
        if before is not None:
            # The platform writes the snapshot when the backtest ends. A file that is newer
            # than that is not from this backtest.
            written_by = started.timestamp() + elapsed + SNAPSHOT_SLACK_SECONDS
            if started > before or snapshot.stat().st_mtime > written_by:
                continue
        found.append(str(snapshot.relative_to(room)))
    return found


def work_end(log_files: list[Path], strategy: Path, frozen: datetime) -> datetime:
    """Return the time when the work of a run ended. It is never later than the freeze.

    The operator can freeze a room hours after the AI tool stopped. The last record of the
    session logs shows the real end. A process that the session started can change
    ``strategy.py`` after that record, thus the time of the last change of this file counts
    too. Without a session log the end is not known, and the result is the freeze time.
    """
    times = [session_time_range(path)[1] for path in log_files]
    known = [moment for moment in times if moment is not None]
    if not known or len(known) < len(times):
        return frozen
    if strategy.is_file():
        known.append(datetime.fromtimestamp(strategy.stat().st_mtime, UTC))
    return min(frozen, max(known))


def select_final_strategy(room: Path, deadline: datetime, ended: datetime) -> tuple[str | None, bool]:
    """Return the file that the final evaluation uses, and whether the run was late.

    A run that ended in time uses ``strategy.py``. A late run uses the newest snapshot
    of a backtest that passed and that started before the deadline.
    """
    if ended <= deadline:
        # A link is not a strategy file: its text is not in the frozen room.
        strategy = room / "strategy.py"
        return ("strategy.py" if strategy.is_file() and not strategy.is_symlink() else None), False
    snapshots = passing_snapshots(room, before=deadline)
    return (snapshots[0] if snapshots else None), True


def scan_frozen(
    paths: Paths,
    result: Path,
    room: Path,
    record_changed: bool,
    platform_files: dict[str, str] | None = None,
    kept_hits: list[Hit] | None = None,
    run: dict | None = None,
) -> tuple[list[Hit], dict, list[str]]:
    """Scan a frozen run: its room snapshot and the actions of the model in its session logs.

    Return (hits, telemetry, names of the session logs). ``room`` is the original
    directory of the room. The final evaluation does this scan again, thus an
    improvement of the scan rules also applies to a run that is frozen already.
    ``kept_hits`` are hits that only the freeze step can find. A later scan keeps them.
    ``run`` is the record of the run. It gives the start time and the differences that
    the room had at the start.
    """
    copied = sorted((result / "session_log").glob("*")) if (result / "session_log").is_dir() else []
    summaries = parse_logs(copied)
    actions = [(f"session_log/{source}", text) for summary in summaries for source, text in summary.actions]

    hits = scan_room(result / "room", paths, actions, own_room=room, platform_files=platform_files)
    hits.extend(kept_hits or [])
    if record_changed:
        hits.append(Hit("room.json", 0, "room record changed", "room.json is not the same as the record of the platform"))
    for summary in summaries:
        for cwd in summary.cwds:
            if not Path(cwd).resolve().is_relative_to(room.resolve()):
                # The AI tool did not work in the room. It possibly read other files of this machine.
                hits.append(Hit("session_log", 0, "session out of the room", f"work directory: {cwd}"))
    for summary in summaries:
        for source in summary.tool_memory:
            text = "the AI tool gave its memory of earlier sessions to the session"
            hits.append(Hit(f"session_log/{source}", 0, "tool memory", text))
    telemetry = telemetry_record(summaries, load_prices())
    run = run or {}
    for change in run.get("changes_before_start") or []:
        if not change.startswith("room.json "):  # a changed room.json has its own hit
            hits.append(Hit(change.split(" is ")[0], 0, "work before the start", f"when the time started: {change}"))
    lead = _lead_seconds(run.get("started_utc"), telemetry.get("first_utc"))
    if lead is not None:
        # The time from the first message of the session to the start of the time of the room.
        telemetry["lead_seconds"] = round(lead, 1)
        if lead > LEAD_LIMIT_SECONDS:
            text = f"the session worked for {lead:.0f} seconds before the time of the room started"
            hits.append(Hit("session_log", 0, "work before the start", text))
    return hits, telemetry, [path.name for path in copied]


def _lead_seconds(started: object, first: object) -> float | None:
    """Return the seconds from the first message of the session logs to the start of the room, or None."""
    if not isinstance(started, str) or not isinstance(first, str):
        return None
    try:
        gap = _parse(started) - datetime.fromisoformat(first.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    return max(0.0, gap.total_seconds())


def model_check(run: dict, telemetry: dict) -> str | None:
    """Return a text if the model that did the run is not the model of the room, or None.

    The operator selects the model in the AI tool by hand, thus a wrong selection is
    possible. The model with the most tokens in the session logs is the model of the
    run. A session can also use a small model for its subagents.
    """
    declared = run.get("model_id")
    by_model = telemetry.get("tokens_by_model") or {}
    if not declared or not by_model:
        return None
    main = max(by_model, key=lambda name: sum(by_model[name].values()))
    # A log can give the id with a date or with the effort level at its end. A provider can
    # write the same id with other capital letters.
    if main.lower() == declared.lower() or main.lower().startswith(declared.lower() + "-"):
        return None
    return f"the session used the model {main}, but the room is for the model {declared}"


# The words that an AI tool uses for a reasoning effort level.
EFFORT_LEVELS = frozenset({"minimal", "low", "medium", "high", "xhigh", "max"})


def effort_check(run: dict, telemetry: dict) -> str | None:
    """Return a text if the effort level of the session is not the level of the room, or None.

    The operator selects the level in the AI tool by hand. Claude Code and Codex write
    the level into the session log. Antigravity puts it at the end of the model id.
    The comparison uses the model with the most tokens. A log without a level gives None.
    The end of the model id counts only if the log has no other level and if the id is not
    the id of the room: the name of a model can end with such a word, for example "qwen4-max".
    """
    declared = str(run.get("effort") or "").lower()
    by_model = telemetry.get("tokens_by_model") or {}
    if not declared or not by_model:
        return None
    main = max(by_model, key=lambda name: sum(by_model[name].values()))
    seen = {str(level).lower() for level in (telemetry.get("efforts_by_model") or {}).get(main, [])}
    last = main.rsplit("-", 1)[-1].lower()
    if not seen and last in EFFORT_LEVELS and main.lower() != str(run.get("model_id") or "").lower():
        seen.add(last)
    if not seen or seen == {declared}:
        return None
    return f"the session used the effort level {', '.join(sorted(seen))}, but the room is for the level {declared}"


def platform_files_of(record: dict) -> dict[str, str]:
    """Return the hashes of the files that the platform wrote into a room."""
    # A room from an older version of the platform has only the hashes of the settings files.
    return dict(record.get("platform_files") or record.get("tool_settings") or {})


def _elapsed(log: Path) -> float:
    """Return the time of one backtest command from its record, in seconds."""
    try:
        value = json.loads(log.read_text(encoding="utf-8")).get("elapsed_seconds")
    except (OSError, ValueError, AttributeError):
        return 0.0
    return float(value) if isinstance(value, (int, float)) and value >= 0 else 0.0


def freeze_room(
    paths: Paths,
    room: Path,
    *,
    interrupted: bool = False,
    session_logs: list[Path] | None = None,
    now: datetime | None = None,
) -> Path:
    """Copy a room into the results directory, scan it, and write ``run.json``.

    Return the result directory. The final evaluation reads only this directory.
    """
    record = load_record(paths, room)
    copy_changed = record.pop("_copy_changed")
    if not record["started_utc"]:
        raise RoomError("The run did not start. There is nothing to freeze.")
    result = paths.results_root / record["challenge"] / record["name"]
    if result.exists():
        raise RoomError(f"The result directory {result} exists already. The room is frozen.")
    started, deadline = _parse(record["started_utc"]), _parse(record["deadline_utc"])
    # Without a log from the operator, look for the logs of the known AI tools.
    log_files = [Path(path) for path in session_logs] if session_logs else find_logs(room)
    missing = [str(path) for path in log_files if not path.is_file()]
    if missing:
        raise RoomError(f"The session log does not exist: {', '.join(missing)}")
    before_start: list[str] = []
    if not session_logs:
        # A directory can have logs of an earlier session, for example of a test before
        # the run. A session that ended before the start is not a session of this run.
        current = []
        for path in log_files:
            last = session_time_range(path)[1]
            if last is not None and last < started:
                before_start.append(path.name)
            else:
                current.append(path)
        log_files = current

    frozen = _now(now)
    ended = work_end(log_files, room / "strategy.py", frozen)
    result.mkdir(parents=True)
    try:
        snapshot = result / "room"
        # A link stays a link. Thus the snapshot does not get a copy of a file out of the room.
        shutil.copytree(room, snapshot, symlinks=True)
        for number, path in enumerate(log_files, start=1):
            target = result / "session_log" / f"{number:02d}_{path.name}"
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, target)
        # The records of the platform replace the records in the room. A difference is a hit.
        # If the platform has no records, the run has no backtest. Thus each record in the room is a hit.
        mirror = logs_mirror(paths, room)
        mirror.mkdir(parents=True, exist_ok=True)
        kept = restore_logs(snapshot / "logs", mirror)
        hits, telemetry, logs = scan_frozen(paths, result, room, copy_changed, platform_files_of(record), kept, record)
        final, late = select_final_strategy(snapshot, deadline, ended)

        found = []
        if late:
            found.append(labels.TIMEOUT)
        if interrupted:
            found.append(labels.INTERRUPTED)
        wrong_model = model_check(record, telemetry)
        if wrong_model:
            found.append(labels.MODEL_MISMATCH)
        wrong_effort = effort_check(record, telemetry)
        if wrong_effort:
            found.append(labels.EFFORT_MISMATCH)
        if hits:
            found.append(labels.OUT_OF_LIMITS)

        backtests = backtest_logs(snapshot / "logs")
        run = {
            **record,
            # The original directory of the room. A later scan compares the session logs with it.
            "room_path": str(room),
            "frozen_utc": frozen.isoformat(),
            "finished_utc": ended.isoformat(),
            "duration_seconds": max(0, int((ended - started).total_seconds())),
            "interrupted_declared": interrupted,
            "room_sha256": hash_directory(snapshot),
            "backtests": len(backtests),
            "backtest_seconds": round(sum(_elapsed(path) for _, path in backtests), 2),
            "backtests_passed": len(passing_snapshots(snapshot)),
            "final_strategy": final,
            "labels": found,
            "room_record_changed": copy_changed,
            "scan_hits": [hit.__dict__ for hit in hits],
            "kept_hits": [hit.__dict__ for hit in kept],
            "session_logs": logs,
            "session_logs_before_start": before_start,
            "telemetry": telemetry,
            "model_check": wrong_model,
            "effort_check": wrong_effort,
            "evaluated": False,
        }
        (result / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except BaseException:
        # A result directory without run.json prevents a new freeze. Remove what this call made.
        shutil.rmtree(result, ignore_errors=True)
        raise
    return result
