from __future__ import annotations

import random
from typing import Final

import pytest

from uppercut_retro_pixels import (
    GS_FORMATS,
    GS_MEMORY_BYTES,
    GS_PAGE_BYTES,
    PSMCT16,
    PSMCT16S,
    PSMCT32,
    PSMT4,
    PSMT8,
    GsFormat,
    GsRect,
    alpha_from_gs,
    csm1_index,
    csm1_order,
    gs_address,
    gs_alpha,
    gs_read,
    gs_write,
    pack_gs_clut,
    pack_gs_rgba32,
    unpack_gs_clut,
    unpack_gs_rgba32,
)

FORMATS: Final[list[GsFormat]] = list(GS_FORMATS.values())


def test_the_formats_carry_the_registers_numbers() -> None:
    assert {name: gs_format.code for name, gs_format in GS_FORMATS.items()} == {
        "PSMCT32": 0x00,
        "PSMCT16": 0x02,
        "PSMCT16S": 0x0A,
        "PSMT8": 0x13,
        "PSMT4": 0x14,
    }


def test_alpha_has_128_as_opaque_and_keeps_what_shows() -> None:
    assert [gs_alpha(alpha) for alpha in (0, 1, 2, 127, 128, 254, 255)] == [0, 1, 1, 64, 64, 127, 128]
    # Every alpha the GS can hold comes back as itself.
    assert [gs_alpha(alpha_from_gs(alpha)) for alpha in range(129)] == list(range(129))
    assert alpha_from_gs(200) == 255
    for alpha in (-1, 256):
        with pytest.raises(ValueError):
            gs_alpha(alpha)
        with pytest.raises(ValueError):
            alpha_from_gs(alpha)


def test_csm1_swaps_the_second_and_third_eight_of_each_thirty_two() -> None:
    order: list[int] = [csm1_index(index) for index in range(256)]
    expected: list[int] = []
    for start in range(0, 256, 32):
        for eight in (0, 16, 8, 24):
            expected.extend(range(start + eight, start + eight + 8))
    assert order == expected
    assert csm1_order(csm1_order(range(256))) == list(range(256))
    assert csm1_order(range(16)) == list(range(16))
    with pytest.raises(ValueError):
        csm1_order(range(17))
    with pytest.raises(ValueError):
        csm1_index(256)


def test_a_clut_is_stored_in_csm1_order() -> None:
    colors: list[tuple[int, int, int, int]] = [(index, 255 - index, 7, 255) for index in range(200)]
    clut: bytes = pack_gs_clut(colors)
    assert len(clut) == 1024
    assert clut[16 * 4 : 16 * 4 + 4] == bytes((8, 247, 7, 128))
    assert clut[8 * 4 : 8 * 4 + 4] == bytes((16, 239, 7, 128))
    assert clut[-4:] == bytes(4)
    assert unpack_gs_clut(clut) == colors + [(0, 0, 0, 0)] * 56


def test_a_small_clut_is_stored_as_it_is() -> None:
    colors: list[tuple[int, int, int, int]] = [(index * 16, 0, 0, 255) for index in range(16)]
    clut: bytes = pack_gs_clut(colors, size=16)
    assert clut[8 * 4] == 128
    assert unpack_gs_clut(clut) == colors


def test_a_16_bit_clut_has_red_lowest_and_one_bit_of_alpha() -> None:
    clut: bytes = pack_gs_clut([(255, 0, 0, 255), (0, 0, 255, 127)], size=16, depth=16)
    assert clut[:4] == bytes((0x1F, 0x80, 0x00, 0x7C))
    assert unpack_gs_clut(clut, depth=16)[:2] == [(255, 0, 0, 255), (0, 0, 255, 0)]


def test_wrong_cluts_are_refused() -> None:
    with pytest.raises(ValueError, match="17 colors"):
        pack_gs_clut([(0, 0, 0, 0)] * 17, size=16)
    with pytest.raises(ValueError):
        pack_gs_clut([], size=64)
    with pytest.raises(ValueError):
        pack_gs_clut([(0, 0, 0, 256)])
    with pytest.raises(ValueError):
        unpack_gs_clut(bytes(100))
    with pytest.raises(ValueError, match="16 or 32 bits"):
        pack_gs_clut([], depth=24)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="16 or 32 bits"):
        unpack_gs_clut(bytes(48), depth=24)  # type: ignore[arg-type]
    # Without the check, 256 colors of three channels would make a CLUT of 768 bytes.
    with pytest.raises(ValueError, match="red, green, blue and alpha"):
        pack_gs_clut([(1, 2, 3)] * 256)  # type: ignore[list-item]


