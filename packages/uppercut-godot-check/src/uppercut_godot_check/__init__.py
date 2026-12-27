"""Check a Godot project: import it, compile every script, load every resource, and follow every path and UID."""

from __future__ import annotations

from .check import CheckReport, check_project
from .engine import TYPED_WARNINGS, CheckError, WarningLevel
from .findings import Finding, Kind, without_allowed

__all__ = ["TYPED_WARNINGS", "CheckError", "CheckReport", "Finding", "Kind", "WarningLevel", "check_project", "without_allowed"]
