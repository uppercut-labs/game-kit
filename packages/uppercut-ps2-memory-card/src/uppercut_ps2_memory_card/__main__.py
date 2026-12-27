"""The ps2-memory-card command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path, PurePosixPath

from .card import CardCheck, MemoryCard, unformatted_card


def _moment(text: str) -> datetime:
    try:
        when: datetime = datetime.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{text!r} is not a time like 2026-05-01T12:00:00+00:00") from error
    if when.tzinfo is None:
        raise argparse.ArgumentTypeError(f"{text!r} needs a time zone, such as +00:00")
    return when


def _parser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="ps2-memory-card",
        description="Read, change, check and prepare PlayStation 2 memory card images.",
        epilog="Exit status: 0 done, 1 the check found damage, 2 the command, the card or a file could not be used.",
    )
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(dest="command", required=True)

    def command(name: str, summary: str) -> argparse.ArgumentParser:
        added: argparse.ArgumentParser = commands.add_parser(name, help=summary)
        added.add_argument("card", type=Path)
        return added

    new: argparse.ArgumentParser = command("new", "make an empty 8 MB card")
    new.add_argument("--unformatted", action="store_true", help="as it leaves the factory, for the console to format")
    new.add_argument("--time", type=_moment, help="the time to give the card, for a file that is the same each run")
    listing: argparse.ArgumentParser = command("list", "list the card, or one folder on it")
    listing.add_argument("folder", nargs="?", default="")
    extract: argparse.ArgumentParser = command("extract", "copy a file or a folder off the card")
    extract.add_argument("path")
    extract.add_argument("output", type=Path)
    add: argparse.ArgumentParser = command("add", "copy a folder of files onto the card, as one save")
    add.add_argument("folder", type=Path)
    add.add_argument("--name", help="the save's name on the card, if not the folder's")
    add.add_argument("--replace", action="store_true", help="delete a save of that name first")
    add.add_argument("--time", type=_moment, help="the time to give the files, if not now")
    remove: argparse.ArgumentParser = command("remove", "delete a file or a folder on the card")
    remove.add_argument("path")
    command("check", "check every page and every file")
    fill: argparse.ArgumentParser = command("fill", "use up space until only this many KB are free")
    fill.add_argument("kib", type=int)
    return parser


def _new(options: argparse.Namespace) -> int:
    image: bytes = unformatted_card() if options.unformatted else MemoryCard.blank(when=options.time).to_bytes()
    with options.card.open("xb") as file:
        file.write(image)
    return 0


def _list(options: argparse.Namespace) -> int:
    card: MemoryCard = MemoryCard.open(options.card)
    for entry in card.entries(options.folder):
        when: str = entry.modified.strftime("%Y-%m-%d %H:%M:%S") if entry.modified else "no time"
        size: str = "folder" if entry.is_folder else str(entry.size)
        print(f"{when}  {size:>8}  {entry.name}")
    print(f"{card.free_kib()} KB free")
    return 0


def _extract(options: argparse.Namespace) -> int:
    card: MemoryCard = MemoryCard.open(options.card)
    parent: str = str(PurePosixPath(options.path).parent)
    name: str = PurePosixPath(options.path).name
    folders: set[str] = {entry.name for entry in card.entries("" if parent == "." else parent) if entry.is_folder}
    if name not in folders:
        options.output.write_bytes(card.read(options.path))
        return 0
    files: dict[str, bytes] = card.read_folder(options.path)
    for held in files:
        # A name on a card can hold what a path on this computer would follow somewhere else.
        if Path(held).name != held or "\\" in held or ":" in held:
            raise ValueError(f"{options.path} holds a file named {held!r}, which is not safe to write here")
    options.output.mkdir(parents=True, exist_ok=True)
    for held, data in files.items():
        (options.output / held).write_bytes(data)
    return 0


def _add(options: argparse.Namespace) -> int:
    # macOS leaves files of its own in the folders it shows. They are no part of a save.
    saved: list[Path] = [file for file in sorted(options.folder.iterdir()) if not file.name.startswith((".DS_", "._"))]
    files: dict[str, bytes] = {file.name: file.read_bytes() for file in saved}
    if not files:
        raise ValueError(f"{options.folder} is empty")
    card: MemoryCard = MemoryCard.open(options.card)
    name: str = options.name or options.folder.resolve().name
    card.write_folder(name, files, replace_old=options.replace, when=options.time)
    card.save(options.card)
    return 0


def _remove(options: argparse.Namespace) -> int:
    card: MemoryCard = MemoryCard.open(options.card)
    card.remove(options.path)
    card.save(options.card)
    return 0


def _check(options: argparse.Namespace) -> int:
    result: CardCheck = MemoryCard.open(options.card).check()
    for page in result.damaged_pages:
        print(f"ps2-memory-card: page {page} does not match its check code", file=sys.stderr)
    for problem in result.problems:
        print(f"ps2-memory-card: {problem}", file=sys.stderr)
    pages: str = f"{result.pages_checked} pages" if result.pages_checked else "no check codes on this card"
    lost: str = f", {result.lost_kib} KB used by nothing" if result.lost_kib else ""
    print(f"{options.card}: {result.files} files, {pages}{lost}, {'good' if result.is_good() else 'damaged'}")
    return 0 if result.is_good() else 1


def _fill(options: argparse.Namespace) -> int:
    card: MemoryCard = MemoryCard.open(options.card)
    card.leave_free(options.kib)
    card.save(options.card)
    return 0


def main(arguments: Sequence[str] | None = None) -> int:
    options: argparse.Namespace = _parser().parse_args(arguments)
    commands: dict[str, Callable[[argparse.Namespace], int]] = {
        "new": _new,
        "list": _list,
        "extract": _extract,
        "add": _add,
        "remove": _remove,
        "check": _check,
        "fill": _fill,
    }
    try:
        return commands[options.command](options)
    except (OSError, ValueError) as error:
        print(f"ps2-memory-card: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
