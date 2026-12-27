class_name SafeFileDisk
extends RefCounted
## The few things SafeFile asks of a disk. Each one can fail or be cut short on its own, so a test
## can hand SafeFile a disk that stops between any two of them.


func exists(path: String) -> bool:
	return FileAccess.file_exists(path)


## The file's bytes, or nothing when it cannot be read.
func read(path: String) -> PackedByteArray:
	var file: FileAccess = FileAccess.open(path, FileAccess.READ)
	if file == null:
		return PackedByteArray()
	return file.get_buffer(file.get_length())


## A full disk often shows only in the result of the store or the flush.
func write(path: String, bytes: PackedByteArray) -> Error:
	var file: FileAccess = FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	var is_stored: bool = file.store_buffer(bytes)
	file.flush()
	var error: Error = file.get_error()
	file.close()
	if error != OK:
		return error
	return OK if is_stored else ERR_FILE_CANT_WRITE


## Moves a file over another. On most systems that is one step. On Windows Godot deletes the other
## first, so a crash can leave neither name in use.
func replace(from_path: String, to_path: String) -> Error:
	return DirAccess.rename_absolute(from_path, to_path)


func remove(path: String) -> Error:
	return DirAccess.remove_absolute(path) if FileAccess.file_exists(path) else OK


func make_folder(path: String) -> Error:
	var error: Error = DirAccess.make_dir_recursive_absolute(path)
	return OK if error == ERR_ALREADY_EXISTS else error
