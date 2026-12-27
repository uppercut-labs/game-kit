extends TestCases

const VERBS: Array[StringName] = [&"left", &"punch", &"kick", &"start"]
const PATH: String = "user://controls.cfg"


func test_a_new_key_works_and_the_old_one_does_not() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"punch", KEY_U)
	check_equal(_slot_for_key(controls, KEY_U, &"punch"), 1, "the new key")
	check_equal(_slot_for_key(controls, KEY_J, &"punch"), 0, "the old key")
	check_equal(controls.buttons(1, &"punch"), [JOY_BUTTON_X] as Array[int], "the pad is as it was")


func test_a_key_another_action_uses_is_swapped_also_between_players() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"punch", KEY_K)
	check_equal(controls.describe_keys(1, &"punch"), "K", "punch")
	check_equal(controls.describe_keys(1, &"kick"), "J", "kick took the old key")
	controls.bind_key(1, &"kick", KEY_KP_4)
	check_equal(controls.describe_keys(2, &"punch"), "J", "player 2 took it")
	check_equal(_slot_for_key(controls, KEY_KP_4, &"kick"), 1, "player 1 has the numpad key")


func test_an_action_with_two_keys_only_loses_the_one_that_is_taken() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"kick", KEY_ESCAPE)
	check_equal(controls.describe_keys(1, &"start"), "Enter", "start keeps its other key")
	check_equal(controls.describe_keys(1, &"kick"), "Esc", "kick")
	controls.bind_key(1, &"kick", KEY_ENTER)
	check_equal(controls.describe_keys(1, &"start"), "Esc", "and gets one back when it has none")


func test_left_and_right_shift_are_two_keys() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"punch", KEY_SHIFT, KEY_LOCATION_LEFT)
	controls.bind_key(2, &"punch", KEY_SHIFT, KEY_LOCATION_RIGHT)
	check_equal(controls.describe_keys(1, &"punch"), "L Shift", "player 1")
	check_equal(controls.describe_keys(2, &"punch"), "R Shift", "player 2")
	controls.bind_key(1, &"kick", KEY_SHIFT)
	check(controls.describe_keys(1, &"punch") != "L Shift", "Shift on either side takes both")


func test_buttons_swap_within_one_player() -> void:
	var controls: PlayerControls = _fighters()
	controls.set_pad(1, 7)
	controls.bind_button(1, &"punch", JOY_BUTTON_A)
	check_equal(controls.buttons(1, &"punch"), [JOY_BUTTON_A] as Array[int], "punch")
	check_equal(controls.buttons(1, &"kick"), [JOY_BUTTON_X] as Array[int], "kick took the old one")
	check_equal(controls.buttons(2, &"kick"), [JOY_BUTTON_A] as Array[int], "player 2 is as before")
	var press: InputEvent = SampleActions.press(SampleActions.button(JOY_BUTTON_A, 7))
	check_equal(controls.slot_pressing(press, &"punch"), 1, "on the pad the player has now")
	controls.bind_button(1, &"left", JOY_BUTTON_LEFT_SHOULDER)
	check(controls.has_stick(1, &"left"), "the stick stays")
	check_equal(controls.describe_pad(1, &"left"), "LB + Stick", "in words")


func test_binding_what_was_pressed() -> void:
	var controls: PlayerControls = _fighters()
	check(controls.bind(1, &"punch", SampleActions.press(SampleActions.key(KEY_U))), "a key")
	check_equal(controls.describe_keys(1, &"punch"), "U", "the key")
	var press: InputEvent = SampleActions.press(SampleActions.button(JOY_BUTTON_Y, 5))
	check(controls.bind(1, &"punch", press), "a button on any pad")
	check_equal(controls.buttons(1, &"punch"), [JOY_BUTTON_Y] as Array[int], "the button")
	check(not controls.bind(1, &"punch", SampleActions.key(KEY_I)), "letting go of a key")
	check(not controls.bind(1, &"punch", InputEventMouseMotion.new()), "the mouse")
	check_equal(controls.describe_keys(1, &"punch"), "U", "nothing changed")


