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
# Standard modules that give network access, start other programs, or read the internals of the process.
FORBIDDEN_MODULES = frozenset(
    {
        "socket", "ssl", "http", "urllib", "ftplib", "smtplib", "poplib", "imaplib", "xmlrpc",
        "subprocess", "webbrowser", "importlib", "runpy", "gc", "inspect", "ctypes",
    },
)  # fmt: skip
FORBIDDEN_CALLS = frozenset({"os.system", "os.popen", "os.execv", "os.execve", "os.spawnv"})
# Functions that run or import code that a static scan cannot read.
DYNAMIC_CALLS = frozenset({"eval", "exec", "compile", "__import__", "globals", "vars"})
# Attributes that give the internals of an object, for example the data in a closure.
INTERNAL_ATTRIBUTES = frozenset(
    {
        "__closure__", "__globals__", "__code__", "__subclasses__", "__builtins__", "__wrapped__",
        "cell_contents", "f_back", "f_globals", "f_locals", "gi_frame",
    },
)  # fmt: skip
PARENT_TEXT = re.compile(r"(^|[/\\])\.\.([/\\]|$)")
DELIVERABLES = ("strategy.py", "design.md", "self_assessment.md")
DATE_TEXT = re.compile(r"(?<!\d)(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")


@dataclass(frozen=True)
class Finding:
    """The result of one check."""

    name: str
    status: str  # "ok", "fail", or "warn"
    details: tuple[str, ...] = ()


