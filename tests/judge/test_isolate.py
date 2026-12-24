"""Tests of the runs in a new process. The functions are from the standard library or from the platform."""

from __future__ import annotations

import math
import os
import sys
import time
import types
from pathlib import Path

import pytest

from arena.engine.template import StrategyError
from arena.engine.template import StrategyTimeout
from arena.engine.template import clean_weights
from arena.judge.isolate import run_isolated


def test_the_result_comes_back() -> None:
    assert run_isolated(math.sqrt, 16.0, hard_limit_seconds=120) == 4.0


def test_an_error_of_the_strategy_comes_back_as_the_same_error() -> None:
    with pytest.raises(StrategyError, match="must return a dict"):
        run_isolated(clean_weights, "text", [], 1.0, 1.0, hard_limit_seconds=120)


def test_another_error_is_reported() -> None:
    with pytest.raises(RuntimeError, match="ZeroDivisionError"):
        run_isolated(divmod, 1, 0, hard_limit_seconds=120)


def test_a_process_that_does_not_return_is_stopped() -> None:
    started = time.monotonic()
    with pytest.raises(StrategyTimeout, match="The platform stopped it"):
        run_isolated(time.sleep, 600, hard_limit_seconds=3)
    assert time.monotonic() - started < 60


def test_a_process_that_stops_itself_is_a_strategy_that_cannot_run() -> None:
    with pytest.raises(StrategyError, match="exit code 7"):
        run_isolated(os._exit, 7, hard_limit_seconds=120)


def test_code_that_asks_the_interpreter_to_stop_is_a_strategy_that_cannot_run() -> None:
    with pytest.raises(StrategyError, match="stopped the interpreter"):
        run_isolated(sys.exit, 3, hard_limit_seconds=120)


def test_the_child_does_not_load_the_main_module_of_the_parent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The program that starts the evaluation can be a script with code at its top level,
    # for example the leaderboard page. The child process must not run that code again.
    script = tmp_path / "main.py"
    script.write_text("raise RuntimeError('the main module of the parent ran again')\n", encoding="utf-8")
    module = types.ModuleType("__main__")
    module.__file__ = str(script)
    monkeypatch.setitem(sys.modules, "__main__", module)

    assert run_isolated(math.sqrt, 9.0, hard_limit_seconds=120) == 3.0
