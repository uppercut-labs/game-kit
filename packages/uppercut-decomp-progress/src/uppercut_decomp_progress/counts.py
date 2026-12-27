"""The counts a matching decompilation reports, and how they turn into a percentage."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


class ProgressError(ValueError):
    """The input does not give an honest count."""


@dataclass(frozen=True)
class Count:
    matched: int
    total: int

    def __post_init__(self) -> None:
        if not 0 <= self.matched <= self.total:
            raise ProgressError(f"{self.matched} matched of {self.total} is not a count")

    @property
    def percent(self) -> str:
        """Two decimals, rounded down, so ``100.00%`` means that nothing is left."""
        if self.total == 0:
            return "0.00%"
        hundredths: int = 10_000 * self.matched // self.total
        return f"{hundredths // 100}.{hundredths % 100:02d}%"

    def __str__(self) -> str:
        if self.total == 0:
            return "none"
        return f"{self.matched:,}/{self.total:,} ({self.percent})"


@dataclass(frozen=True)
class Part:
    """One part of a program: all of it, or one group such as the game code or the console maker's library."""

    functions: Count
    code_bytes: Count
    files: Count
    """A file, or translation unit, counts when all its functions match."""


@dataclass(frozen=True)
class Progress:
    all: Part
    groups: Mapping[str, Part]

    def part(self, group: str | None) -> Part:
        if group is None:
            return self.all
        if group not in self.groups:
            known: str = ", ".join(self.groups) or "none"
            raise ProgressError(f"there is no group {group}; the groups are {known}")
        return self.groups[group]
