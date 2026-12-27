"""The test project with both addons in it, imported once, and the real Godot."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from safe_file_game import ADDON, RELEASE, TEST_KIT, Game  # noqa: E402

from uppercut_godot_toolchain import GodotRun, NotFoundError, find_godot, import_project, prepare_user_folder  # noqa: E402


@pytest.fixture(scope="session")
def godot() -> Path:
    """The real engine. Without one these tests skip themselves, unless REQUIRE_GODOT says that they must run."""
    try:
        return find_godot(RELEASE)
    except NotFoundError as error:
        if os.environ.get("REQUIRE_GODOT"):
            raise
        pytest.skip(str(error))


@pytest.fixture(scope="session")
def project(godot: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder: Path = tmp_path_factory.mktemp("safe-file") / "game"
    shutil.copytree(ADDON.parent / "tests" / "project", folder)
    for addon in (ADDON, TEST_KIT):
        shutil.copytree(addon, folder / "addons" / addon.name, ignore=shutil.ignore_patterns("__pycache__"))
    imported: GodotRun = import_project(godot, folder, environment=prepare_user_folder(folder.parent / "import", RELEASE))
    assert imported.exit_code == 0, imported.output
    return folder


@pytest.fixture
def game(godot: Path, project: Path, tmp_path: Path) -> Game:
    return Game(godot, project, tmp_path / "player")
