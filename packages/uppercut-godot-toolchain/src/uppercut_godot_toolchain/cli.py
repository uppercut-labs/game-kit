"""The godot-toolchain command."""

from __future__ import annotations

import argparse
import contextlib
import re
import signal
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import Final

from .errors import ChecksumError, DownloadError, NotFoundError, ToolchainError
from .find import find_godot
from .install import install_editor, install_templates, link_program
from .releases import DEFAULT_VERSION, Release, parse_release
from .run import GodotRun, import_project, own_user_folder, run_godot, run_problems

EXIT_OK: Final[int] = 0
EXIT_NO: Final[int] = 1
EXIT_USAGE: Final[int] = 2
EXIT_DOWNLOAD: Final[int] = 3
EXIT_INTERRUPTED: Final[int] = 130
CLASS_CACHE: Final[str] = ".godot/global_script_class_cache.cfg"

EPILOG: Final[str] = """\
Exit code 0 is done. 1 means no: a wrong checksum, no such Godot here, or a run that did not prove what it had to.
2 means wrong use or something in the way, and 3 that a download failed. `run` without --marker or --no-errors exits
with Godot's own code.
"""


@dataclass
class Options(argparse.Namespace):
    """The command line, parsed."""

    command: str = ""
    version: str = DEFAULT_VERSION
    godot: str | None = None
    templates: list[str] = field(default_factory=list)
    dir: Path | None = None
    link: Path | None = None
    project: Path = Path()
    headless: bool = False
    import_first: bool = False
    own_user_folder: bool = False
    user_folder: Path | None = None
    timeout: float | None = None
    marker: str | None = None
    no_errors: bool = False
    allow_error: list[re.Pattern[str]] = field(default_factory=list)


def _comma_list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _parser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="godot-toolchain",
        description="Get a pinned Godot, find one that is installed, and run a project with it.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(dest="command", required=True)
    version: argparse.ArgumentParser = argparse.ArgumentParser(add_help=False)
    version.add_argument("--version", default=DEFAULT_VERSION, help="the Godot release, such as 4.7.2 or 4.8-beta1 (default %(default)s)")
    program: argparse.ArgumentParser = argparse.ArgumentParser(add_help=False)
    program.add_argument("--godot", metavar="PROGRAM", help="the Godot to use, instead of $GODOT or the first one found")

    install: argparse.ArgumentParser = commands.add_parser("install", parents=[version], help="download what is missing and print the program's path")
    install.add_argument(
        "--templates", type=_comma_list, default=[], metavar="LIST", help="also export templates: all, or names such as linux,windows/x86_64,web"
    )
    install.add_argument("--dir", type=Path, help="install the editor below this folder, even if there is one elsewhere")
    install.add_argument("--link", type=Path, metavar="FILE", help="also make a link to the program, such as ~/.local/bin/godot")

    commands.add_parser("find", parents=[version, program], help="print the path of an installed Godot of that release")

    run: argparse.ArgumentParser = commands.add_parser(
        "run",
        parents=[version, program],
        help="run a project",
        epilog="What follows -- goes to Godot as it is.",
        usage="%(prog)s [options] [-- GODOT ARGUMENTS]",
    )
    run.add_argument("--project", type=Path, default=Path(), metavar="DIR", help="the folder with project.godot (default: this one)")
    run.add_argument("--headless", action="store_true", help="without a window")
    run.add_argument("--import", dest="import_first", action="store_true", help="import the project first if that was never done")
    folder: argparse._MutuallyExclusiveGroup = run.add_mutually_exclusive_group()
    folder.add_argument("--own-user-folder", action="store_true", help="give the run a new user:// and settings folder, deleted afterwards")
    folder.add_argument("--user-folder", type=Path, metavar="DIR", help="give the run this folder for user:// and settings, and keep it")
    run.add_argument("--timeout", type=float, metavar="SECONDS", help="stop the run after this long")
    run.add_argument("--marker", metavar="TEXT", help="fail unless a line starts with TEXT and there are no error lines")
    run.add_argument("--no-errors", action="store_true", help="fail when an error line is printed, whatever the exit code")
    run.add_argument("--allow-error", action="append", type=re.compile, default=[], metavar="REGEX", help="an error line that is all right")
    return parser


