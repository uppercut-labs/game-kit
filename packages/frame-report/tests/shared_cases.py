"""Hands the shared cases to a reader in any language, and judges what it answers.

    shared_cases.py lines            the cases, one a line: the refresh rate or null, then count:milliseconds pairs
    shared_cases.py check ANSWERS    one JSON line for each case: a report, or {"error": "why"}

The two last cases hold values that JSON cannot, so they are written here.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Final

from jsonschema import Draft202012Validator

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
BEYOND_JSON: Final[list[dict[str, object]]] = [
    {"name": "an interval that is not a number", "line": "60.0 1:16.7 1:NaN", "error": "interval"},
    {"name": "an interval without end", "line": "null 1:Infinity", "error": "interval"},
]


def read_cases() -> list[dict[str, object]]:
    data: object = json.loads((ROOT / "cases" / "frames.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict) and isinstance(data["cases"], list) and data["cases"]
    return [{**case, "line": _line(case)} for case in data["cases"]] + BEYOND_JSON


def _line(case: dict[str, object]) -> str:
    runs: object = case["intervalsMs"]
    assert isinstance(runs, list)
    rate: object = case["refreshHz"]
    return " ".join(["null" if rate is None else str(rate), *(f"{count}:{ms}" for count, ms in runs)])


def problem_with(answer: object, case: dict[str, object], schema: Draft202012Validator) -> str | None:
    """What is wrong with a reader's answer to one case, or None."""
    if not isinstance(answer, dict):
        return f"answered {answer!r}"
    if "error" in case:
        said: str = str(answer.get("error", ""))
        return None if str(case["error"]) in said else f"should refuse with {case['error']!r}, answered {answer}"
    invalid: list[str] = [error.message for error in schema.iter_errors(answer)]
    if invalid:
        return f"does not fit the schema: {invalid[0]}"
    expected: object = case["report"]
    assert isinstance(expected, dict)
    for field, wanted in expected.items():
        got: object = answer[field]
        # The two rates are divided from a sum, whose last digit depends on the order it was added in.
        is_rate: bool = field.endswith("Fps") and isinstance(got, (int, float))
        if not (math.isclose(float(str(got)), wanted, rel_tol=1e-12) if is_rate else got == wanted):
            return f"{field} should be {wanted}, answered {got}"
    return None


def main() -> int:
    cases: list[dict[str, object]] = read_cases()
    if sys.argv[1:] == ["lines"]:
        print("\n".join(str(case["line"]) for case in cases))
        return 0
    schema_text: str = (ROOT / "schema" / "frame-report.schema.json").read_text(encoding="utf-8")
    schema: Draft202012Validator = Draft202012Validator(json.loads(schema_text))
    # Some programs print a banner first. An answer is a line that starts with a brace.
    printed: list[str] = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
    answers: list[object] = [json.loads(line) for line in printed if line.startswith("{")]
    if len(answers) != len(cases):
        print(f"  {len(answers)} answers to {len(cases)} cases")
        return 1
    failed: int = 0
    for case, answer in zip(cases, answers, strict=True):
        problem: str | None = problem_with(answer, case, schema)
        if problem is not None:
            failed += 1
            print(f"  FAIL {case['name']}: {problem}")
    print(f"  {len(cases) - failed} of {len(cases)} cases agree")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
