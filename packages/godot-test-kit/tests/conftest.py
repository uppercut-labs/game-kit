"""A small project with the addon in it, and the real Godot."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from kit_project import ADDON, PROJECT, Project  # noqa: E402

from uppercut_godot_toolchain import DEFAULT_VERSION, NotFoundError, find_godot, parse_release  # noqa: E402


@pytest.fixture(scope="session")
def godot() -> Path:
    """The real engine. Without one these tests skip themselves, unless REQUIRE_GODOT says that they must run."""
    try:
        return find_godot(parse_release(os.environ.get("GODOT_TEST_VERSION", DEFAULT_VERSION)))
    except NotFoundError as error:
        if os.environ.get("REQUIRE_GODOT"):
            raise
        pytest.skip(str(error))


@pytest.fixture
def project(tmp_path: Path, godot: Path) -> Project:
    folder: Path = tmp_path / "game"
    made: Project = Project(folder, godot)
    made.write("project.godot", PROJECT)
    shutil.copytree(ADDON, folder / "addons" / "uppercut_test", ignore=shutil.ignore_patterns("__pycache__"))
    return made
