"""Godot's release names: which file a computer needs, and what it is called once unpacked."""

from __future__ import annotations

import platform
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, TypeAlias

from .errors import ToolchainError

System: TypeAlias = Literal["linux", "macos", "windows"]

DEFAULT_VERSION: Final[str] = "4.7.2"
RELEASES_URL: Final[str] = "https://github.com/godotengine/godot/releases/download"
SUMS_FILE: Final[str] = "SHA512-SUMS.txt"
SYSTEMS: Final[Mapping[str, System]] = MappingProxyType({"linux": "linux", "darwin": "macos", "win32": "windows"})
MACHINES: Final[Mapping[str, str]] = MappingProxyType({"x86_64": "x86_64", "amd64": "x86_64", "arm64": "arm64", "aarch64": "arm64"})
VERSION_PATTERN: Final[re.Pattern[str]] = re.compile(r"(\d+\.\d+(?:\.\d+)?)(?:[-.](stable|(?:dev|alpha|beta|rc)\d+))?")

# SHA-512 of the release files, read from the release on the day the version was pinned here. A version that is not in
# this table is checked against the list its own release publishes.
PINS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "Godot_v4.7.2-stable_export_templates.tpz": "ca4d71c4d7b81dfc15d1a98baa07534aa95b03fdda78a0075b06672e1648d2e5"
        "f40980c9adc28d23e1b92e732ee7bf3461997aa804af74ec2fcd7a93ccb84079",
        "Godot_v4.7.2-stable_linux.arm64.zip": "dd59918da086bd49bde2f5450b5e567ff8650cbde9abbd7b8f4ca1197ff8c609"
        "baa38834666d032deafb47099078d7822279e2a0e06e5665745468f26533e7e2",
        "Godot_v4.7.2-stable_linux.x86_64.zip": "9aa00f7a605200940bce3027a567b782f49bd8e940dd06ae9e987bd65aee1b14"
        "67edd56ed84fcdcbdd44354bf613bdbb4e5d2913e925850368e150c59ed54c65",
        "Godot_v4.7.2-stable_macos.universal.zip": "38aa16e5bba2083941fc5b3e54be0089bd4cc35e32415f5b9fd9a8a6a7b98182"
        "55d44532ea8ef94b5aef56c4b407c2d634fa4f657e4ebe681ebbf59b7bac69ca",
        "Godot_v4.7.2-stable_win64.exe.zip": "83decd58fdf67b9d657958a1ae6bf1929c20785315a81effe245874cdc57acb7"
        "09bf868e00778a96984338c1b29dafdb453c6847747694621c6ecf5da2259993",
        "Godot_v4.7.2-stable_windows_arm64.exe.zip": "683f8dd9fb087db79dfbbc52d5b2209df98218a4fef0d10d8478ec2230ae8db6"
        "032a36929677479b9f9c5a6aa0c51ee359d7e57eb5abbcb6cef4998526dec5a6",
    }
)


@dataclass(frozen=True)
class Host:
    """The computer Godot has to run on."""

    system: System
    machine: str


@dataclass(frozen=True)
class Release:
    """One Godot release, such as 4.7.2-stable."""

    number: str
    status: str

    @property
    def tag(self) -> str:
        """The release's tag, which its file names carry too."""
        return f"{self.number}-{self.status}"

    @property
    def dotted(self) -> str:
        """How ``godot --version`` starts, and the name of the export template folder."""
        return f"{self.number}.{self.status}"

    @property
    def series(self) -> str:
        """Major and minor version, which is what Godot names its editor settings file after."""
        return ".".join(self.number.split(".")[:2])

    @property
    def templates_archive(self) -> str:
        return f"Godot_v{self.tag}_export_templates.tpz"

    def matches(self, version_text: str) -> bool:
        """Whether ``godot --version`` printed this release. 4.7 is not 4.7.2, and 4.7.2 is not 4.7.20."""
        return version_text == self.dotted or version_text.startswith(f"{self.dotted}.")


@dataclass(frozen=True)
class EditorFile:
    """The editor's archive for one kind of computer, and the program inside it."""

    archive: str
    program: str


def parse_release(text: str) -> Release:
    """``4.7.2``, ``4.7.2-stable`` and ``4.7.2.stable`` are the same release. So is ``4.8-beta1`` one."""
    match: re.Match[str] | None = VERSION_PATTERN.fullmatch(text.strip().removeprefix("v"))
    if match is None:
        raise ToolchainError(f"{text!r} is not a Godot version such as 4.7.2 or 4.8-beta1")
    return Release(match.group(1), match.group(2) or "stable")


def this_host() -> Host:
    system: System | None = SYSTEMS.get(sys.platform)
    machine: str | None = MACHINES.get(platform.machine().lower())
    if system is None or machine is None:
        raise ToolchainError(f"Godot has no editor download for {sys.platform} on {platform.machine()}")
    return Host(system, machine)


def editor_file(release: Release, host: Host) -> EditorFile:
    """On Windows the program is the console one, since the other prints nothing in a terminal."""
    stem: str = f"Godot_v{release.tag}"
    match host.system:
        case "macos":
            return EditorFile(f"{stem}_macos.universal.zip", "Godot.app/Contents/MacOS/Godot")
        case "linux":
            return EditorFile(f"{stem}_linux.{host.machine}.zip", f"{stem}_linux.{host.machine}")
        case "windows":
            name: str = f"{stem}_windows_arm64" if host.machine == "arm64" else f"{stem}_win64"
            return EditorFile(f"{name}.exe.zip", f"{name}_console.exe")
