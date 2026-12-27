from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Final

import pytest
from toolchain_server import ReleaseServer, archive_of, fake_program

from uppercut_godot_toolchain import (
    ChecksumError,
    DownloadError,
    Host,
    Release,
    ReleaseSource,
    ToolchainError,
    install_editor,
    install_templates,
    link_program,
    parse_release,
)
from uppercut_godot_toolchain.install import RECORD_FILE

LINUX: Final[Host] = Host("linux", "x86_64")
LINUX_ARCHIVE: Final[str] = "Godot_v4.7.2-stable_linux.x86_64.zip"
LINUX_PROGRAM: Final[str] = "Godot_v4.7.2-stable_linux.x86_64"
TEMPLATES_ARCHIVE: Final[str] = "Godot_v4.7.2-stable_export_templates.tpz"
TEMPLATES: Final[dict[str, bytes]] = {
    "templates/version.txt": b"4.7.2.stable\n",
    "templates/icudt_godot.dat": b"icu",
    "templates/linux_release.x86_64": b"linux x86",
    "templates/linux_release.arm64": b"linux arm",
    "templates/windows_release_x86_64.exe": b"windows",
    "templates/web_release.zip": b"web",
    "templates/macos.zip": b"macos",
}


@pytest.mark.parametrize(
    ("host", "archive", "program"),
    [
        (LINUX, LINUX_ARCHIVE, LINUX_PROGRAM),
        (Host("linux", "arm64"), "Godot_v4.7.2-stable_linux.arm64.zip", "Godot_v4.7.2-stable_linux.arm64"),
        (Host("macos", "arm64"), "Godot_v4.7.2-stable_macos.universal.zip", "Godot.app/Contents/MacOS/Godot"),
        (Host("windows", "x86_64"), "Godot_v4.7.2-stable_win64.exe.zip", "Godot_v4.7.2-stable_win64_console.exe"),
        (Host("windows", "arm64"), "Godot_v4.7.2-stable_windows_arm64.exe.zip", "Godot_v4.7.2-stable_windows_arm64_console.exe"),
    ],
)
def test_each_computer_gets_its_own_archive(server: ReleaseServer, release: Release, tmp_path: Path, host: Host, archive: str, program: str) -> None:
    server.add(archive, archive_of({program: fake_program()}))
    installed: Path = install_editor(release, tmp_path, host=host, source=server.source)
    assert installed == tmp_path / "4.7.2-stable" / program
    assert installed.stat().st_mode & stat.S_IXUSR


