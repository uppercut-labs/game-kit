class_name SlabIsland
extends RefCounted
## A floating island cut into thin upright slabs with air between them: rolling ground on top,
## a flat plateau in the middle, rock hanging below. The same numbers always give the same
## island, so a low and a high detail version of one island fit each other.
##
## What the mesh carries for a shader: UV is (x, distance below the top). UV2.x is 1 along the
## top edge, UV2.y the height above the slab's bottom edge, or NO_EDGE on the top and bottom
## faces' upper side. COLOR.r is 1 on the top faces, COLOR.g a value from 0 to 1 per slab.

## UV2.y where the height above the bottom edge has no meaning.
const NO_EDGE: float = 99.0
## The rock below was shaped for an island of this radius, and is scaled from there.
const _DEPTH_RADIUS: float = 10.5
const _EDGE_SEARCH_STEPS: int = 300
const _EDGE_REFINEMENTS: int = 20
## A slab shorter than this at the island's tip is left out.
const _SHORTEST_SLAB: float = 0.35
const _THINNEST_ROCK: float = 0.25

var radius: float = 10.5
## Factor for the height of the ground.
var height: float = 1.0
## Factor for how deep the rock hangs.
var depth: float = 1.0
## The flat middle: how far it reaches and how high it lies. A radius of 0 leaves it out.
var plateau_radius: float = 4.4
var plateau_height: float = 1.25
## Shifts the hills and the outline, for another island of the same size.
var phase: Vector2 = Vector2.ZERO
## Distance from slab to slab, and the thickness of each.
var spacing: float = 0.40
var thickness: float = 0.055
## Factor for how far the outline is from a circle.
var lobes: float = 1.0


## A repeatable value from 0 to 1 for a number.
static func hash1(value: float) -> float:
	var scrambled: float = sin(value * 127.1 + 311.7) * 43758.5453
	return scrambled - floorf(scrambled)


static func _smooth(from: float, to: float, value: float) -> float:
	var part: float = clampf((value - from) / (to - from), 0.0, 1.0)
	return part * part * (3.0 - 2.0 * part)


## column_step is the distance between height samples along a slab: about 1.4 for a blocky
## island, 0.08 for a smooth one. Every slab gets at least min_columns.
func build(column_step: float, min_columns: int) -> ArrayMesh:
	if column_step <= 0.0 or min_columns < 1 or spacing <= 0.0 or radius <= 0.0:
		push_error("an island needs a radius, spacing and column step above 0, and a column")
		return ArrayMesh.new()
	var builder: MeshBuilder = MeshBuilder.new(
		MeshBuilder.Channel.COLOR | MeshBuilder.Channel.UV2,
	)
	var count: int = ceili(radius * 2.6 / spacing)
	for slab: int in count + 1:
		var z: float = -radius * 1.3 + slab * spacing
		var edges: Vector2 = extent(z)
		if edges.y - edges.x >= _SHORTEST_SLAB:
			var columns: int = maxi(min_columns, ceili((edges.y - edges.x) / column_step))
			_add_slab(builder, z, edges, columns)
	return builder.commit()


## The height of the ground at a point, for putting things on the island.
func top_height(x: float, z: float) -> float:
	var from_middle: float = sqrt(x * x + z * z)
	var outward: float = clampf(from_middle / _outline(atan2(z, x)), 0.0, 1.0)
	var dome: float = 1.5 * (1.0 - outward * outward)
	var hills: float = (
		0.8 * sin(x * 0.52 + 0.3 + phase.x) * cos(z * 0.47 - 0.7 + phase.y)
		+ 0.38 * sin(x * 1.21 - z * 0.83 + 1.1 + phase.x)
		+ 0.16 * sin(x * 2.3 + z * 1.9 + 0.5)
	)
	var ground: float = (dome + hills * (0.35 + 0.65 * outward)) * height
	if plateau_radius > 0.0:
		var slope: float = _smooth(plateau_radius, plateau_radius + 1.8, from_middle)
		ground = lerpf(plateau_height, ground, slope)
	return ground * (1.0 - 0.85 * pow(outward, 5.0))


## The height of the underside at a point.
func bottom_height(x: float, z: float) -> float:
	var from_middle: float = sqrt(x * x + z * z)
	var outward: float = clampf(from_middle / _outline(atan2(z, x)), 0.0, 1.0)
	var rock: float = 0.7 + depth * 8.0 * pow(maxf(0.0, 1.0 - outward), 1.35)
	var crags: float = (
		0.8 * sin(x * 1.7 + 0.2 + phase.y) * sin(z * 1.9 - 0.4)
		+ 0.45 * sin(x * 3.3 - z * 2.9 + phase.x)
		+ 0.25 * sin(x * 5.1 + z * 4.3)
	)
	rock += crags * (0.3 + 0.7 * (1.0 - outward)) * depth
	return -rock * radius / _DEPTH_RADIUS


## Whether a point is on the island, seen from above.
func contains(x: float, z: float) -> bool:
	return sqrt(x * x + z * z) < _outline(atan2(z, x))


## The lowest and highest x of the island along the line at z, or zero where it has none.
func extent(z: float) -> Vector2:
	var limit: float = radius * 1.35
	var first: float = INF
	var last: float = -INF
	for step: int in _EDGE_SEARCH_STEPS + 1:
		var x: float = lerpf(-limit, limit, float(step) / _EDGE_SEARCH_STEPS)
		if contains(x, z):
			first = minf(first, x)
			last = maxf(last, x)
	if first == INF:
		return Vector2.ZERO
	var step_size: float = 2.0 * limit / _EDGE_SEARCH_STEPS
	return Vector2(
		_edge_between(first, first - step_size, z),
		_edge_between(last, last + step_size, z),
	)


