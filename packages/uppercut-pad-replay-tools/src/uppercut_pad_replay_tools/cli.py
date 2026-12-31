"""Command line: check a replay file the way the game port's reader will, and turn an old one into the format of today."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from ._buttons import DEFAULT_BUTTONS
from ._controls import DEFAULT_MAX_EVENTS, DEFAULT_SLOTS, MAX_SLOTS
from ._event import ReplayError
from ._replay import controls_used, convert_replay, parse_replay, read_replay


def _add_limits(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--slots", type=int, default=DEFAULT_SLOTS, help=f"slot numbers allowed, up to {MAX_SLOTS}")
    parser.add_argument(
        "--max-events", type=int, default=DEFAULT_MAX_EVENTS, help="most events a file may hold (the reader's cap)"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uppercut-pad-replay-tools",
        description="Check a controller replay file as strictly as the pad-replay reader does, and name the controls it "
        "uses.",
        epilog="uppercut-pad-replay-tools convert OLD NEW turns a file of the older six-field lines into one of ten-field "
        "lines (convert --help).",
    )
    parser.add_argument("replay", nargs="+", help="path to a replay file, of ten-field or six-field lines")
    _add_limits(parser)
    return parser


def build_convert_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uppercut-pad-replay-tools convert",
        description="Write a replay again with every event as a ten-field line. Comments stay where they are.",
    )
    parser.add_argument("source", help="the replay to read")
    parser.add_argument("target", help="the file to write; it must not exist yet")
    parser.add_argument(
        "--button",
        action="append",
        metavar="OLD=NEW",
        help="move a button bit: OLD is the port's own bit (0x0008), NEW a default name (Start) or another bit. Once for "
        "each bit; a held bit without one is an error. Without any, the bits stay as they are.",
    )
    _add_limits(parser)
    return parser


def _button_map(pairs: Sequence[str]) -> dict[int, int]:
    found: dict[int, int] = {}
    for pair in pairs:
        old, _, new = pair.partition("=")
        try:
            found[int(old, 0)] = DEFAULT_BUTTONS.mask(new)
        except (KeyError, ValueError):
            raise ReplayError(f"--button takes OLD=NEW, such as 0x0008=Start, got {pair!r}") from None
    return found


def _convert(argv: Sequence[str]) -> int:
    parser = build_convert_parser()
    args = parser.parse_args(argv)
    try:
        text = convert_replay(
            Path(args.source).read_bytes(),
            slots=args.slots,
            max_events=args.max_events,
            buttons=_button_map(args.button) if args.button else None,
        )
        with open(args.target, "x", encoding="utf-8", errors="surrogateescape", newline="\n") as target:
            target.write(text)
    except (OSError, ReplayError) as error:
        print(f"FAIL {args.source}: {error}", file=sys.stderr)
        return 1
    events = parse_replay(text, slots=args.slots, max_events=args.max_events)
    print(f"WROTE {args.target}: {len(events)} events")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Print `PASS path: N events, last frame F, uses CONTROLS` or `FAIL path: why` for each file. Exit 0 when all pass, 1
    when a file fails, 2 for a usage error. `convert OLD NEW` writes a file instead."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["convert"]:
        return _convert(argv[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    if not 1 <= args.slots <= MAX_SLOTS or args.max_events < 1:
        parser.error(f"--slots is 1 to {MAX_SLOTS} and --max-events at least 1")
    failed = False
    for path in args.replay:
        try:
            events = read_replay(path, slots=args.slots, max_events=args.max_events)
        except (OSError, ReplayError) as error:
            print(f"FAIL {path}: {error}", file=sys.stderr)
            failed = True
        else:
            last = max((event.frame for event in events if not event.boot), default=0)
            used = " ".join(controls_used(events)) or "no control"
            print(f"PASS {path}: {len(events)} events, last frame {last}, uses {used}")
    return 1 if failed else 0
