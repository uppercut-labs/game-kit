class_name MeshBuilder
extends RefCounted
## Collects vertices and faces, and makes one mesh surface of them.
##
## Every face is given the direction it faces, and its corners are put in the order Godot
## draws from that side: clockwise is the front. So the order a caller lists corners in,
## which is easy to get wrong and invisible with culling off, does not matter.

## Vertex data that only some materials read. Position, normal, UV and index are always there.
enum Channel {
	COLOR = 1,
	UV2 = 2,
	## Four floats, read as CUSTOM0 in a shader.
	CUSTOM0 = 4,
}

## Twice the area, squared, below which a triangle is left out: nothing of it can be seen.
const SMALLEST_CROSS_SQUARED: float = 1e-16
## How far a texture repeats along a box, per unit of length.
const BOX_UV_SCALE: float = 0.5
## The sides of a box: outward, then the two directions along the side.
const _BOX_SIDES: Array[Basis] = [
	Basis(Vector3.RIGHT, Vector3.BACK, Vector3.UP),
	Basis(Vector3.LEFT, Vector3.FORWARD, Vector3.UP),
	Basis(Vector3.UP, Vector3.RIGHT, Vector3.BACK),
	Basis(Vector3.DOWN, Vector3.RIGHT, Vector3.FORWARD),
	Basis(Vector3.BACK, Vector3.LEFT, Vector3.UP),
	Basis(Vector3.FORWARD, Vector3.RIGHT, Vector3.UP),
]

var _channels: int
var _positions: PackedVector3Array = []
var _normals: PackedVector3Array = []
var _uvs: PackedVector2Array = []
var _uv2s: PackedVector2Array = []
var _colors: PackedColorArray = []
var _custom0: PackedFloat32Array = []
var _indices: PackedInt32Array = []


## channels: the Channel values the material reads, joined with |.
func _init(channels: int = 0) -> void:
	_channels = channels


## Adds a vertex and returns its number for the face calls. Values of a channel this builder
## was not made with are dropped.
func vertex(
	position: Vector3,
	normal: Vector3,
	uv: Vector2 = Vector2.ZERO,
	color: Color = Color.WHITE,
	uv2: Vector2 = Vector2.ZERO,
	custom0: Color = Color.BLACK,
) -> int:
	_positions.append(position)
	_normals.append(normal)
	_uvs.append(uv)
	if _channels & Channel.COLOR:
		_colors.append(color)
	if _channels & Channel.UV2:
		_uv2s.append(uv2)
	if _channels & Channel.CUSTOM0:
		_custom0.append_array([custom0.r, custom0.g, custom0.b, custom0.a])
	return _positions.size() - 1


func vertex_count() -> int:
	return _positions.size()


func position_of(index: int) -> Vector3:
	return _positions[index]


func normal_of(index: int) -> Vector3:
	return _normals[index]


## A face through four vertices, listed around its edge in either direction.
func quad(a: int, b: int, c: int, d: int, facing: Vector3) -> void:
	var across: Vector3 = _positions[c] - _positions[a]
	var turn: Vector3 = across.cross(_positions[d] - _positions[b])
	if turn.dot(facing) > 0.0:
		_add_indices(a, c, b)
		_add_indices(a, d, c)
	else:
		_add_indices(a, b, c)
		_add_indices(a, c, d)


## A face through three vertices, listed in either direction.
func triangle(a: int, b: int, c: int, facing: Vector3) -> void:
	if _cross(_positions[a], _positions[b], _positions[c]).dot(facing) > 0.0:
		_add_indices(a, c, b)
	else:
		_add_indices(a, b, c)


## Four corners around an edge as two flat triangles with their own vertices, so the edge
## stays sharp and a bent quad shows its fold. Without facing, the quad faces you when you
## see the corners listed counterclockwise. Empty uvs are 0 to 1, empty colors are white.
func flat_quad(
	corners: Array[Vector3],
	facing: Vector3 = Vector3.ZERO,
	uvs: Array[Vector2] = [],
	colors: Array[Color] = [],
) -> void:
	if (
		corners.size() != 4
		or uvs.size() not in [0, 4]
		or colors.size() not in [0, 4]
	):
		push_error("flat_quad needs 4 corners, and 4 uvs and 4 colors when it gets any")
		return
	var texture: Array[Vector2] = uvs
	if texture.is_empty():
		texture = [Vector2(0, 0), Vector2(1, 0), Vector2(1, 1), Vector2(0, 1)]
	for order: PackedInt32Array in [PackedInt32Array([0, 1, 2]), PackedInt32Array([0, 2, 3])]:
		var cross: Vector3 = _cross(corners[order[0]], corners[order[1]], corners[order[2]])
		if cross.length_squared() < SMALLEST_CROSS_SQUARED:
			continue
		var normal: Vector3 = cross.normalized()
		if facing != Vector3.ZERO and normal.dot(facing) < 0.0:
			normal = -normal
		var added: PackedInt32Array = []
		for corner: int in order:
			var color: Color = Color.WHITE if colors.is_empty() else colors[corner]
			added.append(vertex(corners[corner], normal, texture[corner], color))
		triangle(added[0], added[1], added[2], normal)


