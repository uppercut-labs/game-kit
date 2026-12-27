"""An icon model: triangles that ease between shapes, with one 128 by 128 texture."""

from __future__ import annotations

import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import cos, pi
from typing import Final

from .icon_sys import SaveIconError, Vector

TEXTURE_SIDE: Final[int] = 128
TEXTURE_BYTES: Final[int] = TEXTURE_SIDE * TEXTURE_SIDE * 2
SHAPES_MAX: Final[int] = 8
# No document gives the browser's limit. This is about the most that has been seen to work.
CORNER_LIMIT: Final[int] = 1500
_MAGIC: Final[int] = 0x10000
_ANIMATION_TAG: Final[int] = 1
_TEXTURE_PLAIN: Final[int] = 0x07
_TEXTURE_PRESENT_BIT: Final[int] = 0x04
_TEXTURE_PACKED_BIT: Final[int] = 0x08
_ONE: Final[int] = 4096
_ONE_TEXEL: Final[int] = 32
_OPAQUE: Final[int] = 0x8000
_RUN_MAX: Final[int] = 0x7FFF
# Some readers take only counts from 0xFF00 up for plain pixels, so a longer stretch is written in parts.
_PLAIN_MAX: Final[int] = 0xFF
_FRAMES_MAX: Final[int] = 0xFFFFFFFF
_NEUTRAL: Final[tuple[int, int, int, int]] = (128, 128, 128, 128)
_HEADER: Final[struct.Struct] = struct.Struct("<3IfI")
_POINT: Final[struct.Struct] = struct.Struct("<4h")
_SURFACE: Final[struct.Struct] = struct.Struct("<4h2h4B")
_ANIMATION: Final[struct.Struct] = struct.Struct("<IIfII")
_TRACK: Final[struct.Struct] = struct.Struct("<II")
_KEY: Final[struct.Struct] = struct.Struct("<ff")


@dataclass(frozen=True)
class Corner:
    """
    One corner of a triangle. `positions` has a place for each shape, with Y up and Z toward the viewer, within 8 units
    of the middle. `normal` is one unit long. `texel` is a place on the texture, from 0 to 128 each way. `color`
    multiplies the texture, and 128 leaves it as it is.
    """

    positions: tuple[Vector, ...]
    normal: Vector
    texel: tuple[float, float]
    color: tuple[int, int, int, int] = _NEUTRAL


@dataclass(frozen=True)
class Key:
    """How much of a shape shows, from 0 to 1, at a time in frames."""

    time: float
    weight: float


@dataclass(frozen=True)
class Track:
    """One shape's weight over the loop."""

    shape: int
    keys: tuple[Key, ...]


@dataclass(frozen=True)
class IconModel:
    """
    A model. Three corners make a triangle, counter-clockwise seen from outside. `texture` is 32,768 bytes, 16 bits a
    pixel, as `texture_from_rgb` makes. `frames` is the loop's length, 60 to a second on an NTSC console.
    """

    corners: tuple[Corner, ...]
    texture: bytes
    tracks: tuple[Track, ...] = (Track(0, (Key(0.0, 1.0),)),)
    frames: int = 1
    speed: float = 1.0

    def shape_count(self) -> int:
        return len(self.corners[0].positions) if self.corners else 0


def ease_between(frames: int, *, steps: int = 8) -> tuple[Track, Track]:
    """
    Tracks for a model with two shapes that goes from the first to the second and back, once in `frames`. The weights
    follow a cosine through `steps` keys, always add to 1 and end where they start. Two steps give a straight line.
    """
    if frames < 1 or steps < 2 or steps % 2:
        raise ValueError("a loop needs at least one frame, and an even number of steps")
    first: list[Key] = []
    second: list[Key] = []
    for step in range(steps + 1):
        time: float = frames * step / steps
        # In 256ths, so the two weights add to exactly 1 as the console's floats hold them.
        weight: float = round((1 - cos(2 * pi * step / steps)) / 2 * 256) / 256
        first.append(Key(time, 1 - weight))
        second.append(Key(time, weight))
    return Track(0, tuple(first)), Track(1, tuple(second))


def texture_from_rgb(rgb: bytes) -> bytes:
    """A texture from 128 by 128 pixels of red, green and blue bytes, top row first, all of it opaque."""
    if len(rgb) != TEXTURE_SIDE * TEXTURE_SIDE * 3:
        raise ValueError(f"the texture is {len(rgb)} bytes of RGB; it must be 128 by 128 pixels, 49,152 bytes")
    levels: list[int] = [round(value * 31 / 255) for value in range(256)]
    return b"".join(
        struct.pack("<H", _OPAQUE | levels[rgb[at + 2]] << 10 | levels[rgb[at + 1]] << 5 | levels[rgb[at]])
        for at in range(0, len(rgb), 3)
    )


