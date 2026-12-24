"""Tests of the list of the contestant models in models.yaml."""

from __future__ import annotations

from pathlib import Path

import pytest

from arena.contestants import load_contestants
from arena.rooms.rooms import room_name
from arena.rooms.telemetry import equivalent_cost
from arena.rooms.telemetry import load_prices


def test_the_contestants_of_the_repository() -> None:
    contestants = load_contestants()
    prices = load_prices()
    tokens = {"input": 1_000_000, "cache_read": 0, "cache_write": 0, "cache_write_1h": 0, "output": 0}

    assert len(contestants) == 21
    # All the contestants use the level xhigh, but three. Their tools do not have that level.
    efforts = {contestant.name: contestant.effort for contestant in contestants.values()}
    for name in ("gemini-carbon", "kimi-k3.1-pro", "glm-5.4"):
        assert efforts.pop(name) == "high", name
    assert set(efforts.values()) == {"xhigh"}
    # The names give 21 different room directories.
    assert len({room_name(c.tool, c.model, 1, c.name) for c in contestants.values()}) == 21
    for contestant in contestants.values():
        if contestant.local:
            # A model on this machine has no cost.
            assert contestant.model_id is None, contestant.name
        else:
            # A model of a vendor has an id, and the price table has a price for that id.
            assert contestant.model_id, contestant.name
            assert equivalent_cost(tokens, [contestant.model_id], prices) is not None, contestant.name
            # The id with the effort level at its end gets the same price.
            assert equivalent_cost(tokens, [contestant.model_id + "-xhigh"], prices) is not None, contestant.name
    assert [name for name, contestant in contestants.items() if contestant.local] == [
        "local-v4.1-flash-1214", "local-qwen4-35b", "local-muse-1.5-30b",
    ]  # fmt: skip


def test_a_contestant_needs_a_tool_and_a_model(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text("effort: high\ncontestants:\n  a: {tool: t, model: m}\n  b: {tool: t, model: m, effort: low, model_id: x}\n", encoding="utf-8")
    contestants = load_contestants(path)
    assert (contestants["a"].effort, contestants["a"].model_id, contestants["b"].effort) == ("high", None, "low")

    path.write_text("contestants:\n  a: {tool: t}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="the contestant a has no value for model"):
        load_contestants(path)
