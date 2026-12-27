from __future__ import annotations

import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest
from kite import kite

from uppercut_ps2_save_icon import Corner, IconModel, IconSys, folder_problems, render, write_icon_model, write_icon_sys


def run(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    command: list[str] = [sys.executable, "-m", "uppercut_ps2_save_icon", *map(str, arguments)]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


@pytest.fixture
def save(tmp_path: Path) -> Path:
    (tmp_path / "icon.sys").write_bytes(write_icon_sys(IconSys("Ada's Kite-Run", "kite.icn")))
    (tmp_path / "kite.icn").write_bytes(write_icon_model(kite()))
    return tmp_path


def test_title_check_and_show(save: Path) -> None:
    (save / "icon.sys").unlink()
    assert run("title", "Ada's Kite-Run\\nSaved flight", "kite.icn", save / "icon.sys").returncode == 0
    checked: subprocess.CompletedProcess[str] = run("check", save)
    assert (checked.returncode, checked.stderr) == (0, "")
    assert run("show", save / "icon.sys").stdout == "title   Ada's Kite-Run / Saved flight\nmodels  kite.icn\n"
    assert "36 in 12 triangles" in run("show", save / "kite.icn").stdout


def test_check_fails_on_an_empty_folder_and_on_a_missing_or_broken_model(save: Path, tmp_path: Path) -> None:
    empty: Path = tmp_path / "empty"
    empty.mkdir()
    nothing: subprocess.CompletedProcess[str] = run("check", empty)
    assert nothing.returncode == 1
    assert "there is no icon.sys" in nothing.stderr
    assert run("check", save, "--corner-limit", "30").returncode == 1
    (save / "kite.icn").write_bytes(b"\0" * 600)
    assert "0x10000" in run("check", save).stderr
    (save / "kite.icn").write_bytes(write_icon_model(kite()) + bytes(3))
    assert "kite.icn: the model has 3 bytes after its end" in run("check", save).stderr
    (save / "kite.icn").unlink()
    assert folder_problems(save) == ["icon.sys names the model 'kite.icn', which is not in the folder"]


def test_a_model_outside_the_folder_is_not_in_the_save(save: Path) -> None:
    inner: Path = save / "KITE"
    inner.mkdir()
    descriptor: bytes = (save / "icon.sys").read_bytes()
    (inner / "icon.sys").write_bytes(descriptor.replace(b"kite.icn\0\0\0", b"../kite.icn"))
    assert folder_problems(inner) == ["icon.sys names the model '../kite.icn', which is not in the folder"]


def test_an_unusable_command_exits_2(save: Path) -> None:
    assert run("title", "x" * 40, "kite.icn", save / "icon.sys").returncode == 2
    assert run("show", save / "missing").returncode == 2
    assert run("show", save / "icon.sys", "extra").returncode == 2
    empty: bytes = struct.pack("<5I2If4I", 0x10000, 1, 7, 0, 0, 1, 1, 1.0, 0, 1, 0, 0) + bytes(32768)
    (save / "empty.icn").write_bytes(empty)
    refused: subprocess.CompletedProcess[str] = run("preview", save / "empty.icn", save / "empty.png")
    assert (refused.returncode, refused.stderr) == (2, "ps2-save-icon: the model has no triangles to draw\n")
    # A track that names a shape and gives it no keys.
    still: bytes = write_icon_model(IconModel(kite().corners[:3], kite().texture, kite().tracks, 120))
    at: int = still.index(struct.pack("<II", 0, len(kite().tracks[0].keys)))
    keys: int = 8 * len(kite().tracks[0].keys)
    (save / "still.icn").write_bytes(still[:at] + bytes(8) + still[at + 8 + keys :])
    assert run("preview", save / "still.icn", save / "still.png", "--side", "16").returncode == 0


def png_pixels(data: bytes) -> tuple[int, bytes]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    side: int = struct.unpack_from(">I", data, 16)[0]
    size: int = struct.unpack_from(">I", data, 33)[0]
    rows: bytes = zlib.decompress(data[41 : 41 + size])
    return side, b"".join(rows[y * (side * 3 + 1) + 1 : (y + 1) * (side * 3 + 1)] for y in range(side))


def test_preview_draws_the_model(save: Path) -> None:
    picture: Path = save / "kite.png"
    assert run("preview", save / "kite.icn", picture, "--side", "64", "--turn", "30", "--frame", "60").returncode == 0
    side, pixels = png_pixels(picture.read_bytes())
    assert side == 64
    background: bytes = pixels[:3]
    drawn: int = sum(1 for at in range(0, len(pixels), 3) if pixels[at : at + 3] != background)
    assert 300 < drawn < 3000


def test_preview_leaves_out_faces_seen_from_behind() -> None:
    model: IconModel = kite()
    front: bytes = render(model, side=48)
    inside_out: tuple[Corner, ...] = tuple(
        corner for at in range(0, 36, 3) for corner in reversed(model.corners[at : at + 3])
    )
    model_inside_out: IconModel = IconModel(inside_out, model.texture, model.tracks, model.frames)
    assert render(model_inside_out, side=48) != front


def test_preview_follows_the_loop() -> None:
    model: IconModel = kite()
    # The picture is centered on the model, so one that only rises looks the same. One corner that moves does not.
    first: Corner = model.corners[0]
    lifted: Corner = Corner((first.positions[0], (3.0, 3.0, 3.0)), first.normal, first.texel)
    moving: IconModel = IconModel((lifted, *model.corners[1:]), model.texture, model.tracks, model.frames)
    assert render(moving, side=48, frame=0) != render(moving, side=48, frame=60)
    assert render(moving, side=48, frame=0) == render(moving, side=48, frame=120)
