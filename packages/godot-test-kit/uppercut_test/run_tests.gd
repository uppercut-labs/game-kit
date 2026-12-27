extends SceneTree
## Runs every test in the project: the test_ methods of each test_*.gd and *_test.gd outside
## addons and folders with a .gdignore.
##
## run_tests.py beside this file starts it and judges the result. On its own, a pass is exit
## code 0 and a line that starts with TESTS_PASSED. The exit code alone proves nothing, since
## Godot also exits with 0 when a test quits the tree or this script is cut short.
##
## Arguments after --:
##   --only=TEXT        run the tests whose "file.gd test_name" contains TEXT
##   --full             set TestCase.full
##   --time-limit=SEC   how long one test may wait on something (default 60, 0 for no limit)

const STARTED_MARKER: String = "TESTS_STARTED"
const PASSED_MARKER: String = "TESTS_PASSED"
const FAILED_MARKER: String = "TESTS_FAILED"
const ONLY_ARGUMENT: String = "--only="
const FULL_ARGUMENT: String = "--full"
const LIMIT_ARGUMENT: String = "--time-limit="
const SKIPPED_DIRECTORIES: PackedStringArray = ["addons"]
const TEST_PREFIX: String = "test_"
const TEST_SUFFIX: String = "_test.gd"
const DEFAULT_LIMIT_SECONDS: float = 60.0
const MILLISECONDS: float = 1000.0

var _recorder: ErrorRecorder = ErrorRecorder.new()
var _failures: PackedStringArray = []
var _test_count: int = 0
var _check_count: int = 0
var _only: String = ""
var _is_full: bool = false
var _limit_seconds: float = DEFAULT_LIMIT_SECONDS


func _initialize() -> void:
	var base: Script = TestCase
	if not base.can_instantiate():
		# Godot goes on with a script whose parts did not compile, and every test would fail.
		printerr("test_case.gd does not load, so no test can run")
		quit(1)
		return
	OS.add_logger(_recorder)
	# Without a window the engine sleeps this long every frame, which only makes tests slow.
	OS.low_processor_usage_mode_sleep_usec = 0
	print(STARTED_MARKER)
	_run_all.call_deferred()


func _run_all() -> void:
	if _read_arguments():
		var paths: PackedStringArray = _find_tests("res://")
		paths.sort()
		for path: String in paths:
			await _run_script(path)
		unload_current_scene()
		await process_frame
		_add_failures("after the last test", _recorder.take())
		if _test_count == 0:
			_failures.append("no tests ran")
	_finish()


## An argument that means nothing here fails the run, so a typing mistake never runs less than
## was asked for.
func _read_arguments() -> bool:
	for argument: String in OS.get_cmdline_user_args():
		if argument.begins_with(ONLY_ARGUMENT):
			_only = argument.trim_prefix(ONLY_ARGUMENT)
		elif argument == FULL_ARGUMENT:
			_is_full = true
		elif argument.begins_with(LIMIT_ARGUMENT) and _limit_of(argument).is_valid_float():
			_limit_seconds = _limit_of(argument).to_float()
		else:
			_failures.append("unknown argument %s" % argument)
	return _failures.is_empty()


func _limit_of(argument: String) -> String:
	return argument.trim_prefix(LIMIT_ARGUMENT)


func _run_script(path: String) -> void:
	var file: String = path.trim_prefix("res://")
	var script: GDScript = ResourceLoader.load(path, "GDScript") as GDScript
	_add_failures("%s, while it was loaded" % file, _recorder.take())
	if script == null or not (script.can_instantiate() or script.is_abstract()):
		_failures.append("%s: does not load" % file)
		return
	if not _is_test_case(script):
		_failures.append("%s: does not extend TestCase" % file)
		return
	if script.is_abstract():
		return
	var methods: PackedStringArray = _test_methods(script)
	if methods.is_empty():
		_failures.append("%s: has no method that starts with %s" % [file, TEST_PREFIX])
	for method: String in methods:
		if _only.is_empty() or ("%s %s" % [file, method]).contains(_only):
			await _run_test(file, script, method)


