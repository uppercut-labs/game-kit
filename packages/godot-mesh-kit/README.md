# godot-mesh-kit

Builds low-poly meshes in GDScript with every face on the right side. Say which way a face looks and the corners are put in the order Godot draws from there, so nothing disappears when culling is on.

Godot draws a triangle from the side its corners run clockwise on, the opposite of most textbooks. Code that gets this wrong looks fine as long as the material draws both sides, and has holes when it does not.

Version 1.0.0. MIT licence.

## Install

Copy the folder `uppercut_mesh` from the release tag `godot-mesh-kit@1.0.0`, its `.uid` files included, to `addons/uppercut_mesh` in your project. [managed-copies](https://github.com/uppercut-labs/bash-kit/tree/main/packages/managed-copies) does that, and also tells you about newer versions and local edits:

```sh
managed-copies add uppercut_mesh uppercut-labs/game-kit packages/godot-mesh-kit/uppercut_mesh --version godot-mesh-kit@1.0.0 --to addons/uppercut_mesh
```

It needs Godot 4.5 or later. There is no plugin to switch on: the classes are there once Godot has imported the project.

## Use

One mesh out of many pieces, so it is one draw call:

```gdscript
var builder: MeshBuilder = MeshBuilder.new(MeshBuilder.Channel.COLOR)
builder.box(Transform3D(Basis.IDENTITY, Vector3(0, 1, 0)), Vector3(2, 0.1, 1), Color.SADDLE_BROWN)
for x: float in [-0.9, 0.9]:
	for z: float in [-0.4, 0.4]:
		builder.beam(Vector3(x, 0, z), Vector3(x, 0.95, z), 0.1, 0.1, Color.SIENNA)
var table: ArrayMesh = builder.commit()
print(table.get_faces().size() / 3, " triangles, problems: ", MeshCheck.problems(table))
```

```text
60 triangles, problems: []
```

A scene out of shapes, each with a role in place of a material:

```gdscript
var kit: MeshKit = MeshKit.new(self, {"body": stone, "accent": gold})
kit.island(Vector3.ZERO, 6.0)
kit.cylinder(Vector3(0, 2, 0), 0.4, 3.0)
kit.ribbon_arch(Vector3(0, 1, 0), 2.0, 0.3)
```

A test for any mesh, here a triangle with its corners listed counterclockwise:

```gdscript
print(MeshCheck.problems(by_hand))
```

```text
["surface 0: triangle drawn on the side its normals point away from (1)"]
```

## What is in it

| Class | What it does |
| --- | --- |
| `MeshBuilder` | Collects vertices with `vertex(...)` and faces with `quad`, `triangle`, `flat_quad`, `box` and `beam`. `commit(mesh)` makes a surface. The constructor takes the extra data the material reads: `Channel.COLOR`, `UV2` and `CUSTOM0` |
| `MeshShapes` | `lathe(profile, segments, radius_scale)` turns a profile around the Y axis, cups included. `arc_tube(radius, tube_radius, start, sweep, segments, sides)` is part of a ring, or a whole one. `band_arch(radius, width, steps, sweep, u_end)` is a flat arch |
| `SlabIsland` | A floating island cut into thin slabs. Set `radius`, `height`, `depth`, `plateau_radius`, `plateau_height`, `phase`, `spacing`, `thickness` and `lobes`, then call `build(column_step, min_columns)`. `top_height(x, z)` says where the ground is |
| `MeshKit` | `box`, `cylinder`, `sphere`, `torus`, `beam`, `ribbon_arch` and `island`, each with a role. Extend it and change `place`, and every shape changes |
| `MeshDetail` | How finely a `MeshKit` cuts round shapes. The defaults are blocky |
| `MeshCheck` | `problems(mesh)`: faces drawn on the wrong side, normals that are missing or not one long, points at no real place, and nothing to see |

## Rules it keeps

- The same numbers give the same mesh. Nothing is random.
- Wrong numbers report an error and give an empty mesh, never half of one.
- Texture coordinates run on from one piece to the next, and an arch's texture repeats once per unit of length unless `u_end` says otherwise.
- Triangles with no area, as at the tip of a cone, are left out.

## Limits

- `quad` puts all of a face on one side. For a bent one with a visible fold use `flat_quad`.
- `box` and `beam` in `MeshBuilder` expect a placement without scale; give the size instead.
- A mesh without `Channel.COLOR` reads as white in a shader that uses `COLOR`.
- No collision shapes, no tangents, no levels of detail. Godot makes the first two from a mesh: `create_trimesh_shape()` and `SurfaceTool.generate_tangents()`.

## Tests

```sh
GODOT=/path/to/godot tests/run.sh
```

The script needs Bash and Godot, and finds `godot` on the PATH by itself. The tests treat untyped code as an error, and a script that does not load fails the run even though Godot exits 0. They measure the meshes, without a window: a scene is not drawn. Tested with Godot 4.5.2, 4.6 and 4.7.2 on macOS (Apple silicon), and with 4.7.2 on Linux (arm64).
