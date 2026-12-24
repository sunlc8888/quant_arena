"""Tests of the checks of the path configuration and of the challenge files."""

from __future__ import annotations

from pathlib import Path

import pytest

from arena.challenge import load_challenge
from arena.config import REPO_ROOT
from arena.config import load_paths


def test_the_roots_must_be_absolute_paths(tmp_path: Path) -> None:
    config = tmp_path / "arena.toml"
    config.write_text(
        '[paths]\ndata_root = "data"\nsealed_root = "~/sealed"\nrooms_root = "/rooms"\nresults_root = "/results"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="data_root"):
        load_paths(config)

    config.write_text(config.read_text(encoding="utf-8").replace('"data"', '"/data"'), encoding="utf-8")
    assert load_paths(config).sealed_root == (Path.home() / "sealed").resolve()


def test_a_challenge_with_a_value_that_is_not_permitted(tmp_path: Path) -> None:
    text = (REPO_ROOT / "challenges" / "crypto_cta_v1.yaml").read_text(encoding="utf-8")
    path = tmp_path / "crypto_cta_v1.yaml"
    changes = (
        ("bar_minutes: 15", "bar_minutes: 30", "bar_minutes must be 15"),
        ("max_leverage: 2.0", "max_leverage: 0", "rules.max_leverage"),
        ("evaluate_backtest_minutes: 20", "evaluate_backtest_minutes: 0", "budget.evaluate_backtest_minutes"),
        ("cost_bps: 6", "cost_bps: -1", "rules.cost_bps"),
        # A date in quotation marks is a text in YAML, not a date.
        ("start: 2021-06-15", 'start: "2021-06-15"', "data.start must be a date"),
        ("date_literal_threshold: 2025-07-01", 'date_literal_threshold: "2025-07-01"', "scan.date_literal_threshold must be a date"),
    )
    for old, new, message in changes:
        assert old in text
        path.write_text(text.replace(old, new), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            load_challenge(path)
