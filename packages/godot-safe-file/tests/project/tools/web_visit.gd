extends Node
## One visit to the game in a browser: reads the save, writes the next one, and tells the page's
## server what it found and whether the write went well.


func _ready() -> void:
	var file: SafeFile = SafeFile.new("user://saves/game.json", "game.progress", 1)
	var found: SafeFileResult = file.read()
	var number: int = 0
	var content: Variant = found.json()
	if content is Dictionary:
		var values: Dictionary = content
		number = values.get("number", 0)
	var error: Error = file.write_json({"number": number + 1, "filler": "x".repeat(100000)})
	var status: String = SafeFileResult.Status.find_key(found.status)
	# The browser stores what was written a moment after the frame ends.
	await get_tree().create_timer(1.0).timeout
	JavaScriptBridge.eval("fetch('/visit/%s/%d/%d')" % [status, number, error])
