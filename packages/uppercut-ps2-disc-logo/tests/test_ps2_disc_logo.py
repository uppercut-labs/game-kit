"""Synthetic logos and synthetic disc images only: the real logo never enters this repository."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

import pytest

import uppercut_ps2_disc_logo as logo
from uppercut_ps2_disc_logo.__main__ import main

pycdlib = pytest.importorskip("pycdlib")


def synthetic_logo() -> bytes:
    return bytes((x * 7 + y * 13) & 0xFF for y in range(logo.LOGO_HEIGHT) for x in range(logo.LOGO_WIDTH))


def make_iso(path: Path, boot_name: str) -> Path:
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=1, sys_ident="PLAYSTATION", vol_ident="SYNTHETIC")
    cnf = f"BOOT2 = cdrom0:\\{boot_name};1\r\nVER = 1.00\r\nVMODE = NTSC\r\n".encode()
    elf = b"\x7fELF" + bytes(60)
    iso.add_fp(BytesIO(cnf), len(cnf), iso_path="/SYSTEM.CNF;1")
    iso.add_fp(BytesIO(elf), len(elf), iso_path=f"/{boot_name};1")
    iso.write(str(path))
    iso.close()
    return path


@pytest.mark.parametrize(
    "serial,key",
    [
        # Keys PCSX2's cdvdReadKey gives; the first two decrypt their retail discs' logos to one image.
        ("SLUS-20326", 0x35),
        ("SCUS-97465", 0xCD),
        ("FLDG-90001", 0x8C),
    ],
)
def test_disc_key(serial: str, key: int) -> None:
    assert logo.disc_key(serial) == key


def test_disc_key_rejects_non_serials() -> None:
    with pytest.raises(ValueError):
        logo.disc_key("FLOODGUN.ELF")


def test_encrypt_round_trips_and_rotates_left_five() -> None:
    data = synthetic_logo()
    for key in (0x00, 0x35, 0xFF):
        assert logo.decrypt(logo.encrypt(data, key), key) == data
    assert logo.encrypt(b"\x01", 0) == b"\x20"
    assert logo.encrypt(b"\x00", 0x35) == b"\x35"


def test_inject_then_check_and_extract(tmp_path: Path) -> None:
    iso = make_iso(tmp_path / "game.iso", "SBSW_001.00")
    before = iso.read_bytes()
    assert logo.check(iso).empty
    assert logo.inject(iso, synthetic_logo()) == "SBSW-00100"
    after = iso.read_bytes()
    assert after[logo.LOGO_BYTES:] == before[logo.LOGO_BYTES:]
    assert after[: logo.LOGO_BYTES] == logo.encrypt(synthetic_logo(), logo.disc_key("SBSW-00100"))
    report = logo.check(iso)
    assert not report.empty and report.sha256 == hashlib.sha256(synthetic_logo()).hexdigest()
    assert logo.extract(iso) == synthetic_logo()


def test_moves_between_serials(tmp_path: Path) -> None:
    source = make_iso(tmp_path / "retail.iso", "SLUS_203.26")
    target = make_iso(tmp_path / "ours.iso", "FLDG_900.01")
    logo.inject(source, synthetic_logo())
    logo.inject(target, logo.extract(source))
    assert logo.extract(target) == synthetic_logo()
    assert target.read_bytes()[: logo.LOGO_BYTES] != source.read_bytes()[: logo.LOGO_BYTES]


def test_refuses_a_boot_name_without_a_serial(tmp_path: Path) -> None:
    iso = make_iso(tmp_path / "homebrew.iso", "FLOODGUN.ELF")
    with pytest.raises(ValueError, match="serial form"):
        logo.inject(iso, synthetic_logo())


def test_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    retail = make_iso(tmp_path / "retail.iso", "SLUS_203.26")
    logo.inject(retail, synthetic_logo())
    store = tmp_path / "logo.raw"
    monkeypatch.setenv("PS2LOGO", str(store))
    assert main(["extract", str(retail)]) == 0
    assert store.read_bytes() == synthetic_logo()
    ours = make_iso(tmp_path / "ours.iso", "SBSW_001.00")
    assert main(["check", str(ours)]) == 1
    assert main(["inject", str(ours)]) == 0
    digest = hashlib.sha256(synthetic_logo()).hexdigest()
    assert main(["check", str(ours), "--sha256", digest]) == 0
    assert main(["check", str(ours), "--sha256", "0" * 64]) == 1
    capsys.readouterr()


def test_missing_logo_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="extract"):
        logo.load_logo(tmp_path / "missing.raw")
