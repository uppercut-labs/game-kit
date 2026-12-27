class_name MeshKit
extends RefCounted
## Builds a scene from simple shapes, each with a role such as "stone" or "light" in place of
## a material, so one table decides how the whole scene looks.
##
## Extend it to add shapes, or to change place(), which every shape goes through.

var _parent: Node3D
var _materials: Dictionary[String, Material]
var _detail: MeshDetail


## materials has the material for each role; more can be added later with set_material.
func _init(
	parent: Node3D,
	materials: Dictionary[String, Material],
	detail: MeshDetail = null,
) -> void:
	_parent = parent
	_materials = materials.duplicate()
	_detail = detail if detail != null else MeshDetail.new()


func set_material(role: String, material: Material) -> void:
	_materials[role] = material


## The role's material, or null with an error for a role that has none.
func material_for(role: String) -> Material:
	if not _materials.has(role):
		push_error("no material for the role %s; there are %s" % [role, _materials.keys()])
		return null
	return _materials[role]


## Adds any mesh to the scene. under takes the place of the kit's own parent.
func place(
	mesh: Mesh,
	position: Vector3,
	role: String,
	rotation: Vector3 = Vector3.ZERO,
	under: Node3D = null,
) -> MeshInstance3D:
	var instance: MeshInstance3D = MeshInstance3D.new()
	instance.mesh = mesh
	instance.material_override = material_for(role)
	instance.position = position
	instance.rotation = rotation
	(under if under != null else _parent).add_child(instance)
	return instance


func box(
	position: Vector3,
	size: Vector3,
	role: String = "body",
	rotation: Vector3 = Vector3.ZERO,
) -> MeshInstance3D:
	var mesh: BoxMesh = BoxMesh.new()
	mesh.size = size
	return place(mesh, position, role, rotation)


## A top_radius of 0 makes a cone; left out, it is the same as radius.
func cylinder(
	position: Vector3,
	radius: float,
	height: float,
	role: String = "body",
	segments: int = 8,
	top_radius: float = -1.0,
) -> MeshInstance3D:
	var mesh: CylinderMesh = CylinderMesh.new()
	mesh.bottom_radius = radius
	mesh.top_radius = radius if top_radius < 0.0 else top_radius
	mesh.height = height
	mesh.radial_segments = maxi(3, _detail.segments(segments))
	mesh.rings = 1
	return place(mesh, position, role)


func sphere(
	position: Vector3,
	radius: float,
	role: String = "body",
	rings: int = 4,
	segments: int = 8,
) -> MeshInstance3D:
	var mesh: SphereMesh = SphereMesh.new()
	mesh.radius = radius
	mesh.height = radius * 2.0
	mesh.radial_segments = maxi(4, _detail.segments(segments))
	mesh.rings = maxi(3, rings + _detail.extra_sphere_rings)
	return place(mesh, position, role)


func torus(
	position: Vector3,
	inner_radius: float,
	outer_radius: float,
	role: String = "accent",
	rotation: Vector3 = Vector3.ZERO,
) -> MeshInstance3D:
	var mesh: TorusMesh = TorusMesh.new()
	mesh.inner_radius = inner_radius
	mesh.outer_radius = outer_radius
	mesh.rings = _detail.torus_rings
	mesh.ring_segments = _detail.torus_ring_segments
	return place(mesh, position, role, rotation)


## A square bar from one point to another.
func beam(from: Vector3, to: Vector3, width: float, role: String = "body") -> MeshInstance3D:
	var length: float = from.distance_to(to)
	if length < 0.001:
		push_error("a beam needs two different points")
	var instance: MeshInstance3D = box((from + to) * 0.5, Vector3(width, length, width), role)
	if length >= 0.001:
		instance.basis = Basis(Quaternion(Vector3.UP, (to - from).normalized()))
	return instance


## An arch that is flat like a ribbon, standing on the ground at position. See
## MeshShapes.band_arch for u_end.
func ribbon_arch(
	position: Vector3,
	radius: float,
	width: float,
	role: String = "accent",
	rotation: Vector3 = Vector3.ZERO,
	u_end: float = -1.0,
) -> MeshInstance3D:
	var mesh: ArrayMesh = MeshShapes.band_arch(radius, width, _detail.arch_steps, PI, u_end)
	return place(mesh, position, role, rotation)


## A floating island whose plateau grows with it. Use SlabIsland itself to set the rest.
func island(
	position: Vector3,
	radius: float,
	height: float = 1.0,
	depth: float = 1.0,
	phase: Vector2 = Vector2.ZERO,
	role: String = "body",
) -> MeshInstance3D:
	var shape: SlabIsland = SlabIsland.new()
	shape.radius = radius
	shape.height = height
	shape.depth = depth
	shape.plateau_radius = radius * 0.38
	shape.plateau_height = height * 1.25
	shape.phase = phase
	var mesh: ArrayMesh = shape.build(_detail.island_column_step, _detail.island_min_columns)
	return place(mesh, position, role)
