"""The PlayStation 2 GS's texture formats: its alpha, its palettes and where its memory keeps each pixel."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Final, Literal, TypeAlias, TypeVar

from .formats import ABGR1555, decode, encode

T = TypeVar("T")
Rgba: TypeAlias = tuple[int, int, int, int]
ClutDepth: TypeAlias = Literal[16, 32]

GS_MEMORY_BYTES: Final[int] = 4 * 1024 * 1024
GS_PAGE_BYTES: Final[int] = 8192
GS_BLOCK_BYTES: Final[int] = 256
_BLOCKS_PER_PAGE: Final[int] = GS_PAGE_BYTES // GS_BLOCK_BYTES
_BUFFER_STEP: Final[int] = 64


@dataclass(frozen=True)
class GsFormat:
    """
    One of the GS's pixel storage formats. `code` is its number in the GS's registers. `address_bits` says where a pixel
    of a page goes: for each bit of its address, lowest first, the bits of x and y that are combined to make it.
    """

    name: str
    code: int
    bits: int
    page_width: int
    page_height: int
    address_bits: tuple[str, ...]


# The first bits place a pixel in its block and the last five place the block in its page.
PSMCT32: Final[GsFormat] = GsFormat(
    "PSMCT32", 0x00, 32, 64, 32, ("x0", "y0", "x1", "x2", "y1", "y2", "x3", "y3", "x4", "y4", "x5")
)
PSMCT16: Final[GsFormat] = GsFormat(
    "PSMCT16", 0x02, 16, 64, 64, ("x3", "x0", "y0", "x1", "x2", "y1", "y2", "y3", "x4", "y4", "x5", "y5")
)
PSMCT16S: Final[GsFormat] = GsFormat(
    "PSMCT16S", 0x0A, 16, 64, 64, ("x3", "x0", "y0", "x1", "x2", "y1", "y2", "y3", "x4", "y5", "y4", "x5")
)
PSMT8: Final[GsFormat] = GsFormat(
    "PSMT8",
    0x13,
    8,
    128,
    64,
    ("y1", "x3", "x0", "y0", "x1", "x2 y1 y2", "y2", "y3", "x4", "y4", "x5", "y5", "x6"),
)
PSMT4: Final[GsFormat] = GsFormat(
    "PSMT4",
    0x14,
    4,
    128,
    128,
    ("y1", "x3", "x4", "x0", "y0", "x1", "x2 y1 y2", "y2", "y3", "y4", "x5", "y5", "x6", "y6"),
)

GS_FORMATS: Final[dict[str, GsFormat]] = {
    gs_format.name: gs_format for gs_format in (PSMCT32, PSMCT16, PSMCT16S, PSMT8, PSMT4)
}


def gs_alpha(alpha: int) -> int:
    """
    Alpha from 0..255 to the GS's 0..128, where 128 is opaque. Halves round up, so nothing that shows becomes 0.
    """
    if not 0 <= alpha <= 255:
        raise ValueError(f"alpha {alpha} is outside 0..255")
    return (alpha + 1) // 2


def alpha_from_gs(alpha: int) -> int:
    """The GS's alpha to 0..255. Values over 128, which brighten when they blend, count as opaque."""
    if not 0 <= alpha <= 255:
        raise ValueError(f"alpha {alpha} is outside 0..255")
    return min(255, alpha * 2)


def csm1_index(index: int) -> int:
    """
    Where entry `index` of a 256-color palette sits in a CLUT stored in CSM1 order: bits 3 and 4 change places. The same
    function goes the other way.
    """
    if not 0 <= index <= 255:
        raise ValueError(f"palette index {index} is outside 0..255")
    return (index & 0xE7) | (index & 0x08) << 1 | (index & 0x10) >> 1


def csm1_order(entries: Sequence[T]) -> list[T]:
    """
    A 256-entry palette in the order the GS stores it, or back in plain order. A 16-entry one is stored as it is.
    """
    if len(entries) == 16:
        return list(entries)
    if len(entries) != 256:
        raise ValueError(f"a CLUT has 16 or 256 entries, not {len(entries)}")
    return [entries[csm1_index(index)] for index in range(256)]


