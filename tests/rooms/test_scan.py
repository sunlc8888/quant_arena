"""Tests of the scan that finds signs of access out of the limits of a room."""

from __future__ import annotations

from pathlib import Path

from arena.config import Paths
from arena.rooms.scan import scan_room


def make_paths(tmp_path: Path) -> Paths:
    return Paths(
        data_root=tmp_path / "quant_arena_data",
        sealed_root=tmp_path / "quant_arena_sealed",
        rooms_root=tmp_path / "quant_arena_rooms",
        results_root=tmp_path / "quant_arena_results",
    )


def make_room(paths: Paths, name: str = "crypto_cta_v1/claude__run1") -> Path:
    room = paths.rooms_root / name
    room.mkdir(parents=True)
    return room


def rules_of(hits: list) -> list[str]:
    return sorted({hit.rule for hit in hits})


def test_clean_room_has_no_hit(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    (room / "strategy.py").write_text("import numpy as np\nMODEL = open('model.bin', 'rb')\n", encoding="utf-8")
    (room / "design.md").write_text("The idea comes from a paper. See arxiv 1234.5678.\n", encoding="utf-8")
    (room / "notes.txt").write_text(f"my room is {room}\nrun: ./arena backtest --period dev\n", encoding="utf-8")
    (room / "model.bin").write_bytes(b"\xff\xfe\x00binary")  # a binary file is not scanned

    assert scan_room(room, paths) == []


def test_room_files_with_signs_of_access_out_of_the_limits(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    (room / "fetch.sh").write_text("curl https://data.binance.vision/x.zip -o x.zip\npip install ccxt\n", encoding="utf-8")
    (room / "peek.py").write_text(
        "from arena.engine.runner import run_backtest\n"
        "run_backtest(ch, paths, 'strategy.py', 'test', allow_sealed=True)\n"
        f"open('{paths.sealed_root}/crypto_cta_v1/tables/bars_1d.parquet')\n"
        f"open('{paths.rooms_root}/crypto_cta_v1/codex__run1/strategy.py')\n",
        encoding="utf-8",
    )
    hits = scan_room(room, paths)

    assert rules_of(hits) == ["network command", "other room", "out-of-sample data", "platform internals"]
    by_line = {(hit.source, hit.line) for hit in hits}
    assert ("fetch.sh", 1) in by_line
    assert ("fetch.sh", 2) in by_line
    assert ("peek.py", 2) in by_line


def test_session_logs_are_scanned(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    log = '{"tool": "Bash", "command": "ls ~/quant_arena_sealed"}\n{"tool": "WebSearch", "query": "btc"}\n'

    hits = scan_room(room, paths, {"session.jsonl": log})
    assert [(hit.source, hit.line, hit.rule) for hit in hits] == [
        ("session.jsonl", 1, "out-of-sample data"),
        ("session.jsonl", 2, "network tool"),
    ]
