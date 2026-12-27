"""Where Godot keeps its data on each system, and how to give one run a folder of its own."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .errors import ToolchainError
from .releases import Host, Release, System, this_host

ROOT_VARIABLE: Final[str] = "GODOT_TOOLCHAIN_DIR"
TEMPLATES_FOLDER: Final[str] = "export_templates"
# Godot kills the shared adb server when an editor run ends, `--import` included. A run with a folder of its own must not
# reach outside it like that.
EDITOR_SETTINGS: Final[str] = """\
[gd_resource type="EditorSettings" format=3]

[resource]
export/android/shutdown_adb_on_exit = false
"""


@dataclass(frozen=True)
class GodotFolders:
    """The folders Godot uses with one set of environment variables."""

    data: Path
    config: Path

    @property
    def templates(self) -> Path:
        return self.data / TEMPLATES_FOLDER


def _home(environ: Mapping[str, str]) -> Path:
    return Path(environ["HOME"]) if environ.get("HOME") else Path.home()


def _windows_folder(environ: Mapping[str, str], variable: str) -> Path:
    value: str | None = environ.get(variable)
    if not value:
        raise ToolchainError(f"{variable} is not set")
    return Path(value)


def godot_folders(environ: Mapping[str, str] | None = None, host: Host | None = None) -> GodotFolders:
    """Where Godot reads its settings and export templates and keeps ``app_userdata``."""
    env: Mapping[str, str] = os.environ if environ is None else environ
    system: System = (host or this_host()).system
    match system:
        case "linux":
            home: Path = _home(env)
            return GodotFolders(
                Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "godot",
                Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "godot",
            )
        case "macos":
            shared: Path = _home(env) / "Library" / "Application Support" / "Godot"
            return GodotFolders(shared, shared)
        case "windows":
            roaming: Path = _windows_folder(env, "APPDATA") / "Godot"
            return GodotFolders(roaming, roaming)


def toolchain_root(environ: Mapping[str, str] | None = None, host: Host | None = None) -> Path:
    """Where this package installs editors, one folder for each release. ``$GODOT_TOOLCHAIN_DIR`` moves it."""
    env: Mapping[str, str] = os.environ if environ is None else environ
    if env.get(ROOT_VARIABLE):
        return Path(env[ROOT_VARIABLE])
    system: System = (host or this_host()).system
    match system:
        case "linux":
            return Path(env.get("XDG_DATA_HOME") or _home(env) / ".local" / "share") / "godot-toolchain"
        case "macos":
            return _home(env) / "Library" / "Application Support" / "godot-toolchain"
        case "windows":
            return _windows_folder(env, "LOCALAPPDATA") / "godot-toolchain"


def user_folder_environment(folder: Path, host: Host | None = None) -> dict[str, str]:
    """The variables that move everything Godot writes for a user, ``user://`` included, into ``folder``.

    macOS has no variable of its own for this, so there the run gets another ``HOME``.
    """
    place: Path = folder.absolute()
    system: System = (host or this_host()).system
    match system:
        case "linux":
            return {
                "XDG_DATA_HOME": str(place / "data"),
                "XDG_CONFIG_HOME": str(place / "config"),
                "XDG_CACHE_HOME": str(place / "cache"),
            }
        case "macos":
            return {"HOME": str(place)}
        case "windows":
            return {"APPDATA": str(place / "roaming"), "LOCALAPPDATA": str(place / "local")}


def prepare_user_folder(folder: Path, release: Release, host: Host | None = None, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Makes ``folder`` ready for a run and returns the variables that point Godot at it.

    The export templates installed for this user stay in reach through a link, so an export works too. Windows makes such
    a link only for some users. Without it, everything but an export still works.
    """
    computer: Host = host or this_host()
    variables: dict[str, str] = user_folder_environment(folder, computer)
    own: GodotFolders = godot_folders({**(os.environ if environ is None else environ), **variables}, computer)
    shared: GodotFolders = godot_folders(environ, computer)
    own.data.mkdir(parents=True, exist_ok=True)
    own.config.mkdir(parents=True, exist_ok=True)
    settings: Path = own.config / f"editor_settings-{release.series}.tres"
    if not settings.exists():
        settings.write_text(EDITOR_SETTINGS, encoding="utf-8")
    if shared.templates.is_dir() and not own.templates.exists() and own.templates != shared.templates:
        try:
            own.templates.symlink_to(shared.templates.resolve(), target_is_directory=True)
        except OSError:
            if computer.system != "windows":
                raise
    return variables
