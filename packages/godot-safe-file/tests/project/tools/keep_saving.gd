extends SceneTree
## Saves 1, 2, 3 and so on until it is killed, and prints each number once its save returned OK.
## With --once it saves a single time, --size=BYTES large, and prints the error.

const PATH: String = "user://saves/game.json"
const DEFAULT_SIZE: int = 200000


func _initialize() -> void:
	var file: SafeFile = SafeFile.new(PATH, "game.progress", 1)
	var arguments: PackedStringArray = OS.get_cmdline_user_args()
	var size: int = DEFAULT_SIZE
	for argument: String in arguments:
		if argument.begins_with("--size="):
			size = argument.trim_prefix("--size=").to_int()
	var number: int = 0
	while true:
		number += 1
		var error: Error = file.write_json({"number": number, "filler": "x".repeat(size)})
		if arguments.has("--once"):
			print("ERROR " if error != OK else "SAVED ", error_string(error))
			break
		if error != OK:
			print("ERROR ", error_string(error))
			break
		print("SAVED ", number)
	quit(0)
