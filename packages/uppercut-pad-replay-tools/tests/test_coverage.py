"""Every control of CONTROLS at its edge values, through the writer, the reader, the builder and `convert`.
test_c_reader.py takes the same values through the C package."""

import dataclasses

import pytest

from replay_cases import edge_events
from uppercut_pad_replay_tools import (
    CONTROLS,
    DEFAULT_BUTTONS,
    Button,
    Event,
    Replay,
    ReplayError,
    controls_used,
    convert_replay,
    get_control,
    parse_replay,
)
from uppercut_pad_replay_tools._event import Controls

EDGES = list(edge_events())


def found_at(control, index):
    return 0 if control.name == "keys" else index  # a lone key is the first


def test_every_field_of_an_event_has_a_row_and_a_name_in_the_calls():
    fields = {field.name for field in dataclasses.fields(Event)} - {"frame", "slot", "boot"}
    assert fields == {control.field for control in CONTROLS} | {"connected"}
    assert fields == Controls.__optional_keys__


@pytest.mark.parametrize("control", CONTROLS, ids=lambda control: control.name)
def test_every_edge_value_is_carried(control):
    rest = Event(0, 0)
    cases = [case for case in EDGES if case[0] is control]
    assert {value for _, _, value, _ in cases} >= {control.lowest, control.rest, control.highest}
    for _, index, value, event in cases:
        text = event.line() + "\n"
        (read,) = parse_replay(text)
        assert get_control(read, control, found_at(control, index)) == value, text
        assert read == event, text  # and nothing else moved
        assert convert_replay(text) == text

        # the builder: this control changed on a pad that does something else, then put back
        changes = {name: getattr(event, name) for name in Controls.__optional_keys__ if name not in ("buttons", "lx")}
        if control.name not in ("held", "left_x") and event.connected:
            built = Replay().event(0, 0, 0x10, lx=3).set(5, 0, **changes).events
            assert get_control(built[-1], control, found_at(control, index)) == value
            assert (built[-1].buttons, built[-1].lx) == (0x10, 3)
        assert get_control(rest, control, index) == control.rest


@pytest.mark.parametrize("control", CONTROLS, ids=lambda control: control.name)
def test_a_value_out_of_range_is_refused(control):
    if control.name in ("connected", "kind", "axis_count", "aim_on", "touch_count"):
        return  # spelled as words or counts: the reader's refusals are in replay_cases.INVALID
    from replay_cases import with_control

    for value in (control.lowest - 1, control.highest + 1):
        with pytest.raises(ReplayError):
            with_control(Event(0, 0), control, 0, value)


def test_controls_used_names_what_moves():
    assert controls_used([Event(0, 0), Event(1, 0, connected=0)]) == []
    moved = [event for control, _, value, event in EDGES if value != control.rest]
    assert controls_used(moved) == [
        "held", "left_x", "left_y", "right_x", "right_y", "left_trigger", "right_trigger", "read", "kind", "press", "axes",
        "motion", "aim", "mouse", "touch", "keys", "switch",
    ]  # fmt: skip
    assert controls_used([Event(0, 0, boot=True)]) == ["boot"]


def test_the_default_names_cover_their_bits():
    assert [int(button) for button in Button] == [1 << bit for bit in range(26)]
    assert DEFAULT_BUTTONS.mask("South+RightTrigger+touchclick") == Button.SOUTH | Button.RIGHT_TRIGGER | Button.TOUCH_CLICK
    names = DEFAULT_BUTTONS.names(0xFFFFFFFF)
    assert names.endswith("TouchClick+0xfc000000") and DEFAULT_BUTTONS.mask(names) == 0xFFFFFFFF
