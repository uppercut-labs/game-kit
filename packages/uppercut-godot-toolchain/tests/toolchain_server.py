"""A release server on this computer, and programs that only answer as Godot would."""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import dataclass, field
from typing import Final

from uppercut_godot_toolchain import ReleaseSource

FAKE_VERSION: Final[str] = "4.7.2.stable.official.0123456"


def archive_of(files: dict[str, bytes]) -> bytes:
    stream: io.BytesIO = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return stream.getvalue()


def fake_program(version: str = FAKE_VERSION) -> bytes:
    return f"#!/bin/sh\necho '{version}'\n".encode()


@dataclass
class ReleaseServer:
    """Serves ``files`` by name, and answers the statuses in ``trouble`` first."""

    port: int = 0
    files: dict[str, bytes] = field(default_factory=dict)
    trouble: dict[str, list[int]] = field(default_factory=dict)
    cut_short: set[str] = field(default_factory=set)
    asked: list[str] = field(default_factory=list)

    def add(self, name: str, content: bytes, *, listed_as: bytes | None = None) -> None:
        """Offers a file and adds it to the release's list of hashes, or the hash of other content."""
        self.files[name] = content
        line: str = f"{hashlib.sha512(listed_as or content).hexdigest()}  {name}\n"
        self.files["SHA512-SUMS.txt"] = self.files.get("SHA512-SUMS.txt", b"") + line.encode()

    @property
    def source(self) -> ReleaseSource:
        return ReleaseSource(f"http://127.0.0.1:{self.port}", {}, retry_seconds=0.01)
