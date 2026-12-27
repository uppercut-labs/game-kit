class_name TestCases
extends RefCounted
## A group of tests: every method whose name starts with test_. A test fails when a check
## does, when it checks nothing, and when Godot reports an error it did not expect.

var failures: PackedStringArray = []
var checks: int = 0
var expected_errors: int = 0


func check(condition: bool, what: String) -> void:
	checks += 1
	if not condition:
		failures.append(what)


func check_equal(actual: Variant, expected: Variant, what: String) -> void:
	var same: bool = typeof(actual) == typeof(expected) and actual == expected
	check(same, "%s: got %s, expected %s" % [what, actual, expected])


func check_near(actual: float, expected: float, tolerance: float, what: String) -> void:
	check(
		absf(actual - expected) <= tolerance,
		"%s: got %f, expected %f" % [what, actual, expected],
	)


## A stored normal is off by up to about 0.0001, because Godot packs it into 4 bytes.
func check_close(actual: Vector3, expected: Vector3, what: String) -> void:
	check(
		actual.distance_to(expected) < 1e-3,
		"%s: got %s, expected %s" % [what, actual, expected],
	)


## The code that follows is meant to report this many errors.
func expect_errors(count: int) -> void:
	expected_errors += count
