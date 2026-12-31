# uppercut-pad-replay-tools

Writes, checks and converts the controller replay files that the C package [`pad-replay`](../pad-replay) and Uppercut Engine read, and writes the small capture scripts that go with them. A scenario script says "at frame 10 slot 7 taps Start while the right stick is held left"; this package turns that into the file a game port replays, a `wait N / shot name / quit` capture script for an emulator hook, and, for a GameCube game, a Dolphin DTM of the same input. A replay holds every input: 32 buttons, both sticks, both triggers, pressure, more analog channels, motion, light gun, mouse, touch, keyboard and cabinet switches. Standard library only.

```sh
pip install uppercut-pad-replay-tools
```

## Replays

```python
from uppercut_pad_replay_tools import Button, CaptureScript, Replay

replay = Replay(slots=8)
replay.event(0, range(8))                       # every pad connected and at rest from frame 0
replay.tap(10, 7, Button.START)                 # press at frame 10, let go at frame 11
replay.right_stick(100, 2, x=0)                 # held left from frame 100
replay.tap(120, 2, Button.SOUTH, hold=3)        # the stick stays held
replay.tap(200, 2, Button.RIGHT_TRIGGER, hold=30, rt=200)   # the button and the analog trigger together
replay.set(300, 2, rx=128, lx=225)              # change two controls, leave the rest
replay.boot.tap(40, 0, Button.START)            # for code that reads the pads before frame 0: its 40th read
replay.write("scenario.input")

CaptureScript().shots_at([(60, "title"), (240, "play")]).write("capture-scenario.txt")
```

That writes

```
# tick player held left_x left_y right_x right_y left_trigger right_trigger connected [name=value ...]
boot 40 0 00004000 128 128 128 128 0 0 1
boot 41 0 00000000 128 128 128 128 0 0 1
0 0 00000000 128 128 128 128 0 0 1
...
```

and

```
wait 60
shot title
wait 180
shot play
wait 45
quit
```

| Name | What it does |
| --- | --- |
| `Replay(slots=8)` | A replay under construction. Its methods take one slot or several, and return the replay. `.events`, `.last_frame`, `.text(header=...)`, `.write(path)`; `Replay.from_events(events)` goes on from a replay that was read. |
| `Replay.boot` | The boot lines: the same methods, with the number of the read in place of the frame. |
| `parse_replay(text_or_bytes, slots=8, max_events=32768)`, `read_replay(path, ...)` | Read a replay as strictly as the C reader, of ten-field lines or the older six-field ones: the first bad line raises `ReplayError` with its line number. For checking a hand-edited file or a recording before a long emulator run. |
| `Event` | One line: `frame`, `slot`, every control by name, and `boot`. |
| `convert_replay(text_or_bytes, buttons=None)` | An older file as ten-field lines, with its comments. `buttons={0x0008: Button.START}` moves the bits, and a held bit it does not name is an error. |
| `controls_used(events)`, `iter_state(events, frames)` | The controls a replay moves, by name; every pad's state at each frame. |
| `CONTROLS`, `Button`, `Axis`, `Switch`, `KINDS` | The table of controls with their lowest, rest and highest values, and the default names. |
| `uppercut-pad-replay-tools FILE... [--slots N] [--max-events N]` | The same check on the command line. Prints `PASS` with the controls the file uses, or `FAIL`, per file; exit 0 when all pass, 1 when one fails. |
| `uppercut-pad-replay-tools convert OLD NEW [--button 0x0008=Start ...]` | The conversion on the command line. `NEW` must not exist yet. |
| `CaptureScript()` | `.wait(n)`, `.shot(name)`, `.quit()`, `.raw(line)`, and `.shots_at([(frame, name), ...], tail=45, start=0)`, which turns absolute frames into waits. `.text()`, `.write(path)`. |
| `ButtonTable({"Start": 0x0008, ...})`, `DEFAULT_BUTTONS` | `.mask("Left+Cross")` and `.names(mask)`, for scenarios and logs that name the bits: a port's own, or the default ones. |

