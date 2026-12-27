"""A folder's 512-byte entries: the name, kind, size, place and times of a file or folder."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final

ENTRY_BYTES: Final[int] = 512
NAME_CHARACTERS: Final[int] = 31
FOLDER_MODE: Final[int] = 0x8427
FILE_MODE: Final[int] = 0x8497
TOP_PARENT_MODE: Final[int] = 0xA426
EXISTS_BIT: Final[int] = 0x8000
_FOLDER_BIT: Final[int] = 0x0020
_HEAD: Final[struct.Struct] = struct.Struct("<HHI8sII8s")
_TIME: Final[struct.Struct] = struct.Struct("<6BH")
_NAME_AT: Final[int] = 0x40
# A console keeps its cards' times in Japan's, wherever it is.
CARD_TIME: Final[timezone] = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class Entry:
    """A file or folder on the card. `size` is bytes for a file, and for a folder the entries it holds, its own two included."""

    name: str
    is_folder: bool
    size: int
    modified: datetime | None


@dataclass(frozen=True)
class RawEntry:
    """An entry as the card stores it. `parent_index` is filled in only for a folder's own `.` entry."""

    name: str
    mode: int
    size: int
    cluster: int
    created: bytes
    modified: bytes
    parent_index: int = 0

    def exists(self) -> bool:
        return bool(self.mode & EXISTS_BIT)

    def is_folder(self) -> bool:
        return bool(self.mode & _FOLDER_BIT)

    def summary(self) -> Entry:
        return Entry(self.name, self.is_folder(), self.size, read_time(self.modified))


def time_bytes(when: datetime) -> bytes:
    """A moment as the card stores it."""
    if when.tzinfo is None:
        raise ValueError("the time needs a time zone")
    local: datetime = when.astimezone(CARD_TIME)
    return _TIME.pack(0, local.second, local.minute, local.hour, local.day, local.month, local.year)


def read_time(data: bytes) -> datetime | None:
    """The moment in an entry, or None where a program wrote something that is not a date."""
    _, second, minute, hour, day, month, year = _TIME.unpack(data)
    try:
        return datetime(year, month, day, hour, minute, second, tzinfo=CARD_TIME)
    except ValueError:
        return None


def check_name(name: str) -> None:
    good: bool = name.isascii() and name.isprintable() and not set(name) & set("/?*") and name not in (".", "..")
    if not name or len(name) > NAME_CHARACTERS or not good:
        raise ValueError(f"{name!r} is not a name a card can hold: 1 to {NAME_CHARACTERS} plain characters")


def read_entry(page: bytes) -> RawEntry:
    mode, _, size, created, cluster, parent_index, modified = _HEAD.unpack_from(page)
    name: str = page[_NAME_AT : _NAME_AT + NAME_CHARACTERS + 1].split(b"\0", 1)[0].decode("latin-1")
    return RawEntry(name, mode, size, cluster, created, modified, parent_index)


def write_entry(entry: RawEntry, *, over: bytes = bytes(ENTRY_BYTES)) -> bytes:
    """The entry's page. What `over` holds that this package has no name for, such as a file's attributes, stays."""
    page: bytearray = bytearray(over)
    _HEAD.pack_into(
        page, 0, entry.mode, 0, entry.size, entry.created, entry.cluster, entry.parent_index, entry.modified
    )
    page[_NAME_AT : _NAME_AT + NAME_CHARACTERS + 1] = entry.name.encode("latin-1").ljust(NAME_CHARACTERS + 1, b"\0")
    return bytes(page)
