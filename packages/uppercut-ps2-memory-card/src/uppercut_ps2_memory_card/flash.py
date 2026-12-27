"""A card image's pages, its superblock and its table of which cluster follows which."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from .ecc import page_code

PAGE_BYTES: Final[int] = 512
SPARE_BYTES: Final[int] = 16
CLUSTER_BYTES: Final[int] = 1024
CARD_CLUSTERS: Final[int] = 8192
CARD_BYTES: Final[int] = CARD_CLUSTERS * 2 * (PAGE_BYTES + SPARE_BYTES)
CHAIN_END: Final[int] = 0xFFFFFFFF
FREE: Final[int] = 0x7FFFFFFF
IN_USE: Final[int] = 0x80000000
_MAGIC: Final[bytes] = b"Sony PS2 Memory Card Format "
_ENTRIES: Final[int] = CLUSTER_BYTES // 4
_INDIRECT_CLUSTERS: Final[int] = 32
_ERASED: Final[int] = 0xFF
_BLOCK_PAGES: Final[int] = 16


_ERASED_PAGE: Final[bytes] = bytes([_ERASED]) * (PAGE_BYTES + SPARE_BYTES)


class CardError(ValueError):
    """The image is not a memory card this package can use, or part of it is damaged."""


class CardFull(CardError):
    """The card has no room for what was to be written. The card is as it was."""


def superblock(clusters: int, first_data: int, data_clusters: int) -> bytes:
    """The first page of a card, field for field as the console's own format leaves it."""
    page: bytearray = bytearray(PAGE_BYTES)
    page[: len(_MAGIC) + 7] = _MAGIC + b"1.2.0.0"
    # Bytes a page, pages a cluster, pages an erase block.
    struct.pack_into("<4H", page, 0x28, PAGE_BYTES, 2, _BLOCK_PAGES, 0xFF00)
    # Clusters, where the data starts, how much there is, the top folder, and the two blocks kept as spares.
    struct.pack_into("<6I", page, 0x30, clusters, first_data, data_clusters, 0, clusters // 8 - 1, clusters // 8 - 2)
    struct.pack_into("<I", page, 0x50, 8)
    # No bad blocks.
    page[0xD0:0x150] = b"\xff" * 0x80
    # A PlayStation 2 card with check codes, then values the console works out again when it opens the card.
    page[0x150:0x152] = b"\x02\x2b"
    struct.pack_into("<4I", page, 0x154, CLUSTER_BYTES, _ENTRIES, 8, CHAIN_END)
    struct.pack_into("<I", page, 0x170, clusters // 1000 * 1000 + 1)
    struct.pack_into("<I", page, 0x180, CHAIN_END)
    page[0x188:] = b"\xff" * (PAGE_BYTES - 0x188)
    return bytes(page)


def _matches_code(page: bytes) -> bool:
    """Whether a page, given with its spare bytes, fits its code. An erased one has none."""
    code: bytes = page_code(page[:PAGE_BYTES])
    return page == _ERASED_PAGE or page[PAGE_BYTES : PAGE_BYTES + len(code)] == code


class Flash:
    """
    The image, with a card's own rules for reading and changing it. Every change marks its page, and `seal` then writes
    the marked pages' check codes. A page is held against its code before it is first used, because a change that starts
    from a damaged page would give the damage a code that fits.
    """

    def __init__(self, image: bytes) -> None:
        self.image: bytearray = bytearray(image)
        self._unsealed: Final[set[int]] = set()
        self._sound: Final[set[int]] = set()
        # Not while the card is opened, so that a check can open a damaged one and say what is wrong.
        self._is_strict: bool = False
        top: bytes = bytes(self.image[:PAGE_BYTES])
        if len(top) < PAGE_BYTES or not top.startswith(_MAGIC):
            raise CardError("this is not a formatted PlayStation 2 memory card")
        page_bytes, cluster_pages = struct.unpack_from("<2H", top, 0x28)
        if (page_bytes, cluster_pages) != (PAGE_BYTES, 2):
            raise CardError(f"the card has {cluster_pages} pages of {page_bytes} bytes a cluster; only 2 of 512 work")
        shape: tuple[int, int, int, int] = struct.unpack_from("<4I", top, 0x30)
        self.clusters, self.first_data, self.data_clusters, self.root = shape
        self.spare: int = self._spare_bytes()
        if self.first_data + self.data_clusters > self.clusters or self.root >= self.data_clusters:
            raise CardError("the card's first page is damaged: its data does not fit it")
        # The console never hands out the clusters past this one, whatever the table says of them.
        self.usable: int = min(self.clusters // 1000 * 1000 + 1, self.data_clusters)
        self._table: tuple[int, ...] = self._find_table(struct.unpack_from(f"<{_INDIRECT_CLUSTERS}I", top, 0x50))
        self._is_strict = True

    def _spare_bytes(self) -> int:
        pages: int = self.clusters * 2
        if len(self.image) == pages * (PAGE_BYTES + SPARE_BYTES):
            return SPARE_BYTES
        if len(self.image) == pages * PAGE_BYTES:
            return 0
        raise CardError(
            f"the image is {len(self.image)} bytes, which does not fit the {self.clusters} clusters it names"
        )

    def _find_table(self, indirect: tuple[int, ...]) -> tuple[int, ...]:
        """The clusters that hold the table, which a second table lists."""
        needed: int = -(-self.data_clusters // _ENTRIES)
        found: list[int] = []
        for cluster in indirect[: -(-needed // _ENTRIES)]:
            if not 0 < cluster < self.clusters:
                raise CardError("the card's first page is damaged: it does not say where the table is")
            found.extend(struct.unpack(f"<{_ENTRIES}I", self.cluster(cluster)))
        del found[needed:]
        if len(found) < needed or any(not 0 < cluster < self.clusters for cluster in found):
            raise CardError("the card's table of clusters is damaged")
        return tuple(found)

    def _page_start(self, page: int) -> int:
        return page * (PAGE_BYTES + self.spare)

    @contextmanager
    def tolerating_damage(self) -> Iterator[None]:
        """Reads pages as they are, whatever their codes say."""
        self._is_strict = False
        try:
            yield
        finally:
            self._is_strict = True

    def _require_sound(self, page: int) -> None:
        if not self._is_strict or not self.spare or page in self._sound or page in self._unsealed:
            return
        start: int = self._page_start(page)
        whole: bytes = bytes(self.image[start : start + PAGE_BYTES + SPARE_BYTES])
        if not _matches_code(whole):
            raise CardError(f"page {page} does not match its check code, so what it holds is damaged")
        self._sound.add(page)

    def page(self, page: int) -> bytes:
        self._require_sound(page)
        start: int = self._page_start(page)
        return bytes(self.image[start : start + PAGE_BYTES])

    def set_page(self, page: int, data: bytes) -> None:
        start: int = self._page_start(page)
        self.image[start : start + PAGE_BYTES] = data
        self._unsealed.add(page)

    def cluster(self, cluster: int) -> bytes:
        return self.page(cluster * 2) + self.page(cluster * 2 + 1)

    def data_page(self, cluster: int, half: int) -> int:
        """The page that holds one half of a data cluster."""
        return (self.first_data + cluster) * 2 + half

    def data(self, cluster: int) -> bytes:
        return self.cluster(self.first_data + cluster)

    def set_data(self, cluster: int, data: bytes) -> None:
        self.set_page(self.data_page(cluster, 0), data[:PAGE_BYTES])
        self.set_page(self.data_page(cluster, 1), data[PAGE_BYTES:])

    def _place_of(self, cluster: int) -> tuple[int, int]:
        page: int = self._table[cluster // _ENTRIES] * 2 + cluster % _ENTRIES * 4 // PAGE_BYTES
        return page, cluster * 4 % PAGE_BYTES

    def following(self, cluster: int) -> int:
        """What the table says of a data cluster: the next one with its top bit set, `CHAIN_END` or `FREE`."""
        if not 0 <= cluster < self.data_clusters:
            raise CardError(f"a chain leads to cluster {cluster}, which the card does not have")
        page, at = self._place_of(cluster)
        self._require_sound(page)
        value: int = struct.unpack_from("<I", self.image, self._page_start(page) + at)[0]
        return value

    def follow_with(self, cluster: int, value: int) -> None:
        page, at = self._place_of(cluster)
        self._require_sound(page)
        struct.pack_into("<I", self.image, self._page_start(page) + at, value)
        self._unsealed.add(page)

    def chain(self, first: int) -> Iterator[int]:
        """The clusters of a file, from its first. Raises CardError where the chain breaks or goes round."""
        cluster: int = first
        seen: set[int] = set()
        while True:
            if cluster in seen:
                raise CardError(f"the chain from cluster {first} goes round at cluster {cluster}")
            seen.add(cluster)
            value: int = self.following(cluster)
            if not value & IN_USE:
                raise CardError(f"a chain leads to cluster {cluster}, which is free")
            yield cluster
            if value == CHAIN_END:
                return
            cluster = value & ~IN_USE

    def free_clusters(self) -> list[int]:
        """The clusters the console would hand out, in its order."""
        return [cluster for cluster in range(self.usable) if not self.following(cluster) & IN_USE]

    def take(self, count: int) -> list[int]:
        """Marks that many free clusters as one chain and returns them."""
        free: list[int] = self.free_clusters()[:count]
        if len(free) < count:
            raise CardFull(f"the card has {len(free)} KB free, and this needs {count}")
        for at, cluster in enumerate(free):
            self.follow_with(cluster, CHAIN_END if at == count - 1 else free[at + 1] | IN_USE)
        return free

    def release(self, first: int) -> None:
        for cluster in list(self.chain(first)):
            self.follow_with(cluster, FREE)

    def undo(self, image: bytes) -> None:
        """Puts an earlier image back as it was, check codes and erased pages too."""
        self.image[:] = image
        self._unsealed.clear()
        self._sound.clear()

    def seal(self) -> None:
        for page in self._unsealed:
            if self.spare:
                start: int = self._page_start(page) + PAGE_BYTES
                self.image[start : start + SPARE_BYTES] = page_code(self.page(page)).ljust(SPARE_BYTES, b"\0")
        self._unsealed.clear()

    def damaged_pages(self) -> tuple[int, list[int]]:
        """How many written pages were checked against their codes, and the ones that do not match."""
        checked: int = 0
        damaged: list[int] = []
        if not self.spare:
            return checked, damaged
        for page in range(self.clusters * 2):
            start: int = self._page_start(page)
            whole: bytes = bytes(self.image[start : start + PAGE_BYTES + SPARE_BYTES])
            if whole == _ERASED_PAGE:
                continue
            checked += 1
            if not _matches_code(whole):
                damaged.append(page)
        return checked, damaged


def formatted_image() -> bytes:
    """An 8 MB card with its check codes and its table, and no top folder yet."""
    table_clusters: int = CARD_CLUSTERS // _ENTRIES
    first_data: int = 9 + table_clusters
    # The last two erase blocks are spares.
    data_clusters: int = CARD_CLUSTERS - 16 - first_data
    # The console writes every page as it formats, so blank ones have check codes too. It leaves one spare block erased.
    blank: bytes = bytes([_ERASED]) * PAGE_BYTES
    image: bytearray = bytearray((blank + page_code(blank).ljust(SPARE_BYTES, b"\0")) * (CARD_CLUSTERS * 2))
    erased_block: int = (CARD_CLUSTERS * 2 // _BLOCK_PAGES - 2) * _BLOCK_PAGES * (PAGE_BYTES + SPARE_BYTES)
    erased_bytes: int = _BLOCK_PAGES * (PAGE_BYTES + SPARE_BYTES)
    image[erased_block : erased_block + erased_bytes] = bytes([_ERASED]) * erased_bytes
    pages: dict[int, bytes] = {0: superblock(CARD_CLUSTERS, first_data, data_clusters), 1: blank}
    listing: bytes = struct.pack(f"<{table_clusters}I", *range(9, 9 + table_clusters)).ljust(CLUSTER_BYTES, b"\xff")
    entries: list[int] = [CHAIN_END, *[FREE] * (data_clusters - 1), *[CHAIN_END] * (CARD_CLUSTERS - data_clusters)]
    table: bytes = struct.pack(f"<{CARD_CLUSTERS}I", *entries)
    for at, content in enumerate(
        (listing, *(table[k : k + CLUSTER_BYTES] for k in range(0, len(table), CLUSTER_BYTES)))
    ):
        pages[(8 + at) * 2] = content[:PAGE_BYTES]
        pages[(8 + at) * 2 + 1] = content[PAGE_BYTES:]
    for page, content in pages.items():
        start: int = page * (PAGE_BYTES + SPARE_BYTES)
        image[start : start + PAGE_BYTES + SPARE_BYTES] = content + page_code(content).ljust(SPARE_BYTES, b"\0")
    return bytes(image)
