"""Count from a census, a table of every function in the original program, and the list of those a build proved."""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .counts import Count, Part, Progress, ProgressError
from .json_input import as_list, as_object, as_text, read_json, read_text

SHOWN_NAMES: Final[int] = 5
_ADDRESS: Final[re.Pattern[str]] = re.compile(r"0[xX][0-9a-fA-F]+")


@dataclass(frozen=True)
class CensusColumns:
    """The names of the census columns."""

    function: str = "name"
    """What identifies a function: its name, or its address."""
    size: str = "size"
    file: str | None = None
    group: str | None = None


@dataclass(frozen=True)
class Function:
    id: str
    size: int
    file: str
    group: str


def function_id(text: str) -> str:
    """The same address written two ways (``0x00100008``, ``0x100008``) is one function. A name stays as it is."""
    stripped: str = text.strip()
    return hex(int(stripped, 16)) if _ADDRESS.fullmatch(stripped) else stripped


def _rows(path: Path, columns: Sequence[str]) -> Iterator[tuple[int, dict[str, str]]]:
    """The lines of a CSV file with the wanted columns. Only a line where every cell is empty is left out."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as stream:
            # Without strict, a quote that is never closed makes the rest of the file one cell.
            reader: csv.DictReader[str] = csv.DictReader(stream, strict=True)
            missing: list[str] = [column for column in columns if column not in (reader.fieldnames or ())]
            if missing:
                raise ProgressError(f"{path} has no column {', '.join(missing)}")
            for row in reader:
                if any(isinstance(cell, list) or (cell and cell.strip()) for cell in row.values()):
                    yield reader.line_num, {column: (row[column] or "").strip() for column in columns}
    except (UnicodeDecodeError, csv.Error) as error:
        raise ProgressError(f"{path} is not a CSV file in UTF-8: {error}") from error


def _matched_rows(path: Path, column: str) -> Iterator[str]:
    for line, row in _rows(path, [column]):
        if not row[column]:
            raise ProgressError(f"{path}:{line}: a matched function without a {column}")
        yield row[column]


def read_census(path: Path, columns: CensusColumns) -> tuple[Function, ...]:
    """Every function of the original. Refuses a function that is listed twice or has no size."""
    wanted: list[str] = [columns.function, columns.size]
    wanted += [column for column in (columns.file, columns.group) if column]
    functions: dict[str, Function] = {}
    for line, row in _rows(path, wanted):
        identifier: str = function_id(row[columns.function])
        try:
            size: int = int(row[columns.size], 0)
        except ValueError:
            raise ProgressError(f"{path}:{line}: {row[columns.size]!r} is not a size") from None
        if not identifier or size <= 0:
            raise ProgressError(f"{path}:{line}: a function needs a name and a size above zero")
        if identifier in functions:
            raise ProgressError(f"{path}:{line}: {identifier} is listed twice")
        functions[identifier] = Function(
            identifier,
            size,
            row[columns.file] if columns.file else "",
            row[columns.group] if columns.group else "",
        )
    if not functions:
        raise ProgressError(f"{path} lists no functions")
    return tuple(functions.values())


def read_matched(
    path: Path, *, column: str = "name", field: str | None = None, requires: Sequence[str] = ()
) -> frozenset[str]:
    """The functions a build proved, from a ``.csv`` (``column``), a ``.txt`` (one a line) or a ``.json`` file.

    A JSON file is a list, or an object with the list in ``field``. Each name in ``requires`` must be ``true`` in that
    object, so the list of a build that failed its own check does not count. Any other file is refused: source code
    says what was written, not what matches.
    """
    found: Iterable[str]
    suffix: str = path.suffix.lower()
    if requires and suffix != ".json":
        raise ProgressError(f"{path} is not JSON, so it cannot say whether {', '.join(requires)} is true")
    if suffix == ".csv":
        found = _matched_rows(path, column)
    elif suffix == ".txt":
        lines: list[str] = [line.strip() for line in read_text(path).splitlines()]
        found = [line for line in lines if line and not line.startswith("#")]
    elif suffix == ".json":
        document: object = read_json(path)
        for name in requires:
            if as_object(document, str(path)).get(name) is not True:
                raise ProgressError(f"{path}: {name} is not true, so this build proves nothing")
        items: object = as_object(document, str(path)).get(field) if field else document
        what: str = f"{path}: {field}" if field else str(path)
        found = [as_text(item, f"an entry of {what}") for item in as_list(items, what)]
    else:
        raise ProgressError(f"{path} is not a list of matched functions; it must be a .csv, .txt or .json file")
    return frozenset(function_id(text) for text in found)


def _part(functions: Sequence[Function], matched: frozenset[str]) -> Part:
    done: list[Function] = [function for function in functions if function.id in matched]
    files: set[str] = {function.file for function in functions if function.file}
    open_files: set[str] = {function.file for function in functions if function.id not in matched}
    return Part(
        functions=Count(len(done), len(functions)),
        code_bytes=Count(sum(function.size for function in done), sum(function.size for function in functions)),
        files=Count(len(files - open_files), len(files)),
    )


def count_census(functions: Sequence[Function], matched: frozenset[str]) -> Progress:
    """Count each proved function once, with the size the census gives it.

    A proved function that is not in the census is refused: the list or the census is wrong, and either way the count
    would be too.
    """
    unknown: list[str] = sorted(matched - {function.id for function in functions})
    if unknown:
        more: str = f" and {len(unknown) - SHOWN_NAMES} more" if len(unknown) > SHOWN_NAMES else ""
        raise ProgressError(f"not in the census: {', '.join(unknown[:SHOWN_NAMES])}{more}")
    names: list[str] = sorted({function.group for function in functions if function.group})
    groups: dict[str, Part] = {
        name: _part([function for function in functions if function.group == name], matched) for name in names
    }
    return Progress(_part(functions, matched), groups)
