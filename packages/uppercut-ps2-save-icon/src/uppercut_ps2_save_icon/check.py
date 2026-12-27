"""Finds what the browser would show wrong in a model or a save's icon files, from the written files alone."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import pairwise
from math import dist, hypot
from pathlib import Path
from typing import Final

from .icon_sys import IconSys, SaveIconError, Vector, read_icon_sys
from .model import CORNER_LIMIT, TEXTURE_SIDE, Corner, IconModel, read_with_rest

_NORMAL_SLACK: Final[float] = 0.002
_WEIGHT_SLACK: Final[float] = 1e-5


def _facing(triangle: tuple[Corner, ...], shape: int) -> Vector:
    a, b, c = (corner.positions[shape] for corner in triangle)
    p: Vector = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    q: Vector = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    return p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _surface_problems(model: IconModel) -> Iterator[str]:
    crooked: int = sum(1 for corner in model.corners if abs(hypot(*corner.normal) - 1) > _NORMAL_SLACK)
    if crooked:
        yield f"{_count(crooked, 'normal is', 'normals are')} not one unit long, so the light on it is wrong"
    outside: int = sum(1 for corner in model.corners if not all(0 <= at <= TEXTURE_SIDE for at in corner.texel))
    if outside:
        yield f"{_count(outside, 'corner is', 'corners are')} off the texture"
    flat: int = 0
    inside_out: int = 0
    for first in range(0, len(model.corners) - 2, 3):
        triangle: tuple[Corner, ...] = model.corners[first : first + 3]
        facings: list[Vector] = [_facing(triangle, shape) for shape in range(model.shape_count())]
        if any(hypot(*facing) == 0 for facing in facings):
            flat += 1
        # The shapes share one normal, so a triangle that swings far may face away from it in one of them.
        elif all(sum(a * b for a, b in zip(facing, triangle[0].normal, strict=True)) <= 0 for facing in facings):
            inside_out += 1
    if flat:
        yield f"{_count(flat, 'triangle has', 'triangles have')} no area"
    if inside_out:
        yield f"{_count(inside_out, 'triangle faces', 'triangles face')} away from the normal, so the model shows its inside"


def _motion_problems(model: IconModel) -> Iterator[str]:
    shapes: int = model.shape_count()
    if sorted(track.shape for track in model.tracks) != list(range(shapes)):
        yield f"the tracks do not name each of the {_count(shapes, 'shape', 'shapes')} once"
        return
    if shapes == 1:
        return
    if all(dist(corner.positions[0], position) == 0 for corner in model.corners for position in corner.positions):
        yield "the shapes are all the same, so nothing moves"
    if any(not track.keys for track in model.tracks):
        yield "a track has no keys"
        return
    for track in model.tracks:
        times: list[float] = [key.time for key in track.keys]
        if any(later <= earlier for earlier, later in pairwise(times)):
            yield f"the keys of shape {track.shape} are out of order"
        if times[0] != 0 or times[-1] != model.frames:
            yield f"the track of shape {track.shape} does not cover the whole loop"
        if track.keys[0].weight != track.keys[-1].weight:
            yield f"shape {track.shape} jumps where the loop starts again"
    if len({tuple(key.time for key in track.keys) for track in model.tracks}) > 1:
        yield "the tracks' keys are at different times"
        return
    for keys in zip(*(track.keys for track in model.tracks), strict=True):
        if abs(sum(key.weight for key in keys) - 1) > _WEIGHT_SLACK:
            yield f"the weights do not add to 1 at frame {keys[0].time:g}, so the model grows or shrinks"
            return


def model_problems(model: IconModel, *, corner_limit: int = CORNER_LIMIT) -> list[str]:
    """What is wrong with a model, a line for each, or nothing."""
    if not model.corners:
        return ["the model has no triangles"]
    problems: list[str] = []
    if len(model.corners) % 3:
        problems.append(f"{len(model.corners)} corners do not make whole triangles")
    if len(model.corners) > corner_limit:
        problems.append(f"{len(model.corners)} corners are more than the limit of {corner_limit}")
    problems.extend(_surface_problems(model))
    problems.extend(_motion_problems(model))
    return problems


def folder_problems(folder: Path, *, corner_limit: int = CORNER_LIMIT) -> list[str]:
    """What is wrong with the icon.sys in a save's folder and the models it names, or nothing."""
    descriptor: Path = folder / "icon.sys"
    if not descriptor.is_file():
        return [f"there is no icon.sys in {folder}, so the browser calls the save corrupted data"]
    try:
        icon: IconSys = read_icon_sys(descriptor.read_bytes())
    except SaveIconError as error:
        return [str(error)]
    problems: list[str] = []
    if not icon.title.strip():
        problems.append("icon.sys has no title")
    # Compared by name and not looked up, because a disk may take `Kite.icn` for `kite.icn` and a card does not.
    held: set[str] = {file.name for file in folder.iterdir() if file.is_file()}
    for name in dict.fromkeys(icon.model_names()):
        if name not in held:
            problems.append(f"icon.sys names the model {name!r}, which is not in the folder")
            continue
        try:
            model, rest = read_with_rest((folder / name).read_bytes())
        except SaveIconError as error:
            problems.append(f"{name}: {error}")
            continue
        if rest:
            problems.append(f"{name}: the model has {_count(rest, 'byte', 'bytes')} after its end")
        problems.extend(f"{name}: {problem}" for problem in model_problems(model, corner_limit=corner_limit))
    return problems
