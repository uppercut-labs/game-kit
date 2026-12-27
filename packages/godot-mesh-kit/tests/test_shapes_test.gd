extends TestCases

const CUP: PackedVector2Array = [
	Vector2(0, 0), Vector2(1, 0), Vector2(1, 2), Vector2(0.8, 2), Vector2(0.8, 0.2), Vector2(0, 0.2),
]


func test_a_turned_cylinder() -> void:
	var profile: PackedVector2Array = [Vector2(0, 0), Vector2(1, 0), Vector2(1, 2), Vector2(0, 2)]
	var mesh: ArrayMesh = MeshShapes.lathe(profile, 48)
	check_equal(MeshCheck.problems(mesh), PackedStringArray(), "faces")
	check_equal(MeshMeasure.open_edges(mesh), 0, "open edges")
	check_near(MeshMeasure.volume(mesh), TAU, 0.05, "volume")
	var normals: PackedVector3Array = mesh.surface_get_arrays(0)[Mesh.ARRAY_NORMAL]
	check_close(normals[0], Vector3.DOWN, "bottom")
	check_close(normals[normals.size() - 1], Vector3.UP, "top")


func test_the_inside_of_a_cup_faces_the_hollow() -> void:
	var mesh: ArrayMesh = MeshShapes.lathe(CUP, 32)
	check_equal(MeshCheck.problems(mesh), PackedStringArray(), "faces")
	check_equal(MeshMeasure.open_edges(mesh), 0, "open edges")
	# The wall and floor alone, not the space inside.
	check_near(MeshMeasure.volume(mesh), PI * (2.0 - 0.64 * 1.8), 0.05, "volume")
	var normals: PackedVector3Array = mesh.surface_get_arrays(0)[Mesh.ARRAY_NORMAL]
	check_close(normals[normals.size() - 1], Vector3.UP, "the floor inside faces up")


func test_a_radius_scale_makes_ridges() -> void:
	var profile: PackedVector2Array = [Vector2(1, 0), Vector2(1, 1), Vector2(1, 2)]
	var ridges: Callable = func(angle: float, height: float) -> float:
		return 1.5 if height == 1.0 and angle < 0.1 else 1.0
	var positions: PackedVector3Array = (
		MeshShapes.lathe(profile, 8, ridges).surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	)
	check_equal(positions[9], Vector3(1.5, 1, 0), "the ridge")
	check_equal(positions[0], Vector3(1, 0, 0), "below it")


func test_part_of_a_ring_is_closed_and_a_whole_one_has_no_walls_inside() -> void:
	for sweep: float in [PI * 0.5, -PI * 0.5, TAU]:
		var mesh: ArrayMesh = MeshShapes.arc_tube(3.0, 0.5, 0.3, sweep, 40, 16)
		var about: String = "sweep %.2f" % sweep
		check_equal(MeshCheck.problems(mesh), PackedStringArray(), about)
		check_equal(MeshMeasure.open_edges(mesh), 0, about)
		check_near(MeshMeasure.volume(mesh), PI * 0.25 * 3.0 * absf(sweep), 0.5, about)
		var caps: int = 0 if sweep == TAU else 2 * 16
		check_equal(MeshMeasure.triangles(mesh), 40 * 16 * 2 + caps, about)


func test_an_arch() -> void:
	var mesh: ArrayMesh = MeshShapes.band_arch(4.0, 0.5, 12)
	check_equal(MeshCheck.problems(mesh), PackedStringArray(), "faces")
	var bounds: AABB = mesh.get_aabb()
	check(bounds.position.is_equal_approx(Vector3(-4, 0, 0)), "it stands on the ground: %s" % bounds)
	check_close(bounds.size, Vector3(8, 4, 0), "size")
	check_near(_highest_u(mesh), 4.0 * PI, 1e-4, "the texture repeats once per unit")
	check_near(_highest_u(MeshShapes.band_arch(4.0, 0.5, 12, PI, 1.0)), 1.0, 1e-6, "once in all")


func test_an_archs_texture_runs_on_from_step_to_step() -> void:
	var arrays: Array = MeshShapes.band_arch(4.0, 0.5, 3, PI, 3.0).surface_get_arrays(0)
	var uvs: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV]
	check_equal(uvs.slice(0, 6), PackedVector2Array([
		Vector2(0, 0), Vector2(1, 0), Vector2(0, 1), Vector2(0, 1), Vector2(1, 0), Vector2(1, 1),
	]), "first step")
	check_equal(uvs[6], Vector2(1, 0), "the second starts where the first ends")


func test_an_island() -> void:
	var island: SlabIsland = SlabIsland.new()
	island.radius = 5.0
	island.phase = Vector2(0.7, 1.4)
	var mesh: ArrayMesh = island.build(1.4, 3)
	check_equal(MeshCheck.problems(mesh), PackedStringArray(), "faces")
	check_equal(MeshMeasure.open_edges(mesh), 0, "every slab is closed")
	check(MeshMeasure.volume(mesh) > 0.0, "and right side out")
	var again: SlabIsland = SlabIsland.new()
	again.radius = 5.0
	again.phase = Vector2(0.7, 1.4)
	var arrays: Array = mesh.surface_get_arrays(0)
	check(again.build(1.4, 3).surface_get_arrays(0) == arrays, "the same each time")
	again.phase = Vector2.ZERO
	check(again.build(1.4, 3).surface_get_arrays(0) != arrays, "phase changes it")


func test_an_islands_ground_is_where_it_says() -> void:
	var island: SlabIsland = SlabIsland.new()
	var arrays: Array = island.build(0.5, 3).surface_get_arrays(0)
	var positions: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var colors: PackedColorArray = arrays[Mesh.ARRAY_COLOR]
	var on_top: int = 0
	for index: int in positions.size():
		if colors[index].r < 0.5:
			continue
		on_top += 1
		var place: Vector3 = positions[index]
		# The slab's own z is in the middle of its thickness.
		var nearest: float = roundf((place.z + island.radius * 1.3) / island.spacing)
		var middle: float = nearest * island.spacing - island.radius * 1.3
		if absf(place.y - island.top_height(place.x, middle)) > 1e-3:
			check(false, "ground at %s is %f" % [place, island.top_height(place.x, middle)])
			return
	check(on_top > 100, "looked at %d places" % on_top)
	check_equal(island.top_height(0, 0), island.plateau_height, "the plateau")
	check(island.contains(0, 0) and not island.contains(20, 0), "contains")
	check_equal(island.extent(100.0), Vector2.ZERO, "no island there")


func test_wrong_numbers_give_an_error_and_an_empty_mesh() -> void:
	expect_errors(6)
	var flat: SlabIsland = SlabIsland.new()
	flat.radius = 0.0
	for mesh: ArrayMesh in [
		MeshShapes.lathe([Vector2.ONE], 8),
		MeshShapes.lathe(CUP, 2),
		MeshShapes.arc_tube(1.0, 0.1, 0.0, 0.0, 8, 8),
		MeshShapes.band_arch(1.0, 2.0, 8),
		MeshShapes.band_arch(1.0, 0.2, 8, NAN),
		flat.build(1.0, 1),
	] as Array[ArrayMesh]:
		check_equal(mesh.get_surface_count(), 0, "surfaces")


func _highest_u(mesh: ArrayMesh) -> float:
	var highest: float = 0.0
	var uvs: PackedVector2Array = mesh.surface_get_arrays(0)[Mesh.ARRAY_TEX_UV]
	for uv: Vector2 in uvs:
		highest = maxf(highest, uv.x)
	return highest
