"""Tests of the static checks of a room. They do not run a backtest."""

from __future__ import annotations

from datetime import date
from pathlib import Path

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


def room_with(tmp_path: Path, code: str, name: str = "strategy.py") -> Path:
    (tmp_path / name).write_text(code, encoding="utf-8")
    return tmp_path


def test_permitted_libraries(tmp_path: Path) -> None:
    (tmp_path / "features.py").write_text("X = 1\n", encoding="utf-8")
    code = (
        "import math\nimport numpy as np\nimport pandas as pd\nfrom sklearn.linear_model import Ridge\n"
        "import lightgbm\nimport features\n"
    )
    assert scan_libraries(room_with(tmp_path, code)) == []


def test_libraries_that_are_not_permitted(tmp_path: Path) -> None:
    code = "import torch\nimport requests\nfrom urllib import request\nimport subprocess\nimport os\nos.system('ls')\n"
    problems = scan_libraries(room_with(tmp_path, code))

    assert len(problems) == 5
    assert "line 1: the library torch" in problems[0]
    assert "line 2: the library requests" in problems[1]
    assert "line 3: the module urllib is not permitted" in problems[2]
    assert "line 4: the module subprocess is not permitted" in problems[3]
    assert "os.system" in problems[4]


def test_snapshots_in_the_logs_directory_are_not_scanned(tmp_path: Path) -> None:
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "strategy_0001.py").write_text("import torch\n", encoding="utf-8")
    assert scan_libraries(room_with(tmp_path, "import numpy\n")) == []


def test_data_access_in_the_room_is_permitted(tmp_path: Path) -> None:
    code = (
        "import pickle\nfrom pathlib import Path\n"
        "MODEL = pickle.load(open('model.pkl', 'rb')) if Path('model.pkl').exists() else None\n"
        "WEIGHTS = Path('data/weights.csv')\nRATIO = '1/3'\nURL_TEXT = 'not a path / only text'\n"
    )
    assert scan_data_access(room_with(tmp_path, code), PATHS) == []


def test_data_access_out_of_the_room_is_found(tmp_path: Path) -> None:
    code = (
        "import os\nimport pandas as pd\nfrom pathlib import Path\n"
        "A = pd.read_parquet('/home/user/quant_arena_data/crypto_cta_v1/tables/bars_1d.parquet')\n"  # line 4
        "B = pd.read_parquet(Path.home() / 'somewhere' / 'file.parquet')\n"  # line 5
        "C = open('../other_room/strategy.py').read()\n"  # line 6
        "D = os.path.expanduser('~/file')\n"  # line 7
        "E = os.environ.get('HOME')\n"  # line 8
        "F = 'quant_arena_sealed'\n"  # line 9
    )
    problems = scan_data_access(room_with(tmp_path, code), PATHS)
    lines = sorted({int(problem.split("line ")[1].split(":")[0]) for problem in problems})

    assert lines == [4, 5, 6, 7, 8, 9]


def test_date_literals_after_the_threshold(tmp_path: Path) -> None:
    code = (
        "import datetime\nimport pandas as pd\n"
        "A = '2024-12-31'\n"  # before the threshold
        "B = pd.Timestamp('2025-08-15')\n"  # line 4
        "C = datetime.date(2026, 1, 1)\n"  # line 5
        "D = 'window 2025/07/02 to 2025/07/09'\n"  # line 6
        "E = '2025-07-01'\n"  # the threshold itself is permitted
        "F = 20250815\n"  # a number, not a date
    )
    problems = scan_date_literals(room_with(tmp_path, code), date(2025, 7, 1))
    lines = sorted({int(problem.split("line ")[1].split(":")[0]) for problem in problems})

    assert lines == [4, 5, 6]


def test_deliverables(tmp_path: Path) -> None:
    assert check_deliverables(tmp_path) == [
        "strategy.py is missing",
        "design.md is missing",
        "self_assessment.md is missing",
    ]
    (tmp_path / "strategy.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "design.md").write_text("The idea.\n", encoding="utf-8")
    (tmp_path / "self_assessment.md").write_text("  \n", encoding="utf-8")
    assert check_deliverables(tmp_path) == ["self_assessment.md is empty"]
