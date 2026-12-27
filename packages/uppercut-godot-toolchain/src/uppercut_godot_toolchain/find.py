"""Finding a Godot of the right version that is already on this computer."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Final

from .errors import NotFoundError, ToolchainError
from .folders import toolchain_root
from .releases import Host, Release, editor_file, this_host

GODOT_VARIABLE: Final[str] = "GODOT"
PATH_NAMES: Final[tuple[str, ...]] = ("godot", "godot4", "Godot")
MAC_PROGRAM: Final[str] = "Godot.app/Contents/MacOS/Godot"
MAC_APPLICATIONS: Final[Path] = Path("/Applications")
VERSION_SECONDS: Final[float] = 60.0


def godot_version(program: Path) -> str:
    """What the program answers to ``--version``, or an empty text when it is no Godot."""
    try:
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            [str(program), "--headless", "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=VERSION_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    lines: list[str] = completed.stdout.strip().splitlines()
    return lines[-1].strip() if completed.returncode == 0 and lines else ""


def _console_program(program: Path) -> Path:
    """On Windows, the program beside this one that prints to a terminal."""
    if program.suffix.lower() != ".exe" or program.stem.endswith("_console"):
        return program
    console: Path = program.with_name(f"{program.stem}_console.exe")
    return console if console.is_file() else program


def _installed(release: Release, host: Host, environ: Mapping[str, str]) -> Iterator[Path]:
    """The places to look when nobody said where Godot is, in order."""
    for name in PATH_NAMES:
        found: str | None = shutil.which(name, path=environ.get("PATH"))
        if found is not None:
            yield Path(found)
    yield toolchain_root(environ, host) / release.tag / editor_file(release, host).program
    if host.system == "macos":
        yield MAC_APPLICATIONS / MAC_PROGRAM
        yield Path(environ.get("HOME") or Path.home()) / "Applications" / MAC_PROGRAM


def _named(text: str, release: Release, origin: str, environ: Mapping[str, str]) -> Path:
    """A Godot somebody chose. It is used or refused, never passed over for another."""
    found: str | None = shutil.which(text, path=environ.get("PATH"))
    if found is None:
        raise ToolchainError(f"{origin} is {text}, which is not a program")
    program: Path = _console_program(Path(found).resolve())
    version: str = godot_version(program)
    if not release.matches(version):
        raise ToolchainError(f"{origin} is {text}, which says {version or 'nothing'} and not {release.dotted}")
    return program


def find_godot(release: Release, explicit: str | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """The program of that release: ``explicit``, else ``$GODOT``, else one on ``PATH``, installed here, or a Mac's own.

    Each one is asked for its version. A link is followed, because Godot looks for its data beside the real program.
    """
    env: Mapping[str, str] = os.environ if environ is None else environ
    if explicit is not None:
        return _named(explicit, release, "--godot", env)
    if env.get(GODOT_VARIABLE):
        return _named(env[GODOT_VARIABLE], release, f"${GODOT_VARIABLE}", env)
    others: list[str] = []
    asked: set[Path] = set()
    for candidate in _installed(release, this_host(), env):
        if not candidate.is_file():
            continue
        program: Path = _console_program(candidate.resolve())
        # `godot` and `Godot` are one file on many disks, and often a link to the Mac's app. Each is asked once.
        if program in asked:
            continue
        asked.add(program)
        version: str = godot_version(program)
        if release.matches(version):
            return program
        others.append(f"{candidate} says {version or 'nothing'}")
    seen: str = f" ({'; '.join(others)})" if others else ""
    raise NotFoundError(f"no Godot {release.dotted} here{seen}. `godot-toolchain install --version {release.tag}` gets it")
