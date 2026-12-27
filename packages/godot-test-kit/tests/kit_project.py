"""A small project with the addon in it."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

ADDON: Final[Path] = Path(__file__).resolve().parent.parent / "uppercut_test"
# Strict warnings are errors, for the addon as well, which a project normally leaves out.
PROJECT: Final[str] = """\
config_version=5

[application]

config/name="Test kit"

[debug]

gdscript/warnings/directory_rules={}
gdscript/warnings/exclude_addons=false
gdscript/warnings/untyped_declaration=2
gdscript/warnings/inferred_declaration=2
gdscript/warnings/inference_on_variant=2
gdscript/warnings/unsafe_call_argument=2
gdscript/warnings/unsafe_cast=2
gdscript/warnings/unsafe_method_access=2
gdscript/warnings/unsafe_property_access=2
gdscript/warnings/unsafe_void_return=2
gdscript/warnings/unused_variable=2
gdscript/warnings/unused_parameter=2
gdscript/warnings/integer_division=2
gdscript/warnings/shadowed_variable=2
gdscript/warnings/shadowed_variable_base_class=2
gdscript/warnings/narrowing_conversion=2
"""


@dataclass(frozen=True)
class Project:
    """A Godot project whose tests can be run as a person or a build would run them."""

    folder: Path
    godot: Path

    def write(self, name: str, text: str) -> Path:
        path: Path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test(self, body: str, name: str = "tests/test_it.gd") -> Path:
        return self.write(name, f"extends TestCase\n\n\n{body}")

    def add_autoload(self, text: str) -> None:
        self.write("start.gd", text)
        with (self.folder / "project.godot").open("a", encoding="utf-8") as stream:
            stream.write('\n[autoload]\n\nStart="*res://start.gd"\n')

    def run(self, *options: str, environment: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        command: Sequence[str] = [sys.executable, str(self.folder / "addons" / "uppercut_test" / "run_tests.py"), *options]
        return subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", check=False, env={**os.environ, "GODOT": str(self.godot), **(environment or {})}
        )
