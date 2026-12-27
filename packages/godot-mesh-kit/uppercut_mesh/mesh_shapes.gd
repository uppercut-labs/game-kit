class_name MeshShapes
extends RefCounted
## Shapes that Godot has no primitive for. The same numbers always give the same mesh.


## Turns a profile around the Y axis. profile is (radius, height), from the bottom up the
## outside; one that comes back down inside makes a cup. radius_scale, when given, is called
## with (angle, height) and returns a factor for the radius there, for ridges or a wobble.
## U goes once around, V from the first profile point to the last.
static func lathe(
	profile: PackedVector2Array,
	segments: int,
	radius_scale: Callable = Callable(),
) -> ArrayMesh:
	if profile.size() < 2 or segments < 3:
		push_error("lathe needs 2 profile points and 3 segments")
		return ArrayMesh.new()
	var rings: Array[PackedVector3Array] = []
	for point: Vector2 in profile:
		var ring: PackedVector3Array = []
		for step: int in segments:
			var angle: float = TAU * float(step) / segments
			var radius: float = point.x
			if radius_scale.is_valid():
				var factor: float = radius_scale.call(angle, point.y)
				radius *= factor
			ring.append(Vector3(cos(angle) * radius, point.y, sin(angle) * radius))
		rings.append(ring)
	var builder: MeshBuilder = MeshBuilder.new()
	var rows: Array[PackedInt32Array] = []
	for row: int in rings.size():
		var ids: PackedInt32Array = []
		for step: int in segments + 1:
			var uv: Vector2 = Vector2(float(step) / segments, float(row) / (rings.size() - 1))
			var normal: Vector3 = _lathe_normal(rings, row, step % segments)
			ids.append(builder.vertex(rings[row][step % segments], normal, uv))
		rows.append(ids)
	for row: int in rows.size() - 1:
		for step: int in segments:
			var a: int = rows[row][step]
			var b: int = rows[row][step + 1]
			var c: int = rows[row + 1][step + 1]
			var d: int = rows[row + 1][step]
			var facing: Vector3 = (
				builder.normal_of(a) + builder.normal_of(b)
				+ builder.normal_of(c) + builder.normal_of(d)
			)
			builder.quad(a, b, c, d, facing)
	return builder.commit()


## A tube along part of a circle around the Y axis, closed at both ends, or a whole ring when
## sweep is a full turn. U goes along the arc, V around the tube.
static func arc_tube(
	radius: float,
	tube_radius: float,
	start: float,
	sweep: float,
	segments: int,
	sides: int,
) -> ArrayMesh:
	if segments < 1 or sides < 3 or is_zero_approx(sweep):
		push_error("arc_tube needs a sweep, 1 segment and 3 sides")
		return ArrayMesh.new()
	var builder: MeshBuilder = MeshBuilder.new()
	var rows: Array[PackedInt32Array] = []
	for segment: int in segments + 1:
		var u: float = float(segment) / segments
		var outward: Vector3 = _on_circle(start + sweep * u)
		var row: PackedInt32Array = []
		for side: int in sides + 1:
			var around: float = TAU * float(side) / sides
			var normal: Vector3 = outward * cos(around) + Vector3.UP * sin(around)
			var point: Vector3 = outward * radius + normal * tube_radius
			row.append(builder.vertex(point, normal, Vector2(u, float(side) / sides)))
		rows.append(row)
	for segment: int in segments:
		for side: int in sides:
			var a: int = rows[segment][side]
			var c: int = rows[segment + 1][side + 1]
			builder.quad(
				a,
				rows[segment + 1][side],
				c,
				rows[segment][side + 1],
				builder.normal_of(a) + builder.normal_of(c),
			)
	if not is_equal_approx(absf(sweep), TAU):
		_cap_tube(builder, rows[0], start, -signf(sweep), radius, 0.0)
		_cap_tube(builder, rows[segments], start + sweep, signf(sweep), radius, 1.0)
	return builder.commit()


## A flat band bent into an arch in the XY plane, facing +Z and open at the bottom. A sweep of
## PI is half a circle. U runs from 0 to u_end along the arch, V from the inner edge to the
## outer. Without u_end the texture repeats once per unit of length, so it never stretches.
static func band_arch(
	radius: float,
	width: float,
	steps: int,
	sweep: float = PI,
	u_end: float = -1.0,
) -> ArrayMesh:
	# Asked this way round, so that a number that is not one is wrong as well.
	if steps < 1 or not (sweep > 0.0 and width > 0.0 and radius >= width):
		push_error("band_arch needs 1 step, a sweep, and a width no larger than the radius")
		return ArrayMesh.new()
	var last_u: float = u_end if u_end >= 0.0 else radius * sweep
	var positions: PackedVector3Array = []
	var normals: PackedVector3Array = []
	var uvs: PackedVector2Array = []
	var start: float = (PI - sweep) * 0.5
	for step: int in steps:
		var angle: float = start + sweep * float(step) / float(steps)
		var next_angle: float = start + sweep * float(step + 1) / float(steps)
		var here: Vector3 = Vector3(cos(angle), sin(angle), 0.0)
		var next: Vector3 = Vector3(cos(next_angle), sin(next_angle), 0.0)
		var u: float = float(step) / float(steps) * last_u
		var next_u: float = float(step + 1) / float(steps) * last_u
		var inner: float = radius - width
		positions.append_array([
			here * inner, next * inner, here * radius,
			here * radius, next * inner, next * radius,
		])
		uvs.append_array([
			Vector2(u, 0.0), Vector2(next_u, 0.0), Vector2(u, 1.0),
			Vector2(u, 1.0), Vector2(next_u, 0.0), Vector2(next_u, 1.0),
		])
		for _corner: int in 6:
			normals.append(Vector3.BACK)
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = positions
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	var mesh: ArrayMesh = ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## The side of the profile the normal is on follows from the profile's direction alone, so
## the inside of a cup faces the hollow.
static func _lathe_normal(rings: Array[PackedVector3Array], row: int, step: int) -> Vector3:
	var ring: PackedVector3Array = rings[row]
	var count: int = ring.size()
	var around: Vector3 = ring[(step + 1) % count] - ring[(step - 1 + count) % count]
	var upward: Vector3 = (
		rings[mini(row + 1, rings.size() - 1)][step] - rings[maxi(row - 1, 0)][step]
	)
	var normal: Vector3 = upward.cross(around)
	if normal.length() >= 1e-6:
		return normal.normalized()
	# On the axis the ring is one point: the bottom where the profile starts, the top where
	# it ends.
	return Vector3.DOWN if row == 0 else Vector3.UP


static func _cap_tube(
	builder: MeshBuilder,
	ring: PackedInt32Array,
	angle: float,
	direction: float,
	radius: float,
	u: float,
) -> void:
	var outward: Vector3 = Vector3(-sin(angle), 0.0, cos(angle)) * direction
	var middle: int = builder.vertex(_on_circle(angle) * radius, outward, Vector2(u, 0.5))
	for side: int in ring.size() - 1:
		var a: int = builder.vertex(builder.position_of(ring[side]), outward, Vector2(u, 0.0))
		var b: int = builder.vertex(builder.position_of(ring[side + 1]), outward, Vector2(u, 0.0))
		builder.triangle(middle, a, b, outward)


static func _on_circle(angle: float) -> Vector3:
	return Vector3(cos(angle), 0.0, sin(angle))
