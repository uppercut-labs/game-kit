import pytest

from replay_cases import INVALID, PLAYBACK
from uppercut_pad_replay_tools import (
    HEADER,
    Axis,
    Button,
    Event,
    Replay,
    ReplayError,
    Switch,
    convert_replay,
    iter_state,
    parse_replay,
    read_replay,
)

REST = "128 128 128 128 0 0 1"


def test_event_and_tap_helpers_write_the_ten_field_file():
    replay = Replay().event(0, 7).tap(10, 7, 8).tap(120, 7, 8, hold=3)
    assert replay.text(header=None) == (
        f"0 7 00000000 {REST}\n"
        f"10 7 00000008 {REST}\n"
        f"11 7 00000000 {REST}\n"
        f"120 7 00000008 {REST}\n"
        f"123 7 00000000 {REST}\n"
    )
    assert replay.last_frame == 123


def test_header_is_a_comment_and_can_be_left_out():
    replay = Replay().event(0, 0)
    assert replay.text().splitlines()[0] == HEADER and HEADER.startswith("# tick player held ")
    assert replay.text(header="made up").splitlines()[0] == "# made up"
    assert replay.text(header=None) == f"0 0 00000000 {REST}\n"


def test_events_are_listed_by_frame_then_slot_and_the_last_call_for_a_frame_and_slot_wins():
    replay = Replay()
    replay.event(5, 3, 1).event(5, 1, 2).event(0, 7).event(5, 3, 4, lx=10)
    assert [(e.frame, e.slot, e.buttons, e.lx) for e in replay.events] == [
        (0, 7, 0, 128),
        (5, 1, 2, 128),
        (5, 3, 4, 10),
    ]


def test_several_slots_in_one_call():
    replay = Replay().tap(360, [0, 1, 4], 8)
    assert [(e.frame, e.slot, e.buttons) for e in replay.events] == [
        (360, 0, 8), (360, 1, 8), (360, 4, 8), (361, 0, 0), (361, 1, 0), (361, 4, 0)
    ]


def test_a_tap_keeps_a_held_stick_and_the_other_buttons():
    replay = Replay().event(0, 0, 0x1, lx=255).right_stick(2, 0, 0, 3).tap(10, 0, 0x8, hold=5).tap(12, 0, 0x10)
    assert [(e.frame, e.buttons, e.lx, e.rx, e.ry) for e in replay.events] == [
        (0, 0x01, 255, 128, 128),
        (2, 0x01, 255, 0, 3),
        (10, 0x09, 255, 0, 3),
        (12, 0x19, 255, 0, 3),
        (13, 0x09, 255, 0, 3),
        (15, 0x01, 255, 0, 3),
    ]


def test_set_changes_one_control_whatever_the_order_of_the_calls():
    late = Replay().set(20, 0, ry=9).event(0, 0, 0x4, lx=1).set(10, 0, lt=200, kind="twin")
    assert late.events[-1] == Event(20, 0, 0x4, 1, lt=200, kind="twin", ry=9)
    assert Replay().event(0, 0).set(5, 0, lx=128).events == [Event(0, 0)]  # nothing changes, no line
    assert Replay().set(5, 0, rt=3).events == [Event(5, 0, rt=3)]  # and a pad that is not there is plugged in


def test_taps_of_one_button_that_overlap_are_one_press():
    replay = Replay().tap(10, 0, 8, hold=10).tap(15, 0, 8, hold=10).tap(25, 0, 8)
    assert [(e.frame, e.buttons) for e in replay.events] == [(10, 8), (26, 0)]
    # a button the pad holds by itself is not let go by a tap of the same one
    assert [e.buttons for e in Replay().event(11, 2, 0x40).tap(10, 2, 8).events] == [8, 0x40]


