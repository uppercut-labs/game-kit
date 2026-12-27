extends TestCases

const VERBS: Array[StringName] = [&"left", &"punch", &"kick", &"start"]

var _moves: Array[Vector2i] = []


func test_each_slot_starts_with_its_own_pad() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	check_equal([controls.pad_of(1), controls.pad_of(2)], [0, 1], "pads")
	check_equal(_slot_for(controls, 1), 2, "a punch on pad 1")
	check_equal(_slot_for(controls, 5), PlayerControls.NO_SLOT, "a punch on pad 5")
	var key: InputEvent = SampleActions.press(SampleActions.key(KEY_KP_4))
	check_equal(controls.slot_pressing(key, &"punch"), 2, "a key")
	check_equal(controls.slot_pressing(key, &"kick"), PlayerControls.NO_SLOT, "another verb")


func test_a_pad_with_a_high_number_gets_the_slot_of_a_missing_one() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	controls.pad_changed.connect(_note_move)
	controls.assign_pads([1, 4])
	check_equal([controls.pad_of(1), controls.pad_of(2)], [4, 1], "pads")
	check_equal(_slot_for(controls, 4), 1, "its buttons count")
	check_equal(_slot_for(controls, 0), PlayerControls.NO_SLOT, "the missing one's do not")
	var tilt: InputEventJoypadMotion = SampleActions.stick(JOY_AXIS_LEFT_X, -1.0, 4)
	check_equal(controls.slot_pressing(tilt, &"left"), 1, "and so does its stick")
	check_equal(_moves, [Vector2i(1, 4)] as Array[Vector2i], "told once")
	controls.assign_pads([1, 4, 0])
	check_equal(controls.pad_of(1), 4, "a slot with a connected pad keeps it")


func test_plugging_a_pad_in_gives_it_a_slot() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	controls.watch_pads()
	controls.watch_pads()
	Input.joy_connection_changed.emit(6, true)
	check_equal(controls.pad_of(1), 6, "the first slot")
	Input.joy_connection_changed.emit(3, true)
	check_equal(controls.pad_of(2), 3, "then the second")
	Input.joy_connection_changed.emit(6, false)
	check_equal(controls.pad_of(1), 6, "an unplugged pad can come back")
	Input.joy_connection_changed.emit(7, true)
	check_equal(controls.pad_of(1), 7, "or make room for another")


func test_a_held_slot_waits_for_its_pad() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	controls.watch_pads()
	Input.joy_connection_changed.emit(0, true)
	controls.hold(1)
	Input.joy_connection_changed.emit(0, false)
	Input.joy_connection_changed.emit(5, true)
	check_equal([controls.pad_of(1), controls.pad_of(2)], [0, 5], "pads")
	controls.release(1)
	Input.joy_connection_changed.emit(8, true)
	check_equal(controls.pad_of(1), 8, "until it is released")


func test_a_pad_nobody_holds_makes_room_for_one_that_is_pressed() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	controls.assign_pads([0, 1, 2, 3])
	check_equal(controls.join(_pressed(1)), 2, "a pad with a slot keeps it")
	check_equal(controls.join(_pressed(2)), 1, "pad 0 is idle, so its slot goes")
	check_equal(controls.join(_pressed(2)), 1, "pressing again changes nothing")
	check_equal(controls.join(_pressed(3)), PlayerControls.NO_SLOT, "both are held now")
	check(controls.is_held(1) and controls.is_held(2), "held")
	controls.release(2)
	check_equal(controls.join(_pressed(3)), 2, "a released one can be taken")
	var let_go: InputEventJoypadButton = SampleActions.button(JOY_BUTTON_A, 0)
	check_equal(controls.join(let_go), PlayerControls.NO_SLOT, "letting go is no press")
	var key: InputEvent = SampleActions.press(SampleActions.key(KEY_J))
	check_equal(controls.join(key), PlayerControls.NO_SLOT, "a key takes no pad")


func test_a_gone_pads_slot_goes_before_an_idle_ones() -> void:
	SampleActions.party()
	var controls: PlayerControls = PlayerControls.new([&"roll", &"leave", &"look"], 4)
	controls.assign_pads([0, 1, 3])
	check_equal(controls.join(_pressed(9)), 3, "slot 3 has no pad")


func test_taking_another_slots_pad_swaps() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	controls.pad_changed.connect(_note_move)
	controls.set_pad(1, 1)
	check_equal([controls.pad_of(1), controls.pad_of(2)], [1, 0], "pads")
	check_equal(_slot_for(controls, 0), 2, "pad 0")
	check_equal(_slot_for(controls, 1), 1, "pad 1")
	check_equal(_moves, [Vector2i(1, 1), Vector2i(2, 0)] as Array[Vector2i], "both told")


func test_a_button_that_is_down_when_its_pad_goes_does_not_stick() -> void:
	SampleActions.fighters()
	var controls: PlayerControls = PlayerControls.new(VERBS, 2)
	Input.parse_input_event(_pressed(0))
	Input.flush_buffered_events()
	check(Input.is_action_pressed(&"p1_punch"), "down")
	controls.assign_pads([1, 4])
	check(not Input.is_action_pressed(&"p1_punch"), "up")


func test_names_on_pads() -> void:
	var families: Dictionary[String, PadNames.Family] = {
		"Xbox Wireless Controller": PadNames.Family.XBOX,
		"DualSense Wireless Controller": PadNames.Family.PLAYSTATION,
		"Nintendo Switch Pro Controller": PadNames.Family.NINTENDO,
		"Steam Deck Controller": PadNames.Family.STEAM_DECK,
		"USB Gamepad": PadNames.Family.GENERIC,
	}
	for name: String in families:
		check_equal(PadNames.family_named(name), families[name], name)
	var by_maker: PadNames.Family = PadNames.family_named("Wireless Controller", 0x054C)
	check_equal(by_maker, PadNames.Family.PLAYSTATION, "known by its maker")
	_check_name(JOY_BUTTON_A, PadNames.Family.PLAYSTATION, "X")
	_check_name(JOY_BUTTON_A, PadNames.Family.NINTENDO, "B")
	_check_name(JOY_BUTTON_LEFT_SHOULDER, PadNames.Family.XBOX, "LB")
	_check_name(JOY_BUTTON_DPAD_UP, PadNames.Family.NINTENDO, "D-Pad Up")
	check_equal(PadNames.button_name(77), "Button 77", "no name")
	check_equal(PadNames.family_of(63), PadNames.Family.GENERIC, "no such pad")


func _check_name(button: JoyButton, family: PadNames.Family, expected: String) -> void:
	check_equal(PadNames.button_name(button, family), expected, expected)


func _pressed(device: int) -> InputEvent:
	return SampleActions.press(SampleActions.button(JOY_BUTTON_X, device))


func _slot_for(controls: PlayerControls, device: int) -> int:
	return controls.slot_pressing(_pressed(device), &"punch")


func _note_move(slot: int, device: int) -> void:
	_moves.append(Vector2i(slot, device))
