from __future__ import annotations

import subprocess
import sys
import wave
from array import array
from math import pi, sin
from pathlib import Path

import pytest

from uppercut_ps_adpcm import Vag, decode, encode_loop, encode_once, noise_below, read_vag, write_vag


def run(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    command: list[str] = [sys.executable, "-m", "uppercut_ps_adpcm", *map(str, arguments)]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


def write_wav(path: Path, samples: array[int], *, channels: int = 1) -> None:
    with wave.open(str(path), "wb") as file:
        file.setparams((channels, 2, 22050, 0, "NONE", ""))
        file.writeframes(samples.tobytes())


def tone(count: int) -> array[int]:
    return array("h", [round(9000 * sin(2 * pi * at / 56)) for at in range(count)])


def test_the_header_is_where_the_format_puts_it() -> None:
    data: bytes = encode_once(tone(100))
    file: bytes = write_vag(Vag(data, 22050, "a name longer than the field"))
    assert file[:4] == b"VAGp"
    assert int.from_bytes(file[12:16], "big") == len(data) == 64
    assert int.from_bytes(file[16:20], "big") == 22050
    assert file[32:48] == b"a name longer t\0"
    assert file[48:] == data
    assert read_vag(file) == Vag(data, 22050, "a name longer t")
    # Tools often fill a file up past its sound.
    assert read_vag(file + bytes(100)).data == data


def test_damaged_vag_files_are_refused() -> None:
    file: bytes = write_vag(Vag(encode_once(tone(100)), 22050))
    for broken, message in (
        (b"", "not a VAG"),
        (b"VAGi" + file[4:], "not a VAG"),
        (file[:-1], "cut short"),
        (file[:12] + bytes(4) + file[16:], "0 bytes"),
        (file[:16] + bytes(4) + file[20:], "says 0 samples a second"),
        # Playing a tenth of a second at this rate would be 400 million samples.
        (file[:16] + b"\xff" * 4 + file[20:], "says 4294967295 samples a second"),
    ):
        with pytest.raises(ValueError, match=message):
            read_vag(broken)
    with pytest.raises(ValueError, match="whole blocks"):
        write_vag(Vag(b"123", 22050))
    with pytest.raises(ValueError, match="sample rate"):
        write_vag(Vag(bytes(16), 0))
    with pytest.raises(ValueError, match="sample rate"):
        write_vag(Vag(bytes(16), 192_001))


def test_a_wav_goes_to_vag_and_back(tmp_path: Path) -> None:
    samples: array[int] = tone(56 * 20)
    write_wav(tmp_path / "in.wav", samples)
    done: subprocess.CompletedProcess[str] = run("encode", tmp_path / "in.wav", tmp_path / "out.vag")
    assert done.returncode == 0, done.stderr
    assert "dB below the sound" in done.stdout
    assert read_vag((tmp_path / "out.vag").read_bytes()) == Vag(encode_once(samples), 22050, "in")
    assert run("decode", tmp_path / "out.vag", tmp_path / "back.wav").returncode == 0
    with wave.open(str(tmp_path / "back.wav"), "rb") as file:
        assert file.getparams()[:4] == (1, 2, 22050, len(samples))
        back: array[int] = array("h", file.readframes(len(samples)))
    assert noise_below(samples, back) > 30


def test_a_loop_plays_for_as_long_as_it_is_asked(tmp_path: Path) -> None:
    samples: array[int] = tone(56 * 5)
    write_wav(tmp_path / "in.wav", samples)
    assert run("encode", tmp_path / "in.wav", tmp_path / "out.vag", "--loop-start", "56").returncode == 0
    assert "loop   block 2 to 9" in run("show", tmp_path / "out.vag").stdout
    assert run("decode", tmp_path / "out.vag", tmp_path / "long.wav", "--seconds", "0.1").returncode == 0
    with wave.open(str(tmp_path / "long.wav"), "rb") as file:
        heard: array[int] = array("h", file.readframes(9999))
    once: array[int] = decode(encode_loop(samples, loop_start=56))
    assert len(heard) == 2205
    assert heard[: len(once)] == once
    assert heard[len(once) : 2 * len(once) - 56] == once[56:]


def test_files_that_cannot_be_used_exit_2(tmp_path: Path) -> None:
    write_wav(tmp_path / "stereo.wav", tone(112), channels=2)
    refused: subprocess.CompletedProcess[str] = run("encode", tmp_path / "stereo.wav", tmp_path / "x.vag")
    assert refused.returncode == 2
    assert "2 channels of 16 bits" in refused.stderr
    (tmp_path / "text.wav").write_text("no", encoding="utf-8")
    assert run("encode", tmp_path / "text.wav", tmp_path / "x.vag").returncode == 2
    assert run("show", tmp_path / "text.wav").returncode == 2
    (tmp_path / "good.vag").write_bytes(write_vag(Vag(encode_once(tone(100)), 22050)))
    for seconds in ("inf", "nan", "-1", "0", "1e9", "x"):
        wrong: subprocess.CompletedProcess[str] = run(
            "decode", tmp_path / "good.vag", tmp_path / "x.wav", f"--seconds={seconds}"
        )
        assert wrong.returncode == 2
        assert "Traceback" not in wrong.stderr
    assert not (tmp_path / "x.wav").exists()
    write_wav(tmp_path / "none.wav", array("h"))
    assert "no sound" in run("encode", tmp_path / "none.wav", tmp_path / "x.vag").stderr
    assert not (tmp_path / "x.vag").exists()
