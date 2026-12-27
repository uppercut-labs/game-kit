class_name PlayerControls
extends RefCounted
## Local players over Godot's InputMap: which pad each player holds, and which keys and
## buttons they set for themselves.
##
## A player has a slot, numbered from 1. The project has one action per slot and verb, named
## p1_jump, p2_jump and so on, with that slot's default keys and pad buttons. The game reads
## those actions as any other; this class only changes what is bound to them. Make one and
## keep it for as long as the game runs.

## A slot listens to another pad now.
signal pad_changed(slot: int, device: int)
## The keys or buttons of some action are others now.
signal bindings_changed

const NO_SLOT: int = 0

const _ANY_KEYBOARD: int = -1
## The highest number a character can have.
const _LAST_CHARACTER: int = 0x10FFFF
## Sections of the saved file.
const _KEYS: String = "keys"
const _KEY_LOCATIONS: String = "key_locations"
## Keys bound by what is printed on them, and by the modifiers held with them. Only defaults
## of the project can be either; a key that a player sets is bound by its place.
const _KEY_LABELS: String = "key_labels"
const _KEY_MODIFIERS: String = "key_modifiers"
const _PAD_BUTTONS: String = "pad_buttons"
const _SHORT_KEY_NAMES: Dictionary[String, String] = {
	"Escape": "Esc",
	"Backspace": "Bksp",
	"QuoteLeft": "`",
	"Apostrophe": "'",
	"BracketLeft": "[",
	"BracketRight": "]",
	"BackSlash": "Backslash",
	"Minus": "-",
	"Equal": "=",
}

## 1, 2 and so on.
var _slots: Array[int] = []
var _verbs: Array[StringName]
var _shared_verbs: Array[StringName]
var _defaults: Dictionary[StringName, Array] = {}
## The pad of each slot, connected or not. Slot 1 is the first.
var _pads: Array[int] = []
var _held: Array[bool] = []
var _connected: Array[int] = []


## verbs are the action names without p1_ and p2_. shared_verbs are those of them for which
## all players use the same key, such as one key that shows the map.
func _init(
	verbs: Array[StringName],
	slot_count: int,
	shared_verbs: Array[StringName] = [],
) -> void:
	assert(not verbs.is_empty() and slot_count > 0)
	_verbs = verbs.duplicate()
	_shared_verbs = shared_verbs.duplicate()
	for index: int in slot_count:
		_slots.append(index + 1)
		_pads.append(index)
		_held.append(false)
	for slot: int in _slots:
		for verb: StringName in _verbs:
			_defaults[action(slot, verb)] = _default_events(action(slot, verb))
	reset()


## The name of the action for a slot and verb, to read with Input or is_action_pressed.
func action(slot: int, verb: StringName) -> StringName:
	return StringName("p%d_%s" % [slot, verb])


## The slot whose key or button for verb this event presses, or NO_SLOT.
func slot_pressing(event: InputEvent, verb: StringName) -> int:
	if event.is_echo():
		return NO_SLOT
	for slot: int in _slots:
		if event.is_action_pressed(action(slot, verb)):
			return slot
	return NO_SLOT


## The number of the pad that a slot listens to, whether it is connected or not.
func pad_of(slot: int) -> int:
	return _pads[slot - 1]


## The slot that listens to a pad, or NO_SLOT.
func slot_of_pad(device: int) -> int:
	return _pads.find(device) + 1


## Gives pads out now, and again whenever one is plugged in. A computer numbers pads as they
## appear and may count one that nobody holds, so a player's pad can have any number.
func watch_pads() -> void:
	if not Input.joy_connection_changed.is_connected(_on_joy_connection_changed):
		Input.joy_connection_changed.connect(_on_joy_connection_changed)
	assign_pads(Input.get_connected_joypads())


## Gives each slot whose pad is not connected one that no slot has. A slot whose pad is
## connected keeps it, and so does a held one.
func assign_pads(connected: Array[int]) -> void:
	_connected = connected.duplicate()
	var spare: Array[int] = _connected.filter(
		func(device: int) -> bool: return slot_of_pad(device) == NO_SLOT,
	)
	spare.sort()
	for slot: int in _slots:
		if spare.is_empty():
			return
		if not _held[slot - 1] and pad_of(slot) not in _connected:
			var next: int = spare.pop_front()
			set_pad(slot, next)


