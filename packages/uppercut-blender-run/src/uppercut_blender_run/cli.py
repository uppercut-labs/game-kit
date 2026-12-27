"""`blender-run [options] script.py [-- arguments for the script]`."""

import argparse
import signal
import sys
from collections.abc import Sequence
from pathlib import Path
from types import FrameType
from typing import Final, NoReturn

from .launcher import Blender, BlenderRun, BlenderRunError, find_blender, run_script

ARGUMENT_MARK: Final[str] = "--"
FAILED: Final[int] = 1
TIMED_OUT: Final[int] = 124
NOT_STARTED: Final[int] = 125
SIGNALLED: Final[int] = 128

EXIT_CODES: Final[str] = """exit codes:
  0      the script ran to its end, no error was hidden and every --output is there
  1      the script raised an error, or exited 0 without having worked (the reason is on stderr)
  124    stopped by --timeout
  125    not started: no Blender that fits, no such script, or wrong options
  128+n  ended by signal n
  other  what the script gave sys.exit"""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(NOT_STARTED, f"{self.prog}: {message}\n")


def main(argv: Sequence[str] | None = None) -> int:
    words: list[str] = list(sys.argv[1:] if argv is None else argv)
    split: int = words.index(ARGUMENT_MARK) if ARGUMENT_MARK in words else len(words)
    parser: argparse.ArgumentParser = _parser()
    options: argparse.Namespace = parser.parse_args(words[:split])
    if options.script is None and not options.which:
        parser.error("name the script to run")
    if options.script is not None and options.which:
        parser.error("--which takes no script")
    # Asked this way round, because nothing is ever later than a limit that is not a number.
    if options.timeout is not None and not options.timeout > 0:
        parser.error("--timeout must be more than 0")
    signal.signal(signal.SIGTERM, _stop)
    try:
        blender: Blender = find_blender(options.blender, options.version)
        if options.which:
            print(f"{blender.version} {blender.path}")
            return 0
        finished: BlenderRun = run_script(
            options.script,
            words[split + 1 :],
            blender=blender,
            blend=options.blend,
            outputs=options.output,
            timeout=options.timeout,
            allow_traceback=options.allow_traceback,
            echo=True,
        )
    except (BlenderRunError, FileNotFoundError, ValueError) as error:
        print(f"blender-run: {error}", file=sys.stderr)
        return NOT_STARTED
    except KeyboardInterrupt:
        return SIGNALLED + signal.SIGINT
    if finished.problem is not None:
        print(f"blender-run: {finished.problem}", file=sys.stderr)
    return _exit_code(finished)


def _parser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = _Parser(
        prog="blender-run",
        description="Run a Python script in Blender with no window, and fail when it failed.",
        epilog=EXIT_CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="%(prog)s [options] script.py [-- arguments for the script]",
        allow_abbrev=False,
    )
    parser.add_argument("script", nargs="?", type=Path)
    parser.add_argument("--blender", metavar="PATH", help="which Blender (default: $BLENDER, $BLENDER_BIN, or look)")
    parser.add_argument("--version", metavar="V", help="5.2.2 for exactly that, 5.2 for any 5.2, or '>=5.2'")
    parser.add_argument("--blend", metavar="FILE", type=Path, help="open this .blend first")
    parser.add_argument(
        "--output",
        metavar="PATH",
        action="append",
        default=[],
        type=Path,
        help="a file or folder the script must write; repeat it for more",
    )
    parser.add_argument("--timeout", metavar="SECONDS", type=float, help="stop Blender after this long")
    parser.add_argument(
        "--allow-traceback", action="store_true", help="do not fail for a Python traceback when Blender exits 0"
    )
    parser.add_argument("--which", action="store_true", help="print the version and path of the Blender to be used")
    return parser


def _stop(signal_number: int, _frame: FrameType | None) -> None:
    raise SystemExit(SIGNALLED + signal_number)


def _exit_code(finished: BlenderRun) -> int:
    if finished.stop_reason == "timeout":
        return TIMED_OUT
    if finished.exit_code < 0:
        return SIGNALLED - finished.exit_code
    if finished.problem is not None and finished.exit_code == 0:
        return FAILED
    return finished.exit_code
