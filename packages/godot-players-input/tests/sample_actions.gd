class_name SampleActions
extends RefCounted
## Puts the actions of two made-up games into the project, as their project.godot would.


## Two fighters on one keyboard, keys known by their place, and a pad each.
static func fighters() -> void:
	_forget()
	var places: Dictionary[String, Array] = {
		"p1_left": [KEY_A], "p1_punch": [KEY_J], "p1_kick": [KEY_K],
		"p1_start": [KEY_ENTER, KEY_ESCAPE],
		"p2_left": [KEY_LEFT], "p2_punch": [KEY_KP_4], "p2_kick": [KEY_KP_5],
		"p2_start": [KEY_KP_ENTER],
	}
	var pads: Dictionary[String, JoyButton] = {
		"left": JOY_BUTTON_DPAD_LEFT, "punch": JOY_BUTTON_X, "kick": JOY_BUTTON_A,
		"start": JOY_BUTTON_START,
	}
	for name: String in places:
		var events: Array[InputEvent] = []
		for code: Key in places[name]:
			events.append(key(code))
		var device: int = 0 if name.begins_with("p1") else 1
		events.append(button(pads[name.substr(3)], device))
		if name.ends_with("left"):
			events.append(stick(JOY_AXIS_LEFT_X, -1.0, device))
		_define(name, events)
	InputMap.load_from_project_settings()


## Four players: a number key each, Shift and that key to leave, and Tab for all of them.
static func party() -> void:
	_forget()
	for slot: int in [1, 2, 3, 4]:
		var number: InputEventKey = InputEventKey.new()
		number.keycode = (KEY_0 + slot) as Key
		var shifted: InputEventKey = number.duplicate()
		shifted.shift_pressed = true
		var tab: InputEventKey = InputEventKey.new()
		tab.keycode = KEY_TAB
		_define("p%d_roll" % slot, [number, button(JOY_BUTTON_A, slot - 1)])
		_define("p%d_leave" % slot, [shifted, button(JOY_BUTTON_B, slot - 1)])
		_define("p%d_look" % slot, [tab, button(JOY_BUTTON_Y, slot - 1)])
	InputMap.load_from_project_settings()


static func key(
	physical_keycode: Key,
	location: KeyLocation = KEY_LOCATION_UNSPECIFIED,
) -> InputEventKey:
	var event: InputEventKey = InputEventKey.new()
	event.device = -1
	event.physical_keycode = physical_keycode
	event.location = location
	return event


static func button(index: JoyButton, device: int) -> InputEventJoypadButton:
	var event: InputEventJoypadButton = InputEventJoypadButton.new()
	event.device = device
	event.button_index = index
	return event


static func stick(axis: JoyAxis, value: float, device: int) -> InputEventJoypadMotion:
	var event: InputEventJoypadMotion = InputEventJoypadMotion.new()
	event.device = device
	event.axis = axis
	event.axis_value = value
	return event


## The event as it arrives when a player presses it.
static func press(event: InputEvent) -> InputEvent:
	var pressed_event: InputEvent = event.duplicate()
	if pressed_event is InputEventKey:
		var pressed_key: InputEventKey = pressed_event
		pressed_key.pressed = true
		pressed_key.device = _keyboard()
		if pressed_key.keycode == KEY_NONE:
			pressed_key.keycode = pressed_key.physical_keycode
	elif pressed_event is InputEventJoypadButton:
		var pressed_button: InputEventJoypadButton = pressed_event
		pressed_button.pressed = true
	return pressed_event


## The number keyboards have as a device, which Godot before 4.7 has no name for.
static func _keyboard() -> int:
	if ClassDB.class_has_integer_constant(&"InputEvent", &"DEVICE_ID_KEYBOARD"):
		return ClassDB.class_get_integer_constant(&"InputEvent", &"DEVICE_ID_KEYBOARD")
	return 0


static func _define(name: String, events: Array[InputEvent]) -> void:
	ProjectSettings.set_setting("input/" + name, {"deadzone": 0.5, "events": events})


static func _forget() -> void:
	for property: Dictionary in ProjectSettings.get_property_list():
		var name: String = property["name"]
		if name.begins_with("input/p"):
			ProjectSettings.set_setting(name, null)
