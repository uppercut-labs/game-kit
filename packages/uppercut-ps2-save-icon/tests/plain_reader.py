"""
A second reader of both files, written from the published layouts and sharing nothing with the package, so that a
mistake in the package's own reader cannot hide the same mistake in its writer.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack
from typing import TypeAlias

Point: TypeAlias = tuple[int, int, int]


@dataclass(frozen=True)
class PlainModel:
    shapes: int
    texture_kind: int
    # For each corner: its place in each shape, then its normal, all as the file's whole numbers.
    points: tuple[tuple[Point, ...], ...]
    normals: tuple[Point, ...]
    texels: tuple[tuple[int, int], ...]
    colors: tuple[bytes, ...]
    frames: int
    # Each shape's keys, in the order of the file: a time and a weight.
    keys: tuple[tuple[int, tuple[tuple[float, float], ...]], ...]
    pixels: tuple[int, ...]


class Reader:
    def __init__(self, data: bytes) -> None:
        self.data: bytes = data
        self.position: int = 0

    def take(self, count: int) -> bytes:
        piece: bytes = self.data[self.position : self.position + count]
        assert len(piece) == count, "the file ends early"
        self.position += count
        return piece

    def word(self) -> int:
        return int.from_bytes(self.take(4), "little")

    def half(self) -> int:
        return int.from_bytes(self.take(2), "little")

    def signed(self) -> int:
        return int.from_bytes(self.take(2), "little", signed=True)

    def number(self) -> float:
        return float(unpack("<f", self.take(4))[0])

    def point(self) -> Point:
        place: Point = (self.signed(), self.signed(), self.signed())
        self.take(2)
        return place


def plain_model(data: bytes) -> PlainModel:
    reader: Reader = Reader(data)
    assert reader.word() == 0x00010000
    shapes: int = reader.word()
    kind: int = reader.word()
    assert reader.word() == 0x3F800000, "every published layout has 1.0 here"
    count: int = reader.word()
    points: list[tuple[Point, ...]] = []
    normals: list[Point] = []
    texels: list[tuple[int, int]] = []
    colors: list[bytes] = []
    for _ in range(count):
        points.append(tuple(reader.point() for _ in range(shapes)))
        normals.append(reader.point())
        texels.append((reader.signed(), reader.signed()))
        colors.append(reader.take(4))
    assert reader.word() == 1
    frames: int = reader.word()
    assert reader.number() == 1.0
    assert reader.word() == 0
    keys: list[tuple[int, tuple[tuple[float, float], ...]]] = []
    for _ in range(reader.word()):
        shape: int = reader.word()
        count = reader.word()
        keys.append((shape, tuple((reader.number(), reader.number()) for _ in range(count))))
    pixels: list[int] = []
    if kind == 7:
        pixels = [reader.half() for _ in range(128 * 128)]
    else:
        assert kind == 15
        size: int = reader.word()
        end: int = reader.position + size
        while reader.position < end:
            code: int = reader.half()
            # The oldest description of the format draws the line here, and later ones at 0x8000.
            assert not 0x8000 <= code < 0xFF00
            if code < 0xFF00:
                pixels += [reader.half()] * code
            else:
                pixels += [reader.half() for _ in range(0x10000 - code)]
    assert reader.position == len(data), "the file has bytes after its end"
    assert len(pixels) == 128 * 128
    return PlainModel(
        shapes, kind, tuple(points), tuple(normals), tuple(texels), tuple(colors), frames, tuple(keys), tuple(pixels)
    )


def plain_title(data: bytes) -> tuple[str, str]:
    """The two title lines of an icon.sys, as Python's own Shift-JIS reads them."""
    assert len(data) == 964
    split: int = int.from_bytes(data[6:8], "little")
    title: bytes = data[192:260]
    return title[:split].decode("shift_jis"), title[split:].rstrip(b"\0").decode("shift_jis")


def plain_names(data: bytes) -> list[str]:
    return [data[at : at + 64].rstrip(b"\0").decode("ascii") for at in (260, 324, 388)]
