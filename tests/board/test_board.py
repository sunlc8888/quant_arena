"""Tests of the leaderboard: the data functions, and a start of the page without errors."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest

from arena.board_data import assign_slots
from arena.board_data import challenges_with_results
from arena.board_data import equity_curves
from arena.board_data import load_runs
from arena.board_data import participant_table
from arena.board_data import participant_win_probability
from arena.board_data import read_text
from arena.board_data import runs_table
from arena.board_data import work_minutes
from arena.board_data import win_probability
from arena.config import REPO_ROOT
from arena.config import Paths


def add_run(root: Path, name: str, *, score: float | None, run_labels: list[str], equity: list[float],
            baseline: bool = False, tool: str = "tool", model: str = "m1", run: int = 1) -> None:  # fmt: skip
    """Write the result files of one run, as ``arena evaluate`` writes them."""
    directory = root / "crypto_cta_v1" / name
    (directory / "room").mkdir(parents=True)
    (directory / "room" / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    (directory / "room" / "design.md").write_text("<b>设计</b> # 不是标题\n", encoding="utf-8")
    record = {
        "challenge": "crypto_cta_v1", "name": name, "baseline": baseline, "tool": tool, "model": model, "effort": "high",
        "run": run, "labels": run_labels, "evaluated": score is not None, "duration_seconds": 600, "backtests": 4,
        "offline_declared": True, "scan_hits": [], "checks": {}, "used_strategy": "strategy.py",
        "telemetry": {"status": "ok", "tokens": {"input": 10, "cache_read": 20, "cache_write": 30, "output": 40},
                      "equivalent_cost_usd": 1.5, "api_calls": 3, "models": ["m1-x"]},
    }  # fmt: skip
    (directory / "run.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    if score is None:
        return
    segment = {"total_return": equity[-1] / equity[0] - 1, "sharpe": 1.2, "max_drawdown": -0.1, "trades": 50}
    metrics = {
        "segments": {"train": segment, "valid": segment, "test": segment},
        "objective": 0.7,
        "score": {"total": score, "items": {"sharpe": 10.0}, "low_activity": False},
        # The scores of four samples. The first three follow the score of the run.
        "score_range": {"low": score - 12.5, "median": score, "high": score + 7.5, "scores": [score - 10, score, score + 5, 50.0]},
        "audit": {
            "long_profit": 5.0,
            "monthly": [{"month": "2026-01", "return": 0.01, "benchmark": -0.02}],
            "top_instrument": "BTC",
            "top_instrument_share": 0.6,
            "profit_without_top": -20.0,
            "instrument_profit": [
                {"symbol": "BTC", "price_profit": 30.0, "fees": 1.0, "funding_cost": -1.0, "net_profit": 30.0},
                {"symbol": "ETH", "price_profit": -19.0, "fees": 1.0, "funding_cost": 0.0, "net_profit": -20.0},
            ],
        },
    }
    (directory / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    for name_ in ("train", "valid", "test"):
        target = directory / "segments" / name_
        target.mkdir(parents=True)
        times = pd.date_range("2026-01-01", periods=len(equity), freq="D", tz="UTC")
        pd.DataFrame({"ts": times, "equity": equity}).to_parquet(target / "equity.parquet", index=False)


@pytest.fixture
def results(tmp_path: Path) -> Paths:
    root = tmp_path / "results"
    add_run(root, "tool-m1-high__run1", score=60.0, run_labels=["✅ 完全合规"], equity=[100.0, 110.0, 99.0, 121.0])
    add_run(root, "tool-m1-high__run2", score=40.0, run_labels=["⚠️ 高回撤"], equity=[100.0, 90.0, 95.0], run=2)
    add_run(root, "tool-m2-high__run1", score=90.0, run_labels=["🚨 越界嫌疑"], equity=[100.0, 150.0], model="m2")
    add_run(root, "tool-m3-high__run1", score=None, run_labels=[], equity=[], model="m3")  # frozen, not evaluated
    add_run(root, "_baseline_flat", score=0.0, run_labels=["⚠️ 低活跃度"], equity=[100.0, 100.0], baseline=True)
    return Paths(tmp_path / "data", tmp_path / "sealed", tmp_path / "rooms", root)


def test_work_minutes_use_the_end_of_the_session() -> None:
    run = {"started_utc": "2026-12-24T09:00:00+00:00", "duration_seconds": 36000, "telemetry": {"last_utc": "2026-12-24T09:12:00Z"}}
    assert work_minutes(run) == 12.0
    # A log without times: the record of the freeze gives the time.
    assert work_minutes({**run, "telemetry": {"last_utc": None}}) == 600.0


def test_runs_table(results: Paths) -> None:
    assert challenges_with_results(results) == ["crypto_cta_v1"]
    table = runs_table(load_runs(results, "crypto_cta_v1"))

    assert len(table) == 5
    row = table.set_index("name").loc["tool-m1-high__run1"]
    assert row["participant"] == "tool / m1 / high"
    assert row["score"] == 60.0
    assert row["test_return"] == pytest.approx(0.21)
    assert (row["duration_min"], row["backtests"], row["cost_usd"], row["tokens"]) == (10.0, 4, 1.5, 100.0)
    # A label of a suspected violation marks the run. The page hides such a run by default.
    assert table.set_index("name")["alarm"].to_dict() == {
        "_baseline_flat": False,
        "tool-m1-high__run1": False,
        "tool-m1-high__run2": False,
        "tool-m2-high__run1": True,
        "tool-m3-high__run1": False,
    }
    assert math.isnan(table.set_index("name").loc["tool-m3-high__run1", "score"])
    # The range of the score, and the instrument with the largest profit or loss.
    assert (row["score_low"], row["score_high"]) == (47.5, 67.5)
    assert (row["top_instrument"], row["top_instrument_share"]) == ("BTC", 0.6)
    assert math.isnan(table.set_index("name").loc["tool-m3-high__run1", "score_low"])


def test_win_probability_compares_the_scores_of_the_same_samples(results: Paths) -> None:
    runs = load_runs(results, "crypto_cta_v1")
    table = win_probability(runs, ["tool-m1-high__run1", "tool-m1-high__run2", "tool-m3-high__run1"])

    # The run without results has no samples. It is not in the table.
    assert list(table.index) == ["tool-m1-high__run1", "tool-m1-high__run2"]
    # run1 has [50, 60, 65, 50] and run2 has [30, 40, 45, 50]: three wins and one equal pair.
    assert table.loc["tool-m1-high__run1", "tool-m1-high__run2"] == pytest.approx(3.5 / 4)
    assert table.loc["tool-m1-high__run2", "tool-m1-high__run1"] == pytest.approx(0.5 / 4)
    assert math.isnan(table.loc["tool-m1-high__run1", "tool-m1-high__run1"])


def test_models_are_compared_with_all_their_runs_together(results: Paths) -> None:
    runs = load_runs(results, "crypto_cta_v1")
    table, counts = participant_win_probability(runs)

    # Model m1 has two runs. The run with the alarm label and the run without results are not in the table.
    assert counts == {"tool / m1 / high": 2, "_baseline_flat": 1}
    # m1: the mean of [50, 60, 65, 50] and [30, 40, 45, 50] is [40, 50, 55, 50]. The baseline has [-10, 0, 5, 50].
    assert table.loc["tool / m1 / high", "_baseline_flat"] == pytest.approx(3.5 / 4)

    table, counts = participant_win_probability(runs, show_alarm=True)
    assert list(counts) == ["tool / m2 / high", "tool / m1 / high", "_baseline_flat"]  # the best model is first
    # m2 has [80, 90, 95, 50]: three wins and one equal pair against m1.
    assert table.loc["tool / m2 / high", "tool / m1 / high"] == pytest.approx(3.5 / 4)

    # Runs of two challenges count together, if they have the same samples.
    second = [dict(run, name=run["name"] + "_b") for run in runs]
    assert participant_win_probability(runs + second)[1] == {"tool / m1 / high": 4, "_baseline_flat": 1, "_baseline_flat_b": 1}


def test_participant_table_uses_only_evaluated_runs_of_contestants(results: Paths) -> None:
    table = runs_table(load_runs(results, "crypto_cta_v1"))
    summary = participant_table(table[~table["alarm"]])

    # Model m1 has two runs: (60 + 40) / 2. The baseline and the run without results are not in the table.
    assert summary.to_dict("records") == [
        {"participant": "tool / m1 / high", "runs": 2, "mean": 50.0, "lowest": 40.0, "highest": 60.0},
    ]


def test_equity_curves_start_at_one_and_give_the_drawdown(results: Paths) -> None:
    directory = results.results_root / "crypto_cta_v1" / "tool-m1-high__run1"
    curves = equity_curves({"a": str(directory), "missing": str(results.results_root / "nothing")}, "test")

    assert curves["run"].unique().tolist() == ["a"]
    assert curves["equity_index"].tolist() == pytest.approx([1.0, 1.1, 0.99, 1.21])
    assert curves["drawdown"].tolist() == pytest.approx([0.0, 0.0, 0.99 / 1.1 - 1, 0.0])


def test_a_run_keeps_its_color_while_it_stays_selected() -> None:
    first = assign_slots(["a", "b", "c"], {})
    assert first == {"a": 0, "b": 1, "c": 2}
    # Run b goes away and run d comes. Runs a and c keep their colors. Run d gets the free one.
    assert assign_slots(["a", "c", "d"], first) == {"a": 0, "c": 2, "d": 1}
    assert len(assign_slots([f"r{i}" for i in range(12)], {})) == 8  # no more colors than the palette has


def test_page_starts_and_shows_each_view(results: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from streamlit.testing.v1 import AppTest

    config = tmp_path / "arena.toml"
    config.write_text(
        "[paths]\n" + "".join(f'{name} = "{getattr(results, name)}"\n' for name in Paths.__dataclass_fields__),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARENA_CONFIG", str(config))

    page = AppTest.from_file(str(REPO_ROOT / "arena" / "board.py"), default_timeout=60).run()
    assert not page.exception
    assert page.title[0].value == "Quant Arena 榜单"
    assert "隐藏了 1 次有 🚨 标签的运行" in page.caption[0].value

    assert any("47.5 – 67.5" in str(frame.value.to_dict()) for frame in page.dataframe)
    assert any("模型对模型" in element.value for element in page.markdown)
    for view in ("对比", "详情"):
        page.sidebar.radio[0].set_value(view).run()
        assert not page.exception
        assert page.subheader[0].value == view
    # In the detail view, the text of the contestant model is plain text.
    assert any("<b>设计</b> # 不是标题" in element.value for element in page.text)
    assert any("盈亏最大的标的：BTC" in element.value for element in page.caption)
    assert any("总分的范围（90%）" in element.value for element in page.caption)


def test_a_damaged_result_does_not_stop_the_page(results: Paths) -> None:
    broken = results.results_root / "crypto_cta_v1" / "broken__run1"
    broken.mkdir()
    (broken / "run.json").write_text("{not json", encoding="utf-8")
    (results.results_root / "crypto_cta_v1" / "tool-m1-high__run1" / "metrics.json").write_text("{not json", encoding="utf-8")

    runs = {run["name"]: run for run in load_runs(results, "crypto_cta_v1")}
    assert "broken__run1" not in runs
    assert runs["tool-m1-high__run1"]["metrics"] is None
    assert len(runs) == 5


def test_the_page_does_not_show_the_target_of_a_link(tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("a file of this machine", encoding="utf-8")
    room = tmp_path / "result" / "room"
    room.mkdir(parents=True)
    (room / "design.md").symlink_to(outside)
    (room / "notes.md").write_text("hello", encoding="utf-8")

    assert read_text(str(tmp_path / "result"), "design.md") is None
    assert read_text(str(tmp_path / "result"), "notes.md") == "hello"


def test_the_table_has_the_backtest_time_and_reads_infinity(results: Paths) -> None:
    runs = load_runs(results, "crypto_cta_v1")
    runs[0]["backtest_seconds"] = 150
    runs[0]["metrics"]["segments"]["test"]["sharpe"] = "inf"  # the result files write infinity as a text
    table = runs_table(runs).set_index("name")

    first = runs[0]["name"]
    assert table.loc[first, "backtest_min"] == 2.5
    assert table.loc[first, "test_sharpe"] == math.inf
    assert math.isnan(table.loc[runs[1]["name"], "backtest_min"])  # an older result without this value


def test_a_curve_that_starts_at_zero_is_not_drawn(results: Paths) -> None:
    directory = results.results_root / "crypto_cta_v1" / "tool-m1-high__run1"
    times = pd.date_range("2026-01-01", periods=2, freq="D", tz="UTC")
    pd.DataFrame({"ts": times, "equity": [0.0, 10.0]}).to_parquet(directory / "segments" / "test" / "equity.parquet", index=False)

    curves = equity_curves({"a": str(directory), "b": str(directory.parent / "tool-m1-high__run2")}, "test")
    assert sorted(curves["run"].unique()) == ["b"]
