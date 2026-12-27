"""Headless Blender runs with an exit code you can trust.

`uppercut_blender_run.launcher` and the `blender-run` command work outside Blender. `uppercut_blender_run.inside` works in the
script that Blender runs, and `uppercut_blender_run.glb` on both sides. Nothing is imported here, because Blender's own
Python loads this package too and does not have what the launcher needs.
"""