def test_tap_of_other_controls_lets_them_go_back():
    replay = Replay().event(0, 0, rt=5, keys=[4]).tap(3, 0, Button.RIGHT_TRIGGER, hold=2, rt=200, keys=[0xE1])
    assert replay.events == [
        Event(0, 0, rt=5, keys=(4,)),
        Event(3, 0, Button.RIGHT_TRIGGER, rt=200, keys=(4, 0xE1)),
        Event(5, 0, rt=5, keys=(4,)),
    ]
    for name, value in (("mouse", (1, 0, 0)), ("connected", 0)):
        with pytest.raises(ReplayError, match=name):
            Replay().tap(0, 0, 1, **{name: value})


def test_a_helper_for_each_group():
    replay = (
        Replay()
        .kind(1, 0, "wheel")
        .axes(2, 0, 32768, 0, 65535)
        .axis(3, 0, Axis.BRAKE, 900)
        .left_trigger(4, 0, 10)
        .right_trigger(4, 0, 20)
        .pressure(5, 0, {Button.SOUTH: 90, Button.SELECT: 255})
        .pressure(6, 0, {Button.SOUTH: 0})
        .motion(7, 0, turn=(1, -2, 3))
        .aim(8, 0, 65535, 0)
        .aim_off(9, 0)
        .touch(10, 0, (1, 2), (3, 4))
        .touch(11, 0)
        .keys(12, 0, 0x1A, 0x04)
        .keys(13, 0)
        .switch(14, 0, Switch.COIN | Switch.TILT, hold=2)
        .unreadable(17, 0)
        .left_stick(18, 0, 0, 255)
        .left_stick(19, 0)
    )
    by_frame = {event.frame: event for event in replay.events}
    assert sorted(by_frame) == [*range(1, 15), 16, 17, 18, 19]
    assert by_frame[1].kind == "wheel" and by_frame[3].axes == (32768, 900, 65535)
    assert (by_frame[4].lt, by_frame[4].rt) == (10, 20)
    assert by_frame[5].pressure[4] == 90 and by_frame[6].pressure == (0,) * 15 + (255,)
    assert by_frame[7].motion == by_frame[19].motion == (0, 0, 0, 1, -2, 3)
    assert by_frame[8].aim == (65535, 0) and by_frame[9].aim is None
    assert by_frame[10].touch == ((1, 2), (3, 4)) and by_frame[11].touch == ()
    assert by_frame[12].keys == (0x04, 0x1A) and by_frame[13].keys == ()
    assert by_frame[14].switches == 9 and by_frame[16].switches == 0
    assert by_frame[17].read == "unreadable" and by_frame[18].read == "ok"
    assert (by_frame[18].lx, by_frame[18].ly, by_frame[19].ly) == (0, 255, 128)
    assert parse_replay(replay.text()) == replay.events


def test_mouse_movement_counts_once():
    replay = Replay().event(0, 0).mouse(5, 0, 3, -4, 1, frames=2).tap(7, 0, 1, hold=2)
    assert [(e.frame, e.buttons, e.mouse) for e in replay.events] == [
        (0, 0, (0, 0, 0)), (5, 0, (3, -4, 1)), (6, 0, (3, -4, 1)), (7, 1, (0, 0, 0)), (9, 0, (0, 0, 0))
    ]  # fmt: skip
    moved = [state[0].mouse[0] for state in iter_state(replay.events, 9, slots=1)]
    assert moved == [0, 0, 0, 0, 0, 3, 3, 0, 0]


def test_boot_lines_are_a_track_of_their_own():
    replay = Replay().event(0, 0).tap(4, 0, 1)
    replay.boot.event(0, 0).tap(30, 0, Button.START, hold=2)
    assert replay.text(header=None).splitlines()[:4] == [
        f"boot 0 0 00000000 {REST}",
        f"boot 30 0 00004000 {REST}",
        f"boot 32 0 00000000 {REST}",
        f"0 0 00000000 {REST}",
    ]
    assert replay.last_frame == 5
    assert parse_replay(replay.text()) == replay.events
    assert len(list(iter_state(replay.events, 5))) == 5
    mixed = parse_replay(f"9 0 1 {REST}\nboot 3 0 2 {REST}\n")  # anywhere in the file
    assert [(e.boot, e.frame) for e in mixed] == [(False, 9), (True, 3)]


