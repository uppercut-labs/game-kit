from __future__ import annotations

from pathlib import Path

import pytest
from toolchain_server import fake_program

from uppercut_godot_toolchain import Release, ToolchainError, find_godot, parse_release
from uppercut_godot_toolchain.cli import main
from uppercut_godot_toolchain.errors import NotFoundError
from uppercut_godot_toolchain.releases import editor_file, this_host


def _program(path: Path, version: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(fake_program(version))
    path.chmod(0o755)
    return path


def _environment(tmp_path: Path) -> dict[str, str]:
    (tmp_path / "bin").mkdir(exist_ok=True)
    return {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "HOME": str(tmp_path / "home"), "GODOT_TOOLCHAIN_DIR": str(tmp_path / "root")}


@pytest.fixture(autouse=True)
def no_applications(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A Mac that runs these tests may have the real one installed."""
    monkeypatch.setattr("uppercut_godot_toolchain.find.MAC_APPLICATIONS", tmp_path / "Applications")


def test_a_godot_of_another_version_on_the_path_is_passed_over(release: Release, tmp_path: Path) -> None:
    environment: dict[str, str] = _environment(tmp_path)
    _program(tmp_path / "bin" / "godot", "4.7.20.stable.official.0123456")
    wanted: Path = _program(tmp_path / "bin" / "godot4", "4.7.2.stable.official.0123456")
    assert find_godot(release, environ=environment) == wanted


def test_a_release_whose_name_only_starts_the_same_is_another(tmp_path: Path) -> None:
    program: Path = _program(tmp_path / "bin" / "godot", "4.8.rc10.official.0123456")
    with pytest.raises(NotFoundError):
        find_godot(parse_release("4.8-rc1"), environ=_environment(tmp_path))
    assert find_godot(parse_release("4.8-rc10"), environ=_environment(tmp_path)) == program


def test_the_installed_one_is_found_without_a_path_entry(release: Release, tmp_path: Path) -> None:
    installed: Path = tmp_path / "root" / release.tag / editor_file(release, this_host()).program
    _program(installed, "4.7.2.stable.official.0123456")
    assert find_godot(release, environ=_environment(tmp_path)) == installed


def test_a_link_is_followed_to_the_program(release: Release, tmp_path: Path) -> None:
    program: Path = _program(tmp_path / "app" / "Godot", "4.7.2.stable")
    environment: dict[str, str] = _environment(tmp_path)
    (tmp_path / "bin" / "godot").symlink_to(program)
    assert find_godot(release, environ=environment) == program


def test_a_chosen_godot_of_the_wrong_version_is_an_error_and_no_other_is_taken(release: Release, tmp_path: Path) -> None:
    environment: dict[str, str] = _environment(tmp_path)
    _program(tmp_path / "bin" / "godot", "4.7.2.stable.official.0123456")
    old: Path = _program(tmp_path / "old" / "godot", "4.6.stable.official.0123456")
    with pytest.raises(ToolchainError, match=r"\$GODOT is .* 4\.6\.stable"):
        find_godot(release, environ={**environment, "GODOT": str(old)})
    with pytest.raises(ToolchainError, match="--godot is"):
        find_godot(release, str(old), environment)
    with pytest.raises(ToolchainError, match="not a program"):
        find_godot(release, str(tmp_path / "nothing"), environment)


def test_nothing_found_names_what_was_seen_and_what_to_do(release: Release, tmp_path: Path) -> None:
    _program(tmp_path / "bin" / "godot", "4.6.stable")
    with pytest.raises(NotFoundError, match=r"says 4\.6\.stable.*install --version 4\.7\.2-stable"):
        find_godot(release, environ=_environment(tmp_path))


def test_one_program_under_two_names_is_asked_once(release: Release, tmp_path: Path) -> None:
    log: Path = tmp_path / "asked.txt"
    program: Path = _program(tmp_path / "app" / "Godot", "4.6.stable")
    program.write_text(f"#!/bin/sh\necho asked >>'{log}'\necho 4.6.stable\n", encoding="utf-8")
    environment: dict[str, str] = _environment(tmp_path)
    for name in ("godot", "godot4"):
        (tmp_path / "bin" / name).symlink_to(program)
    with pytest.raises(NotFoundError):
        find_godot(release, environ=environment)
    assert log.read_text(encoding="utf-8") == "asked\n"


def test_the_command_exits_with_1_when_there_is_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("GODOT", raising=False)
    for name, value in _environment(tmp_path).items():
        monkeypatch.setenv(name, value)
    assert main(["find"]) == 1
    printed, complaint = capsys.readouterr()
    assert printed == ""
    assert "no Godot 4.7.2.stable here" in complaint
