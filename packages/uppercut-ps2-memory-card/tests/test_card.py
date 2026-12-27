from __future__ import annotations

import random
import struct
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Final

import pytest
from plain_card import PlainCard, PlainEntry, slow_code

from uppercut_ps2_memory_card import (
    CARD_BYTES,
    CardCheck,
    CardError,
    CardFull,
    MemoryCard,
    chunk_code,
    kib_needed,
    unformatted_card,
)

NOON: Final[datetime] = datetime(2026, 5, 1, 12, 0, 5, tzinfo=timezone.utc)
SAVE: Final[str] = "BESLES-00000KITE"


def noise(size: int, seed: int = 1) -> bytes:
    return random.Random(seed).randbytes(size)


def kite_files() -> dict[str, bytes]:
    return {"icon.sys": noise(964, 1), "kite.icn": noise(33000, 2), "empty.bin": b"", "exact.bin": noise(2048, 3)}


@pytest.fixture(scope="module")
def blank_image() -> bytes:
    return MemoryCard.blank(when=NOON).to_bytes()


@pytest.fixture
def card(blank_image: bytes) -> MemoryCard:
    return MemoryCard(blank_image)


def test_the_check_code_matches_a_bit_by_bit_one() -> None:
    assert chunk_code(bytes(128)) == bytes((0x77, 0x7F, 0x7F))
    for seed in range(40):
        chunk: bytes = noise(128, seed)
        assert chunk_code(chunk) == slow_code(chunk)
    one_bit: bytes = bytes(77) + b"\x20" + bytes(50)
    assert chunk_code(one_bit) == slow_code(one_bit)
    with pytest.raises(ValueError):
        chunk_code(bytes(127))


def test_a_blank_card_is_formatted_and_empty(card: MemoryCard) -> None:
    image: bytes = card.to_bytes()
    assert len(image) == CARD_BYTES == 8_650_752
    assert card.entries() == ()
    assert card.free_kib() == 8000
    top: list[PlainEntry] = PlainCard(image).top()
    assert [(entry.name, entry.mode, entry.size) for entry in top] == [(".", 0x8427, 2), ("..", 0xA426, 0)]
    result: CardCheck = card.check()
    assert result.is_good()
    # Every page but the 16 of the spare block that a format leaves erased.
    assert result.pages_checked == 16384 - 16


def test_the_same_time_gives_the_same_card(blank_image: bytes) -> None:
    assert MemoryCard.blank(when=NOON).to_bytes() == blank_image
    assert MemoryCard.blank(when=NOON + timedelta(seconds=1)).to_bytes() != blank_image


def test_a_save_is_read_back_by_another_reader(card: MemoryCard) -> None:
    files: dict[str, bytes] = kite_files()
    card.write_folder(SAVE, files, when=NOON)
    plain: PlainCard = PlainCard(card.to_bytes())
    assert plain.files(SAVE) == files
    assert card.read_folder(SAVE) == files
    assert 8000 - card.free_kib() == kib_needed(files)
    own, up, first = plain.folder(SAVE)[:3]
    # The folder's own entry says where it is in its parent. The parent's says when the parent was made.
    assert (own.name, own.mode, own.size, own.cluster, own.parent_index) == (".", 0x8427, 0, 0, 2)
    assert (up.name, up.mode, up.size) == ("..", 0x8427, 0)
    assert first.mode == 0x8497
    # 12:00:05 in London is 21:00:05 on the card, which keeps Japan's time.
    assert first.created == struct.pack("<6BH", 0, 5, 0, 21, 1, 5, 2026)
    assert card.entries(SAVE)[0].modified == NOON
    assert card.check().is_good()


def test_a_file_written_again_keeps_its_place_when_it_fits(card: MemoryCard) -> None:
    card.write_folder(SAVE, kite_files(), when=NOON)
    before: PlainEntry = PlainCard(card.to_bytes()).folder(SAVE)[3]
    free: int = card.free_kib()
    changed: bytes = noise(32800, 9)
    card.write(f"{SAVE}/kite.icn", changed, when=NOON + timedelta(days=1))
    after: PlainEntry = PlainCard(card.to_bytes()).folder(SAVE)[3]
    assert (after.name, after.cluster, after.size, after.created) == ("kite.icn", before.cluster, 32800, before.created)
    assert card.read(f"{SAVE}/kite.icn") == changed
    assert card.free_kib() == free


