"""Take the counts from the report that ``objdiff-cli report generate`` writes."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from .counts import Count, Part, Progress, ProgressError
from .json_input import as_list, as_object, as_text, read_json


def _number(measures: Mapping[str, object], name: str, what: str) -> int:
    """objdiff leaves a zero out, and writes a 64-bit count as text."""
    value: object = measures.get(name, 0)
    if isinstance(value, str) and value.isdecimal():
        return int(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ProgressError(f"{what}: {name} is not a whole number")


def _part(value: object, what: str) -> Part:
    measures: Mapping[str, object] = as_object(value, what)

    def count(matched: str, total: str) -> Count:
        return Count(_number(measures, matched, what), _number(measures, total, what))

    return Part(
        functions=count("matched_functions", "total_functions"),
        code_bytes=count("matched_code", "total_code"),
        files=count("complete_units", "total_units"),
    )


def read_objdiff_report(path: Path) -> Progress:
    """The counts of the whole report and of each of its categories. Refuses a report that measured no code."""
    report: Mapping[str, object] = as_object(read_json(path), str(path))
    if "measures" not in report:
        raise ProgressError(f"{path} has no measures, so it is not an objdiff report")
    whole: Part = _part(report["measures"], f"{path}: measures")
    if whole.functions.total == 0 or whole.code_bytes.total == 0:
        raise ProgressError(f"{path} measured no code")
    groups: dict[str, Part] = {}
    for item in as_list(report.get("categories", []), f"{path}: categories"):
        category: Mapping[str, object] = as_object(item, f"{path}: a category")
        name: str = as_text(category.get("id"), f"{path}: the id of a category")
        groups[name] = _part(category.get("measures", {}), f"{path}: category {name}")
    return Progress(whole, groups)
