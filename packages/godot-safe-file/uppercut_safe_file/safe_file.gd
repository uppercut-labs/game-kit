class_name SafeFile
extends RefCounted
## A save, settings or progress file that is written whole or not at all, with the save before it
## kept as a backup.
##
## A write goes to a temporary file, is read back, and only then takes the place of the save, which
## becomes the backup. Every file starts with a line that holds its schema, version, length and
## SHA-256, so a reader knows a whole file from a damaged one. A crash between any two steps leaves
## the old save or the new one for read() to find. That holds where Godot cannot replace a file in
## one step, too.
##
## Godot cannot make the system put a file on the disk at once. After a power cut the newest save may
## be damaged, and the backup is there for that.

const PENDING_SUFFIX: String = ".tmp"
const BACKUP_SUFFIX: String = ".bak"
const DAMAGED_SUFFIX: String = ".damaged"
const SEAL: String = "uppercut-safe-file 1 "
const LINE_FEED: int = 10
## The seal line is far shorter. A longer first line is not one.
const MAX_HEADER_BYTES: int = 1024
## JSON numbers are doubles. A whole number past this one comes back as another.
const MAX_JSON_INT: int = 9007199254740992

var _path: String
var _schema: String
var _version: int
var _disk: SafeFileDisk


## The seal line's values with their types checked, or nothing when one is not as it was written.
static func _header(line: PackedByteArray) -> Dictionary:
	var parser: JSON = JSON.new()
	if parser.parse(line.get_string_from_utf8()) != OK or not parser.data is Dictionary:
		return {}
	var read_values: Dictionary = parser.data
	var schema: Variant = read_values.get("schema")
	var version: Variant = read_values.get("version")
	var length: Variant = read_values.get("length")
	var sha256: Variant = read_values.get("sha256")
	if not (schema is String and version is float and length is float and sha256 is String):
		return {}
	var version_number: float = version
	var length_number: float = length
	return {
		"schema": schema,
		"version": int(version_number),
		"length": int(length_number),
		"sha256": sha256,
	}


static func _digest(schema: String, version: int, bytes: PackedByteArray) -> String:
	var context: HashingContext = HashingContext.new()
	context.start(HashingContext.HASH_SHA256)
	context.update(("%s\n%d\n" % [schema, version]).to_utf8_buffer())
	if not bytes.is_empty():
		context.update(bytes)
	return context.finish().hex_encode()


## Why a value would not come back from JSON as it went in, or an empty text.
static func _json_problem(value: Variant, place: String) -> String:
	match typeof(value):
		TYPE_NIL, TYPE_BOOL, TYPE_STRING, TYPE_STRING_NAME:
			return ""
		TYPE_INT:
			var number: int = value
			if number < -MAX_JSON_INT or number > MAX_JSON_INT:
				return "%s is past 2^53, so save it as text" % _place(place)
			return ""
		TYPE_FLOAT:
			var number: float = value
			return "" if is_finite(number) else "%s is %s" % [_place(place), number]
		TYPE_ARRAY:
			var items: Array = value
			for index: int in items.size():
				var problem: String = _json_problem(items[index], "%s[%d]" % [place, index])
				if not problem.is_empty():
					return problem
			return ""
		TYPE_DICTIONARY:
			var entries: Dictionary = value
			for key: Variant in entries:
				if not (key is String or key is StringName):
					return "%s has the key %s, which is not text" % [_place(place), key]
				var problem: String = _json_problem(entries[key], "%s/%s" % [place, key])
				if not problem.is_empty():
					return problem
			return ""
		_:
			return "%s is a %s" % [_place(place), type_string(typeof(value))]


## Godot writes a vertical tab, which is what a line break in text pasted from a word processor can
## be, as \v. JSON has no such escape, so Godot's own reader then refuses the whole text. Split at
## every escaped backslash first, so that a backslash followed by a v stays one.
static func _readable(json_text: String) -> String:
	var parts: PackedStringArray = json_text.split("\\\\")
	for index: int in parts.size():
		parts[index] = parts[index].replace("\\v", "\\u000b")
	return "\\\\".join(parts)


static func _place(place: String) -> String:
	return "the value" if place.is_empty() else place


## schema names what the file is, such as "my_game.progress". version is the newest version of its
## content that this build of the game can read, starting at 1.
func _init(
	path: String,
	schema: String,
	version: int,
	disk: SafeFileDisk = SafeFileDisk.new(),
) -> void:
	assert(version >= 1, "versions start at 1")
	_path = path
	_schema = schema
	_version = version
	_disk = disk


## Whether anything was saved here, readable or not.
func exists() -> bool:
	return read().status != SafeFileResult.Status.MISSING


## Finds the newest whole save. It changes nothing on disk.
func read() -> SafeFileResult:
	var current: SafeFileResult = _load(_path)
	if _is_answer(current):
		return current
	# Whole although it never got its name: the game ended between taking the old save away and
	# putting this one in its place.
	var pending: SafeFileResult = _load(_path + PENDING_SUFFIX)
	if _is_answer(pending):
		return pending
	var backup: SafeFileResult = _load(_path + BACKUP_SUFFIX)
	if backup.status == SafeFileResult.Status.OK:
		backup.status = SafeFileResult.Status.FROM_BACKUP
		return backup
	if current.has_content() or backup.status == SafeFileResult.Status.MISSING:
		return current
	return backup