def test_a_replay_that_was_read_can_be_gone_on_from():
    made = Replay().event(0, 0, rx=9).tap(5, 0, 1)
    made.boot.event(2, 1)
    again = Replay.from_events(parse_replay(made.text()))
    assert again.events == made.events
    assert again.set(3, 0, lt=7).events[-1] == Event(6, 0, rx=9)  # event() lines are whole pads, as they were read


def test_a_tap_does_not_bring_back_a_pad_that_left():
    replay = Replay().tap(10, 0, 8, hold=10).disconnect(15, 0)
    assert [(e.frame, e.buttons, e.connected) for e in replay.events] == [(10, 8, 1), (15, 0, 0)]


def test_disconnect_is_written_at_rest():
    line = "9 2 00000000 128 128 128 128 0 0 0"
    assert Replay().disconnect(9, 2).text(header=None) == line + "\n"
    assert Event(9, 2, 0xFF, 1, 2, 0, kind="gun", keys=(4,)).line() == line


def test_builder_refuses_values_the_reader_would_refuse(tmp_path):
    replay = Replay(slots=4)
    for call in (
        lambda: replay.event(0, 4),
        lambda: replay.event(0, 0, buttons=0x100000000),
        lambda: replay.event(0, 0, lx=256),
        lambda: replay.event(-1, 0),
        lambda: replay.event(0, 0, connected=2),
        lambda: replay.set(0, 4, lx=0),
        lambda: replay.set(0, 0, kind="joystick"),
        lambda: replay.set(0, 0, axes=range(9)),
        lambda: replay.set(0, 0, keys=range(1, 16)),
        lambda: replay.set(0, 0, touch=[(0, 0)] * 3),
        lambda: replay.set(0, 0, aim=(1,)),
        lambda: replay.set(0, 0, read="absent"),
        lambda: replay.tap(0, 0, 8, hold=0),
        lambda: replay.tap(0, 0, 8, rt=256),
        lambda: replay.tap(0xFFFFFFFF, 0, 8),
        lambda: replay.pressure(0, 0, {Button.EXTRA: 1}),
        lambda: replay.pressure(0, 0, {Button.SOUTH | Button.EAST: 1}),
        lambda: replay.axis(0, 0, 0, 65536),
        lambda: Replay().axis(0, 0, 0, 5).events,
        lambda: Replay(slots=0),
        lambda: replay.write(tmp_path / "empty.input"),
    ):
        with pytest.raises(ReplayError):
            call()
    assert replay.events == []


def test_write_then_read_round_trips(tmp_path):
    replay = Replay().event(0, 0).tap(10, 0, 0x4080).event(30, 5, 0, 12, 245).disconnect(40, 5)
    path = replay.write(tmp_path / "out.input")
    assert path.read_bytes().endswith(b"\n") and b"\r" not in path.read_bytes()
    assert read_replay(path) == replay.events


def test_parse_accepts_what_the_c_reader_accepts():
    events = parse_replay(PLAYBACK)
    assert [(e.frame, e.slot, e.buttons, e.lx, e.ly, e.connected) for e in events] == [
        (0, 0, 8, 0, 255, 1),
        (0, 7, 0x4000, 240, 30, 1),
        (3, 0, 0, 128, 128, 1),
        (5, 7, 0, 128, 128, 0),  # a disconnect is read at rest whatever else the line says
        (6, 4, 0x80, 128, 128, 1),
    ]
    assert parse_replay(PLAYBACK.encode()) == events


@pytest.mark.parametrize("label,contents", INVALID, ids=[label for label, _ in INVALID])
def test_parse_refuses_what_the_c_reader_refuses(label, contents):
    with pytest.raises(ReplayError):
        parse_replay(contents)


