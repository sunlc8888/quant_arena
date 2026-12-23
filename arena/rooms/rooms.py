"""Create, start, and freeze the room of one run.

A room is the work directory of one contestant model for one run. The operator starts
the model by hand in the AI tool of that model. The platform does not start a tool.
"""

from __future__ import annotations

import hashlib
import json
import re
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

TEMPLATE_DIR = REPO_ROOT / "room_template"
TEMPLATE_DOCS = ("GOAL.md", "README_FOR_MODEL.md")
START_PROMPT = TEMPLATE_DIR / "START_PROMPT.md"


class RoomError(Exception):
    """A room command cannot continue."""


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


def slug(text: str) -> str:
    """Make a short name that is safe in a file path."""
    return re.sub(r"[^A-Za-z0-9.]+", "-", text.strip()).strip("-").lower()


def room_name(tool: str, model: str, effort: str, run: int) -> str:
    """Return the name of a room: one tool, one model, one effort level, one run number."""
    parts = [slug(part) for part in (tool, model, effort) if slug(part)]
    return f"{'-'.join(parts)}__run{run}"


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
        "tables_dir": str(paths.data_root / challenge.id / "tables"),
        "python": str(Path(sys.prefix) / "bin" / "python"),
    }
    files = {
        name: Template((TEMPLATE_DIR / name).read_text(encoding="utf-8")).substitute(values).encode("utf-8")
        for name in TEMPLATE_DOCS
    }
    files["strategy.py"] = (TEMPLATE_DIR / "strategy.py").read_bytes()
    return files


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
        if path.is_file():
            digest.update(str(path.relative_to(directory)).encode("utf-8") + b"\0")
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
    """Return a room directory from its path or from its name."""
    path = Path(room)
    if (path / "room.json").is_file():
        return path.resolve()
    matches = sorted(paths.rooms_root.glob(f"*/{room}/room.json"))
    if len(matches) == 1:
        return matches[0].parent.resolve()
    if not matches:
        raise RoomError(f"No room with the path or the name {room}.")
    raise RoomError(f"More than one room has the name {room}. Give the full path.")


def load_record(paths: Paths, room: Path) -> dict:
    """Return the record of a room from the copy that is not in the room."""
    copy = json.loads((room / "room.json").read_text(encoding="utf-8"))
    state = _state_path(paths, room.parent.name, room.name)
    if not state.is_file():
        raise RoomError(f"The platform has no record of the room {room.name}.")
    record = json.loads(state.read_text(encoding="utf-8"))
    record["_copy_changed"] = copy != record
    return record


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
) -> Path:
    """Create a new room from the template. Return the room directory."""
    name = room_name(tool, model, effort, run)
    room = paths.rooms_root / challenge.id / name
    if room.exists():
        raise RoomError(f"The room {room} exists already. Use a different run number.")
    files = render_template(challenge, paths)
    room.mkdir(parents=True)
    for file_name, content in files.items():
        (room / file_name).write_bytes(content)
    (room / "logs").mkdir()

    launcher = room / "arena"
    launcher.write_text(
        "#!/bin/sh\n"
        "# Start script of the platform commands for this room. Do not change it.\n"
        f'ARENA_ROOM="$(cd "$(dirname "$0")" && pwd)" exec "{Path(sys.prefix) / "bin" / "arena"}" "$@"\n',
        encoding="utf-8",
    )
    launcher.chmod(0o755)

    record = {
        "challenge": challenge.id,
        "name": name,
        "tool": tool,
        "model": model,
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
        "platform_version": arena.__version__,
    }
    _write_record(paths, room, record)
    return room


def start_room(paths: Paths, room: Path, now: datetime | None = None) -> dict:
    """Record the start time of a run. The time budget starts at this moment."""
    record = load_record(paths, room)
    record.pop("_copy_changed")
    if record["started_utc"]:
        raise RoomError(f"The room {room.name} started already at {record['started_utc']}.")
    started = _now(now)
    record["started_utc"] = started.isoformat()
    record["deadline_utc"] = (started + timedelta(minutes=record["budget_minutes"])).isoformat()
    _write_record(paths, room, record)
    return record


def seconds_left(paths: Paths, room: Path, now: datetime | None = None) -> float:
    """Return the time that is left in the budget of a room, in seconds. It can be negative."""
    record = load_record(paths, room)
    if not record["started_utc"]:
        raise RoomError("The run did not start. The operator must run `arena room start` first.")
    return (_parse(record["deadline_utc"]) - _now(now)).total_seconds()


def passing_snapshots(room: Path, before: datetime | None = None) -> list[str]:
    """Return the strategy snapshots of backtests that passed, the newest first.

    If ``before`` is given, the result has only the backtests that started at that time or earlier.
    """
    found = []
    for log in sorted((room / "logs").glob("backtest_*.json"), reverse=True):
        try:
            record = json.loads(log.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        snapshot = room / "logs" / f"strategy_{log.stem.split('_')[1]}.py"
        if not record.get("ok") or not snapshot.is_file():
            continue
        if before is not None and _parse(record["utc"]) > before:
            continue
        found.append(str(snapshot.relative_to(room)))
    return found


def select_final_strategy(room: Path, deadline: datetime, frozen: datetime) -> tuple[str | None, bool]:
    """Return the file that the final evaluation uses, and whether the run was late.

    A run that the operator froze in time uses ``strategy.py``. A late run uses the
    newest snapshot of a backtest that passed and that started before the deadline.
    """
    if frozen <= deadline:
        return ("strategy.py" if (room / "strategy.py").is_file() else None), False
    snapshots = passing_snapshots(room, before=deadline)
    return (snapshots[0] if snapshots else None), True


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

    frozen = _now(now)
    started, deadline = _parse(record["started_utc"]), _parse(record["deadline_utc"])
    result.mkdir(parents=True)
    snapshot = result / "room"
    shutil.copytree(room, snapshot, symlinks=True)

    log_texts = {}
    for path in session_logs or []:
        target = result / "session_log" / path.name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, target)
        log_texts[f"session_log/{path.name}"] = target.read_text(encoding="utf-8", errors="replace")

    hits: list[Hit] = scan_room(snapshot, paths, log_texts, own_room=room)
    if copy_changed:
        hits.append(Hit("room.json", 0, "room record changed", "room.json is not the same as the record of the platform"))
    final, late = select_final_strategy(snapshot, deadline, frozen)

    found = []
    if late:
        found.append(labels.TIMEOUT)
    if interrupted:
        found.append(labels.INTERRUPTED)
    if hits:
        found.append(labels.OUT_OF_LIMITS)

    backtests = sorted((snapshot / "logs").glob("backtest_*.json"))
    run = {
        **record,
        "frozen_utc": frozen.isoformat(),
        "duration_seconds": int((frozen - started).total_seconds()),
        "interrupted_declared": interrupted,
        "room_sha256": hash_directory(snapshot),
        "backtests": len(backtests),
        "backtests_passed": len(passing_snapshots(snapshot)),
        "final_strategy": final,
        "labels": found,
        "scan_hits": [hit.__dict__ for hit in hits],
        "session_logs": sorted(log_texts),
        "evaluated": False,
    }
    (result / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result
