"""The contestant models of the evaluation, from models.yaml.

A contestant model is one model in one AI tool at one reasoning effort level. The
operator starts each run by hand in that tool. This list gives the names for the rooms,
and the model id that the platform compares with the session log of a run.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from arena.config import REPO_ROOT

CONTESTANTS_FILE = REPO_ROOT / "models.yaml"


@dataclass(frozen=True)
class Contestant:
    """One contestant model."""

    # The name in the room directory, for example "claude-fable-5.2".
    name: str
    # The AI tool that runs the model.
    tool: str
    # The name of the model that the operator selects in the tool.
    model: str
    # The reasoning effort level that the operator selects in the tool.
    effort: str
    # The id of the model in the session log of the tool. It selects the price. None: not known.
    model_id: str | None = None
    # True for a model that runs on this machine. Such a model has no cost.
    local: bool = False


def load_contestants(path: Path | None = None) -> dict[str, Contestant]:
    """Load the contestant models. The result keeps the sequence of the file."""
    path = path or CONTESTANTS_FILE
    if not path.is_file():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    default_effort = str(raw.get("effort") or "")
    result = {}
    for name, entry in (raw.get("contestants") or {}).items():
        entry = entry or {}
        for key in ("tool", "model"):
            if not entry.get(key):
                raise ValueError(f"{path}: the contestant {name} has no value for {key}.")
        result[str(name)] = Contestant(
            name=str(name),
            tool=str(entry["tool"]),
            model=str(entry["model"]),
            effort=str(entry.get("effort") or default_effort),
            model_id=str(entry["model_id"]) if entry.get("model_id") else None,
            local=bool(entry.get("local", False)),
        )
    return result
