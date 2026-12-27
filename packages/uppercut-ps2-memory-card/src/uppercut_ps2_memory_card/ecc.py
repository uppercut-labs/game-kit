"""The error-correcting code a card keeps beside each page: three bytes for every 128 of data."""

from __future__ import annotations

from typing import Final

CHUNK_BYTES: Final[int] = 128
CODE_BYTES: Final[int] = 3


def _parity(value: int) -> int:
    return value.bit_count() & 1


# For each byte of data, the bits it turns over in the code's column byte.
_COLUMN_MASKS: Final[tuple[int, ...]] = (0x55, 0x33, 0x0F, 0x00, 0xAA, 0xCC, 0xF0)
_COLUMNS: Final[bytes] = bytes(
    sum(_parity(value & mask) << bit for bit, mask in enumerate(_COLUMN_MASKS)) for value in range(256)
)
_PARITIES: Final[bytes] = bytes(_parity(value) for value in range(256))
# For each bit of a byte's place in the chunk, a mask of the places that have it set, one byte a place.
_PLACE_MASKS: Final[tuple[int, ...]] = tuple(
    int.from_bytes(bytes(place >> bit & 1 for place in range(CHUNK_BYTES)), "little") for bit in range(7)
)


def chunk_code(chunk: bytes) -> bytes:
    """The three check bytes of 128 bytes of data."""
    if len(chunk) != CHUNK_BYTES:
        raise ValueError(f"a chunk is {CHUNK_BYTES} bytes, not {len(chunk)}")
    columns: int = int.from_bytes(chunk.translate(_COLUMNS), "little")
    for width in (512, 256, 128, 64, 32, 16, 8):
        columns = (columns >> width) ^ (columns & ((1 << width) - 1))
    # The other two bytes are the places of the bytes with odd parity, all combined, and the same of their opposites.
    odd: int = int.from_bytes(chunk.translate(_PARITIES), "little")
    places: int = sum(_parity(odd & mask) << bit for bit, mask in enumerate(_PLACE_MASKS))
    opposites: int = places ^ (0x7F if _parity(odd) else 0)
    return bytes((0x77 ^ columns, 0x7F ^ opposites, 0x7F ^ places))


def page_code(page: bytes) -> bytes:
    """The check bytes of a page, 12 for a page of 512."""
    return b"".join(chunk_code(page[at : at + CHUNK_BYTES]) for at in range(0, len(page), CHUNK_BYTES))
