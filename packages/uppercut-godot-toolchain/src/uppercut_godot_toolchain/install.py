"""Putting a release's editor and export templates on this computer."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

from .download import ReleaseSource, fetch_verified
from .errors import ToolchainError
from .folders import godot_folders, toolchain_root
from .releases import EditorFile, Host, Release, editor_file, this_host

PLATFORMS: Final[tuple[str, ...]] = ("android", "ios", "linux", "macos", "web", "windows")
ALL_PLATFORMS: Final[str] = "all"
ARCHIVE_FOLDER: Final[str] = "templates/"
VERSION_FILE: Final[str] = "version.txt"
# Any preset may need these two: the version Godot compares, and the data for line breaking in Thai, Burmese and others.
SHARED_TEMPLATES: Final[tuple[str, ...]] = (VERSION_FILE, "icudt_godot.dat")
RECORD_FILE: Final[str] = ".godot-toolchain.json"
EXECUTABLE_BITS: Final[int] = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH


def _checked_names(archive: zipfile.ZipFile) -> list[str]:
    """The files in an archive. One that would land outside the folder it is unpacked to is refused."""
    names: list[str] = [name for name in archive.namelist() if not name.endswith("/")]
    for name in names:
        path: PurePosixPath = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
            raise ToolchainError(f"the archive holds an entry with an unsafe path: {name!r}")
    return names


def _unpack_editor(archive_path: Path, folder: Path, program: str, host: Host) -> None:
    with zipfile.ZipFile(archive_path) as archive:
        names: list[str] = _checked_names(archive)
        if program not in names:
            raise ToolchainError(f"{archive_path.name} holds no {program}")
        if host.system != "macos" or shutil.which("ditto") is None:
            archive.extractall(folder)
    if host.system == "macos" and shutil.which("ditto") is not None:
        # ditto keeps the code signature's extended attributes, which zipfile drops.
        unpacked: subprocess.CompletedProcess[str] = subprocess.run(
            ["ditto", "-x", "-k", str(archive_path), str(folder)], capture_output=True, text=True, errors="replace", check=False
        )
        if unpacked.returncode != 0:
            raise ToolchainError(f"ditto could not unpack {archive_path.name}: {unpacked.stderr.strip()}")
        app: Path = folder / PurePosixPath(program).parts[0]
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(app)], check=False, capture_output=True)
    binary: Path = folder / program
    binary.chmod(binary.stat().st_mode | EXECUTABLE_BITS)


def install_editor(
    release: Release,
    root: Path | None = None,
    *,
    host: Host | None = None,
    source: ReleaseSource | None = None,
) -> Path:
    """Installs the editor and returns its program. A second call finds it there and downloads nothing.

    The release's folder appears only once everything is in it, so an interrupted install never passes for one.
    """
    computer: Host = host or this_host()
    wanted: EditorFile = editor_file(release, computer)
    parent: Path = (root or toolchain_root()).absolute()
    folder: Path = parent / release.tag
    program: Path = folder / wanted.program
    if program.is_file():
        return program
    if folder.exists():
        raise ToolchainError(f"{folder} is there but holds no {wanted.program}. Remove it and install again")
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".installing-", dir=parent) as scratch:
        work: Path = Path(scratch)
        archive: Path = fetch_verified(release, wanted.archive, source or ReleaseSource(), work)
        unpacked: Path = work / "unpacked"
        _unpack_editor(archive, unpacked, wanted.program, computer)
        try:
            unpacked.rename(folder)
        except OSError:
            # Another install of the same release finished first. Its result is this one's.
            if not program.is_file():
                raise
    return program


def _platform_and_machine(request: str) -> tuple[str, str]:
    name, _, machine = request.partition("/")
    if name not in PLATFORMS:
        raise ToolchainError(f"no export templates for {request!r}. Choose from {', '.join(PLATFORMS)} or {ALL_PLATFORMS}")
    return name, machine


def _is_for_machine(name: str, machine: str) -> bool:
    """Whether a whole part of the file's name is ``machine``, so that ``arm`` does not stand for ``arm64`` too."""
    return not machine or re.search(rf"(?<![a-z0-9]){re.escape(machine)}(?![a-z0-9]|_[0-9])", name) is not None


