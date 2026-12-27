"""Paths in scripts, without the engine."""

from __future__ import annotations

from pathlib import Path

import pytest

from uppercut_godot_check.files import list_files, path_findings


def _found(tmp_path: Path, line: str) -> list[str]:
    (tmp_path / "script.gd").write_text(line + "\n", encoding="utf-8")
    (tmp_path / "there.tres").write_text("", encoding="utf-8")
    return [str(finding) for finding in path_findings(list_files(tmp_path), [])]


@pytest.mark.parametrize(
    "line",
    [
        'load("res://gone.tres")',
        "load('res://gone.tres')",
        'var paths: Array[String] = ["res://there.tres", "res://gone.tres"]',
        'print("# not a comment", load("res://gone.tres"))  # a comment',
    ],
)
def test_a_path_to_nothing_is_found(tmp_path: Path, line: str) -> None:
    assert _found(tmp_path, line) == ["script.gd:1: missing-resource: res://gone.tres does not exist"]


@pytest.mark.parametrize(
    "line",
    [
        'load("res://there.tres")',
        '# load("res://gone.tres")',
        'load("res://levels/level_%d.tres" % number)',
        'load("res://levels/{name}.tres".format(names))',
        'load("res://levels/" + name)',
        'load("res://levels/level.tres" + suffix)',
        'print("no file at res://gone.tres here")',
        'if ResourceLoader.exists("res://gone.tres"): load("res://gone.tres")',
        'FileAccess.open("user://gone.tres", FileAccess.READ)',
    ],
)
def test_a_path_that_is_there_or_not_known_yet_is_not(tmp_path: Path, line: str) -> None:
    assert _found(tmp_path, line) == []
