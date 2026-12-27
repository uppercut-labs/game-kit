"""What a project's files say without the engine: UID files, import files, and paths written in scripts."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .findings import Finding

IGNORE_FILE: Final[str] = ".gdignore"
UID_SUFFIX: Final[str] = ".uid"
IMPORT_SUFFIX: Final[str] = ".import"
# Files whose UID Godot keeps in a .uid file beside them, because they have no place for it inside.
UID_FILE_OWNERS: Final[frozenset[str]] = frozenset({".gd", ".gdshader", ".gdshaderinc", ".cs", ".gdextension"})
RESOURCE_SUFFIXES: Final[frozenset[str]] = frozenset({".tscn", ".tres"})
SOURCE_SUFFIXES: Final[frozenset[str]] = frozenset({".gd", ".gdshader", ".gdshaderinc"})
PROJECT_FILES: Final[tuple[str, ...]] = ("project.godot", "export_presets.cfg")
UID_LINE: Final[re.Pattern[str]] = re.compile(r"^uid://[a-z0-9]+\s*$")
IMPORT_UID: Final[re.Pattern[str]] = re.compile(r'^uid="(uid://[a-z0-9]+)"', re.MULTILINE)
RESOURCE_UID: Final[re.Pattern[str]] = re.compile(r'\A\s*\[gd_(?:scene|resource)[^\]\n]*\buid="(uid://[a-z0-9]+)"')
IMPORT_FAILED: Final[re.Pattern[str]] = re.compile(r"^valid=false\s*$", re.MULTILINE)
# A whole string that is a path to a file. One with a placeholder, or that another string is added to, is not known here.
STRING: Final[re.Pattern[str]] = re.compile(r"""(["'])(?P<text>(?:\\.|(?!\1).)*)\1(?P<after>\s*[+%]|\s*\.\s*(?:path_join|format|to_lower)\b)?""")
WHOLE_PATH: Final[re.Pattern[str]] = re.compile(r"\*?(?P<path>res://[^%{}*?<>|]+\.[A-Za-z0-9_]+)")
ASKED_PATH: Final[re.Pattern[str]] = re.compile(r"""exists\(\s*["'](res://[^"']+)["']""")
WHOLE_UID: Final[re.Pattern[str]] = re.compile(r"\*?(?P<uid>uid://[a-z0-9]+)")
HEADER_BYTES: Final[int] = 4096


@dataclass(frozen=True)
class ProjectFiles:
    """Every file Godot sees in a project, by its path below ``res://``."""

    root: Path
    paths: frozenset[str]

    def text(self, path: str) -> str:
        return (self.root / path).read_text(encoding="utf-8", errors="replace")


def list_files(root: Path) -> ProjectFiles:
    """Leaves out what Godot leaves out: hidden folders and those with a ``.gdignore``. So is a link to nowhere."""
    paths: list[str] = []
    for folder, directories, names in os.walk(root):
        if IGNORE_FILE in names:
            directories.clear()
            continue
        directories[:] = [name for name in directories if not name.startswith(".")]
        place: Path = Path(folder).relative_to(root)
        paths += [(place / name).as_posix() for name in names if (root / place / name).is_file()]
    return ProjectFiles(root, frozenset(paths))


def _is_skipped(path: str, skipped: Collection[str]) -> bool:
    return any(path.startswith(f"{folder}/") for folder in skipped)


def _head(files: ProjectFiles, path: str) -> str:
    with (files.root / path).open(encoding="utf-8", errors="replace") as stream:
        return stream.read(HEADER_BYTES)


def known_uids(files: ProjectFiles) -> dict[str, list[str]]:
    """Each UID with the files that claim it."""
    owners: dict[str, list[str]] = defaultdict(list)
    for path in sorted(files.paths):
        uid: str | None = None
        if path.endswith(UID_SUFFIX):
            content: str = files.text(path)
            uid = content.strip() if UID_LINE.match(content) else None
        elif path.endswith(IMPORT_SUFFIX):
            imported: re.Match[str] | None = IMPORT_UID.search(files.text(path))
            uid = imported.group(1) if imported is not None else None
        elif Path(path).suffix in RESOURCE_SUFFIXES:
            header: re.Match[str] | None = RESOURCE_UID.search(_head(files, path))
            uid = header.group(1) if header is not None else None
        if uid is not None:
            owners[uid].append(path.removesuffix(UID_SUFFIX).removesuffix(IMPORT_SUFFIX))
    return dict(owners)


def uid_findings(files: ProjectFiles, skipped: Collection[str]) -> Iterator[Finding]:
    """Side files whose owner is gone, UIDs that two files claim, and scripts whose UID was never committed.

    This has to look before an import, because an import writes the UID files that are missing.
    """
    for path in files.paths:
        if path.endswith(UID_SUFFIX) and path.removesuffix(UID_SUFFIX) not in files.paths:
            yield Finding(path, 0, "orphan-uid-file", "the file it belongs to is gone")
        if path.endswith(IMPORT_SUFFIX) and path.removesuffix(IMPORT_SUFFIX) not in files.paths:
            yield Finding(path, 0, "orphan-import-file", "the file it belongs to is gone")
    for uid, owners in known_uids(files).items():
        for owner in owners[1:]:
            yield Finding(owner, 0, "duplicate-uid", f"{uid} is also {owners[0]}, so a reference by UID can load either")
    keeps_uids: bool = any(path.endswith(UID_SUFFIX) and not _is_skipped(path, skipped) for path in files.paths)
    for path in files.paths:
        if keeps_uids and Path(path).suffix in UID_FILE_OWNERS and not _is_skipped(path, skipped) and path + UID_SUFFIX not in files.paths:
            yield Finding(path, 0, "uncommitted-uid", f"it has no {UID_SUFFIX} file, so every computer makes up another UID for it")


def _code(line: str) -> str:
    """A script line without its comment. A # inside a string is not one."""
    position: int = 0
    while True:
        mark: int = line.find("#", position)
        if mark < 0:
            return line
        string: re.Match[str] | None = next((found for found in STRING.finditer(line) if found.start() < mark < found.end()), None)
        if string is None:
            return line[:mark]
        position = string.end()


def _exists(files: ProjectFiles, path: str) -> bool:
    # Asked of the disk and not of the list, since a path may lead into a hidden or ignored folder on purpose.
    return (files.root / path.removeprefix("res://")).exists()


def path_findings(files: ProjectFiles, skipped: Collection[str]) -> Iterator[Finding]:
    """Paths and UIDs that scripts, shaders and the project's settings name, and that lead nowhere.

    A path that the same script asks about with one of the ``exists`` functions is allowed to be missing.
    """
    uids: dict[str, list[str]] = known_uids(files)
    sources: list[str] = [path for path in files.paths if Path(path).suffix in SOURCE_SUFFIXES and not _is_skipped(path, skipped)]
    for path in [*sources, *(name for name in PROJECT_FILES if name in files.paths)]:
        text: str = files.text(path)
        optional: set[str] = set(ASKED_PATH.findall(text))
        for number, line in enumerate(text.splitlines(), start=1):
            for string in STRING.finditer(_code(line) if path.endswith(".gd") else line):
                if string.group("after"):
                    continue
                named: re.Match[str] | None = WHOLE_PATH.fullmatch(string.group("text"))
                if named is not None and named.group("path") not in optional and not _exists(files, named.group("path")):
                    yield Finding(path, number, "missing-resource", f"{named.group('path')} does not exist")
                by_uid: re.Match[str] | None = WHOLE_UID.fullmatch(string.group("text"))
                if by_uid is not None and by_uid.group("uid") not in uids:
                    yield Finding(path, number, "unknown-uid", f"no file has {by_uid.group('uid')}")


def import_findings(files: ProjectFiles) -> Iterator[Finding]:
    """Assets Godot could not import. It says so once, and is silent on every later import."""
    for path in files.paths:
        if path.endswith(IMPORT_SUFFIX) and IMPORT_FAILED.search(files.text(path)):
            yield Finding(path.removesuffix(IMPORT_SUFFIX), 0, "import", "Godot could not import it")
