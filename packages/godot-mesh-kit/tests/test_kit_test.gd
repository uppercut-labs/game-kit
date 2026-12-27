extends TestCases

var _stone: StandardMaterial3D = StandardMaterial3D.new()
var _glow: StandardMaterial3D = StandardMaterial3D.new()


func test_every_shape_lands_in_the_scene_with_its_material() -> void:
	var parent: Node3D = Node3D.new()
	var kit: MeshKit = MeshKit.new(parent, {"body": _stone, "accent": _glow})
	var shapes: Array[MeshInstance3D] = [
		kit.box(Vector3.ONE, Vector3(1, 2, 3)),
		kit.cylinder(Vector3.ONE, 1.0, 2.0),
		kit.sphere(Vector3.ONE, 1.0),
		kit.beam(Vector3.ZERO, Vector3.ONE, 0.2),
		kit.island(Vector3.ONE, 4.0),
		kit.torus(Vector3.ONE, 0.5, 1.0),
		kit.ribbon_arch(Vector3.ONE, 2.0, 0.3),
	]
	for index: int in shapes.size():
		check(shapes[index].get_parent() == parent, "%d is in the scene" % index)
		var wanted: Material = _stone if index < 5 else _glow
		check(shapes[index].material_override == wanted, "%d has its material" % index)
		check_equal(MeshCheck.problems(shapes[index].mesh), PackedStringArray(), "%d faces" % index)
	parent.free()


func test_a_beam_reaches_both_ends() -> void:
	var parent: Node3D = Node3D.new()
	var kit: MeshKit = MeshKit.new(parent, {"body": _stone})
	for to: Vector3 in [Vector3(3, 1, 2), Vector3(1, 5, 2), Vector3(1, -4, 2)] as Array[Vector3]:
		var from: Vector3 = Vector3(1, 1, 2)
		var beam: MeshInstance3D = kit.beam(from, to, 0.2)
		var half: Vector3 = Vector3.UP * from.distance_to(to) * 0.5
		var ends: Array[Vector3] = [beam.transform * half, beam.transform * -half]
		check(
			(ends[0].distance_to(to) < 1e-4 and ends[1].distance_to(from) < 1e-4)
			or (ends[1].distance_to(to) < 1e-4 and ends[0].distance_to(from) < 1e-4),
			"%s: %s" % [to, ends],
		)
	expect_errors(1)
	kit.beam(Vector3.ONE, Vector3.ONE, 0.2)
	parent.free()


func test_a_role_without_a_material_is_an_error_until_it_gets_one() -> void:
	var parent: Node3D = Node3D.new()
	var kit: MeshKit = MeshKit.new(parent, {"body": _stone})
	expect_errors(1)
	var bare: MeshInstance3D = kit.box(Vector3.ZERO, Vector3.ONE, "glas")
	check(bare.material_override == null and bare.get_parent() == parent, "placed all the same")
	kit.set_material("glass", _glow)
	var found: MeshInstance3D = kit.box(Vector3.ZERO, Vector3.ONE, "glass")
	check(found.material_override == _glow, "after set_material")
	parent.free()


func test_detail_decides_how_round_things_are() -> void:
	var fine: MeshDetail = MeshDetail.new()
	fine.segment_scale = 1.5
	fine.extra_sphere_rings = 2
	fine.torus_rings = 20
	fine.arch_steps = 24
	fine.island_column_step = 0.5
	var parent: Node3D = Node3D.new()
	var blocky_kit: MeshKit = MeshKit.new(parent, {"body": _stone, "accent": _stone})
	var kit: MeshKit = MeshKit.new(parent, {"body": _stone, "accent": _stone}, fine)
	var cylinder: CylinderMesh = kit.cylinder(Vector3.ZERO, 1, 1, "body", 7).mesh
	check_equal(cylinder.radial_segments, 11, "cylinder")
	var sphere: SphereMesh = kit.sphere(Vector3.ZERO, 1).mesh
	check_equal(sphere.rings, 6, "sphere")
	var torus: TorusMesh = kit.torus(Vector3.ZERO, 1, 2).mesh
	check_equal(torus.rings, 20, "torus")
	check_equal(MeshMeasure.triangles(kit.ribbon_arch(Vector3.ZERO, 2, 1).mesh), 48, "arch")
	check(
		MeshMeasure.triangles(kit.island(Vector3.ZERO, 4).mesh)
		> MeshMeasure.triangles(blocky_kit.island(Vector3.ZERO, 4).mesh),
		"island",
	)
	parent.free()


func test_a_kit_that_changes_place_changes_every_shape() -> void:
	var parent: Node3D = Node3D.new()
	var under: Node3D = Node3D.new()
	parent.add_child(under)
	var kit: LiftedKit = LiftedKit.new(parent, {"body": _stone})
	check_equal(kit.sphere(Vector3.ONE, 1).position, Vector3(1, 11, 1), "sphere")
	check_equal(kit.beam(Vector3.ZERO, Vector3.RIGHT * 2.0, 1).position, Vector3(1, 10, 0), "beam")
	var lower: MeshInstance3D = kit.place(BoxMesh.new(), Vector3.ZERO, "body", Vector3.ZERO, under)
	check(lower.get_parent() == under, "under")
	parent.free()


class LiftedKit:
	extends MeshKit

	func place(
		mesh: Mesh,
		position: Vector3,
		role: String,
		rotation: Vector3 = Vector3.ZERO,
		under: Node3D = null,
	) -> MeshInstance3D:
		return super(mesh, position + Vector3.UP * 10.0, role, rotation, under)