def test_a_second_install_downloads_nothing(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(LINUX_ARCHIVE, archive_of({LINUX_PROGRAM: fake_program()}))
    first: Path = install_editor(release, tmp_path, host=LINUX, source=server.source)
    server.asked.clear()
    assert install_editor(release, tmp_path, host=LINUX, source=server.source) == first
    assert server.asked == []


def test_a_file_that_is_not_the_released_one_is_never_installed(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(LINUX_ARCHIVE, archive_of({LINUX_PROGRAM: b"something else"}), listed_as=b"the real one")
    with pytest.raises(ChecksumError, match="thrown away"):
        install_editor(release, tmp_path, host=LINUX, source=server.source)
    assert list(tmp_path.iterdir()) == []


def test_a_pinned_hash_counts_and_not_the_one_the_server_lists(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(LINUX_ARCHIVE, archive_of({LINUX_PROGRAM: fake_program()}))
    pinned: ReleaseSource = ReleaseSource(server.source.base_url, retry_seconds=0.01)
    with pytest.raises(ChecksumError, match="expected 9aa00f7a60520094"):
        install_editor(release, tmp_path, host=LINUX, source=pinned)
    assert server.asked == [LINUX_ARCHIVE]


def test_a_release_that_does_not_list_the_file_is_refused(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.files[LINUX_ARCHIVE] = archive_of({LINUX_PROGRAM: fake_program()})
    server.files["SHA512-SUMS.txt"] = b"00  Godot_v4.7.2-stable_web_editor.zip\n"
    with pytest.raises(ChecksumError, match="no line for"):
        install_editor(release, tmp_path, host=LINUX, source=server.source)


def test_a_busy_server_is_asked_again_and_a_missing_file_is_not(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(LINUX_ARCHIVE, archive_of({LINUX_PROGRAM: fake_program()}))
    server.trouble[LINUX_ARCHIVE] = [503, 429]
    install_editor(release, tmp_path, host=LINUX, source=server.source)
    assert server.asked.count(LINUX_ARCHIVE) == 3
    server.asked.clear()
    del server.files[LINUX_ARCHIVE]
    with pytest.raises(DownloadError, match="404"):
        install_editor(release, tmp_path / "again", host=LINUX, source=server.source)
    assert server.asked.count(LINUX_ARCHIVE) == 1


def test_a_download_that_breaks_off_leaves_nothing_behind(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(LINUX_ARCHIVE, archive_of({LINUX_PROGRAM: fake_program()}))
    server.cut_short.add(LINUX_ARCHIVE)
    with pytest.raises(DownloadError, match="cannot download"):
        install_editor(release, tmp_path, host=LINUX, source=server.source)
    assert list(tmp_path.iterdir()) == []


def test_an_archive_that_reaches_outside_its_folder_is_refused(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(LINUX_ARCHIVE, archive_of({LINUX_PROGRAM: fake_program(), "../outside": b"x"}))
    with pytest.raises(ToolchainError, match="unsafe path"):
        install_editor(release, tmp_path / "root", host=LINUX, source=server.source)
    assert not (tmp_path / "outside").exists()


def test_a_folder_that_holds_something_else_is_left_alone(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    (tmp_path / "4.7.2-stable").mkdir()
    (tmp_path / "4.7.2-stable" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(ToolchainError, match="Remove it"):
        install_editor(release, tmp_path, host=LINUX, source=server.source)
    assert server.asked == []


def test_only_the_templates_asked_for_are_unpacked(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(TEMPLATES_ARCHIVE, archive_of(TEMPLATES))
    folder: Path = install_templates(release, ["linux/x86_64", "windows"], tmp_path, source=server.source)
    assert folder == tmp_path / "4.7.2.stable"
    assert {path.name for path in folder.iterdir()} == {
        RECORD_FILE,
        "version.txt",
        "icudt_godot.dat",
        "linux_release.x86_64",
        "windows_release_x86_64.exe",
    }


def test_templates_are_fetched_again_only_for_something_new_or_damaged(server: ReleaseServer, release: Release, tmp_path: Path) -> None:
    server.add(TEMPLATES_ARCHIVE, archive_of(TEMPLATES))
    folder: Path = install_templates(release, ["linux", "web"], tmp_path, source=server.source)
    server.asked.clear()
    install_templates(release, ["web"], tmp_path, source=server.source)
    assert server.asked == []
    install_templates(release, ["macos"], tmp_path, source=server.source)
    assert TEMPLATES_ARCHIVE in server.asked
    assert (folder / "macos.zip").read_bytes() == b"macos"
    server.asked.clear()
    (folder / "web_release.zip").write_bytes(b"w")
    install_templates(release, ["web"], tmp_path, source=server.source)
    assert (folder / "web_release.zip").read_bytes() == b"web"
    server.asked.clear()
    install_templates(release, ["macos", "linux", "web"], tmp_path, source=server.source)
    assert server.asked == []


@pytest.mark.parametrize("damage", ["", '{"files": {"web', "[]", '{"files": [], "requests": 3}'])
def test_a_damaged_record_is_no_proof_of_an_install(server: ReleaseServer, release: Release, tmp_path: Path, damage: str) -> None:
    server.add(TEMPLATES_ARCHIVE, archive_of(TEMPLATES))
    folder: Path = install_templates(release, ["web"], tmp_path, source=server.source)
    (folder / RECORD_FILE).write_text(damage, encoding="utf-8")
    server.asked.clear()
    install_templates(release, ["web"], tmp_path, source=server.source)
    assert TEMPLATES_ARCHIVE in server.asked
    server.asked.clear()
    install_templates(release, ["web"], tmp_path, source=server.source)
    assert server.asked == []


@pytest.mark.parametrize("request_text", ["linx", "linux/mips", "linux/arm", "linux/x86", "linux/release/"])
def test_a_template_name_that_matches_nothing_is_an_error(server: ReleaseServer, release: Release, tmp_path: Path, request_text: str) -> None:
    server.add(TEMPLATES_ARCHIVE, archive_of(TEMPLATES))
    with pytest.raises(ToolchainError, match="no export templates"):
        install_templates(release, [request_text], tmp_path, source=server.source)


def test_a_link_is_replaced_and_a_file_is_not(tmp_path: Path) -> None:
    program: Path = tmp_path / "Godot"
    program.write_bytes(fake_program())
    link: Path = tmp_path / "bin" / "godot"
    link_program(program, link)
    # Linking to the link itself is how a second run once made it point at itself.
    link_program(link, link)
    assert link.resolve() == program.resolve()
    os.unlink(link)
    link.write_text("mine", encoding="utf-8")
    with pytest.raises(ToolchainError, match="not a link"):
        link_program(program, link)
    assert link.read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize("text", ["4.7.2", "4.7.2-stable", "4.7.2.stable", "v4.7.2-stable"])
def test_a_version_can_be_written_in_the_usual_ways(text: str) -> None:
    assert parse_release(text).tag == "4.7.2-stable"


@pytest.mark.parametrize("text", ["", "4", "latest", "4.7.2-final", "4.7.2/../x"])
def test_a_version_that_is_none_is_refused(text: str) -> None:
    with pytest.raises(ToolchainError, match="is not a Godot version"):
        parse_release(text)
