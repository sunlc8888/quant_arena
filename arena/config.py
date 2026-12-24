"""Read the path configuration of this machine from arena.toml."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

# The repository root. The package is installed in editable mode, thus this path is correct.
REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Paths:
    """The four data roots. No code contains a fixed path of a machine."""

    # Development data: the train segment and the validation segment.
    data_root: Path
    # Out-of-sample data and all the raw downloads. The rooms must not read this root.
    sealed_root: Path
    # One work directory for each run.
    rooms_root: Path
    # Frozen snapshots and the results of the final evaluation.
    results_root: Path


def load_paths(config_file: Path | None = None) -> Paths:
    """Load the data roots.

    The sequence of the search is: the argument, the ARENA_CONFIG environment variable,
    then arena.toml in the repository root.
    """
    path = config_file or Path(os.environ.get("ARENA_CONFIG", REPO_ROOT / "arena.toml"))
    if not path.is_file():
        raise FileNotFoundError(
            f"The path configuration {path} does not exist. Run scripts/bootstrap.sh first.",
        )
    with path.open("rb") as handle:
        raw = tomllib.load(handle).get("paths", {})
    names = ("data_root", "sealed_root", "rooms_root", "results_root")
    missing = [name for name in names if name not in raw]
    if missing:
        raise KeyError(f"{path} has no value for: {', '.join(missing)}")
    roots = {name: Path(str(raw[name])).expanduser() for name in names}
    # A command can change its work directory. Thus a relative root is not a fixed place.
    relative = [name for name, root in roots.items() if not root.is_absolute()]
    if relative:
        raise ValueError(f"{path}: these roots must be absolute paths or start with ~: {', '.join(relative)}")
    return Paths(**{name: root.resolve() for name, root in roots.items()})
