"""Tests of the strategy template: the ``market`` object, the loader, and the weight limits."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from synthetic import START
from synthetic import STEP
from synthetic import make_challenge
from synthetic import make_data

from arena.engine.template import StrategyError
from arena.engine.template import clean_weights
from arena.engine.template import load_strategy
from arena.engine.template import make_market
from arena.engine.template import strategy_environment


def bar_number(ts: int) -> float:
    """Return a price that is the number of 15-minute bars from the start of the segment."""
    return 1000.0 + (ts - START) // STEP


def market_at(now_ns: int, funding: list | None = None) -> object:
    data, _, _ = make_data(bar_number, lambda _ts: 50.0, funding)
    market, set_state = make_market(data, default_interval="1h", default_bars=4, max_lookback_days=200)
    set_state(now_ns, {"BTC": 0.0, "ETH": 0.0}, 100000.0)
    return market


def test_history_ends_at_the_decision_time() -> None:
    now = START + 10 * STEP  # 02:30
    market = market_at(now)

    close = market.history("close", "15m", 3)
    assert close.index[-1].value == now
    assert close["BTC"].tolist() == [1008.0, 1009.0, 1010.0]
    assert list(close.columns) == ["BTC", "ETH"]

    # 02:30 is not the close of an hour bar. The newest hour bar closed at 02:00.
    hourly = market.history("close", "1h", 2)
    assert hourly.index[-1].value == START + 8 * STEP
    assert hourly["BTC"].tolist() == [1004.0, 1008.0]

    # Without arguments, the declared interval and lookback apply.
    assert market.history().shape == (4, 2)
    # The high of an hour bar is the largest high of its four base bars.
    assert market.history("high", "1h", 1)["BTC"].iloc[0] == 1008.0


def test_history_returns_a_copy() -> None:
    market = market_at(START + 10 * STEP)
    first = market.history("close", "15m", 3)
    first.iloc[:, :] = -1.0
    assert market.history("close", "15m", 3)["BTC"].tolist() == [1008.0, 1009.0, 1010.0]


def test_market_object_does_not_give_the_data_or_let_a_strategy_change_it() -> None:
    market = market_at(START + 10 * STEP)

    # The object has no attribute that refers to the full market data.
    assert [name for name in dir(market) if not name.startswith("__")] == [
        "equity",
        "funding",
        "history",
        "positions",
        "symbols",
        "ts",
    ]
    assert not hasattr(market, "_data")
    with pytest.raises(AttributeError):
        market.cache = 1

    # A change to the list of symbols does not change the column names of the tables.
    symbols = market.symbols
    symbols.sort(reverse=True)
    symbols.append("XYZ")
    assert market.symbols == ["BTC", "ETH"]
    assert list(market.history("close", "15m", 1).columns) == ["BTC", "ETH"]
    market.positions["BTC"] = 9.0
    assert market.positions == {"BTC": 0.0, "ETH": 0.0}


def test_history_refuses_bad_requests() -> None:
    market = market_at(START + 10 * STEP)
    with pytest.raises(StrategyError, match="Unknown field"):
        market.history("vwap")
    with pytest.raises(StrategyError, match="Unknown interval"):
        market.history("close", "2h", 3)
    with pytest.raises(StrategyError, match="200 days"):
        market.history("close", "15m", 200 * 96 + 1)
    # Exactly 200 days is permitted.
    assert len(market.history("close", "15m", 200 * 96)) > 0


def test_funding_shows_only_settlements_up_to_the_decision_time() -> None:
    funding = [
        ("BTC", "0.0001", START + 16 * STEP, 4),  # 04:00, BTC only
        ("BTC", "0.0002", START + 32 * STEP, 4),  # 08:00, the two instruments
        ("ETH", "-0.0003", START + 32 * STEP, 8),
        ("BTC", "0.0004", START + 48 * STEP, 4),  # 12:00, after the decision time
    ]
    market = market_at(START + 32 * STEP, funding)
    table = market.funding(5)

    assert [ts.value for ts in table.index] == [START + 16 * STEP, START + 32 * STEP]
    assert table["BTC"].tolist() == [0.0001, 0.0002]
    assert np.isnan(table["ETH"].iloc[0])  # ETH had no settlement at 04:00
    assert table["ETH"].iloc[1] == -0.0003


def test_clean_weights() -> None:
    symbols = ["BTC", "ETH", "SOL"]
    # A missing instrument gets 0. The limit of one instrument is 0.25.
    weights, invalid, limited = clean_weights({"BTC": 0.9, "ETH": -0.1}, symbols, 0.25, 2.0)
    assert weights.tolist() == [0.25, -0.1, 0.0]
    assert (invalid, limited) == (0, 1)

    # The sum of the absolute weights is 0.75. The leverage limit of 0.5 scales them by 2/3.
    weights, _, limited = clean_weights({"BTC": 0.25, "ETH": -0.25, "SOL": 0.25}, symbols, 0.25, 0.5)
    assert weights.tolist() == pytest.approx([1 / 6, -1 / 6, 1 / 6])
    assert limited == 1

    # A value that is not a number becomes 0.
    weights, invalid, limited = clean_weights({"BTC": float("nan"), "ETH": None, "SOL": 0.1}, symbols, 0.25, 2.0)
    assert weights.tolist() == [0.0, 0.0, 0.1]
    assert (invalid, limited) == (2, 0)

    with pytest.raises(StrategyError, match="unknown instruments"):
        clean_weights({"XYZ": 0.1}, symbols, 0.25, 2.0)
    with pytest.raises(StrategyError, match="dict or None"):
        clean_weights([0.1, 0.2], symbols, 0.25, 2.0)


def write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "strategy.py"
    path.write_text(body, encoding="utf-8")
    return path


GOOD = """
class Strategy:
    rebalance_interval = "{interval}"
    lookback_bars = {lookback}

    def on_rebalance(self, ts, market):
        return {{}}
