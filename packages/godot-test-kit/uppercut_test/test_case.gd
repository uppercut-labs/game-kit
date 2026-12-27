class_name TestCase
extends RefCounted
## Base for test scripts. run_tests.gd makes a new one for each method whose name starts with
## test_, and calls it. Tests may await.

## The running tree, for tests that need real nodes and frames.
var tree: SceneTree = null
## True when the run was started with --full, for tests that can also run much longer.
var full: bool = false

var _failures: PackedStringArray = []
var _expected_errors: PackedStringArray = []
var _check_count: int = 0


static func _index_containing(errors: PackedStringArray, text: String) -> int:
	for index: int in errors.size():
		if errors[index].contains(text):
			return index
	return -1


static func _can_compare(first: Variant, second: Variant) -> bool:
	var types: PackedInt32Array = [typeof(first), typeof(second)]
	if types[0] == types[1] or types.has(TYPE_NIL):
		return true
	var numbers: PackedInt32Array = [TYPE_INT, TYPE_FLOAT]
	var texts: PackedInt32Array = [TYPE_STRING, TYPE_STRING_NAME]
	return (
		(numbers.has(types[0]) and numbers.has(types[1]))
		or (texts.has(types[0]) and texts.has(types[1]))
	)


static func _quoted(value: Variant) -> String:
	return "\"%s\"" % value if value is String or value is StringName else str(value)


func check(condition: bool, message: String) -> void:
	_check_count += 1
	if not condition:
		_failures.append(message)


## Passes when both hold the same value. An int equals a float of the same size, and a String a
## StringName with the same text. Other values of different types are different, not an error.
func check_equal(actual: Variant, expected: Variant, label: String) -> void:
	# Comparing, say, a String with an int is a script error in GDScript, not a false.
	var is_equal: bool = actual == expected if _can_compare(actual, expected) else false
	check(is_equal, "%s: expected %s, got %s" % [label, _quoted(expected), _quoted(actual)])


func check_near(actual: float, expected: float, tolerance: float, label: String) -> void:
	var message: String = "%s: expected %s +- %s, got %s" % [label, expected, tolerance, actual]
	check(absf(actual - expected) <= tolerance, message)


## Says that this test causes an error whose message contains text, for instance through
## push_error(). One call covers one error. The test fails when that error does not come.
func expect_error(text: String) -> void:
	_expected_errors.append(text)


## What went wrong in this test, given the errors the engine reported while it ran.
func conclude(errors: PackedStringArray) -> PackedStringArray:
	var problems: PackedStringArray = _failures.duplicate()
	var unexpected: PackedStringArray = errors.duplicate()
	for text: String in _expected_errors:
		_check_count += 1
		var index: int = _index_containing(unexpected, text)
		if index < 0:
			problems.append("expected an error with \"%s\", and none came" % text)
		else:
			unexpected.remove_at(index)
	problems.append_array(unexpected)
	if _check_count == 0 and problems.is_empty():
		problems.append("checked nothing")
	return problems


func get_check_count() -> int:
	return _check_count