func test_a_shared_key_stays_shared() -> void:
	SampleActions.party()
	var controls: PlayerControls = PlayerControls.new([&"roll", &"leave", &"look"], 4, [&"look"])
	controls.bind_key(2, &"look", KEY_M)
	for slot: int in [1, 2, 3, 4]:
		check_equal(controls.describe_keys(slot, &"look"), "M", "player %d" % slot)
	controls.bind_key(3, &"roll", KEY_M)
	check_equal(controls.describe_keys(3, &"roll"), "M", "taken for one player's action")
	for slot: int in [1, 2, 3, 4]:
		check_equal(controls.describe_keys(slot, &"look"), "3", "player %d swapped" % slot)


func test_the_same_key_with_shift_is_another_key() -> void:
	SampleActions.party()
	var controls: PlayerControls = PlayerControls.new([&"roll", &"leave", &"look"], 4, [&"look"])
	controls.bind_key(1, &"roll", KEY_2)
	check_equal(controls.describe_keys(2, &"roll"), "1", "2 is swapped")
	check_equal(controls.describe_keys(2, &"leave"), "Shift+2", "Shift and 2 is not")


func test_reset_brings_the_projects_own_back() -> void:
	var controls: PlayerControls = _fighters()
	controls.set_pad(1, 4)
	controls.bind_key(1, &"punch", KEY_K)
	controls.bind_button(1, &"punch", JOY_BUTTON_A)
	controls.reset()
	check_equal(controls.describe_keys(1, &"punch"), "J", "punch")
	check_equal(controls.describe_keys(1, &"kick"), "K", "kick")
	check_equal(controls.buttons(1, &"punch"), [JOY_BUTTON_X] as Array[int], "button")
	check_equal(controls.pad_of(1), 4, "the pad stays with its player")
	var press: InputEvent = SampleActions.press(SampleActions.button(JOY_BUTTON_X, 4))
	check_equal(controls.slot_pressing(press, &"punch"), 1, "and works")


func test_saved_bindings_come_back_in_a_new_game() -> void:
	var controls: PlayerControls = _fighters()
	check_equal(controls.load_saved(PATH), ERR_FILE_NOT_FOUND, "nothing saved yet")
	controls.bind_key(1, &"punch", KEY_SHIFT, KEY_LOCATION_RIGHT)
	controls.bind_key(1, &"start", KEY_K)
	controls.bind_button(2, &"kick", JOY_BUTTON_X)
	check_equal(controls.save(PATH), OK, "saved")
	var again: PlayerControls = _fighters(false)
	check_equal(again.describe_keys(1, &"punch"), "J", "a new game starts with the defaults")
	check_equal(again.load_saved(PATH), OK, "loaded")
	for slot: int in [1, 2]:
		for verb: StringName in VERBS:
			var about: String = "%s of player %d" % [verb, slot]
			check_equal(again.describe_keys(slot, verb), controls.describe_keys(slot, verb), about)
			check_equal(again.buttons(slot, verb), controls.buttons(slot, verb), about)
	check_equal(again.describe_keys(1, &"kick"), "Enter / Esc", "both old keys were swapped")


func test_a_full_disk_leaves_the_last_save() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"punch", KEY_U)
	check_equal(controls.save(PATH), OK, "saved")
	var before: String = FileAccess.get_file_as_string(PATH)
	var draft: String = ProjectSettings.globalize_path(PATH + ".new")
	if OS.execute("test", ["-c", "/dev/full"]) != 0:
		print("  not tried: only Linux has a /dev/full")
		return
	OS.execute("ln", ["-s", "/dev/full", draft])
	controls.bind_key(1, &"punch", KEY_I)
	check(controls.save(PATH) != OK, "said")
	check_equal(FileAccess.get_file_as_string(PATH), before, "the last save")
	check(OS.execute("test", ["-L", draft]) != 0, "nothing left over")


