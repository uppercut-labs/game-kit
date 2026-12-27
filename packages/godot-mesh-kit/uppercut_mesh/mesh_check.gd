class_name MeshCheck
extends RefCounted
## Finds what is wrong with a mesh and does not show with culling off or from one side.

const _UNIT_TOLERANCE: float = 0.01


## One line per kind of fault and surface, with how many times it is there. Nothing means the
## mesh is fine. A mesh with nothing to see is a fault, because it proves nothing.
static func problems(mesh: Mesh) -> PackedStringArray:
	var found: PackedStringArray = []
	if mesh == null or mesh.get_surface_count() == 0:
		return ["the mesh has no surface"]
	for surface: int in mesh.get_surface_count():
		if mesh is ArrayMesh:
			var array_mesh: ArrayMesh = mesh
			if array_mesh.surface_get_primitive_type(surface) != Mesh.PRIMITIVE_TRIANGLES:
				found.append("surface %d is not made of triangles" % surface)
				continue
		var faults: Dictionary[String, int] = _faults(mesh.surface_get_arrays(surface))
		for fault: String in faults:
			found.append("surface %d: %s (%d)" % [surface, fault, faults[fault]])
	return found


static func _faults(arrays: Array) -> Dictionary[String, int]:
	var faults: Dictionary[String, int] = {}
	var positions: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var normals: PackedVector3Array = []
	if arrays[Mesh.ARRAY_NORMAL] is PackedVector3Array:
		normals = arrays[Mesh.ARRAY_NORMAL]
	else:
		_count(faults, "no normals")
	var corners: PackedInt32Array = []
	if arrays[Mesh.ARRAY_INDEX] is PackedInt32Array:
		corners = arrays[Mesh.ARRAY_INDEX]
	else:
		corners = PackedInt32Array(range(positions.size()))
	for position: Vector3 in positions:
		if not position.is_finite():
			_count(faults, "vertex that is not at a real place")
	for normal: Vector3 in normals:
		if absf(normal.length() - 1.0) > _UNIT_TOLERANCE:
			_count(faults, "normal that is not one long")
	var seen: int = 0
	for first: int in range(0, corners.size() - 2, 3):
		var a: int = corners[first]
		var b: int = corners[first + 1]
		var c: int = corners[first + 2]
		var cross: Vector3 = (positions[b] - positions[a]).cross(positions[c] - positions[a])
		# Triangles with no area do no harm; Godot's own sphere has them at its poles.
		if cross.length_squared() < MeshBuilder.SMALLEST_CROSS_SQUARED:
			continue
		seen += 1
		if not normals.is_empty():
			var facing: Vector3 = normals[a] + normals[b] + normals[c]
			# Godot draws the side the corners run clockwise on, and their cross product
			# points away from it.
			if cross.dot(facing) >= 0.0:
				_count(faults, "triangle drawn on the side its normals point away from")
	if seen == 0:
		_count(faults, "no triangle that can be seen")
	return faults


static func _count(faults: Dictionary[String, int], fault: String) -> void:
	faults[fault] = faults.get(fault, 0) + 1
