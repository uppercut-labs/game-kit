"""What passes, and above all what must not."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path
from typing import Final

from kit_project import Project

GOOD: Final[str] = 'func test_good() -> void:\n\tcheck(true, "fine")\n'


def _fails(run: subprocess.CompletedProcess[str], *texts: str) -> None:
    printed: str = run.stdout + run.stderr
    assert run.returncode == 1, printed
    for text in texts:
        assert text in printed, printed


def test_passing_tests_pass_and_are_counted(project: Project) -> None:
    project.test(GOOD + '\n\nfunc test_waits() -> void:\n\tawait tree.create_timer(0.1).timeout\n\tcheck_equal(1, 1.0, "one")\n')
    project.test(GOOD, "tests/other_test.gd")
    run: subprocess.CompletedProcess[str] = project.run()
    assert run.returncode == 0, run.stdout + run.stderr
    assert "TESTS_PASSED tests=3 checks=3" in run.stdout
    assert run.stderr == ""


PROVES_NOTHING: Final[dict[str, tuple[str, str]]] = {
    "wrong": ('func test_it() -> void:\n\tcheck(false, "it is wrong")\n', "it is wrong"),
    # A script error ends the test early and Godot goes on, so nothing after it was checked.
    "script_error": ('func test_it() -> void:\n\tvar node: Node = null\n\tnode.queue_free()\n\tcheck(true, "x")\n', "on a null value"),
    "late_script_error": (
        'func test_it() -> void:\n\tcheck(true, "x")\n\tawait tree.process_frame\n\tvar node: Node = null\n\tnode.queue_free()\n',
        "on a null value",
    ),
    "engine_error": ('func test_it() -> void:\n\tcheck(true, "x")\n\tpush_error("from the game")\n', "from the game"),
    "no_check": ("func test_it() -> void:\n\tpass\n", "checked nothing"),
    "types": ('func test_it() -> void:\n\tcheck_equal("1", 1, "types")\n', 'types: expected 1, got "1"'),
    "near": ('func test_it() -> void:\n\tcheck_near(1.0, 1.2, 0.1, "near")\n', "near: expected 1.2"),
    "no_error": ('func test_it() -> void:\n\texpect_error("low disk")\n', 'expected an error with "low disk"'),
    "no_test": ('func helper() -> void:\n\tcheck(true, "never called")\n', "has no method that starts with test_"),
    "syntax": ("func test_it( -> void:\n\tpass\n", "does not load"),
    "untyped": ('var untyped = 1\n\n\nfunc test_it() -> void:\n\tcheck(true, "x")\n', "does not load"),
}


def test_a_test_that_did_not_prove_anything_fails(project: Project) -> None:
    for name, (body, _) in PROVES_NOTHING.items():
        project.test(body, f"tests/test_{name}.gd")
    project.test(GOOD, "tests/test_good.gd")
    run: subprocess.CompletedProcess[str] = project.run()
    _fails(run, "ok   tests/test_good.gd test_good")
    failures: list[str] = [line for line in run.stdout.splitlines() if line.startswith("Test failed: ")]
    for name, (_, expected) in PROVES_NOTHING.items():
        assert any(f"tests/test_{name}.gd" in line and expected in line for line in failures), (name, failures)


def test_a_test_that_quits_the_game_fails_although_godot_exits_with_0(project: Project) -> None:
    project.test('func test_it() -> void:\n\tcheck(true, "x")\n\ttree.quit()\n\tawait tree.create_timer(5.0).timeout\n')
    _fails(project.run(), "did not get to its end")


def test_a_test_that_waits_for_nothing_fails_and_the_next_one_still_runs(project: Project) -> None:
    project.test('signal never\n\n\nfunc test_a() -> void:\n\tawait never\n\n\nfunc test_b() -> void:\n\tcheck(true, "x")\n')
    _fails(project.run("--time-limit", "0.5"), "still waiting after 0.5 s", "ok   tests/test_it.gd test_b", "tests=2")


def test_a_test_that_never_returns_is_stopped(project: Project) -> None:
    project.test("func test_it() -> void:\n\twhile true:\n\t\tOS.delay_msec(10)\n")
    assert project.run("--only", "nothing").returncode == 1
    _fails(project.run("--no-import", "--timeout", "12"), "stopped at the time limit")


def test_a_run_with_no_tests_fails(project: Project) -> None:
    _fails(project.run(), "no tests ran")


def test_a_name_that_matches_no_test_fails(project: Project) -> None:
    project.test(GOOD)
    _fails(project.run("--only", "test_goof"), "no tests ran")
    assert project.run("--only", "test_it.gd test_good").returncode == 0


def test_an_unknown_argument_to_the_script_fails(project: Project) -> None:
    project.test(GOOD)
    project.run()
    direct: subprocess.CompletedProcess[str] = subprocess.run(
        [project.godot, "--headless", "--path", project.folder, "--script", "res://addons/uppercut_test/run_tests.gd", "--", "--ful"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert direct.returncode == 1
    assert "unknown argument --ful" in direct.stderr


def test_a_file_that_is_no_test_case_fails(project: Project) -> None:
    project.write("tests/test_it.gd", "extends SceneTree\n\n\nfunc _initialize() -> void:\n\tquit(0)\n")
    _fails(project.run(), "does not extend TestCase")


def test_an_expected_error_passes_once_for_each_call(project: Project) -> None:
    project.test('func test_it() -> void:\n\texpect_error("low disk")\n\tpush_error("low disk on C")\n')
    assert project.run().returncode == 0
    project.test('func test_it() -> void:\n\texpect_error("low disk")\n\tpush_error("low disk on C")\n\tpush_error("low disk on D")\n')
    _fails(project.run(), "low disk on D")


def test_errors_before_and_after_the_tests_fail_unless_allowed(project: Project) -> None:
    project.test(GOOD)
    project.add_autoload('extends Node\n\n\nfunc _exit_tree() -> void:\n\tpush_error("lost at the end")\n')
    _fails(project.run(), "TESTS_PASSED", "outside the tests: ERROR: lost at the end")
    assert project.run("--allow-error", "lost at").returncode == 0
    project.write("start.gd", 'extends Node\n\n\nfunc _init() -> void:\n\tpush_error("lost at the start")\n')
    _fails(project.run(), "TESTS_PASSED", "outside the tests: ERROR: lost at the start")


def test_an_error_after_text_without_a_line_end_counts(project: Project) -> None:
    project.test(GOOD)
    project.add_autoload('extends Node\n\n\nfunc _init() -> void:\n\tprintraw("booting...")\n\tpush_error("no settings")\n')
    run: subprocess.CompletedProcess[str] = project.run()
    assert run.returncode == 1 and "outside the tests: booting...ERROR: no settings" in run.stderr
    assert project.run("--no-import", "--allow-error", "no settings").returncode == 0


def test_a_program_that_a_test_leaves_behind_does_not_hold_the_run_up(project: Project) -> None:
    project.test('func test_it() -> void:\n\tvar pid: int = OS.create_process("sh", ["-c", "while sleep 0.2; do echo again; done"])\n\tprint("PID ", pid)\n\tcheck(pid > 0, "started")\n')
    started: float = time.monotonic()
    run: subprocess.CompletedProcess[str] = project.run("--timeout", "40")
    os.kill(next(int(line.removeprefix("PID ")) for line in run.stdout.splitlines() if line.startswith("PID ")), signal.SIGKILL)
    assert run.returncode == 0, run.stderr
    assert time.monotonic() - started < 30


def test_a_letter_the_output_cannot_hold_does_not_stop_the_run(project: Project) -> None:
    project.test('func test_it() -> void:\n\tfor number: int in 3000:\n\t\tprint("na\u00efve \u2603 ", number)\n\tcheck(true, "x")\n')
    run: subprocess.CompletedProcess[str] = project.run("--timeout", "60", environment={"PYTHONIOENCODING": "ascii"})
    assert run.returncode == 0, run.stderr[-2000:]
    assert "na\\xefve \\u2603 2999" in run.stdout


def test_a_broken_autoload_fails(project: Project) -> None:
    project.test(GOOD)
    project.add_autoload("extends Node\n\nfunc ???\n")
    _fails(project.run(), "outside the tests")


def test_a_broken_addon_fails(project: Project) -> None:
    project.test(GOOD)
    for name in ("run_tests.gd", "test_case.gd"):
        script: Path = project.folder / "addons" / "uppercut_test" / name
        text: str = script.read_text(encoding="utf-8")
        script.write_text(text + "\nfunc ???\n", encoding="utf-8")
        assert project.run().returncode == 1
        script.write_text(text, encoding="utf-8")


def test_each_test_gets_a_new_instance_and_the_same_point_of_a_frame(project: Project) -> None:
    body: str = "var count: int = 0\n"
    for name in ("test_a", "test_b"):
        body += f'\n\nfunc {name}() -> void:\n\tcount += 1\n\tcheck_equal(count, 1, "count")\n'
        body += '\tcheck(not Engine.is_in_physics_frame(), "starts outside physics")\n\tawait tree.physics_frame\n'
    project.test(body)
    run: subprocess.CompletedProcess[str] = project.run()
    assert run.returncode == 0, run.stdout


def test_tests_of_a_base_run_in_each_script_that_extends_it(project: Project) -> None:
    project.write("tests/test_base.gd", "@abstract\nclass_name BaseTest\nextends TestCase\n\n\n" + GOOD)
    for name in ("one", "two"):
        project.write(f"tests/test_{name}.gd", "extends BaseTest\n")
    run: subprocess.CompletedProcess[str] = project.run()
    assert "TESTS_PASSED tests=2 checks=2" in run.stdout, run.stdout


def test_addons_and_ignored_folders_are_left_out(project: Project) -> None:
    project.test(GOOD)
    project.test('func test_it() -> void:\n\tcheck(false, "not ours")\n', "addons/other/test_it.gd")
    project.test('func test_it() -> void:\n\tcheck(false, "not a resource")\n', "build/test_it.gd")
    project.write("build/.gdignore", "")
    assert "TESTS_PASSED tests=1" in project.run().stdout


def test_full_reaches_the_tests(project: Project) -> None:
    project.test('func test_it() -> void:\n\tcheck(full, "asked for the long version")\n')
    assert project.run("--full").returncode == 0
    assert project.run().returncode == 1


def test_the_users_own_saves_are_out_of_reach(project: Project, tmp_path: Path) -> None:
    project.test('func test_it() -> void:\n\tcheck(FileAccess.open("user://save.txt", FileAccess.WRITE) != null, "writes")\n')
    home: Path = tmp_path / "home"
    home.mkdir()
    places: dict[str, str] = {"HOME": str(home), "XDG_DATA_HOME": "", "XDG_CONFIG_HOME": "", "XDG_CACHE_HOME": ""}
    assert project.run(environment=places).returncode == 0
    assert list(home.iterdir()) == []


def test_what_keeps_a_run_from_starting_is_exit_code_2(project: Project, tmp_path: Path) -> None:
    project.test(GOOD)
    assert "not a program" in project.run("--godot", str(tmp_path / "none")).stderr
    assert project.run("--godot", str(tmp_path / "none")).returncode == 2
    assert project.run("--project", str(tmp_path)).returncode == 2
    assert project.run("--nonsense").returncode == 2
    assert project.run("--godot", "false").returncode == 2