"""


def test_load_strategy_reads_the_declarations(tmp_path: Path) -> None:
    loaded = load_strategy(write(tmp_path, GOOD.format(interval="4h", lookback=180)), make_challenge())
    assert (loaded.interval, loaded.interval_minutes, loaded.lookback_bars) == ("4h", 240, 180)
    # 200 days of 4-hour bars are 1200 bars. This value is the limit.
    load_strategy(write(tmp_path, GOOD.format(interval="4h", lookback=1200)), make_challenge())


def test_load_strategy_refuses_bad_files(tmp_path: Path) -> None:
    challenge = make_challenge()
    cases = {
        "x = 1": "class with the name Strategy",
        GOOD.format(interval="2h", lookback=10): "rebalance_interval must be one of",
        GOOD.format(interval="4h", lookback=1201): "200 days",
        GOOD.format(interval="1d", lookback=0): "positive whole number",
        "class Strategy:\n    rebalance_interval = '1d'\n    lookback_bars = 1\n": "on_rebalance",
        "import a_library_that_does_not_exist": "import of strategy.py failed",
        "class Strategy:\n    def __init__(self):\n        raise RuntimeError('broken')\n": r"Strategy\(\) failed",
    }
    for body, message in cases.items():
        with pytest.raises(StrategyError, match=message):
            load_strategy(write(tmp_path, body), challenge)


def test_load_strategy_accepts_dataclasses_with_postponed_annotations(tmp_path: Path) -> None:
    body = """
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Settings:
    window: int = 5


class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 5
    settings = Settings()

    def on_rebalance(self, ts, market):
        return {}
"""
    loaded = load_strategy(write(tmp_path, body), make_challenge())
    assert loaded.instance.settings.window == 5


def test_load_strategy_runs_the_given_text_and_not_the_file(tmp_path: Path) -> None:
    path = write(tmp_path, GOOD.format(interval="1d", lookback=7))
    source = path.read_bytes()
    # The file changes after the command read it.
    path.write_text(GOOD.format(interval="4h", lookback=99), encoding="utf-8")

    loaded = load_strategy(path, make_challenge(), source)
    assert (loaded.interval, loaded.lookback_bars) == ("1d", 7)


USES_HELPER = """
import helper


class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1
    value = helper.VALUE

    def on_rebalance(self, ts, market):
        return {}
"""


def test_helper_modules_do_not_stay_in_memory_between_rooms(tmp_path: Path) -> None:
    import sys

    values = []
    for name, value in (("room_a", 1), ("room_b", 2)):
        room = tmp_path / name
        room.mkdir()
        (room / "helper.py").write_text(f"VALUE = {value}\n", encoding="utf-8")
        path = write(room, USES_HELPER)
        with strategy_environment(room):
            values.append(load_strategy(path, make_challenge()).instance.value)
        # After the run, the process has no module and no import path of the room.
        assert "helper" not in sys.modules
        assert str(room.resolve()) not in sys.path
        assert not [module for module in sys.modules if module.startswith("arena_strategy_")]

    # Each room gets its own helper module.
    assert values == [1, 2]


def test_purge_keeps_the_libraries_when_the_environment_is_in_the_strategy_directory() -> None:
    import sys

    import numpy

    from arena.config import REPO_ROOT
    from arena.engine.template import purge_strategy_modules

    # The environment (.venv) is in the repository root. A strategy file can be there too.
    before = set(sys.modules)
    purge_strategy_modules(REPO_ROOT)
    assert sys.modules["numpy"] is numpy
    assert "pandas" in sys.modules and "nautilus_trader" in sys.modules
    removed = before - set(sys.modules)
    # Only modules of the test files in the repository can go away.
    assert not [name for name in removed if not name.startswith(("arena_strategy_", "synthetic", "harness", "test_", "conftest"))]
    assert "__main__" in sys.modules
