"""The PlayStation 2 boot logo that a licensed PS2 disc stores in its first 12 sectors.

The BIOS reads sectors 0-11 (24,576 bytes: a 384x64 picture, one byte per pixel) through the
drive's descrambler and draws them as the "PlayStation 2" logo after the Sony Computer
Entertainment screen. A disc with zeros there shows a grey bar instead.

Each stored byte is ``rotl(pixel, 5) ^ key``. The key is the drive's key byte 4, which PCSX2
derives from the disc serial in ``cdvdReadKey`` (``pcsx2/CDVD/CDVD.cpp``); the serial comes
from SYSTEM.CNF's ``BOOT2`` name, so ``SLUS_203.26`` gives ``SLUS-20326``. A boot name that is
not in the retail serial form gives no serial and a zero key.

The logo itself is Sony's and is never part of this package: ``extract`` reads it from a
retail disc the user owns, and ``inject`` writes a copy onto the user's own disc image.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from uppercut_iso9660 import IsoImage, find_ps2_boot
from uppercut_iso9660.image import COOKED

__all__ = [
    "LOGO_BYTES",
    "LOGO_WIDTH",
    "LOGO_HEIGHT",
    "LogoReport",
    "check",
    "decrypt",
    "default_logo_path",
    "disc_key",
    "disc_serial",
    "encrypt",
    "extract",
    "inject",
    "load_logo",
]

LOGO_WIDTH = 384
LOGO_HEIGHT = 64
LOGO_BYTES = LOGO_WIDTH * LOGO_HEIGHT
"""Sectors 0-11 of a 2048-byte-sector image."""

PathLike = Union[str, "os.PathLike[str]"]


def disc_key(serial: str) -> int:
    """The drive's key byte 4 for a serial such as ``SLUS-20326`` (PCSX2 ``cdvdReadKey``)."""
    if len(serial) != 10 or serial[4] != "-" or not serial[5:].isdigit():
        raise ValueError(f"not a PS2 disc serial: {serial!r}")
    numbers = int(serial[5:10])
    letters = sum((ord(serial[3 - i]) & 0x7F) << (7 * i) for i in range(4))
    return ((numbers & 0x1F) << 3) | ((letters & 0x0E000000) >> 25)


def encrypt(logo: bytes, key: int) -> bytes:
    """Stored bytes for a decrypted logo: each pixel rotated left 5 bits, then XORed with the key."""
    return bytes((((b << 5) | (b >> 3)) & 0xFF) ^ key for b in logo)


def decrypt(stored: bytes, key: int) -> bytes:
    """The logo's pixels from stored bytes: XOR with the key, then rotate right 5 bits."""
    return bytes(((((b ^ key) >> 5) | ((b ^ key) << 3)) & 0xFF) for b in stored)


def disc_serial(iso: PathLike) -> str:
    """The disc's serial from SYSTEM.CNF's ``BOOT2`` name. Raises ``ValueError`` when it has none."""
    with IsoImage(iso) as image:
        boot = find_ps2_boot(image, check_elf=False)
    if boot.serial is None:
        raise ValueError(
            f"boot file {boot.elf_name} is not in the retail serial form (ABCD_123.45), "
            "so the console's key is zero and no licensed disc looks like that"
        )
    return boot.serial


def _check_cooked(iso: PathLike) -> None:
    with IsoImage(iso) as image:
        if image.layout != COOKED:
            raise ValueError(f"{os.fspath(iso)} uses {image.layout.name} sectors; only 2048-byte images are supported")


def extract(iso: PathLike) -> bytes:
    """The decrypted logo from a disc image, using the disc's own key."""
    _check_cooked(iso)
    key = disc_key(disc_serial(iso))
    with open(iso, "rb") as f:
        return decrypt(f.read(LOGO_BYTES), key)


def inject(iso: PathLike, logo: bytes) -> str:
    """Write ``logo`` into sectors 0-11 of the image, encrypted for its serial. Returns the serial."""
    if len(logo) != LOGO_BYTES:
        raise ValueError(f"a logo is {LOGO_BYTES} bytes ({LOGO_WIDTH}x{LOGO_HEIGHT}), not {len(logo)}")
    _check_cooked(iso)
    serial = disc_serial(iso)
    with open(iso, "r+b") as f:
        f.write(encrypt(logo, disc_key(serial)))
    return serial


@dataclass(frozen=True)
class LogoReport:
    serial: str
    key: int
    sha256: str
    """SHA-256 of the decrypted logo."""
    empty: bool
    """True when sectors 0-11 hold only zeros (the BIOS then draws a grey bar)."""


def check(iso: PathLike) -> LogoReport:
    """Decrypt sectors 0-11 with the disc's key and describe what the BIOS will draw."""
    _check_cooked(iso)
    serial = disc_serial(iso)
    key = disc_key(serial)
    with open(iso, "rb") as f:
        stored = f.read(LOGO_BYTES)
    logo = decrypt(stored, key)
    return LogoReport(serial, key, hashlib.sha256(logo).hexdigest(), not any(stored))


def default_logo_path() -> Path:
    """``$PS2LOGO``, else ``~/.local/share/ps2logo/ntsc-u.raw``."""
    env = os.environ.get("PS2LOGO")
    return Path(env) if env else Path.home() / ".local/share/ps2logo/ntsc-u.raw"


def load_logo(path: Optional[PathLike] = None) -> bytes:
    """Read a decrypted logo file, with a message that says how to make one when it is missing."""
    p = Path(path) if path is not None else default_logo_path()
    if not p.is_file():
        raise FileNotFoundError(
            f"no PlayStation 2 logo at {p}. Make it once from any USA retail PS2 disc image you own: "
            f"python -m uppercut_ps2_disc_logo extract <retail.iso> {p}"
        )
    logo = p.read_bytes()
    if len(logo) != LOGO_BYTES:
        raise ValueError(f"{p} is {len(logo)} bytes; a logo is {LOGO_BYTES}")
    return logo
