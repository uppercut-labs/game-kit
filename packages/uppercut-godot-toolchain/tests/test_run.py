"""Runs of the real Godot."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest

from uppercut_godot_toolchain import GodotRun, godot_folders, godot_version, own_user_folder, parse_release, prepare_user_folder, run_godot
from uppercut_godot_toolchain.cli import main

SCRIPT: Final[str] = "extends SceneTree\n\n\nfunc _initialize() -> void:\n\t{body}\n\tquit(0)\n"
MARKER: Final[str] = "RUN_PASSED"


def _write(project: Path, body: str) -> str:
    (project / "main.gd").write_text(SCRIPT.format(body=body), encoding="utf-8")
    return "res://main.gd"


def _command(godot: Path, project: Path, *options: str, script: str = "res://main.gd") -> list[str]:
    version: str = ".".join(godot_version(godot).split(".")[:-2])
    return ["run", "--version", version, "--godot", str(godot), "--project", str(project), "--headless", "--own-user-folder", *options, "--", "--script", script]


def test_a_marked_run_passes_only_with_its_marker(godot: Path, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(project, f'print("{MARKER} 3 checks")')
    assert main(_command(godot, project, "--marker", MARKER)) == 0
    assert f"{MARKER} 3 checks" in capsys.readouterr().out
    _write(project, f'print("not yet {MARKER}")')
    assert main(_command(godot, project, "--marker", MARKER)) == 1
    assert "never printed" in capsys.readouterr().err


def test_a_script_error_fails_a_run_that_exits_with_0(godot: Path, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(project, f'_oops()\n\tprint("{MARKER}")')
    with (project / "main.gd").open("a", encoding="utf-8") as stream:
        stream.write("\n\nfunc _oops() -> void:\n\tvar nothing: Node = null\n\tnothing.queue_free()\n")
    assert main(_command(godot, project)) == 0
    assert main(_command(godot, project, "--marker", MARKER)) == 1
    assert "SCRIPT ERROR" in capsys.readouterr().err
    assert main(_command(godot, project, "--no-errors")) == 1
    assert main(_command(godot, project, "--marker", MARKER, "--allow-error", "null")) == 0


def test_an_error_after_text_without_a_line_end_counts(godot: Path, project: Path) -> None:
    _write(project, 'printraw("loading...")\n\tpush_error("no level 3")')
    assert main(_command(godot, project)) == 0
    assert main(_command(godot, project, "--no-errors")) == 1
    assert main(_command(godot, project, "--no-errors", "--allow-error", "no level 3")) == 0
    _write(project, 'print("NO_ERROR: 0, warnings and errors: none")')
    assert main(_command(godot, project, "--no-errors")) == 0


def test_a_program_left_behind_does_not_hold_the_run_up(godot: Path, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(project, f'print("PID ", OS.create_process("sleep", ["60"]))\n\tprint("{MARKER}")')
    started: float = time.monotonic()
    try:
        assert main(_command(godot, project, "--marker", MARKER, "--timeout", "30")) == 0
        assert time.monotonic() - started < 20
    finally:
        said: list[str] = capsys.readouterr().out.splitlines()
        os.kill(next(int(line.removeprefix("PID ")) for line in said if line.startswith("PID ")), signal.SIGKILL)


def test_a_program_left_behind_that_goes_on_printing_is_not_waited_for(godot: Path, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(project, f'print("PID ", OS.create_process("sh", ["-c", "while sleep 0.2; do echo again; done"]))\n\tprint("{MARKER}")')
    started: float = time.monotonic()
    try:
        assert main(_command(godot, project, "--marker", MARKER, "--timeout", "30")) == 0
        assert time.monotonic() - started < 25
    finally:
        said: list[str] = capsys.readouterr().out.splitlines()
        os.kill(next(int(line.removeprefix("PID ")) for line in said if line.startswith("PID ")), signal.SIGKILL)


def test_a_slow_reader_still_gets_everything(godot: Path, project: Path) -> None:
    _write(project, f'for number: int in 2000:\n\t\tprint("a line that is about fifty letters long ", number)\n\tprint("{MARKER}")')
    process: subprocess.Popen[bytes] = subprocess.Popen(
        [sys.executable, "-m", "uppercut_godot_toolchain", *_command(godot, project, "--marker", MARKER)], stdout=subprocess.PIPE
    )
    try:
        time.sleep(8)
        output, _ = process.communicate(timeout=20)
        assert MARKER.encode() in output and process.returncode == 0
    finally:
        process.kill()


def test_a_letter_the_output_cannot_hold_does_not_stop_the_run(godot: Path, project: Path) -> None:
    """The reader once ended at such a letter, and Godot then waited for good on a full pipe."""
    _write(project, f'for number: int in 3000:\n\t\tprint("naïve \u2603 ", number)\n\tprint("{MARKER}")')
    run: subprocess.CompletedProcess[bytes] = subprocess.run(
        [sys.executable, "-m", "uppercut_godot_toolchain", *_command(godot, project, "--marker", MARKER, "--timeout", "60")],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        check=False,
    )
    assert run.returncode == 0, run.stderr[-2000:]
    assert b"na\\xefve \\u2603 2999" in run.stdout


def test_a_long_output_arrives_whole(godot: Path, project: Path) -> None:
    _write(project, 'for number: int in 20000:\n\t\tprint("line ", number)')
    lines: list[str] = run_godot(godot, ["--script", "res://main.gd"], project=project, headless=True).output.splitlines()
    assert [line for line in lines if line.startswith("line ")] == [f"line {number}" for number in range(20000)]


def test_an_output_that_nobody_reads_ends_the_run(godot: Path, project: Path) -> None:
    _write(project, 'while true:\n\t\tprint("again")')
    process: subprocess.Popen[bytes] = subprocess.Popen(
        [sys.executable, "-m", "uppercut_godot_toolchain", *_command(godot, project)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    try:
        assert process.stdout is not None
        process.stdout.readline()
        process.stdout.close()
        assert process.wait(timeout=20) != 0
    finally:
        process.kill()


def test_a_script_that_does_not_load_fails_the_run(godot: Path, project: Path) -> None:
    (project / "main.gd").write_text("extends SceneTree\n\nfunc ???\n", encoding="utf-8")
    assert main(_command(godot, project, "--marker", MARKER)) == 1


def test_a_run_that_hangs_is_stopped(godot: Path, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(project, f'print("{MARKER}")\n\twhile true:\n\t\tOS.delay_msec(10)')
    started: float = time.monotonic()
    assert main(_command(godot, project, "--marker", MARKER, "--timeout", "3")) == 1
    assert time.monotonic() - started < 30
    assert "stopped at the time limit" in capsys.readouterr().err


def test_without_a_marker_the_exit_code_is_godots_own(godot: Path, project: Path) -> None:
    _write(project, "quit(7)\n\treturn")
    assert main(_command(godot, project)) == 7


def test_a_run_with_its_own_folder_writes_nothing_to_the_users(godot: Path, project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home: Path = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    templates: Path = godot_folders().templates
    templates.mkdir(parents=True)
    (templates / "here.txt").write_text("templates", encoding="utf-8")
    before: list[Path] = sorted(home.rglob("*"))
    _write(project, 'FileAccess.open("user://save.txt", FileAccess.WRITE).store_string("saved")\n\tprint("FOLDER ", OS.get_user_data_dir())')
    with own_user_folder(godot) as environment:
        run: GodotRun = run_godot(godot, ["--script", "res://main.gd"], project=project, headless=True, environment=environment)
        place: Path = Path(next(line for line in run.output.splitlines() if line.startswith("FOLDER ")).removeprefix("FOLDER "))
        assert (place / "save.txt").read_text(encoding="utf-8") == "saved"
        run_godot(godot, ["--import"], project=project, headless=True, environment=environment)
        assert (godot_folders({**os.environ, **environment}).templates / "here.txt").is_file()
    assert not place.exists()
    assert sorted(home.rglob("*")) == before


def test_a_folder_that_is_held_for_a_moment_is_still_deleted(godot: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    delete: Callable[..., None] = shutil.rmtree
    tries: list[Path] = []

    def held_twice(folder: Path, ignore_errors: bool = False) -> None:
        tries.append(folder)
        if len(tries) > 2:
            delete(folder, ignore_errors=ignore_errors)

    monkeypatch.setattr("uppercut_godot_toolchain.run.shutil.rmtree", held_twice)
    with own_user_folder(godot):
        pass
    assert len(tries) == 3 and not tries[0].exists()


def test_a_kept_folder_carries_over_and_keeps_its_settings(godot: Path, project: Path, tmp_path: Path) -> None:
    folder: Path = tmp_path / "second player"
    script: str = _write(project, 'print("SAW ", FileAccess.file_exists("user://seen"))\n\tFileAccess.open("user://seen", FileAccess.WRITE).close()')
    for expected in ("SAW false", "SAW true"):
        with own_user_folder(godot, folder) as environment:
            assert expected in run_godot(godot, ["--script", script], project=project, headless=True, environment=environment).output
    series: str = ".".join(godot_version(godot).split(".")[:2])
    settings: Path = godot_folders({**os.environ, **environment}).config / f"editor_settings-{series}.tres"
    run_godot(godot, ["--import"], project=project, headless=True, environment=environment)
    assert "export/android/shutdown_adb_on_exit = false" in settings.read_text(encoding="utf-8")
    settings.write_text("mine", encoding="utf-8")
    prepare_user_folder(folder, parse_release(series))
    assert settings.read_text(encoding="utf-8") == "mine"


def test_import_first_makes_class_names_known(godot: Path, project: Path) -> None:
    (project / "thing.gd").write_text(f'class_name Thing\nextends RefCounted\n\nconst TEXT: String = "{MARKER}"\n', encoding="utf-8")
    _write(project, "print(Thing.TEXT)")
    assert main(_command(godot, project, "--marker", MARKER)) == 1
    assert main(_command(godot, project, "--import", "--marker", MARKER)) == 0


def test_stopping_the_command_stops_godot(godot: Path, project: Path, tmp_path: Path) -> None:
    _write(project, 'print("PID ", OS.get_process_id())\n\twhile true:\n\t\tOS.delay_msec(10)')
    process: subprocess.Popen[str] = subprocess.Popen(
        [sys.executable, "-m", "uppercut_godot_toolchain", *_command(godot, project)], stdout=subprocess.PIPE, text=True, encoding="utf-8"
    )
    try:
        assert process.stdout is not None
        engine: int = next(int(line.removeprefix("PID ")) for line in process.stdout if line.startswith("PID "))
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=20) == 128 + signal.SIGTERM
    finally:
        process.kill()
    with pytest.raises(ProcessLookupError):
        os.kill(engine, 0)


def test_a_folder_without_a_project_is_wrong_use(godot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(_command(godot, tmp_path)) == 2
    assert "has no project.godot" in capsys.readouterr().err
