extends TestCases

const TURNED: Basis = Basis(
	Vector3(0.36, 0.48, -0.8), Vector3(-0.8, 0.6, 0.0), Vector3(0.48, 0.64, 0.6),
)


func test_the_check_agrees_with_godots_own_meshes() -> void:
	for mesh: PrimitiveMesh in [
		BoxMesh.new(), SphereMesh.new(), CylinderMesh.new(), TorusMesh.new(), PrismMesh.new(),
		CapsuleMesh.new(), QuadMesh.new(),
	] as Array[PrimitiveMesh]:
		check_equal(MeshCheck.problems(mesh), PackedStringArray(), mesh.get_class())


func test_the_check_finds_each_fault() -> void:
	check_equal(MeshCheck.problems(null).size(), 1, "no mesh")
	check_equal(MeshCheck.problems(ArrayMesh.new()).size(), 1, "no surface")
	var wrong_side: ArrayMesh = _triangle([Vector3.ZERO, Vector3.RIGHT, Vector3.UP], Vector3.BACK)
	check("point away from (1)" in MeshCheck.problems(wrong_side)[0], "wrong winding")
	var right_side: ArrayMesh = _triangle([Vector3.ZERO, Vector3.UP, Vector3.RIGHT], Vector3.BACK)
	check_equal(MeshCheck.problems(right_side), PackedStringArray(), "right winding")
	var flat: ArrayMesh = _triangle([Vector3.ZERO, Vector3.UP, Vector3.UP * 2.0], Vector3.BACK)
	check("no triangle that can be seen" in MeshCheck.problems(flat)[0], "no area")
	var lines: ArrayMesh = ArrayMesh.new()
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array([Vector3.ZERO, Vector3.UP])
	lines.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	check("not made of triangles" in MeshCheck.problems(lines)[0], "lines")


func test_a_quad_faces_the_way_it_is_told_from_either_order() -> void:
	for normal: Vector3 in [
		Vector3.UP, Vector3.DOWN, Vector3.LEFT, Vector3.RIGHT, Vector3.BACK, Vector3.FORWARD,
		Vector3(1, 2, 3).normalized(),
	] as Array[Vector3]:
		var side: Vector3 = normal.cross(Vector3(0.3, 0.5, 0.8)).normalized()
		var up: Vector3 = normal.cross(side)
		for order: PackedInt32Array in [PackedInt32Array([0, 1, 2, 3]), PackedInt32Array([3, 2, 1, 0])]:
			var builder: MeshBuilder = MeshBuilder.new()
			for corner: Vector3 in [Vector3.ZERO, side, side + up, up] as Array[Vector3]:
				builder.vertex(corner, normal)
			builder.quad(order[0], order[1], order[2], order[3], normal)
			var mesh: ArrayMesh = builder.commit()
			check_equal(MeshCheck.problems(mesh), PackedStringArray(), "%s %s" % [normal, order])
			check_equal(MeshMeasure.triangles(mesh), 2, "triangles")


func test_only_the_channels_asked_for_are_in_the_mesh() -> void:
	var plain: Array = _one_quad(MeshBuilder.new()).surface_get_arrays(0)
	check(plain[Mesh.ARRAY_COLOR] == null, "no color")
	check(plain[Mesh.ARRAY_TEX_UV2] == null, "no uv2")
	check(plain[Mesh.ARRAY_CUSTOM0] == null, "no custom0")
	var all: int = MeshBuilder.Channel.COLOR | MeshBuilder.Channel.UV2 | MeshBuilder.Channel.CUSTOM0
	var full: Array = _one_quad(MeshBuilder.new(all)).surface_get_arrays(0)
	var colors: PackedColorArray = full[Mesh.ARRAY_COLOR]
	check(colors[2].is_equal_approx(Color(1.0, 0.2, 0.4)), "color: %s" % colors[2])
	var uv2s: PackedVector2Array = full[Mesh.ARRAY_TEX_UV2]
	check_equal(uv2s[1], Vector2(1, 99), "uv2")
	var custom: PackedFloat32Array = full[Mesh.ARRAY_CUSTOM0]
	var as_given: PackedFloat32Array = [2.5, -1.0, 0.0, 1.0]
	check_equal(custom.slice(4, 8), as_given, "custom0 is not cut to 0..1")
	var uvs: PackedVector2Array = full[Mesh.ARRAY_TEX_UV]
	check_equal(uvs[3], Vector2(3, 0), "uv")