## Call it with every event while players may join. A pad whose button is pressed gets a slot
## if it has none, first one whose pad is gone, then one that nobody holds, and holds it from
## then on. Returns the pad's slot, or NO_SLOT for any other event and when all are held.
func join(event: InputEvent) -> int:
	var press: InputEventJoypadButton = event as InputEventJoypadButton
	if press == null or not press.pressed:
		return NO_SLOT
	var slot: int = slot_of_pad(press.device)
	if slot == NO_SLOT:
		slot = _free_slot()
		if slot == NO_SLOT:
			return NO_SLOT
		set_pad(slot, press.device)
	hold(slot)
	return slot


## Keeps a slot's pad for it, also while it is unplugged, so a player who is in a match finds
## their slot again.
func hold(slot: int) -> void:
	_held[slot - 1] = true


func release(slot: int) -> void:
	_held[slot - 1] = false


func is_held(slot: int) -> bool:
	return _held[slot - 1]


## Makes a slot listen to one pad and no other. A slot that had it gets this slot's old one.
func set_pad(slot: int, device: int) -> void:
	var old_device: int = pad_of(slot)
	if old_device == device:
		return
	var other: int = slot_of_pad(device)
	_pads[slot - 1] = device
	if other != NO_SLOT:
		_pads[other - 1] = old_device
	var moved: Array[int] = [slot]
	if other != NO_SLOT:
		moved.append(other)
	for each_slot: int in moved:
		for verb: StringName in _verbs:
			_point_at_pad(action(each_slot, verb), pad_of(each_slot))
	for each_slot: int in moved:
		pad_changed.emit(each_slot, pad_of(each_slot))


## Binds what a player pressed on a screen for setting controls: a key, or a button on any
## pad. False when the event is neither, so the screen can wait for the next one.
func bind(slot: int, verb: StringName, event: InputEvent) -> bool:
	var key: InputEventKey = event as InputEventKey
	if key != null and key.pressed and not key.echo and key.physical_keycode != KEY_NONE:
		bind_key(slot, verb, key.physical_keycode, key.location)
		return true
	var press: InputEventJoypadButton = event as InputEventJoypadButton
	if press != null and press.pressed:
		bind_button(slot, verb, press.button_index)
		return true
	return false


## Makes one key, known by its place on the keyboard, the only one for an action. Players
## share the keyboard, so an action of any player that used it loses it, and takes over this
## action's old keys if it has no other.
func bind_key(
	slot: int,
	verb: StringName,
	physical_keycode: Key,
	location: KeyLocation = KEY_LOCATION_UNSPECIFIED,
) -> void:
	var key: InputEventKey = _new_key(physical_keycode, location)
	var is_shared: bool = verb in _shared_verbs
	var old_keys: Array[InputEventKey] = keys(slot, verb)
	for each_slot: int in _slots:
		if is_shared or each_slot == slot:
			_replace_keys(action(each_slot, verb), [key])
	for each_slot: int in _slots:
		for other: StringName in _verbs:
			var is_same: bool = other == verb and (is_shared or each_slot == slot)
			if is_same or not _drop_key(each_slot, other, key):
				continue
			if keys(each_slot, other).is_empty():
				_replace_keys(action(each_slot, other), old_keys.filter(
					func(old: InputEventKey) -> bool: return not _is_same_key(old, key),
				))
				if other not in _shared_verbs:
					old_keys = []
	bindings_changed.emit()


## Makes one button the only one for an action on the player's own pad, and swaps as bind_key
## does. The stick stays as it is.
func bind_button(slot: int, verb: StringName, button: JoyButton) -> void:
	var old_buttons: Array[int] = buttons(slot, verb)
	old_buttons.erase(button)
	_replace_buttons(slot, verb, [button])
	for other: StringName in _verbs:
		var others: Array[int] = buttons(slot, other)
		if other == verb or button not in others:
			continue
		others.erase(button)
		_replace_buttons(slot, other, old_buttons if others.is_empty() else others)
		if others.is_empty():
			old_buttons = []
	bindings_changed.emit()


