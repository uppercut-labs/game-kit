"""The command, and cards read and written by mymc+, a separate program that shares no code with this one."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from uppercut_ps2_memory_card import MemoryCard, page_code, unformatted_card


def run(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    command: list[str] = [sys.executable, "-m", "uppercut_ps2_memory_card", *map(str, arguments)]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


def mymc(card: Path, *arguments: str | Path) -> str:
    pytest.importorskip("mymcplusplus", reason="needs mymc+, which the package's test extra installs")
    program: str | None = shutil.which("mymcplusplus", path=str(Path(sys.executable).parent))
    assert program is not None
    command: list[str] = [program, str(card), *map(str, arguments)]
    done: subprocess.CompletedProcess[str] = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=card.parent, check=False
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.fixture
def save(tmp_path: Path) -> Path:
    folder: Path = tmp_path / "BESLES-00000KITE"
    folder.mkdir()
    (folder / "scores.bin").write_bytes(bytes(range(256)) * 13)
    (folder / "empty.bin").write_bytes(b"")
    return folder


def test_a_save_goes_on_the_card_and_comes_off(save: Path, tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    assert run("new", card, "--time", "2026-05-01T12:00:00+00:00").returncode == 0
    assert run("add", card, save, "--time", "2026-05-01T12:00:00+00:00").returncode == 0
    listed: subprocess.CompletedProcess[str] = run("list", card, save.name)
    assert listed.stdout.splitlines() == [
        "2026-05-01 21:00:00         0  empty.bin",
        "2026-05-01 21:00:00      3328  scores.bin",
        "7993 KB free",
    ]
    assert run("extract", card, save.name, tmp_path / "out").returncode == 0
    assert (tmp_path / "out" / "scores.bin").read_bytes() == (save / "scores.bin").read_bytes()
    assert run("extract", card, f"{save.name}/empty.bin", tmp_path / "one").returncode == 0
    assert (tmp_path / "one").read_bytes() == b""
    assert run("add", card, save).returncode == 2
    assert run("add", card, save, "--replace", "--name", "OTHER").returncode == 0
    assert run("remove", card, "OTHER").returncode == 0
    checked: subprocess.CompletedProcess[str] = run("check", card)
    assert (checked.returncode, checked.stdout) == (0, f"{card}: 2 files, 16368 pages, good\n")


def test_mymc_reads_a_card_made_here(save: Path, tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    assert run("new", card).returncode == 0
    assert run("add", card, save).returncode == 0
    assert "No errors found." in mymc(card, "check")
    mymc(card, "extract", "-o", tmp_path / "theirs", f"{save.name}/scores.bin")
    assert (tmp_path / "theirs").read_bytes() == (save / "scores.bin").read_bytes()


def test_a_card_that_mymc_made_and_changed_is_read_here(save: Path, tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    mymc(card, "format")
    mymc(card, "mkdir", "KITE")
    mymc(card, "add", "-d", "KITE", save / "scores.bin", save / "empty.bin")
    opened: MemoryCard = MemoryCard.open(card)
    assert opened.read_folder("KITE") == {file.name: file.read_bytes() for file in save.iterdir()}
    assert opened.check().is_good()
    # And it can go on with it after a change made here.
    opened.write("KITE/scores.bin", b"new" * 5000)
    opened.save(card)
    assert "No errors found." in mymc(card, "check")


def test_new_will_not_write_over_a_card(tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    assert run("new", card, "--unformatted").returncode == 0
    assert card.read_bytes() == unformatted_card()
    assert run("new", card).returncode == 2
    assert card.read_bytes() == unformatted_card()
    assert "not a formatted" in run("check", card).stderr


def test_fill_and_a_full_card(save: Path, tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    run("new", card)
    assert run("fill", card, "3").returncode == 0
    full: bytes = card.read_bytes()
    refused: subprocess.CompletedProcess[str] = run("add", card, save)
    assert refused.returncode == 2
    assert "KB free" in refused.stderr
    assert card.read_bytes() == full


def test_check_exits_1_on_damage_and_2_on_no_card(tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    run("new", card)
    image: bytearray = bytearray(card.read_bytes())
    image[200 * 528] ^= 1
    card.write_bytes(image)
    damaged: subprocess.CompletedProcess[str] = run("check", card)
    assert damaged.returncode == 1
    assert "page 200 does not match" in damaged.stderr
    assert run("check", tmp_path / "missing").returncode == 2
    assert run("new", tmp_path / "x", "--time", "2026-05-01").returncode == 2


def test_a_name_that_would_leave_the_folder_is_not_extracted(tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    opened: MemoryCard = MemoryCard.blank()
    opened.write_folder("KITE", {"xx-escape": b"out"})
    image: bytes = opened.to_bytes()
    # A card from elsewhere can hold any name, and right check codes with it.
    renamed: bytearray = bytearray(image.replace(b"xx-escape", b"../escape"))
    page: int = renamed.index(b"../escape") // 528 * 528
    renamed[page + 512 : page + 524] = page_code(bytes(renamed[page : page + 512]))
    card.write_bytes(renamed)
    refused: subprocess.CompletedProcess[str] = run("extract", card, "KITE", tmp_path / "out")
    assert refused.returncode == 2
    assert "'../escape', which is not safe" in refused.stderr
    assert not (tmp_path / "escape").exists()


def test_a_damaged_file_is_not_extracted_as_if_it_were_good(tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    opened: MemoryCard = MemoryCard.blank()
    opened.write_folder("KITE", {"scores.bin": b"A" * 3000, "other.bin": b"B" * 3000})
    image: bytearray = bytearray(opened.to_bytes())
    image[image.index(b"A" * 400) + 5] ^= 1
    card.write_bytes(image)
    refused: subprocess.CompletedProcess[str] = run("extract", card, "KITE/scores.bin", tmp_path / "out")
    assert refused.returncode == 2
    assert "does not match its check code" in refused.stderr
    assert not (tmp_path / "out").exists()
    assert run("extract", card, "KITE/other.bin", tmp_path / "out").returncode == 0


def test_a_link_to_a_card_stays_a_link(tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    opened: MemoryCard = MemoryCard.blank()
    opened.write_folder("KITE", {"scores.bin": b"A"})
    opened.save(card)
    link: Path = tmp_path / "Mcd001.ps2"
    link.symlink_to(card)
    assert run("remove", link, "KITE").returncode == 0
    assert link.is_symlink()
    assert MemoryCard.open(card).entries() == ()


def test_the_files_macos_leaves_in_a_folder_are_no_save(save: Path, tmp_path: Path) -> None:
    for name in (".DS_Store", "._scores.bin"):
        (save / name).write_bytes(b"x")
    card: Path = tmp_path / "card.ps2"
    run("new", card)
    assert run("add", card, save).returncode == 0
    assert set(MemoryCard.open(card).read_folder(save.name)) == {"empty.bin", "scores.bin"}


def test_an_empty_folder_is_not_a_save(tmp_path: Path) -> None:
    card: Path = tmp_path / "card.ps2"
    run("new", card)
    (tmp_path / "nothing").mkdir()
    assert "is empty" in run("add", card, tmp_path / "nothing").stderr