func _edge_between(on_island: float, off_island: float, z: float) -> float:
	for _round: int in _EDGE_REFINEMENTS:
		var middle: float = 0.5 * (on_island + off_island)
		if contains(middle, z):
			on_island = middle
		else:
			off_island = middle
	return on_island


func _outline(angle: float) -> float:
	var waves: float = (
		0.07 * sin(3.0 * angle + 0.4 + phase.x)
		+ 0.045 * sin(5.0 * angle + 1.3 + phase.y)
		+ 0.02 * sin(9.0 * angle + 2.0)
	)
	return radius * (1.0 + lobes * waves)


func _add_slab(builder: MeshBuilder, z: float, edges: Vector2, columns: int) -> void:
	var xs: PackedFloat32Array = []
	var tops: PackedFloat32Array = []
	var bottoms: PackedFloat32Array = []
	for column: int in columns + 1:
		var x: float = lerpf(edges.x, edges.y, float(column) / columns)
		var top: float = top_height(x, z)
		xs.append(x)
		tops.append(top)
		bottoms.append(minf(bottom_height(x, z), top - _THINNEST_ROCK))
	var front: float = z + thickness * 0.5
	var back: float = z - thickness * 0.5
	var side: Color = Color(0.0, hash1(z * 3.7 + radius), 0.0)
	for column: int in columns:
		var low: Vector2 = Vector2(xs[column], xs[column + 1])
		var top: Vector2 = Vector2(tops[column], tops[column + 1])
		var bottom: Vector2 = Vector2(bottoms[column], bottoms[column + 1])
		_add_wall(builder, low, top, bottom, front, Vector3.BACK, side)
		_add_wall(builder, low, top, bottom, back, Vector3.FORWARD, side)
		_add_lid(builder, low, top, Vector2(back, front), Color(1.0, side.g, 0.0))
		_add_underside(builder, low, top, bottom, Vector2(back, front), side)
	for end: int in [0, columns]:
		_add_end(
			builder,
			Vector3.LEFT if end == 0 else Vector3.RIGHT,
			Vector3(xs[end], bottoms[end], back),
			Vector3(xs[end], tops[end], front),
			side,
		)


func _add_wall(
	builder: MeshBuilder,
	x: Vector2,
	top: Vector2,
	bottom: Vector2,
	z: float,
	normal: Vector3,
	color: Color,
) -> void:
	var tall: Vector2 = top - bottom
	var a: int = builder.vertex(
		Vector3(x.x, bottom.x, z), normal, Vector2(x.x, tall.x), color, Vector2(0.0, 0.0),
	)
	var b: int = builder.vertex(
		Vector3(x.y, bottom.y, z), normal, Vector2(x.y, tall.y), color, Vector2(0.0, 0.0),
	)
	var c: int = builder.vertex(
		Vector3(x.y, top.y, z), normal, Vector2(x.y, 0.0), color, Vector2(1.0, tall.y),
	)
	var d: int = builder.vertex(
		Vector3(x.x, top.x, z), normal, Vector2(x.x, 0.0), color, Vector2(1.0, tall.x),
	)
	builder.quad(a, b, c, d, normal)


func _add_lid(
	builder: MeshBuilder,
	x: Vector2,
	top: Vector2,
	z: Vector2,
	color: Color,
) -> void:
	var normal: Vector3 = Vector3(-(top.y - top.x) / (x.y - x.x), 1.0, 0.0).normalized()
	var uv2: Vector2 = Vector2(1.0, NO_EDGE)
	var a: int = builder.vertex(Vector3(x.x, top.x, z.x), normal, Vector2(x.x, 0.0), color, uv2)
	var b: int = builder.vertex(Vector3(x.y, top.y, z.x), normal, Vector2(x.y, 0.0), color, uv2)
	var c: int = builder.vertex(Vector3(x.y, top.y, z.y), normal, Vector2(x.y, 0.0), color, uv2)
	var d: int = builder.vertex(Vector3(x.x, top.x, z.y), normal, Vector2(x.x, 0.0), color, uv2)
	builder.quad(a, b, c, d, normal)


func _add_underside(
	builder: MeshBuilder,
	x: Vector2,
	top: Vector2,
	bottom: Vector2,
	z: Vector2,
	color: Color,
) -> void:
	var normal: Vector3 = Vector3((bottom.y - bottom.x) / (x.y - x.x), -1.0, 0.0).normalized()
	var left: Vector2 = Vector2(x.x, top.x - bottom.x)
	var right: Vector2 = Vector2(x.y, top.y - bottom.y)
	var a: int = builder.vertex(Vector3(x.x, bottom.x, z.x), normal, left, color)
	var b: int = builder.vertex(Vector3(x.y, bottom.y, z.x), normal, right, color)
	var c: int = builder.vertex(Vector3(x.y, bottom.y, z.y), normal, right, color)
	var d: int = builder.vertex(Vector3(x.x, bottom.x, z.y), normal, left, color)
	builder.quad(a, b, c, d, normal)


func _add_end(
	builder: MeshBuilder,
	normal: Vector3,
	low: Vector3,
	high: Vector3,
	color: Color,
) -> void:
	var tall: float = high.y - low.y
	var a: int = builder.vertex(low, normal, Vector2(0.0, tall), color)
	var b: int = builder.vertex(
		Vector3(low.x, low.y, high.z), normal, Vector2(thickness, tall), color,
	)
	var c: int = builder.vertex(high, normal, Vector2(thickness, 0.0), color, Vector2(1.0, tall))
	var d: int = builder.vertex(
		Vector3(low.x, high.y, low.z), normal, Vector2(0.0, 0.0), color, Vector2(1.0, tall),
	)
	builder.quad(a, b, c, d, normal)