func test_a_flat_quad() -> void:
	var corners: Array[Vector3] = [Vector3.ZERO, Vector3.RIGHT, Vector3(1, 1, 0), Vector3.UP]
	var builder: MeshBuilder = MeshBuilder.new(MeshBuilder.Channel.COLOR)
	builder.flat_quad(corners)
	check_equal(builder.normal_of(0), Vector3.BACK, "counterclockwise corners face you")
	builder.flat_quad(corners, Vector3(0.1, 0.0, -1.0))
	check_equal(builder.normal_of(6), Vector3.FORWARD, "facing decides")
	corners[2].z = 0.5
	builder.flat_quad(corners)
	check(builder.normal_of(12) != builder.normal_of(15), "a bent quad has two normals")
	corners[2] = corners[1]
	builder.flat_quad(corners)
	check_equal(builder.vertex_count(), 21, "a half with no area is left out")
	check_equal(MeshCheck.problems(builder.commit()), PackedStringArray(), "faces")
	expect_errors(2)
	builder.flat_quad([Vector3.ZERO, Vector3.UP])
	builder.flat_quad(corners, Vector3.ZERO, [Vector2.ZERO])
	check_equal(builder.vertex_count(), 21, "a wrong call adds nothing")


func test_boxes_are_closed_and_face_outward() -> void:
	for placement: Transform3D in [
		Transform3D.IDENTITY,
		Transform3D(TURNED, Vector3(3, -2, 1)),
		Transform3D(Basis.from_scale(Vector3(-1, 1, 1)), Vector3.ONE),
	] as Array[Transform3D]:
		var builder: MeshBuilder = MeshBuilder.new()
		builder.box(placement, Vector3(1, 2, 3))
		var mesh: ArrayMesh = builder.commit()
		check_equal(MeshCheck.problems(mesh), PackedStringArray(), "faces")
		check_near(MeshMeasure.volume(mesh), 6.0, 1e-4, "volume")
		check_equal(MeshMeasure.open_edges(mesh), 0, "open edges")


func test_only_a_boxs_top_gets_the_top_values() -> void:
	var builder: MeshBuilder = MeshBuilder.new(MeshBuilder.Channel.UV2)
	builder.box(Transform3D.IDENTITY, Vector3.ONE, Color.WHITE, Vector2(0, 1))
	var arrays: Array = builder.commit().surface_get_arrays(0)
	var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var uv2s: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV2]
	for index: int in normals.size():
		check_equal(uv2s[index].y, 1.0 if normals[index].y > 0.99 else 0.0, "uv2 %d" % index)


func test_beams_run_from_point_to_point() -> void:
	var from: Vector3 = Vector3(1, 1, 1)
	for along: Vector3 in [
		Vector3.UP, Vector3.DOWN, Vector3.RIGHT, Vector3.BACK, Vector3(1, 5, -2), Vector3(0, 1, 1e-3),
	] as Array[Vector3]:
		for up: Vector3 in [Vector3.UP, Vector3.BACK, Vector3(0, 3, 0)] as Array[Vector3]:
			var builder: MeshBuilder = MeshBuilder.new()
			builder.beam(from, from + along * 2.0, 0.2, 0.4, Color.WHITE, up)
			var mesh: ArrayMesh = builder.commit()
			var about: String = "%s up %s" % [along, up]
			check_equal(MeshCheck.problems(mesh), PackedStringArray(), about)
			check_near(MeshMeasure.volume(mesh), 0.08 * along.length() * 2.0, 1e-3, about)
			var middle: Vector3 = mesh.get_aabb().get_center()
			check(middle.is_equal_approx(from + along), "%s: middle %s" % [about, middle])
	var nothing: MeshBuilder = MeshBuilder.new()
	nothing.beam(from, from, 1, 1)
	check_equal(nothing.vertex_count(), 0, "no length, no beam")


func test_commit_adds_a_surface_each_time_and_nothing_when_empty() -> void:
	var mesh: ArrayMesh = _one_quad(MeshBuilder.new())
	var second: ArrayMesh = _one_quad(MeshBuilder.new(MeshBuilder.Channel.COLOR), mesh)
	check(second == mesh, "the same mesh")
	check_equal(mesh.get_surface_count(), 2, "surfaces")
	check_equal(MeshBuilder.new().commit(mesh).get_surface_count(), 2, "an empty builder")
	check_equal(MeshBuilder.new().commit().get_surface_count(), 0, "an empty builder alone")


func _one_quad(builder: MeshBuilder, mesh: ArrayMesh = null) -> ArrayMesh:
	var corners: Array[Vector3] = [Vector3.ZERO, Vector3.RIGHT, Vector3(1, 0, 1), Vector3.BACK]
	for index: int in 4:
		builder.vertex(
			corners[index], Vector3.UP, Vector2(index, 0), Color(1.0, 0.2, 0.4), Vector2(1, 99),
			Color(2.5, -1.0, 0.0),
		)
	builder.quad(0, 1, 2, 3, Vector3.UP)
	return builder.commit(mesh)


func _triangle(corners: PackedVector3Array, normal: Vector3) -> ArrayMesh:
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = corners
	arrays[Mesh.ARRAY_NORMAL] = PackedVector3Array([normal, normal, normal])
	var mesh: ArrayMesh = ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh
