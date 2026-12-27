"""VAG files: a 48-byte header, with its numbers the other way round from the console's, and the blocks."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Final

from .codec import BLOCK_BYTES

HEADER_BYTES: Final[int] = 48
_MAGIC: Final[bytes] = b"VAGp"
_VERSION: Final[int] = 0x20
_NAME_BYTES: Final[int] = 16
# The PlayStation 2's chip runs at 48,000 samples a second and can play a sound at four times that.
_RATE_MAX: Final[int] = 192_000
_HEADER: Final[struct.Struct] = struct.Struct(">4s4I12x16s")


@dataclass(frozen=True)
class Vag:
    """One channel of sound. `data` is whole blocks with their flags. `rate` is in samples a second."""

    data: bytes
    rate: int
    name: str = ""


def write_vag(vag: Vag) -> bytes:
    if not vag.data or len(vag.data) % BLOCK_BYTES:
        raise ValueError(f"{len(vag.data)} bytes are not whole blocks of {BLOCK_BYTES}")
    if not 0 < vag.rate <= _RATE_MAX:
        raise ValueError(f"{vag.rate} is not a sample rate the chips can play")
    name: bytes = vag.name.encode("ascii", errors="replace")[: _NAME_BYTES - 1]
    return _HEADER.pack(_MAGIC, _VERSION, 0, len(vag.data), vag.rate, name) + vag.data


def read_vag(file: bytes) -> Vag:
    """The sound in a VAG file. What follows the size its header gives is left out."""
    if len(file) < HEADER_BYTES or not file.startswith(_MAGIC):
        raise ValueError("this is not a VAG file with one channel")
    _, _, _, size, rate, name = _HEADER.unpack_from(file)
    if not size or size % BLOCK_BYTES:
        raise ValueError(f"the VAG file says it holds {size} bytes, which are not whole blocks of {BLOCK_BYTES}")
    if not 0 < rate <= _RATE_MAX:
        raise ValueError(f"the VAG file is damaged: it says {rate} samples a second")
    if HEADER_BYTES + size > len(file):
        raise ValueError(f"the VAG file is cut short: {len(file) - HEADER_BYTES} bytes of {size}")
    return Vag(file[HEADER_BYTES : HEADER_BYTES + size], rate, name.split(b"\0", 1)[0].decode("latin-1"))
