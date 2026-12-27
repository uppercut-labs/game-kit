import json
import struct
from pathlib import Path

import pytest

from uppercut_blender_run.glb import GlbError, GlbFacts, read_glb


def document() -> dict[str, object]:
    """Two nodes draw one mesh of an indexed quad and a strip; only the first part has colours."""
    return {
        "asset": {"version": "2.0"},
        "nodes": [{"mesh": 0}, {"mesh": 0}, {"name": "empty"}],
        "accessors": [{"count": 4}, {"count": 6}, {"count": 5}],
        "meshes": [
            {
                "name": "wall",
                "primitives": [
                    {"attributes": {"POSITION": 0, "NORMAL": 0, "COLOR_0": 0}, "indices": 1},
                    {"attributes": {"POSITION": 2, "NORMAL": 2}, "mode": 5},
                    {"attributes": {"POSITION": 2, "NORMAL": 2}, "mode": 1},
                ],
            }
        ],
        "materials": [{"name": "stone"}, {}],
        "animations": [{"name": "Idle"}],
        "images": [{}],
        "skins": [],
        "extensions": {"KHR_lights_punctual": {"lights": [{}, {}]}},
        "buffers": [{"byteLength": 6}],
    }


def glb(content: bytes, binary: bytes | None = b"123456\0\0", version: int = 2) -> bytes:
    padded: bytes = content + b" " * (-len(content) % 4)
    body: bytes = struct.pack("<II", len(padded), 0x4E4F534A) + padded
    if binary is not None:
        body += struct.pack("<II", len(binary), 0x004E4942) + binary
    return struct.pack("<4sII", b"glTF", version, 12 + len(body)) + body


def write(folder: Path, data: bytes) -> Path:
    file: Path = folder / "x.glb"
    file.write_bytes(data)
    return file


def test_what_a_file_holds(tmp_path: Path) -> None:
    facts: GlbFacts = read_glb(write(tmp_path, glb(json.dumps(document()).encode())))
    assert (facts.meshes[0].name, facts.meshes[0].vertices, facts.meshes[0].triangles) == ("wall", 14, 5)
    assert facts.meshes[0].attributes == {"POSITION", "NORMAL"}
    assert facts.triangles == 10
    assert (facts.materials, facts.animations) == (("stone", ""), ("Idle",))
    assert (facts.images, facts.lights, facts.skins) == (1, 2, 0)


def test_every_cut_off_file_is_refused(tmp_path: Path) -> None:
    whole: bytes = glb(json.dumps(document()).encode())
    for length in range(0, len(whole), 7):
        with pytest.raises(GlbError):
            read_glb(write(tmp_path, whole[:length]))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (glb(b"{}", version=1), "version 1"),
        (glb(b"{}")[:8] + struct.pack("<I", 99) + glb(b"{}")[12:], "says it is 99 bytes long"),
        (glb(b"[]"), "not an object"),
        (glb(b"{oops"), "cannot be read"),
        (glb(b'{"buffers": [{"byteLength": 9}]}'), "holds 8 of 9 bytes"),
        (glb(b'{"buffers": [{"byteLength": 1}]}', binary=None), "holds 0 of 1 bytes"),
        (glb(b'{"meshes": [{"primitives": []}]}'), "no parts"),
        (glb(b'{"meshes": [{"primitives": [{"attributes": {"POSITION": 3}}]}]}'), "not in the file"),
        (glb(b'{"meshes": [{"primitives": [{"attributes": {}}]}]}'), "not a whole number"),
        (glb(b'{"nodes": [{"mesh": 0}]}'), "not in the file"),
        (glb(b'{"meshes": 3}'), "not a list"),
    ],
)
def test_a_broken_file_is_refused(tmp_path: Path, data: bytes, message: str) -> None:
    with pytest.raises(GlbError, match=message):
        read_glb(write(tmp_path, data))