## Saves bytes as the current version. Returns OK only when they are on disk under the save's name.
## After any error the last save is still there.
##
## A file from a newer version of the game is never overwritten: that is ERR_FILE_UNRECOGNIZED,
## until remove() was called. A damaged save is moved aside to a .damaged file, never made the
## backup.
func write_bytes(bytes: PackedByteArray) -> Error:
	if read().status == SafeFileResult.Status.NEWER:
		return ERR_FILE_UNRECOGNIZED
	var error: Error = _disk.make_folder(_path.get_base_dir())
	if error != OK:
		return error
	error = _finish_interrupted_write()
	if error != OK:
		return error
	var pending: String = _path + PENDING_SUFFIX
	var document: PackedByteArray = _seal(bytes)
	error = _disk.write(pending, document)
	if error == OK and _disk.read(pending) != document:
		error = ERR_FILE_CORRUPT
	if error != OK:
		_disk.remove(pending)
		return error
	return _put_in_place()


## Saves a Dictionary, Array or single value as JSON. A value that JSON would change without a word
## (a Vector2, a whole number past 2^53, NaN) is ERR_INVALID_DATA, and nothing is written.
func write_json(data: Variant) -> Error:
	var problem: String = _json_problem(data, "")
	if not problem.is_empty():
		push_error("SafeFile: %s cannot be saved as JSON: %s" % [_path, problem])
		return ERR_INVALID_DATA
	return write_bytes(_readable(JSON.stringify(data, "\t", false, true)).to_utf8_buffer())


## Deletes the save, its backup and what an interrupted write left.
func remove() -> Error:
	for suffix: String in [BACKUP_SUFFIX, PENDING_SUFFIX, DAMAGED_SUFFIX, ""]:
		var error: Error = _disk.remove(_path + suffix)
		if error != OK:
			return error
	return OK


## A crash may have left the newest save under the temporary name, which the next write would use.
func _finish_interrupted_write() -> Error:
	var pending: String = _path + PENDING_SUFFIX
	if _is_answer(_load(_path)) or not _is_answer(_load(pending)):
		return OK
	var error: Error = _set_aside_damaged()
	return error if error != OK else _disk.replace(pending, _path)


func _put_in_place() -> Error:
	var backup: String = _path + BACKUP_SUFFIX
	var is_rotated: bool = _belongs_in_backup(_load(_path))
	var error: Error = (
		_disk.replace(_path, backup) if is_rotated else _set_aside_damaged()
	)
	if error == OK:
		error = _disk.replace(_path + PENDING_SUFFIX, _path)
	if error == OK:
		return OK
	if is_rotated and not _disk.exists(_path) and _disk.replace(backup, _path) != OK:
		# Neither name could be given back. The new save is whole under the temporary one, where
		# read() finds it, so it has to stay.
		return error
	_disk.remove(_path + PENDING_SUFFIX)
	return error


func _belongs_in_backup(current: SafeFileResult) -> bool:
	if current.status == SafeFileResult.Status.UNSEALED:
		# A save without its seal line beside a whole backup is a damaged save.
		return _load(_path + BACKUP_SUFFIX).status != SafeFileResult.Status.OK
	return current.status == SafeFileResult.Status.OK


func _set_aside_damaged() -> Error:
	return _disk.replace(_path, _path + DAMAGED_SUFFIX) if _disk.exists(_path) else OK


func _is_answer(result: SafeFileResult) -> bool:
	return (
		result.status == SafeFileResult.Status.OK
		or result.status == SafeFileResult.Status.NEWER
	)


func _seal(bytes: PackedByteArray) -> PackedByteArray:
	var header: Dictionary = {
		"schema": _schema,
		"version": _version,
		"length": bytes.size(),
		"sha256": _digest(_schema, _version, bytes),
	}
	var document: PackedByteArray = (SEAL + JSON.stringify(header) + "\n").to_utf8_buffer()
	document.append_array(bytes)
	return document


func _load(path: String) -> SafeFileResult:
	if not _disk.exists(path):
		return SafeFileResult.new(SafeFileResult.Status.MISSING)
	var document: PackedByteArray = _disk.read(path)
	# Nothing but zeros is what a power cut can leave of a file whose size was already recorded.
	if document.count(0) == document.size():
		return SafeFileResult.new(SafeFileResult.Status.DAMAGED)
	if document.slice(0, SEAL.length()) != SEAL.to_utf8_buffer():
		return SafeFileResult.new(SafeFileResult.Status.UNSEALED, document)
	var header_end: int = document.slice(0, MAX_HEADER_BYTES).find(LINE_FEED)
	if header_end < SEAL.length():
		return SafeFileResult.new(SafeFileResult.Status.DAMAGED)
	var header: Dictionary = _header(document.slice(SEAL.length(), header_end))
	var written: int = header.get("version", 0)
	var bytes: PackedByteArray = document.slice(header_end + 1)
	if (
		header.is_empty()
		or header["schema"] != _schema
		or header["length"] != bytes.size()
		or header["sha256"] != _digest(_schema, written, bytes)
	):
		return SafeFileResult.new(SafeFileResult.Status.DAMAGED)
	if written > _version:
		return SafeFileResult.new(SafeFileResult.Status.NEWER, PackedByteArray(), written)
	return SafeFileResult.new(SafeFileResult.Status.OK, bytes, written)
