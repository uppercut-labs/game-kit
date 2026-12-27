import bpy

print("OBJECTS", sorted(thing.name for thing in bpy.data.objects))
