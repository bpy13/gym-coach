"""Shared test setup."""

import pytest

from gym_coach import auto_build


@pytest.fixture(autouse=True)
def _no_real_request_folder(tmp_path, monkeypatch):
    """No test reads or writes the real %USERPROFILE%\\.orchestrator\\bot-requests: a poll
    would otherwise send and delete the orchestrator's real build results (rule 21)."""
    root = tmp_path / "bot-requests"
    monkeypatch.setattr(auto_build, "root_dir", lambda: root)
    return root
