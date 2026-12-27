"""Draws a model to a PNG, from the file's own numbers, with nothing but the standard library."""

from __future__ import annotations

import struct
import zlib
from math import cos, hypot, radians, sin
from typing import Final

from .icon_sys import Vector
from .model import TEXTURE_SIDE, Corner, IconModel, Track

_BACKGROUND: Final[tuple[int, int, int]] = (40, 40, 48)
_LIGHT: Final[Vector] = (0.51, 0.40, 0.76)
_AMBIENT: Final[float] = 0.55
_DIFFUSE: Final[float] = 0.6
# How much of the picture the model may fill.
_FILL: Final[float] = 0.45


def _weight_at(track: Track, frame: float) -> float:
    if not track.keys:
        return 0.0
    previous: tuple[float, float] = (track.keys[0].time, track.keys[0].weight)
    for key in track.keys:
        if key.time >= frame:
            span: float = key.time - previous[0]
            if span <= 0:
                return key.weight
            return previous[1] + (key.weight - previous[1]) * (frame - previous[0]) / span
        previous = (key.time, key.weight)
    return previous[1]


def _posed(model: IconModel, corner: Corner, weights: dict[int, float]) -> Vector:
    if model.shape_count() == 1:
        # A model with one shape shows all of it, whatever weight its file gives.
        return corner.positions[0]
    x, y, z = (
        sum(weights.get(shape, 0.0) * position[axis] for shape, position in enumerate(corner.positions))
        for axis in range(3)
    )
    return x, y, z


def _turned(point: Vector, angle: float) -> Vector:
    x, y, z = point
    return x * cos(angle) + z * sin(angle), y, z * cos(angle) - x * sin(angle)


def _texture_colors(texture: bytes) -> list[tuple[int, int, int]]:
    pixels: tuple[int, ...] = struct.unpack(f"<{TEXTURE_SIDE * TEXTURE_SIDE}H", texture)
    return [((p & 31) * 255 // 31, (p >> 5 & 31) * 255 // 31, (p >> 10 & 31) * 255 // 31) for p in pixels]


class _Canvas:
    """A square picture and the depth of what is drawn on it."""

    def __init__(self, side: int, texture: bytes) -> None:
        self.side: Final[int] = side
        self.pixels: Final[bytearray] = bytearray(bytes(_BACKGROUND) * (side * side))
        self._depth: Final[list[float]] = [float("-inf")] * (side * side)
        self._texels: Final[list[tuple[int, int, int]]] = _texture_colors(texture)

    def triangle(self, places: list[Vector], corners: tuple[Corner, ...], shade: float) -> None:
        a, b, c = places
        area: float = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        # Y points down here, so a triangle seen from its front has a negative area. The browser leaves the rest out.
        if area >= 0:
            return
        left: int = max(0, int(min(a[0], b[0], c[0])))
        right: int = min(self.side - 1, int(max(a[0], b[0], c[0])) + 1)
        top: int = max(0, int(min(a[1], b[1], c[1])))
        bottom: int = min(self.side - 1, int(max(a[1], b[1], c[1])) + 1)
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                second: float = ((x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])) / area
                third: float = ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / area
                weights: tuple[float, float, float] = (1 - second - third, second, third)
                if min(weights) >= 0:
                    self._pixel(y * self.side + x, places, corners, weights, shade)

    def _pixel(
        self,
        at: int,
        places: list[Vector],
        corners: tuple[Corner, ...],
        weights: tuple[float, float, float],
        shade: float,
    ) -> None:
        depth: float = sum(weight * place[2] for weight, place in zip(weights, places, strict=True))
        if depth <= self._depth[at]:
            return
        self._depth[at] = depth
        u, v = (
            min(TEXTURE_SIDE - 1, max(0, int(sum(w * k.texel[axis] for w, k in zip(weights, corners, strict=True)))))
            for axis in (0, 1)
        )
        texel: tuple[int, int, int] = self._texels[v * TEXTURE_SIDE + u]
        for channel in range(3):
            tint: float = sum(w * k.color[channel] for w, k in zip(weights, corners, strict=True)) / 128
            self.pixels[at * 3 + channel] = min(255, round(texel[channel] * tint * shade))


def render(model: IconModel, *, frame: float = 0.0, turn: float = 0.0, side: int = 320) -> bytes:
    """
    The model at a frame of its loop, turned by `turn` degrees, as `side` by `side` pixels of RGB. It is sized to fit.
    One light stands in for the browser's three, so this checks shape, facing and texture, not the final look.
    """
    if side < 1:
        raise ValueError("the picture needs at least one pixel")
    if not model.corners:
        raise ValueError("the model has no triangles to draw")
    weights: dict[int, float] = {track.shape: _weight_at(track, frame) for track in model.tracks}
    points: list[Vector] = [_posed(model, corner, weights) for corner in model.corners]
    middle: list[float] = [(min(p[axis] for p in points) + max(p[axis] for p in points)) / 2 for axis in range(3)]
    centered: list[Vector] = [(p[0] - middle[0], p[1] - middle[1], p[2] - middle[2]) for p in points]
    scale: float = side * _FILL / (max(hypot(*point) for point in centered) or 1.0)
    canvas: _Canvas = _Canvas(side, model.texture)
    angle: float = radians(turn)
    for first in range(0, len(points) - 2, 3):
        corners: tuple[Corner, ...] = model.corners[first : first + 3]
        seen: list[Vector] = [_turned(point, angle) for point in centered[first : first + 3]]
        places: list[Vector] = [(side / 2 + p[0] * scale, side / 2 - p[1] * scale, p[2]) for p in seen]
        normal: Vector = _turned(corners[0].normal, angle)
        lit: float = max(0.0, sum(a * b for a, b in zip(normal, _LIGHT, strict=True)))
        canvas.triangle(places, corners, _AMBIENT + _DIFFUSE * lit)
    return bytes(canvas.pixels)


def png_bytes(rgb: bytes, side: int) -> bytes:
    """A square RGB picture as a PNG file."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows: bytes = b"".join(b"\0" + rgb[y * side * 3 : (y + 1) * side * 3] for y in range(side))
    header: bytes = struct.pack(">2I5B", side, side, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
