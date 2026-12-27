"""Exports a small scene in the way it is told: <file.glb> <case>, and prints what came out."""

import json
from pathlib import Path

import bpy

from uppercut_blender_run.glb import GlbFacts
from uppercut_blender_run.inside import empty_scene, export_glb, script_args


def triangle(name: str, painted: bool) -> bpy.types.Object:
    mesh: bpy.types.Mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 0, 2)], [], [(0, 1, 2)])
    if painted:
        mesh.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")
    mesh.materials.append(bpy.data.materials.new(f"{name} paint"))
    thing: bpy.types.Object = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(thing)
    return thing


def export(file: Path, case: str) -> GlbFacts:
    if case == "none selected":
        bpy.ops.object.select_all(action="DESELECT")
        return export_glb(file, selection=True)
    if case == "lost colors":
        return export_glb(file, more={"export_vertex_color": "MATERIAL"})
    if case == "separate files":
        return export_glb(file, more={"export_format": "GLTF_SEPARATE"})
    if case == "no colors":
        return export_glb(file, vertex_color=False)
    return export_glb(file, animations=case in ("still", "moving"))


def main(name: str, case: str) -> None:
    empty_scene()
    if case != "nothing":
        first: bpy.types.Object = triangle("first", painted=True)
        triangle("second", painted=False)
        if case == "moving":
            first.keyframe_insert("location", frame=1)
            first.location.x = 3
            first.keyframe_insert("location", frame=10)
    facts: GlbFacts = export(Path(name), case)
    summary: dict[str, object] = {
        "meshes": {mesh.name: sorted(mesh.attributes) for mesh in facts.meshes},
        "triangles": facts.triangles,
        "materials": sorted(facts.materials),
        "animations": len(facts.animations),
    }
    print("FACTS " + json.dumps(summary))


if __name__ == "__main__":
    main(*script_args())
