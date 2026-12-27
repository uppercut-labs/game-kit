# uppercut-ps2-memory-card

Reads, changes and checks PlayStation 2 memory card images, the `.ps2` files PCSX2 keeps, and makes cards for tests: empty, nearly full, or unformatted as from the factory. It writes the error code beside every page, as the console does. Standard library only, Python 3.10 or newer.

## Install

```sh
pip install uppercut-ps2-memory-card
```

The command is `ps2-memory-card`.

## Use

```console
$ ps2-memory-card new card.ps2 --time 2026-05-01T12:00:00+00:00
$ ps2-memory-card add card.ps2 BESLES-00000KITE --time 2026-05-01T12:00:00+00:00
$ ps2-memory-card list card.ps2
2026-05-01 21:00:00    folder  BESLES-00000KITE
7995 KB free
$ ps2-memory-card check card.ps2
card.ps2: 2 files, 16368 pages, good
```

A card for testing what a game does when there is almost no room:

```python
from pathlib import Path

from uppercut_ps2_memory_card import MemoryCard, kib_needed

card = MemoryCard.blank()
card.leave_free(kib_needed({"icon.sys": bytes(964), "kite.icn": bytes(33_000)}) - 1)
card.save(Path("almost-full.ps2"))
```

## Exports

| Name | What it does |
| --- | --- |
| `MemoryCard.blank(*, when=None)` | A new formatted 8 MB card. The same `when` gives the same bytes. |
| `MemoryCard.open(path)`, `MemoryCard(image)` | A card from a file or from bytes, with check codes or without. |
| `entries(path="")` | What a folder holds: name, kind, size and time. |
| `read(path, *, allow_short=False)` | A file. `allow_short` gives what is on the card, also when a power cut stopped the save or a page is damaged. |
| `read_folder(path)` | Every file in a folder, by name. |
| `write(path, data, *, when=None)` | A file, new or over an old one. |
| `write_folder(path, files, *, replace_old=False, when=None)` | A whole save at once. |
| `make_folder(path)`, `remove(path)` | A new folder, or a file or folder gone. |
| `free_kib()` | The free space, as the console counts it. |
| `leave_free(kib)` | Uses up space, as other games' saves would, until this much is left. |
| `check()` | Every page against its code, and every file's clusters: missing, shared, free or going round. |
| `save(path, *, backup=False)`, `to_bytes()` | The image. `save` replaces the file whole, and the file behind a link. |
| `unformatted_card()` | A card for the console to format. |
| `kib_needed(files)` | What a save of these files takes, its folder included. |

| Command | What it does |
| --- | --- |
| `new CARD` | Makes a card. `--unformatted`, `--time TIME`. Never writes over a file. |
| `list CARD [FOLDER]` | Lists it. Times are Japan's, as on the card. |
| `extract CARD PATH OUTPUT` | Copies a file or a folder off it. |
| `add CARD FOLDER` | Puts a folder of files on it as one save, without the `.DS_Store` and `._` files that macOS makes. `--name NAME`, `--replace`, `--time TIME`. |
| `remove CARD PATH` | Deletes a file or folder on it. |
| `check CARD` | Checks it all. |
| `fill CARD KIB` | Uses up space until this much is left. |

## Exit status

| Status | Meaning |
| --- | --- |
| 0 | Done, and `check` found the card good |
| 1 | `check` found damage |
| 2 | The command, the card or a file could not be used |

## Rules it keeps

- Every page is held against its check code before it is used. A damaged file is an error and not wrong bytes, and a change never gives damage a code that fits.
- A change that fails leaves the card as it was. Replacing a save with one that does not fit keeps the old save.
- The console hands out 8,000 KB of an 8 MB card, though its table of clusters lists 8,134. Space past that is never counted as free or written to.
- A file that is written again with the same number of clusters stays where it is, and its folder's entry keeps its first time.
- Times on a card are Japan's, wherever the console is. Times you give need a time zone.
- A name off a card is never followed out of the folder you extract to.

## Limits

- It is for the 8 MB cards of the console and for larger images with the same 1 KB clusters. New cards are 8 MB.
- A damaged page is reported, not repaired, though its code could correct one flipped bit.
- PCSX2's folder cards are plain folders of files; read those with anything.
- It does not read `.psu`, `.max` and other save files that travel outside a card.
- Do not change a card while an emulator has it open.
- The layout of a new card follows the console's own format. Whether a real console or PCSX2 accepts one made here has to be seen: put one in slot 1, start with no disc, and look for the card in the browser.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/uppercut-ps2-memory-card
```

A second reader in `tests/plain_card.py` reads every card back, and [mymc+](https://pypi.org/project/mymcplusplus/), a separate program, reads cards made here and makes cards that are read here. Every card is made by the tests; no game's saves are used. Tested on macOS (Apple silicon) and Linux (arm64), and on Windows 11 (x64).

## License

MIT
