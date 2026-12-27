from pathlib import Path

import pytest

from uppercut_blender_run.cli import main
from uppercut_blender_run.launcher import Blender


def test_the_scripts_exit_code_and_output_come_through(
    blender: Blender, scripts: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    assert main(["--blender", blender.path, str(scripts / "arguments.py"), "--", "--timeout", "x"]) == 0
    assert b'ARGS ["--timeout", "x"]' in capfdbinary.readouterr().out
    assert main(["--blender", blender.path, str(scripts / "exits.py"), "--", "7"]) == 7
    assert main(["--blender", blender.path, str(scripts / "raises.py")]) == 1
    assert b"ValueError: boom" in capfdbinary.readouterr().err


def test_exit_0_without_the_output_is_1(
    blender: Blender, scripts: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    missing: str = str(tmp_path / "x.glb")
    assert main(["--blender", blender.path, "--output", missing, str(scripts / "writes.py")]) == 1
    assert f"blender-run: the script exited 0 but wrote no {missing}" in capfd.readouterr().err


def test_a_timeout_is_124_and_a_kill_is_137(blender: Blender, scripts: Path) -> None:
    assert main(["--blender", blender.path, "--timeout", "1", str(scripts / "sleeps.py")]) == 124
    assert main(["--blender", blender.path, str(scripts / "dies.py")]) == 137


def test_which(blender: Blender, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--which", "--blender", blender.path, "--version", ">=4.2"]) == 0
    assert capsys.readouterr().out == f"{blender.version} {blender.path}\n"


def test_a_run_that_cannot_start_is_125(
    blender: Blender, scripts: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script: str = str(scripts / "arguments.py")
    assert main(["--blender", str(tmp_path / "none"), script]) == 125
    assert main(["--blender", blender.path, "--version", "1.0", script]) == 125
    assert main(["--blender", blender.path, "--version", "newest", script]) == 125
    assert main(["--blender", blender.path, str(tmp_path / "none.py")]) == 125
    assert "no such script" in capsys.readouterr().err


@pytest.mark.parametrize(
    "words",
    [
        [],
        ["--"],
        ["--tiemout", "3", "x.py"],
        ["--timeout", "0", "x.py"],
        ["--timeout", "nan", "x.py"],
        ["--which", "x.py"],
    ],
)
def test_wrong_options_are_125(words: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(words)
    assert stopped.value.code == 125
