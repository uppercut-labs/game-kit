"""``decomp-progress``: count what a matching decompilation has proved, and keep the numbers it shows true."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from .census import CensusColumns, count_census, read_census, read_matched
from .counts import Progress, ProgressError
from .objdiff import read_objdiff_report
from .outputs import badge_json, progress_json, stale_files, summary_markdown, summary_text, write_files

EXIT_OK: Final[int] = 0
EXIT_STALE: Final[int] = 1
EXIT_UNUSABLE: Final[int] = 2


def _parser() -> argparse.ArgumentParser:
    shared: argparse.ArgumentParser = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--out", type=Path, metavar="FILE", help="write the counts as JSON")
    shared.add_argument("--badge", type=Path, metavar="FILE", help="write a shields.io badge with the share of bytes")
    shared.add_argument("--badge-label", default="matched code", metavar="TEXT")
    shared.add_argument("--badge-group", metavar="GROUP", help="make the badge of one group (default: everything)")
    shared.add_argument("--markdown", action="store_true", help="print a Markdown table")
    shared.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 when --out or --badge is not what it should be"
    )

    parser: argparse.ArgumentParser = argparse.ArgumentParser(prog="decomp-progress", description=__doc__)
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(dest="command", required=True)

    census: argparse.ArgumentParser = commands.add_parser(
        "census", parents=[shared], help="count from a table of every function and the list a build proved"
    )
    census.add_argument("census", type=Path, help="a CSV file with one row for each function of the original")
    census.add_argument("--matched", type=Path, required=True, metavar="FILE", help="a .csv, .txt or .json list")
    census.add_argument("--id-column", default="name", metavar="COLUMN", help="names a function (default: name)")
    census.add_argument("--size-column", default="size", metavar="COLUMN", help="its bytes (default: size)")
    census.add_argument("--file-column", metavar="COLUMN", help="its source file")
    census.add_argument("--group-column", metavar="COLUMN", help="the group it is counted in as well")
    census.add_argument("--matched-column", metavar="COLUMN", help="for a .csv list (default: --id-column)")
    census.add_argument("--matched-field", metavar="FIELD", help="for a .json object: where the list is")
    census.add_argument(
        "--requires", action="append", default=[], metavar="FIELD", help="for a .json object: this must be true"
    )

    objdiff: argparse.ArgumentParser = commands.add_parser(
        "objdiff", parents=[shared], help="take the counts from an objdiff report"
    )
    objdiff.add_argument("report", type=Path, help="what objdiff-cli report generate wrote, in JSON")
    return parser


def _same_file(first: Path, second: Path) -> bool:
    if first.exists() and second.exists():
        return first.samefile(second)
    return first.resolve() == second.resolve()


def _refuse_mixed_up_files(args: argparse.Namespace) -> None:
    """Raise ``ProgressError`` when one file is named for two things, which would lose it or count it as proof."""
    inputs: list[Path] = [args.report] if args.command == "objdiff" else [args.census, args.matched]
    outputs: list[Path] = [path for path in (args.out, args.badge) if path]
    for output in outputs:
        for source in inputs:
            if _same_file(output, source):
                raise ProgressError(f"{output} is what the counts are read from; name another file to write")
    if len(outputs) == 2 and _same_file(*outputs):
        raise ProgressError(f"--out and --badge both name {args.out}")
    if len(inputs) == 2 and _same_file(*inputs):
        raise ProgressError(f"--matched names the census itself, and {args.census} does not say what a build proved")


def _count(args: argparse.Namespace) -> Progress:
    if args.command == "objdiff":
        return read_objdiff_report(args.report)
    columns: CensusColumns = CensusColumns(args.id_column, args.size_column, args.file_column, args.group_column)
    matched: frozenset[str] = read_matched(
        args.matched, column=args.matched_column or args.id_column, field=args.matched_field, requires=args.requires
    )
    return count_census(read_census(args.census, columns), matched)


def _run(args: argparse.Namespace) -> int:
    _refuse_mixed_up_files(args)
    progress: Progress = _count(args)
    files: dict[Path, str] = {}
    if args.out:
        files[args.out] = progress_json(progress)
    if args.badge:
        files[args.badge] = badge_json(progress.part(args.badge_group), args.badge_label)
    print(summary_markdown(progress) if args.markdown else summary_text(progress), end="")
    if not args.check:
        write_files(files)
        return EXIT_OK
    stale: list[Path] = stale_files(files)
    for path in stale:
        print(f"decomp-progress: {path} is out of date; run the same command without --check", file=sys.stderr)
    return EXIT_STALE if stale else EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return its exit code: 0, 1 when a checked file is out of date, 2 when there is no
    honest count to give."""
    parser: argparse.ArgumentParser = _parser()
    args: argparse.Namespace = parser.parse_args(argv)
    if args.check and not (args.out or args.badge):
        parser.error("--check needs --out or --badge, or there is nothing to check")
    try:
        return _run(args)
    except ProgressError as error:
        print(f"decomp-progress: {error}", file=sys.stderr)
    except OSError as error:
        print(f"decomp-progress: {error.filename}: {error.strerror}", file=sys.stderr)
    return EXIT_UNUSABLE
