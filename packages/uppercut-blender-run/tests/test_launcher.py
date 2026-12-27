import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from printed import printed

from uppercut_blender_run.launcher import (
    Blender,
    BlenderNotFoundError,
    BlenderRun,
    BlenderRunError,
    find_blender,
    run_script,
    version_fits,
)


def fake_program(folder: Path, name: str, prints: str, exit_code: int = 0) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    program: Path = folder / name
    program.write_text(f"#!/bin/sh\necho '{prints}'\nexit {exit_code}\n", encoding="utf-8")
    program.chmod(0o755)
    return program


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # In a container nothing collects an orphan, so one that has ended can still have a number.
    state: Path = Path(f"/proc/{pid}/stat")
    return not state.exists() or state.read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0] != "Z"


def wait_until_gone(pids: list[int]) -> None:
    deadline: float = time.monotonic() + 15
    while any(is_running(pid) for pid in pids):
        assert time.monotonic() < deadline, f"still running: {[pid for pid in pids if is_running(pid)]}"
        time.sleep(0.05)


@pytest.mark.parametrize(
    ("found", "wanted", "fits"),
    [
        ("5.2.2", "5.2.2", True),
        ("5.2.1", "5.2.2", False),
        ("5.2.22", "5.2.2", False),
        ("5.2.7", "5.2", True),
        ("5.20.0", "5.2", False),
        ("5.3.0", ">=5.2", True),
        ("5.10.0", ">=5.9", True),
        ("4.5.9", ">=5.2", False),
    ],
)
def test_version_fits(found: str, wanted: str, fits: bool) -> None:
    assert version_fits(found, wanted) is fits


@pytest.mark.parametrize("wanted", ["5", "latest", ">5.2", "5.2+", ""])
def test_a_version_that_means_nothing_is_refused(wanted: str) -> None:
    with pytest.raises(ValueError, match="not a version"):
        find_blender("whatever", wanted)


def test_the_first_blender_that_runs_and_fits_is_taken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_program(tmp_path / "bin", "blender", "launcher: no such app", exit_code=1)
    windows: Path = tmp_path / "Program Files"
    for version in ("5.2", "5.10", "4.5"):
        fake_program(windows / "Blender Foundation" / f"Blender {version}", "blender.exe", f"Blender {version}.1 LTS")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"), prepend=os.pathsep)
    monkeypatch.setenv("PROGRAMFILES", str(windows))
    monkeypatch.setattr("uppercut_blender_run.launcher.MAC_APPLICATIONS", tmp_path / "none")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert find_blender().version == "5.10.1"
    assert find_blender(version="5.2").version == "5.2.1"
    with pytest.raises(BlenderNotFoundError, match=r"wanted Blender 6\.0: .*does not run.*is 5\.10\.1.*is 4\.5\.1"):
        find_blender(version="6.0")


def test_no_blender_anywhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PROGRAMFILES", raising=False)
    monkeypatch.setattr("uppercut_blender_run.launcher.MAC_APPLICATIONS", tmp_path / "none")
    with pytest.raises(BlenderNotFoundError, match="no Blender on PATH"):
        find_blender()


def test_the_mac_app_is_found_without_a_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.delenv("PROGRAMFILES", raising=False)
    monkeypatch.setattr("uppercut_blender_run.launcher.MAC_APPLICATIONS", tmp_path)
    app: Path = fake_program(tmp_path / "Blender.app" / "Contents" / "MacOS", "Blender", "Blender 5.2.2 LTS")
    assert find_blender() == Blender(str(app), "5.2.2")


def test_a_named_blender_is_never_swapped_for_another(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    good: Path = fake_program(tmp_path / "bin", "blender", "Blender 5.2.2 LTS")
    old: Path = fake_program(tmp_path / "old", "blender", "Blender 4.1.0")
    monkeypatch.setenv("PATH", str(good.parent), prepend=os.pathsep)
    assert find_blender(version="5.2.2").path == str(good)
    monkeypatch.setenv("BLENDER_BIN", str(old))
    assert find_blender().path == str(old)
    with pytest.raises(BlenderNotFoundError, match=r"is 4\.1\.0"):
        find_blender(version="5.2.2")
    monkeypatch.setenv("BLENDER", str(tmp_path / "gone"))
    with pytest.raises(BlenderNotFoundError, match="gone does not run"):
        find_blender()
    assert find_blender(good).version == "5.2.2"


def test_a_blender_named_from_here_still_starts_in_another_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scripts: Path
) -> None:
    fake_program(tmp_path / "bin", "blender", "Blender 5.2.2 LTS")
    monkeypatch.chdir(tmp_path)
    found: Blender = find_blender(Path("bin") / "blender")
    (tmp_path / "work").mkdir()
    assert run_script(scripts / "arguments.py", blender=found, cwd=tmp_path / "work").ok


