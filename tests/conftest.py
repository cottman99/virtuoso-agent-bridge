"""Pytest isolation fixtures for virtuoso-agent-bridge."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_agent_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "virtuoso-agent-home"
    monkeypatch.setenv("VIRTUOSO_AGENT_HOME", str(home))
    return home
