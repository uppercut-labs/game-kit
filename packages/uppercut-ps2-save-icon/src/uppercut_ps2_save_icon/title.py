"""A save's title as the console's browser stores it: two lines of 16 double-width Shift-JIS characters."""

from __future__ import annotations

from typing import Final

LINE_CHARACTERS: Final[int] = 16
_FIRST_PRINTABLE: Final[int] = 0x20
_LAST_PRINTABLE: Final[int] = 0x7E

# Adding a fixed offset to an ASCII letter gives its double-width form, but the double-width hyphen, apostrophe, quote
# and tilde that offset leads to are not in Shift-JIS. These are the codes the browser's font has for every symbol.
_SYMBOLS: Final[dict[str, int]] = {
    " ": 0x8140,
    "!": 0x8149,
    '"': 0x8168,
    "#": 0x8194,
    "$": 0x8190,
    "%": 0x8193,
    "&": 0x8195,
    "'": 0x8166,
    "(": 0x8169,
    ")": 0x816A,
    "*": 0x8196,
    "+": 0x817B,
    ",": 0x8143,
    "-": 0x817C,
    ".": 0x8144,
    "/": 0x815E,
    ":": 0x8146,
    ";": 0x8147,
    "<": 0x8183,
    "=": 0x8181,
    ">": 0x8184,
    "?": 0x8148,
    "@": 0x8197,
    "[": 0x816D,
    "\\": 0x815F,
    "]": 0x816E,
    "^": 0x814F,
    "_": 0x8151,
    "`": 0x814D,
    "{": 0x816F,
    "|": 0x8162,
    "}": 0x8170,
    "~": 0x8160,
}


def _ascii_code(character: str) -> int:
    if "0" <= character <= "9":
        return 0x824F + ord(character) - ord("0")
    if "A" <= character <= "Z":
        return 0x8260 + ord(character) - ord("A")
    if "a" <= character <= "z":
        return 0x8281 + ord(character) - ord("a")
    return _SYMBOLS[character]


_ASCII_BY_CODE: Final[dict[int, str]] = {
    _ascii_code(chr(code)): chr(code) for code in range(_FIRST_PRINTABLE, _LAST_PRINTABLE + 1)
}


def encode_text(text: str) -> bytes:
    """
    The browser's bytes for a line of text, two for each character. ASCII becomes its double-width form. Any other
    character must have a two-byte Shift-JIS code of its own, as kana and kanji do.
    """
    data: bytearray = bytearray()
    for character in text:
        if " " <= character <= "~":
            data += _ascii_code(character).to_bytes(2, "big")
            continue
        try:
            encoded: bytes = character.encode("shift_jis")
        except UnicodeEncodeError as error:
            raise ValueError(f"the browser has no character for {character!r}") from error
        if len(encoded) != 2:
            raise ValueError(f"{character!r} is not a double-width character, which the browser needs")
        data += encoded
    return bytes(data)


def decode_text(data: bytes) -> str:
    """The text of a line, with double-width letters, digits and symbols given back as ASCII."""
    text: list[str] = []
    position: int = 0
    while position < len(data):
        pair: bytes = data[position : position + 2]
        ascii_character: str | None = _ASCII_BY_CODE.get(int.from_bytes(pair, "big"))
        if ascii_character is not None:
            text.append(ascii_character)
            position += 2
            continue
        # Some games write half-width text, one byte a character.
        width: int = 2 if 0x81 <= pair[0] <= 0x9F or 0xE0 <= pair[0] <= 0xFC else 1
        text.append(pair[:width].decode("shift_jis", errors="replace"))
        position += width
    return "".join(text)


def split_title(title: str) -> tuple[str, str]:
    """
    A title's two lines. A newline in the title is the break. With none, a title of up to 16 characters stays on one
    line, and a longer one breaks at the last space that leaves both lines short enough, else after 16 characters.
    """
    if not title.strip():
        raise ValueError("the title is empty")
    lines: list[str] = title.split("\n")
    if len(lines) == 1:
        lines = _break_line(title)
    if len(lines) > 2 or any(len(line) > LINE_CHARACTERS for line in lines):
        raise ValueError(f"the title {title!r} does not fit two lines of {LINE_CHARACTERS} characters")
    return lines[0], lines[1]


def _break_line(title: str) -> list[str]:
    if len(title) <= LINE_CHARACTERS:
        return [title, ""]
    for space in range(LINE_CHARACTERS, 0, -1):
        if title[space] == " " and len(title) - space - 1 <= LINE_CHARACTERS:
            return [title[:space], title[space + 1 :]]
    return [title[:LINE_CHARACTERS], title[LINE_CHARACTERS:]]
