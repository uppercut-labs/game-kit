"""Read a text file, and a JSON file whose shape is not known yet, one checked step at a time."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from .counts import ProgressError


def read_text(path: Path) -> str:
    """A text file in UTF-8, with or without the mark that Windows programs put in front."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ProgressError(f"{path} is not text in UTF-8: {error}") from error


def read_json(path: Path) -> object:
    text: str = read_text(path)
    try:
        value: object = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise ProgressError(f"{path} is not JSON: {error}") from error
    return value


def as_object(value: object, what: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ProgressError(f"{what} is not a JSON object")
    return {str(key): item for key, item in value.items()}


def as_list(value: object, what: str) -> Sequence[object]:
    if not isinstance(value, list):
        raise ProgressError(f"{what} is not a JSON list")
    return tuple(value)


def as_text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ProgressError(f"{what} is not a name")
    return value
