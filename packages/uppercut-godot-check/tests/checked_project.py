"""Small projects with something wrong in them."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from uppercut_godot_toolchain import godot_version

from uppercut_godot_check import CheckReport, WarningLevel, check_project
from uppercut_godot_check.cli import main


def png() -> bytes:
    """One white pixel."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\0\xff\xff\xff"))
        + chunk(b"IEND", b"")
    )


@dataclass(frozen=True)
class Project:
    folder: Path
    godot: Path

    def write(self, name: str, content: str | bytes) -> Path:
        path: Path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return path

    def configure(self, section: str, line: str) -> None:
        with (self.folder / "project.godot").open("a", encoding="utf-8") as stream:
            stream.write(f"\n[{section}]\n\n{line}\n")

    def check(self, warnings: WarningLevel = "typed") -> CheckReport:
        return check_project(self.godot, self.folder, warnings=warnings)

    def found(self, warnings: WarningLevel = "typed") -> list[str]:
        return [str(finding) for finding in self.check(warnings).findings]

    def command(self, *options: str) -> int:
        version: str = ".".join(godot_version(self.godot).split(".")[:-2])
        return main([str(self.folder), "--version", version, "--godot", str(self.godot), *options])
