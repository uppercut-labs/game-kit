extends SceneTree
## Runs every test of every group and says on the last line whether all passed.


func _initialize() -> void:
	var counter: ErrorCounter = ErrorCounter.new()
	OS.add_logger(counter)
	var passed: int = 0
	var failed: int = 0
	for file: String in DirAccess.get_files_at("res://"):
		if not (file.begins_with("test_") and file.ends_with("_test.gd")):
			continue
		var script: GDScript = load("res://" + file)
		if script == null or not script.can_instantiate():
			print("FAILED %s does not load" % file)
			failed += 1
			continue
		for method: Dictionary in script.get_script_method_list():
			var name: String = method["name"]
			if not name.begins_with("test_"):
				continue
			var problems: PackedStringArray = await _run(script, name, counter)
			if problems.is_empty():
				passed += 1
				continue
			failed += 1
			print("FAILED %s %s" % [file, name])
			for problem: String in problems:
				print("  " + problem)
	OS.remove_logger(counter)
	if failed == 0 and passed > 0:
		print("ALL_TESTS_PASSED %d" % passed)
	else:
		print("TESTS_FAILED %d of %d" % [failed, failed + passed])
	quit(0 if failed == 0 and passed > 0 else 1)


func _run(script: GDScript, method: String, counter: ErrorCounter) -> PackedStringArray:
	var cases: TestCases = script.new()
	counter.messages.clear()
	await cases.call(method)
	var problems: PackedStringArray = cases.failures
	if counter.messages.size() != cases.expected_errors:
		problems.append(
			"Godot reported %d errors, expected %d: %s"
			% [counter.messages.size(), cases.expected_errors, counter.messages],
		)
	if cases.checks == 0:
		problems.append("it checked nothing")
	return problems


class ErrorCounter:
	extends Logger
	var messages: PackedStringArray = []

	func _log_error(
		_function: String,
		_file: String,
		_line: int,
		code: String,
		rationale: String,
		_editor_notify: bool,
		_error_type: int,
		_backtraces: Array[ScriptBacktrace],
	) -> void:
		messages.append(rationale if not rationale.is_empty() else code)