def test_a_script_that_works(blender: Blender, scripts: Path) -> None:
    arguments: list[str] = ["a b", "--", "--python-exit-code", "0", "é"]
    run: BlenderRun = run_script(scripts / "arguments.py", arguments, blender=blender)
    assert (run.ok, run.exit_code, run.stop_reason, run.problem) == (True, 0, "exited", None)
    assert json.loads(printed(run, "ARGS")) == arguments


def test_the_script_does_not_get_this_pythons_packages(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    here: str = str(Path(run_script.__code__.co_filename).parents[1])
    run: BlenderRun = run_script(scripts / "arguments.py", blender=blender, cwd=tmp_path)
    if "stand_in" not in Path(blender.path).read_text(encoding="utf-8", errors="replace")[:500]:
        assert here not in json.loads(printed(run, "PATH"))
    assert run.ok


@pytest.mark.parametrize(
    ("script", "arguments", "exit_code"), [("raises.py", [], 1), ("exits.py", ["3"], 3), ("exits.py", ["1"], 1)]
)
def test_a_script_that_fails(
    blender: Blender, scripts: Path, script: str, arguments: list[str], exit_code: int
) -> None:
    run: BlenderRun = run_script(scripts / script, arguments, blender=blender)
    assert (run.ok, run.exit_code) == (False, exit_code)
    assert run.problem == f"the script failed with exit code {exit_code}"


def test_an_error_that_blender_swallows_fails_the_run(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    picture: Path = tmp_path / "x.png"
    run: BlenderRun = run_script(scripts / "hidden_error.py", [str(picture)], blender=blender)
    assert run.exit_code == 0
    assert picture.is_file()
    assert run.problem is not None and "did not pass on" in run.problem
    allowed: BlenderRun = run_script(
        scripts / "hidden_error.py", [str(picture)], blender=blender, allow_traceback=True, outputs=[picture]
    )
    assert allowed.ok


def test_a_traceback_that_arrives_in_pieces_is_noticed(tmp_path: Path, scripts: Path) -> None:
    program: Path = tmp_path / "blender"
    program.write_text(
        "#!/bin/sh\nprintf 'Traceback (most rec' >&2; sleep 0.5; echo 'ent call last):' >&2\n", encoding="utf-8"
    )
    program.chmod(0o755)
    assert not run_script(scripts / "raises.py", blender=Blender(str(program), "5.3.1")).ok


def test_outputs_must_come_from_this_run(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    def problem(words: list[str], outputs: list[str | Path]) -> str | None:
        return run_script(scripts / "writes.py", words, blender=blender, cwd=tmp_path, outputs=outputs).problem

    assert problem([], ["a.txt"]) == "the script exited 0 but wrote no a.txt"
    assert problem(["a.txt=1"], ["a.txt"]) is None
    assert problem([], ["a.txt"]) == "the script exited 0 but left a.txt as it was before the run"
    assert problem(["a.txt=1"], ["a.txt"]) is None
    assert (
        problem(["a.txt="], [tmp_path / "a.txt"]) == f"the script exited 0 but left an empty file: {tmp_path / 'a.txt'}"
    )
    assert problem(["b.txt=1"], ["b.txt", "c.txt"]) == "the script exited 0 but wrote no c.txt"
    assert "is not a GLB file" in (problem(["x.glb=not a model"], ["x.glb"]) or "")


def test_an_output_folder_needs_a_new_file_and_no_empty_one(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    def problem(words: list[str]) -> str | None:
        return run_script(scripts / "writes.py", words, blender=blender, cwd=tmp_path, outputs=["frames"]).problem

    (tmp_path / "frames").mkdir()
    assert problem([]) == "the script exited 0 but wrote no frames"
    assert problem(["frames/1.png=x"]) is None
    assert problem([]) == "the script exited 0 but left frames as it was before the run"
    assert problem(["frames/2.png=x"]) is None
    assert "empty file" in (problem(["frames/3.png="]) or "")


def test_a_blend_file_is_opened_first(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    saved: BlenderRun = run_script(
        scripts / "saves_blend.py", [str(tmp_path / "s.blend")], blender=blender, outputs=[tmp_path / "s.blend"]
    )
    assert saved.ok, saved.stderr
    assert printed(saved, "OBJECTS") == "0 METRIC 1.0"
    opened: BlenderRun = run_script(scripts / "lists_objects.py", blender=blender, blend="s.blend", cwd=tmp_path)
    assert printed(opened, "OBJECTS") == "['marker']"


def test_what_is_missing_is_said_before_blender_starts(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no such script"):
        run_script(tmp_path / "no.py", blender=blender)
    with pytest.raises(FileNotFoundError, match="no such .blend"):
        run_script(scripts / "raises.py", blender=blender, blend=tmp_path / "no.blend")
    with pytest.raises(BlenderRunError, match="did not start"):
        run_script(scripts / "raises.py", blender=Blender(str(tmp_path / "gone"), "5.3.1"))


def test_a_timeout_stops_blender_and_what_it_started(blender: Blender, scripts: Path) -> None:
    run: BlenderRun = run_script(scripts / "sleeps.py", blender=blender, timeout=12)
    assert (run.ok, run.stop_reason) == (False, "timeout")
    assert run.problem == "stopped after its limit of 12 seconds"
    wait_until_gone([int(pid) for pid in printed(run, "PIDS").split()])


def test_cancel_stops_blender(blender: Blender, scripts: Path) -> None:
    cancel: threading.Event = threading.Event()
    timer: threading.Timer = threading.Timer(1.0, cancel.set)
    timer.start()
    run: BlenderRun = run_script(scripts / "sleeps.py", blender=blender, cancel=cancel)
    assert (run.ok, run.stop_reason, run.problem) == (False, "cancelled", "stopped before it was done")


def test_a_killed_blender_is_a_failure(blender: Blender, scripts: Path) -> None:
    run: BlenderRun = run_script(scripts / "dies.py", blender=blender)
    assert run.exit_code == -signal.SIGKILL
    assert run.problem == "Blender was ended by signal 9"


def test_an_output_that_nobody_reads_stops_blender(blender: Blender, tmp_path: Path) -> None:
    script: Path = tmp_path / "talks.py"
    script.write_text("import os, time\nprint('PIDS', os.getpid(), flush=True)\nwhile True:\n    print('again', flush=True)\n    time.sleep(0.01)\n", encoding="utf-8")
    command: list[str] = [sys.executable, "-m", "uppercut_blender_run", "--blender", blender.path, str(script)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace") as process:
        assert process.stdout is not None
        line: str = ""
        while not line.startswith("PIDS "):
            line = process.stdout.readline()
            assert line, "ended before the script started"
        process.stdout.close()
        try:
            assert process.wait(timeout=30) != 0
        finally:
            process.kill()
    wait_until_gone([int(line.split()[1])])


@pytest.fixture
def ctrl_c_arrives() -> Iterator[None]:
    """Without this, a test run that a shell started in the background ignores Ctrl-C, and so does what it starts."""
    before: object = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    if before == signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.SIG_IGN)


@pytest.mark.parametrize(("signal_number", "exit_code"), [(signal.SIGINT, 130), (signal.SIGTERM, 143)])
def test_stopping_the_command_stops_blender(
    blender: Blender, scripts: Path, ctrl_c_arrives: None, signal_number: signal.Signals, exit_code: int
) -> None:
    command: list[str] = [sys.executable, "-m", "uppercut_blender_run", "--blender", blender.path, str(scripts / "sleeps.py")]
    source: str = str(Path(run_script.__code__.co_filename).parents[1])
    paths: list[str] = [source, *([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])]
    with subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONPATH": os.pathsep.join(paths)},
    ) as process:
        assert process.stdout is not None
        line: str = ""
        while not line.startswith("PIDS "):
            line = process.stdout.readline()
            assert line, "ended before the script started"
        process.send_signal(signal_number)
        try:
            assert process.wait(timeout=30) == exit_code
        finally:
            process.kill()
    wait_until_gone([int(pid) for pid in line.split()[1:]])