@pytest.mark.parametrize("size", [0, 1, 1024, 1025, 70000])
def test_a_file_can_shrink_and_grow(card: MemoryCard, size: int) -> None:
    card.write_folder(SAVE, kite_files())
    for name in kite_files():
        card.write(f"{SAVE}/{name}", noise(size, 4))
    expected: dict[str, bytes] = dict.fromkeys(kite_files(), noise(size, 4))
    assert PlainCard(card.to_bytes()).files(SAVE) == expected
    assert 8000 - card.free_kib() == kib_needed(expected)
    assert card.check().lost_kib == 0


def test_a_folder_grows_past_its_first_cluster(card: MemoryCard) -> None:
    files: dict[str, bytes] = {f"replay{number:02}": bytes([number]) * 100 for number in range(25)}
    card.write_folder(SAVE, files)
    assert PlainCard(card.to_bytes()).files(SAVE) == files
    assert 8000 - card.free_kib() == kib_needed(files)


def test_removing_frees_the_space_and_the_place_is_used_again(card: MemoryCard) -> None:
    for name in ("ONE", "TWO", "THREE"):
        card.write_folder(name, kite_files())
    full: int = card.free_kib()
    card.remove("TWO")
    assert [entry.name for entry in card.entries()] == ["ONE", "THREE"]
    assert card.free_kib() == full + kib_needed(kite_files()) - 1
    card.write_folder("FOUR", kite_files())
    assert [entry.name for entry in PlainCard(card.to_bytes()).top()] == [".", "..", "ONE", "FOUR", "THREE"]
    assert card.free_kib() == full
    card.remove("ONE/kite.icn")
    assert set(card.read_folder("ONE")) == {"icon.sys", "empty.bin", "exact.bin"}
    assert card.check().is_good()


def test_folders_inside_folders(card: MemoryCard) -> None:
    card.make_folder("BOOT")
    card.make_folder("BOOT/deep")
    card.write("BOOT/deep/note.txt", b"kite")
    assert card.read("/BOOT/deep/note.txt") == b"kite"
    assert card.read_folder("BOOT") == {}
    assert card.entries("BOOT")[0].is_folder
    # The inner folder's parent entry is the outer folder's own.
    outer: PlainEntry = PlainCard(card.to_bytes()).top()[2]
    inner: PlainEntry = PlainCard(card.to_bytes()).folder("BOOT")[2]
    entries: list[PlainEntry] = PlainCard(card.to_bytes()).entries(inner.cluster, inner.size)
    assert (entries[0].cluster, entries[0].parent_index) == (outer.cluster, 2)
    assert entries[1].parent_index == 2
    card.remove("BOOT")
    assert card.free_kib() == 7999


def test_a_change_that_does_not_fit_leaves_the_card_as_it_was(card: MemoryCard) -> None:
    card.write_folder(SAVE, kite_files())
    card.leave_free(20)
    before: bytes = card.to_bytes()
    with pytest.raises(CardFull, match="20 KB free"):
        card.write(f"{SAVE}/new.bin", noise(30000))
    with pytest.raises(CardFull):
        card.write(f"{SAVE}/exact.bin", noise(40000))
    # Replacing a save with a bigger one must not lose the old one.
    with pytest.raises(CardFull):
        card.write_folder(SAVE, {"big.bin": noise(90000)}, replace_old=True)
    assert card.to_bytes() == before
    card.write_folder(SAVE, {"big.bin": noise(50000)}, replace_old=True)
    assert card.read_folder(SAVE) == {"big.bin": noise(50000)}


def test_a_failed_change_leaves_erased_pages_erased(blank_image: bytes) -> None:
    # A console erases a block before it writes, so a card in use has pages with nothing in them, not even a code.
    image: bytearray = bytearray(blank_image)
    first: int = (41 + 1) * 2
    image[first * 528 : (first + 40) * 528] = b"\xff" * (40 * 528)
    card: MemoryCard = MemoryCard(bytes(image))
    with pytest.raises(CardFull):
        card.write_folder(SAVE, {"small.bin": noise(5000), "big.bin": bytes(CARD_BYTES)})
    assert card.to_bytes() == bytes(image)


def test_a_save_of_the_same_name_is_kept_unless_told(card: MemoryCard) -> None:
    card.write_folder(SAVE, kite_files())
    with pytest.raises(FileExistsError):
        card.write_folder(SAVE, {"icon.sys": b"x"})
    assert card.read_folder(SAVE) == kite_files()


def test_only_the_space_a_console_hands_out_is_used(card: MemoryCard) -> None:
    # The save's folder takes 2 KB for its three entries, and its own entry in the top folder takes 1.
    with pytest.raises(CardFull):
        card.write_folder(SAVE, {"all.bin": bytes(7998 * 1024)})
    card.write_folder(SAVE, {"all.bin": bytes(7997 * 1024)})
    assert card.free_kib() == 0
    # The last cluster went to the folder's second half.
    assert PlainCard(card.to_bytes()).chain(1) == [1, 8000]


