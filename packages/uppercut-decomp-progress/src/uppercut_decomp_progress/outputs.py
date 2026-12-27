"""The files and tables made from the counts."""

from __future__ import annotations

import json
import os
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from .counts import Count, Part, Progress, ProgressError

BADGE_COLORS: Final[tuple[tuple[int, str], ...]] = ((95, "brightgreen"), (80, "green"), (60, "yellow"), (0, "red"))
"""The lowest percentage for each color."""


def _count_json(count: Count) -> dict[str, int]:
    return {"matched": count.matched, "total": count.total}


def _part_json(part: Part) -> dict[str, dict[str, int]]:
    return {
        "functions": _count_json(part.functions),
        "bytes": _count_json(part.code_bytes),
        "files": _count_json(part.files),
    }


def progress_json(progress: Progress) -> str:
    """The counts as a file to commit. It holds no percentage and no date, so it changes only when a count does."""
    document: dict[str, object] = {
        "all": _part_json(progress.all),
        "groups": {name: _part_json(part) for name, part in progress.groups.items()},
    }
    return json.dumps(document, indent=2) + "\n"


def badge_json(part: Part, label: str) -> str:
    """A badge for shields.io to draw, with the share of code bytes that match."""
    count: Count = part.code_bytes
    if count.total == 0:
        raise ProgressError("there is no code to make a badge of")
    color: str = next(color for lowest, color in BADGE_COLORS if 100 * count.matched >= lowest * count.total)
    badge: dict[str, object] = {"schemaVersion": 1, "label": label, "message": count.percent, "color": color}
    return json.dumps(badge, indent=2) + "\n"


def _named_parts(progress: Progress) -> list[tuple[str, Part]]:
    return [("all", progress.all), *progress.groups.items()]


def summary_text(progress: Progress) -> str:
    return "".join(
        f"{name}: functions {part.functions}, bytes {part.code_bytes}, files {part.files}\n"
        for name, part in _named_parts(progress)
    )


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def summary_markdown(progress: Progress) -> str:
    rows: list[str] = ["| Part | Functions | Code bytes | Files |", "| --- | ---: | ---: | ---: |"]
    rows += [
        f"| {_cell(name)} | {part.functions} | {part.code_bytes} | {part.files} |"
        for name, part in _named_parts(progress)
    ]
    return "\n".join(rows) + "\n"


def stale_files(files: Mapping[Path, str]) -> list[Path]:
    """The files that are missing or do not hold this text. Line ends do not count, so a Windows checkout passes."""
    return [
        path
        for path, text in files.items()
        if not path.is_file() or path.read_bytes().replace(b"\r\n", b"\n") != text.encode("utf-8")
    ]


def write_files(files: Mapping[Path, str]) -> None:
    """Write each file whole or not at all."""
    for path, text in files.items():
        temporary: Path = path.with_name(f".{path.name}.{secrets.token_hex(4)}.part")
        try:
            temporary.write_bytes(text.encode("utf-8"))
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