def _signed(value: float, scale: int, what: str) -> int:
    scaled: int = round(value * scale)
    if not -0x8000 <= scaled <= 0x7FFF:
        raise ValueError(f"{what} {value} is too far from zero for the file")
    return scaled


def _point_bytes(point: Vector, last: int, what: str) -> bytes:
    # The file's Y points down and its Z away. Turning both keeps the corners' order.
    return _POINT.pack(
        _signed(point[0], _ONE, what),
        _signed(-point[1], _ONE, what),
        _signed(-point[2], _ONE, what),
        last,
    )


def _corner_bytes(corner: Corner) -> bytes:
    if any(not 0 <= channel <= 255 for channel in corner.color):
        raise ValueError(f"the corner color {corner.color} is outside 0 to 255")
    points: list[bytes] = [_point_bytes(point, _ONE, "a corner at") for point in corner.positions]
    normal: bytes = _point_bytes(corner.normal, 0, "a normal of")
    texel: list[int] = [_signed(place, _ONE_TEXEL, "a texel at") for place in corner.texel]
    return b"".join(points) + normal + struct.pack("<2h4B", *texel, *corner.color)


def _pack_texture(texture: bytes) -> bytes:
    """The texture's run-length form: a count and one pixel to repeat, or a negative count and that many as they are."""
    pixels: tuple[int, ...] = struct.unpack(f"<{TEXTURE_BYTES // 2}H", texture)
    packed: bytearray = bytearray()
    plain: list[int] = []

    def flush_plain() -> None:
        for start in range(0, len(plain), _PLAIN_MAX):
            part: list[int] = plain[start : start + _PLAIN_MAX]
            packed.extend(struct.pack(f"<H{len(part)}H", 0x10000 - len(part), *part))
        plain.clear()

    position: int = 0
    while position < len(pixels):
        end: int = position + 1
        while end < len(pixels) and pixels[end] == pixels[position] and end - position < _RUN_MAX:
            end += 1
        if end - position < 3:
            plain.extend(pixels[position:end])
        else:
            flush_plain()
            packed += struct.pack("<HH", end - position, pixels[position])
        position = end
    flush_plain()
    return struct.pack("<I", len(packed)) + bytes(packed)


def _check_writable(model: IconModel, corner_limit: int) -> None:
    shapes: int = model.shape_count()
    if not model.corners or len(model.corners) % 3:
        raise ValueError(f"the model has {len(model.corners)} corners; it needs three for each triangle")
    if len(model.corners) > corner_limit:
        raise ValueError(f"the model has {len(model.corners)} corners; the limit is {corner_limit}")
    if not 1 <= shapes <= SHAPES_MAX:
        raise ValueError(f"the model has {shapes} shapes; it can have 1 to {SHAPES_MAX}")
    if any(len(corner.positions) != shapes for corner in model.corners):
        raise ValueError("some corners have more shapes than others")
    if len(model.texture) != TEXTURE_BYTES:
        raise ValueError(f"the texture is {len(model.texture)} bytes; it must be {TEXTURE_BYTES}")
    if sorted(track.shape for track in model.tracks) != list(range(shapes)):
        raise ValueError(f"the model has {shapes} shapes, and each needs one track")
    if any(not track.keys for track in model.tracks):
        raise ValueError("a track has no keys")
    if not 1 <= model.frames <= _FRAMES_MAX:
        raise ValueError(f"the loop is {model.frames} frames long; it needs at least one")


def write_icon_model(model: IconModel, *, packed: bool = False, corner_limit: int = CORNER_LIMIT) -> bytes:
    """
    An icon file. `packed` run-length codes the texture, which saves up to 32 KB of the card when it has large flat
    areas. Raises ValueError for a model that the file cannot hold.
    """
    _check_writable(model, corner_limit)
    kind: int = _TEXTURE_PLAIN | (_TEXTURE_PACKED_BIT if packed else 0)
    data: bytearray = bytearray(_HEADER.pack(_MAGIC, model.shape_count(), kind, 1.0, len(model.corners)))
    for corner in model.corners:
        data += _corner_bytes(corner)
    data += _ANIMATION.pack(_ANIMATION_TAG, model.frames, model.speed, 0, len(model.tracks))
    for track in model.tracks:
        data += _TRACK.pack(track.shape, len(track.keys))
        for key in track.keys:
            data += _KEY.pack(key.time, key.weight)
    data += _pack_texture(model.texture) if packed else model.texture
    return bytes(data)


