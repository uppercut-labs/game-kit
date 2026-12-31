# pad-replay

A plain-text controller replay for a game port: a line format that holds every input, a reader that refuses a bad file
whole, a player that gives every pad's state at a frame, and a recorder that writes the same format. A port records a real
play session, a test replays it with no pad attached, and a builder script writes one by hand.

```text
# tick player held left_x left_y right_x right_y left_trigger right_trigger connected [name=value ...]
0 0 00000000 128 128 128 128 0 0 1
60 0 00000810 128 128 200 128 0 255 1 press=00000000ff000000000000ff00000000
63 0 00000000 128 128 128 128 0 0 1
```

Nothing in this package knows a console or a game. The button bits may be the port's own: the package carries no header from
any SDK. It has no dependencies beyond the C library.

Uppercut Engine has its own reader and writer (`uce/replay.h`). Both read and write this one format, so a file moves between
a port on this package and a game on the engine.

Version 2.0.0. Written in C (C11) with CMake. MIT licence. The format is in [docs/format.md](docs/format.md).

## What a sample holds

| Controls | Members of `PadrSample` | Range, and at rest | In the line |
| --- | --- | --- | --- |
| 32 buttons | `buttons` | a bit each, 0 | `held` |
| both sticks | `lx`, `ly`, `rx`, `ry` | 0 to 255, 128 | fields 4 to 7 |
| both analog triggers | `lt`, `rt` | 0 to 255, 0 | fields 8 and 9 |
| absent, fresh or unreadable | `connected` | `PADR_ABSENT`, `PADR_FRESH`, `PADR_UNREADABLE` | `connected`, `read=` |
| what the device is | `kind` | `PADR_KIND_PAD` and ten more | `kind=` |
| pressure of button bits 0 to 15 | `press[16]` | 0 to 255, 0 | `press=` |
| wheel, brake, gas, clutch, throttle, twist, hat, a cabinet's channels | `axes[8]`, `axis_count` | 0 to 65535, none | `axes=` |
| acceleration and turn rate | `motion[6]` | -32768 to 32767, 0 | `motion=` |
| light gun or pointer | `aim_on`, `aim_x`, `aim_y` | 0 to 65535, off | `aim=` |
| mouse and wheel | `mouse[3]` | -32768 to 32767, 0 | `mouse=` |
| two touches | `touch_count`, `touch_x[2]`, `touch_y[2]` | 0 to 65535, none | `touch=` |
| 14 keyboard keys | `keys[14]` | USB HID usage codes, none | `keys=` |
| coin, service, test, tilt | `switches` | `PADR_SWITCH_*`, 0 | `switch=` |

`PADR_FOR_EACH_CONTROL` lists them in the header. The package does not compile when a member has no row, and
`padr-coverage-test` takes the edge values of each row through the writer, the reader, the recorder and the player.

## Install

This is a C library, so it is not on a package index. A project takes it at a release tag, with CMake `FetchContent`
(CMake 3.20 or later, git, and network at configure time):

```cmake
include(FetchContent)
FetchContent_Declare(pad_replay
  GIT_REPOSITORY https://github.com/uppercut-labs/game-kit.git
  GIT_TAG        pad-replay@2.0.0
  GIT_SHALLOW    TRUE
  SOURCE_SUBDIR  packages/pad-replay)
FetchContent_MakeAvailable(pad_replay)

target_link_libraries(my-port PRIVATE padr)
```

`examples/consumer/CMakeLists.txt` is that, complete, with a program that records, then replays. For an offline build set
`-DFETCHCONTENT_SOURCE_DIR_PAD_REPLAY=<a checkout of game-kit>`. A project that vendors the folder instead uses
`add_subdirectory(<path>/pad-replay)`. A build that is not CMake needs only the four files `src/padr.c`, `src/line.c`,
`src/controls.c` and `src/padtrace.c` with `include/` on the include path. The including project gets the CMake variable
`PADR_VERSION`.

## Use

Replay a file:

