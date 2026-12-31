"""Replay texts and edge values shared by the tests. All made up."""

from dataclasses import replace

from uppercut_pad_replay_tools import CONTROLS, KINDS, Event

REST = "128 128 128 128 0 0 1"

# (label, contents) pairs a strict reader must refuse. test_c_reader.py gives each to the C reader too.
INVALID = [
    ("zero events", "# nothing to apply\n\n"),
    ("only an event line", "event match-start\n"),
    ("missing field", "0 0 0000 128 128\n"),
    ("out of order", "1 0 0008 128 128 1\n0 7 4000 128 128 1\n"),
    ("unknown trailing token", "0 0 0000 128 128 1 extra\n"),
    ("trailing comment", "0 0 0000 128 128 1 # note\n"),
    ("slot out of range", "0 8 0000 128 128 1\n"),
    ("button mask out of range", "0 0 10000 128 128 1\n"),
    ("axis out of range", "0 0 0000 256 128 1\n"),
    ("connection flag out of range", "0 0 0000 128 128 2\n"),
    ("negative frame", "-1 0 0000 128 128 1\n"),
    ("explicit plus sign", "+0 0 0000 128 128 1\n"),
    ("frame overflow", "4294967296 0 0000 128 128 1\n"),
    ("eleven digits", "00000000000 0 0000 128 128 1\n"),
    ("button mask overflow", "0 0 100000000 128 128 1\n"),
    ("digits glued to letters", "0 0 0000 128abc 128 1\n"),
    ("hex prefix without digits", "0 0 0x 128 128 1\n"),
    ("a token on a six-field line", "0 0 0000 128 128 1 kind=pad\n"),
    ("both kinds of line", f"0 0 0000 128 128 1\n1 0 0 {REST}\n"),
    ("a boot line of the other kind", f"0 0 0000 128 128 1\nboot 1 0 0 {REST}\n"),
    ("boot polls out of order", f"boot 1 0 0 {REST}\nboot 0 0 0 {REST}\n"),
    ("boot without a poll", f"boot 0 0 {REST}\n"),
    ("nine fields", "0 0 0 128 128 128 128 0 0\n"),
    ("eleven fields", f"0 0 0 {REST} 1\n"),
    ("a comment after ten fields", f"0 0 0 {REST} # note\n"),
    ("a word among the tokens", f"0 0 0 {REST} kind=pad note\n"),
    ("a token on an absent pad", "0 0 0 128 128 128 128 0 0 0 kind=pad\n"),
    ("a form feed is no blank", f"0 0\f0 {REST}\n"),
] + [
    (token or "empty", f"0 0 0 {REST} {token}\n")
    for token in (
        "colour=3", "Kind=pad", "=1", "switch=1 switch=1", "switch=1 kind=pad", "kind=", "kind=joystick", "read=absent",
        "press=00", "press=" + "0" * 31 + "g", "press=" + "0" * 33, "axes=", "axes=1,,2", "axes=1,", "axes=65536", "axes=-1",
        "axes=1,2,3,4,5,6,7,8,9", "motion=1,2,3,4,5", "motion=1,2,3,4,5,32768", "motion=1,2,3,4,5,-32769",
        "motion=1,2,3,4,5,+6", "aim=1", "aim=on", "aim=1,2,3", "mouse=1,2", "mouse=1,2,--3", "touch=", "touch=1,2;",
        "touch=1,2;3", "touch=1,2;3,4;5,6", "keys=", "keys=00", "keys=4", "keys=05,04", "keys=04,04",
        "keys=01,02,03,04,05,06,07,08,09,0a,0b,0c,0d,0e,0f", "switch=10", "switch=",
    )
]  # fmt: skip

PLAYBACK = (
    "  # first frame includes both physical ports\r\n"
    "\n"
    "event a note\n"
    "0 0 0008 0 255 1\r\n"
    "0 7 0x4000 240 30 1\n"
    "3 0 0000 128 128 1\n"
    "5 7 4000 12 245 0\n"
    "6 4 0080 128 128 1"
)


def with_control(event, control, index, value):
    """The event with one value of a row of CONTROLS changed, and its group made big enough to hold it."""
    name = control.name
    if name == "connected":
        return replace(event, connected=int(value > 0), read="unreadable" if value == 2 else "ok")
    if name == "kind":
        return replace(event, kind=KINDS[value])
    if name == "axis_count":
        return replace(event, axes=(0,) * value)
    if name == "touch_count":
        return replace(event, touch=((0, 0),) * value)
    if name == "aim_on":
        return replace(event, aim=(0, 0) if value else None)
    if name in ("aim_x", "aim_y"):
        return replace(event, aim=(value, 0) if name == "aim_x" else (0, value))
    if name in ("touch_x", "touch_y"):
        points = [[0, 0], [0, 0]]
        points[index][name == "touch_y"] = value
        return replace(event, touch=points)
    if name == "keys":
        return replace(event, keys=(value,) if value else ())
    if name == "axes":
        return replace(event, axes=(0,) * index + (value,) + (0,) * (7 - index))
    if control.count == 1:
        return replace(event, **{control.field: value})
    values = list(getattr(event, control.field))
    values[index] = value
    return replace(event, **{control.field: values})


def edge_events():
    """(control, index, value, event) for each control at its lowest, rest and highest value and one off rest, one frame
    apart, on a pad that is otherwise at rest."""
    frame = 0
    for control in CONTROLS:
        for value in sorted({control.lowest, control.rest, control.highest, control.rest + 1, control.rest - 1}):
            for index in range(control.count):
                if control.lowest <= value <= control.highest:
                    yield control, index, value, with_control(Event(frame, frame % 8), control, index, value)
                    frame += 1