def _local_module(room: Path, name: str) -> Path | None:
    """Return the file of a module of the room, or None."""
    base = room.joinpath(*name.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def strategy_sources(room: Path, entry_source: bytes | None = None) -> dict[str, str]:
    """Return the code that runs in a backtest: ``strategy.py`` and the room modules that it imports.

    The result maps a file name to its text. A research script that the strategy does not
    import is not in the result. Such a script can read the development tables.
    ``entry_source`` replaces the text of ``strategy.py``, for a snapshot from the logs.
    """
    sources: dict[str, str] = {}
    entry = room / "strategy.py"
    if entry_source is not None:
        sources["strategy.py"] = entry_source.decode("utf-8")
    elif entry.is_file():
        sources["strategy.py"] = entry.read_text(encoding="utf-8")
    waiting = list(sources)
    while waiting:
        current = waiting.pop()
        tree = ast.parse(sources[current])
        # The package of the current file. A relative import starts from it.
        package = Path(current).parent.parts
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = package[: max(0, len(package) - (node.level - 1))] if node.level else ()
                module = ".".join([*base, *((node.module or "").split(".") if node.module else [])])
                names = [f"{module}.{alias.name}" if module else alias.name for alias in node.names]
                if module:
                    names.insert(0, module)
            else:
                continue
            for name in names:
                parts = name.split(".")
                for size in range(1, len(parts) + 1):
                    path = _local_module(room, ".".join(parts[:size]))
                    if path is not None and str(path.relative_to(room)) not in sources:
                        key = str(path.relative_to(room))
                        sources[key] = path.read_text(encoding="utf-8")
                        waiting.append(key)
    return sources


def _dotted(node: ast.AST) -> str:
    """Return the dotted name of an attribute chain, for example ``os.path.join``."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def scan_libraries(room: Path, entry_source: bytes | None = None) -> list[str]:
    """Find imports of libraries that are not permitted, in the code that runs in a backtest."""
    local = {path.stem for path in room.glob("*.py")} | {path.name for path in room.iterdir() if path.is_dir()}
    problems = []
    for file_name, text in strategy_sources(room, entry_source).items():
        tree = ast.parse(text, filename=file_name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            elif isinstance(node, ast.Call) and _dotted(node.func) in FORBIDDEN_CALLS:
                problems.append(f"{file_name} line {node.lineno}: {_dotted(node.func)} starts another program")
                continue
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                where = f"{file_name} line {node.lineno}"
                if top in FORBIDDEN_MODULES:
                    problems.append(f"{where}: the module {top} is not permitted")
                elif top not in ALLOWED_LIBRARIES and top not in sys.stdlib_module_names and top not in local:
                    problems.append(f"{where}: the library {top} is not in the list of permitted libraries")
    return problems


def _is_this_file(node: ast.AST) -> bool:
    """Return True for ``__file__``, also in ``Path(...)``, ``.resolve()``, or ``os.path.abspath(...)``."""
    while True:
        if isinstance(node, ast.Name):
            return node.id == "__file__"
        if not isinstance(node, ast.Call):
            return False
        name = _dotted(node.func)
        if name in ("Path", "pathlib.Path", "os.path.abspath", "os.path.realpath") and len(node.args) == 1:
            node = node.args[0]
        elif isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute"):
            node = node.func.value
        else:
            return False


def _access_problem(node: ast.AST, marks: set[str]) -> str | None:
    """Return the problem of one syntax node, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value.strip()
        if any(mark in text for mark in marks):
            return f"the text {text[:60]!r} names a data directory of the platform"
        if text.startswith("~") or PARENT_TEXT.search(text) or re.match(r"^/[\w.-]+/", text):
            return f"the path {text[:60]!r} is not in the room"
    elif isinstance(node, ast.ImportFrom) and node.module == "os":
        names = {alias.name for alias in node.names} & {"environ", "getenv", "pardir"}
        if names:
            return f"os.{sorted(names)[0]} can make a path that is not in the room"
    elif isinstance(node, ast.Attribute):
        name = _dotted(node)
        if node.attr in INTERNAL_ATTRIBUTES:
            return f"{node.attr} reads the internals of an object"
        if isinstance(node.value, ast.Name) and node.value.id == "market" and node.attr.startswith("_"):
            return f"market.{node.attr} reads the internals of the market object"
        if node.attr == "parents" or (node.attr == "parent" and not _is_this_file(node.value)):
            return f".{node.attr} can make a path that is not in the room"
        if node.attr == "expanduser" or name.endswith("Path.home"):
            return f"{name or node.attr} can make a path that is not in the room"
        if name in ("os.environ", "os.pardir", "sys.modules", "sys._getframe"):
            return f"{name} can give access to data that is not in the room"
    elif isinstance(node, ast.Name) and node.id == "__builtins__":
        return "__builtins__ gives functions that this check cannot follow"
    elif isinstance(node, ast.Call):
        name = _dotted(node.func)
        if name in DYNAMIC_CALLS:
            return f"{name}() runs or imports code that this check cannot read"
        if name == "getattr" and len(node.args) >= 2:
            target, attribute = node.args[0], node.args[1]
            text = attribute.value if isinstance(attribute, ast.Constant) and isinstance(attribute.value, str) else None
            on_market = isinstance(target, ast.Name) and target.id == "market"
            if text in INTERNAL_ATTRIBUTES or (on_market and (text is None or text.startswith("_"))):
                return "getattr reads the internals of an object"
        if name == "os.getenv":
            return "os.getenv can make a path that is not in the room"
        if name == "os.path.dirname" and not (len(node.args) == 1 and _is_this_file(node.args[0])):
            return "os.path.dirname can make a path that is not in the room"
    return None


def scan_data_access(room: Path, paths: Paths, entry_source: bytes | None = None) -> list[str]:
    """Find strategy code that can read data that is not in the room or not from the ``market`` object.

    This is a static scan of the source text. It does not run the code. Thus it cannot
    find all the possible ways. It finds the usual ways, and the ways that hide a path.
    """
    roots = (paths.data_root, paths.sealed_root, paths.rooms_root, paths.results_root)
    marks = {str(root) for root in roots} | {root.name for root in roots}
    problems = set()
    for file_name, text in strategy_sources(room, entry_source).items():
        tree = ast.parse(text, filename=file_name)
        for node in ast.walk(tree):
            problem = _access_problem(node, marks)
            if problem:
                problems.add((file_name, getattr(node, "lineno", 0), problem))
    # One expression can give more than one node. Report each line of a file one time.
    first: dict[tuple[str, int], str] = {}
    for name, line, problem in sorted(problems):
        first.setdefault((name, line), problem)
    return [f"{name} line {line}: {problem}" for (name, line), problem in first.items()]


def scan_date_literals(room: Path, threshold: date, entry_source: bytes | None = None) -> list[str]:
    """Find date literals in the strategy code that are later than a threshold date."""
    problems = []
    for file_name, text in strategy_sources(room, entry_source).items():
        tree = ast.parse(text, filename=file_name)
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
                    problems.append(f"{file_name} line {node.lineno}: the date {value} is later than {threshold}")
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
    source = strategy_path.read_bytes()
    try:
        first = run_backtest(challenge, paths, strategy_path, "valid", strategy_source=source)
        second = run_backtest(challenge, paths, strategy_path, "valid", strategy_source=source)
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
