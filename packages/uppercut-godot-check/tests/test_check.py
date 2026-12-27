"""Whole projects through the real engine."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Final

import pytest
from checked_project import Project, png

from uppercut_godot_check import CheckError, CheckReport, check_project
from uppercut_godot_toolchain import godot_version

GOOD: Final[str] = "class_name Good\nextends Node\n\nvar speed: float = 1.0\n"
UID: Final[str] = "uid://c5jw8lxmyh4t2"
OTHER_UID: Final[str] = "uid://bq3vk1o8r6nap"


def scene(*references: str) -> str:
    lines: list[str] = ["[gd_scene format=3]", ""]
    lines += [f'[ext_resource {reference} id="{number}"]' for number, reference in enumerate(references, start=1)]
    return "\n".join([*lines, "", '[node name="Root" type="Node"]', ""])


def test_a_sound_project_is_clean_and_counted(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    project.write("good.gd", GOOD)
    project.write("icon.png", png())
    project.write("main.tscn", scene('type="Script" path="res://good.gd"', 'type="Texture2D" path="res://icon.png"'))
    project.write("base.gd", "@abstract\nclass_name Base\nextends Node\n")
    project.configure("application", 'run/main_scene="res://main.tscn"\nconfig/icon="res://icon.png"')
    assert project.command() == 0
    assert capsys.readouterr().out == "godot-check: 2 scripts, 1 scene or resource, 0 findings\n"
    # The import wrote the .uid files. A second look at the same folder has nothing new to say.
    assert project.command() == 0


def test_everything_that_does_not_load_is_named_with_its_cause(project: Project) -> None:
    project.write("good.gd", GOOD)
    project.write("syntax.gd", "extends Node\n\nfunc ???\n")
    project.write("untyped.gd", "class_name Untyped\nextends Node\n\nvar speed = 1\n")
    project.write("user.gd", "extends Node\n\nvar other: Untyped = null\n")
    project.write("preloads.gd", 'extends Node\n\nconst GONE: PackedScene = preload("res://gone.tscn")\n')
    project.write("loads.gd", 'extends Node\n\n\nfunc _ready() -> void:\n\tadd_child((load("res://later.tscn") as PackedScene).instantiate())\n')
    project.write("lost.tscn", scene('type="Script" path="res://no_script.gd"', 'type="Texture2D" path="res://good.png"'))
    project.write("merge.tscn", scene() + "<<<<<<< HEAD\nprocess_mode = 3\n=======\nprocess_mode = 1\n>>>>>>> other\n")
    project.write("broken.png", b"\x89PNG\r\n\x1a\nnot a picture")
    project.write("shader.gdshader", 'shader_type canvas_item;\n#include "res://missing.gdshaderinc"\n')
    project.configure("application", 'run/main_scene="res://nowhere.tscn"')
    found: list[str] = project.found()
    expected: list[str] = [
        "syntax.gd:3: script: ",
        'untyped.gd:4: warning: Variable "speed" has no static type.',
        'preloads.gd:3: script: Preload file "res://gone.tscn" does not exist.',
        "loads.gd:5: missing-resource: res://later.tscn does not exist",
        "lost.tscn: missing-resource: res://no_script.gd does not exist",
        "lost.tscn: missing-resource: res://good.png does not exist",
        "merge.tscn: resource: ",
        "broken.png: import: Godot could not import it",
        "shader.gdshader:2: missing-resource: res://missing.gdshaderinc does not exist",
        "nowhere.tscn does not exist",
    ]
    for text in expected:
        assert any(text in line for line in found), (text, found)
    assert not any(line.startswith("good.gd") for line in found)
    # The script that only uses a broken one is not blamed for it line by line.
    assert sum("Untyped" in line or line.startswith("user.gd") for line in found) <= 1


def test_a_script_that_does_not_load_fails_the_command(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    project.write("good.gd", GOOD)
    project.write("syntax.gd", "extends Node\n\nfunc ???\n")
    assert project.command() == 1
    assert "syntax.gd:3: script: " in capsys.readouterr().out
    assert project.command("--allow", r"^syntax\.gd:3: script") == 0
    assert capsys.readouterr().out.endswith("0 findings, 1 allowed\n")


def test_a_script_that_cannot_be_read_is_found_too(project: Project) -> None:
    project.write("good.gd", GOOD)
    project.write("bytes.gd", b"\xff\xfe\x00\x00")
    (project.folder / "link.gd").symlink_to("nowhere.gd")
    found: list[str] = project.found()
    assert any(line.startswith("bytes.gd: script: ") for line in found), found
    assert any(line.startswith("link.gd: script: ") for line in found), found


def test_uids_that_lead_nowhere_are_found(project: Project) -> None:
    project.write("good.gd", GOOD)
    project.write("good.gd.uid", UID + "\n")
    project.write("gone.gd.uid", OTHER_UID + "\n")
    project.write("gone.png.import", f'[remap]\n\nuid="{OTHER_UID}x"\n')
    project.write("copy.gd", "extends Node\n")
    project.write("copy.gd.uid", UID + "\n")
    project.write("new.gd", "extends Node\n")
    project.write("fine.tscn", scene(f'type="Script" uid="{UID}" path="res://good.gd"'))
    project.write("stale.tscn", scene('type="Script" uid="uid://dn1xq7w2m5c8k" path="res://good.gd"'))
    project.write("by_uid.gd", 'extends Node\n\nvar place: String = "uid://dn1xq7w2m5c8k"\n')
    project.write("by_uid.gd.uid", "uid://b4yhq2m7xk0te\n")
    found: list[str] = project.found()
    assert "gone.gd.uid: orphan-uid-file: the file it belongs to is gone" in found
    assert "gone.png.import: orphan-import-file: the file it belongs to is gone" in found
    assert any(line.startswith("good.gd: duplicate-uid") and "copy.gd" in line for line in found), found
    assert any(line.startswith("new.gd: uncommitted-uid") for line in found)
    assert "stale.tscn: unknown-uid: no file has uid://dn1xq7w2m5c8k, which it uses for res://good.gd" in found
    assert "by_uid.gd:3: unknown-uid: no file has uid://dn1xq7w2m5c8k" in found
    assert not any(line.startswith("fine.tscn") for line in found)


def test_the_warning_level_decides_what_is_an_error(project: Project) -> None:
    project.write("loose.gd", "extends Node\n\nvar speed = 1\n\n\nfunc _ready() -> void:\n\tvar unused: int = 1\n")
    assert project.found("project") == []
    typed: list[str] = project.found("typed")
    assert [line for line in typed if "no static type" in line]
    assert not [line for line in typed if "unused" in line]
    assert [line for line in project.found("all") if "unused" in line]


def test_addons_are_left_out_unless_asked_for(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    project.write("good.gd", GOOD)
    project.write("addons/other/broken.gd", "extends Node\n\nfunc ???\n")
    project.write("vendor/broken.gd", "extends Node\n\nfunc ???\n")
    project.write("notes/broken.gd", "extends Node\n\nfunc ???\n")
    project.write("notes/.gdignore", "")
    assert project.command("--skip", "vendor") == 0
    assert project.command("--skip", "vendor/", "--addons") == 1
    out: str = capsys.readouterr().out
    assert "addons/other/broken.gd:3: script" in out
    assert "notes/" not in out


def test_an_addon_that_is_checked_gets_its_warnings(project: Project) -> None:
    project.write("good.gd", GOOD)
    project.write("addons/other/loose.gd", "extends Node\n\nvar speed = 1\n")
    assert project.found() == []
    found: CheckReport = check_project(project.godot, project.folder, skipped=[])
    assert [str(finding) for finding in found.findings] == ['addons/other/loose.gd:3: warning: Variable "speed" has no static type.']


def test_the_projects_own_settings_cannot_stop_the_check(project: Project) -> None:
    """Every warning as an error, for files outside the project too, which is where the check's own script is."""
    levels: list[str] = ["return_value_discarded", "unused_variable", "shadowed_variable_base_class", "integer_division", "missing_await", "unsafe_cast"]
    project.configure("debug", "gdscript/warnings/directory_rules={}\n" + "\n".join(f"gdscript/warnings/{name}=2" for name in levels))
    project.write("good.gd", GOOD)
    assert project.found("all") == []


