from __future__ import annotations

from dataclasses import replace
from typing import Final
from unicodedata import normalize

import pytest
from plain_reader import plain_names, plain_title

from uppercut_ps2_save_icon import (
    IconSys,
    Light,
    SaveIconError,
    decode_text,
    encode_text,
    read_icon_sys,
    split_title,
    write_icon_sys,
)

PRINTABLE: Final[str] = "".join(chr(code) for code in range(0x20, 0x7F))


def test_every_printable_character_has_a_double_width_code_and_comes_back() -> None:
    data: bytes = encode_text(PRINTABLE)
    assert len(data) == 2 * len(PRINTABLE)
    assert decode_text(data) == PRINTABLE


@pytest.mark.parametrize("title", ["Kite-Run", "Ada's Kite", 'The "Big" One', "Wind ~ Rain"])
def test_the_characters_that_a_fixed_offset_cannot_reach_are_written(title: str) -> None:
    data: bytes = write_icon_sys(IconSys(title, "kite.icn"))
    first, second = plain_title(data)
    # Python reads the browser's quote marks and dashes as their typographic forms.
    plain: str = normalize("NFKC", first + second).translate({0x2212: "-", 0x2019: "'", 0x201D: '"', 0x301C: "~"})
    assert plain == title
    assert read_icon_sys(data).title == title


def test_letters_and_digits_match_the_full_width_forms_python_knows() -> None:
    text: str = "ABYZabyz0189!?&#"
    assert encode_text(text).decode("shift_jis") == "".join(chr(ord(character) + 0xFEE0) for character in text)


def test_kana_and_kanji_are_kept_and_half_width_kana_is_refused() -> None:
    assert decode_text(encode_text("凧あげ")) == "凧あげ"
    with pytest.raises(ValueError, match="double-width"):
        encode_text("ｱ")
    with pytest.raises(ValueError, match="no character"):
        encode_text("Kite 🪁")


@pytest.mark.parametrize(
    ("title", "lines"),
    [
        ("Kite", ("Kite", "")),
        ("Sixteen letters!", ("Sixteen letters!", "")),
        ("Kites of the North Sea", ("Kites of the", "North Sea")),
        ("Kite\nSaved flight", ("Kite", "Saved flight")),
        ("Abcdefghijklmnopqrstuvwxyz", ("Abcdefghijklmnop", "qrstuvwxyz")),
    ],
)
def test_a_title_breaks_into_two_lines(title: str, lines: tuple[str, str]) -> None:
    assert split_title(title) == lines
    data: bytes = write_icon_sys(IconSys(title, "kite.icn"))
    # The break is counted in bytes, two for each character of the first line.
    assert int.from_bytes(data[6:8], "little") == 2 * len(lines[0])
    assert normalize("NFKC", plain_title(data)[1]) == lines[1]


@pytest.mark.parametrize("title", ["", "  ", "a" * 33, "Kite\n" + "b" * 17, "one\ntwo\nthree"])
def test_a_title_that_does_not_fit_is_refused(title: str) -> None:
    with pytest.raises(ValueError, match="title"):
        write_icon_sys(IconSys(title, "kite.icn"))


def test_the_other_fields_land_where_the_layout_puts_them() -> None:
    icon: IconSys = IconSys(
        "Kite",
        "kite.icn",
        delete_icon="fall.icn",
        background=((1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 12)),
        background_opacity=72,
        lights=(
            Light((0.5, 0.25, 0.75), (1.0, 0.0, 0.5)),
            Light((-1.0, 0.0, 0.0), (0.25, 0.25, 0.25)),
            Light((0.0, -1.0, 0.0), (0.0, 0.125, 0.0)),
        ),
        ambient=(0.5, 0.25, 0.125),
    )
    data: bytes = write_icon_sys(icon)
    assert data[:4] == b"PS2D"
    assert plain_names(data) == ["kite.icn", "kite.icn", "fall.icn"]
    assert data[12:16] == (72).to_bytes(4, "little")
    assert [int.from_bytes(data[at : at + 4], "little") for at in range(16, 80, 4)] == [
        *(1, 2, 3, 0, 4, 5, 6, 0),
        *(7, 8, 9, 0, 10, 11, 12, 0),
    ]
    assert data[452:] == bytes(512)
    assert read_icon_sys(data) == replace(icon, copy_icon="kite.icn")


@pytest.mark.parametrize(
    "icon",
    [
        IconSys("Kite", "a" * 32),
        IconSys("Kite", ""),
        IconSys("Kite", "folder/kite.icn"),
        IconSys("Kite", "kite.icn", background_opacity=129),
        IconSys("Kite", "kite.icn", background=((256, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0))),
        IconSys("Kite", "kite.icn", ambient=(1.5, 0.0, 0.0)),
    ],
)
def test_what_the_file_cannot_say_is_refused(icon: IconSys) -> None:
    with pytest.raises(ValueError):
        write_icon_sys(icon)


def test_a_damaged_icon_sys_is_refused() -> None:
    good: bytes = write_icon_sys(IconSys("Kite", "kite.icn"))
    with pytest.raises(SaveIconError, match="963 bytes"):
        read_icon_sys(good[:-1])
    with pytest.raises(SaveIconError, match="PS2D"):
        read_icon_sys(b"XXXX" + good[4:])
    with pytest.raises(SaveIconError, match="breaks its title"):
        read_icon_sys(good[:6] + (400).to_bytes(2, "little") + good[8:])


def test_a_half_width_title_from_another_game_is_read() -> None:
    good: bytearray = bytearray(write_icon_sys(IconSys("Kite", "kite.icn")))
    good[6:8] = (4).to_bytes(2, "little")
    good[192:260] = b"KITEFLIGHT".ljust(68, b"\0")
    assert read_icon_sys(bytes(good)).title == "KITE\nFLIGHT"
