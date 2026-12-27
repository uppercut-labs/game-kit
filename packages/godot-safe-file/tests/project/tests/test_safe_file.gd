extends SafeFileTestBase
## Reading and writing on a disk that works, and every kind of file read() can meet.


func test_a_first_save_comes_back() -> void:
	check_equal(seen(), "MISSING", "before")
	check(not open().exists(), "nothing there")
	save("one")
	check_equal(seen(), "OK one", "after")
	check(open().exists(), "there now")
	check(not FileAccess.file_exists(path(".tmp")), "no temporary file is left")
	check(not FileAccess.file_exists(path(".bak")), "nothing to back up yet")


func test_an_empty_save_is_a_save() -> void:
	save("")
	check_equal(seen(), "OK ", "empty")


func test_the_save_before_is_the_backup() -> void:
	save("one")
	save("two")
	save("three")
	check_equal(seen(), "OK three", "the last")
	put("", bytes_of("uppercut-safe-file 1 {}\nx"))
	check_equal(seen(), "FROM_BACKUP two", "the one before")


func test_any_damage_is_noticed() -> void:
	save("one")
	save("two and some more")
	var whole: PackedByteArray = raw()
	for length: int in whole.size():
		put("", whole.slice(0, length))
		# Cut off inside its first word a file no longer says what it is. The backup still counts.
		check_equal(seen(), "FROM_BACKUP one", "cut to %d bytes" % length)
	for index: int in whole.size():
		var changed: PackedByteArray = whole.duplicate()
		changed[index] = changed[index] ^ 1
		put("", changed)
		check_equal(seen(), "FROM_BACKUP one", "byte %d changed" % index)
	put("", whole)
	check_equal(seen(), "OK two and some more", "whole again")


func test_a_damaged_save_never_replaces_the_backup() -> void:
	save("one")
	save("two")
	put("", bytes_of("uppercut-safe-file 1 damaged"))
	save("three")
	check_equal(seen(), "OK three", "saved")
	check_equal(raw(".damaged"), bytes_of("uppercut-safe-file 1 damaged"), "kept aside")
	put("", PackedByteArray())
	check_equal(seen(), "FROM_BACKUP one", "the last whole save before the damage")


func test_nothing_whole_left_is_not_the_same_as_nothing_saved() -> void:
	save("one")
	save("two")
	put("", PackedByteArray([0, 0, 0]))
	put(".bak", PackedByteArray())
	check_equal(seen(), "DAMAGED", "zeros, and an empty file")
	check(open().exists(), "a damaged save is still a save")


func test_a_newer_save_is_neither_read_nor_overwritten() -> void:
	save("from the next version", 2)
	var before: PackedByteArray = raw()
	check_equal(seen(1), "NEWER", "status")
	check_equal(open(1).read().version, 2, "its version")
	check_equal(open(1).write_bytes(bytes_of("old")), ERR_FILE_UNRECOGNIZED, "refused")
	check_equal(raw(), before, "untouched")
	check_equal(open(1).remove(), OK, "asked to start over")
	save("old")
	check_equal(seen(), "OK old", "after that")


func test_an_older_save_says_which_version_it_is() -> void:
	save("old", 1)
	var result: SafeFileResult = open(3).read()
	check_equal(result.status, SafeFileResult.Status.OK, "read")
	check_equal(result.version, 1, "written with")
	save("new", 3)
	check_equal(open(3).read().version, 3, "saved as the current version")


func test_the_file_of_another_schema_is_not_ours() -> void:
	save("one")
	var other: SafeFile = SafeFile.new(path(), "game.settings", 1)
	check_equal(other.read().status, SafeFileResult.Status.DAMAGED, "another schema")


func test_a_save_from_before_is_handed_over_and_then_backed_up() -> void:
	put("", bytes_of("{\"round\": 7}"))
	var result: SafeFileResult = open().read()
	check_equal(result.status, SafeFileResult.Status.UNSEALED, "status")
	check_equal(result.json(), {"round": 7.0}, "content")
	save("eight")
	check_equal(seen(), "OK eight", "saved the new way")
	put("", PackedByteArray())
	check_equal(seen(), "UNSEALED {\"round\": 7}", "the old file is the backup")


func test_remove_leaves_nothing() -> void:
	save("one")
	save("two")
	put(".tmp", bytes_of("half"))
	put(".damaged", bytes_of("bad"))
	check_equal(open().remove(), OK, "removed")
	check_equal(DirAccess.get_files_at(folder), PackedStringArray(), "the folder is empty")
	check_equal(open().remove(), OK, "removing nothing is fine")


func test_a_folder_that_cannot_be_made_is_an_error() -> void:
	var disk: SafeFileDisk = SafeFileDisk.new()
	disk.make_folder(folder.get_base_dir())
	disk.write(folder, bytes_of("a file where the folder should be"))
	check(open().write_bytes(bytes_of("one")) != OK, "not saved")


func test_json_comes_back_as_it_went_in() -> void:
	var data: Dictionary = {
		"name": "Ünïcode \"quoted\"\n",
		"third": 1.0 / 3.0,
		"round": 7,
		"flags": [true, false, null],
		&"named": {"deep": [1.5]},
		"largest": 9007199254740992,
	}
	check_equal(open().write_json(data), OK, "saved")
	var expected: Dictionary = data.duplicate()
	expected["round"] = 7.0
	expected["largest"] = 9007199254740992.0
	expected.erase(&"named")
	expected["named"] = {"deep": [1.5]}
	check_equal(open().read().json(), expected, "the same, with whole numbers as floats")


func test_every_character_comes_back() -> void:
	var letters: PackedStringArray = []
	for code: int in range(1, 0x100):
		letters.append(String.chr(code))
	# A vertical tab, and next to it a backslash and a v that are just that.
	var data: Dictionary = {
		"all": "".join(letters),
		"tab": "one\vtwo\\v\\\v\\\\v\\",
		"\v as a key": ["\v", "\\v"],
	}
	check_equal(open().write_json(data), OK, "saved")
	check_equal(open().read().json(), data, "the same text")


func test_what_json_would_change_is_refused() -> void:
	save("kept")
	var refused: Dictionary[String, Variant] = {
		"a Vector2": {"at": Vector2(1.0, 2.0)},
		"a large number": {"rng": [9007199254740993]},
		"infinity": {"best": INF},
		"a number as key": {"scores": {3: "x"}},
		"an object": RefCounted.new(),
	}
	for label: String in refused:
		expect_error("cannot be saved as JSON")
		check_equal(open().write_json(refused[label]), ERR_INVALID_DATA, label)
	check_equal(seen(), "OK kept", "nothing was written")


func test_content_that_is_no_json_reads_as_null() -> void:
	save("not json")
	check_equal(open().read().json(), null, "no value")


func test_a_config_file_can_be_the_content() -> void:
	var config: ConfigFile = ConfigFile.new()
	config.set_value("unlocks", "third fighter", true)
	config.set_value("window", "position", Vector2i(3, 4))
	save(config.encode_to_text())
	var again: ConfigFile = ConfigFile.new()
	check_equal(again.parse(open().read().text()), OK, "parsed")
	var position: Vector2i = again.get_value("window", "position", Vector2i.ZERO)
	check_equal(position, Vector2i(3, 4), "with Godot's own types")
