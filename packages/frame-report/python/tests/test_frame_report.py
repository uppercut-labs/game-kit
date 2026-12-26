"""The Python file as a command: reports from a file of intervals, and judging a report against limits."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

COMMAND: Final[Path] = Path(__file__).resolve().parents[1] / "frame_report.py"
STEADY: Final[str] = "16.666\n" * 998
LATE_LIMIT: Final[list[str]] = ["--late-per-1000", "1"]


def run(*arguments: str, text: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(COMMAND), *arguments], input=text, capture_output=True, encoding="utf-8", check=False
    )


def report_of(intervals: str, *more: str) -> str:
    done: subprocess.CompletedProcess[str] = run("report", "-", *more, text=intervals)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_a_report_can_be_judged() -> None:
    report: str = report_of(STEADY + "33.4\n" * 2, "--hz", "60")
    assert json.loads(report)["lateFrames"] == 2
    judged: subprocess.CompletedProcess[str] = run("judge", "-", *LATE_LIMIT, "--p99-periods", "1.05", text=report)
    assert (judged.returncode, judged.stdout) == (1, "2 of 1000 frames were late, over 1 in 1000\n")
    assert run("judge", "-", "--late-per-1000", "2", text=report).returncode == 0


def test_a_p99_over_the_limit_is_said_in_words() -> None:
    report: str = report_of("16.6\n" * 90 + "18.0\n" * 10, "--hz", "60")
    judged: subprocess.CompletedProcess[str] = run("judge", "-", "--p99-periods", "1.05", text=report)
    assert (judged.returncode, judged.stdout) == (1, "p99 is 18.00 ms, over 17.50 ms, 1.05 refresh periods\n")


@pytest.mark.parametrize(
    ("report", "limits", "said"),
    [
        (report_of(STEADY), LATE_LIMIT, "does not know the refresh rate"),
        (report_of(STEADY, "--hz", "60"), [], "no limit was given"),
        ("{}", LATE_LIMIT, "this is not a frame-report/1"),
        ("{", LATE_LIMIT, "frame-report: "),
        ('{"schema": "frame-report/1", "refreshHz": 60}', LATE_LIMIT, "must both be known"),
        ('{"schema": "frame-report/1", "refreshHz": 60, "lateFrames": 0}', LATE_LIMIT, "frames must be a number"),
    ],
)
def test_what_cannot_be_judged_is_never_a_pass(report: str, limits: list[str], said: str) -> None:
    judged: subprocess.CompletedProcess[str] = run("judge", "-", *limits, text=report)
    assert judged.returncode == 2
    assert said in judged.stderr


def test_an_empty_or_broken_capture_is_refused(tmp_path: Path) -> None:
    for text in ("", "16.7\nfast\n", "nan\n"):
        assert run("report", "-", text=text).returncode == 2
    assert run("report", str(tmp_path / "gone.txt")).returncode == 2
