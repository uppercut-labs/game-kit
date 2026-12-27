# frame-report

One meaning for frame statistics, so numbers from a native, a web and a game build can be compared. The rule is on this page, the cases are in `cases/frames.json`, and each language has one file to copy that passes all of them: TypeScript, Python, Rust, GDScript, Swift and Kotlin.

Version 1.0.1. MIT licence.

## Install

Copy one file from the [`frame-report@1.0.1`](https://github.com/uppercut-labs/game-kit/tree/frame-report@1.0.1/packages/frame-report) tag. None of them needs anything but its language's standard library.

| Language | File | Call |
| --- | --- | --- |
| TypeScript | `typescript/frame-report.ts` | `reportFrames(intervalsMs, refreshHz)` |
| Python 3.9 or later | `python/frame_report.py` | `report_frames(intervals_ms, refresh_hz)` |
| Rust 1.74 or later | `rust/src/lib.rs` | `FrameReport::from_intervals(&intervals_ms, refresh_hz)` |
| Godot 4.4 or later | `gdscript/frame_report.gd` | `FrameReport.from_intervals(intervals_ms, refresh_hz)` |
| Swift 6 | `swift/FrameReport.swift` | `try FrameReport(intervalsMs:refreshHz:)` |
| Kotlin | `kotlin/FrameReport.kt` | `reportFrames(intervalsMs, refreshHz)` |

Rust can also take it as a crate:

```sh
cargo add frame-report --git https://github.com/uppercut-labs/game-kit --tag frame-report@1.0.1
```

## Use

Collect the time between one frame and the next in milliseconds, leave out the warm-up, and pass the display's refresh rate:

```ts
const report: FrameReport = reportFrames(intervalsMs, 60);
```

A game that misses every second refresh of a 60 Hz display for 600 frames gives:

```json
{
  "schema": "frame-report/1",
  "frames": 600,
  "refreshHz": 60,
  "p50Ms": 33.333333333333336,
  "p95Ms": 33.333333333333336,
  "p99Ms": 33.333333333333336,
  "maxMs": 33.333333333333336,
  "averageFps": 29.999999999999996,
  "low1Fps": 29.999999999999996,
  "lateFrames": 600
}
```

A program that calls a frame late when it is one and a half times the median finds none here, because every frame is as slow as the median.

The Python file is also a command. It makes a report from a list of intervals, and holds any language's report to limits you give:

```console
$ python frame_report.py report intervals.txt --hz 60 > report.json
$ python frame_report.py judge report.json --p99-periods 1.05 --late-per-1000 1
2 of 1000 frames were late, over 1 in 1000
```

`judge` exits 0 when the report is within every limit, 1 when it is not, and 2 when it cannot be judged: no limit given, no refresh rate in the report, or no report.

## The rule

| Field | Meaning |
| --- | --- |
| `frames` | How many intervals there are. One fewer than the frames drawn |
| `refreshHz` | The display's refresh rate, or null when nobody asked it |
| `p50Ms`, `p95Ms`, `p99Ms` | The nearest-rank percentile. Sort the intervals, multiply the count by the percentage, divide by 100 and round up: that is the place to read, counting from 1. The answer is always an interval that was measured |
| `maxMs` | The longest interval |
| `averageFps` | 1000 times the count, divided by the sum of the intervals. Not the average of each frame's own rate |
| `low1Fps` | The same over the slowest 1% of the intervals, rounded down, and at least one |
| `lateFrames` | How many intervals are over one and a half refresh periods, so interval times `refreshHz` is over 1500. Exactly one and a half is not late. A long wait is one late frame, however many refreshes it missed. Null when `refreshHz` is null: it is never guessed from the median |

- Nothing is rounded. Round when you show a number.
- No intervals, a negative or infinite one, intervals that add up to nothing, or a refresh rate of 0 or less is an error, never a report of zeros.
- In GDScript an unknown refresh rate is `-1.0`, which is what `DisplayServer.screen_get_refresh_rate()` answers when it does not know. A bad list gives `null`, and `FrameReport.find_problem` says why.
- `schema/frame-report.schema.json` describes the JSON. A program may add its own fields beside these.

## Limits

- It sums up intervals. Measuring them is the program's own work, and a time taken when a frame was handed over is not the time it reached the screen.
- Under 100 frames, `p99Ms` is the longest interval and `low1Fps` is one frame.
- `averageFps` and `low1Fps` can differ between languages in the last digit, from the order of adding.
- A reader that sorts into bins of half a millisecond cannot keep this rule: it cannot tell 8.4 ms from 8.3.

## Tests

```sh
tests/run.sh                  # every language
tests/run.sh python rust      # only these
tests/test-godot-run.sh       # that a Godot which never ends is stopped, with stand-ins for it
```

Each reader gets the same cases and one script judges the answers, against the expected numbers and the schema. The expected numbers were worked out with exact fractions, apart from any reader, and the percentiles checked with numpy's `inverted_cdf`. A language whose tool is missing fails, so name the ones you have. Godot is `GODOT`, the one on the path, or `/Applications/Godot.app`; the test says which, and stops it after 120 seconds (`GODOT_SECONDS`).

The Rust file also builds with 1.74.
