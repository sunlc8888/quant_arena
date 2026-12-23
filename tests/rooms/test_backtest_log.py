"""Tests of the record that ``arena backtest`` writes into the logs directory of a room."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from arena.cli import _write_backtest_log


def test_log_and_snapshot_use_the_text_that_the_command_ran(tmp_path: Path) -> None:
    source = b"class Strategy:\n    pass\n"
    path = _write_backtest_log(tmp_path, source, {"ok": True})

    record = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == "backtest_0001.json"
    assert record["number"] == 1
    assert record["strategy_sha256"] == hashlib.sha256(source).hexdigest()
    assert (tmp_path / "logs" / "strategy_0001.py").read_bytes() == source


def test_numbers_do_not_repeat(tmp_path: Path) -> None:
    first = _write_backtest_log(tmp_path, b"a = 1\n", {"ok": True})
    second = _write_backtest_log(tmp_path, b"a = 2\n", {"ok": False})
    assert [first.name, second.name] == ["backtest_0001.json", "backtest_0002.json"]

    # A different command took number 3 at the same moment. This command gets number 4.
    logs = tmp_path / "logs"
    original_glob = Path.glob

    def stale_glob(self: Path, pattern: str):
        # The list of files is from the moment before the other command wrote its record.
        return [path for path in original_glob(self, pattern) if path.name != "backtest_0003.json"]

    (logs / "backtest_0003.json").write_text("{}", encoding="utf-8")
    Path.glob = stale_glob
    try:
        third = _write_backtest_log(tmp_path, b"a = 3\n", {"ok": True})
    finally:
        Path.glob = original_glob

    assert third.name == "backtest_0004.json"
    assert (logs / "backtest_0003.json").read_text(encoding="utf-8") == "{}"  # not overwritten
    assert (logs / "strategy_0004.py").read_bytes() == b"a = 3\n"
