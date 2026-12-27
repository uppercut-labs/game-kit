"""
A second reader of card images, written from the published description of the file system and sharing nothing with the
package. It checks each page it touches with a slow, bit by bit version of the card's code.
"""

from __future__ import annotations

from dataclasses import dataclass


def slow_code(chunk: bytes) -> bytes:
    """The check bytes of 128 bytes, one bit of data at a time."""
    column: int = 0x77
    line_even: int = 0x7F
    line_odd: int = 0x7F
    for place, value in enumerate(chunk):
        for bit in range(8):
            if value >> bit & 1:
                # Each set bit turns over one of each pair of column bits, by its own place in the byte.
                for step in range(3):
                    column ^= 1 << (step + (4 if bit >> step & 1 else 0))
                line_odd ^= place
                line_even ^= ~place & 0x7F
    return bytes((column, line_even, line_odd))


@dataclass(frozen=True)
class PlainEntry:
    mode: int
    size: int
    cluster: int
    parent_index: int
    created: bytes
    name: str


class PlainCard:
    def __init__(self, image: bytes) -> None:
        self.image: bytes = image
        self.checked: dict[int, bytes] = {}
        top: bytes = self.page(0)
        assert top[:28] == b"Sony PS2 Memory Card Format "
        self.first_data: int = self.word(top, 0x34)
        self.root: int = self.word(top, 0x3C)
        self.indirect: int = self.word(top, 0x50)

    @staticmethod
    def word(data: bytes, at: int) -> int:
        return int.from_bytes(data[at : at + 4], "little")

    def page(self, number: int) -> bytes:
        if number in self.checked:
            return self.checked[number]
        whole: bytes = self.image[number * 528 : number * 528 + 528]
        code: bytes = b"".join(slow_code(whole[at : at + 128]) for at in range(0, 512, 128))
        assert whole[512:524] == code, f"page {number} has a wrong check code"
        self.checked[number] = whole[:512]
        return whole[:512]

    def cluster(self, number: int) -> bytes:
        return self.page(number * 2) + self.page(number * 2 + 1)

    def next_of(self, cluster: int) -> int:
        table: int = self.word(self.cluster(self.indirect), cluster // 256 * 4)
        return self.word(self.cluster(table), cluster % 256 * 4)

    def chain(self, first: int) -> list[int]:
        clusters: list[int] = [first]
        while (value := self.next_of(clusters[-1])) != 0xFFFFFFFF:
            assert value & 0x80000000, "the chain leads to a free cluster"
            clusters.append(value & 0x7FFFFFFF)
        return clusters

    def content(self, first: int, size: int) -> bytes:
        clusters: list[int] = self.chain(first)
        assert len(clusters) == (size + 1023) // 1024
        return b"".join(self.cluster(self.first_data + cluster) for cluster in clusters)[:size]

    def entries(self, first: int, count: int) -> list[PlainEntry]:
        listing: bytes = self.content(first, count * 512)
        return [
            PlainEntry(
                mode=int.from_bytes(listing[at : at + 2], "little"),
                size=self.word(listing, at + 4),
                cluster=self.word(listing, at + 16),
                parent_index=self.word(listing, at + 20),
                created=listing[at + 8 : at + 16],
                name=listing[at + 64 : at + 96].split(b"\0")[0].decode("ascii"),
            )
            for at in range(0, len(listing), 512)
        ]

    def top(self) -> list[PlainEntry]:
        count: int = self.word(self.cluster(self.first_data + self.root), 4)
        return self.entries(self.root, count)

    def folder(self, name: str) -> list[PlainEntry]:
        entry: PlainEntry = next(entry for entry in self.top() if entry.name == name and entry.mode & 0x8000)
        return self.entries(entry.cluster, entry.size)

    def files(self, name: str) -> dict[str, bytes]:
        return {
            entry.name: self.content(entry.cluster, entry.size) if entry.size else b""
            for entry in self.folder(name)[2:]
            if entry.mode & 0x8000
        }
