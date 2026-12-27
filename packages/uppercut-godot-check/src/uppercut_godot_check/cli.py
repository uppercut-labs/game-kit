"""The godot-check command."""

from __future__ import annotations

import argparse
import dataclasses
import io
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, get_args

from uppercut_godot_toolchain import DEFAULT_VERSION, ToolchainError, find_godot, parse_release

from .check import THIRD_PARTY, TIMEOUT_SECONDS, CheckReport, check_project
from .engine import CheckError, WarningLevel
from .findings import Finding, without_allowed

EXIT_CLEAN: Final[int] = 0
EXIT_FOUND: Final[int] = 1
EXIT_NOT_CHECKED: Final[int] = 2

EPILOG: Final[str] = """\
Warnings that count as errors:
  typed    what the project's settings say, and the eight about types in any case (the default)
  project  what the project's settings say
  all      every warning that is on, and the eight about types

Exit code 0 is clean, 1 means something was found, 2 means the check could not be made or there was nothing to check.
"""


@dataclass
class Options(argparse.Namespace):
    """The command line, parsed."""

    project: Path = Path()
    version: str = DEFAULT_VERSION
    godot: str | None = None
    warnings: WarningLevel = "typed"
    skip: list[str] = field(default_factory=list)
    addons: bool = False
    allow: list[re.Pattern[str]] = field(default_factory=list)
    timeout: float = TIMEOUT_SECONDS
    json: bool = False


def _parser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="godot-check",
        description="Import a Godot project, compile every script, load every scene and resource, and follow every path and UID.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("project", nargs="?", type=Path, default=Path(), metavar="PROJECT", help="the folder with project.godot (default: this one)")
    parser.add_argument("--version", default=DEFAULT_VERSION, help="the Godot release the project is pinned to (default %(default)s)")
    parser.add_argument("--godot", metavar="PROGRAM", help="the Godot to use, instead of $GODOT or the first one found")
    parser.add_argument("--warnings", choices=get_args(WarningLevel), default="typed", help="which warnings are errors, see below")
    parser.add_argument("--skip", action="append", default=[], metavar="FOLDER", help="a folder whose scripts and resources are not yours, besides addons")
    parser.add_argument("--addons", action="store_true", help="check res://addons too")
    parser.add_argument("--allow", action="append", type=re.compile, default=[], metavar="REGEX", help="a finding, as printed, that is all right")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS, metavar="SECONDS", help="the limit for each run of Godot (default %(default)g)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def _count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def _print(report: CheckReport, findings: Sequence[Finding], as_json: bool) -> None:
    if as_json:
        listed: list[dict[str, object]] = [dataclasses.asdict(finding) for finding in findings]
        print(json.dumps({"scripts": report.scripts, "resources": report.resources, "findings": listed}, indent=2))
        return
    for finding in findings:
        print(finding)
    accepted: int = len(report.findings) - len(findings)
    looked_at: str = f"{_count(report.scripts, 'script')}, {_count(report.resources, 'scene or resource', 'scenes and resources')}"
    print(f"godot-check: {looked_at}, {_count(len(findings), 'finding')}{f', {accepted} allowed' if accepted else ''}")


def main(arguments: Sequence[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A Windows pipe often has no code for a letter in a file's name, and printing it would end the check.
        sys.stdout.reconfigure(errors="backslashreplace")
    options: Options = _parser().parse_args(arguments, namespace=Options())
    try:
        program: Path = find_godot(parse_release(options.version), options.godot)
        report: CheckReport = check_project(
            program,
            options.project,
            skipped=[*([] if options.addons else THIRD_PARTY), *options.skip],
            warnings=options.warnings,
            timeout_seconds=options.timeout,
        )
    except (CheckError, ToolchainError, OSError) as error:
        print(f"godot-check: {error}", file=sys.stderr)
        return EXIT_NOT_CHECKED
    findings: list[Finding] = without_allowed(report.findings, options.allow)
    _print(report, findings, options.json)
    return EXIT_FOUND if findings else EXIT_CLEAN