## Every action back to the project's own keys and buttons. Pads stay where they are.
func reset() -> void:
	for slot: int in _slots:
		for verb: StringName in _verbs:
			var name: StringName = action(slot, verb)
			if not InputMap.has_action(name):
				InputMap.add_action(name)
			InputMap.action_erase_events(name)
			for event: InputEvent in _defaults[name]:
				InputMap.action_add_event(name, event.duplicate() as InputEvent)
			_point_at_pad(name, pad_of(slot))
	bindings_changed.emit()


func keys(slot: int, verb: StringName) -> Array[InputEventKey]:
	var found: Array[InputEventKey] = []
	for event: InputEvent in InputMap.action_get_events(action(slot, verb)):
		if event is InputEventKey:
			found.append(event)
	return found


## The numbers of the pad buttons, as in JoyButton.
func buttons(slot: int, verb: StringName) -> Array[int]:
	return _buttons_among(InputMap.action_get_events(action(slot, verb)))


func has_stick(slot: int, verb: StringName) -> bool:
	return InputMap.action_get_events(action(slot, verb)).any(
		func(event: InputEvent) -> bool: return event is InputEventJoypadMotion,
	)


## The keys of an action for a player to read: "W", "Num 4", "Enter / Esc", "" for none.
func describe_keys(slot: int, verb: StringName) -> String:
	var names: PackedStringArray = []
	for key: InputEventKey in keys(slot, verb):
		names.append(key_name(key))
	return " / ".join(names)


## The pad buttons of an action in the words of the slot's own pad: "Square", "D-Pad Up +
## Stick", "" for none.
func describe_pad(slot: int, verb: StringName) -> String:
	var family: PadNames.Family = PadNames.family_of(pad_of(slot))
	var names: PackedStringArray = []
	for button: int in buttons(slot, verb):
		names.append(PadNames.button_name(button, family))
	if has_stick(slot, verb):
		names.append("Stick")
	return " + ".join(names)


## What is printed on a key, on the keyboard in use where Godot can tell.
func key_name(key: InputEventKey) -> String:
	var code: Key = _label_of(key)
	var name: String = OS.get_keycode_string(code)
	if _SHORT_KEY_NAMES.has(name):
		name = _SHORT_KEY_NAMES[name]
	elif name.begins_with("Kp "):
		name = "Num " + name.trim_prefix("Kp ")
	match key.location:
		KEY_LOCATION_LEFT:
			name = "L " + name
		KEY_LOCATION_RIGHT:
			name = "R " + name
	var modifiers: int = key.get_modifiers_mask()
	if modifiers == 0:
		return name
	# Before 4.6 Godot's text for a modifier alone ends in the +.
	return "%s+%s" % [OS.get_keycode_string(modifiers as Key).trim_suffix("+"), name]


## Writes the actions that differ from the project's defaults, so a new default still reaches
## a player who never changed that action. The old file stays until the new one is whole.
func save(path: String) -> Error:
	var config: ConfigFile = ConfigFile.new()
	for slot: int in _slots:
		for verb: StringName in _verbs:
			_write_action(config, slot, verb)
	var draft: String = path + ".new"
	var result: Error = config.save(draft)
	# On a full disk ConfigFile answers OK and leaves a file that ends half way.
	if result == OK and FileAccess.get_file_as_string(draft) != config.encode_to_text():
		result = ERR_FILE_CANT_WRITE
	if result == OK:
		result = DirAccess.rename_absolute(
			ProjectSettings.globalize_path(draft), ProjectSettings.globalize_path(path),
		)
	if result != OK:
		DirAccess.remove_absolute(draft)
	return result


## Defaults first, then what save wrote on top. ERR_FILE_NOT_FOUND only means that nothing was
## saved yet. A file that cannot be read, or a line in it that makes no sense, leaves the
## defaults for what it held.
func load_saved(path: String) -> Error:
	reset()
	if not FileAccess.file_exists(path):
		return ERR_FILE_NOT_FOUND
	var config: ConfigFile = ConfigFile.new()
	var result: Error = config.load(path)
	if result != OK:
		return result
	for slot: int in _slots:
		for verb: StringName in _verbs:
			if not _read_action(config, slot, verb):
				result = ERR_INVALID_DATA
	bindings_changed.emit()
	return result


