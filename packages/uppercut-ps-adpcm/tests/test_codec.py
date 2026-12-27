from __future__ import annotations

import random
import sys
from array import array
from concurrent.futures import ThreadPoolExecutor
from math import inf, pi, sin
from pathlib import Path

import pytest
from plain_voice import plain_voice

from uppercut_ps_adpcm import (
    BLOCK_BYTES,
    BLOCK_SAMPLES,
    NoCompilerError,
    decode,
    encode,
    encode_loop,
    encode_once,
    noise_below,
    play,
)


needs_posix: pytest.MarkDecorator = pytest.mark.skipif(sys.platform == "win32", reason="the C encoder is for macOS and Linux")


@pytest.fixture(autouse=True)
def own_cache(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PS_ADPCM_CACHE", str(tmp_path_factory.getbasetemp() / "cache"))


def whistle(blocks: int, *, seed: int = 1, loud: float = 12000) -> list[int]:
    """An invented sound: two tones that go round exactly in the length asked for, and a little hiss."""
    source: random.Random = random.Random(seed)
    length: int = blocks * BLOCK_SAMPLES
    return [
        round(loud * (0.7 * sin(2 * pi * 5 * at / length) + 0.2 * sin(2 * pi * 31 * at / length)) + source.gauss(0, 80))
        for at in range(length)
    ]


def flags_of(data: bytes) -> list[int]:
    return list(data[1::BLOCK_BYTES])


def test_what_is_compressed_is_heard_close_to_the_original() -> None:
    sound: list[int] = whistle(60)
    data: bytes = encode(sound)
    assert len(data) == 60 * BLOCK_BYTES
    heard: list[int] = plain_voice(data, len(sound))
    assert noise_below(sound, heard) > 30
    assert list(decode(data)) == heard


def test_the_decoder_matches_the_second_one_on_any_block() -> None:
    source: random.Random = random.Random(3)
    data: bytes = b"".join(
        bytes((source.randrange(5) << 4 | source.randrange(16), 0)) + source.randbytes(14) for _ in range(400)
    )
    assert list(decode(data)) == plain_voice(data, 400 * BLOCK_SAMPLES)


def test_filter_numbers_the_chip_does_not_have_look_back_at_nothing() -> None:
    block: bytes = bytes((0x04, 0)) + bytes(range(14))
    strange: bytes = bytes((0x94, 0)) + block[2:]
    assert decode(strange, history=(9000, -9000)) == decode(block)


@needs_posix
def test_both_encoders_choose_the_same_bytes() -> None:
    source: random.Random = random.Random(8)
    sounds: list[list[int]] = [
        whistle(20),
        whistle(3, loud=40),
        [source.randrange(-0x8000, 0x8000) for _ in range(BLOCK_SAMPLES * 12)],
        [32767] * 60 + [-32768] * 60,
        [0] * 30,
        [5],
    ]
    for sound in sounds:
        for restarts in ([], [0], [1, 0] if len(sound) > BLOCK_SAMPLES else []):
            slow: bytes = encode(sound, restarts=restarts, engine="python")
            assert encode(sound, restarts=restarts, engine="c") == slow
            assert encode(sound, restarts=restarts) == slow


def test_the_same_choices_moved_a_little_are_no_better() -> None:
    sound: list[int] = whistle(1, seed=5)
    chosen: bytes = encode(sound)
    error: int = sum((a - b) ** 2 for a, b in zip(sound, plain_voice(chosen, BLOCK_SAMPLES), strict=True))
    for filter_number in range(5):
        for shift in range(13):
            for nudge in (-1, 1):
                # The same nibbles, one off, under every header.
                nibbles: bytes = bytes((byte + nudge) % 256 for byte in chosen[2:])
                other: list[int] = plain_voice(bytes((filter_number << 4 | shift, 0)) + nibbles, BLOCK_SAMPLES)
                assert sum((a - b) ** 2 for a, b in zip(sound, other, strict=True)) >= error


def test_silence_stays_silent() -> None:
    assert set(decode(encode([0] * 100))) == {0}
    assert noise_below([0, 0], [0, 0]) == inf


@pytest.mark.parametrize("blocks", [1, 2, 7])
def test_a_loop_sounds_the_same_each_time_round(blocks: int) -> None:
    sound: list[int] = whistle(blocks)
    data: bytes = encode_loop(sound)
    heard: list[int] = plain_voice(data, len(sound) * 4)
    assert heard[: len(sound)] == list(decode(data))
    for time_round in range(1, 4):
        assert heard[time_round * len(sound) : (time_round + 1) * len(sound)] == heard[: len(sound)]
    assert list(play(data, len(sound) * 4)) == heard


def test_a_loop_of_one_block_is_its_own_start_and_end() -> None:
    assert flags_of(encode_loop(whistle(1))) == [7]


def test_a_loop_can_start_after_an_opening() -> None:
    sound: list[int] = whistle(9)
    data: bytes = encode_loop(sound, loop_start=4 * BLOCK_SAMPLES)
    assert flags_of(data) == [0, 0, 0, 0, 6, 2, 2, 2, 3]
    # The block a loop jumps to looks back at nothing.
    assert data[4 * BLOCK_BYTES] >> 4 == 0
    heard: list[int] = plain_voice(data, 14 * BLOCK_SAMPLES)
    assert heard[9 * BLOCK_SAMPLES :] == heard[4 * BLOCK_SAMPLES : 9 * BLOCK_SAMPLES]
    assert list(play(data, 14 * BLOCK_SAMPLES)) == heard


def test_a_sound_that_plays_once_stops_or_goes_quiet() -> None:
    sound: list[int] = whistle(3)
    stopped: bytes = encode_once(sound)
    assert flags_of(stopped) == [0, 0, 1]
    quiet: bytes = encode_once(sound, ending="silence")
    assert flags_of(quiet) == [0, 0, 0, 7]
    for data in (stopped, quiet):
        heard: list[int] = plain_voice(data, 10 * BLOCK_SAMPLES)
        assert noise_below(sound, heard) > 20
        assert set(heard[5 * BLOCK_SAMPLES :]) == {0}
        assert list(play(data, 10 * BLOCK_SAMPLES)) == heard


def test_a_short_sound_is_filled_up_with_silence() -> None:
    assert len(encode([100] * 29)) == 2 * BLOCK_BYTES
    # Filling up a loop would put a gap in it.
    with pytest.raises(ValueError, match="whole blocks"):
        encode_loop([100] * 29)


def test_what_makes_no_sense_is_refused() -> None:
    with pytest.raises(ValueError, match="no sound"):
        encode([])
    with pytest.raises(ValueError, match="16 bits"):
        encode([40000])
    with pytest.raises(ValueError, match="outside the sound's 2 blocks"):
        encode([0] * 56, restarts=[2])
    with pytest.raises(ValueError, match="outside"):
        encode_loop([0] * 56, loop_start=56)
    with pytest.raises(ValueError, match="whole blocks"):
        encode_loop([0] * 56, loop_start=10)
    for data in (b"", bytes(15)):
        with pytest.raises(ValueError, match="whole blocks"):
            decode(data)
        with pytest.raises(ValueError, match="whole blocks"):
            play(data, 1)
    with pytest.raises(ValueError, match="no block says from where"):
        play(bytes((0, 3)) + bytes(14), 100)
    with pytest.raises(ValueError, match="shorter"):
        noise_below([1, 2], [1])


@needs_posix
def test_without_a_compiler_python_does_the_work(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("PS_ADPCM_CACHE", str(tmp_path / "empty"))
    sound: list[int] = whistle(2)
    assert encode(sound) == encode(sound, engine="python")
    with pytest.raises(NoCompilerError, match="no C compiler"):
        encode(sound, engine="c")


@needs_posix
def test_a_compiler_that_fails_is_told_of(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    broken: Path = tmp_path / "cc"
    broken.write_text("#!/bin/sh\necho no headers here >&2\nexit 1\n", encoding="utf-8")
    broken.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("PS_ADPCM_CACHE", str(tmp_path / "empty"))
    with pytest.raises(NoCompilerError, match="no headers here"):
        encode([1], engine="c")
    with pytest.warns(UserWarning, match="slow"):
        encode([0] * (BLOCK_SAMPLES * 5001))


@needs_posix
def test_a_compiler_that_never_ends_leaves_the_work_to_python(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stuck: Path = tmp_path / "cc"
    stuck.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    stuck.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("PS_ADPCM_CACHE", str(tmp_path / "empty"))
    monkeypatch.setattr("uppercut_ps_adpcm.native._BUILD_SECONDS", 0.5)
    sound: list[int] = whistle(2)
    assert encode(sound) == encode(sound, engine="python")
    assert list((tmp_path / "empty").iterdir()) == []


@needs_posix
def test_threads_can_build_the_encoder_at_the_same_time(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PS_ADPCM_CACHE", str(tmp_path / "shared"))
    sound: list[int] = whistle(4)
    expected: bytes = encode(sound, engine="python")
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(lambda _: encode(sound, engine="c"), range(8))) == [expected] * 8


def test_the_input_is_not_changed() -> None:
    sound: array[int] = array("h", [1, 2, 3])
    encode(sound)
    assert sound == array("h", [1, 2, 3])