def _say(text: str) -> None:
    print(f"godot-toolchain: {text}", file=sys.stderr)


def _install(options: Options, release: Release) -> int:
    program: Path
    if options.dir is not None:
        program = install_editor(release, options.dir)
    else:
        try:
            program = find_godot(release)
        except NotFoundError:
            _say(f"getting Godot {release.tag}")
            program = install_editor(release)
    if options.templates:
        _say(f"export templates are in {install_templates(release, options.templates)}")
    if options.link is not None:
        link_program(program, options.link.expanduser())
    print(program)
    return EXIT_OK


def _run(options: Options, release: Release, arguments: Sequence[str]) -> int:
    program: Path = find_godot(release, options.godot)
    judged: bool = options.marker is not None or options.no_errors
    folder: contextlib.AbstractContextManager[dict[str, str]] = contextlib.nullcontext({})
    if options.own_user_folder or options.user_folder is not None:
        folder = own_user_folder(program, options.user_folder)
    with folder as environment:
        if options.import_first and not (options.project / CLASS_CACHE).is_file():
            imported: GodotRun = import_project(program, options.project, environment=environment, timeout_seconds=options.timeout)
            blemishes: list[str] = run_problems(imported, allowed=options.allow_error)
            for blemish in blemishes:
                _say(f"import: {blemish}")
            if imported.exit_code != 0 or (judged and blemishes):
                return EXIT_NO
        run: GodotRun = run_godot(
            program,
            arguments,
            project=options.project,
            headless=options.headless,
            environment=environment,
            timeout_seconds=options.timeout,
            echo=True,
        )
    if not judged and not run.timed_out:
        return run.exit_code
    problems: list[str] = run_problems(run, marker=options.marker, errors=judged, allowed=options.allow_error)
    for problem in problems:
        _say(f"failed: {problem}")
    return EXIT_NO if problems else EXIT_OK


def _dispatch(options: Options, arguments: Sequence[str]) -> int:
    release: Release = parse_release(options.version)
    match options.command:
        case "install":
            return _install(options, release)
        case "find":
            print(find_godot(release, options.godot))
            return EXIT_OK
        case _:
            return _run(options, release, arguments)


def _split(arguments: Sequence[str]) -> tuple[list[str], list[str]]:
    """This command's own arguments, and Godot's after the first ``--``."""
    if "--" not in arguments:
        return list(arguments), []
    position: int = list(arguments).index("--")
    return list(arguments[:position]), list(arguments[position + 1 :])


def _end_on_signal(number: int, _frame: FrameType | None) -> None:
    # An exception, so that the run in progress is stopped and its folder removed on the way out.
    raise SystemExit(128 + number)


def main(arguments: Sequence[str] | None = None) -> int:
    own, passed_on = _split(sys.argv[1:] if arguments is None else arguments)
    parser: argparse.ArgumentParser = _parser()
    options: Options = parser.parse_args(own, namespace=Options())
    if passed_on and options.command != "run":
        parser.error("only run takes arguments after --")
    previous: Callable[[int, FrameType | None], object] | int | None = signal.signal(signal.SIGTERM, _end_on_signal)
    try:
        return _dispatch(options, passed_on)
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    except (ChecksumError, NotFoundError) as error:
        _say(str(error))
        return EXIT_NO
    except DownloadError as error:
        _say(str(error))
        return EXIT_DOWNLOAD
    except (ToolchainError, OSError) as error:
        _say(str(error))
        return EXIT_USAGE
    finally:
        signal.signal(signal.SIGTERM, previous)