@pytest.mark.parametrize("kib", [0, 1, 96, 8000])
def test_a_card_can_be_left_with_any_space(card: MemoryCard, kib: int) -> None:
    card.leave_free(kib)
    assert card.free_kib() == kib
    result: CardCheck = card.check()
    assert result.is_good()
    assert result.lost_kib == 8000 - kib
    with pytest.raises(CardFull):
        card.leave_free(kib + 1)


def test_an_image_without_check_codes_works_and_says_so(card: MemoryCard) -> None:
    whole: bytes = card.to_bytes()
    bare: MemoryCard = MemoryCard(b"".join(whole[at : at + 512] for at in range(0, len(whole), 528)))
    bare.write_folder(SAVE, kite_files())
    assert bare.read_folder(SAVE) == kite_files()
    result: CardCheck = bare.check()
    assert result.pages_checked == 0
    assert result.is_good()


def cluster_place(card: MemoryCard, cluster: int) -> int:
    """Where the image keeps what follows a data cluster."""
    return (9 * 2 + cluster // 128) * 528 + cluster % 128 * 4


def follow(card: MemoryCard, cluster: int, value: int) -> MemoryCard:
    """The card with one line of its table changed, and its codes right."""
    image: bytearray = bytearray(card.to_bytes())
    at: int = cluster_place(card, cluster)
    struct.pack_into("<I", image, at, value)
    page: int = at // 528 * 528
    code: bytes = b"".join(slow_code(bytes(image[page + part : page + part + 128])) for part in range(0, 512, 128))
    image[page + 512 : page + 524] = code
    return MemoryCard(bytes(image))


def test_each_kind_of_damage_is_found(card: MemoryCard) -> None:
    card.write_folder(SAVE, {"one.bin": noise(5000), "two.bin": noise(5000)})
    one, two = (entry.cluster for entry in PlainCard(card.to_bytes()).folder(SAVE)[2:])
    damage: dict[str, MemoryCard] = {
        "is free": follow(card, one + 1, 0x7FFFFFFF),
        "needs 5 clusters and has 2": follow(card, one + 1, 0xFFFFFFFF),
        "shares cluster": follow(card, two, 0x80000000 | one),
        "goes round": follow(card, one + 1, 0x80000000 | one),
        "does not have": follow(card, one + 1, 0x80000000 | 9000),
    }
    for message, broken in damage.items():
        result: CardCheck = broken.check()
        assert not result.is_good()
        assert result.damaged_pages == ()
        found: str = "\n".join(result.problems)
        assert message in found, message
        if message != "shares cluster":
            with pytest.raises(CardError, match=message if "needs" not in message else "should be 5000 bytes"):
                broken.read(f"{SAVE}/one.bin")


@pytest.mark.parametrize("target", ["the top folder", "itself"])
def test_a_folder_that_leads_back_to_a_folder_it_is_in_is_not_removed(card: MemoryCard, target: str) -> None:
    card.make_folder("OUTER")
    card.make_folder("OUTER/INNER")
    outer: PlainEntry = PlainCard(card.to_bytes()).top()[2]
    entries: list[PlainEntry] = PlainCard(card.to_bytes()).folder("OUTER")
    image: bytearray = bytearray(card.to_bytes())
    at: int = image.index(b"INNER\0") - 0x40
    assert struct.unpack_from("<I", image, at + 16)[0] == entries[2].cluster
    struct.pack_into("<I", image, at + 16, 0 if target == "the top folder" else outer.cluster)
    struct.pack_into("<I", image, at + 4, 3)
    image[at + 512 : at + 524] = b"".join(slow_code(bytes(image[at + part : at + part + 128])) for part in range(0, 512, 128))
    broken: MemoryCard = MemoryCard(bytes(image))
    assert "shares cluster" in "".join(broken.check().problems)
    with pytest.raises(CardError, match="is inside itself"):
        broken.remove("OUTER")
    assert broken.to_bytes() == bytes(image)


def test_what_reached_the_card_of_a_cut_file_can_be_read(card: MemoryCard) -> None:
    card.write_folder(SAVE, {"one.bin": noise(5000)})
    first: int = PlainCard(card.to_bytes()).folder(SAVE)[2].cluster
    cut: MemoryCard = follow(card, first + 1, 0xFFFFFFFF)
    assert cut.read(f"{SAVE}/one.bin", allow_short=True) == noise(5000)[:2048]


def test_a_flipped_bit_is_found_on_its_page(card: MemoryCard) -> None:
    card.write_folder(SAVE, kite_files())
    image: bytearray = bytearray(card.to_bytes())
    image[100 * 528 + 300] ^= 0x10
    result: CardCheck = MemoryCard(bytes(image)).check()
    assert result.damaged_pages == (100,)
    assert not result.is_good()


def test_a_change_does_not_hide_damage(card: MemoryCard) -> None:
    card.write_folder(SAVE, {"scores.bin": noise(3000)})
    clean: bytes = card.to_bytes()
    # One bit of the entry's size, and one of the table. A change writes both pages, with codes that fit.
    for at in (clean.index(b"scores.bin") - 0x40 + 6, 18 * 528 + 206):
        broken: bytearray = bytearray(clean)
        broken[at] ^= 1
        damaged: MemoryCard = MemoryCard(bytes(broken))
        pages: tuple[int, ...] = damaged.check().damaged_pages
        assert pages == (at // 528,)
        with pytest.raises(CardError, match="does not match its check code"):
            damaged.write(f"{SAVE}/scores.bin", b"new")
        assert damaged.check().damaged_pages == pages
        assert damaged.to_bytes() == bytes(broken)


def test_what_a_damaged_file_still_holds_can_be_read(card: MemoryCard) -> None:
    card.write_folder(SAVE, {"scores.bin": b"A" * 3000})
    image: bytearray = bytearray(card.to_bytes())
    image[image.index(b"A" * 400)] = ord("B")
    damaged: MemoryCard = MemoryCard(bytes(image))
    with pytest.raises(CardError, match="does not match its check code"):
        damaged.read_folder(SAVE)
    assert damaged.read(f"{SAVE}/scores.bin", allow_short=True) == b"B" + b"A" * 2999


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda image: unformatted_card(), "not a formatted"),
        (lambda image: b"", "not a formatted"),
        (lambda image: image[:-528], "does not fit the 8192 clusters"),
        (lambda image: image[:0x28] + b"\x00\x04" + image[0x2A:], "pages of 1024 bytes"),
        (lambda image: image[:0x38] + b"\xff\xff\x00\x00" + image[0x3C:], "its data does not fit"),
        (lambda image: image[:0x50] + bytes(4) + image[0x54:], "where the table is"),
        (lambda image: image[: 16 * 528] + bytes(512) + image[16 * 528 + 512 :], "table of clusters is damaged"),
    ],
)
def test_an_image_that_is_not_a_good_card_is_refused(blank_image: bytes, change: object, message: str) -> None:
    assert callable(change)
    with pytest.raises(CardError, match=message):
        MemoryCard(change(blank_image))


