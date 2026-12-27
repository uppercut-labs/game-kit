extends SceneTree
## The part of godot-check that runs inside the engine: loads every script and every resource of a
## project and writes what it learned to a file. It starts from outside the project, so nothing has
## to be added to it.
##
## The answer is a file and not printed text, because autoloads print too. The file is written last,
## so a run that was cut short leaves none.

# The project's own warning levels apply to this file as well, and some projects forbid this one.
@warning_ignore_start("return_value_discarded")

const REPORT_VARIABLE: String = "GODOT_CHECK_REPORT"
const REQUEST_VARIABLE: String = "GODOT_CHECK_REQUEST"
## Lines of their own around the part whose errors are in the report. What is printed outside them comes from the project
## as it starts, and nothing after the last one counts: the engine complains there about what the check still holds.
const LOADING_LINE: String = "GODOT_CHECK_LOADING"
const LOADED_LINE: String = "GODOT_CHECK_LOADED"
const END_LINE: String = "GODOT_CHECK_END"
const WARNING_PREFIX: String = "debug/gdscript/warnings/"
const LEVEL_WARN: int = 1
const LEVEL_ERROR: int = 2
const RESOURCE_EXTENSIONS: PackedStringArray = ["tscn", "tres", "scn", "res"]
const ADDONS: String = "res://addons"
const REFERENCE_SEPARATOR: String = "::"

var _recorder: ErrorRecorder = ErrorRecorder.new()
var _skipped: PackedStringArray = []
var _scripts: Array[Dictionary] = []
var _resources: Array[Dictionary] = []


func _initialize() -> void:
	var request: Dictionary = _read_request()
	var skipped: Array = request.get("skipped", [])
	for directory: String in skipped:
		_skipped.append(directory)
	var promoted: Array = request.get("promoted", [])
	var is_everything: bool = request.get("promote_all", false)
	_promote(promoted, is_everything)
	print("\n", LOADING_LINE)
	OS.add_logger(_recorder)
	_visit("res://")
	OS.remove_logger(_recorder)
	print("\n", LOADED_LINE)
	var file: FileAccess = FileAccess.open(OS.get_environment(REPORT_VARIABLE), FileAccess.WRITE)
	if file == null:
		printerr("cannot write the report: ", error_string(FileAccess.get_open_error()))
		quit(1)
		return
	file.store_string(JSON.stringify({"scripts": _scripts, "resources": _resources}))
	file.close()
	quit(0)


func _finalize() -> void:
	print("\n", END_LINE)


func _read_request() -> Dictionary:
	var request: Dictionary = JSON.parse_string(OS.get_environment(REQUEST_VARIABLE))
	return request


## Turns warnings into errors for this run only. The compiler reads the levels when the settings
## say that they changed, which they otherwise do too late.
func _promote(names: Array, is_everything: bool) -> void:
	ProjectSettings.set_setting(WARNING_PREFIX + "enable", true)
	if not _skipped.has("addons"):
		_include_addons()
	for warning: String in names:
		ProjectSettings.set_setting(WARNING_PREFIX + warning, LEVEL_ERROR)
	if is_everything:
		for property: Dictionary in ProjectSettings.get_property_list():
			var setting: String = property["name"]
			if not setting.begins_with(WARNING_PREFIX):
				continue
			var level: Variant = ProjectSettings.get_setting(setting)
			if level is int and level == LEVEL_WARN:
				ProjectSettings.set_setting(setting, LEVEL_ERROR)
	ProjectSettings.settings_changed.emit()


## Godot gives no warnings for addons unless the project asks for them, and here the caller did.
func _include_addons() -> void:
	var excluding: String = WARNING_PREFIX + "exclude_addons"
	if ProjectSettings.has_setting(excluding):  # Before Godot had rules for each folder.
		ProjectSettings.set_setting(excluding, false)
	var rules: Variant = ProjectSettings.get_setting(WARNING_PREFIX + "directory_rules", {})
	if rules is Dictionary:
		var kept: Dictionary = rules
		kept = kept.duplicate()
		var _was_there: bool = kept.erase(ADDONS)
		ProjectSettings.set_setting(WARNING_PREFIX + "directory_rules", kept)


func _visit(directory: String) -> void:
	if FileAccess.file_exists(directory.path_join(".gdignore")):
		return
	for child: String in DirAccess.get_directories_at(directory):
		var path: String = directory.path_join(child)
		if not child.begins_with(".") and not _skipped.has(path.trim_prefix("res://")):
			_visit(path)
	for file: String in DirAccess.get_files_at(directory):
		var path: String = directory.path_join(file)
		var extension: String = file.get_extension()
		if extension == "gd":
			_check_script(path)
		elif RESOURCE_EXTENSIONS.has(extension):
			_check_resource(path)


func _check_script(path: String) -> void:
	_recorder.take()
	var script: GDScript = ResourceLoader.load(
		path,
		"GDScript",
		ResourceLoader.CACHE_MODE_IGNORE,
	) as GDScript
	var is_loaded: bool = script != null and (script.can_instantiate() or script.is_abstract())
	_scripts.append({"path": path, "loaded": is_loaded, "errors": _recorder.take()})


func _check_resource(path: String) -> void:
	_recorder.take()
	var references: Array[Dictionary] = []
	for dependency: String in ResourceLoader.get_dependencies(path):
		references.append(_reference(dependency))
	var resource: Resource = ResourceLoader.load(path)
	_resources.append({
		"path": path,
		"loaded": resource != null,
		"errors": _recorder.take(),
		"references": references,
	})


## A dependency is its path, or "uid::type::path" when the file names it by UID as well.
func _reference(dependency: String) -> Dictionary:
	var parts: PackedStringArray = dependency.split(REFERENCE_SEPARATOR)
	var uid: String = parts[0] if parts[0].begins_with("uid://") else ""
	var path: String = parts[parts.size() - 1]
	return {
		"uid": uid,
		"path": path if path.begins_with("res://") else "",
		"uid_known": not uid.is_empty() and _is_uid_known(uid),
		"path_exists": path.begins_with("res://") and FileAccess.file_exists(path),
	}


func _is_uid_known(uid: String) -> bool:
	var id: int = ResourceUID.text_to_id(uid)
	return ResourceUID.has_id(id) and FileAccess.file_exists(ResourceUID.get_id_path(id))


## Keeps the errors that loading only prints.
class ErrorRecorder:
	extends Logger

	var _errors: Array[Dictionary] = []
	var _mutex: Mutex = Mutex.new()


	## The errors since the last call.
	func take() -> Array[Dictionary]:
		_mutex.lock()
		var taken: Array[Dictionary] = _errors
		_errors = []
		_mutex.unlock()
		return taken


	func _log_error(
		_function: String,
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
		_errors.append({"file": file, "line": line, "text": text})
		_mutex.unlock()