func test_only_changed_actions_are_saved() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"punch", KEY_U)
	controls.save(PATH)
	var config: ConfigFile = ConfigFile.new()
	config.load(PATH)
	check_equal(config.get_section_keys("keys"), PackedStringArray(["p1_punch"]), "keys")
	check(not config.has_section("pad_buttons"), "no button")


func test_swapped_default_keys_keep_their_modifiers_when_saved() -> void:
	SampleActions.party()
	var verbs: Array[StringName] = [&"roll", &"leave", &"look"]
	var controls: PlayerControls = PlayerControls.new(verbs, 4, [&"look"])
	controls.bind_key(1, &"leave", KEY_4)
	check_equal(controls.describe_keys(4, &"roll"), "Shift+1", "swapped")
	controls.save(PATH)
	var again: PlayerControls = PlayerControls.new(verbs, 4, [&"look"])
	again.load_saved(PATH)
	check_equal(again.describe_keys(4, &"roll"), "Shift+1", "and back")
	var plain: InputEventKey = InputEventKey.new()
	plain.keycode = KEY_1
	check_equal(again.slot_pressing(SampleActions.press(plain), &"roll"), 1, "1 alone is player 1")


func test_a_file_from_before_with_places_only() -> void:
	var controls: PlayerControls = _fighters()
	_write("""[keys]
p1_punch=PackedInt32Array(85)
p9_jump=PackedInt32Array(1)
[pad_buttons]
p1_punch=PackedInt32Array()
""")
	check_equal(controls.load_saved(PATH), OK, "read")
	check_equal(controls.describe_keys(1, &"punch"), "U", "the key")
	check_equal(controls.describe_pad(1, &"punch"), "", "an empty list is no button")


func test_a_broken_file_leaves_the_defaults() -> void:
	var controls: PlayerControls = _fighters()
	controls.bind_key(1, &"punch", KEY_U)
	_write("[keys]\np1_punch=Packed")
	expect_errors(1)
	check(controls.load_saved(PATH) != OK, "a cut off file")
	check_equal(controls.describe_keys(1, &"punch"), "J", "the default")


func test_a_line_that_makes_no_sense_leaves_the_default_for_that_action() -> void:
	var controls: PlayerControls = _fighters()
	_write("""[keys]
p1_punch="U"
p1_kick=PackedInt32Array(85)
p2_kick=PackedInt32Array(3)
[pad_buttons]
p1_kick=PackedInt32Array(-4)
""")
	check_equal(controls.load_saved(PATH), ERR_INVALID_DATA, "said")
	check_equal(controls.describe_keys(1, &"punch"), "J", "text is no key")
	check_equal(controls.describe_keys(1, &"kick"), "U", "the sound line counts")
	check_equal(controls.describe_keys(2, &"kick"), "Num 5", "3 is no key")
	check_equal(controls.buttons(1, &"kick"), [JOY_BUTTON_A] as Array[int], "-4 is no button")


func test_a_file_that_cannot_be_written_is_said() -> void:
	var controls: PlayerControls = _fighters()
	check(controls.save("user://no/such/folder/controls.cfg") != OK, "save")


func test_an_action_the_project_lacks_is_an_error() -> void:
	SampleActions.fighters()
	expect_errors(2)
	var controls: PlayerControls = PlayerControls.new([&"punch", &"throw"], 2)
	controls.bind_key(1, &"throw", KEY_T)
	check_equal(_slot_for_key(controls, KEY_T, &"throw"), 1, "but it can be bound")


func _fighters(is_first: bool = true) -> PlayerControls:
	SampleActions.fighters()
	if is_first and FileAccess.file_exists(PATH):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(PATH))
	return PlayerControls.new(VERBS, 2)


func _slot_for_key(controls: PlayerControls, code: Key, verb: StringName) -> int:
	return controls.slot_pressing(SampleActions.press(SampleActions.key(code)), verb)


func _write(text: String) -> void:
	var file: FileAccess = FileAccess.open(PATH, FileAccess.WRITE)
	file.store_string(text)
	file.close()
