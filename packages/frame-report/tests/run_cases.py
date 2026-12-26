"""Answers each case on standard input with the Python reader."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
from frame_report import FrameReportError, report_frames  # noqa: E402 - found through the line above

for line in sys.stdin:
    rate, *runs = line.split()
    intervals: list[float] = []
    for run in runs:
        count, ms = run.split(":")
        intervals += [float(ms)] * int(count)
    try:
        print(json.dumps(report_frames(intervals, None if rate == "null" else float(rate)).to_json()))
    except FrameReportError as error:
        print(json.dumps({"error": str(error)}))
