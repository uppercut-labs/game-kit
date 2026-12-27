#!/usr/bin/env python3
"""Run a Godot project's tests, with an exit code that can be trusted.

    python3 addons/uppercut_test/run_tests.py [--only TEXT] [--full]

It imports the project, runs run_tests.gd beside this file without a window and with a user:// folder of its own, and
passes only when every one of these holds:

- Godot exits with 0 before the time limit
- run_tests.gd got to its end and says that at least one test ran and none failed
- the engine reported no error before the first test or after the last one. During the tests, run_tests.gd counts them

Exit code 0 is a pass, 1 is a failed or unfinished run, 2 is a run that could not start.

Needs only Python 3.9 or later. Godot is --godot, else $GODOT, else godot or godot4 on PATH.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import IO, Final

VERSION: Final[str] = "1.0.0"
RUNNER: Final[str] = "run_tests.gd"
PROJECT_FILE: Final[str] = "project.godot"
STARTED_MARKER: Final[str] = "TESTS_STARTED"
FAILED_MARKER: Final[str] = "TESTS_FAILED"
PASSED_LINE: Final[re.Pattern[str]] = re.compile(r"^TESTS_PASSED tests=[1-9]\d* ")
# Not only at the start of a line: after printraw("loading...") an error goes on in the same one.
ERROR_LINE: Final[re.Pattern[str]] = re.compile(r"(?<!_)ERROR: ")
ANSI_CODES: Final[re.Pattern[str]] = re.compile(r"\x1b\[[0-9;]*m")
TIMEOUT_SECONDS: Final[float] = 900.0
# Once Godot has ended, its last lines are there well within one of these.
QUIET_SECONDS: Final[float] = 1.0
LAST_ROUNDS: Final[int] = 5
REMOVE_TRIES: Final[int] = 25
REMOVE_SECONDS: Final[float] = 0.2
EXIT_PASSED: Final[int] = 0
EXIT_FAILED: Final[int] = 1
EXIT_NOT_RUN: Final[int] = 2


class NotRunError(Exception):
    """The tests could not be started."""


class Options(argparse.Namespace):
    """The command line, parsed."""

    project: Path | None = None
    godot: str | None = None
    timeout: float = TIMEOUT_SECONDS
    only: str | None = None
    full: bool = False
    time_limit: float | None = None
    allow_error: list[re.Pattern[str]]
    no_import: bool = False


def _find_project(start: Path) -> Path:
    for folder in (start, *start.parents):
        if (folder / PROJECT_FILE).is_file():
            return folder
    raise NotRunError(f"no {PROJECT_FILE} in {start} or above it")


def _find_godot(chosen: str | None) -> str:
    named: str | None = chosen or os.environ.get("GODOT")
    for name in [named] if named else ["godot", "godot4"]:
        found: str | None = shutil.which(name)
        if found is not None:
            # Godot looks for some of its files beside the program, so a link to it is followed.
            return str(Path(found).resolve())
    raise NotRunError(f"{named} is not a program" if named else "Godot not found. Put it on PATH, set GODOT or pass --godot")


def _own_user_folder(folder: Path) -> dict[str, str]:
    """The variables that keep user:// and the editor's settings inside ``folder``, so a test never meets real saves."""
    if sys.platform == "win32":
        return {"APPDATA": str(folder / "roaming"), "LOCALAPPDATA": str(folder / "local")}
    if sys.platform == "darwin":
        return {"HOME": str(folder)}
    return {"XDG_DATA_HOME": str(folder / "data"), "XDG_CONFIG_HOME": str(folder / "config"), "XDG_CACHE_HOME": str(folder / "cache")}


def _stop(process: subprocess.Popen[str]) -> None:
    """Ends Godot and what it started. On Windows the console program is only the parent of the real one."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return


def _printable(text: str) -> str:
    """The text as this program's output can take it. A Windows pipe often has no code for a letter Godot prints."""
    encoding: str = sys.stdout.encoding or "utf-8"
    return text.encode(encoding, errors="backslashreplace").decode(encoding)


class _Reader(threading.Thread):
    """Collects what Godot prints, so that Godot itself can be waited for with a limit.

    A program that a test started and left behind keeps the pipe open, and reading to its end would wait for that one.
    """

    def __init__(self, process: subprocess.Popen[str], stream: IO[str], echo: bool) -> None:
        super().__init__(daemon=True)
        self.lines: list[str] = []
        self.failure: OSError | None = None
        self.is_echoing: bool = False
        self._process: subprocess.Popen[str] = process
        self._stream: IO[str] = stream
        self._echo: bool = echo

    def run(self) -> None:
        for line in self._stream:
            self.lines.append(ANSI_CODES.sub("", line).rstrip("\n"))
            if self._echo and self.failure is None:
                self.is_echoing = True
                try:
                    print(_printable(line), end="", flush=True)
                except OSError as error:  # Nobody reads this program's output any more.
                    self.failure = error
                    _stop(self._process)
                self.is_echoing = False

    def finish(self) -> list[str]:
        """Everything Godot printed. What a program it left behind still prints is waited for only a little."""
        seen: int = -1
        rounds: int = 0
        while self.is_alive() and rounds < LAST_ROUNDS and (self.is_echoing or len(self.lines) > seen):
            seen = len(self.lines)
            if not self.is_echoing:  # Whoever reads this program's output may take their time.
                rounds += 1
            self.join(QUIET_SECONDS)
        if self.failure is not None:
            raise self.failure
        return list(self.lines)


