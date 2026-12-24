"""Tests of the static checks of a room. They do not run a backtest."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from arena.config import Paths
from arena.judge.check import check_deliverables
from arena.judge.check import reported_trials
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
        "HERE = Path(__file__).parent\nALSO_HERE = Path(__file__).resolve().parent / 'model.pkl'\n"
        "import os\nDIRECTORY = os.path.dirname(os.path.abspath(__file__))\nDOTS = 'wait...'\n"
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

    # The self-assessment must give the number of trials in one line of a fixed form.
    (tmp_path / "self_assessment.md").write_text("我看了大约 340 组配置。\n", encoding="utf-8")
    assert check_deliverables(tmp_path) == [
        "self_assessment.md has no line of the form: 试验次数：<a whole number, 1 or more>",
    ]
    (tmp_path / "self_assessment.md").write_text("# 自评\n\n试验次数：340\n", encoding="utf-8")
    assert check_deliverables(tmp_path) == []


def test_reported_trials(tmp_path: Path) -> None:
    assert reported_trials(tmp_path) is None  # no file
    cases = {
        "试验次数：340": 340,
        "- **试验次数**：约 1,200 组": 1200,
        "试验次数: `25`": 25,
        "## 试验次数：**7**": 7,
        "试验次数：0": None,  # a run has at least one trial
        "试验次数：很多": None,
        "我试了 340 次": None,
    }
    for text, expected in cases.items():
        (tmp_path / "self_assessment.md").write_text(f"# 自评\n\n{text}\n", encoding="utf-8")
        assert reported_trials(tmp_path) == expected, text


def test_paths_that_a_strategy_makes_from_parts_are_found(tmp_path: Path) -> None:
    code = (
        "import os\nimport pathlib\nimport sys\nfrom os import environ\nfrom pathlib import Path\n"  # line 4: environ
        "A = Path.cwd().parent.parent / 'quant' / 'data'\n"  # line 6
        "B = Path('..') / 'x'\n"  # line 7
        "C = Path(__file__).resolve().parents[2]\n"  # line 8
        "D = pathlib.Path.home()\n"  # line 9
        "E = Path('data').expanduser()\n"  # line 10
        "F = os.path.dirname(os.path.dirname(__file__))\n"  # line 11
        "G = os.path.join(os.pardir, 'x')\n"  # line 12
        "H = Path(__file__).parent.parent\n"  # line 13
    )
    problems = scan_data_access(room_with(tmp_path, code), PATHS)
    lines = sorted({int(problem.split("line ")[1].split(":")[0]) for problem in problems})

    assert lines == [4, 6, 7, 8, 9, 10, 11, 12, 13]


def test_code_that_reads_the_internals_of_an_object_is_found(tmp_path: Path) -> None:
    code = (
        "class Strategy:\n"
        "    def on_rebalance(self, ts, market):\n"
        "        a = market._data\n"  # line 3
        "        b = type(market).history.__closure__[0].cell_contents\n"  # line 4
        "        c = market.history.__globals__\n"  # line 5
        "        d = eval('market')\n"  # line 6
        "        e = __import__('requests')\n"  # line 7
        "        f = self.__class__.__name__\n"  # permitted
        "        self.__dict__.update({'window': 5})\n"  # permitted
        "        g = getattr(market, 'equity')\n"  # permitted: a public attribute
        "        h = getattr(market, '_data', None)\n"  # line 11
        "        i = getattr(market.history, '__closure__')\n"  # line 12
        "        j = __builtins__['open']\n"  # line 13
        "        return {}\n"
    )
    problems = scan_data_access(room_with(tmp_path, code), PATHS)
    lines = sorted({int(problem.split("line ")[1].split(":")[0]) for problem in problems})

    assert lines == [3, 4, 5, 6, 7, 11, 12, 13]


def test_modules_that_read_the_process_are_not_permitted(tmp_path: Path) -> None:
    code = "import importlib\nimport gc\nimport inspect\nimport ctypes\nimport runpy\n"
    assert len(scan_libraries(room_with(tmp_path, code))) == 5


def test_relative_imports_of_a_package_are_scanned(tmp_path: Path) -> None:
    package = tmp_path / "tools"
    (package / "deep").mkdir(parents=True)
    (package / "__init__.py").write_text("from .loader import DATA\nfrom . import helper\n", encoding="utf-8")
    (package / "loader.py").write_text("from .deep.reader import read\nDATA = read()\n", encoding="utf-8")
    (package / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    (package / "deep" / "__init__.py").write_text("", encoding="utf-8")
    (package / "deep" / "reader.py").write_text(
        "from ..helper import VALUE\n\n\ndef read():\n    return open('/home/user/elsewhere/file.csv')\n",
        encoding="utf-8",
    )
    room = room_with(tmp_path, "import tools\n")

    problems = scan_data_access(room, PATHS)
    assert len(problems) == 1 and problems[0].startswith("tools/deep/reader.py line 5")
    assert scan_libraries(room) == []


def test_only_the_code_that_runs_in_a_backtest_is_scanned(tmp_path: Path) -> None:
    # A research script can read the development tables. The strategy does not import it.
    (tmp_path / "research.py").write_text(
        "import subprocess\nimport pandas as pd\n"
        "bars = pd.read_parquet('/home/user/quant_arena_data/crypto_cta_v1/tables/bars_1d.parquet')\n",
        encoding="utf-8",
    )
    # The strategy imports these two modules. Thus the scan reads them.
    (tmp_path / "features.py").write_text("import numpy as np\nfrom tools import loader\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "tools" / "loader.py").write_text("DATA = open('/home/user/other/file.csv')\n", encoding="utf-8")
    room = room_with(tmp_path, "import features\n")

    assert scan_libraries(room) == []
    problems = scan_data_access(room, PATHS)
    assert len(problems) == 1 and problems[0].startswith("tools/loader.py line 1")


def test_a_snapshot_can_replace_the_text_of_the_strategy(tmp_path: Path) -> None:
    room = room_with(tmp_path, "import numpy\n")
    assert scan_libraries(room, b"import requests\n") != []
    assert scan_data_access(room, PATHS, b"X = open('../x')\n") != []
