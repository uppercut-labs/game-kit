from __future__ import annotations

from dataclasses import replace

import pytest
from kite import kite, stripes
from plain_reader import PlainModel, plain_model

from uppercut_ps2_save_icon import (
    Corner,
    IconModel,
    Key,
    SaveIconError,
    Track,
    ease_between,
    model_problems,
    read_icon_model,
    texture_from_rgb,
    write_icon_model,
)


def test_another_reader_sees_the_model_that_was_written() -> None:
    model: IconModel = kite()
    plain: PlainModel = plain_model(write_icon_model(model))
    assert (plain.shapes, plain.frames, len(plain.points)) == (2, 120, 36)
    for corner, points, normal, texel, color in zip(
        model.corners, plain.points, plain.normals, plain.texels, plain.colors, strict=True
    ):
        # Y points down in the file and Z away, 4,096 to a unit and 32 to a texel.
        for position, point in zip(corner.positions, points, strict=True):
            assert point == (round(position[0] * 4096), round(-position[1] * 4096), round(-position[2] * 4096))
        assert normal[1] == round(-corner.normal[1] * 4096)
        assert texel == (round(corner.texel[0] * 32), round(corner.texel[1] * 32))
        assert color == bytes((128, 128, 128, 128))
    assert plain.keys[1][0] == 1
    assert plain.keys[1][1][4] == (60.0, 1.0)
    assert b"".join(pixel.to_bytes(2, "little") for pixel in plain.pixels) == model.texture


@pytest.mark.parametrize("packed", [False, True])
def test_a_separate_program_reads_the_same_model(packed: bool, capsys: pytest.CaptureFixture[str]) -> None:
    ps2icon = pytest.importorskip("mymcplusplus.ps2icon", reason="needs mymc+, which the package's test extra installs")
    model: IconModel = kite()
    theirs = ps2icon.Icon(write_icon_model(model, packed=packed))
    assert capsys.readouterr().out == ""  # It warns about a file that is too short or too long.
    assert (theirs.animation_shapes, theirs.vertex_count, theirs.frame_length) == (2, 36, 120)
    assert theirs.texture == model.texture
    assert list(theirs.vertex_data[:3]) == [round(at * way * 4096) for at, way in zip(model.corners[0].positions[0], (1, -1, -1), strict=True)]
    # It leaves out the first key of each track.
    assert [[(key.time, key.value) for key in frame.keys] for frame in theirs.frames] == [
        [(key.time, key.weight) for key in track.keys[1:]] for track in model.tracks
    ]


def test_a_packed_texture_is_smaller_and_unpacks_to_the_same_pixels() -> None:
    model: IconModel = kite()
    plain_file: bytes = write_icon_model(model)
    packed_file: bytes = write_icon_model(model, packed=True)
    assert len(packed_file) < len(plain_file)
    assert plain_model(packed_file).pixels == plain_model(plain_file).pixels
    assert read_icon_model(packed_file) == read_icon_model(plain_file)


def test_a_texture_with_nothing_to_repeat_packs_to_the_same_pixels() -> None:
    noise: bytes = b"".join((at * 40503 % 65536).to_bytes(2, "little") for at in range(128 * 128))
    model: IconModel = replace(kite(), texture=noise)
    packed: PlainModel = plain_model(write_icon_model(model, packed=True))
    assert b"".join(pixel.to_bytes(2, "little") for pixel in packed.pixels) == noise


def test_one_flat_color_packs_to_two_runs() -> None:
    model: IconModel = replace(kite(), texture=texture_from_rgb(bytes((255, 0, 0)) * (128 * 128)))
    plain: PlainModel = plain_model(write_icon_model(model, packed=True))
    # Red is the low five bits, and the top bit makes a pixel opaque.
    assert set(plain.pixels) == {0x801F}


def test_a_model_comes_back_as_it_was_written() -> None:
    data: bytes = write_icon_model(kite())
    assert write_icon_model(read_icon_model(data)) == data


