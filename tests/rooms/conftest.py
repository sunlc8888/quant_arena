"""Shared set-up of the room tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def no_real_session_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure that a test does not read the session logs of the person who runs the tests."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude_home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex_home"))
    monkeypatch.setenv("ANTIGRAVITY_HOME", str(tmp_path / "antigravity_home"))
