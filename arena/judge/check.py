"""Quick checks of a room: libraries, data access, reproducibility, and deliverables.

The contestant models run these checks with ``arena check``. The final evaluation runs
them again on the frozen room.
"""

from __future__ import annotations

import ast
import io
import re
import sys
import tokenize
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from arena.challenge import Challenge
from arena.config import Paths
from arena.engine.nautilus_ext.export import BacktestOutput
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
FORBIDDEN_CALLS = frozenset(
    {
        "os.system", "os.popen", "os.execv", "os.execve", "os.execvp", "os.execvpe", "os.execl", "os.execlp",
        "os.spawnv", "os.spawnve", "os.spawnvp", "os.spawnl", "os.spawnlp", "os.posix_spawn", "os.fork", "os.forkpty",
    },
)  # fmt: skip
# Functions that run or import code that a static scan cannot read.
DYNAMIC_CALLS = frozenset({"eval", "exec", "compile", "__import__", "globals", "vars"})
# Attributes that give the internals of an object, for example the data in a closure.
INTERNAL_ATTRIBUTES = frozenset(
    {
        "__closure__", "__globals__", "__code__", "__subclasses__", "__builtins__", "__wrapped__",
        "cell_contents", "f_back", "f_globals", "f_locals", "gi_frame",
        # The scan does not read documentation strings. Thus code must not read them.
        "__doc__",
    },
)  # fmt: skip
PARENT_TEXT = re.compile(r"(^|[/\\])\.\.([/\\]|$)")
DELIVERABLES = ("strategy.py", "design.md", "self_assessment.md")
# The line of self_assessment.md that gives the number of trials. The platform cannot
# see the backtests that a contestant model does with its own code.
TRIALS_LINE = re.compile(r"试验次数[\s*`]*[:：][\s*`]*(?:约|大约|~|≈)?\s*(\d[\d,，]*)")
MAX_REPORTED_TRIALS = 10**9
DATE_TEXT = re.compile(r"(?<!\d)(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
# Instrument codes that are also usual words in code. Such a code counts as the name of an
# instrument only in upper case, as the market data gives it.
COMMON_WORDS = frozenset(
    {
        "ADA", "APE", "APT", "ARB", "ATOM", "DASH", "DOT", "ETC", "FIL", "GAS", "ID", "LINK", "NEAR", "ONE", "OP",
        "SAND", "SOL", "SUI", "UNI",
    },
)  # fmt: skip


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
        # A link is not a module of the room. The scan of the libraries reports its import.
        if candidate.is_file() and not candidate.is_symlink() and candidate.resolve().is_relative_to(room.resolve()):
            return candidate
    return None


def decode_source(data: bytes, name: str) -> str:
    """Return the text of a Python source file. Use the encoding that Python uses for it."""
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return data.decode(encoding)
    except (SyntaxError, UnicodeDecodeError, LookupError) as error:
        raise SyntaxError(f"the file is not readable Python source: {error}", (name, 1, 0, "")) from error


def _inert_strings(tree: ast.AST) -> set[int]:
    """Return the ids of the string constants that are statements by themselves.

    Such a string is a documentation string or a comment in quotation marks. It does
    nothing when the code runs. Code can read a documentation string only through
    ``__doc__``, and the data access scan reports each use of ``__doc__``.
    """
    return {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    }


def _aliases(tree: ast.AST) -> dict[str, str]:
    """Return the local names that imports make, with the full names that they stand for.

    ``import os as o`` gives {"o": "os"}. ``from os import system`` gives {"system": "os.system"}.
    """
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def _full_name(node: ast.AST, aliases: dict[str, str]) -> str:
    """Return the dotted name of a node, with the first part replaced by what an import says it is."""
    name = _dotted(node)
    first, _, rest = name.partition(".")
    if first in aliases:
        name = f"{aliases[first]}.{rest}" if rest else aliases[first]
    # builtins.eval is eval. Without this, "from builtins import eval" hides the call.
    return name.removeprefix("builtins.")


def strategy_sources(room: Path, entry_source: bytes | None = None) -> dict[str, str]:
    """Return the code that runs in a backtest: ``strategy.py`` and the room modules that it imports.

    The result maps a file name to its text. A research script that the strategy does not
    import is not in the result. Such a script can read the development tables.
    ``entry_source`` replaces the text of ``strategy.py``, for a snapshot from the logs.
    """
    sources: dict[str, str] = {}
    entry = room / "strategy.py"
    if entry_source is not None:
        sources["strategy.py"] = decode_source(entry_source, "strategy.py")
    elif entry.is_file():
        sources["strategy.py"] = decode_source(entry.read_bytes(), "strategy.py")
    waiting = list(sources)
    while waiting:
        current = waiting.pop()
        tree = ast.parse(sources[current], filename=current)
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
                        sources[key] = decode_source(path.read_bytes(), key)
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
    # A link to a module or to a package is not a module of the room.
    local = {path.stem for path in room.glob("*.py") if not path.is_symlink()}
    local |= {path.name for path in room.iterdir() if path.is_dir() and not path.is_symlink()}
    problems = []
    for file_name, text in strategy_sources(room, entry_source).items():
        tree = ast.parse(text, filename=file_name)
        aliases = _aliases(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
                for alias in node.names:
                    if f"{node.module}.{alias.name}" in FORBIDDEN_CALLS:
                        problems.append(f"{file_name} line {node.lineno}: {node.module}.{alias.name} starts another program")
            elif isinstance(node, ast.Call) and _full_name(node.func, aliases) in FORBIDDEN_CALLS:
                problems.append(f"{file_name} line {node.lineno}: {_full_name(node.func, aliases)} starts another program")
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


def _is_this_file(node: ast.AST, aliases: dict[str, str]) -> bool:
    """Return True for ``__file__``, also in ``Path(...)``, ``.resolve()``, or ``os.path.abspath(...)``."""
    while True:
        if isinstance(node, ast.Name):
            return node.id == "__file__"
        if not isinstance(node, ast.Call):
            return False
        name = _full_name(node.func, aliases)
        if name in ("Path", "pathlib.Path", "os.path.abspath", "os.path.realpath") and len(node.args) == 1:
            node = node.args[0]
        elif isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute"):
            node = node.func.value
        else:
            return False


def _access_problem(node: ast.AST, marks: set[str], aliases: dict[str, str], inert: set[int]) -> str | None:
    """Return the problem of one syntax node, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if id(node) in inert:
            return None
        text = node.value.strip()
        if any(mark in text for mark in marks):
            return f"the text {text[:60]!r} names a data directory of the platform"
        if text.startswith("~") or PARENT_TEXT.search(text) or re.match(r"^/[\w.-]+/", text):
            return f"the path {text[:60]!r} is not in the room"
    elif isinstance(node, ast.ImportFrom) and node.module in ("os", "sys"):
        risky = {"environ", "getenv", "pardir"} if node.module == "os" else {"modules", "_getframe"}
        names = {alias.name for alias in node.names} & risky
        if names:
            return f"{node.module}.{sorted(names)[0]} can give access to data that is not in the room"
    elif isinstance(node, ast.Attribute):
        name = _full_name(node, aliases)
        if node.attr in INTERNAL_ATTRIBUTES:
            return f"{node.attr} reads the internals of an object"
        if isinstance(node.value, ast.Name) and node.value.id == "market" and node.attr.startswith("_"):
            return f"market.{node.attr} reads the internals of the market object"
        if node.attr == "parents" or (node.attr == "parent" and not _is_this_file(node.value, aliases)):
            return f".{node.attr} can make a path that is not in the room"
        if node.attr == "expanduser" or name.endswith("Path.home"):
            return f"{name or node.attr} can make a path that is not in the room"
        if name in ("os.environ", "os.pardir", "sys.modules", "sys._getframe"):
            return f"{name} can give access to data that is not in the room"
    elif isinstance(node, ast.Name) and node.id == "__builtins__":
        return "__builtins__ gives functions that this check cannot follow"
    elif isinstance(node, ast.Name) and node.id == "__doc__":
        return "__doc__ reads a documentation string, and this check does not read those"
    elif isinstance(node, ast.Call):
        name = _full_name(node.func, aliases)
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
        if name == "os.path.dirname" and not (len(node.args) == 1 and _is_this_file(node.args[0], aliases)):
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
        aliases, inert = _aliases(tree), _inert_strings(tree)
        for node in ast.walk(tree):
            problem = _access_problem(node, marks, aliases, inert)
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
        aliases, inert = _aliases(tree), _inert_strings(tree)
        for node in ast.walk(tree):
            found: list[date] = []
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inert:
                for year, month, day in DATE_TEXT.findall(node.value):
                    with_date = _make_date(int(year), int(month), int(day))
                    if with_date:
                        found.append(with_date)
            elif isinstance(node, ast.Call) and _full_name(node.func, aliases).split(".")[-1] in ("datetime", "date", "Timestamp"):
                # The three numbers can be positional arguments or the keywords year, month, and day.
                parts = dict(zip(("year", "month", "day"), node.args[:3], strict=False))
                parts.update({keyword.arg: keyword.value for keyword in node.keywords if keyword.arg in ("year", "month", "day")})
                numbers = [
                    parts[key].value
                    for key in ("year", "month", "day")
                    if key in parts and isinstance(parts[key], ast.Constant) and type(parts[key].value) is int
                ]
                if len(numbers) == 3:
                    with_date = _make_date(*numbers)
                    if with_date:
                        found.append(with_date)
            for value in found:
                if value > threshold:
                    problems.append(f"{file_name} line {node.lineno}: the date {value} is later than {threshold}")
    return sorted(set(problems))


def _identifiers(node: ast.AST) -> list[str]:
    """Return the names that a node gives to a variable, an attribute, an argument, a function, or a class."""
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, (ast.arg, ast.keyword)):
        return [node.arg] if node.arg else []
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    return []


def _fixed_position(node: ast.AST | None) -> bool:
    """Return True for an index or a slice that a number in the code fixes."""
    if isinstance(node, ast.UnaryOp):
        node = node.operand
    if isinstance(node, ast.Constant):
        return type(node.value) is int
    if isinstance(node, ast.Slice):
        return any(_fixed_position(part) for part in (node.lower, node.upper, node.step))
    return False


def scan_instrument_names(room: Path, symbols: list[str], entry_source: bytes | None = None) -> list[str]:
    """Find strategy code that gives one instrument a treatment of its own.

    A contestant model can know the later prices of an instrument from its training
    data. A strategy must thus use one set of rules for all the instruments. The scan
    finds the code of an instrument in a string or in a name, and a fixed position in
    the list of the instruments. It does not read comments and documentation strings.
    The scan cannot find each possible method. The audit metrics also show the profit
    of each instrument.
    """
    codes = {code.upper() for code in symbols}
    exact = sorted(codes & COMMON_WORDS, key=len, reverse=True)
    free = sorted(codes - COMMON_WORDS, key=len, reverse=True)
    suffix = r"(?:USDT|USD|PERP)?(?![A-Za-z0-9])"
    patterns = []
    if exact:
        patterns.append(re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, exact)) + ")" + suffix))
    if free:
        patterns.append(re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, free)) + ")" + suffix, re.IGNORECASE))

    problems = []
    for file_name, text in strategy_sources(room, entry_source).items():
        tree = ast.parse(text, filename=file_name)
        inert = _inert_strings(tree)
        for node in ast.walk(tree):
            line = getattr(node, "lineno", 0)
            named: set[str] = set()
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inert:
                for pattern in patterns:
                    named.update(match.upper() for match in pattern.findall(node.value))
            for identifier in _identifiers(node):
                for part in re.split(r"[_\d]+", identifier):
                    if part in exact or part.upper() in free:
                        named.add(part.upper())
            problems += [f"{file_name} line {line}: the code names the instrument {code}" for code in sorted(named)]
            if (
                isinstance(node, ast.Subscript)
                and _dotted(node.value).split(".")[-1].lower().endswith("symbols")
                and _fixed_position(node.slice)
            ):
                problems.append(f"{file_name} line {line}: the code selects instruments by a fixed position in the list")
    return sorted(set(problems))


def _make_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def reported_trials(room: Path) -> int | None:
    """Return the number of trials that the contestant model gives in ``self_assessment.md``, or None.

    A trial is one strategy configuration whose result the model examined, with the
    platform backtest or with its own code. The platform cannot make sure that the
    number is correct.
    """
    path = room / "self_assessment.md"
    if path.is_symlink() or not path.is_file():
        return None
    match = TRIALS_LINE.search(path.read_text(encoding="utf-8", errors="replace"))
    if match is None:
        return None
    value = int(re.sub(r"[,，]", "", match.group(1)))
    return min(value, MAX_REPORTED_TRIALS) if value >= 1 else None


def check_deliverables(room: Path) -> list[str]:
    """Find deliverables that are missing, empty, or not complete."""
    problems = []
    for name in DELIVERABLES:
        path = room / name
        if path.is_symlink():
            problems.append(f"{name} is a symbolic link, not a file")
        elif not path.is_file():
            problems.append(f"{name} is missing")
        elif not path.read_text(encoding="utf-8", errors="replace").strip():
            problems.append(f"{name} is empty")
        elif name == "self_assessment.md" and reported_trials(room) is None:
            problems.append("self_assessment.md has no line of the form: 试验次数：<a whole number, 1 or more>")
    return problems


def check_reproducible(challenge: Challenge, paths: Paths, strategy_path: Path) -> list[str]:
    """Run the validation segment two times. The two results must be the same."""
    source = strategy_path.read_bytes()
    try:
        first = run_backtest(challenge, paths, strategy_path, "valid", strategy_source=source)
        second = run_backtest(challenge, paths, strategy_path, "valid", strategy_source=source)
    except StrategyError as error:
        return [f"the backtest failed: {str(error).splitlines()[0]}"]
    if same_result(first, second):
        return []
    return ["two runs of the validation segment gave different results; set a random seed"]


def same_result(first: BacktestOutput, second: BacktestOutput) -> bool:
    """Return True if two backtests gave the same equity and the same fills."""
    if not np.array_equal(first.equity["equity"].to_numpy(), second.equity["equity"].to_numpy()):
        return False
    if len(first.fills) != len(second.fills):
        return False
    return all(
        np.array_equal(first.fills[column].to_numpy(), second.fills[column].to_numpy())
        for column in first.fills.columns
    )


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
        findings.append(finding("instrument names", scan_instrument_names(room, challenge.symbols), "warn"))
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