```c
#include "padr/padr.h"

PadrOptions opt = { .slots = 8, .max_events = 32768 };      /* both 0 means these defaults */
PadrError err;
PadrScript *script = padr_load_file("session.input", &opt, &err);
if (!script) {
    fprintf(stderr, "session.input: %s (line %u)\n", padr_status_text(err.status), err.line);
    return 1;
}

PadrSample pads[8];
for (unsigned frame = 0; running; ++frame) {
    padr_sample(script, frame, pads, 8);      /* every slot's state at this frame; frames must rise */
    game_update(pads);                        /* pads[i].buttons is the port's own bit set */
}
padr_free(script);
```

Code that reads the pads before frame 0 or inside a cutscene asks `padr_boot_sample(script, poll++, pads, 8)` instead, with
one count for the whole run.

Fill a sample from a pad. Start from `PADR_SAMPLE_INIT` or `padr_neutral`, so that a control the device lacks is at rest and
not at 0:

```c
PadrSample pad = PADR_SAMPLE_INIT;            /* connected, sticks at 128, everything else at rest */
pad.buttons = PADR_BUTTON_SOUTH | PADR_BUTTON_RIGHT_TRIGGER;
pad.rt = 200;
pad.press[4] = 90;                            /* bit 4 is South */
```

Record the physical pads (before any replay replaces them):

```c
PadrTrace *trace = padr_trace_open("session.input", 8, NULL);   /* NULL if the file exists: never overwritten */
...
padr_trace_sample(trace, frame, physical_pads, 8);               /* once per frame; only changes reach the file */
...
padr_trace_close(trace);                                         /* 1 when every write succeeded */
```

| Function | What it does |
| --- | --- |
| `padr_load_file(path, opt, err)`, `padr_load_text(text, length, opt, err)` | Read a replay from a file or from memory (for a platform with no file system), of ten-field lines or the six-field lines of 1.0.0. Strict: the first bad line fails the load, with a status and a line number. `opt` sets the slot count (default 8, at most 255) and the event cap (default 32768). An event takes about 100 bytes of memory. |
| `padr_sample(script, frame, out, n)`, `padr_boot_sample(script, poll, out, n)`, `padr_rewind`, `padr_free` | The state of every slot at a frame, or at a read outside the frames, in rising order. Mouse movement is given at its own frame only. A NULL script gives absent pads, so a game can call them with or without a replay. |
| `padr_slots`, `padr_event_count`, `padr_boot_count`, `padr_last_frame`, `padr_last_poll` | What was read, to size a run. |
| `padr_uses(script, control)`, `padr_buttons_used(script)` | Whether a replay moves a control, for a tool that cannot carry every one and must say what is lost. |
| `padr_trace_open(path, slots, opt)`, `padr_trace_sample`, `padr_trace_boot`, `padr_trace_records`, `padr_trace_close` | The recorder. Exclusive create, a line only when a slot changes or its mouse moves, unreadable pads recorded as such, a flush every 60 frames (a setting). |
| `padr_format_event(buf, cap, frame, slot, sample)`, `padr_format_boot` | The one line of the file for an event, for a generator that writes its own files. A buffer of `PADR_LINE_BUFFER` bytes always fits. |
| `padr_neutral(connected)`, `PADR_SAMPLE_INIT`, `padr_same`, `padr_normal`, `padr_valid`, `padr_axis` | A pad at rest, and comparing, tidying, checking and reading samples. |
| `padr_controls`, `padr_control`, `padr_control_get`, `padr_control_set` | The table of controls at run time. |
| `padr_buttons_parse`, `padr_buttons_format`, `padr_default_buttons` | `"Left+Cross"` to a mask and back, with the caller's table of names or the default one. |

## Moving from 1.0.0

Old files still load. Code that uses the C interface needs these changes:

- `PadrSample` has more members and another order. Replace `{buttons, lx, ly, connected}` initialisers and `memset` to 0 with
  `PADR_SAMPLE_INIT` or `padr_neutral`.
