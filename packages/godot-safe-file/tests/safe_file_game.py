"""One player's copy of the test project, and what its next start finds."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from uppercut_godot_toolchain import DEFAULT_VERSION, GodotRun, Release, parse_release, prepare_user_folder, run_godot

ADDON: Final[Path] = Path(__file__).resolve().parent.parent / "uppercut_safe_file"
TEST_KIT: Final[Path] = ADDON.parent.parent / "godot-test-kit" / "uppercut_test"
RELEASE: Final[Release] = parse_release(os.environ.get("GODOT_TEST_VERSION", DEFAULT_VERSION))


@dataclass
class Game:
    """A copy of the test project, and a user:// folder for one player."""

    godot: Path
    folder: Path
    player: Path
    environment: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.environment = prepare_user_folder(self.player, RELEASE)

    def saves(self) -> Path:
        return next(self.player.rglob("saves"))

    def command(self, script: str, *arguments: str) -> list[str]:
        return [str(self.godot), "--headless", "--path", str(self.folder), "--script", script, "--", *arguments]

    def found(self) -> tuple[str, int]:
        """What the next start of the game reads."""
        run: GodotRun = run_godot(self.godot, ["--script", "res://tools/show_save.gd"], project=self.folder, headless=True, environment=self.environment)
        answer: Sequence[str] = next(line for line in run.output.splitlines() if line.startswith("FOUND ")).split()
        assert "ERROR" not in run.output, run.output
        return answer[1], int(answer[2])


def start(game: Game, *arguments: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        game.command("res://tools/keep_saving.gd", *arguments),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        env={**os.environ, **game.environment},
    )
