class_name MeshMeasure
extends RefCounted
## Measures a mesh from its triangles, for the tests.


static func triangles(mesh: Mesh) -> int:
	return _corners(mesh).size() / 3


## The space a closed mesh encloses. Negative when its faces point inward.
static func volume(mesh: Mesh) -> float:
	var corners: PackedVector3Array = _corners(mesh)
	var sum: float = 0.0
	for first: int in range(0, corners.size(), 3):
		sum -= corners[first].dot(corners[first + 1].cross(corners[first + 2]))
	return sum / 6.0


## Edges without a neighbour that runs along them the other way. None in a closed mesh.
static func open_edges(mesh: Mesh) -> int:
	var corners: PackedVector3Array = _corners(mesh)
	var balance: Dictionary[String, int] = {}
	for first: int in range(0, corners.size(), 3):
		for side: int in 3:
			var from: String = _place(corners[first + side])
			var to: String = _place(corners[first + (side + 1) % 3])
			var key: String = from + to if from < to else to + from
			balance[key] = balance.get(key, 0) + (1 if from < to else -1)
	return balance.values().filter(func(count: int) -> bool: return count != 0).size()


static func _corners(mesh: Mesh) -> PackedVector3Array:
	return mesh.get_faces()


static func _place(position: Vector3) -> String:
	var snapped_position: Vector3i = Vector3i((position * 2000.0).round())
	return "%s " % snapped_position
