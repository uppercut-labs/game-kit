"""The ps-adpcm command."""

from __future__ import annotations

import argparse
import sys
import wave
from array import array
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from .codec import (
    BLOCK_BYTES,
    BLOCK_SAMPLES,
    FLAG_END,
    FLAG_REPEAT,
    FLAG_START,
    decode,
    encode_loop,
    encode_once,
    noise_below,
    play,
)
from .vag import Vag, read_vag, write_vag

# An hour. It is made in memory.
_LONGEST_SECONDS: Final[int] = 3600


def _seconds(text: str) -> float:
    try:
        seconds: float = float(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of seconds") from error
    if not 0 < seconds <= _LONGEST_SECONDS:
        raise argparse.ArgumentTypeError(f"{text!r} is not a time from 0 to {_LONGEST_SECONDS} seconds")
    return seconds


def _parser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="ps-adpcm",
        description="Turn 16-bit WAV files into VAG files for the PlayStation and PlayStation 2, and back.",
        epilog="Exit status: 0 done, 2 the command or a file could not be used.",
    )
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(dest="command", required=True)
    encoding: argparse.ArgumentParser = commands.add_parser("encode", help="WAV to VAG")
    encoding.add_argument("input", type=Path)
    encoding.add_argument("output", type=Path)
    encoding.add_argument("--loop-start", type=int, metavar="SAMPLE", help="repeat from this sample; 0 for all of it")
    encoding.add_argument("--ending", choices=("stop", "silence"), default="stop", help="for a sound that plays once")
    decoding: argparse.ArgumentParser = commands.add_parser("decode", help="VAG to WAV")
    decoding.add_argument("input", type=Path)
    decoding.add_argument("output", type=Path)
    decoding.add_argument("--seconds", type=_seconds, help="play it for this long, round its loop")
    show: argparse.ArgumentParser = commands.add_parser("show", help="say what a VAG file holds")
    show.add_argument("input", type=Path)
    return parser


def _read_wav(path: Path) -> tuple[int, array[int]]:
    with wave.open(str(path), "rb") as file:
        if file.getsampwidth() != 2 or file.getnchannels() != 1:
            raise ValueError(
                f"{path} has {file.getnchannels()} channels of {file.getsampwidth() * 8} bits, not 1 of 16"
            )
        samples: array[int] = array("h", file.readframes(file.getnframes()))
        if sys.byteorder == "big":
            samples.byteswap()
        return file.getframerate(), samples


def _encode(options: argparse.Namespace) -> int:
    rate, samples = _read_wav(options.input)
    if options.loop_start is None:
        data: bytes = encode_once(samples, ending=options.ending)
    else:
        data = encode_loop(samples, loop_start=options.loop_start)
    options.output.write_bytes(write_vag(Vag(data, rate, options.input.stem)))
    print(f"{options.output}: {len(data)} bytes, noise {noise_below(samples, decode(data)):.1f} dB below the sound")
    return 0


def _decode(options: argparse.Namespace) -> int:
    vag: Vag = read_vag(options.input.read_bytes())
    samples: array[int] = (
        decode(vag.data) if options.seconds is None else play(vag.data, int(options.seconds * vag.rate))
    )
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(str(options.output), "wb") as file:
        file.setparams((1, 2, vag.rate, 0, "NONE", ""))
        file.writeframes(samples.tobytes())
    return 0


def _show(options: argparse.Namespace) -> int:
    vag: Vag = read_vag(options.input.read_bytes())
    flags: bytes = vag.data[1::BLOCK_BYTES]
    print(f"name   {vag.name}")
    print(f"rate   {vag.rate}")
    print(f"length {len(flags) * BLOCK_SAMPLES / vag.rate:.3f} s in {len(flags)} blocks")
    starts: list[int] = [at for at, flag in enumerate(flags) if flag & FLAG_START]
    ends: list[int] = [at for at, flag in enumerate(flags) if flag & FLAG_END]
    if ends and flags[ends[0]] & FLAG_REPEAT:
        print(f"loop   block {starts[0] if starts else 'unknown'} to {ends[0]}")
    return 0


def main(arguments: Sequence[str] | None = None) -> int:
    options: argparse.Namespace = _parser().parse_args(arguments)
    commands: dict[str, Callable[[argparse.Namespace], int]] = {"encode": _encode, "decode": _decode, "show": _show}
    try:
        return commands[options.command](options)
    except (OSError, ValueError, wave.Error, EOFError) as error:
        print(f"ps-adpcm: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
