"""Tests of the rule that a strategy uses one set of rules for all the instruments."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from test_metrics import make_output

from arena.judge import labels
from arena.judge.audit import instrument_profit
from arena.judge.check import scan_instrument_names

SYMBOLS = ["BTC", "ETH", "SOL", "LINK", "NEAR", "ADA"]


def problems_of(tmp_path: Path, code: str) -> list[str]:
    (tmp_path / "strategy.py").write_text(code, encoding="utf-8")
    return scan_instrument_names(tmp_path, SYMBOLS)


def lines_of(problems: list[str]) -> list[int]:
    return sorted({int(problem.split("line ")[1].split(":")[0]) for problem in problems})


def test_a_strategy_with_one_set_of_rules_has_no_problem(tmp_path: Path) -> None:
    code = (
        '"""Momentum on all the instruments. BTC and ETH are not special here."""\n'
        "import numpy as np\n"
        "# A comment can name BTC.\n"
        "class Strategy:\n"
        "    def on_rebalance(self, ts, market):\n"
        "        close = market.history('close')\n"
        "        near_high = close.iloc[-1] / close.max()\n"  # "near" is a usual word
        "        link = np.sign(near_high - 0.9)\n"  # "link" is a usual word
        "        codes = list(market.symbols[:])\n"  # a copy of the full list
        "        etc = 'method: near, weights etc'\n"
        "        return {code: 0.1 * link[code] for code in codes}\n"
    )
    assert problems_of(tmp_path, code) == []


def test_the_name_of_an_instrument_in_a_string_is_found(tmp_path: Path) -> None:
    code = (
        "A = {'BTC': 0.25}\n"  # line 1
        "B = 'ETHUSDT'\n"  # line 2
        "C = 'btc'.upper()\n"  # line 3: a name that is not a usual word counts in each case
        "D = 'LINK'\n"  # line 4: in upper case, the code of the instrument
        "E = 'link'\n"  # a usual word in lower case
        "F = f'skip {1} SOL-PERP'\n"  # line 6
        "G = 'ABTCX and ETHER'\n"  # other words that contain a code
    )
    problems = problems_of(tmp_path, code)

    assert lines_of(problems) == [1, 2, 3, 4, 6]
    assert "strategy.py line 3: the code names the instrument BTC" in problems


def test_the_name_of_an_instrument_in_a_variable_is_found(tmp_path: Path) -> None:
    code = (
        "btc_filter = 1\n"  # line 1
        "W_ETH = 0.2\n"  # line 2
        "def f(market, NEAR=0.1):\n"  # line 3: an argument
        "    return dict(SOL=0.5)\n"  # line 4: a keyword
        "near_term = 3\n"
        "method = 2\n"  # "method" contains "eth", but it is one word
    )
    assert lines_of(problems_of(tmp_path, code)) == [1, 2, 3, 4]


def test_a_fixed_position_in_the_list_of_instruments_is_found(tmp_path: Path) -> None:
    code = (
        "def f(market, k):\n"
        "    first = market.symbols[0]\n"  # line 2
        "    majors = market.symbols[:5]\n"  # line 3
        "    symbols = market.symbols\n"
        "    last = symbols[-1]\n"  # line 5
        "    one = symbols[k]\n"  # a position that the code calculates
        "    rows = market.history('close').iloc[-1]\n"  # the last bar, not an instrument
        "    return first, majors, last, one, rows\n"
    )
    problems = problems_of(tmp_path, code)

    assert lines_of(problems) == [2, 3, 5]
    assert all("fixed position" in problem for problem in problems)


def test_a_module_that_the_strategy_imports_is_scanned(tmp_path: Path) -> None:
    (tmp_path / "helper.py").write_text("FAVORITE = 'ETH'\n", encoding="utf-8")
    (tmp_path / "research.py").write_text("X = 'BTC'\n", encoding="utf-8")  # the strategy does not import it

    assert problems_of(tmp_path, "import helper\n") == ["helper.py line 1: the code names the instrument ETH"]


def test_the_label_is_a_note_and_has_its_place(tmp_path: Path) -> None:
    assert not labels.is_alarm(labels.INSTRUMENT_LITERAL)
    assert labels.finish({labels.INSTRUMENT_LITERAL, labels.BUSTED}) == [labels.INSTRUMENT_LITERAL, labels.BUSTED]


def test_profit_of_each_instrument() -> None:
    output = make_output([100.0, 110.0], [[0.0, 0.0], [0.5, 0.5]])
    output.stats["instrument_profit"] = {
        "BTC": {"price_profit": 30.0, "fees": 1.0, "funding_cost": -1.0, "net_profit": 30.0},
        "ETH": {"price_profit": -4.0, "fees": 1.0, "funding_cost": 0.0, "net_profit": -5.0},
        "SOL": {"price_profit": -14.0, "fees": 1.0, "funding_cost": 0.0, "net_profit": -15.0},
    }
    result = instrument_profit(output)

    assert [row["symbol"] for row in result["instrument_profit"]] == ["BTC", "ETH", "SOL"]  # the largest profit first
    assert result["top_instrument"] == "BTC"
    assert result["top_instrument_share"] == pytest.approx(30.0 / 50.0)
    assert result["profit_without_top"] == pytest.approx(-20.0)


def test_profit_of_each_instrument_without_a_trade() -> None:
    output = make_output([100.0, 100.0], [[0.0, 0.0], [0.0, 0.0]])
    assert instrument_profit(output)["top_instrument"] is None  # a table from an older version has no values

    output.stats["instrument_profit"] = {"BTC": {"price_profit": 0.0, "fees": 0.0, "funding_cost": 0.0, "net_profit": 0.0}}
    result = instrument_profit(output)
    assert result["top_instrument"] is None
    assert math.isnan(result["top_instrument_share"])
