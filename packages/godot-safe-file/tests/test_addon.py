"""The addon as a game has it: its own tests, a game killed while it saves, and a disk that is full."""

from __future__ import annotations

import os
import random
import resource
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Final

import pytest
from safe_file_game import ADDON, Game, start

MANAGED_COPIES: Final[Path] = Path(os.environ.get("MANAGED_COPIES") or shutil.which("managed-copies") or "")
TAG: Final[str] = "godot-safe-file@1.0.0"
ROUNDS: Final[int] = 12


def test_the_tests_in_the_project_pass(project: Path, godot: Path) -> None:
    run: subprocess.CompletedProcess[str] = subprocess.run(
        [sys.executable, str(project / "addons" / "uppercut_test" / "run_tests.py"), "--no-import", "--godot", str(godot)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr


def test_a_game_that_is_killed_keeps_every_save_it_was_told_is_done(game: Game) -> None:
    dice: random.Random = random.Random(4)
    for turn in range(ROUNDS):
        process: subprocess.Popen[str] = start(game)
        assert process.stdout is not None
        while not process.stdout.readline().startswith("SAVED 1"):
            assert process.poll() is None
        time.sleep(dice.uniform(0.0, 0.25))
        process.send_signal(signal.SIGKILL)
        saved: list[int] = [int(line.removeprefix("SAVED ")) for line in process.stdout.read().splitlines() if line.startswith("SAVED ")]
        process.stdout.close()
        process.wait()
        last: int = saved[-1] if saved else 1
        status, number = game.found()
        # The one after the last may be on disk already, without the game having heard of it.
        assert status == "OK" and number in (last, last + 1), f"round {turn}: {status} {number} after {last}"


def _limit_files(size: int) -> None:
    # A process that ignores the signal gets an error from the write, as it does from a full disk.
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))


def test_a_save_that_does_not_fit_on_the_disk_leaves_the_last_one(game: Game) -> None:
    small: subprocess.Popen[str] = start(game, "--once", "--size=100")
    assert "SAVED OK" in small.communicate()[0]
    large: subprocess.CompletedProcess[str] = subprocess.run(
        game.command("res://tools/keep_saving.gd", "--once", "--size=300000"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **game.environment},
        preexec_fn=lambda: _limit_files(100_000),
        check=False,
    )
    assert "ERROR " in large.stdout, large.stdout + large.stderr
    assert game.found() == ("OK", 1)
    assert [path.name for path in game.saves().iterdir()] == ["game.json"]


@pytest.mark.skipif(not MANAGED_COPIES.is_file(), reason="managed-copies is not installed. Set MANAGED_COPIES to it")
def test_managed_copies_installs_it_and_an_import_leaves_it_as_released(tmp_path: Path, godot: Path) -> None:
    def git(folder: Path, *arguments: str) -> None:
        subprocess.run(["git", "-C", str(folder), "-c", "user.name=Bot", "-c", "user.email=bot@example.com", *arguments], check=True, capture_output=True)

    def managed(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(MANAGED_COPIES), *arguments], cwd=folder, capture_output=True, text=True, encoding="utf-8", check=False)

    source: Path = tmp_path / "source"
    package: Path = source / "packages" / "godot-safe-file"
    package.mkdir(parents=True)
    shutil.copytree(ADDON, package / ADDON.name)
    git(source, "init", "-q", "-b", "main")
    git(source, "add", "-A")
    git(source, "commit", "-q", "-m", "Release")
    git(source, "tag", TAG)
    folder: Path = tmp_path / "game"
    folder.mkdir()
    (folder / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    git(folder, "init", "-q", "-b", "main")
    name: str = ADDON.name
    added: subprocess.CompletedProcess[str] = managed(
        "add", name, source.as_uri(), f"packages/godot-safe-file/{name}", "--version", TAG, "--to", f"addons/{name}"
    )
    assert added.returncode == 0, added.stderr
    (folder / "main.gd").write_text(
        'extends SceneTree\n\n\nfunc _initialize() -> void:\n\tvar error: Error = SafeFile.new("user://a", "a", 1).write_json({})\n\tprint("RESULT ", error)\n\tquit()\n',
        encoding="utf-8",
    )
    player: Game = Game(godot, folder, tmp_path / "player")
    environment: dict[str, str] = {**os.environ, **player.environment}
    subprocess.run([godot, "--headless", "--path", folder, "--import"], env=environment, check=True, capture_output=True)
    run: subprocess.CompletedProcess[str] = subprocess.run(
        player.command("res://main.gd"), env=environment, capture_output=True, text=True, encoding="utf-8", check=False
    )
    assert "RESULT 0" in run.stdout, run.stdout + run.stderr
    checked: subprocess.CompletedProcess[str] = managed("check")
    assert checked.returncode == 0, checked.stdout + checked.stderr