func _on_joy_connection_changed(device: int, is_connected_now: bool) -> void:
	var connected: Array[int] = _connected.duplicate()
	connected.erase(device)
	if is_connected_now:
		connected.append(device)
	assign_pads(connected)


func _free_slot() -> int:
	var free: int = NO_SLOT
	for slot: int in _slots:
		if _held[slot - 1]:
			continue
		if pad_of(slot) not in _connected:
			return slot
		if free == NO_SLOT:
			free = slot
	return free


## The project's own events for an action. One that a script added has no project setting, so
## what it holds now is taken.
func _default_events(name: StringName) -> Array[InputEvent]:
	var setting: String = "input/" + name
	var listed: Array = []
	if ProjectSettings.has_setting(setting):
		var saved: Dictionary = ProjectSettings.get_setting(setting)
		listed = saved["events"]
	elif InputMap.has_action(name):
		listed = InputMap.action_get_events(name)
	else:
		push_error("the project has no action %s" % name)
	var events: Array[InputEvent] = []
	for event: InputEvent in listed:
		events.append(event.duplicate() as InputEvent)
	return events


## Events are taken out and put back changed, because the InputMap does not notice a change
## to one it holds.
func _point_at_pad(name: StringName, device: int) -> void:
	for event: InputEvent in InputMap.action_get_events(name):
		if event is InputEventJoypadButton or event is InputEventJoypadMotion:
			InputMap.action_erase_event(name, event)
			event.device = device
			InputMap.action_add_event(name, event)


func _replace_keys(name: StringName, new_keys: Array[InputEventKey]) -> void:
	for event: InputEvent in InputMap.action_get_events(name):
		if event is InputEventKey:
			InputMap.action_erase_event(name, event)
	for key: InputEventKey in new_keys:
		InputMap.action_add_event(name, key.duplicate() as InputEvent)


func _replace_buttons(slot: int, verb: StringName, new_buttons: Array[int]) -> void:
	var name: StringName = action(slot, verb)
	for event: InputEvent in InputMap.action_get_events(name):
		if event is InputEventJoypadButton:
			InputMap.action_erase_event(name, event)
	for button: int in new_buttons:
		var press: InputEventJoypadButton = InputEventJoypadButton.new()
		press.device = pad_of(slot)
		press.button_index = button as JoyButton
		InputMap.action_add_event(name, press)


func _drop_key(slot: int, verb: StringName, key: InputEventKey) -> bool:
	var dropped: bool = false
	for held: InputEventKey in keys(slot, verb):
		if _is_same_key(held, key):
			InputMap.action_erase_event(action(slot, verb), held)
			dropped = true
	return dropped


func _is_same_key(a: InputEventKey, b: InputEventKey) -> bool:
	if a.get_modifiers_mask() != b.get_modifiers_mask():
		return false
	if a.physical_keycode != KEY_NONE and b.physical_keycode != KEY_NONE:
		var is_either: bool = KEY_LOCATION_UNSPECIFIED in [a.location, b.location]
		return a.physical_keycode == b.physical_keycode and (is_either or a.location == b.location)
	return _label_of(a) == _label_of(b)


## The key as the keyboard's layout prints it.
func _label_of(key: InputEventKey) -> Key:
	if key.physical_keycode == KEY_NONE:
		return key.keycode
	# Only letters and signs move with the layout. For the number pad X11 answers with what it
	# does while Num Lock is off.
	if key.physical_keycode > _LAST_CHARACTER or DisplayServer.get_name() == "headless":
		return key.physical_keycode
	return DisplayServer.keyboard_get_label_from_physical(key.physical_keycode)


func _new_key(physical_keycode: Key, location: KeyLocation) -> InputEventKey:
	var key: InputEventKey = InputEventKey.new()
	key.device = _ANY_KEYBOARD
	key.physical_keycode = physical_keycode
	key.location = location
	return key


