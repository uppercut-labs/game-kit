# uppercut-ps2-disc-logo

Puts the "PlayStation 2" boot logo on a PS2 disc image the way a licensed disc carries it, and checks it. After the Sony Computer Entertainment screen, the PS2 BIOS draws the logo from the disc's sectors 0-11. A homebrew disc has zeros there, and the BIOS draws a grey bar instead.

How the disc stores it:
- The logo is 24,576 bytes: a 384x64 picture, one byte per pixel.
- Each byte is stored as `rotl(pixel, 5) ^ key`.
- The key is the drive's key byte 4, which PCSX2 derives from the disc serial in `cdvdReadKey` (`pcsx2/CDVD/CDVD.cpp`).
- The serial comes from SYSTEM.CNF's `BOOT2` name, so `SLUS_203.26` gives `SLUS-20326`. The boot file must be in that form (`ABCD_123.45`). Any other name gives a zero key, which no licensed disc has.

The logo is Sony's, so neither this package nor any repository holds it. Extract it once from a USA retail disc image you own and keep it on the build machine. SSX Tricky (`SLUS-20326`) and Ratchet: Deadlocked (`SCUS-97465`) both give the same image, SHA-256 `bf20eb89d62f16e0a910f1adf9a202446153196070c84f4af87302d03e88b5df`. The default location is `~/.local/share/ps2logo/ntsc-u.raw`, or set `$PS2LOGO`.

Only 2048-byte-sector images are written; raw 2352-byte dumps are refused. Depends on `uppercut-iso9660` from this kit.

## Install

```sh
pip install uppercut-ps2-disc-logo
```

In this repository, `uv run` picks it up from the workspace.

## Use

```sh
python -m uppercut_ps2_disc_logo extract "SSX Tricky (USA).iso"          # once, to the default location
python -m uppercut_ps2_disc_logo inject build/game.iso                  # after packaging, before any checksum of the image
python -m uppercut_ps2_disc_logo check build/game.iso --sha256 bf20eb89d62f16e0a910f1adf9a202446153196070c84f4af87302d03e88b5df
```

Each command prints the serial, the key, the decrypted logo's SHA-256 and whether the area is empty. `check` exits 1 when the area is empty or the SHA-256 differs.

```python
import uppercut_ps2_disc_logo

uppercut_ps2_disc_logo.inject("build/game.iso", uppercut_ps2_disc_logo.load_logo())
report = uppercut_ps2_disc_logo.check("build/game.iso")   # LogoReport(serial, key, sha256, empty)
```

`disc_key(serial)`, `encrypt(logo, key)` and `decrypt(stored, key)` are the pieces.

## Tests

From this folder: `pip install -e ".[test]" && pytest`. The tests use a synthetic logo and synthetic disc images only.
