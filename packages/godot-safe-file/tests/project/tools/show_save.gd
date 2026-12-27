extends SceneTree
## Prints what the next start of the game finds: "FOUND OK 12".


func _initialize() -> void:
	var file: SafeFile = SafeFile.new("user://saves/game.json", "game.progress", 1)
	var result: SafeFileResult = file.read()
	var number: int = 0
	var content: Variant = result.json()
	if content is Dictionary:
		var values: Dictionary = content
		number = values.get("number", 0)
	print("FOUND ", SafeFileResult.Status.find_key(result.status), " ", number)
	quit(0)
