# The replay format

A replay is a plain text file. Each line says what one pad does from one frame on. It is the file a port records from its
real pads and plays back later, and the file a test writes by hand or with a script.

`pad-replay` and `uppercut-pad-replay-tools` in this repository and Uppercut Engine (`uce/replay.h`) read and write this one
format. A file written by one is read by the others.

```text
# tick player held left_x left_y right_x right_y left_trigger right_trigger connected [name=value ...]
0 0 00000000 128 128 128 128 0 0 1
0 1 00000000 128 128 128 128 0 0 0
60 0 00000810 128 128 200 128 0 255 1 press=00000000ff000000000000ff00000000
63 0 00000000 128 128 128 128 0 0 1
```

## Lines

| Line | Meaning |
| --- | --- |
| ten fields, then any tokens | one pad from one tick on |
| `boot`, then a poll number and the same line from the player on | the same for code that reads the pads outside the ticks ([Boot lines](#boot-lines)) |
| `event ...` | a note a recorder left. The reader skips it. |
| `# ...` | a comment: a line whose first character after any blanks is `#`. A `#` after the fields is an error. |
| blank | ignored |

- Fields are separated by spaces or tabs. Lines end with `\n` or `\r\n`, and the last one needs no line break.
- A line is at most 511 bytes, line break not counted.
- A NUL byte anywhere in the file is an error.

## The ten fields

| # | Name | Written as | Range | At rest | Meaning |
| --- | --- | --- | --- | --- | --- |
| 1 | `tick` | decimal | 0 to 4294967295 | | The frame the line takes effect on. The game's own frame counter, a host frame, a tick: whatever the player and the writer agree on. |
| 2 | `player` | decimal | 0 to slots-1 | | Which pad. A slot is a physical position (a port, a multitap leg). `pad-replay` takes the number of slots as an option, 8 by default and at most 255. A file for both projects uses 0 to 7. |
| 3 | `held` | hex, up to 8 digits, `0x` prefix allowed | 0 to ffffffff | 0 | Which buttons are held. See [Button bits](#button-bits). |
| 4, 5 | `left_x`, `left_y` | decimal | 0 to 255 | 128 | The left stick. 0 is left or up, 255 is right or down. |
| 6, 7 | `right_x`, `right_y` | decimal | 0 to 255 | 128 | The right stick. |
| 8, 9 | `left_trigger`, `right_trigger` | decimal | 0 to 255 | 0 | The analog triggers. |
| 10 | `connected` | decimal | 0 or 1 | | 1: a pad is there and these are its values. 0: no pad, whatever the other fields say. |

A decimal is 1 to 10 plain digits: no `+`, no text glued on, no value past its range. A console or a format whose sticks
count upwards as higher (GameCube, Xbox, a Dolphin DTM) is flipped on the way in and out.

## Tokens

After the ten fields come zero or more `name=value` tokens, each at most once, in the order of this table. A token left out
means that its group is at rest.

| Token | Holds | Value | At rest |
| --- | --- | --- | --- |
| `kind=` | What the device is | `pad`, `digital` (no analog control, or a pad in its digital mode), `stick` (arcade stick), `twin` (twin sticks), `wheel`, `gun`, `keyboard`, `mouse`, `flight`, `panel` (a cabinet's), `other` | `pad` |
| `read=` | The state of this reading | `ok`, or `unreadable`: a pad is there but gave no sample this tick | `ok` |
| `press=` | How hard each of button bits 0 to 15 is pressed | 32 hex digits, two for each bit, bit 0 first. The bit numbers are those of `held`. | all 0 |
| `axes=` | More analog channels | 1 to 8 decimals 0 to 65535, comma separated: one for each channel the device has | no channels |
| `motion=` | Acceleration x, y, z and turn rate x, y, z | 6 decimals -32768 to 32767, comma separated | all 0 |
| `aim=` | Light gun or pointer position, from the top left | `x,y`, each 0 to 65535, or `off` when it points away from the screen | `off` |
| `mouse=` | Movement since the last tick, and the wheel | `dx,dy,wheel`, each -32768 to 32767 | all 0 |
| `touch=` | Up to 2 touches | `x,y` pairs, each number 0 to 65535, joined by `;` | none |
| `keys=` | Keyboard keys down | 1 to 14 USB HID usage codes, two hex digits each, comma separated, strictly rising, never `00`. Modifier keys are `e0` to `e7`. | none |
| `switch=` | Cabinet switches of this player's side | hex, the sum of 1 coin, 2 service, 4 test, 8 tilt | 0 |

- `axes` channels are, in order: wheel, brake, gas, clutch, throttle, twist, hat x, hat y. A cabinet's analog channels take
  them from the first in board order. The count is part of the value: `axes=32768` and no token are different pads. A
  channel past the count is not there, and code that reads one names the value it wants instead (a pedal rests at 0, a
  wheel at 32768; `padr_axis` in C).
- An unreadable pad keeps `connected` 1. The other controls on its line are what the port was given.
- A mouse's buttons are button bits: left 4 (`SOUTH`), right 5 (`EAST`), middle 6 (`WEST`), the fourth 7 (`NORTH`), the fifth
  8 (`LEFT_SHOULDER`). A light gun's trigger is bit 4.
- Only `motion` and `mouse` values may start with `-`. Hex is read in either case.
- An empty value is an error. A token that spells out its group at rest (`kind=pad`, `aim=off`) is read; writers leave it
  out.
- A token on a line with `connected` 0 is an error.

## Meaning

- A line sets the pad's state from its tick until a later line for the same pad replaces it. There is no "release": a
  release is a new line with the buttons cleared.
- `mouse` is the exception. Its movement counts once, at the line's own tick, and every other tick reads 0. `motion` is a
  sensor's level and stays, like a stick.
- Before a pad's first line it is absent. A pad the file never names stays absent.
- Ticks must not go down from one line to the next, across all pads. Several lines may share a tick; when two are for the
  same pad, the later one replaces the earlier one.
- Playing is `sample(tick)`: apply every line up to and including `tick`, then read the pads. Ticks are asked for in rising
  order.

## Boot lines

```text
boot 0 0 00000000 128 128 128 128 0 0 1
boot 41 0 00004000 128 128 128 128 0 0 1
```

A boot logo, a film, or a question asked at boot reads the pads before tick 0, and a cutscene in the middle of a game reads
them while no tick passes. `boot <poll> <player> ...` is input for that code. `poll` counts its reads from 0, and the count
runs on for the whole run, so a cutscene goes on from where the boot's reads stopped.

Boot lines may stand anywhere in the file. `poll` never goes down from one boot line to the next, and ticks and polls do not
order each other. A pad keeps its state from poll to poll as it does from tick to tick, and neither state touches the other.
Without boot lines a replay gives such code absent pads, never the live ones. A file with only boot lines is a replay.

## Button bits

The reader gives the bits no meaning: a port may use its own set. These are the default ones, which Uppercut Engine uses, and
`padr_default_buttons` and `DEFAULT_BUTTONS` name them.

| Bit | Name | Bit | Name | Bit | Name | Bit | Name |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Up | 7 | North | 14 | Start | 21 | Up2 |
| 1 | Down | 8 | LeftShoulder | 15 | Select | 22 | Down2 |
| 2 | Left | 9 | RightShoulder | 16 | Extra | 23 | Left2 |
| 3 | Right | 10 | LeftTrigger | 17 | Home | 24 | Right2 |
| 4 | South | 11 | RightTrigger | 18 | C | 25 | TouchClick |
| 5 | East | 12 | LeftStick | 19 | Z | 26 to 31 | a port's own |
| 6 | West | 13 | RightStick | 20 | D | | |

The face buttons are named by position: South is X on a PlayStation pad and A on an Xbox one. `Up2` to `Right2` are a second
D-pad. No two controls of a device share a bit.

## The six-field line

pad-replay 1.0.0 wrote a shorter line, and it is still read:

```text
# frame slot buttons_hex lx ly connected
30 0 0008 128 128 1
boot 2 0 0008 128 128 1
```

`buttons` has up to four hex digits, and the controls the line lacks read at rest. The number of fields tells the two kinds
apart: a line has six or ten, and any other number is an error. One file holds one kind, boot lines included, and a six-field
line has no tokens. Writers write only the ten-field line. `uppercut-pad-replay-tools convert` turns an old file into a new
one.

## One spelling

A writer uses single spaces, lower-case hex, `held` as 8 digits and `switch` as 1 without `0x`, leaves out every group at
rest, writes an absent pad as its ten fields at rest, and ends each line with `\n`. Two writers given the same pads write the
same bytes.

## What the strict reader refuses

The reader refuses the whole file on its first bad line, so a typo cannot turn into a half replay that passes for a good
one. It reports the status and the line number.

| Status | Cause |
| --- | --- |
| `PADR_ERR_FIELD` | a line with neither six fields nor ten, or a value that is not plain or not in range (slot 8 with eight slots, `256`, `-1`, `+0`, `4294967296`, `axes=`, `keys=05,04`) |
| `PADR_ERR_TRAILING` | something after the tenth field that is not `name=value`, a trailing `# comment` included |
| `PADR_ERR_TOKEN` | a token that is unknown, repeated or out of order, on an absent pad, or on a six-field line |
| `PADR_ERR_MIXED` | six-field and ten-field lines in one file |
| `PADR_ERR_ORDER` | a tick lower than the tick line before, or a poll lower than the boot line before |
| `PADR_ERR_NUL` | a NUL byte |
| `PADR_ERR_LINE_LONG` | a line over 511 bytes |
| `PADR_ERR_TOO_MANY` | more lines than the cap (`PadrOptions.max_events`, 32768 by default, boot lines included) |
| `PADR_ERR_EMPTY` | no tick line and no boot line |
| `PADR_ERR_OPEN`, `PADR_ERR_READ` | the file could not be opened or read |

The cap is a setting because ports differ. Check a file against the cap of the port that will play it before a long run:
`uppercut-pad-replay-tools FILE --max-events N`.

## What the recorder writes

The recorder is called once per frame with every slot's physical state. It writes a line for a slot the first time it is
seen, again each time any control of that slot changes, and for each frame its mouse moved, and nothing else. An idle pad
costs no lines, however long the session, so a trace of eight pads over an hour stays far below any cap.

- A slot that reports "unreadable" is written as `read=unreadable`, and so is the first good reading after it.
- A slot that is absent is written as an absent pad at rest.
- `padr_trace_boot` writes the reads before frame 0 and inside cutscenes as boot lines.
- A sample with a value out of range is refused. Nothing is cut down to fit.
- The file is created exclusively: an existing trace is never overwritten.
- The file is flushed on frames divisible by `flush_every` (60 by default), so a crash loses about a second.

## Every control has a row

`PADR_FOR_EACH_CONTROL` in `padr/padr.h` lists every control with its lowest, rest and highest value. The C package does not
compile when `PadrSample` has a member without a row, and a test takes each row's edge values through the writer, the
reader, the recorder and the player. `uppercut-pad-replay-tools` has the same list as `CONTROLS`, and its tests compare the
two and pass files between them byte for byte.

## Capture scripts

A capture script is a different, smaller file that some ports' emulator hooks read: `wait N`, `shot name`, `quit`, one per
line (the Python package `uppercut-pad-replay-tools` writes them). It is not read by this package.