def test_convert_keeps_everything_but_the_old_line():
    old = (
        "# frame slot buttons_hex lx ly connected\r\n"
        "# caf\u00e9 at noon\n"
        "\n"
        "event match-start\n"
        "boot 2 0 0008 128 128 1\n"
        "0 0 0008 0 255 1\n"
        "9 1 4000 1 1 0"
    )
    new = convert_replay(old)
    assert new == (
        f"{HEADER}\n"
        "# caf\u00e9 at noon\n"
        "\n"
        "event match-start\n"
        f"boot 2 0 00000008 {REST}\n"
        "0 0 00000008 0 255 128 128 0 0 1\n"
        "9 1 00000000 128 128 128 128 0 0 0\n"
    )
    assert parse_replay(new) == parse_replay(old)
    assert convert_replay(new) == new


def test_convert_can_move_the_button_bits_and_loses_none():
    old = "0 0 4008 128 128 1\n"
    assert parse_replay(convert_replay(old, buttons={0x8: Button.START, 0x4000: Button.SOUTH}))[0].buttons == 0x4010
    with pytest.raises(ReplayError, match="0x4000") as info:
        convert_replay(old, buttons={0x8: Button.START})
    assert info.value.line == 1
    pressed = Event(0, 0, 0x4000, pressure=(0,) * 14 + (90, 0)).line()
    moved = parse_replay(convert_replay(pressed, buttons={0x4000: Button.SOUTH}))[0]
    assert (moved.buttons, moved.pressure[4], sum(moved.pressure)) == (0x10, 90, 90)


def test_parse_reports_the_line():
    with pytest.raises(ReplayError) as info:
        parse_replay("0 0 0008 0 255 1\n# c\ninvalid\n")
    assert info.value.line == 3


def test_nul_and_long_lines():
    with pytest.raises(ReplayError) as info:
        parse_replay(b"0 0 0008 0 255 1\0junk\n")
    assert info.value.line == 1 and "NUL" in str(info.value)
    line = "0 0 0000 128 128 1".ljust(511)
    assert len(parse_replay(line + "\n")) == 1
    assert len(parse_replay(line + "\r\n")) == 1  # the line break does not count
    assert len(parse_replay(line)) == 1  # no line break at the end
    with pytest.raises(ReplayError, match="over 511"):
        parse_replay(line + " \n")


def test_empty_input():
    for text in ("", "\n", "# only a comment"):
        with pytest.raises(ReplayError, match="no events"):
            parse_replay(text)


def test_event_cap_is_a_setting():
    text = "".join(f"{n} 0 0001 128 128 1\n" for n in range(4097))
    with pytest.raises(ReplayError) as info:
        parse_replay(text, max_events=4096)
    assert info.value.line == 4097
    assert len(parse_replay(text)) == 4097
    assert len(parse_replay(text[: text.index("4096 0")], max_events=4096)) == 4096
    with pytest.raises(ReplayError):
        parse_replay("boot 0 0 1 128 128 1\n0 0 1 128 128 1\n", max_events=1)  # boot lines take their place in it


def test_slots_is_a_setting():
    with pytest.raises(ReplayError):
        parse_replay("0 2 0000 128 128 1\n", slots=2)
    assert parse_replay("0 15 0001 128 128 1\n", slots=16)[0].slot == 15
    with pytest.raises(ReplayError):
        parse_replay("0 0 0000 128 128 1\n", slots=256)


def test_a_idle_session_is_a_short_file():
    # a recorder that writes only changes: eight pads over ten minutes plus one press stay far below any cap
    replay = Replay()
    for slot in range(8):
        replay.event(0, slot, connected=1 if slot < 4 else 0)
    replay.tap(20000, 3, 8, hold=2)
    assert len(parse_replay(replay.text(), max_events=4096)) == 10
