"""The addon is installed and checked by managed-copies, the way a project gets it."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Final

import pytest
from kit_project import ADDON, PROJECT, Project

SCRIPT: Final[Path] = Path(os.environ.get("MANAGED_COPIES") or shutil.which("managed-copies") or "")
TAG: Final[str] = "godot-test-kit@1.0.0"


def _git(folder: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=Bot", "-c", "user.email=bot@example.com", *arguments], check=True, capture_output=True)


@pytest.mark.skipif(not SCRIPT.is_file(), reason="managed-copies is not installed. Set MANAGED_COPIES to it")
def test_the_addon_installs_runs_and_stays_checked(tmp_path: Path, godot: Path) -> None:
    source: Path = tmp_path / "source"
    shutil.copytree(ADDON, source / "packages" / "godot-test-kit" / "uppercut_test", ignore=shutil.ignore_patterns("__pycache__"))
    _git(source, "init", "-q", "-b", "main")
    _git(source, "add", "-A")
    _git(source, "commit", "-q", "-m", "Release")
    _git(source, "tag", TAG)
    project: Project = Project(tmp_path / "game", godot)
    project.write("project.godot", PROJECT)
    _git(project.folder, "init", "-q", "-b", "main")

    def managed(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(SCRIPT), *arguments], cwd=project.folder, capture_output=True, text=True, encoding="utf-8", check=False)

    added: subprocess.CompletedProcess[str] = managed(
        "add", "uppercut_test", source.as_uri(), "packages/godot-test-kit/uppercut_test", "--version", TAG, "--to", "addons/uppercut_test"
    )
    assert added.returncode == 0, added.stderr
    project.test('func test_it() -> void:\n\tcheck(true, "fine")\n')
    run: subprocess.CompletedProcess[str] = project.run()
    assert run.returncode == 0, run.stdout + run.stderr
    # An import and a run leave the copy as it was released, its .uid files included.
    checked: subprocess.CompletedProcess[str] = managed("check")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    with (project.folder / "addons" / "uppercut_test" / "test_case.gd").open("a", encoding="utf-8") as stream:
        stream.write("# edited\n")
    assert managed("check").returncode == 1
