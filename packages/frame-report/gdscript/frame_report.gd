class_name FrameReport
extends RefCounted
## frame-report 1.0.0: one meaning for frame statistics. The rule and the shared cases are in the
## package's README. Copy this file whole into the project.

const SCHEMA: String = "frame-report/1"
## What DisplayServer.screen_get_refresh_rate() answers when it does not know, so it can be passed
## straight in.
const UNKNOWN_REFRESH: float = -1.0

var frames: int = 0
## UNKNOWN_REFRESH when nobody asked the display. Then nothing can be called late.
var refresh_hz: float = UNKNOWN_REFRESH
var p50_ms: float = 0.0
var p95_ms: float = 0.0
var p99_ms: float = 0.0
var max_ms: float = 0.0
var average_fps: float = 0.0
var low1_fps: float = 0.0
## Only meaningful when is_refresh_known().
var late_frames: int = 0


## Sums up the times between frames, in milliseconds and in any order. Returns null when it cannot;
## find_problem says why.
static func from_intervals(
	intervals_ms: PackedFloat64Array, hz: float = UNKNOWN_REFRESH
) -> FrameReport:
	if not find_problem(intervals_ms, hz).is_empty():
		return null
	var sorted: PackedFloat64Array = intervals_ms.duplicate()
	sorted.sort()
	var count: int = sorted.size()
	var report: FrameReport = FrameReport.new()
	report.frames = count
	report.refresh_hz = hz
	report.p50_ms = _value_at(sorted, 50)
	report.p95_ms = _value_at(sorted, 95)
	report.p99_ms = _value_at(sorted, 99)
	report.max_ms = sorted[count - 1]
	report.average_fps = _frames_per_second(sorted)
	@warning_ignore("integer_division") # Whole frames: the slowest 1%, rounded down.
	report.low1_fps = _frames_per_second(sorted.slice(count - maxi(1, count / 100)))
	if report.is_refresh_known():
		report.late_frames = _count_late(sorted, hz)
	return report


## Why these intervals make no report, or an empty text when they do.
static func find_problem(intervals_ms: PackedFloat64Array, hz: float = UNKNOWN_REFRESH) -> String:
	if intervals_ms.is_empty():
		return "no frames were measured"
	var longest: float = 0.0
	for ms: float in intervals_ms:
		if not is_finite(ms) or ms < 0.0:
			return "an interval is not a time of 0 ms or more"
		longest = maxf(longest, ms)
	if hz != UNKNOWN_REFRESH and (not is_finite(hz) or hz <= 0.0):
		return "the refresh rate must be above 0, or UNKNOWN_REFRESH"
	if longest == 0.0:
		return "no time passed between the frames"
	return ""


## The nearest-rank percentile: the smallest value that at least this share of them do not exceed.
static func _value_at(sorted: PackedFloat64Array, percent: int) -> float:
	@warning_ignore("integer_division") # Rounds the rank up, in whole numbers.
	var rank: int = (percent * sorted.size() + 99) / 100
	return sorted[rank - 1]


static func _frames_per_second(intervals_ms: PackedFloat64Array) -> float:
	var total_ms: float = 0.0
	for ms: float in intervals_ms:
		total_ms += ms
	return 1000.0 * intervals_ms.size() / total_ms


static func _count_late(intervals_ms: PackedFloat64Array, hz: float) -> int:
	var late: int = 0
	for ms: float in intervals_ms:
		# Over one and a half periods of 1000 / hz, written so that no division is rounded first.
		if ms * hz > 1500.0:
			late += 1
	return late


func is_refresh_known() -> bool:
	return refresh_hz != UNKNOWN_REFRESH


## The report as the JSON the schema describes, on one line.
func to_json() -> String:
	var fields: Dictionary[String, Variant] = {
		"schema": SCHEMA,
		"frames": frames,
		"refreshHz": refresh_hz if is_refresh_known() else null,
		"p50Ms": p50_ms,
		"p95Ms": p95_ms,
		"p99Ms": p99_ms,
		"maxMs": max_ms,
		"averageFps": average_fps,
		"low1Fps": low1_fps,
		"lateFrames": late_frames if is_refresh_known() else null,
	}
	# Unsorted, with every digit.
	return JSON.stringify(fields, "", false, true)