- `PadrSample.buttons`, `PadrButton.mask` and the masks of `padr_buttons_parse` and `padr_buttons_format` are `uint32_t`.
- `padr_sample` can now give `PADR_UNREADABLE`, for a file that has it. Code that tests `connected` for non-zero counts such
  a pad as there; code that tests for `PADR_FRESH` does not.
- The recorder writes the ten-field line, writes unreadable readings instead of passing over them, and refuses a sample that
  is out of range. `padr_format_event` lines are longer: use a buffer of `PADR_LINE_BUFFER` bytes.
- A build that lists source files adds `src/line.c` and `src/controls.c`.
- Two statuses are new, `PADR_ERR_TOKEN` and `PADR_ERR_MIXED`. Text after a six-field line is `PADR_ERR_FIELD` now, because
  such a line has neither six fields nor ten.
- Only spaces and tabs separate fields, and `buttons` in a six-field line has at most four digits, as the format said.

## What it fixes over the copies it replaces

The format came out of several ports that each carried their own reader. This package takes the union of their fixes:

- The reader refuses a NUL byte and a line over the limit, in a file and in memory (one copy had the check, the in-memory
  copy did not).
- The event cap is a setting. One port ran at 32768 events and another at 4096, which an eight-pad trace of about 8.5
  minutes passed because the recorder wrote a line per slot per second even when nothing happened.
- The recorder writes a line only when a slot changes, so an idle multi-slot trace stays replayable at any cap.

## What runs where

| Part | Runs on | In |
| --- | --- | --- |
| the library and its test (C, CMake) | Windows, macOS, Linux; CMake 3.20+, Ninja and a C compiler; no SDL | any shell: it is a program |
| `build-and-test.ps1` | Windows | PowerShell 5.1 or 7 |
| `build-and-test.sh` | macOS, Linux | Bash or zsh |

Tested at 2.0.0:

| System | Toolchain | Result |
| --- | --- | --- |
| macOS 27.2.1, Apple silicon | Apple clang 21.0.0, CMake 4.5.1, Ninja, `tools/check-c.sh`; again under AddressSanitizer and UBSan | pass |
| Windows 11 x64 | MSYS2 UCRT64 clang, CMake, Ninja, `tools\check-c.ps1` | pass |
| Linux x64 (Debian 13) | gcc 14.2 and clang 19.1, CMake, Ninja, `tools/check-c.sh`; gcc again under AddressSanitizer and UBSan | pass |
| PlayStation 2 SDK | mips64r5900el-ps2-elf-gcc 15.2.0, the four source files with `-std=c11 -Wall -Wextra -Werror` | compiles; not run on a console |

`tests/planted-breaks.toml` breaks the packages in nine ways, such as a writer that leaves out the right stick, and
[`uppercut-planted-breaks`](https://github.com/uppercut-labs/py-kit/tree/main/packages/uppercut-planted-breaks) shows that a
test catches each one.

Build and run the test, from this folder:

```powershell
.\build-and-test.ps1                       # Windows, PowerShell
```
```bash
./build-and-test.sh                        # macOS, Linux, Bash
```

## Layout

```
include/padr/padr.h    the whole API, with the table of controls
src/padr.c             reader, player, button names
src/line.c, line.h     one line, read and written
src/controls.c         the table of controls, the neutral sample, comparing samples
src/padtrace.c         the recorder
tests/padr_test.c      reading, rejections, the cap, slots, boot lines, the recorder, an idle long session
tests/padr_coverage_test.c  every control at its edge values through every part
tests/planted-breaks.toml   breaks the tests must catch, for uppercut-planted-breaks
docs/format.md         the file format
examples/consumer/     a project using the package
build-and-test.ps1     build and test, Windows PowerShell
build-and-test.sh      build and test, macOS and Linux Bash
CMakeLists.txt         library `padr`, tests `padr-test` and `padr-coverage-test`
```

## Companion

The Python package `uppercut-pad-replay-tools` in this repository writes and converts the same files from a script (helpers
for each control, capture scripts, a Dolphin DTM export).

## Licence

MIT, see `LICENSE`.
