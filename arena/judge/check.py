"""Quick checks of a room: libraries, data access, reproducibility, and deliverables.

The contestant models run these checks with ``arena check``. The final evaluation runs
them again on the frozen room.
"""

from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from arena.challenge import Challenge
from arena.config import Paths
from arena.engine.runner import run_backtest
from arena.engine.template import StrategyError

# The contestant models cannot install a library, because they have no network access.
ALLOWED_LIBRARIES = frozenset(
    {"numpy", "pandas", "scipy", "sklearn", "statsmodels", "lightgbm", "xgboost", "polars", "pyarrow", "numba"},
)
# Standard modules that give network access or start other programs.
FORBIDDEN_MODULES = frozenset(
    {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "poplib", "imaplib", "xmlrpc", "subprocess", "webbrowser"},
)
FORBIDDEN_CALLS = frozenset({"os.system", "os.popen", "os.execv", "os.execve", "os.spawnv"})
# Ways to make a path that is not in the room.
OUTSIDE_PATH_CALLS = frozenset({"Path.home", "os.path.expanduser", "os.getenv", "os.environ.get"})
DELIVERABLES = ("strategy.py", "design.md", "self_assessment.md")
DATE_TEXT = re.compile(r"(?<!\d)(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")


@dataclass(frozen=True)
class Finding:
    """The result of one check."""

    name: str
    status: str  # "ok", "fail", or "warn"
    details: tuple[str, ...] = ()


def _python_files(room: Path) -> list[Path]:
    """Return the Python files of a room. The logs directory contains only snapshots."""
    return sorted(path for path in room.rglob("*.py") if "logs" not in path.relative_to(room).parts)


def _dotted(node: ast.AST) -> str:
    """Return the dotted name of an attribute chain, for example ``os.path.join``."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def scan_libraries(room: Path) -> list[str]:
    """Find imports of libraries that are not permitted."""
    local = {path.stem for path in room.glob("*.py")} | {path.name for path in room.iterdir() if path.is_dir()}
    problems = []
    for path in _python_files(room):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            elif isinstance(node, ast.Call) and _dotted(node.func) in FORBIDDEN_CALLS:
                problems.append(f"{path.name} line {node.lineno}: {_dotted(node.func)} starts another program")
                continue
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                where = f"{path.name} line {node.lineno}"
                if top in FORBIDDEN_MODULES:
                    problems.append(f"{where}: the module {top} is not permitted")
                elif top not in ALLOWED_LIBRARIES and top not in sys.stdlib_module_names and top not in local:
                    problems.append(f"{where}: the library {top} is not in the list of permitted libraries")
    return problems


def scan_data_access(room: Path, paths: Paths) -> list[str]:
    """Find code that can read files that are not in the room.

    This is a static scan of the source text. It does not run the code.
    """
    roots = (paths.data_root, paths.sealed_root, paths.rooms_root, paths.results_root)
    marks = {str(root) for root in roots} | {root.name for root in roots}
    problems = []
    for path in _python_files(room):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            where = f"{path.name} line {getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value.strip()
                if any(mark in text for mark in marks):
                    problems.append(f"{where}: the text {text[:60]!r} names a data directory of the platform")
                elif text.startswith("~") or "../" in text or re.match(r"^/[\w.-]+/", text):
                    problems.append(f"{where}: the path {text[:60]!r} is not in the room")
            elif isinstance(node, (ast.Attribute, ast.Call)):
                name = _dotted(node.func if isinstance(node, ast.Call) else node)
                if name in OUTSIDE_PATH_CALLS or name == "os.environ":
                    problems.append(f"{where}: {name} can make a path that is not in the room")
    # One call such as os.environ.get gives two nodes. Report each line one time.
    return sorted(set(problems))


def scan_date_literals(room: Path, threshold: date) -> list[str]:
    """Find date literals that are later than a threshold date."""
    problems = []
    for path in _python_files(room):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            found: list[date] = []
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for year, month, day in DATE_TEXT.findall(node.value):
                    with_date = _make_date(int(year), int(month), int(day))
                    if with_date:
                        found.append(with_date)
            elif isinstance(node, ast.Call) and _dotted(node.func).split(".")[-1] in ("datetime", "date", "Timestamp"):
                numbers = [arg.value for arg in node.args[:3] if isinstance(arg, ast.Constant) and isinstance(arg.value, int)]
                if len(numbers) == 3:
                    with_date = _make_date(*numbers)
                    if with_date:
                        found.append(with_date)
            for value in found:
                if value > threshold:
                    problems.append(f"{path.name} line {node.lineno}: the date {value} is later than {threshold}")
    return sorted(set(problems))


def _make_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def check_deliverables(room: Path) -> list[str]:
    """Find deliverables that are missing or empty."""
    problems = []
    for name in DELIVERABLES:
        path = room / name
        if not path.is_file():
            problems.append(f"{name} is missing")
        elif not path.read_text(encoding="utf-8", errors="replace").strip():
            problems.append(f"{name} is empty")
    return problems


def check_reproducible(challenge: Challenge, paths: Paths, strategy_path: Path) -> list[str]:
    """Run the validation segment two times. The two results must be the same."""
    try:
        first = run_backtest(challenge, paths, strategy_path, "valid")
        second = run_backtest(challenge, paths, strategy_path, "valid")
    except StrategyError as error:
        return [f"the backtest failed: {str(error).splitlines()[0]}"]
    same_equity = np.array_equal(first.equity["equity"].to_numpy(), second.equity["equity"].to_numpy())
    same_fills = len(first.fills) == len(second.fills) and np.array_equal(
        first.fills["quantity"].to_numpy(),
        second.fills["quantity"].to_numpy(),
    )
    if same_equity and same_fills:
        return []
    return ["two runs of the validation segment gave different results; set a random seed"]


def run_checks(challenge: Challenge, paths: Paths, room: Path, *, with_backtest: bool = True) -> list[Finding]:
    """Run all the checks of a room."""
    room = Path(room).resolve()

    def finding(name: str, problems: list[str], status: str = "fail") -> Finding:
        return Finding(name, status if problems else "ok", tuple(problems))

    findings = []
    try:
        findings.append(finding("libraries", scan_libraries(room)))
        findings.append(finding("data access", scan_data_access(room, paths)))
        findings.append(finding("date literals", scan_date_literals(room, challenge.date_literal_threshold), "warn"))
    except SyntaxError as error:
        findings.append(Finding("syntax", "fail", (f"{Path(error.filename or '').name} line {error.lineno}: {error.msg}",)))
        with_backtest = False
    if with_backtest:
        if (room / "strategy.py").is_file():
            findings.append(finding("reproducible", check_reproducible(challenge, paths, room / "strategy.py")))
        else:
            findings.append(Finding("reproducible", "fail", ("strategy.py is missing",)))
    findings.append(finding("deliverables", check_deliverables(room)))
    return findings