def test_an_autoload_that_prints_or_quits_does_not_disturb_the_check(project: Project) -> None:
    project.write("start.gd", 'extends Node\n\n\nfunc _enter_tree() -> void:\n\tprint("{\\"scripts\\": []}")\n\tget_tree().quit()\n')
    project.configure("autoload", 'Start="*res://start.gd"')
    report: CheckReport = project.check()
    assert (report.scripts, report.findings) == (1, ())


def test_an_autoload_that_fails_as_it_starts_is_found(project: Project) -> None:
    project.write(
        "boot.gd",
        "extends Node\n\n\nfunc _init() -> void:\n\tprintraw(\"booting...\")\n\tpush_error(\"no settings\")\n\n\n"
        "func _ready() -> void:\n\tvar nothing: Node = null\n\tnothing.queue_free()\n",
    )
    project.configure("autoload", 'Boot="*res://boot.gd"')
    assert project.found() == ["boot.gd:6: start: no settings", "boot.gd:11: start: Cannot call method 'queue_free' on a null value."]
    assert project.command("--allow", ": start: ") == 0


def test_an_autoload_that_is_no_node_or_not_there_is_reported_by_the_import_alone(project: Project) -> None:
    project.write("broken.gd", "extends Node\n\nfunc ???\n")
    project.write("other.gd", "extends RefCounted\n")
    project.configure("autoload", 'Broken="*res://broken.gd"\nOther="*res://other.gd"\nGone="*res://gone.gd"')
    found: list[str] = project.found()
    assert any(line.startswith("broken.gd:3: script: ") for line in found)
    assert any("'res://other.gd' does not inherit from 'Node'" in line for line in found)
    assert not any(": start: " in line for line in found), found