def _run(command: Sequence[str], environment: dict[str, str], timeout: float, echo: bool) -> tuple[int | None, list[str]]:
    """The exit code and the printed lines. The exit code is None when the time ran out."""
    process: subprocess.Popen[str] = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, **environment},
        start_new_session=sys.platform != "win32",
    )
    has_expired: bool = False
    try:
        if process.stdout is None:
            raise NotRunError("Godot started without an output to read")
        reader: _Reader = _Reader(process, process.stdout, echo)
        reader.start()
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            has_expired = True
    finally:
        _stop(process)
        exit_code: int = process.wait()
    return (None if has_expired else exit_code), reader.finish()


def _remove_folder(folder: Path) -> None:
    """Deletes a run's folder. On Windows a Godot that was just stopped holds its log for a moment longer."""
    for _ in range(REMOVE_TRIES):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(REMOVE_SECONDS)


def _outside_the_tests(lines: Sequence[str]) -> list[str]:
    """What was printed before the first test and after the runner's verdict."""
    started: int = next((number for number, line in enumerate(lines) if line == STARTED_MARKER), len(lines))
    ended: int = next((number for number, line in enumerate(lines) if PASSED_LINE.match(line)), len(lines))
    return [*lines[:started], *lines[ended + 1 :]]


def _problems(exit_code: int | None, lines: Sequence[str], allowed: Sequence[re.Pattern[str]]) -> list[str]:
    problems: list[str] = []
    if exit_code is None:
        problems.append("stopped at the time limit")
    elif exit_code != 0:
        problems.append(f"Godot exited with {exit_code}")
    if any(line.startswith(FAILED_MARKER) for line in lines):
        return ["the runner reported failures"]
    if not any(PASSED_LINE.match(line) for line in lines):
        problems.append("the runner did not get to its end")
    for line in _outside_the_tests(lines):
        if ERROR_LINE.search(line) and not any(pattern.search(line) for pattern in allowed):
            problems.append(f"outside the tests: {line.strip()}")
    return problems


def _parse(arguments: Sequence[str] | None) -> Options:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="run_tests.py",
        description="Run a Godot project's tests, with an exit code that can be trusted.",
        epilog="Exit code 0 is a pass, 1 a failed or unfinished run, 2 a run that could not start.",
    )
    parser.add_argument("--project", type=Path, metavar="DIR", help="the folder with project.godot (default: the one this file is in)")
    parser.add_argument("--godot", metavar="PROGRAM", help="the Godot to use, instead of $GODOT or the one on PATH")
    parser.add_argument("--only", metavar="TEXT", help='run the tests whose "file.gd test_name" contains TEXT')
    parser.add_argument("--full", action="store_true", help="tell the tests that can run much longer to do so")
    parser.add_argument("--time-limit", type=float, metavar="SECONDS", help="how long one test may wait (default 60, 0 for no limit)")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS, metavar="SECONDS", help="how long the whole run may take (default 900)")
    parser.add_argument("--allow-error", action="append", type=re.compile, default=[], metavar="REGEX", help="an error outside the tests that is all right")
    parser.add_argument("--no-import", action="store_true", help="skip the import, when nothing was added since the last one")
    parser.add_argument("--version", action="version", version=VERSION)
    return parser.parse_args(arguments, namespace=Options())


def _runner_arguments(options: Options) -> list[str]:
    arguments: list[str] = []
    if options.only is not None:
        arguments.append(f"--only={options.only}")
    if options.full:
        arguments.append("--full")
    if options.time_limit is not None:
        arguments.append(f"--time-limit={options.time_limit}")
    return arguments


def run(options: Options) -> int:
    """Runs the tests and returns the exit code."""
    here: Path = Path(__file__).resolve().parent
    project: Path = _find_project((options.project or here).resolve())
    if project not in here.parents:
        raise NotRunError(f"{here} is not inside {project}, so Godot could not load {RUNNER} from it")
    command: list[str] = [_find_godot(options.godot), "--headless", "--path", str(project)]
    script: str = f"res://{(here / RUNNER).relative_to(project).as_posix()}"
    scratch: str = tempfile.mkdtemp(prefix="godot-tests-")
    try:
        environment: dict[str, str] = _own_user_folder(Path(scratch))
        if not options.no_import:
            # Class names and assets have to be known before a script that uses them can load.
            imported, import_lines = _run([*command, "--import"], environment, options.timeout, echo=False)
            if imported != 0:
                print(_printable("\n".join(import_lines)))
                raise NotRunError(f"the import {'took too long' if imported is None else f'exited with {imported}'}")
        exit_code, lines = _run([*command, "--script", script, "--", *_runner_arguments(options)], environment, options.timeout, echo=True)
    finally:
        _remove_folder(Path(scratch))
    problems: list[str] = _problems(exit_code, lines, options.allow_error)
    for problem in problems:
        print(f"run_tests: failed: {problem}", file=sys.stderr)
    return EXIT_FAILED if problems else EXIT_PASSED


def main(arguments: Sequence[str] | None = None) -> int:
    options: Options = _parse(arguments)
    try:
        return run(options)
    except (NotRunError, OSError) as error:
        print(f"run_tests: {error}", file=sys.stderr)
        return EXIT_NOT_RUN


if __name__ == "__main__":
    sys.exit(main())