def test_paths_and_names_that_make_no_sense_are_refused(card: MemoryCard) -> None:
    card.write_folder(SAVE, kite_files())
    for name in ("a" * 32, "what?", "tab\t", "kité", ".."):
        with pytest.raises(ValueError):
            card.make_folder(name)
    with pytest.raises(ValueError):
        card.read("/")
    with pytest.raises(FileNotFoundError):
        card.read(f"{SAVE}/missing")
    with pytest.raises(FileNotFoundError):
        card.write("NOWHERE/file", b"")
    with pytest.raises(FileNotFoundError):
        card.remove("NOWHERE")
    with pytest.raises(IsADirectoryError):
        card.read(SAVE)
    with pytest.raises(IsADirectoryError):
        card.write(SAVE, b"")
    with pytest.raises(NotADirectoryError):
        card.entries(f"{SAVE}/icon.sys")
    with pytest.raises(ValueError, match="time zone"):
        card.write(f"{SAVE}/x", b"", when=NOON.replace(tzinfo=None))
    assert card.check().is_good()


def test_save_replaces_the_file_whole_and_can_keep_the_old_one(card: MemoryCard, tmp_path: Path) -> None:
    path: Path = tmp_path / "Mcd001.ps2"
    card.save(path, backup=True)
    old: bytes = path.read_bytes()
    path.chmod(0o640)
    card.write_folder(SAVE, kite_files())
    card.save(path, backup=True)
    assert sorted(file.name for file in tmp_path.iterdir()) == ["Mcd001.ps2", "Mcd001.ps2.bak"]
    assert (tmp_path / "Mcd001.ps2.bak").read_bytes() == old
    if sys.platform != "win32":  # Which has no such modes.
        assert path.stat().st_mode & 0o777 == 0o640
    assert MemoryCard.open(path).read_folder(SAVE) == kite_files()


def test_a_save_that_cannot_finish_leaves_no_part_behind(card: MemoryCard, tmp_path: Path) -> None:
    folder: Path = tmp_path / "Mcd001.ps2"
    folder.mkdir()
    with pytest.raises(OSError):
        card.save(folder)
    assert [file.name for file in tmp_path.iterdir()] == ["Mcd001.ps2"]