The format is documented in [pad-replay's `docs/format.md`](../pad-replay/docs/format.md), and the strictness matches the C reader's. A file holds at most `max_events` events (the C reader's cap is its own setting; ports have used 4096 and 32768).

### Changing one control

`event` gives a whole pad: every control it does not name is at rest. Every other method changes what it names and leaves the rest as it is at that frame, whatever the order of the calls, and plugs in a pad that is not there.

| Controls | Methods |
| --- | --- |
| any | `set(frame, slot, rx=0, lt=9, ...)` changes them from that frame on; `tap(frame, slot, buttons, hold=1, rt=200, ...)` for `hold` frames, then they have their own values again |
| sticks and triggers | `left_stick(frame, slot, x, y)`, `right_stick(...)`, `left_trigger(frame, slot, value)`, `right_trigger(...)` |
| pressure | `pressure(frame, slot, {Button.SOUTH: 90})` |
| wheel, pedals, a cabinet's channels | `axes(frame, slot, 32768, 0, 0)` for all the device has, `axis(frame, slot, Axis.GAS, 65535)` for one |
| motion | `motion(frame, slot, acceleration=(x, y, z), turn=(x, y, z))` |
| light gun or pointer | `aim(frame, slot, x, y)`, `aim_off(frame, slot)` |
| mouse | `mouse(frame, slot, dx, dy, wheel, frames=1)`: this much in each of those frames |
| touch | `touch(frame, slot, (x, y), (x, y))`, `touch(frame, slot)` to lift |
| keyboard | `keys(frame, slot, 0x04, 0xE1)` for the keys down from then on, `tap(frame, slot, keys=[0x04])` for a press |
| coin, service, test, tilt | `switch(frame, slot, Switch.COIN, hold=1)` |
| the device and the reading | `kind(frame, slot, "wheel")`, `unreadable(frame, slot, hold=1)`, `disconnect(frame, slot)` |

## Dolphin DTM export

For a GameCube game run under Dolphin, a replay becomes an input movie:

```python
from uppercut_pad_replay_tools import GCButton, Replay, replay_to_dtm

replay = Replay().event(0, (0, 1))      # both pads plugged in from the start
replay.tap(120, 0, GCButton.START, hold=20).tap(240, 0, GCButton.A, hold=20).tap(360, 1, GCButton.A, hold=20)
replay_to_dtm(replay.events, 1800, game_id="ID-abc", ports={0: 0, 1: 2}).write("input.dtm")
```

`ports` maps a replay slot to a GameCube port (`{0: 0, 1: 2}` plays slot 0 on port 1 and slot 1 on port 3). `buttons=` maps the replay's own bits to `GCButton` bits (`{Button.SOUTH: GCButton.A, ...}`); without it the replay's bits are taken as `GCButton` bits. The left stick is the main stick, the right one the C stick, both analog triggers go over, and an absent pad is an unplugged one. A replay's sticks have 0 at the top and a GameCube's 255, so y is turned over (`flip_y=False` leaves it).

A GameCube pad has no pressure, motion, keyboard and so on, and a movie no input outside its frames. When a replay uses such a control, or holds a bit without a `GCButton`, `replay_to_dtm` raises `DtmError` and names each one with the frame it starts at. With `allow_loss=True` it makes the movie without them and lists them in `losses`.

`gc_pad(...)`, `dtm_header(...)` and `DtmBuilder` are there for a movie built frame by frame. The header is 256 bytes and each pad is 8 bytes per frame, as in Dolphin's `Movie.h`; the layout is written from that description and no Dolphin code is included. The movie starts from power on, and its tick count is set to the maximum so playback is not cut short by it. A DTM is replayed by Dolphin's movie playback; whether a game then does what the replay meant is for the run to show, so check the first run.

## Moving from 1.0.0

- Files are written with ten-field lines, which pad-replay 1.0.0 does not read. Update both together. Files of the older kind still load.
- `tap` presses its buttons and lets go of them alone. It used to put the whole pad at rest, so a script that relied on `tap` to centre a stick or let go of another button says so now (`left_stick(frame, slot)`).
- `replay_to_dtm` turns y over, writes an absent slot as an unplugged pad where it wrote a connected one at rest, and refuses what a movie cannot hold unless `allow_loss=True`. It used to drop unmapped bits without a word.
- `Event` has more fields. `lx` to `connected` are still where they were, so positional calls keep working. `.line()` and `.text()` give the new line, and `buttons` takes 32 bits.
- `Replay.events` and `parse_replay` can hold boot lines, marked with `boot`.

## What it reconciles

The scenario scripts of a console test lab each redefined `event()` and `tap()` and wrote the file and the capture script by hand (`wait`, `shot`, `quit` lines), and one other script wrote a Dolphin DTM. This package is the one copy of those, plus the strict check.

## Layout

```
src/uppercut_pad_replay_tools/   _controls.py (the table), _event.py (one line), _replay.py, _capture.py, _buttons.py, _dtm.py, cli.py
tests/                           synthetic only; test_coverage.py takes each control's edge values through this package, test_c_reader.py through pad-replay's C code too when that package is beside this one
```

## Tests

`uv sync --all-packages && uv run pytest` from the repository root. The tests build their replays in code; none read a game file. `test_c_reader.py` needs a C compiler and `packages/pad-replay` in the checkout, and skips itself otherwise (it is skipped in an sdist).

## Licence

MIT.