## A box around placement's origin, turned by its basis. top_uv2 goes to the side that faces
## up before turning, for a shader that treats it differently; the other sides get zero.
func box(
	placement: Transform3D,
	size: Vector3,
	color: Color = Color.WHITE,
	top_uv2: Vector2 = Vector2.ZERO,
	custom0: Color = Color.BLACK,
) -> void:
	var half: Vector3 = size * 0.5
	for side: Basis in _BOX_SIDES:
		var normal: Vector3 = (placement.basis * side.x).normalized()
		var middle: Vector3 = side.x * half
		var along: Vector3 = side.y * half
		var up: Vector3 = side.z * half
		var uv2: Vector2 = top_uv2 if side.x == Vector3.UP else Vector2.ZERO
		var added: PackedInt32Array = []
		for corner: Vector3 in [
			middle - along - up,
			middle + along - up,
			middle + along + up,
			middle - along + up,
		] as Array[Vector3]:
			var point: Vector3 = placement * corner
			var uv: Vector2 = Vector2(point.x + point.z, point.y) * BOX_UV_SCALE
			added.append(vertex(point, normal, uv, color, uv2, custom0))
		quad(added[0], added[1], added[2], added[3], normal)


## A box from one point to another. up says which way its height goes. Points that are the
## same add nothing.
func beam(
	from: Vector3,
	to: Vector3,
	width: float,
	height: float,
	color: Color = Color.WHITE,
	up: Vector3 = Vector3.UP,
	top_uv2: Vector2 = Vector2.ZERO,
	custom0: Color = Color.BLACK,
) -> void:
	var length: float = from.distance_to(to)
	if length < 1e-4:
		return
	var forward: Vector3 = (to - from).normalized()
	# A beam along its own up direction has no side to call the top, so any other will do.
	var safe_up: Vector3 = up if absf(forward.dot(up.normalized())) < 0.98 else Vector3.BACK
	if absf(forward.dot(safe_up.normalized())) >= 0.98:
		safe_up = Vector3.RIGHT
	var turned: Basis = Basis.looking_at(forward, safe_up)
	var size: Vector3 = Vector3(width, height, length)
	box(Transform3D(turned, (from + to) * 0.5), size, color, top_uv2, custom0)


## Adds what was collected to mesh as one surface, or to a new mesh. The builder keeps what it
## holds. With no face in it the mesh is returned as it was: Godot refuses an empty surface.
func commit(mesh: ArrayMesh = null) -> ArrayMesh:
	var result: ArrayMesh = mesh if mesh != null else ArrayMesh.new()
	if _indices.is_empty():
		return result
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = _positions
	arrays[Mesh.ARRAY_NORMAL] = _normals
	arrays[Mesh.ARRAY_TEX_UV] = _uvs
	arrays[Mesh.ARRAY_INDEX] = _indices
	if _channels & Channel.COLOR:
		arrays[Mesh.ARRAY_COLOR] = _colors
	if _channels & Channel.UV2:
		arrays[Mesh.ARRAY_TEX_UV2] = _uv2s
	var flags: int = 0
	if _channels & Channel.CUSTOM0:
		arrays[Mesh.ARRAY_CUSTOM0] = _custom0
		flags = Mesh.ARRAY_CUSTOM_RGBA_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT
	result.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, flags)
	return result


func _cross(a: Vector3, b: Vector3, c: Vector3) -> Vector3:
	return (b - a).cross(c - a)


func _add_indices(a: int, b: int, c: int) -> void:
	var cross: Vector3 = _cross(_positions[a], _positions[b], _positions[c])
	if cross.length_squared() >= SMALLEST_CROSS_SQUARED:
		_indices.append_array([a, b, c])
