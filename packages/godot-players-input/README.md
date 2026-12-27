# godot-players-input

Local multiplayer controls for Godot: which pad each player holds, and which keys and buttons they set for themselves. It works on the project's own actions, so the game reads input as it always did.

A computer numbers pads as they appear, and may count one that nobody holds: a wheel, a virtual pad, a controller left in a drawer. A game that ties player 1 to pad 0 then never hears the pad in player 1's hands.

Version 1.0.0. MIT licence.

## Install

Copy the folder `uppercut_players` from the release tag `godot-players-input@1.0.0`, its `.uid` files included, to `addons/uppercut_players` in your project. [managed-copies](https://github.com/uppercut-labs/bash-kit/tree/main/packages/managed-copies) does that, and also tells you about newer versions and local edits:

```sh
managed-copies add uppercut_players uppercut-labs/game-kit packages/godot-players-input/uppercut_players --version godot-players-input@1.0.0 --to addons/uppercut_players
```

It needs Godot 4.5 or later. There is no plugin to switch on: the classes are there once Godot has imported the project.

## Use

In the project's Input Map, make one action for each player and verb, named `p1_punch`, `p2_punch` and so on, with that player's default keys, buttons and stick directions. Then, once, for example in an autoload:

```gdscript
var controls: PlayerControls = PlayerControls.new([&"left", &"punch", &"kick", &"start"], 2)

func _ready() -> void:
	controls.load_saved("user://controls.cfg")
	controls.watch_pads()
```

Pads now find their players. Where players may join, such as the title screen, pass events on, so that a pad nobody noticed gets a player as soon as a button is pressed:

```gdscript
func _input(event: InputEvent) -> void:
	var slot: int = controls.join(event)
	if slot != PlayerControls.NO_SLOT:
		show_joined(slot)
```

On the screen for setting controls, pass the press to `bind`, then save. A key belongs to one action, so another that had it takes the old one:

```gdscript
print(controls.describe_keys(1, &"punch"), ", ", controls.describe_keys(1, &"kick"))
controls.bind_key(1, &"punch", KEY_K)
print(controls.describe_keys(1, &"punch"), ", ", controls.describe_keys(1, &"kick"))
print(controls.describe_pad(1, &"left"))
```

```text
J, K
K, J
D-Pad Left + Stick
```

## `PlayerControls`

Slots are numbered from 1, as in the action names.

| Call | What it does |
| --- | --- |
| `new(verbs, slot_count, shared_verbs)` | Takes the project's events as the defaults. `shared_verbs` are those with one key for all players, such as a map key |
| `watch_pads()` | Gives pads out now and whenever one is plugged in. `assign_pads(connected)` does it once, for a list |
| `join(event)` | A button press gives its pad a slot and holds it. Returns the slot, or `NO_SLOT` |
| `hold(slot)`, `release(slot)`, `is_held(slot)` | A held slot keeps its pad while it is unplugged, and no other pad gets it |
| `set_pad(slot, device)` | For a screen where players choose. Swaps when another slot has the pad |
| `pad_of(slot)`, `slot_of_pad(device)` | Who has what |
| `action(slot, verb)`, `slot_pressing(event, verb)` | The action's name to poll, and the player who just pressed it |
| `bind(slot, verb, event)` | Binds the key or button in the event. False when it holds neither |
| `bind_key(slot, verb, physical_keycode, location)`, `bind_button(slot, verb, button)` | The same with a known key or button. Left and right Shift can be two keys |
| `reset()` | The project's own keys and buttons again |
| `save(path)`, `load_saved(path)` | Return an `Error`. `ERR_FILE_NOT_FOUND` means nothing was saved yet, `ERR_INVALID_DATA` that a line made no sense and its action kept the default |
| `keys`, `buttons`, `has_stick`, `describe_keys`, `describe_pad`, `key_name` | What is bound now, as events, numbers or words |

Signals: `pad_changed(slot, device)` and `bindings_changed`.

`PadNames.family_of(device)` tells Xbox, PlayStation, Nintendo and Steam Deck pads apart, and `PadNames.button_name(button, family)` says what is printed on a button. `describe_pad` uses both.

## Rules it keeps

- A slot whose pad is connected keeps it. Only a press can take the slot of an idle pad, and never a held one.
- Keys are shared between players, buttons are not: a key is swapped with whoever has it, a button only within one player's own.
- A key that a player sets is known by its place, so it stays put on another keyboard layout, and is shown as that layout prints it.
- Only actions that differ from the project's defaults are saved, so a changed default still reaches everyone else.

## Limits

- It is for games made with Godot. For a game in C with SDL3 there is [port-sdl-input](../port-sdl-input).
- Triggers, sticks and mouse buttons keep what the project gives them. They cannot be set by a player.
- It has no pictures of buttons and no menu.
- Which player sits in which seat, or plays by themselves, is for the game to say.

## Tests

```sh
GODOT=/path/to/godot tests/run.sh
```

The script needs Bash and Godot, and finds `godot` on the PATH by itself. The tests treat untyped code as an error, and a script that does not load fails the run even though Godot exits 0. Pads are simulated events and plug-in signals, never real ones. Tested with Godot 4.5.2, 4.6 and 4.7.2 on macOS (Apple silicon), and with 4.7.2 on Linux (arm64).