def test_a_script_that_fails_while_a_resource_is_loaded_is_found(project: Project) -> None:
    project.write(
        "item.gd",
        "class_name Item\nextends Resource\n\n@export var price: int = 0:\n\tset(value):\n"
        "\t\tvar nothing: Node = null\n\t\tnothing.queue_free()\n\t\tprice = value\n",
    )
    for number in (1, 2):
        project.write(
            f"item_{number}.tres",
            '[gd_resource type="Resource" script_class="Item" format=3]\n\n[ext_resource type="Script" path="res://item.gd" id="1"]\n\n'
            f'[resource]\nscript = ExtResource("1")\nprice = {number}\n',
        )
    assert project.found() == ["item.gd:7: script: Cannot call method 'queue_free' on a null value."]


def test_a_check_with_nothing_to_look_at_is_no_pass(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    project.write("addons/other/good.gd", "extends Node\n")
    assert project.command() == 2
    assert "nothing was checked" in capsys.readouterr().err


def test_an_engine_that_stops_halfway_is_no_pass(project: Project) -> None:
    project.write(
        "crash.gd", '@tool\nextends Node\n\nstatic var _never: int = _hang()\n\n\nstatic func _hang() -> int:\n\tOS.crash("on purpose")\n\treturn 1\n'
    )
    with pytest.raises(CheckError, match="left no report"):
        project.check()


def test_what_keeps_it_from_starting_is_exit_code_2(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    project.write("good.gd", GOOD)
    (project.folder / "project.godot").unlink()
    assert project.command() == 2
    assert "has no project.godot" in capsys.readouterr().err
    assert project.command("--version", "4.3") == 2
    assert "not 4.3.stable" in capsys.readouterr().err


def test_a_name_the_output_cannot_hold_is_still_reported(project: Project) -> None:
    project.write("na\u00efve.gd", "extends Node\n\nvar speed = 1\n")
    version: str = ".".join(godot_version(project.godot).split(".")[:-2])
    run: subprocess.CompletedProcess[bytes] = subprocess.run(
        [sys.executable, "-m", "uppercut_godot_check", str(project.folder), "--version", version, "--godot", str(project.godot)],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        check=False,
    )
    assert run.returncode == 1, run.stderr
    assert run.stdout.startswith(b"na\\xefve.gd:3: warning: ")


def test_json_carries_the_same_findings(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    project.write("untyped.gd", "extends Node\n\nvar speed = 1\n")
    assert project.command("--json") == 1
    content: object = json.loads(capsys.readouterr().out)
    assert content == {
        "scripts": 1,
        "resources": 0,
        "findings": [{"path": "untyped.gd", "line": 3, "kind": "warning", "message": 'Variable "speed" has no static type.'}],
    }
