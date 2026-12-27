"""icon.sys, the 964-byte file that names a save, lights it and points at its icon models."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Final, TypeAlias

from .title import decode_text, encode_text, split_title

ICON_SYS_BYTES: Final[int] = 964
OPACITY_MAX: Final[int] = 128
_MAGIC: Final[bytes] = b"PS2D"
_TITLE_BYTES: Final[int] = 68
_NAME_BYTES: Final[int] = 64
# A file name on a memory card holds 31 characters.
_NAME_CHARACTERS: Final[int] = 31
_LAYOUT: Final[struct.Struct] = struct.Struct("<4sHHII16I12f16f68s64s64s64s512x")

Color: TypeAlias = tuple[int, int, int]
Vector: TypeAlias = tuple[float, float, float]


class SaveIconError(ValueError):
    """A save's icon file does not hold what the browser needs."""


@dataclass(frozen=True)
class Light:
    """One of the browser's three lights: the way it shines, and its red, green and blue from 0 to 1."""

    direction: Vector
    color: Vector


@dataclass(frozen=True)
class IconSys:
    """
    What icon.sys says. `title` has a newline where the second line starts, or none, and then `split_title` finds the
    break. The names are of the models shown in the list, while the save is copied and while it is deleted.
    `background` is the four corners, top left, top right, bottom left, bottom right, each from 0 to 255, drawn over the
    browser's own at `background_opacity` of 128.
    """

    title: str
    icon: str
    copy_icon: str | None = None
    delete_icon: str | None = None
    background: tuple[Color, Color, Color, Color] = ((20, 20, 20), (20, 20, 20), (64, 64, 64), (64, 64, 64))
    background_opacity: int = 96
    lights: tuple[Light, Light, Light] = (
        Light((0.5, 0.5, 0.5), (0.5, 0.5, 0.5)),
        Light((0.0, -0.4, -0.1), (0.4, 0.4, 0.4)),
        Light((-0.5, -0.5, 0.5), (0.2, 0.2, 0.2)),
    )
    ambient: Vector = (0.3, 0.3, 0.3)

    def model_names(self) -> tuple[str, str, str]:
        """The three model files, with the list's own standing in for one that is not named."""
        return self.icon, self.copy_icon or self.icon, self.delete_icon or self.icon


def _name_bytes(name: str) -> bytes:
    if not name or len(name) > _NAME_CHARACTERS or not name.isascii() or not name.isprintable() or "/" in name:
        raise ValueError(f"{name!r} is not a file name a memory card can hold")
    return name.encode("ascii")


def _check_ranges(icon: IconSys) -> None:
    if not 0 <= icon.background_opacity <= OPACITY_MAX:
        raise ValueError(f"background_opacity is {icon.background_opacity}; it goes from 0 to {OPACITY_MAX}")
    if any(not 0 <= channel <= 255 for corner in icon.background for channel in corner):
        raise ValueError("a background color is outside 0 to 255")
    if any(not 0 <= channel <= 1 for light in icon.lights for channel in light.color):
        raise ValueError("a light's color is outside 0 to 1")
    if any(not 0 <= channel <= 1 for channel in icon.ambient):
        raise ValueError("the ambient light is outside 0 to 1")


def write_icon_sys(icon: IconSys) -> bytes:
    """icon.sys, ready to write beside the save. Raises ValueError for what the file cannot say."""
    _check_ranges(icon)
    first, second = (encode_text(line) for line in split_title(icon.title))
    corners: list[int] = [value for corner in icon.background for value in (*corner, 0)]
    directions: list[float] = [value for light in icon.lights for value in (*light.direction, 0.0)]
    colors: list[float] = [value for light in icon.lights for value in (*light.color, 0.0)]
    # The second word is the title's break, counted in bytes.
    return _LAYOUT.pack(
        _MAGIC,
        0,
        len(first),
        0,
        icon.background_opacity,
        *corners,
        *directions,
        *colors,
        *icon.ambient,
        0.0,
        first + second,
        *(_name_bytes(name) for name in icon.model_names()),
    )


def _title_of(field: bytes, line_break: int) -> str:
    # No byte of a double-width character is zero, so the first zero ends the title.
    end: int = field.find(b"\0")
    title: bytes = field if end < 0 else field[:end]
    first: str = decode_text(title[:line_break])
    second: str = decode_text(title[line_break:])
    return f"{first}\n{second}" if second else first


def _vector(values: tuple[float, ...], start: int) -> Vector:
    return values[start], values[start + 1], values[start + 2]


def _color(values: tuple[int, ...], start: int) -> Color:
    return values[start], values[start + 1], values[start + 2]


def _name_of(field: bytes) -> str:
    try:
        return field.split(b"\0", 1)[0].decode("ascii")
    except UnicodeDecodeError as error:
        raise SaveIconError("icon.sys names a model with characters a memory card cannot hold") from error


def read_icon_sys(data: bytes) -> IconSys:
    """What an icon.sys says, whoever wrote it."""
    if len(data) != ICON_SYS_BYTES:
        raise SaveIconError(f"icon.sys is {len(data)} bytes; it must be {ICON_SYS_BYTES}")
    if data[:4] != _MAGIC:
        raise SaveIconError("icon.sys does not start with PS2D")
    line_break: int = struct.unpack_from("<H", data, 6)[0]
    if line_break > _TITLE_BYTES:
        raise SaveIconError(f"icon.sys breaks its title at byte {line_break}, past its end")
    opacity: int = struct.unpack_from("<I", data, 12)[0]
    corners: tuple[int, ...] = struct.unpack_from("<16I", data, 16)
    directions: tuple[float, ...] = struct.unpack_from("<12f", data, 80)
    colors: tuple[float, ...] = struct.unpack_from("<16f", data, 128)
    names: tuple[bytes, bytes, bytes] = struct.unpack_from("<64s64s64s", data, 192 + _TITLE_BYTES)
    return IconSys(
        title=_title_of(data[192 : 192 + _TITLE_BYTES], line_break),
        icon=_name_of(names[0]),
        copy_icon=_name_of(names[1]),
        delete_icon=_name_of(names[2]),
        background=(_color(corners, 0), _color(corners, 4), _color(corners, 8), _color(corners, 12)),
        background_opacity=opacity,
        lights=(
            Light(_vector(directions, 0), _vector(colors, 0)),
            Light(_vector(directions, 4), _vector(colors, 4)),
            Light(_vector(directions, 8), _vector(colors, 8)),
        ),
        ambient=_vector(colors, 12),
    )
