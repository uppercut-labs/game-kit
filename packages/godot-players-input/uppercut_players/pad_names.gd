class_name PadNames
extends RefCounted
## What is printed on a pad's buttons. Godot numbers buttons by place, so JOY_BUTTON_A is
## always the bottom one: X on a PlayStation pad, B on a Nintendo one.

enum Family {
	## Not known. Named as on an Xbox pad, because Godot lays unknown pads out like one.
	GENERIC,
	XBOX,
	PLAYSTATION,
	NINTENDO,
	STEAM_DECK,
}

const _VENDORS: Dictionary[int, Family] = {
	0x045E: Family.XBOX,
	0x054C: Family.PLAYSTATION,
	0x057E: Family.NINTENDO,
}
## Checked in this order: a pad for the Switch by another maker may have "Xbox style" in its
## name's tail, and the Deck's own pad has none of the others.
const _WORDS: Dictionary[String, Family] = {
	"steam deck": Family.STEAM_DECK,
	"playstation": Family.PLAYSTATION,
	"dualshock": Family.PLAYSTATION,
	"dualsense": Family.PLAYSTATION,
	"ps3": Family.PLAYSTATION,
	"ps4": Family.PLAYSTATION,
	"ps5": Family.PLAYSTATION,
	"sony": Family.PLAYSTATION,
	"nintendo": Family.NINTENDO,
	"switch": Family.NINTENDO,
	"joy-con": Family.NINTENDO,
	"joycon": Family.NINTENDO,
	"wii": Family.NINTENDO,
	"gamecube": Family.NINTENDO,
	"xbox": Family.XBOX,
	"x-box": Family.XBOX,
	"xinput": Family.XBOX,
	"microsoft": Family.XBOX,
}
## The buttons that every family has, and what the generic pad calls them.
const _COMMON: Dictionary[int, String] = {
	JOY_BUTTON_A: "A",
	JOY_BUTTON_B: "B",
	JOY_BUTTON_X: "X",
	JOY_BUTTON_Y: "Y",
	JOY_BUTTON_BACK: "View",
	JOY_BUTTON_GUIDE: "Guide",
	JOY_BUTTON_START: "Menu",
	JOY_BUTTON_LEFT_STICK: "L3",
	JOY_BUTTON_RIGHT_STICK: "R3",
	JOY_BUTTON_LEFT_SHOULDER: "LB",
	JOY_BUTTON_RIGHT_SHOULDER: "RB",
	JOY_BUTTON_DPAD_UP: "D-Pad Up",
	JOY_BUTTON_DPAD_DOWN: "D-Pad Down",
	JOY_BUTTON_DPAD_LEFT: "D-Pad Left",
	JOY_BUTTON_DPAD_RIGHT: "D-Pad Right",
	JOY_BUTTON_PADDLE1: "Paddle 1",
	JOY_BUTTON_PADDLE2: "Paddle 2",
	JOY_BUTTON_PADDLE3: "Paddle 3",
	JOY_BUTTON_PADDLE4: "Paddle 4",
	JOY_BUTTON_TOUCHPAD: "Touchpad",
}
const _XBOX: Dictionary[int, String] = {
	JOY_BUTTON_GUIDE: "Xbox",
	JOY_BUTTON_LEFT_STICK: "LS",
	JOY_BUTTON_RIGHT_STICK: "RS",
}
const _PLAYSTATION: Dictionary[int, String] = {
	JOY_BUTTON_A: "X",
	JOY_BUTTON_B: "Circle",
	JOY_BUTTON_X: "Square",
	JOY_BUTTON_Y: "Triangle",
	JOY_BUTTON_BACK: "Share",
	JOY_BUTTON_GUIDE: "PS",
	JOY_BUTTON_START: "Options",
	JOY_BUTTON_LEFT_SHOULDER: "L1",
	JOY_BUTTON_RIGHT_SHOULDER: "R1",
}
const _NINTENDO: Dictionary[int, String] = {
	JOY_BUTTON_A: "B",
	JOY_BUTTON_B: "A",
	JOY_BUTTON_X: "Y",
	JOY_BUTTON_Y: "X",
	JOY_BUTTON_BACK: "-",
	JOY_BUTTON_GUIDE: "Home",
	JOY_BUTTON_START: "+",
	JOY_BUTTON_LEFT_STICK: "L Stick",
	JOY_BUTTON_RIGHT_STICK: "R Stick",
	JOY_BUTTON_LEFT_SHOULDER: "L",
	JOY_BUTTON_RIGHT_SHOULDER: "R",
}
const _STEAM_DECK: Dictionary[int, String] = {
	JOY_BUTTON_GUIDE: "Steam",
	JOY_BUTTON_LEFT_SHOULDER: "L1",
	JOY_BUTTON_RIGHT_SHOULDER: "R1",
}
const _NAMES: Dictionary[Family, Dictionary] = {
	Family.GENERIC: {},
	Family.XBOX: _XBOX,
	Family.PLAYSTATION: _PLAYSTATION,
	Family.NINTENDO: _NINTENDO,
	Family.STEAM_DECK: _STEAM_DECK,
}


## The family of a connected pad; GENERIC when none is connected under that number. On a Steam
## Deck a pad that names itself keeps its own names, and the rest is the Deck's own controls.
static func family_of(device: int) -> Family:
	var family: Family = Family.GENERIC
	if device in Input.get_connected_joypads():
		var vendor: String = str(Input.get_joy_info(device).get("vendor_id", ""))
		family = family_named(Input.get_joy_name(device), _vendor_number(vendor))
	if family == Family.GENERIC and OS.get_environment("SteamDeck") == "1":
		return Family.STEAM_DECK
	return family


## The family for a pad's name, or for its USB maker number when the name says nothing.
static func family_named(pad_name: String, vendor: int = -1) -> Family:
	var lowered: String = pad_name.to_lower()
	for word: String in _WORDS:
		if lowered.contains(word):
			return _WORDS[word]
	return _VENDORS.get(vendor, Family.GENERIC)


static func button_name(button: int, family: Family = Family.GENERIC) -> String:
	var own_names: Dictionary = _NAMES[family]
	if own_names.has(button):
		var name: String = own_names[button]
		return name
	return _COMMON.get(button, "Button %d" % button)


static func _vendor_number(text: String) -> int:
	if text.is_valid_int():
		return text.to_int()
	return text.hex_to_int() if text.is_valid_hex_number(text.begins_with("0x")) else -1
