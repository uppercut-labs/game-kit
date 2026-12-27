"""Writes text to files: name=text ..., or nothing."""

from pathlib import Path

from uppercut_blender_run.inside import script_args

for word in script_args():
    name, text = word.split("=", 1)
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text, encoding="utf-8")