def _unpack_texture(data: bytes, start: int) -> tuple[bytes, int]:
    size: int = struct.unpack_from("<I", data, start)[0]
    position: int = start + 4
    end: int = position + size
    if end > len(data):
        raise SaveIconError("the model's packed texture is cut short")
    pixels: bytearray = bytearray()
    while position + 2 <= end and len(pixels) < TEXTURE_BYTES:
        count: int = struct.unpack_from("<H", data, position)[0]
        position += 2
        if count & 0x8000:
            length: int = (0x10000 - count) * 2
            pixels += data[position : min(position + length, end)]
            position += length
        else:
            pixels += data[position : min(position + 2, end)] * count
            position += 2
    if len(pixels) != TEXTURE_BYTES or position != end:
        raise SaveIconError("the model's packed texture does not unpack to 128 by 128 pixels")
    return bytes(pixels), end


def _read_point(data: bytes, start: int) -> Vector:
    x, y, z, _ = _POINT.unpack_from(data, start)
    return x / _ONE, -y / _ONE, -z / _ONE


def _read_corners(data: bytes, start: int, count: int, shapes: int) -> Iterable[Corner]:
    stride: int = shapes * _POINT.size + _SURFACE.size
    for at in range(start, start + count * stride, stride):
        surface: int = at + shapes * _POINT.size
        u, v, red, green, blue, alpha = struct.unpack_from("<2h4B", data, surface + _POINT.size)
        yield Corner(
            positions=tuple(_read_point(data, at + shape * _POINT.size) for shape in range(shapes)),
            normal=_read_point(data, surface),
            texel=(u / _ONE_TEXEL, v / _ONE_TEXEL),
            color=(red, green, blue, alpha),
        )


def read_icon_model(data: bytes) -> IconModel:
    """
    The model in an icon file, whoever wrote it, with its texture unpacked. A model with no texture gets a white one.
    Bytes after the model's end are left out, as other readers do. `folder_problems` counts them.
    """
    return read_with_rest(data)[0]


def read_with_rest(data: bytes) -> tuple[IconModel, int]:
    """The model in an icon file, and how many bytes come after its end."""
    try:
        return _read_icon_model(data)
    except struct.error as error:
        raise SaveIconError(f"the model is cut short, at {len(data)} bytes") from error


def _read_icon_model(data: bytes) -> tuple[IconModel, int]:
    magic, shapes, kind, _, count = _HEADER.unpack_from(data)
    if magic != _MAGIC:
        raise SaveIconError("the model does not start with the icon file's number, 0x10000")
    if not 1 <= shapes <= SHAPES_MAX:
        raise SaveIconError(f"the model says it has {shapes} shapes; it can have 1 to {SHAPES_MAX}")
    position: int = _HEADER.size + count * (shapes * _POINT.size + _SURFACE.size)
    if position > len(data):
        raise SaveIconError(f"the model is cut short: {count} corners do not fit {len(data)} bytes")
    corners: tuple[Corner, ...] = tuple(_read_corners(data, _HEADER.size, count, shapes))
    tag, frames, speed, _, track_count = _ANIMATION.unpack_from(data, position)
    if tag != _ANIMATION_TAG:
        raise SaveIconError(f"the model's animation starts with {tag}, not {_ANIMATION_TAG}")
    position += _ANIMATION.size
    tracks: list[Track] = []
    for _ in range(track_count):
        shape, key_count = _TRACK.unpack_from(data, position)
        position += _TRACK.size
        keys: Sequence[Key] = [Key(*_KEY.unpack_from(data, position + at * _KEY.size)) for at in range(key_count)]
        position += key_count * _KEY.size
        tracks.append(Track(shape, tuple(keys)))
    texture: bytes = b"\xff" * TEXTURE_BYTES
    if kind & _TEXTURE_PRESENT_BIT:
        if kind & _TEXTURE_PACKED_BIT:
            texture, position = _unpack_texture(data, position)
        else:
            texture = data[position : position + TEXTURE_BYTES]
            position += len(texture)
            if len(texture) != TEXTURE_BYTES:
                raise SaveIconError(f"the model's texture is cut short, at {len(texture)} bytes of {TEXTURE_BYTES}")
    return IconModel(corners, texture, tuple(tracks), frames, speed), len(data) - position
