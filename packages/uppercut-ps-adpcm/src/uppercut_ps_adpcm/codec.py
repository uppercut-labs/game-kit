"""The sound chips' compression: 28 samples to a block of 16 bytes, and back as the chip hears it."""

from __future__ import annotations

import warnings
from array import array
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import inf, log10
from typing import Final, Literal, TypeAlias

from .native import NoCompilerError, encode_native

BLOCK_SAMPLES: Final[int] = 28
BLOCK_BYTES: Final[int] = 16
SILENT_BLOCK: Final[bytes] = bytes(BLOCK_BYTES)
FLAG_END: Final[int] = 1
FLAG_REPEAT: Final[int] = 2
FLAG_START: Final[int] = 4
_FLAGS_AT: Final[int] = 1
_SHIFT_MAX: Final[int] = 12
_LEAST: Final[int] = -0x8000
_GREATEST: Final[int] = 0x7FFF
# How much of the last two samples each filter adds, in 64ths. The chip treats a filter number past these as the first.
_FILTERS: Final[tuple[tuple[int, int], ...]] = ((0, 0), (60, 0), (115, -52), (98, -55), (122, -60))

Engine: TypeAlias = Literal["auto", "c", "python"]
Ending: TypeAlias = Literal["stop", "silence"]
History: TypeAlias = tuple[int, int]


@dataclass(frozen=True)
class _Attempt:
    """One way to compress a block: how far off it is, the block, and the decoder's last two samples after it."""

    error: int
    block: bytes
    history: History


def _try_block(samples: Sequence[int], choice: tuple[int, int], history: History, limit: float) -> _Attempt | None:
    """Compresses a block with one filter and shift, or gives up once it is no better than `limit`."""
    filter_number, shift = choice
    step: int = 4096 >> shift
    half: int = step // 2
    newest_part, older_part = _FILTERS[filter_number]
    newest, older = history
    error: int = 0
    nibbles: list[int] = []
    for sample in samples:
        # The chip's own rounding: a shift, which goes down.
        guess: int = (newest_part * newest + older_part * older + 32) >> 6
        wanted: int = sample - guess
        nibble: int = (wanted + half) // step if wanted >= 0 else -((-wanted + half) // step)
        nibble = -8 if nibble < -8 else min(nibble, 7)
        value: int = nibble * step + guess
        value = _LEAST if value < _LEAST else min(value, _GREATEST)
        error += (sample - value) ** 2
        if error >= limit:
            return None
        nibbles.append(nibble & 15)
        older, newest = newest, value
    packed: bytes = bytes(low | high << 4 for low, high in zip(nibbles[::2], nibbles[1::2], strict=True))
    return _Attempt(error, bytes((filter_number << 4 | shift, 0)) + packed, (newest, older))


def _encode_block(samples: Sequence[int], history: History, *, is_restart: bool) -> _Attempt:
    """The closest of every filter and shift. encoder.c does the same, and must choose the same."""
    best: _Attempt | None = None
    for filter_number in range(1 if is_restart else len(_FILTERS)):
        for shift in range(_SHIFT_MAX, -1, -1):
            limit: float = best.error if best is not None else inf
            attempt: _Attempt | None = _try_block(samples, (filter_number, shift), history, limit)
            if attempt is not None:
                best = attempt
    if best is None:
        raise AssertionError("the first choice of a block has no limit to miss")
    return best


def _encode_python(samples: Sequence[int], restarts: Sequence[int]) -> bytes:
    marks: frozenset[int] = frozenset(restarts)
    history: History = (0, 0)
    out: bytearray = bytearray()
    for at in range(0, len(samples), BLOCK_SAMPLES):
        chosen: _Attempt = _encode_block(
            samples[at : at + BLOCK_SAMPLES], history, is_restart=at // BLOCK_SAMPLES in marks
        )
        out += chosen.block
        history = chosen.history
    return bytes(out)


def encode(samples: Sequence[int], *, restarts: Iterable[int] = (), engine: Engine = "auto") -> bytes:
    """
    Compresses 16-bit samples to blocks with no loop flags, the last block filled up with silence.

    Every filter and step is tried for each block, against what the chip will really play. `restarts` are the numbers of
    blocks that a player may jump to: they are compressed without a look back, so they sound the same after any block.

    A C compiler makes this about fifty times faster. `engine` "auto" uses one when there is one, and "c" and
    "python" insist. All give the same bytes.
    """
    if not samples:
        raise ValueError("there is no sound to compress")
    try:
        padded: array[int] = array("h", samples)
    except OverflowError as error:
        raise ValueError("a sample does not fit 16 bits") from error
    padded.extend([0] * (-len(padded) % BLOCK_SAMPLES))
    blocks: int = len(padded) // BLOCK_SAMPLES
    marks: list[int] = sorted(set(restarts))
    if marks and not 0 <= marks[0] <= marks[-1] < blocks:
        raise ValueError(f"a restart is outside the sound's {blocks} blocks")
    if engine != "python":
        try:
            return encode_native(padded, marks)
        except NoCompilerError as error:
            if engine == "c":
                raise
            if blocks > 5000:
                warnings.warn(f"compressing with Python alone, which is slow: {error}", stacklevel=2)
    return _encode_python(padded, marks)


