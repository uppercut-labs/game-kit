"""The ps2-save-icon command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from .check import folder_problems
from .icon_sys import IconSys, read_icon_sys, write_icon_sys
from .model import CORNER_LIMIT, IconModel, read_icon_model
from .preview import png_bytes, render


def _parser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="ps2-save-icon",
        description="Write, check, describe and draw the icon files of a PlayStation 2 save.",
        epilog="Exit status: 0 done, 1 the check found a problem, 2 the command or a file could not be used.",
    )
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(dest="command", required=True)
    title: argparse.ArgumentParser = commands.add_parser("title", help="write an icon.sys with neutral lights")
    title.add_argument("title", help="the save's title; write \\n for the line break, or leave it to be found")
    title.add_argument("model", help="the icon model's file name on the card")
    title.add_argument("output", type=Path)
    title.add_argument("--copy", help="another model to show while the save is copied")
    title.add_argument("--delete", help="another model to show while the save is deleted")
    check: argparse.ArgumentParser = commands.add_parser("check", help="check a folder's icon.sys and its models")
    check.add_argument("folder", type=Path)
    check.add_argument("--corner-limit", type=int, default=CORNER_LIMIT)
    show: argparse.ArgumentParser = commands.add_parser("show", help="say what an icon.sys or a model holds")
    show.add_argument("file", type=Path)
    preview: argparse.ArgumentParser = commands.add_parser("preview", help="draw a model to a PNG")
    preview.add_argument("model", type=Path)
    preview.add_argument("output", type=Path)
    preview.add_argument("--frame", type=float, default=0.0)
    preview.add_argument("--turn", type=float, default=0.0, help="degrees")
    preview.add_argument("--side", type=int, default=320, help="pixels")
    return parser


def _write_title(options: argparse.Namespace) -> int:
    icon: IconSys = IconSys(
        title=options.title.replace("\\n", "\n"),
        icon=options.model,
        copy_icon=options.copy,
        delete_icon=options.delete,
    )
    options.output.write_bytes(write_icon_sys(icon))
    return 0


def _check(options: argparse.Namespace) -> int:
    problems: list[str] = folder_problems(options.folder, corner_limit=options.corner_limit)
    for problem in problems:
        print(f"ps2-save-icon: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"{options.folder}: the icon files are good")
    return 0


def _show(options: argparse.Namespace) -> int:
    data: bytes = options.file.read_bytes()
    if data.startswith(b"PS2D"):
        icon: IconSys = read_icon_sys(data)
        print("title   " + icon.title.replace("\n", " / "))
        print("models  " + ", ".join(dict.fromkeys(icon.model_names())))
        return 0
    model: IconModel = read_icon_model(data)
    print(f"corners {len(model.corners)} in {len(model.corners) // 3} triangles")
    print(f"shapes  {model.shape_count()}")
    print(f"loop    {model.frames} frames")
    return 0


def _preview(options: argparse.Namespace) -> int:
    model: IconModel = read_icon_model(options.model.read_bytes())
    picture: bytes = render(model, frame=options.frame, turn=options.turn, side=options.side)
    options.output.write_bytes(png_bytes(picture, options.side))
    return 0


def main(arguments: Sequence[str] | None = None) -> int:
    options: argparse.Namespace = _parser().parse_args(arguments)
    commands: dict[str, Callable[[argparse.Namespace], int]] = {
        "title": _write_title,
        "check": _check,
        "show": _show,
        "preview": _preview,
    }
    try:
        return commands[options.command](options)
    except (OSError, ValueError) as error:
        print(f"ps2-save-icon: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