@pytest.mark.parametrize("steps", [2, 8, 30])
def test_the_weights_add_to_one_and_close_the_loop(steps: int) -> None:
    first, second = ease_between(90, steps=steps)
    assert all(a.weight + b.weight == 1 for a, b in zip(first.keys, second.keys, strict=True))
    assert first.keys[0] == Key(0, 1)
    assert first.keys[-1] == Key(90, 1)
    assert second.keys[steps // 2] == Key(45, 1)


@pytest.mark.parametrize(("frames", "steps"), [(0, 8), (90, 3), (90, 0)])
def test_a_loop_that_cannot_close_is_refused(frames: int, steps: int) -> None:
    with pytest.raises(ValueError):
        ease_between(frames, steps=steps)


def test_what_the_file_cannot_hold_is_refused() -> None:
    model: IconModel = kite()
    far: Corner = replace(model.corners[0], positions=((9.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
    bad: dict[str, IconModel] = {
        "three for each": replace(model, corners=model.corners[:-1]),
        "0 corners": replace(model, corners=()),
        "too far": replace(model, corners=(far, *model.corners[1:])),
        "more shapes": replace(model, corners=(*model.corners[:-1], replace(model.corners[0], positions=((0, 0, 0),)))),
        "the texture": replace(model, texture=model.texture[:-2]),
        "needs one track": replace(model, tracks=model.tracks[:1]),
        "at least one": replace(model, frames=0),
        "no keys": replace(model, tracks=(model.tracks[0], Track(1, ()))),
        "outside 0 to 255": replace(model, corners=tuple(replace(c, color=(256, 0, 0, 0)) for c in model.corners)),
    }
    for message, broken in bad.items():
        with pytest.raises(ValueError, match=message):
            write_icon_model(broken)
    with pytest.raises(ValueError, match="limit is 30"):
        write_icon_model(model, corner_limit=30)
    with pytest.raises(ValueError, match="49,152"):
        texture_from_rgb(bytes(12))


def test_a_cut_or_damaged_model_is_refused() -> None:
    for packed in (False, True):
        data: bytes = write_icon_model(kite(), packed=packed)
        # Cut in the header, the corners, the animation and the texture.
        for length in (0, 12, 400, 20 + 36 * 32 + 30, len(data) - 1):
            with pytest.raises(SaveIconError):
                read_icon_model(data[:length])
        # Other programs pad their files, and what follows the model says nothing about it.
        assert read_icon_model(data + b"\0") == read_icon_model(data)
    good: bytes = write_icon_model(kite())
    with pytest.raises(SaveIconError, match="0x10000"):
        read_icon_model(b"\0" * 4 + good[4:])
    with pytest.raises(SaveIconError, match="9 shapes"):
        read_icon_model(good[:4] + (9).to_bytes(4, "little") + good[8:])


def test_a_model_without_a_texture_is_read_as_white() -> None:
    data: bytes = write_icon_model(kite())
    bare: bytes = data[:8] + (3).to_bytes(4, "little") + data[12 : -128 * 128 * 2]
    assert set(read_icon_model(bare).texture) == {0xFF}


def test_a_good_model_has_no_problems() -> None:
    assert model_problems(read_icon_model(write_icon_model(kite()))) == []


def test_each_fault_of_a_model_is_found() -> None:
    model: IconModel = kite()
    corners: tuple[Corner, ...] = model.corners
    first, second = model.tracks
    turned: tuple[Corner, ...] = (corners[1], corners[0], *corners[2:])
    flat: tuple[Corner, ...] = (corners[0], corners[0], *corners[2:])
    still: tuple[Corner, ...] = tuple(replace(corner, positions=(corner.positions[0],) * 2) for corner in corners)
    faults: dict[str, IconModel] = {
        "has no triangles": replace(model, corners=()),
        "do not make whole": replace(model, corners=corners[:-1]),
        "normal is not one unit": replace(model, corners=(replace(corners[0], normal=(0, 0.5, 0)), *corners[1:])),
        "off the texture": replace(model, corners=(replace(corners[0], texel=(129, 0)), *corners[1:])),
        "faces away": replace(model, corners=turned),
        "has no area": replace(model, corners=flat),
        "nothing moves": replace(model, corners=still),
        "do not name each": replace(model, tracks=(first, first)),
        "has no keys": replace(model, tracks=(first, Track(1, ()))),
        "out of order": replace(model, tracks=(first, Track(1, (second.keys[0], *reversed(second.keys))))),
        "cover the whole loop": replace(model, frames=100),
        "jumps": replace(model, tracks=(first, Track(1, (*second.keys[:-1], Key(120, 0.5))))),
        "different times": replace(model, tracks=(first, Track(1, second.keys[::2]))),
        "add to 1": replace(model, tracks=(first, Track(1, tuple(Key(k.time, 0.25) for k in second.keys)))),
    }
    for message, broken in faults.items():
        assert any(message in problem for problem in model_problems(broken)), message
    assert any("more than the limit" in problem for problem in model_problems(model, corner_limit=33))


def test_a_triangle_that_swings_past_its_normal_in_one_shape_is_allowed() -> None:
    model: IconModel = kite()
    a, b, c = model.corners[:3]
    swung: tuple[Corner, Corner, Corner] = (
        replace(a, positions=(a.positions[0], b.positions[1])),
        replace(b, positions=(b.positions[0], a.positions[1])),
        c,
    )
    assert model_problems(replace(model, corners=(*swung, *model.corners[3:]))) == []


def test_texture_levels_round_to_the_nearest() -> None:
    texture: bytes = texture_from_rgb(bytes((4, 5, 255)) * (128 * 128))
    assert int.from_bytes(texture[:2], "little") == 0x8000 | 31 << 10 | 1 << 5 | 0
    assert len(stripes()) == 32768
