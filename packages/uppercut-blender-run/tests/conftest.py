import importlib.util
import os
import sys
from pathlib import Path
from typing import Final

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from uppercut_blender_run.launcher import Blender, find_blender  # noqa: E402

REAL_BLENDER: Final[str | None] = os.environ.get("BLENDER_RUN_TEST_BLENDER")
TESTS: Final[Path] = Path(__file__).resolve().parent


def pytest_report_header() -> str:
    return f"Blender under test: {REAL_BLENDER or 'the bpy package behind tests/stand_in_blender.py'}"


@pytest.fixture(autouse=True)
def no_named_blender(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BLENDER", raising=False)
    monkeypatch.delenv("BLENDER_BIN", raising=False)


@pytest.fixture(scope="session")
def blender(tmp_path_factory: pytest.TempPathFactory) -> Blender:
    if REAL_BLENDER is not None:
        return find_blender(REAL_BLENDER)
    if importlib.util.find_spec("bpy") is None:
        pytest.skip("needs the bpy package, or a Blender in BLENDER_RUN_TEST_BLENDER")
    program: Path = tmp_path_factory.mktemp("program") / "blender"
    program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{TESTS / "stand_in_blender.py"}" "$@"\n', encoding="utf-8")
    program.chmod(0o755)
    return find_blender(program)


@pytest.fixture
def scripts() -> Path:
    return TESTS / "scripts"