def pack_gs_rgba32(rgba: bytes) -> bytes:
    """RGBA bytes with alpha 0..255 to PSMCT32 pixels, in reading order, ready to upload."""
    if len(rgba) % 4:
        raise ValueError(f"{len(rgba)} bytes are not whole RGBA pixels")
    data: bytearray = bytearray(rgba)
    data[3::4] = bytes(gs_alpha(alpha) for alpha in rgba[3::4])
    return bytes(data)


def unpack_gs_rgba32(data: bytes) -> bytes:
    """PSMCT32 pixels to RGBA bytes with alpha 0..255."""
    if len(data) % 4:
        raise ValueError(f"{len(data)} bytes are not whole PSMCT32 pixels")
    rgba: bytearray = bytearray(data)
    rgba[3::4] = bytes(alpha_from_gs(alpha) for alpha in data[3::4])
    return bytes(rgba)


def _check_depth(depth: int) -> None:
    if depth not in (16, 32):
        raise ValueError(f"a CLUT entry has 16 or 32 bits, not {depth}")


def pack_gs_clut(colors: Sequence[Rgba], *, size: int = 256, depth: ClutDepth = 32) -> bytes:
    """
    A palette of (r, g, b, a) colors, alpha 0..255, as a CLUT to upload: 16 or 256 entries in CSM1 order. Entries past
    the last color are clear black. At `depth` 16 an entry is a PSMCT16 pixel, whose one bit of alpha is on from 128.
    """
    _check_depth(depth)
    if any(len(color) != 4 for color in colors):
        raise ValueError("a CLUT color is red, green, blue and alpha")
    if len(colors) > size:
        raise ValueError(f"{len(colors)} colors do not fit a CLUT of {size}")
    filled: list[Rgba] = [*colors, *[(0, 0, 0, 0)] * (size - len(colors))]
    stored: list[Rgba] = csm1_order(filled)
    if depth == 32:
        return pack_gs_rgba32(bytes(channel for color in stored for channel in color))
    return b"".join(encode(ABGR1555, *color).to_bytes(2, "little") for color in stored)


def unpack_gs_clut(data: bytes, *, depth: ClutDepth = 32) -> list[Rgba]:
    """A CLUT's colors in the order of the pixels' indices, alpha 0..255."""
    _check_depth(depth)
    entry_bytes: int = depth // 8
    if len(data) not in (16 * entry_bytes, 256 * entry_bytes):
        raise ValueError(f"{len(data)} bytes are not a CLUT of 16 or 256 entries of {depth} bits")
    stored: list[Rgba] = []
    if depth == 32:
        rgba: bytes = unpack_gs_rgba32(data)
        stored = [(rgba[at], rgba[at + 1], rgba[at + 2], rgba[at + 3]) for at in range(0, len(rgba), 4)]
    else:
        stored = [decode(ABGR1555, int.from_bytes(data[at : at + 2], "little")) for at in range(0, len(data), 2)]
    return csm1_order(stored)


@cache
def _page_table(gs_format: GsFormat) -> tuple[int, ...]:
    """The place in a page of each of its pixels, row by row."""

    def spread(axis: str, value: int) -> int:
        address: int = 0
        for bit, sources in enumerate(gs_format.address_bits):
            for source in sources.split():
                if source[0] == axis:
                    address ^= (value >> int(source[1:]) & 1) << bit
        return address

    columns: list[int] = [spread("x", x) for x in range(gs_format.page_width)]
    rows: list[int] = [spread("y", y) for y in range(gs_format.page_height)]
    return tuple(column ^ row for row in rows for column in columns)


