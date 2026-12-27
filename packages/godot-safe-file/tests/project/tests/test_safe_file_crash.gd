extends SafeFileTestBase
## The write, stopped at every step. Each test counts the disk operations that a save takes, then
## repeats it once for each of them and lets the disk die there. What a fresh SafeFile then finds
## has to be the save before or the save after, whole.

## More than a save takes, so a wrong count cannot loop for long.
const MOST_OPERATIONS: int = 60


func test_a_crash_at_any_step_leaves_the_old_save_or_the_new_one() -> void:
	_crash_everywhere(DyingDisk.new)


func test_a_crash_at_any_step_on_a_disk_that_cannot_replace_in_one_step() -> void:
	_crash_everywhere(WindowsDisk.new)


func test_an_error_at_any_step_keeps_the_old_save_and_the_next_write_works() -> void:
	for disk_type: Callable in [DyingDisk.new, WindowsDisk.new]:
		var steps: int = _steps_of_a_save(disk_type)
		var refused: int = 0
		for step: int in steps:
			_two_saves()
			var disk: DyingDisk = disk_type.call()
			disk.fails_once_at = step
			var error: Error = open(1, disk).write_bytes(bytes_of("three"))
			refused += 1 if error != OK else 0
			var is_kept: bool = seen() == "OK three" or (error != OK and seen() == "OK two")
			check(is_kept, "step %d (%s): %s" % [step, error_string(error), seen()])
			save("four")
			check_equal(seen(), "OK four", "step %d: the next save" % step)
		check(refused >= 3, "several of the steps make the save fail: %d" % refused)


func test_a_torn_first_save_is_still_a_fresh_start() -> void:
	var disk: DyingDisk = DyingDisk.new()
	disk.tears_writes = true
	disk.dies_at = _write_step()
	check(open(1, disk).write_bytes(bytes_of("first")) != OK, "the write failed")
	check(not raw(".tmp").is_empty(), "half of it is there")
	check_equal(seen(), "MISSING", "nothing was ever saved")
	save("first")
	check_equal(seen(), "OK first", "and it works from there")


func test_a_disk_that_lies_about_a_write_is_caught() -> void:
	save("one")
	var disk: DyingDisk = DyingDisk.new()
	disk.is_lying = true
	check_equal(open(1, disk).write_bytes(bytes_of("two")), ERR_FILE_CORRUPT, "read back")
	check_equal(seen(), "OK one", "the save is left alone")
	check(not FileAccess.file_exists(path(".tmp")), "and nothing is left over")


func _crash_everywhere(disk_type: Callable) -> void:
	var steps: int = _steps_of_a_save(disk_type)
	check(steps > 5 and steps < MOST_OPERATIONS, "a save takes %d steps" % steps)
	var landed: Dictionary[String, bool] = {}
	for step: int in steps + 1:
		_two_saves()
		_save_and_die(disk_type, step)
		var found: String = seen()
		landed[found] = true
		check(["OK two", "OK three"].has(found), "step %d: %s" % [step, found])
		save("four")
		check_equal(seen(), "OK four", "step %d: the next save" % step)
		# The start after the crash saves as well, and dies at any step of that.
		for second: int in steps + 1:
			_two_saves()
			_save_and_die(disk_type, step)
			_save_and_die(disk_type, second)
			found = seen()
			var place: String = "step %d, then %d: %s" % [step, second, found]
			check(["OK two", "OK three"].has(found), place)
	check(landed.has("OK two") and landed.has("OK three"), "both sides of the write were met")


func _two_saves() -> void:
	open().remove()
	save("one")
	save("two")


func _save_and_die(disk_type: Callable, step: int) -> void:
	var disk: DyingDisk = disk_type.call()
	disk.dies_at = step
	disk.tears_writes = true
	open(1, disk).write_bytes(bytes_of("three"))


func _steps_of_a_save(disk_type: Callable) -> int:
	_two_saves()
	var disk: DyingDisk = disk_type.call()
	check_equal(open(1, disk).write_bytes(bytes_of("three")), OK, "a save with no crash")
	return disk.operations


## Which operation of a first save is the write.
func _write_step() -> int:
	var counting: DyingDisk = DyingDisk.new()
	open(1, counting).write_bytes(bytes_of("first"))
	open().remove()
	return counting.write_operation


## A disk that stops partway. After that every operation fails and changes nothing, which is how a
## dead process looks from the outside.
class DyingDisk:
	extends SafeFileDisk

	var operations: int = 0
	var write_operation: int = -1
	var dies_at: int = -1
	## The one operation that fails, on a disk that works before and after it.
	var fails_once_at: int = -1
	## Whether a write that is cut off leaves half its bytes.
	var tears_writes: bool = false
	## Whether writes lose their last byte and report success.
	var is_lying: bool = false


	func exists(path: String) -> bool:
		return false if _stops() else super.exists(path)


	func read(path: String) -> PackedByteArray:
		return PackedByteArray() if _stops() else super.read(path)


	func write(path: String, bytes: PackedByteArray) -> Error:
		write_operation = operations
		if _is_dead():
			return FAILED
		if _stops():
			if tears_writes:
				super.write(path, bytes.slice(0, bytes.size() >> 1))
			return FAILED
		return super.write(path, bytes.slice(0, -1) if is_lying else bytes)


	func replace(from_path: String, to_path: String) -> Error:
		return FAILED if _stops() else super.replace(from_path, to_path)


	func remove(path: String) -> Error:
		return FAILED if _stops() else super.remove(path)


	func make_folder(path: String) -> Error:
		return FAILED if _stops() else super.make_folder(path)


	func _is_dead() -> bool:
		return dies_at >= 0 and operations > dies_at


	func _stops() -> bool:
		operations += 1
		return (dies_at >= 0 and operations > dies_at) or operations - 1 == fails_once_at


## Replaces a file the way Godot does on Windows: it deletes the old one, then moves the new one.
class WindowsDisk:
	extends DyingDisk


	func replace(from_path: String, to_path: String) -> Error:
		if exists(to_path) and remove(to_path) != OK:
			return FAILED
		return super.replace(from_path, to_path)
