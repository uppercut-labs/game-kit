"""Fails inside a render handler. Blender prints the traceback, finishes the render and exits 0."""

import sys

import bpy


def fail(*_: object) -> None:
    raise RuntimeError("inside a handler")


bpy.app.handlers.render_pre.append(fail)
scene: bpy.types.Scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 1
scene.render.resolution_x = scene.render.resolution_y = 16
scene.render.filepath = sys.argv[-1]
bpy.ops.render.render(write_still=True)