def _pages_across(gs_format: GsFormat, buffer_width: int) -> int:
    if buffer_width <= 0 or buffer_width % _BUFFER_STEP or buffer_width % gs_format.page_width:
        step: int = max(_BUFFER_STEP, gs_format.page_width)
        raise ValueError(f"a {gs_format.name} buffer is a multiple of {step} pixels wide, not {buffer_width}")
    return buffer_width // gs_format.page_width


def gs_address(gs_format: GsFormat, x: int, y: int, *, buffer_width: int, base_block: int = 0) -> int:
    """
    Where the GS keeps pixel (x, y) of a buffer, counted in pixels of the format from the start of its memory.
    `buffer_width` is in pixels, 64 times the register's TBW, and `base_block` is the register's TBP.
    """
    if x < 0 or y < 0 or base_block < 0:
        raise ValueError("a pixel's place cannot be negative")
    across: int = _pages_across(gs_format, buffer_width)
    page_pixels: int = gs_format.page_width * gs_format.page_height
    page: int = y // gs_format.page_height * across + x // gs_format.page_width
    in_page: int = y % gs_format.page_height * gs_format.page_width + x % gs_format.page_width
    return base_block * (page_pixels // _BLOCKS_PER_PAGE) + page * page_pixels + _page_table(gs_format)[in_page]


@dataclass(frozen=True)
class GsRect:
    """A rectangle of a buffer in the GS's memory, in pixels."""

    width: int
    height: int
    buffer_width: int
    base_block: int = 0
    x: int = 0
    y: int = 0


def _rect_addresses(gs_format: GsFormat, rect: GsRect, memory_bytes: int) -> list[int]:
    if rect.width <= 0 or rect.height <= 0:
        raise ValueError(f"a rectangle of {rect.width}x{rect.height} holds nothing")
    if not memory_bytes or memory_bytes % GS_PAGE_BYTES:
        raise ValueError(f"the memory is {memory_bytes} bytes, not whole pages of {GS_PAGE_BYTES}")
    pixels: int = memory_bytes * 8 // gs_format.bits
    # Like the console's, the memory goes round at its end.
    return [
        gs_address(gs_format, x, y, buffer_width=rect.buffer_width, base_block=rect.base_block) % pixels
        for y in range(rect.y, rect.y + rect.height)
        for x in range(rect.x, rect.x + rect.width)
    ]


def gs_write(memory: bytearray, gs_format: GsFormat, rect: GsRect, pixels: Sequence[int]) -> None:
    """
    Puts pixels, in reading order, where the GS keeps them, as an upload does. A pixel is a whole number of the format's
    size: an index, a 16-bit color or a 32-bit one. `memory` is whole pages of 8,192 bytes; a console has 4 MB.
    """
    if len(pixels) != rect.width * rect.height:
        raise ValueError(f"{len(pixels)} pixels do not fill {rect.width}x{rect.height}")
    if any(not 0 <= pixel < 1 << gs_format.bits for pixel in pixels):
        raise ValueError(f"a pixel does not fit {gs_format.name}'s {gs_format.bits} bits")
    addresses: list[int] = _rect_addresses(gs_format, rect, len(memory))
    if gs_format.bits == 4:
        for address, pixel in zip(addresses, pixels, strict=True):
            shift: int = address % 2 * 4
            memory[address // 2] = memory[address // 2] & (0xF0 >> shift) | pixel << shift
        return
    size: int = gs_format.bits // 8
    for address, pixel in zip(addresses, pixels, strict=True):
        memory[address * size : (address + 1) * size] = pixel.to_bytes(size, "little")


def gs_read(memory: bytes | bytearray, gs_format: GsFormat, rect: GsRect) -> list[int]:
    """The pixels of a rectangle in reading order, out of the GS's memory, such as a dump of it."""
    addresses: list[int] = _rect_addresses(gs_format, rect, len(memory))
    if gs_format.bits == 4:
        return [memory[address // 2] >> address % 2 * 4 & 0xF for address in addresses]
    size: int = gs_format.bits // 8
    return [int.from_bytes(memory[address * size : (address + 1) * size], "little") for address in addresses]