def test_true_color_only_changes_alpha() -> None:
    rgba: bytes = bytes((1, 2, 3, 255, 4, 5, 6, 128, 7, 8, 9, 0))
    data: bytes = pack_gs_rgba32(rgba)
    assert data == bytes((1, 2, 3, 128, 4, 5, 6, 64, 7, 8, 9, 0))
    assert unpack_gs_rgba32(data) == rgba
    for function in (pack_gs_rgba32, unpack_gs_rgba32):
        with pytest.raises(ValueError):
            function(bytes(5))


# The first block of each format and the order of the first row or two of blocks, from the published tables.
FIRST_ROWS: Final[dict[str, list[list[int]]]] = {
    "PSMCT32": [[0, 1, 4, 5, 8, 9, 12, 13], [2, 3, 6, 7, 10, 11, 14, 15], [16, 17, 20, 21, 24, 25, 28, 29]],
    "PSMCT16": [[0, 2, 8, 10, 16, 18, 24, 26, 1, 3, 9, 11, 17, 19, 25, 27], [4, 6, 12, 14, 20, 22, 28, 30, 5, 7]],
    "PSMCT16S": [[0, 2, 8, 10, 16, 18, 24, 26, 1, 3, 9, 11, 17, 19, 25, 27], [4, 6, 12, 14, 20, 22, 28, 30, 5, 7]],
    "PSMT8": [
        [0, 4, 16, 20, 32, 36, 48, 52, 2, 6, 18, 22, 34, 38, 50, 54],
        [8, 12, 24, 28, 40, 44, 56, 60, 10, 14, 26, 30, 42, 46, 58, 62],
        [33, 37, 49, 53, 1, 5, 17, 21, 35, 39, 51, 55, 3, 7, 19, 23],
        [41, 45, 57, 61, 9, 13, 25, 29, 43, 47, 59, 63, 11, 15, 27, 31],
        [96, 100, 112, 116, 64, 68, 80, 84, 98, 102, 114, 118, 66, 70, 82, 86],
    ],
    "PSMT4": [
        [0, 8, 32, 40, 64, 72, 96, 104, 2, 10, 34, 42, 66, 74, 98, 106, 4, 12, 36, 44, 68, 76, 100, 108, 6, 14],
        [16, 24, 48, 56, 80, 88, 112, 120, 18, 26, 50, 58, 82, 90, 114, 122, 20, 28, 52, 60, 84, 92, 116, 124],
        [65, 73, 97, 105, 1, 9, 33, 41, 67, 75, 99, 107, 3, 11, 35, 43, 69, 77, 101, 109, 5, 13, 37, 45, 71, 79],
    ],
}
BLOCK_ROWS: Final[dict[str, list[list[int]]]] = {
    "PSMCT32": [[0, 1, 4, 5, 16, 17, 20, 21], [2, 3, 6, 7, 18, 19, 22, 23]],
    "PSMCT16": [[0, 2, 8, 10], [1, 3, 9, 11], [4, 6, 12, 14]],
    "PSMCT16S": [[0, 2, 16, 18], [1, 3, 17, 19], [8, 10, 24, 26]],
    "PSMT8": [[0, 1, 4, 5, 16, 17, 20, 21], [2, 3, 6, 7, 18, 19, 22, 23]],
    "PSMT4": [[0, 2, 8, 10], [1, 3, 9, 11], [4, 6, 12, 14]],
}
BLOCK_SIZES: Final[dict[str, tuple[int, int]]] = {
    "PSMCT32": (8, 8),
    "PSMCT16": (16, 8),
    "PSMCT16S": (16, 8),
    "PSMT8": (16, 16),
    "PSMT4": (32, 16),
}


@pytest.mark.parametrize("gs_format", FORMATS, ids=lambda gs_format: gs_format.name)
def test_pixels_and_blocks_are_where_the_published_tables_put_them(gs_format: GsFormat) -> None:
    for y, row in enumerate(FIRST_ROWS[gs_format.name]):
        assert [gs_address(gs_format, x, y, buffer_width=128) for x in range(len(row))] == row
    width, height = BLOCK_SIZES[gs_format.name]
    for block_y, blocks in enumerate(BLOCK_ROWS[gs_format.name]):
        found: list[int] = [
            gs_address(gs_format, block_x * width, block_y * height, buffer_width=128) // (width * height)
            for block_x in range(len(blocks))
        ]
        assert found == blocks


@pytest.mark.parametrize("gs_format", FORMATS, ids=lambda gs_format: gs_format.name)
def test_every_pixel_of_a_buffer_has_its_own_place(gs_format: GsFormat) -> None:
    width: int = 128
    height: int = gs_format.page_height * 2
    places: set[int] = {gs_address(gs_format, x, y, buffer_width=width) for y in range(height) for x in range(width)}
    assert places == set(range(width * height))