def encode_loop(samples: Sequence[int], *, loop_start: int = 0, engine: Engine = "auto") -> bytes:
    """
    Compresses a sound that plays to its end and then repeats from sample `loop_start` for good, with the flags that
    make the chip do it. The length and the start must be whole blocks of 28 samples, or the loop would click.
    """
    if not samples or len(samples) % BLOCK_SAMPLES or loop_start % BLOCK_SAMPLES:
        raise ValueError(f"a loop's length and start are whole blocks of {BLOCK_SAMPLES} samples")
    if not 0 <= loop_start < len(samples):
        raise ValueError(f"the loop starts at sample {loop_start}, outside the sound's {len(samples)}")
    first: int = loop_start // BLOCK_SAMPLES
    data: bytearray = bytearray(encode(samples, restarts=[first], engine=engine))
    for at in range(first * BLOCK_BYTES, len(data), BLOCK_BYTES):
        data[at + _FLAGS_AT] = FLAG_REPEAT
    # Added, not set, because a loop of one block is its own start and end.
    data[first * BLOCK_BYTES + _FLAGS_AT] |= FLAG_START
    data[len(data) - BLOCK_BYTES + _FLAGS_AT] |= FLAG_END
    return bytes(data)


def encode_once(samples: Sequence[int], *, ending: Ending = "stop", engine: Engine = "auto") -> bytes:
    """
    Compresses a sound that plays once. "stop" marks the last block, and the chip then silences the voice. "silence"
    adds a silent block that repeats, so the voice stays on and quiet until the program ends it.
    """
    data: bytearray = bytearray(encode(samples, engine=engine))
    if ending == "stop":
        data[len(data) - BLOCK_BYTES + _FLAGS_AT] = FLAG_END
    else:
        data += bytes((0, FLAG_START | FLAG_REPEAT | FLAG_END)) + bytes(BLOCK_BYTES - 2)
    return bytes(data)


def _decode_block(block: bytes, history: History, out: array[int]) -> History:
    shift: int = block[0] & 15
    filter_number: int = block[0] >> 4
    newest_part, older_part = _FILTERS[filter_number] if filter_number < len(_FILTERS) else _FILTERS[0]
    newest, older = history
    for pair in block[2:]:
        for nibble in (pair & 15, pair >> 4):
            step: int = ((nibble ^ 8) - 8) << 12 >> shift
            value: int = step + ((newest_part * newest + older_part * older + 32) >> 6)
            value = _LEAST if value < _LEAST else min(value, _GREATEST)
            out.append(value)
            older, newest = newest, value
    return newest, older


def _whole_blocks(data: bytes) -> bytes:
    if not data or len(data) % BLOCK_BYTES:
        raise ValueError(f"{len(data)} bytes are not whole blocks of {BLOCK_BYTES}")
    return data


def decode(data: bytes, *, history: History = (0, 0)) -> array[int]:
    """Every block's samples, one after another, with the loop flags ignored. `history` is the two samples before."""
    whole: bytes = _whole_blocks(data)
    out: array[int] = array("h")
    for at in range(0, len(whole), BLOCK_BYTES):
        history = _decode_block(whole[at : at + BLOCK_BYTES], history, out)
    return out


def play(data: bytes, count: int) -> array[int]:
    """
    The first `count` samples a voice gives, following the flags as the chip does: round a loop for as long as it takes,
    or into silence once the sound has ended.
    """
    whole: bytes = _whole_blocks(data)
    out: array[int] = array("h")
    history: History = (0, 0)
    loop: int | None = None
    at: int = 0
    while len(out) < count and at < len(whole):
        flags: int = whole[at + _FLAGS_AT]
        if flags & FLAG_START:
            loop = at
        history = _decode_block(whole[at : at + BLOCK_BYTES], history, out)
        at += BLOCK_BYTES
        if flags & FLAG_END:
            if not flags & FLAG_REPEAT:
                break
            if loop is None:
                raise ValueError("the sound repeats, and no block says from where")
            at = loop
    del out[count:]
    out.extend([0] * (count - len(out)))
    return out


def noise_below(original: Sequence[int], heard: Sequence[int]) -> float:
    """How far the compression's noise is below the sound, in dB. About 30 or more is hard to hear."""
    if len(heard) < len(original) or not original:
        raise ValueError("the decoded sound is shorter than the original")
    wrong: int = sum((a - b) ** 2 for a, b in zip(original, heard, strict=False))
    sound: int = sum(sample * sample for sample in original)
    if wrong == 0:
        return inf
    return 10 * log10(sound / wrong) if sound else -inf
