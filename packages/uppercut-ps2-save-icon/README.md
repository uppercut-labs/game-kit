# uppercut-ps2-save-icon

Writes, reads, checks and draws the two files that make a PlayStation 2 save look right in the console's own memory card browser: `icon.sys`, which holds the save's title, its lights and the names of its models, and the icon model itself, a small set of triangles that moves between shapes. Without them the browser calls a save "Corrupted data". Standard library only, Python 3.10 or newer.

## Install

```sh
pip install uppercut-ps2-save-icon
```

The command is `ps2-save-icon`.

## Use

A title and a model for a kite game:

```python
from pathlib import Path

from uppercut_ps2_save_icon import Corner, IconModel, IconSys, ease_between, texture_from_rgb, write_icon_model, write_icon_sys

blue = texture_from_rgb(bytes((40, 90, 200)) * (128 * 128))
low = ((-2.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 3.0, 0.0))
high = tuple((x, y + 1.0, z) for x, y, z in low)
places = ((8.0, 120.0), (120.0, 120.0), (64.0, 8.0))
corners = tuple(
    Corner(positions=pair, normal=(0.0, 0.0, 1.0), texel=place) for pair, place in zip(zip(low, high), places)
)
kite = IconModel(corners, blue, ease_between(frames=120), frames=120)

save = Path("BESLES-00000KITE")
save.mkdir(exist_ok=True)
(save / "icon.sys").write_bytes(write_icon_sys(IconSys("Ada's Kite-Run", "kite.icn")))
(save / "kite.icn").write_bytes(write_icon_model(kite, packed=True))
```

```console
$ ps2-save-icon check BESLES-00000KITE
BESLES-00000KITE: the icon files are good
$ ps2-save-icon show BESLES-00000KITE/kite.icn
corners 3 in 1 triangles
shapes  2
loop    120 frames
$ ps2-save-icon preview BESLES-00000KITE/kite.icn kite.png --turn 20
```

## Exports

| Name | What it does |
| --- | --- |
| `write_icon_sys(IconSys(title, icon, ...))` | The 964 bytes of `icon.sys`. Lights, background and separate copy and delete models are optional. |
| `read_icon_sys(data)` | The same record from any game's file. |
| `split_title(title)` | The two lines a title is shown on. |
| `encode_text(text)`, `decode_text(data)` | One line to and from the browser's double-width Shift-JIS. |
| `write_icon_model(model, *, packed=False, corner_limit=1500)` | A model file. `packed` run-length codes the texture, which can save up to 32 KB of the card. |
| `read_icon_model(data)` | A model from any game's file, packed or not. |
| `ease_between(frames, *, steps=8)` | The animation for a model with two shapes: there and back, once in `frames`. |
| `texture_from_rgb(rgb)` | A texture from 128 by 128 pixels of RGB, for example Pillow's `image.convert("RGB").tobytes()`. |
| `model_problems(model)`, `folder_problems(folder)` | What the browser would show wrong, a line for each, or an empty list. |
| `render(model, *, frame, turn, side)`, `png_bytes(rgb, side)` | A picture of the model. |

| Command | What it does |
| --- | --- |
| `ps2-save-icon title TITLE MODEL OUTPUT` | Writes an `icon.sys` with neutral lights. `--copy` and `--delete` name other models. |
| `ps2-save-icon check FOLDER` | Checks a save's `icon.sys` and every model it names. `--corner-limit N`. |
| `ps2-save-icon show FILE` | Says what an `icon.sys` or a model holds. |
| `ps2-save-icon preview MODEL OUTPUT.png` | Draws a model. `--turn DEGREES`, `--frame N`, `--side PIXELS`. |

## Exit status

| Status | Meaning |
| --- | --- |
| 0 | Done, and nothing is wrong |
| 1 | `check` found a problem, or no `icon.sys` |
| 2 | The command or a file could not be used |

## Rules it keeps

- **Titles.** Two lines of 16 characters. Every printable ASCII character has a double-width form in the browser's font, the hyphen, apostrophe, quote and tilde included, which adding a fixed offset to the character code does not reach. A newline in the title is the break. Without one, the title breaks at a space where both lines then fit. A title that does not fit is an error, never cut.
- **Coordinates.** In a `Corner`, Y points up and Z toward the viewer. The file has both the other way round.
- **Facing.** Corners run counter-clockwise seen from outside. `check` reports a triangle that faces away from its normal in every shape.
- **Motion.** The weights of the shapes add to 1 at each key and end where they start, or the model grows or jumps. The browser turns the model by itself, so store no turning.
- **Shapes share one normal.** Light a model for its first shape.

## Limits

- `corner_limit` is not from any document. It is about the largest size seen to work; the console's real limit is not known here.
- The preview has one light instead of the browser's three. It is for shape, facing and texture.
- It makes no geometry and picks no colors. That is the game's.
- What a console does with the files, its culling included, needs a look in the real browser: put the save on a card, start PCSX2 or a console with no disc, and open the browser.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/uppercut-ps2-save-icon
```

The files are read back by a second reader in `tests/plain_reader.py` that shares no code with the package, and models also by [mymc+](https://pypi.org/project/mymcplusplus/), a separate program. The models and titles are invented; no game's files are used. Tested on macOS (Apple silicon) and Linux (arm64), and on Windows 11 (x64).

## License

MIT