func _run_test(file: String, script: GDScript, method: String) -> void:
	_test_count += 1
	# Every test starts at the same point of a frame, wherever the one before it ended. A test
	# that counts physics frames otherwise passes or fails with its neighbour.
	await process_frame
	var instance: RefCounted = script.new()
	var test_case: TestCase = instance as TestCase
	test_case.tree = self
	test_case.full = _is_full
	var progress: Progress = Progress.new()
	var started: int = Time.get_ticks_msec()
	# Not awaited here: a test that waits for something that never comes must not stop the run.
	_call_test(test_case, method, progress)
	while not progress.is_finished:
		var waited: float = (Time.get_ticks_msec() - started) / MILLISECONDS
		if _limit_seconds > 0.0 and waited > _limit_seconds:
			test_case.check(false, "still waiting after %s s" % _limit_seconds)
			break
		await process_frame
	var problems: PackedStringArray = test_case.conclude(_recorder.take())
	_check_count += test_case.get_check_count()
	var verdict: String = "ok  " if problems.is_empty() else "FAIL"
	var milliseconds: int = Time.get_ticks_msec() - started
	print("  %s %s %s (%d ms)" % [verdict, file, method, milliseconds])
	_add_failures("%s %s" % [file, method], problems)


func _call_test(test_case: TestCase, method: String, progress: Progress) -> void:
	await test_case.call(method)
	progress.is_finished = true


## The same problem again and again, as from a loop, is one failure.
func _add_failures(place: String, problems: PackedStringArray) -> void:
	var counts: Dictionary[String, int] = {}
	for problem: String in problems:
		counts[problem] = counts.get(problem, 0) + 1
	for problem: String in counts:
		var times: String = " (%d times)" % counts[problem] if counts[problem] > 1 else ""
		_failures.append("%s: %s%s" % [place, problem, times])


func _finish() -> void:
	for failure: String in _failures:
		printerr("Test failed: ", failure)
	var counts: String = "tests=%d checks=%d" % [_test_count, _check_count]
	if _failures.is_empty():
		print(PASSED_MARKER, " ", counts)
	else:
		print(FAILED_MARKER, " ", counts, " failures=", _failures.size())
	OS.remove_logger(_recorder)
	quit(0 if _failures.is_empty() else 1)


func _is_test_case(script: Script) -> bool:
	var base: Script = script.get_base_script()
	while base != null:
		if base == TestCase:
			return true
		base = base.get_base_script()
	return false


## The names once each, also when a test overrides one of its base.
func _test_methods(script: Script) -> PackedStringArray:
	var names: PackedStringArray = []
	for method: Dictionary in script.get_script_method_list():
		var method_name: String = method["name"]
		if method_name.begins_with(TEST_PREFIX) and not names.has(method_name):
			names.append(method_name)
	return names


func _find_tests(directory: String) -> PackedStringArray:
	var paths: PackedStringArray = []
	if FileAccess.file_exists(directory.path_join(".gdignore")):
		return paths
	for child: String in DirAccess.get_directories_at(directory):
		if not child.begins_with(".") and not SKIPPED_DIRECTORIES.has(child):
			paths.append_array(_find_tests(directory.path_join(child)))
	for file: String in DirAccess.get_files_at(directory):
		var is_named_first: bool = file.begins_with(TEST_PREFIX) and file.get_extension() == "gd"
		if is_named_first or file.ends_with(TEST_SUFFIX):
			paths.append(directory.path_join(file))
	return paths


## Whether a test has come to its end.
class Progress:
	extends RefCounted

	var is_finished: bool = false


## Keeps the errors that GDScript only prints while the test carries on.
class ErrorRecorder:
	extends Logger

	var _errors: PackedStringArray = []
	var _mutex: Mutex = Mutex.new()


	## The errors since the last call.
	func take() -> PackedStringArray:
		_mutex.lock()
		var taken: PackedStringArray = _errors
		_errors = []
		_mutex.unlock()
		return taken


	func _log_error(
		function: String,
		file: String,
		line: int,
		code: String,
		rationale: String,
		_editor_notify: bool,
		error_type: int,
		_script_backtraces: Array[ScriptBacktrace],
	) -> void:
		if error_type == ERROR_TYPE_WARNING:
			return
		var text: String = rationale if not rationale.is_empty() else code
		_mutex.lock()
		_errors.append("%s:%d %s: %s" % [file, line, function, text])
		_mutex.unlock()
