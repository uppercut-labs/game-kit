"""An invented model for the tests: a six-sided top that bobs."""

from __future__ import annotations

from math import cos, hypot, pi, sin
from typing import TypeAlias

from uppercut_ps2_save_icon import Corner, IconModel, ease_between, texture_from_rgb

Vector: TypeAlias = tuple[float, float, float]


def stripes() -> bytes:
    """A texture of flat bands above and noise below, so that packing meets both runs and plain pixels."""
    pixels: bytearray = bytearray()
    for y in range(128):
        for x in range(128):
            value: int = (y // 16) * 30 if y < 64 else (x * 37 + y * 91) % 256
            pixels += bytes((value, 255 - value, 40))
    return texture_from_rgb(bytes(pixels))


def _normal(a: Vector, b: Vector, c: Vector) -> Vector:
    p: Vector = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    q: Vector = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    cross: Vector = (p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0])
    length: float = hypot(*cross)
    return cross[0] / length, cross[1] / length, cross[2] / length


def triangles(lift: float) -> list[tuple[Vector, Vector, Vector]]:
    ring: list[Vector] = [(1.5 * sin(pi * side / 3), lift, 1.5 * cos(pi * side / 3)) for side in range(6)]
    top: Vector = (0.0, 2.0 + lift, 0.0)
    foot: Vector = (0.0, -1.0 + lift, 0.0)
    faces: list[tuple[Vector, Vector, Vector]] = []
    for side in range(6):
        here: Vector = ring[side]
        following: Vector = ring[(side + 1) % 6]
        faces += [(here, following, top), (following, here, foot)]
    return faces


def kite(frames: int = 120) -> IconModel:
    corners: list[Corner] = []
    for low, high in zip(triangles(0.0), triangles(0.5), strict=True):
        normal: Vector = _normal(*low)
        for index in range(3):
            texel: tuple[float, float] = ((8.0, 8.0), (120.0, 8.0), (64.0, 56.0))[index]
            corners.append(Corner((low[index], high[index]), normal, texel))
    return IconModel(tuple(corners), stripes(), ease_between(frames), frames)
