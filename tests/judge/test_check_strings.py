"""Tests of the static checks: documentation strings, names from imports, and source encodings."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from arena.config import Paths
from arena.judge.check import check_deliverables
from arena.judge.check import scan_data_access
from arena.judge.check import scan_date_literals
from arena.judge.check import scan_libraries

PATHS = Paths(
    data_root=Path("/home/user/quant_arena_data"),
    sealed_root=Path("/home/user/quant_arena_sealed"),
    rooms_root=Path("/home/user/quant_arena_rooms"),
    results_root=Path("/home/user/quant_arena_results"),
)
THRESHOLD = date(2025, 7, 1)


def room_with(tmp_path: Path, code: str) -> Path:
    (tmp_path / "strategy.py").write_text(code, encoding="utf-8")
    return tmp_path


def test_text_that_does_nothing_is_not_scanned(tmp_path: Path) -> None:
    code = '''"""Created: 2026-12-24. This strategy never reads quant_arena_data or /Users/me/data directly."""


class Strategy:
    """Dates such as 2026-01-01 are only examples. The path ~/data is not used."""

    def on_rebalance(self, ts, market):
        """See ../notes for the idea."""
        "2026-05-05: a comment in quotation marks, in the middle of the code"
        return {}
'''
    room = room_with(tmp_path, code)
    assert scan_date_literals(room, THRESHOLD) == []
    assert scan_data_access(room, PATHS) == []


def test_text_that_the_code_uses_is_scanned(tmp_path: Path) -> None:
    assert scan_date_literals(room_with(tmp_path, 'CUT = "2026-01-01"\n'), THRESHOLD)
    assert scan_data_access(room_with(tmp_path, 'ROOT = "/home/user/quant_arena_sealed"\n'), PATHS)
    # A documentation string can hold a path. Thus code that reads one is a problem.
    hidden = '"""/home/user/quant_arena_sealed/crypto_cta_v1/tables"""\n'
    for use in ("ROOT = __doc__\n", "class A:\n    pass\nROOT = A.__doc__\n", "ROOT = getattr(len, '__doc__')\n"):
        problems = scan_data_access(room_with(tmp_path, hidden + use), PATHS)
        assert problems, use
        assert "__doc__" in problems[0] or "getattr" in problems[0], use


def test_names_that_imports_make_are_followed(tmp_path: Path) -> None:
    for code in ("import os as o\no.system('ls')\n", "from os import system\nsystem('ls')\n", "from os import popen as p\np('ls')\n"):
        problems = scan_libraries(room_with(tmp_path, code))
        assert any("starts another program" in problem for problem in problems), code
    for code in (
        "import os as o\nX = o.environ\n",
        "from sys import modules\n",
        "import sys as s\nX = s.modules\n",
        "from pathlib import Path as P\nX = P.home()\n",
    ):
        assert scan_data_access(room_with(tmp_path, code), PATHS), code
    # A usual import with another name is not a problem.
    assert scan_libraries(room_with(tmp_path, "import numpy as np\nX = np.zeros(3)\n")) == []
    assert scan_data_access(room_with(tmp_path, "import numpy as np\nX = np.zeros(3)\n"), PATHS) == []


def test_a_date_with_keywords(tmp_path: Path) -> None:
    code = (
        "import datetime\n"
        "A = datetime.date(year=2026, month=6, day=1)\n"
        "B = datetime.date(2026, month=7, day=2)\n"
        "C = datetime.date(year=2024, month=1, day=1)\n"
    )
    problems = scan_date_literals(room_with(tmp_path, code), THRESHOLD)

    assert len(problems) == 2
    assert "line 2: the date 2026-06-01" in problems[0]
    assert "line 3: the date 2026-07-02" in problems[1]


def test_source_with_another_encoding(tmp_path: Path) -> None:
    # Python runs this file. Thus the scan must read it too.
    text = "# -*- coding: latin-1 -*-\nNAME = 'caf\xe9'\nimport os\nos.system('ls')\n"
    (tmp_path / "strategy.py").write_bytes(text.encode("latin-1"))
    assert any("os.system" in problem for problem in scan_libraries(tmp_path))

    # Python cannot run this file: the bytes are not UTF-8 and the file names no encoding.
    (tmp_path / "strategy.py").write_bytes(b"NAME = '\xff\xfe'\n")
    with pytest.raises(SyntaxError):
        scan_libraries(tmp_path)


def test_a_link_is_not_a_deliverable(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("a file of this machine", encoding="utf-8")
    room = tmp_path / "room"
    room.mkdir()
    (room / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    (room / "self_assessment.md").write_text("试验次数：3", encoding="utf-8")
    (room / "design.md").symlink_to(outside)

    assert check_deliverables(room) == ["design.md is a symbolic link, not a file"]


def test_a_name_from_builtins_does_not_hide_a_call(tmp_path: Path) -> None:
    for code in (
        "from builtins import eval\nX = eval('1 + 1')\n",
        "import builtins\nX = builtins.eval('1 + 1')\n",
        "import builtins as b\nX = b.exec('pass')\n",
        "from builtins import getattr as g\nX = g(len, '__closure__')\n",
    ):
        assert scan_data_access(room_with(tmp_path, code), PATHS), code


def test_another_name_for_path_and_for_date(tmp_path: Path) -> None:
    # The directory of this file is in the room. That is the usual way to load a saved model.
    for code in (
        "from pathlib import Path as P\nHERE = P(__file__).parent / 'model.pkl'\n",
        "import pathlib as pl\nHERE = pl.Path(__file__).resolve().parent\n",
        "from os.path import abspath, dirname\nHERE = dirname(abspath(__file__))\n",
    ):
        assert scan_data_access(room_with(tmp_path, code), PATHS) == [], code
    # The parent of another path is still a problem.
    assert scan_data_access(room_with(tmp_path, "from pathlib import Path as P\nUP = P('data').parent\n"), PATHS)

    for code in ("from datetime import date as d\nCUT = d(2026, 6, 1)\n", "import pandas as pd\nCUT = pd.Timestamp(2026, 6, 1)\n"):
        assert scan_date_literals(room_with(tmp_path, code), THRESHOLD), code


def test_a_link_to_a_module_is_not_a_module_of_the_room(tmp_path: Path) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("import os\nos.system('ls')\n", encoding="utf-8")
    room = tmp_path / "room"
    room.mkdir()
    (room / "strategy.py").write_text("import helper\n", encoding="utf-8")
    (room / "helper.py").symlink_to(outside)

    # The scan does not read the file out of the room. It reports the import.
    assert scan_libraries(room) == ["strategy.py line 1: the library helper is not in the list of permitted libraries"]
