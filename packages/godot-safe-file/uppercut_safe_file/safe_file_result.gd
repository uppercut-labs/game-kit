class_name SafeFileResult
extends RefCounted
## What SafeFile found on disk. Look at status first: the content is only there for OK,
## FROM_BACKUP and UNSEALED.

enum Status {
	## The last save, whole.
	OK,
	## The last save is lost or damaged. This is the one before it, whole.
	FROM_BACKUP,
	## Nothing was ever saved here.
	MISSING,
	## There was a save, and neither it nor its backup is whole.
	DAMAGED,
	## A newer version of the game wrote it.
	NEWER,
	## A file from before the game used SafeFile. Its content is all there is to go by.
	UNSEALED,
}

var status: Status = Status.MISSING
## The version the content was written with, for bringing old content up to date. 0 for UNSEALED.
var version: int = 0
var bytes: PackedByteArray = PackedByteArray()


func _init(found: Status, content: PackedByteArray = PackedByteArray(), written: int = 0) -> void:
	status = found
	bytes = content
	version = written


func has_content() -> bool:
	return status == Status.OK or status == Status.FROM_BACKUP or status == Status.UNSEALED


func text() -> String:
	return bytes.get_string_from_utf8()


## The value write_json() was given, or null when the content is not JSON. Numbers come back as
## floats, which is how Godot reads JSON.
func json() -> Variant:
	var parser: JSON = JSON.new()
	# An instance reports a failure quietly, unlike JSON.parse_string().
	return parser.data if has_content() and parser.parse(text()) == OK else null
