"""A memory card image in memory: its folders and files, and the work of changing them."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Final

from .entry import (
    ENTRY_BYTES,
    EXISTS_BIT,
    FILE_MODE,
    FOLDER_MODE,
    TOP_PARENT_MODE,
    Entry,
    RawEntry,
    check_name,
    read_entry,
    time_bytes,
    write_entry,
)
from .flash import CARD_BYTES, CHAIN_END, CLUSTER_BYTES, IN_USE, CardError, CardFull, Flash, formatted_image

_ENTRIES_PER_CLUSTER: Final[int] = CLUSTER_BYTES // ENTRY_BYTES
# A folder starts with entries for itself and its parent.
_OWN_ENTRIES: Final[int] = 2


def unformatted_card() -> bytes:
    """An 8 MB card as it leaves the factory: erased, with nothing on it."""
    return b"\xff" * CARD_BYTES


def kib_needed(files: Mapping[str, bytes]) -> int:
    """How much of a card a new folder with these files takes, in KB, its entry in the top folder included."""
    folder: int = _clusters_for((_OWN_ENTRIES + len(files)) * ENTRY_BYTES)
    return 1 + folder + sum(_clusters_for(len(data)) for data in files.values())


def _clusters_for(size: int) -> int:
    return -(-size // CLUSTER_BYTES)


@dataclass(frozen=True)
class CardCheck:
    """
    What a check of a whole card found. `pages_checked` is 0 for an image without check codes. `lost_kib` is space
    marked as used that no file has, which a save that was cut off leaves behind, and which does no harm.
    """

    files: int
    pages_checked: int
    damaged_pages: tuple[int, ...]
    problems: tuple[str, ...]
    lost_kib: int

    def is_good(self) -> bool:
        return not self.damaged_pages and not self.problems


@dataclass(frozen=True)
class _Folder:
    """An open folder: where its entries are, how many, and where its size is written."""

    cluster: int
    count: int
    size_page: int


class MemoryCard:
    """
    A card image. Changes stay in memory until `save`. A change that fails, for want of room or because the card is
    damaged, leaves the card as it was. Paths are like `BESLES-00000KITE/kite.icn`, from the top of the card.
    """

    def __init__(self, image: bytes) -> None:
        self._flash: Final[Flash] = Flash(image)

    @classmethod
    def blank(cls, *, when: datetime | None = None) -> MemoryCard:
        """A new 8 MB card, formatted, with nothing on it."""
        card: MemoryCard = cls(formatted_image())
        stamp: bytes = _stamp(when)
        top: RawEntry = RawEntry(".", FOLDER_MODE, _OWN_ENTRIES, 0, stamp, stamp)
        card._flash.set_data(0, write_entry(top) + write_entry(replace(top, name="..", mode=TOP_PARENT_MODE, size=0)))
        card._flash.seal()
        return card

    @classmethod
    def open(cls, path: Path) -> MemoryCard:
        try:
            return cls(path.read_bytes())
        except CardError as error:
            raise CardError(f"{path}: {error}") from error

    def to_bytes(self) -> bytes:
        return bytes(self._flash.image)

    def save(self, path: Path, *, backup: bool = False) -> None:
        """
        Writes the image. A reader of the file sees the old card or the new one, never part of one. With `backup`, the
        file that was there is copied to the same name with `.bak` after it first. A link stays a link, and the file it
        points at is replaced.
        """
        path = path.resolve()
        if backup and path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        partial: Path = path.with_name(f".{path.name}.{os.getpid()}.partial")
        try:
            with partial.open("xb") as file:
                file.write(self._flash.image)
                file.flush()
                os.fsync(file.fileno())
            if path.exists():
                shutil.copymode(path, partial)
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)

    # Reading

    def entries(self, path: str = "") -> tuple[Entry, ...]:
        """What a folder holds, in the card's order."""
        folder: _Folder = self._open_folder(path)
        return tuple(entry.summary() for _, entry in self._held(folder))

    def read(self, path: str, *, allow_short: bool = False) -> bytes:
        """
        A file's bytes. A power cut while a console saves can leave a file shorter than its entry says, or pages that do
        not match their codes. That raises CardError, or with `allow_short` gives what is on the card.
        """
        _, found = self._find(path)
        if found is None:
            raise FileNotFoundError(f"the card has no {path}")
        if found[1].is_folder():
            raise IsADirectoryError(f"{path} is a folder on the card")
        if not allow_short:
            return self._content(path, found[1])
        with self._flash.tolerating_damage():
            return self._content(path, found[1], allow_short=True)

    def read_folder(self, path: str) -> dict[str, bytes]:
        """Every file in a folder, by name. Folders inside it are left out."""
        folder: _Folder = self._open_folder(path)
        return {
            entry.name: self._content(f"{path}/{entry.name}", entry)
            for _, entry in self._held(folder)
            if not entry.is_folder()
        }

    def free_kib(self) -> int:
        """The free space the console's browser shows. A new 8 MB card has 8,000 KB."""
        return len(self._flash.free_clusters())

    def check(self) -> CardCheck:
        """Checks every page's code, and that each file's clusters are its own and as many as its size needs."""
        pages, damaged = self._flash.damaged_pages()
        owners: dict[int, str] = {}
        problems: list[str] = []
        # The damaged pages are known now. What they still say shows which files they are in.
        with self._flash.tolerating_damage():
            files: int = self._check_folder("", self._top(), owners, problems)
            used: int = sum(1 for cluster in range(self._flash.usable) if self._is_plain_use(cluster))
        lost: int = used - sum(1 for cluster in owners if cluster < self._flash.usable)
        return CardCheck(files, pages, tuple(damaged), tuple(problems), max(0, lost))

    # Changing

    def write(self, path: str, data: bytes, *, when: datetime | None = None) -> None:
        """Writes a file in a folder that is there, new or over an old one."""
        with self._change():
            self._write_file(path, data, _stamp(when))

    def make_folder(self, path: str, *, when: datetime | None = None) -> None:
        with self._change():
            self._make_folder(path, _stamp(when))

    def write_folder(
        self, path: str, files: Mapping[str, bytes], *, replace_old: bool = False, when: datetime | None = None
    ) -> None:
        """Writes a whole save: a folder and its files. With `replace_old`, one of the same name goes first."""
        with self._change():
            _, found = self._find(path)
            if found is not None and replace_old:
                self._remove(path)
            stamp: bytes = _stamp(when)
            self._make_folder(path, stamp)
            for name, data in files.items():
                self._write_file(f"{path}/{name}", data, stamp)

    def remove(self, path: str) -> None:
        """Deletes a file, or a folder and all it holds, and frees the space."""
        with self._change():
            self._remove(path)

    def leave_free(self, kib: int) -> None:
        """Marks free space as used, as other games' saves would, until only this much is left."""
        with self._change():
            free: list[int] = self._flash.free_clusters()
            if not 0 <= kib <= len(free):
                raise CardFull(f"the card has {len(free)} KB free, so {kib} cannot be left")
            for cluster in free[kib:]:
                self._flash.follow_with(cluster, CHAIN_END)

    # The work

    @contextmanager
    def _change(self) -> Iterator[None]:
        before: bytes = bytes(self._flash.image)
        try:
            yield
        except BaseException:
            self._flash.undo(before)
            raise
        self._flash.seal()

    def _top(self) -> _Folder:
        page: int = self._flash.data_page(self._flash.root, 0)
        top: RawEntry = read_entry(self._flash.page(page))
        if not top.exists() or not top.is_folder() or top.size < _OWN_ENTRIES:
            raise CardError("the card's top folder is damaged")
        return _Folder(self._flash.root, top.size, page)

    def _entry_pages(self, folder: _Folder) -> Iterator[int]:
        """The page of each of a folder's entries."""
        chain: Iterator[int] = self._flash.chain(folder.cluster)
        for index in range(0, folder.count, _ENTRIES_PER_CLUSTER):
            cluster: int | None = next(chain, None)
            if cluster is None:
                raise CardError(f"a folder says it has {folder.count} entries and has room for {index}")
            for half in range(min(_ENTRIES_PER_CLUSTER, folder.count - index)):
                yield self._flash.data_page(cluster, half)

    def _held(self, folder: _Folder) -> Iterator[tuple[int, RawEntry]]:
        """The files and folders in a folder, each with the page of its entry."""
        for index, page in enumerate(self._entry_pages(folder)):
            entry: RawEntry = read_entry(self._flash.page(page))
            if index >= _OWN_ENTRIES and entry.exists():
                yield page, entry

    def _find(self, path: str) -> tuple[_Folder, tuple[int, RawEntry] | None]:
        """The folder that a path is in, and the path's entry with its page, or None when it is not there."""
        parts: list[str] = [part for part in path.split("/") if part]
        if not parts:
            raise ValueError("the path names nothing on the card")
        folder: _Folder = self._top()
        for depth, part in enumerate(parts):
            found: tuple[int, RawEntry] | None = next(
                ((page, entry) for page, entry in self._held(folder) if entry.name == part), None
            )
            if depth == len(parts) - 1:
                return folder, found
            if found is None or not found[1].is_folder():
                raise FileNotFoundError(f"the card has no folder {'/'.join(parts[: depth + 1])}")
            folder = _Folder(found[1].cluster, found[1].size, found[0])
        raise AssertionError("a path has a last part")

    def _open_folder(self, path: str) -> _Folder:
        if not path.strip("/"):
            return self._top()
        _, found = self._find(path)
        if found is None:
            raise FileNotFoundError(f"the card has no {path}")
        if not found[1].is_folder():
            raise NotADirectoryError(f"{path} is a file on the card")
        return _Folder(found[1].cluster, found[1].size, found[0])

    def _content(self, path: str, entry: RawEntry, *, allow_short: bool = False) -> bytes:
        data: bytearray = bytearray()
        if entry.size:
            try:
                for cluster in self._flash.chain(entry.cluster):
                    data += self._flash.data(cluster)
                    if len(data) >= entry.size:
                        break
            except CardError as error:
                if not allow_short:
                    raise CardError(f"{path}: {error}") from error
        if len(data) < entry.size and not allow_short:
            raise CardError(f"{path} should be {entry.size} bytes, and {len(data)} are on the card")
        return bytes(data[: entry.size])

    def _store(self, data: bytes, old_first: int | None) -> int:
        """Writes a file's data and returns its first cluster. `old_first` is the chain it may use again or must free."""
        needed: int = _clusters_for(len(data))
        clusters: list[int] = []
        if old_first is not None:
            clusters = list(self._flash.chain(old_first))
            if len(clusters) != needed:
                self._flash.release(old_first)
                clusters = []
        if needed and not clusters:
            clusters = self._flash.take(needed)
        for at, cluster in enumerate(clusters):
            piece: bytes = data[at * CLUSTER_BYTES : (at + 1) * CLUSTER_BYTES]
            self._flash.set_data(cluster, piece.ljust(CLUSTER_BYTES, b"\0"))
        return clusters[0] if clusters else CHAIN_END

    def _write_file(self, path: str, data: bytes, stamp: bytes) -> None:
        folder, found = self._find(path)
        if found is None:
            name: str = path.rstrip("/").rsplit("/", 1)[-1]
            check_name(name)
            first: int = self._store(data, None)
            self._add_entry(folder, RawEntry(name, FILE_MODE, len(data), first, stamp, stamp))
            return
        page, entry = found
        if entry.is_folder():
            raise IsADirectoryError(f"{path} is a folder on the card")
        first = self._store(data, entry.cluster if entry.size else None)
        changed: RawEntry = replace(entry, size=len(data), cluster=first, modified=stamp)
        self._flash.set_page(page, write_entry(changed, over=self._flash.page(page)))

    def _add_entry(self, folder: _Folder, entry: RawEntry) -> int:
        """Puts an entry in the first place a deleted one left, or at the end, and returns its number in the folder."""
        pages: list[int] = list(self._entry_pages(folder))
        for index, page in enumerate(pages):
            if index >= _OWN_ENTRIES and not read_entry(self._flash.page(page)).exists():
                self._flash.set_page(page, write_entry(entry))
                return index
        if folder.count % _ENTRIES_PER_CLUSTER:
            page = pages[-1] + 1
        else:
            added: int = self._flash.take(1)[0]
            last: int = list(self._flash.chain(folder.cluster))[-1]
            self._flash.follow_with(last, added | IN_USE)
            self._flash.set_data(added, bytes(CLUSTER_BYTES))
            page = self._flash.data_page(added, 0)
        self._flash.set_page(page, write_entry(entry))
        size_page: bytes = self._flash.page(folder.size_page)
        grown: RawEntry = replace(read_entry(size_page), size=folder.count + 1)
        self._flash.set_page(folder.size_page, write_entry(grown, over=size_page))
        return folder.count

    def _make_folder(self, path: str, stamp: bytes) -> None:
        parent, found = self._find(path)
        if found is not None:
            raise FileExistsError(f"the card already has {path}")
        name: str = path.rstrip("/").rsplit("/", 1)[-1]
        check_name(name)
        cluster: int = self._flash.take(1)[0]
        index: int = self._add_entry(parent, RawEntry(name, FOLDER_MODE, _OWN_ENTRIES, cluster, stamp, stamp))
        above: RawEntry = read_entry(self._flash.page(self._flash.data_page(parent.cluster, 0)))
        own: RawEntry = RawEntry(".", FOLDER_MODE, 0, parent.cluster, stamp, stamp, index)
        up: RawEntry = RawEntry("..", FOLDER_MODE, 0, above.cluster, above.created, above.created, above.parent_index)
        self._flash.set_data(cluster, write_entry(own) + write_entry(up))

    def _remove(self, path: str) -> None:
        _, found = self._find(path)
        if found is None:
            raise FileNotFoundError(f"the card has no {path}")
        self._remove_entry(*found, frozenset())

    def _remove_entry(self, page: int, entry: RawEntry, above: frozenset[int]) -> None:
        """`above` has the first clusters of the folders this entry is in, so a folder that holds itself is found."""
        if entry.is_folder():
            if entry.cluster in above or entry.cluster == self._flash.root:
                raise CardError(f"the folder {entry.name} is inside itself")
            for inner_page, inner in list(self._held(_Folder(entry.cluster, entry.size, page))):
                self._remove_entry(inner_page, inner, above | {entry.cluster})
        if entry.is_folder() or entry.size:
            self._flash.release(entry.cluster)
        gone: RawEntry = replace(entry, mode=entry.mode & ~EXISTS_BIT)
        self._flash.set_page(page, write_entry(gone, over=self._flash.page(page)))

    def _is_plain_use(self, cluster: int) -> bool:
        return bool(self._flash.following(cluster) & IN_USE)

    def _claim(self, name: str, first: int, needed: int, owners: dict[int, str], problems: list[str]) -> bool:
        """Records a chain's clusters as `name`'s, and what is wrong with the chain. False when it cannot be read."""
        count: int = 0
        try:
            for cluster in self._flash.chain(first):
                if cluster in owners:
                    problems.append(f"{name} shares cluster {cluster} with {owners[cluster]}")
                    return False
                owners[cluster] = name
                count += 1
        except CardError as error:
            problems.append(f"{name}: {error}")
            return False
        if count < needed:
            problems.append(f"{name} needs {needed} clusters and has {count}")
        return count >= needed

    def _check_folder(self, path: str, folder: _Folder, owners: dict[int, str], problems: list[str]) -> int:
        name: str = path or "the top folder"
        if not self._claim(name, folder.cluster, _clusters_for(folder.count * ENTRY_BYTES), owners, problems):
            return 0
        files: int = 0
        for page, entry in self._held(folder):
            inner: str = f"{path}/{entry.name}" if path else entry.name
            if entry.is_folder():
                files += self._check_folder(inner, _Folder(entry.cluster, entry.size, page), owners, problems)
                continue
            files += 1
            if entry.size:
                self._claim(inner, entry.cluster, _clusters_for(entry.size), owners, problems)
        return files


def _stamp(when: datetime | None) -> bytes:
    return time_bytes(when or datetime.now(timezone.utc))
