class_name MeshDetail
extends RefCounted
## How finely a MeshKit cuts its round shapes, so one scene can be built for several looks.
## The defaults are blocky.

## Factor for the segments a call asks for.
var segment_scale: float = 1.0
## Rings added to every sphere.
var extra_sphere_rings: int = 0
var torus_rings: int = 16
var torus_ring_segments: int = 4
var arch_steps: int = 12
var island_column_step: float = 1.4
var island_min_columns: int = 3


func segments(asked: int) -> int:
	return ceili(float(asked) * segment_scale)
