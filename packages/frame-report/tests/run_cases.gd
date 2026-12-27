extends SceneTree
## Answers each case in cases.txt with the GDScript reader.


func _initialize() -> void:
	# A script error ends this function where it stands, and Godot then waits for ever. So it is told to end first.
	quit(1)
	var text: String = FileAccess.get_file_as_string("res://cases.txt")
	for line: String in text.strip_edges().split("\n"):
		var words: PackedStringArray = line.split(" ")
		var hz: float = FrameReport.UNKNOWN_REFRESH if words[0] == "null" else words[0].to_float()
		var intervals: PackedFloat64Array = []
		for run: String in words.slice(1):
			var parts: PackedStringArray = run.split(":")
			for _index: int in parts[0].to_int():
				intervals.append(_read_number(parts[1]))
		var report: FrameReport = FrameReport.from_intervals(intervals, hz)
		if report == null:
			print(JSON.stringify({"error": FrameReport.find_problem(intervals, hz)}))
		else:
			print(report.to_json())
	quit(0)


func _read_number(text: String) -> float:
	# to_float reads both of these words as 0.
	match text:
		"NaN":
			return NAN
		"Infinity":
			return INF
	return text.to_float()
