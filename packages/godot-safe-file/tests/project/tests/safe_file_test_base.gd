@abstract
class_name SafeFileTestBase
extends TestCase
## What the tests of SafeFile share: a folder of their own for each test, and short names.

const SCHEMA: String = "game.progress"
const FILE: String = "save.json"

static var _folder_count: int = 0

var folder: String = ""


func _init() -> void:
	_folder_count += 1
	folder = "user://test-%d-%d/deep" % [OS.get_process_id(), _folder_count]


func path(suffix: String = "") -> String:
	return folder.path_join(FILE) + suffix


func open(version: int = 1, disk: SafeFileDisk = SafeFileDisk.new()) -> SafeFile:
	return SafeFile.new(path(), SCHEMA, version, disk)


func bytes_of(text: String) -> PackedByteArray:
	return text.to_utf8_buffer()


## What read() finds, as "STATUS content".
func seen(version: int = 1) -> String:
	var result: SafeFileResult = open(version).read()
	var status: String = SafeFileResult.Status.find_key(result.status)
	return "%s %s" % [status, result.text()] if result.has_content() else status


func save(text: String, version: int = 1) -> void:
	check_equal(open(version).write_bytes(bytes_of(text)), OK, "saves %s" % text)


func put(suffix: String, bytes: PackedByteArray) -> void:
	var disk: SafeFileDisk = SafeFileDisk.new()
	disk.make_folder(folder)
	disk.write(path(suffix), bytes)


func raw(suffix: String = "") -> PackedByteArray:
	return SafeFileDisk.new().read(path(suffix))
