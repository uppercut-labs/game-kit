"""One thing that is wrong with a project, and the ones a project accepts."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, TypeAlias

Kind: TypeAlias = Literal[
    "script",
    "warning",
    "resource",
    "missing-resource",
    "unknown-uid",
    "orphan-uid-file",
    "orphan-import-file",
    "uncommitted-uid",
    "duplicate-uid",
    "import",
    "start",
]


@dataclass(frozen=True, order=True)
class Finding:
    """``path`` is below ``res://``, or empty for the project as a whole. ``line`` is 0 when there is none."""

    path: str
    line: int
    kind: Kind
    message: str

    def __str__(self) -> str:
        place: str = f"{self.path}:{self.line}" if self.line else self.path or "project"
        return f"{place}: {self.kind}: {self.message}"


def without_allowed(findings: Iterable[Finding], allowed: Sequence[re.Pattern[str]]) -> list[Finding]:
    """The findings, sorted and once each, without those that one of the expressions matches."""
    return sorted({finding for finding in findings if not any(pattern.search(str(finding)) for pattern in allowed)})