def test_pages_run_across_the_buffer_and_the_base_counts_blocks() -> None:
    page: int = 64 * 32
    assert gs_address(PSMCT32, 64, 0, buffer_width=640) == page
    assert gs_address(PSMCT32, 0, 32, buffer_width=640) == 10 * page
    assert gs_address(PSMCT32, 0, 0, buffer_width=64, base_block=5) == 5 * 64
    assert gs_address(PSMT4, 0, 0, buffer_width=128, base_block=5) == 5 * 512


def by_formula(index: list[int], width: int, height: int) -> bytes:
    """
    An 8-bit image rearranged for upload as 32-bit color at half its size, by the arithmetic that texture tools for the
    console have long used in place of tables.
    """
    out: bytearray = bytearray(width * height)
    for y in range(height):
        for x in range(width):
            block: int = (y & ~0xF) * width + (x & ~0xF) * 2
            swap: int = ((y + 2) >> 2 & 1) * 4
            row: int = ((y & ~3) >> 1) + (y & 1) & 7
            column: int = row * width * 2 + (x + swap & 7) * 4
            byte: int = (y >> 1 & 1) + (x >> 2 & 2)
            out[block + column + byte] = index[y * width + x]
    return bytes(out)


def test_an_8_bit_texture_read_as_32_bit_color_matches_the_known_formula() -> None:
    width, height = 128, 64
    index: list[int] = list(random.Random(5).randbytes(width * height))
    memory: bytearray = bytearray(GS_PAGE_BYTES)
    gs_write(memory, PSMT8, GsRect(width, height, buffer_width=128), index)
    colors: list[int] = gs_read(memory, PSMCT32, GsRect(width // 2, height // 2, buffer_width=64))
    assert b"".join(color.to_bytes(4, "little") for color in colors) == by_formula(index, width, height)


@pytest.mark.parametrize("gs_format", FORMATS, ids=lambda gs_format: gs_format.name)
def test_a_rectangle_comes_back_and_nothing_else_changes(gs_format: GsFormat) -> None:
    memory: bytearray = bytearray(random.Random(1).randbytes(GS_PAGE_BYTES * 8))
    before: bytes = bytes(memory)
    rect: GsRect = GsRect(37, 21, buffer_width=128, base_block=33, x=11, y=9)
    source: random.Random = random.Random(2)
    pixels: list[int] = [source.getrandbits(gs_format.bits) for _ in range(37 * 21)]
    gs_write(memory, gs_format, rect, pixels)
    assert gs_read(memory, gs_format, rect) == pixels
    around: GsRect = GsRect(64, 40, buffer_width=128, base_block=33)
    inside: set[tuple[int, int]] = {(x, y) for y in range(9, 30) for x in range(11, 48)}
    old: list[int] = gs_read(before, gs_format, around)
    new: list[int] = gs_read(memory, gs_format, around)
    changed: set[tuple[int, int]] = {(at % 64, at // 64) for at in range(64 * 40) if old[at] != new[at]}
    assert changed <= inside
    gs_write(memory, gs_format, rect, gs_read(before, gs_format, rect))
    assert bytes(memory) == before


def test_memory_goes_round_at_its_end() -> None:
    memory: bytearray = bytearray(GS_MEMORY_BYTES)
    last: GsRect = GsRect(64, 32, buffer_width=64, base_block=GS_MEMORY_BYTES // 256 - 16)
    gs_write(memory, PSMCT32, last, [0xFFFFFFFF] * (64 * 32))
    assert memory[:4096] == b"\xff" * 4096
    assert memory[-4096:] == b"\xff" * 4096
    assert memory.count(0xFF) == 8192


def test_what_makes_no_sense_is_refused() -> None:
    memory: bytearray = bytearray(GS_PAGE_BYTES)
    with pytest.raises(ValueError, match="multiple of 128"):
        gs_address(PSMT8, 0, 0, buffer_width=64)
    with pytest.raises(ValueError, match="multiple of 64"):
        gs_address(PSMCT16, 0, 0, buffer_width=100)
    with pytest.raises(ValueError, match="negative"):
        gs_address(PSMCT16S, -1, 0, buffer_width=64)
    with pytest.raises(ValueError, match="do not fill"):
        gs_write(memory, PSMCT32, GsRect(2, 2, buffer_width=64), [0] * 3)
    with pytest.raises(ValueError, match="4 bits"):
        gs_write(memory, PSMT4, GsRect(1, 1, buffer_width=128), [16])
    with pytest.raises(ValueError, match="holds nothing"):
        gs_read(memory, PSMCT32, GsRect(0, 2, buffer_width=64))
    with pytest.raises(ValueError, match="whole pages"):
        gs_read(memory[:100], PSMCT32, GsRect(1, 1, buffer_width=64))
    with pytest.raises(ValueError, match="whole pages"):
        gs_read(b"", PSMCT32, GsRect(1, 1, buffer_width=64))
