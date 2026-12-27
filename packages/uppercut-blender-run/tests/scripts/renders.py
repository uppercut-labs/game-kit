"""Renders one tiny picture: <picture> <auto|gpu|cpu>."""

import json
from typing import cast

import bpy

from uppercut_blender_run.inside import RenderDevice, WantedDevice, empty_scene, script_args, use_device

picture, want = script_args()
scene: bpy.types.Scene = empty_scene()
device: RenderDevice = use_device(scene, cast(WantedDevice, want))
print("DEVICE " + json.dumps([device.backend, list(device.names), scene.render.engine, scene.cycles.device]))
scene.camera = bpy.data.objects.new("eye", bpy.data.cameras.new("eye"))
scene.collection.objects.link(scene.camera)
scene.cycles.samples = 1
scene.render.resolution_x = scene.render.resolution_y = 16
scene.render.filepath = picture
bpy.ops.render.render(write_still=True)