func _write_action(config: ConfigFile, slot: int, verb: StringName) -> void:
	var name: StringName = action(slot, verb)
	var default_keys: Array[InputEventKey] = []
	for event: InputEvent in _defaults[name]:
		if event is InputEventKey:
			default_keys.append(event)
	var now: Dictionary[String, PackedInt32Array] = _key_numbers(keys(slot, verb))
	if now != _key_numbers(default_keys):
		for section: String in now:
			config.set_value(section, name, now[section])
	var pressed: Array[int] = buttons(slot, verb)
	if pressed != _buttons_among(_defaults[name]):
		config.set_value(_PAD_BUTTONS, name, PackedInt32Array(pressed))


func _key_numbers(of_keys: Array[InputEventKey]) -> Dictionary[String, PackedInt32Array]:
	var codes: PackedInt32Array = []
	var locations: PackedInt32Array = []
	var labels: PackedInt32Array = []
	var modifiers: PackedInt32Array = []
	for key: InputEventKey in of_keys:
		codes.append(key.physical_keycode)
		locations.append(key.location)
		labels.append(key.keycode if key.physical_keycode == KEY_NONE else KEY_NONE)
		modifiers.append(key.get_modifiers_mask())
	return {
		_KEYS: codes,
		_KEY_LOCATIONS: locations,
		_KEY_LABELS: labels,
		_KEY_MODIFIERS: modifiers,
	}


func _buttons_among(events: Array) -> Array[int]:
	var found: Array[int] = []
	for event: InputEvent in events:
		var press: InputEventJoypadButton = event as InputEventJoypadButton
		if press != null:
			found.append(press.button_index)
	return found


## False when the file has something for this action that cannot be a key or button.
func _read_action(config: ConfigFile, slot: int, verb: StringName) -> bool:
	var name: StringName = action(slot, verb)
	var is_sound: bool = true
	if config.has_section_key(_KEYS, name):
		var new_keys: Array[InputEventKey] = []
		var codes: PackedInt32Array = _numbers(config, _KEYS, name)
		for index: int in codes.size():
			var key: InputEventKey = _new_key(
				codes[index] as Key,
				_number_at(config, _KEY_LOCATIONS, name, index) as KeyLocation,
			)
			if key.physical_keycode == KEY_NONE:
				key.keycode = _number_at(config, _KEY_LABELS, name, index) as Key
			_set_modifiers(key, _number_at(config, _KEY_MODIFIERS, name, index))
			if _is_real_key(key):
				new_keys.append(key)
		if new_keys.size() == codes.size() and config.get_value(_KEYS, name) is PackedInt32Array:
			_replace_keys(name, new_keys)
		else:
			is_sound = false
	if config.has_section_key(_PAD_BUTTONS, name):
		var pressed: Array[int] = []
		pressed.assign(_numbers(config, _PAD_BUTTONS, name))
		var can_be: bool = pressed.all(
			func(button: int) -> bool: return button >= 0 and button < JOY_BUTTON_MAX,
		)
		if can_be and config.get_value(_PAD_BUTTONS, name) is PackedInt32Array:
			_replace_buttons(slot, verb, pressed)
		else:
			is_sound = false
	return is_sound


func _is_real_key(key: InputEventKey) -> bool:
	var code: Key = key.physical_keycode if key.physical_keycode != KEY_NONE else key.keycode
	if code <= _LAST_CHARACTER:
		return code >= KEY_SPACE
	return OS.find_keycode_from_string(OS.get_keycode_string(code)) == code


func _numbers(config: ConfigFile, section: String, name: StringName) -> PackedInt32Array:
	var stored: Variant = config.get_value(section, name, PackedInt32Array())
	return stored if stored is PackedInt32Array else PackedInt32Array()


func _number_at(config: ConfigFile, section: String, name: StringName, index: int) -> int:
	var numbers: PackedInt32Array = _numbers(config, section, name)
	return numbers[index] if index < numbers.size() else 0


func _set_modifiers(key: InputEventKey, mask: int) -> void:
	key.shift_pressed = mask & KEY_MASK_SHIFT != 0
	key.ctrl_pressed = mask & KEY_MASK_CTRL != 0
	key.alt_pressed = mask & KEY_MASK_ALT != 0
	key.meta_pressed = mask & KEY_MASK_META != 0
