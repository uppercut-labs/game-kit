"""Puts this folder on the import path so the tests can share a second decoder."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture(autouse=True)
def own_cache(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """The encoder that a test builds, or a command it starts, stays out of the user's own cache."""
    monkeypatch.setenv("PS_ADPCM_CACHE", str(tmp_path_factory.getbasetemp() / "cache"))
