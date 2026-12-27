"""Finding Blender, and running a script in it so that every kind of failure is noticed."""

import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as NotDoneYet
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Final, Literal, TypeAlias

from uppercut_subprocess_runner import RunResult, run

from .glb import GlbError, read_glb

BLENDER_VARIABLES: Final[tuple[str, ...]] = ("BLENDER", "BLENDER_BIN")
MAC_APPLICATIONS: Final[Path] = Path("/Applications")
MAC_BINARY: Final[Path] = Path("Blender.app/Contents/MacOS/Blender")
VERSION_TIMEOUT_SECONDS: Final[float] = 120.0
WAIT_SECONDS: Final[float] = 0.5
VERSION_LINE: Final[re.Pattern[str]] = re.compile(r"^Blender (\d+\.\d+\.\d+)\b", re.MULTILINE)
WANTED_VERSION: Final[re.Pattern[str]] = re.compile(r"(>=)?(\d+(?:\.\d+){1,2})")
TRACEBACK: Final[bytes] = b"Traceback (most recent call last):"

StopReason: TypeAlias = Literal["exited", "timeout", "cancelled"]


class BlenderRunError(RuntimeError):
    """Blender could not be started as asked."""


class BlenderNotFoundError(BlenderRunError):
    """No Blender here, or none of the wanted version."""


@dataclass(frozen=True)
class Blender:
    path: str
    version: str


@dataclass(frozen=True)
class BlenderRun:
    """How one run ended. `problem` says in one line what went wrong, and is None when nothing did.

    `exit_code` is Blender's own: 1 after an uncaught Python error, what the script gave `sys.exit`, or minus
    the signal's number after a crash on macOS and Linux.
    """

    blender: Blender
    exit_code: int
    stop_reason: StopReason
    seconds: float
    stdout: str
    stderr: str
    problem: str | None

    @property
    def ok(self) -> bool:
        return self.problem is None


def find_blender(explicit: str | Path | None = None, version: str | None = None) -> Blender:
    """The Blender to use: `explicit`, else $BLENDER or $BLENDER_BIN, else the first that fits on this machine.

    `version` is "5.2.2" for exactly that one, "5.2" for any 5.2, or ">=5.2". A Blender that was named and does
    not run or does not fit is an error, never a reason to take another one.
    """
    if version is not None and WANTED_VERSION.fullmatch(version) is None:
        raise ValueError(f"not a version to ask for: {version!r}; use 5.2.2, 5.2 or >=5.2")
    named: str | None = str(explicit) if explicit is not None else _from_environment()
    if named is not None and Path(named).name != named:
        # A run may start in another folder, and a relative path would then lead somewhere else.
        named = str(Path(named).absolute())
    candidates: list[str] = [named] if named is not None else _installed()
    if not candidates:
        raise BlenderNotFoundError("no Blender on PATH or in its usual folder; name one with --blender or $BLENDER")
    refused: list[str] = []
    for candidate in candidates:
        found: str | None = blender_version(candidate)
        if found is None:
            refused.append(f"{candidate} does not run or does not say its version")
        elif version is not None and not version_fits(found, version):
            refused.append(f"{candidate} is {found}")
        else:
            return Blender(candidate, found)
    raise BlenderNotFoundError(f"wanted Blender {version or 'of any version'}: {'; '.join(refused)}")


