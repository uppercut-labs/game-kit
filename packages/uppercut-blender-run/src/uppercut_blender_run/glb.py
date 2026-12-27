"""What a binary glTF file holds, read with the standard library, so an export can be checked."""

import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Final

MAGIC: Final[bytes] = b"glTF"
SUPPORTED_VERSION: Final[int] = 2
HEADER_BYTES: Final[int] = 12
CHUNK_HEADER_BYTES: Final[int] = 8
JSON_CHUNK: Final[int] = 0x4E4F534A
BINARY_CHUNK: Final[int] = 0x004E4942
TRIANGLES: Final[int] = 4
TRIANGLE_STRIP: Final[int] = 5
TRIANGLE_FAN: Final[int] = 6


class GlbError(ValueError):
    """The file is not a complete, readable GLB."""


@dataclass(frozen=True)
class GlbMesh:
    """One mesh. `attributes` are those that every part of it has, such as POSITION and COLOR_0."""

    name: str
    vertices: int
    triangles: int
    attributes: frozenset[str]


@dataclass(frozen=True)
class GlbFacts:
    """`triangles` counts what is drawn: a mesh that two nodes use counts twice."""

    meshes: tuple[GlbMesh, ...]
    triangles: int
    materials: tuple[str, ...]
    animations: tuple[str, ...]
    images: int
    lights: int
    skins: int


def read_glb(path: Path) -> GlbFacts:
    """Read a GLB and check that all of it is there. Raises GlbError, or OSError when it cannot be opened."""
    document: dict[str, object] = _document(path)
    meshes: tuple[GlbMesh, ...] = _meshes(document, path)
    drawn: list[int] = [
        _integer(node["mesh"], "node mesh", path) for node in _objects(document, "nodes", path) if "mesh" in node
    ]
    if any(index < 0 or index >= len(meshes) for index in drawn):
        raise GlbError(f"{path.name}: a node names a mesh that is not in the file")
    return GlbFacts(
        meshes=meshes,
        triangles=sum(meshes[index].triangles for index in drawn),
        materials=_names(document, "materials", path),
        animations=_names(document, "animations", path),
        images=len(_objects(document, "images", path)),
        lights=_lights(document, path),
        skins=len(_objects(document, "skins", path)),
    )


def _document(path: Path) -> dict[str, object]:
    data: bytes = path.read_bytes()
    if len(data) < HEADER_BYTES + CHUNK_HEADER_BYTES or data[:4] != MAGIC:
        raise GlbError(f"{path.name} is not a GLB file")
    version: int = _word(data, 4)
    if version != SUPPORTED_VERSION:
        raise GlbError(f"{path.name} is glTF version {version}; this reads version {SUPPORTED_VERSION}")
    declared: int = _word(data, 8)
    if declared != len(data):
        raise GlbError(f"{path.name} says it is {declared} bytes long and is {len(data)}")
    chunks: list[tuple[int, bytes]] = _chunks(data, path)
    if chunks[0][0] != JSON_CHUNK:
        raise GlbError(f"{path.name} does not start with its JSON part")
    try:
        parsed: object = json.loads(chunks[0][1].decode("utf-8"))
    except ValueError as error:
        raise GlbError(f"{path.name}: its JSON part cannot be read: {error}") from error
    if not isinstance(parsed, dict):
        raise GlbError(f"{path.name}: its JSON part is not an object")
    document: dict[str, object] = {str(key): value for key, value in parsed.items()}
    _check_buffer(document, chunks, path)
    return document


def _word(data: bytes, offset: int) -> int:
    value: int = struct.unpack_from("<I", data, offset)[0]
    return value


def _chunks(data: bytes, path: Path) -> list[tuple[int, bytes]]:
    chunks: list[tuple[int, bytes]] = []
    offset: int = HEADER_BYTES
    while offset < len(data):
        if offset + CHUNK_HEADER_BYTES > len(data):
            raise GlbError(f"{path.name} ends in the middle of a part")
        start: int = offset + CHUNK_HEADER_BYTES
        end: int = start + _word(data, offset)
        if end > len(data):
            raise GlbError(f"{path.name} ends in the middle of a part")
        chunks.append((_word(data, offset + 4), data[start:end]))
        offset = end
    return chunks


def _check_buffer(document: dict[str, object], chunks: list[tuple[int, bytes]], path: Path) -> None:
    """The first buffer, when it names no other file, is the binary part."""
    buffers: list[dict[str, object]] = _objects(document, "buffers", path)
    if not buffers or "uri" in buffers[0]:
        return
    needed: int = _integer(buffers[0].get("byteLength"), "buffer length", path)
    held: int = len(chunks[1][1]) if len(chunks) > 1 and chunks[1][0] == BINARY_CHUNK else 0
    if held < needed:
        raise GlbError(f"{path.name}: its data part holds {held} of {needed} bytes")


def _objects(owner: dict[str, object], key: str, path: Path) -> list[dict[str, object]]:
    value: object = owner.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise GlbError(f"{path.name}: {key} is not a list of objects")
    return value


def _object(owner: dict[str, object], key: str, path: Path) -> dict[str, object]:
    value: object = owner.get(key, {})
    if not isinstance(value, dict):
        raise GlbError(f"{path.name}: {key} is not an object")
    return value


def _integer(value: object, what: str, path: Path) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise GlbError(f"{path.name}: {what} is not a whole number")
    return value


def _names(document: dict[str, object], key: str, path: Path) -> tuple[str, ...]:
    return tuple(str(item.get("name", "")) for item in _objects(document, key, path))


def _lights(document: dict[str, object], path: Path) -> int:
    extension: dict[str, object] = _object(_object(document, "extensions", path), "KHR_lights_punctual", path)
    return len(_objects(extension, "lights", path))


def _meshes(document: dict[str, object], path: Path) -> tuple[GlbMesh, ...]:
    counts: list[int] = [
        _integer(accessor.get("count"), "accessor count", path) for accessor in _objects(document, "accessors", path)
    ]
    meshes: list[GlbMesh] = []
    for mesh in _objects(document, "meshes", path):
        parts: list[dict[str, object]] = _objects(mesh, "primitives", path)
        if not parts:
            raise GlbError(f"{path.name}: a mesh has no parts")
        attributes: list[dict[str, object]] = [_object(part, "attributes", path) for part in parts]
        meshes.append(
            GlbMesh(
                name=str(mesh.get("name", "")),
                vertices=sum(_count(counts, part.get("POSITION"), path) for part in attributes),
                triangles=sum(_triangles(part, counts, path) for part in parts),
                attributes=frozenset.intersection(*(frozenset(part) for part in attributes)),
            )
        )
    return tuple(meshes)


def _count(counts: list[int], reference: object, path: Path) -> int:
    index: int = _integer(reference, "accessor", path)
    if index < 0 or index >= len(counts):
        raise GlbError(f"{path.name}: a mesh names an accessor that is not in the file")
    return counts[index]


def _triangles(part: dict[str, object], counts: list[int], path: Path) -> int:
    mode: int = _integer(part.get("mode", TRIANGLES), "primitive mode", path)
    corners: object = part.get("indices", _object(part, "attributes", path).get("POSITION"))
    count: int = _count(counts, corners, path)
    if mode == TRIANGLES:
        return count // 3
    if mode in (TRIANGLE_STRIP, TRIANGLE_FAN):
        return max(0, count - 2)
    return 0
