import bpy

from uppercut_blender_run.inside import empty_scene, script_args

scene: bpy.types.Scene = empty_scene()
print("OBJECTS", len(bpy.data.objects), scene.unit_settings.system, scene.unit_settings.scale_length)
scene.collection.objects.link(bpy.data.objects.new("marker", None))
bpy.ops.wm.save_as_mainfile(filepath=script_args()[0])
