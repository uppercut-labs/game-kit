"""Sound for the PlayStation and PlayStation 2 sound chips."""

from .codec import (
    BLOCK_BYTES,
    BLOCK_SAMPLES,
    FLAG_END,
    FLAG_REPEAT,
    FLAG_START,
    SILENT_BLOCK,
    decode,
    encode,
    encode_loop,
    encode_once,
    noise_below,
    play,
)
from .native import NoCompilerError
from .vag import Vag, read_vag, write_vag

__all__ = [
    "BLOCK_BYTES",
    "BLOCK_SAMPLES",
    "FLAG_END",
    "FLAG_REPEAT",
    "FLAG_START",
    "SILENT_BLOCK",
    "NoCompilerError",
    "Vag",
    "decode",
    "encode",
    "encode_loop",
    "encode_once",
    "noise_below",
    "play",
    "read_vag",
    "write_vag",
]