def blender_version(blender: str) -> str | None:
    """The x.y.z that `blender --version` prints, or None when it does not run or prints something else."""
    try:
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            [blender, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=VERSION_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    match: re.Match[str] | None = VERSION_LINE.search(completed.stdout + completed.stderr)
    return match.group(1) if match is not None and completed.returncode == 0 else None


def version_fits(found: str, wanted: str) -> bool:
    match: re.Match[str] | None = WANTED_VERSION.fullmatch(wanted)
    if match is None:
        raise ValueError(f"not a version to ask for: {wanted!r}; use 5.2.2, 5.2 or >=5.2")
    have: tuple[int, ...] = _numbers(found)
    want: tuple[int, ...] = _numbers(match.group(2))
    return have >= want if match.group(1) else have[: len(want)] == want


def run_script(
    script: str | Path,
    args: Sequence[str] = (),
    *,
    blender: Blender | None = None,
    blend: str | Path | None = None,
    outputs: Sequence[str | Path] = (),
    timeout: float | None = None,
    allow_traceback: bool = False,
    echo: bool = False,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    cancel: threading.Event | None = None,
) -> BlenderRun:
    """Run `script` in Blender with no window and factory settings, and say whether it really worked.

    `blend` is a file to open first. Each of `outputs` must have been written by this run: a file that is not
    empty, a readable .glb, or a folder that got at least one file and has no empty one. The run also fails when
    Blender printed a Python traceback and exited 0, as it does for an error in a handler; `allow_traceback`
    turns that off for a script that catches such errors itself. `timeout` is in seconds. A run that is stopped,
    by the timeout, `cancel` or Ctrl-C, takes every process it started with it.
    """
    folder: Path = Path(cwd) if cwd is not None else Path.cwd()
    source: Path = folder / script
    if not source.is_file():
        raise FileNotFoundError(f"no such script: {source}")
    if blend is not None and not (folder / blend).is_file():
        raise FileNotFoundError(f"no such .blend file: {folder / blend}")
    chosen: Blender = blender if blender is not None else find_blender()
    expected: list[_Output] = [_Output(str(output), folder / output) for output in outputs]
    stop: threading.Event = cancel if cancel is not None else threading.Event()
    watch: _OutputWatch = _OutputWatch(echo, stop)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future: Future[RunResult] = pool.submit(
            run,
            blender_command(chosen.path, source, args, folder / blend if blend is not None else None),
            cwd=folder,
            env=env,
            timeout=timeout,
            stop_on_output_limit=False,
            cancel=stop,
            on_output=watch.take,
        )
        result: RunResult = _wait(future, stop)
    if result.stop_reason == "spawn-failed" or result.exit_code is None:
        raise BlenderRunError(f"{chosen.path} did not start: {result.error}")
    stop_reason: StopReason = "exited"
    if result.timed_out:
        stop_reason = "timeout"
    elif result.cancelled:
        stop_reason = "cancelled"
    return BlenderRun(
        blender=chosen,
        exit_code=result.exit_code,
        stop_reason=stop_reason,
        seconds=result.duration,
        stdout=result.stdout_text,
        stderr=result.stderr_text,
        problem="stopped, because nobody reads its output any more"
        if watch.is_unread
        else _problem(result.exit_code, stop_reason, timeout, watch.saw_traceback and not allow_traceback, expected),
    )


def blender_command(blender: str, script: Path, args: Sequence[str], blend: Path | None = None) -> list[str]:
    """The command line. Blender reads it left to right, so --python-exit-code only counts before --python."""
    return [
        blender,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        *([str(blend.absolute())] if blend is not None else []),
        "--python-exit-code",
        "1",
        "--python-expr",
        _offer_package(),
        "--python",
        str(script.absolute()),
        "--",
        *args,
    ]


@dataclass
class _Output:
    """One expected output, and what was there before the run."""

    label: str
    path: Path
    before: dict[Path, tuple[int, int]] = field(init=False)

    def __post_init__(self) -> None:
        self.before = self._files()

    def problem(self) -> str | None:
        files: dict[Path, tuple[int, int]] = self._files()
        if not files:
            return f"wrote no {self.label}"
        if all(self.before.get(path) == state for path, state in files.items()):
            return f"left {self.label} as it was before the run"
        empty: list[Path] = [path for path, (_, size) in files.items() if size == 0]
        if empty:
            return f"left an empty file: {min(empty)}"
        for path in sorted(files):
            if path.suffix.lower() == ".glb" and self.before.get(path) != files[path]:
                try:
                    read_glb(path)
                except GlbError as error:
                    return f"wrote a broken file: {error}"
        return None

    def _files(self) -> dict[Path, tuple[int, int]]:
        found: list[Path] = [self.path] if self.path.is_file() else sorted(self.path.rglob("*"))
        states: dict[Path, tuple[int, int]] = {}
        for path in found:
            if path.is_file():
                status: os.stat_result = path.stat()
                states[path] = (status.st_mtime_ns, status.st_size)
        return states


class _OutputWatch:
    """Passes Blender's output on as it comes, and notices a traceback even when it arrives in pieces."""

    def __init__(self, echo: bool, stop: threading.Event) -> None:
        self.saw_traceback: bool = False
        self.is_unread: bool = False
        self._echo: bool = echo
        self._stop: threading.Event = stop
        self._ends: dict[str, bytes] = {}

    def take(self, stream: str, chunk: bytes) -> None:
        seen: bytes = self._ends.get(stream, b"") + chunk
        if TRACEBACK in seen:
            self.saw_traceback = True
        self._ends[stream] = seen[-len(TRACEBACK) :]
        if self._echo and not self.is_unread:
            target: BinaryIO = sys.stdout.buffer if stream == "stdout" else sys.stderr.buffer
            try:
                target.write(chunk)
                target.flush()
            except OSError:  # As after `blender-run ... | head`. Blender would go on for nobody.
                self.is_unread = True
                self._stop.set()


def _wait(future: Future[RunResult], stop: threading.Event) -> RunResult:
    """Wait in short steps, so that Ctrl-C arrives, and stop Blender before letting it through."""
    try:
        while True:
            try:
                return future.result(timeout=WAIT_SECONDS)
            except NotDoneYet:
                continue
    except BaseException:
        stop.set()
        raise


def _problem(
    exit_code: int, stop_reason: StopReason, timeout: float | None, hidden_error: bool, expected: Sequence[_Output]
) -> str | None:
    if stop_reason == "timeout":
        return f"stopped after its limit of {timeout:g} seconds"
    if stop_reason == "cancelled":
        return "stopped before it was done"
    if exit_code < 0:
        return f"Blender was ended by signal {-exit_code}"
    if exit_code != 0:
        return f"the script failed with exit code {exit_code}"
    if hidden_error:
        return "Blender exited 0 after a Python error it did not pass on; the traceback is in its output"
    problems: list[str] = [problem for output in expected if (problem := output.problem()) is not None]
    return f"the script exited 0 but {'; '.join(problems)}" if problems else None


def _offer_package() -> str:
    """Python that lets the script import this package and nothing else from here.

    Blender's Python ignores PYTHONPATH, and adding this environment's whole package folder would offer it
    compiled packages made for another Python.
    """
    package: Path = Path(__file__).resolve().parent
    return (
        "import importlib.util, sys; "
        f"spec = importlib.util.spec_from_file_location('uppercut_blender_run', {str(package / '__init__.py')!r}, "
        f"submodule_search_locations=[{str(package)!r}]); "
        "sys.modules['uppercut_blender_run'] = importlib.util.module_from_spec(spec); "
        "spec.loader.exec_module(sys.modules['uppercut_blender_run'])"
    )


def _from_environment() -> str | None:
    return next((os.environ[name] for name in BLENDER_VARIABLES if os.environ.get(name)), None)


def _installed() -> list[str]:
    on_path: str | None = shutil.which("blender")
    places: list[Path] = [MAC_APPLICATIONS / MAC_BINARY, Path.home() / "Applications" / MAC_BINARY]
    program_files: str | None = os.environ.get("PROGRAMFILES")
    if program_files:
        folders: list[Path] = list((Path(program_files) / "Blender Foundation").glob("Blender *"))
        places.extend(folder / "blender.exe" for folder in sorted(folders, key=_folder_version, reverse=True))
    return ([on_path] if on_path is not None else []) + [str(place) for place in places if place.is_file()]


def _folder_version(folder: Path) -> tuple[int, ...]:
    return _numbers(folder.name)


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))
