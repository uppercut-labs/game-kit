#!/usr/bin/env python3
"""frame-report 1.0.1: one meaning for frame statistics. The rule and the shared cases are in the package's README.

Copy this file whole. It needs Python 3.9 or later and nothing else. As a command:

    frame_report.py report intervals.txt --hz 60     the report, from one interval in milliseconds a line
    frame_report.py judge report.json --p99-periods 1.05 --late-per-1000 1

judge exits 0 when the report is within every limit, 1 when it is not, and 2 when it cannot be judged.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional

SCHEMA: Final[str] = "frame-report/1"


class FrameReportError(ValueError):
    """There is nothing to sum up, or a value is not what it must be."""


@dataclass(frozen=True)
class FrameReport:
    frames: int
    # None when nobody asked the display. Then nothing can be called late.
    refresh_hz: Optional[float]
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    average_fps: float
    low1_fps: float
    late_frames: Optional[int]

    def to_json(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "frames": self.frames,
            "refreshHz": self.refresh_hz,
            "p50Ms": self.p50_ms,
            "p95Ms": self.p95_ms,
            "p99Ms": self.p99_ms,
            "maxMs": self.max_ms,
            "averageFps": self.average_fps,
            "low1Fps": self.low1_fps,
            "lateFrames": self.late_frames,
        }


def report_frames(intervals_ms: Sequence[float], refresh_hz: Optional[float] = None) -> FrameReport:
    """Sums up the times between frames, in milliseconds and in any order, or raises FrameReportError."""
    if not intervals_ms:
        raise FrameReportError("no frames were measured")
    if not all(math.isfinite(ms) and ms >= 0 for ms in intervals_ms):
        raise FrameReportError("an interval is not a time of 0 ms or more")
    if refresh_hz is not None and not (math.isfinite(refresh_hz) and refresh_hz > 0):
        raise FrameReportError("the refresh rate must be above 0, or None when it is not known")
    ordered: list[float] = sorted(intervals_ms)
    if ordered[-1] == 0:
        raise FrameReportError("no time passed between the frames")
    return FrameReport(
        frames=len(ordered),
        refresh_hz=refresh_hz,
        p50_ms=_value_at(ordered, 50),
        p95_ms=_value_at(ordered, 95),
        p99_ms=_value_at(ordered, 99),
        max_ms=ordered[-1],
        average_fps=_frames_per_second(ordered),
        low1_fps=_frames_per_second(ordered[-max(1, len(ordered) // 100) :]),
        # Over one and a half periods of 1000 / refresh_hz, written so that no division is rounded first.
        late_frames=None if refresh_hz is None else sum(ms * refresh_hz > 1500 for ms in ordered),
    )


def parse_report(value: object) -> FrameReport:
    """Reads a report any of the languages wrote, or raises FrameReportError."""
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise FrameReportError(f"this is not a {SCHEMA}")
    refresh_hz: Optional[float] = None if value.get("refreshHz") is None else _number(value, "refreshHz")
    late: object = value.get("lateFrames")
    if (refresh_hz is None) != (late is None):
        raise FrameReportError("refreshHz and lateFrames must both be known or both be null")
    return FrameReport(
        frames=int(_number(value, "frames")),
        refresh_hz=refresh_hz,
        p50_ms=_number(value, "p50Ms"),
        p95_ms=_number(value, "p95Ms"),
        p99_ms=_number(value, "p99Ms"),
        max_ms=_number(value, "maxMs"),
        average_fps=_number(value, "averageFps"),
        low1_fps=_number(value, "low1Fps"),
        late_frames=None if late is None else int(_number(value, "lateFrames")),
    )


def judge(
    report: FrameReport, *, p99_periods: Optional[float] = None, late_per_1000: Optional[float] = None
) -> list[str]:
    """Says in words how the report breaks each limit given. Raises FrameReportError when a limit cannot be judged."""
    if p99_periods is None and late_per_1000 is None:
        raise FrameReportError("no limit was given, so there is nothing to judge")
    if report.refresh_hz is None or report.late_frames is None:
        raise FrameReportError("the report does not know the refresh rate, so it cannot be judged against it")
    broken: list[str] = []
    period_ms: float = 1000 / report.refresh_hz
    if p99_periods is not None and report.p99_ms > p99_periods * period_ms:
        limit: str = f"{p99_periods * period_ms:.2f} ms, {p99_periods:g} refresh periods"
        broken.append(f"p99 is {report.p99_ms:.2f} ms, over {limit}")
    if late_per_1000 is not None and report.late_frames * 1000 > late_per_1000 * report.frames:
        broken.append(f"{report.late_frames} of {report.frames} frames were late, over {late_per_1000:g} in 1000")
    return broken


def _value_at(ordered: list[float], percent: int) -> float:
    """The nearest-rank percentile: the smallest value that at least this share of them do not exceed."""
    return ordered[-(-percent * len(ordered) // 100) - 1]


def _frames_per_second(intervals_ms: list[float]) -> float:
    return 1000 * len(intervals_ms) / sum(intervals_ms)


def _number(fields: dict[str, object], name: str) -> float:
    value: object = fields.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise FrameReportError(f"{name} must be a number, 0 or more")
    return value


def main(arguments: Optional[list[str]] = None) -> int:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description="Frame statistics with one meaning.")
    commands: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(dest="command", required=True)
    report: argparse.ArgumentParser = commands.add_parser("report", help="sum up intervals, one a line")
    report.add_argument("file", help="milliseconds, one interval a line; - reads standard input")
    report.add_argument("--hz", type=float, help="the display's refresh rate, when it is known")
    judged: argparse.ArgumentParser = commands.add_parser("judge", help="hold a report to limits")
    judged.add_argument("file", help="a report in JSON; - reads standard input")
    judged.add_argument("--p99-periods", type=float, help="the most refresh periods p99 may take")
    judged.add_argument("--late-per-1000", type=float, help="the most late frames in 1000")
    options: argparse.Namespace = parser.parse_args(arguments)
    try:
        text: str = sys.stdin.read() if options.file == "-" else Path(options.file).read_text(encoding="utf-8")
        if options.command == "report":
            print(json.dumps(report_frames([float(line) for line in text.split()], options.hz).to_json(), indent=2))
            return 0
        broken: list[str] = judge(
            parse_report(json.loads(text)), p99_periods=options.p99_periods, late_per_1000=options.late_per_1000
        )
    except (OSError, ValueError) as error:
        print(f"frame-report: {error}", file=sys.stderr)
        return 2
    print("\n".join(broken) if broken else "within the limits")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