def select_templates(names: Sequence[str], requests: Sequence[str]) -> list[str]:
    """The template files that ``requests`` name: ``linux``, ``linux/arm64``, ``all`` and so on."""
    chosen: set[str] = {name for name in SHARED_TEMPLATES if name in names}
    for request in requests:
        if request == ALL_PLATFORMS:
            chosen.update(names)
            continue
        wanted, machine = _platform_and_machine(request)
        found: list[str] = [name for name in names if name.startswith((f"{wanted}_", f"{wanted}.")) and _is_for_machine(name, machine)]
        if not found:
            raise ToolchainError(f"this release has no export templates for {request!r}")
        chosen.update(found)
    return sorted(chosen)


@dataclass(frozen=True)
class _Installed:
    """What earlier installs put in a template folder, and whether every one of those files is still there whole."""

    requests: tuple[str, ...] = ()
    whole: bool = False


def _installed(folder: Path) -> _Installed:
    record: Path = folder / RECORD_FILE
    if not record.is_file():
        return _Installed()
    try:
        content: object = json.loads(record.read_text(encoding="utf-8"))
    except ValueError:  # Cut short or edited. The templates are fetched again, and the record with them.
        return _Installed()
    files: object = content.get("files") if isinstance(content, dict) else None
    requests: object = content.get("requests") if isinstance(content, dict) else None
    if not isinstance(files, dict) or not isinstance(requests, list):
        return _Installed()
    whole: bool = all((folder / str(name)).is_file() and (folder / str(name)).stat().st_size == size for name, size in files.items())
    return _Installed(tuple(str(request) for request in requests), whole)


def install_templates(
    release: Release,
    platforms: Sequence[str],
    folder: Path | None = None,
    *,
    source: ReleaseSource | None = None,
) -> Path:
    """Installs the export templates for ``platforms`` where Godot looks for them, and returns that folder.

    The download is one archive of more than a gigabyte whatever is asked for. Only the files asked for are unpacked.
    """
    for request in platforms:
        if request != ALL_PLATFORMS:
            _platform_and_machine(request)
    target: Path = (folder or godot_folders().templates) / release.dotted
    present: _Installed = _installed(target)
    if present.whole and (ALL_PLATFORMS in present.requests or set(platforms) <= set(present.requests)):
        return target
    requests: list[str] = sorted({*present.requests, *platforms})
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".installing-", dir=target) as scratch:
        work: Path = Path(scratch)
        archive_path: Path = fetch_verified(release, release.templates_archive, source or ReleaseSource(), work)
        sizes: dict[str, int] = {}
        with zipfile.ZipFile(archive_path) as archive:
            names: list[str] = [name.removeprefix(ARCHIVE_FOLDER) for name in _checked_names(archive)]
            chosen: list[str] = select_templates(names, requests)
            for name in chosen:
                partial: Path = work / "partial"
                with archive.open(ARCHIVE_FOLDER + name) as packed, partial.open("wb") as stream:
                    shutil.copyfileobj(packed, stream)
                partial.chmod(archive.getinfo(ARCHIVE_FOLDER + name).external_attr >> 16 & 0o777 or 0o644)
                sizes[name] = partial.stat().st_size
                os.replace(partial, target / name)
        record: Path = work / RECORD_FILE
        record.write_text(json.dumps({"requests": requests, "files": sizes}, indent=2) + "\n", encoding="utf-8")
        os.replace(record, target / RECORD_FILE)
    return target


def link_program(program: Path, link: Path) -> None:
    """Points ``link`` at ``program``. Only a link is ever replaced, never a file."""
    if link.exists() and not link.is_symlink():
        raise ToolchainError(f"{link} is there and is not a link, so it stays as it is")
    target: Path = program.resolve()
    if link.is_symlink() and link.resolve() == target:
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path = link.with_name(f".{link.name}.{os.getpid()}")
    temporary.symlink_to(target)
    os.replace(temporary, link)
