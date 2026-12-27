"""Running Godot, and saying whether the run went well, which its exit code alone does not."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Final

from .errors import ToolchainError
from .find import godot_version
from .folders import prepare_user_folder
from .releases import Release, parse_release

PROJECT_FILE: Final[str] = "project.godot"
VERSION_START: Final[re.Pattern[str]] = re.compile(r"(\d+\.\d+(?:\.\d+)?\.[a-z]+\d*)")
ANSI_CODES: Final[re.Pattern[str]] = re.compile(r"\x1b\[[0-9;]*m")
# SCRIPT ERROR, SHADER ERROR and plain ERROR, which is also how push_error() prints. Not only at the start of a line:
# after printraw("loading...") the error goes on in the same one.
ERROR_LINE: Final[re.Pattern[str]] = re.compile(r"(?<!_)ERROR: ")
SHOWN_ERRORS: Final[int] = 20
QUIET_SECONDS: Final[float] = 1.0
"""Once Godot has ended, its last lines are there well within this."""
LAST_ROUNDS: Final[int] = 5
REMOVE_TRIES: Final[int] = 25
REMOVE_SECONDS: Final[float] = 0.2


@dataclass(frozen=True)
class GodotRun:
    """One finished run. ``output`` is what it printed, both streams in order, without color codes."""

    exit_code: int
    output: str
    timed_out: bool = False


def _release_of(program: Path) -> Release:
    version: str = godot_version(program)
    match: re.Match[str] | None = VERSION_START.match(version)
    if match is None:
        raise ToolchainError(f"{program} does not answer --version as Godot does")
    return parse_release(match.group(1))


def _stop(process: subprocess.Popen[str]) -> None:
    """Ends the run and everything it started. The Windows console program is only a parent of the real one."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def _remove_folder(folder: Path) -> None:
    """Deletes a run's folder. On Windows a Godot that was just stopped holds its log for a moment longer."""
    for _ in range(REMOVE_TRIES):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(REMOVE_SECONDS)


@contextlib.contextmanager
def own_user_folder(program: Path, folder: Path | None = None) -> Iterator[dict[str, str]]:
    """The variables that give a run ``folder`` for ``user://`` and the editor's settings.

    Without ``folder`` it is a new one that is deleted when the block ends.
    """
    release: Release = _release_of(program)
    if folder is not None:
        yield prepare_user_folder(folder, release)
        return
    scratch: Path = Path(tempfile.mkdtemp(prefix="godot-user-"))
    try:
        yield prepare_user_folder(scratch, release)
    finally:
        _remove_folder(scratch)


def _printable(text: str) -> str:
    """The text as this program's output can take it. A Windows pipe often has no code for a letter Godot prints."""
    encoding: str = sys.stdout.encoding or "utf-8"
    return text.encode(encoding, errors="backslashreplace").decode(encoding)


class _Reader(threading.Thread):
    """Collects what a run prints, so that the run itself can be waited for with a limit.

    A program that Godot started and left behind keeps the pipe open, and reading to its end would wait for that one.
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
            self.lines.append(line)
            if self._echo and self.failure is None:
                self.is_echoing = True
                try:
                    sys.stdout.write(_printable(line))
                    sys.stdout.flush()
                except OSError as error:  # Nobody reads this program's output any more.
                    self.failure = error
                    _stop(self._process)
                self.is_echoing = False

    def finish(self) -> str:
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
        return ANSI_CODES.sub("", "".join(self.lines))


def run_godot(
    program: Path,
    arguments: Sequence[str],
    *,
    project: Path | None = None,
    headless: bool = False,
    environment: Mapping[str, str] | None = None,
    timeout_seconds: float | None = None,
    echo: bool = False,
) -> GodotRun:
    """Runs Godot to its end. With ``echo`` its output also goes to this program's own, line by line."""
    command: list[str] = [str(program)]
    if headless:
        command.append("--headless")
    if project is not None:
        if not (project / PROJECT_FILE).is_file():
            raise ToolchainError(f"{project} has no {PROJECT_FILE}")
        command += ["--path", str(project.absolute())]
    process: subprocess.Popen[str] = subprocess.Popen(
        [*command, *arguments],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, **(environment or {})},
        start_new_session=sys.platform != "win32",
    )
    timed_out: bool = False
    try:
        if process.stdout is None:
            raise ToolchainError("Godot started without an output to read")
        reader: _Reader = _Reader(process, process.stdout, echo)
        reader.start()
        try:
            process.wait(timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
    finally:
        _stop(process)
        exit_code: int = process.wait()
    return GodotRun(exit_code, reader.finish(), timed_out)


def import_project(program: Path, project: Path, *, environment: Mapping[str, str] | None = None, timeout_seconds: float | None = None) -> GodotRun:
    """Imports the project's assets and class names, and returns the run to judge.

    The first import of a fresh checkout reports things as missing that it is about to import itself. So when it prints
    an error, it runs once more, and the second one counts.
    """
    first: GodotRun = run_godot(program, ["--import"], project=project, headless=True, environment=environment, timeout_seconds=timeout_seconds)
    if first.timed_out or not run_problems(first):
        return first
    return run_godot(program, ["--import"], project=project, headless=True, environment=environment, timeout_seconds=timeout_seconds)


def error_lines(output: str, allowed: Sequence[re.Pattern[str]] = ()) -> list[str]:
    """The lines on which the engine, a script or ``push_error`` reported an error."""
    return [line.strip() for line in output.splitlines() if ERROR_LINE.search(line) and not any(pattern.search(line) for pattern in allowed)]


def run_problems(run: GodotRun, *, marker: str | None = None, errors: bool = True, allowed: Sequence[re.Pattern[str]] = ()) -> list[str]:
    """Why a run did not go well, or nothing when it did.

    Godot can answer 0 after a script error, and a script that was cut short never says so itself. So a run that has to
    prove something prints ``marker`` at the start of a line as its last act, and must print no errors.
    """
    problems: list[str] = []
    if run.timed_out:
        problems.append("it was stopped at the time limit")
    elif run.exit_code != 0:
        problems.append(f"it exited with {run.exit_code}")
    if marker is not None and not any(line.startswith(marker) for line in run.output.splitlines()):
        problems.append(f"it never printed {marker!r}")
    if errors:
        found: list[str] = error_lines(run.output, allowed)
        problems += found[:SHOWN_ERRORS]
        if len(found) > SHOWN_ERRORS:
            problems.append(f"and {len(found) - SHOWN_ERRORS} more error lines")
    return problems
