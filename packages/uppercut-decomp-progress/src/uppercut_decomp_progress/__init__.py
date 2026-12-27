"""Count what a matching decompilation has proved, from a census or an objdiff report, and check the published numbers."""

from .census import CensusColumns, Function, count_census, read_census, read_matched
from .counts import Count, Part, Progress, ProgressError
from .objdiff import read_objdiff_report
from .outputs import badge_json, progress_json, summary_markdown, summary_text

__all__: list[str] = [
    "CensusColumns",
    "Count",
    "Function",
    "Part",
    "Progress",
    "ProgressError",
    "badge_json",
    "count_census",
    "progress_json",
    "read_census",
    "read_matched",
    "read_objdiff_report",
    "summary_markdown",
    "summary_text",
]
