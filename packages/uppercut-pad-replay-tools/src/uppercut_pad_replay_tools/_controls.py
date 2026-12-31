"""The table of every control a replay holds, the same one as `PADR_FOR_EACH_CONTROL` in pad-replay's `padr/padr.h`, and the
numbers and names that go with it."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, IntFlag

NEUTRAL = 128
MAX_SLOTS = 255
DEFAULT_SLOTS = 8
DEFAULT_MAX_EVENTS = 32768
MAX_LINE = 511

PRESSURES = 16  # button bits 0 to 15 have a pressure
MAX_AXES = 8
MAX_TOUCHES = 2
MAX_KEYS = 14

KINDS = ("pad", "digital", "stick", "twin", "wheel", "gun", "keyboard", "mouse", "flight", "panel", "other")


@dataclass(frozen=True)
class Control:
    """One row: `name` as in C, the `field` of Event that holds it, the `token` of a line ("" for one of the ten fields),
    how many values it has, and the lowest, rest and highest of them."""

    name: str
    field: str
    token: str
    count: int
    lowest: int
    rest: int
    highest: int


CONTROLS = (
    Control("held", "buttons", "", 1, 0, 0, 0xFFFFFFFF),
    Control("left_x", "lx", "", 1, 0, NEUTRAL, 255),
    Control("left_y", "ly", "", 1, 0, NEUTRAL, 255),
    Control("right_x", "rx", "", 1, 0, NEUTRAL, 255),
    Control("right_y", "ry", "", 1, 0, NEUTRAL, 255),
    Control("left_trigger", "lt", "", 1, 0, 0, 255),
    Control("right_trigger", "rt", "", 1, 0, 0, 255),
    Control("connected", "read", "read", 1, 0, 1, 2),  # absent, fresh, unreadable: Event has it as `connected` and `read`
    Control("kind", "kind", "kind", 1, 0, 0, len(KINDS) - 1),
    Control("press", "pressure", "press", PRESSURES, 0, 0, 255),
    Control("axis_count", "axes", "axes", 1, 0, 0, MAX_AXES),
    Control("axes", "axes", "axes", MAX_AXES, 0, 0, 65535),
    Control("motion", "motion", "motion", 6, -32768, 0, 32767),
    Control("aim_on", "aim", "aim", 1, 0, 0, 1),
    Control("aim_x", "aim", "aim", 1, 0, 0, 65535),
    Control("aim_y", "aim", "aim", 1, 0, 0, 65535),
    Control("mouse", "mouse", "mouse", 3, -32768, 0, 32767),
    Control("touch_count", "touch", "touch", 1, 0, 0, MAX_TOUCHES),
    Control("touch_x", "touch", "touch", MAX_TOUCHES, 0, 0, 65535),
    Control("touch_y", "touch", "touch", MAX_TOUCHES, 0, 0, 65535),
    Control("keys", "keys", "keys", MAX_KEYS, 0, 0, 255),
    Control("switches", "switches", "switch", 1, 0, 0, 15),
)


class Button(IntFlag):
    """The default button bits, by position: SOUTH is X on a PlayStation pad and A on an Xbox one. Bits 26 to 31 are free
    for a port's own. A mouse's left, right and middle buttons are SOUTH, EAST and WEST, its fourth and fifth NORTH and
    LEFT_SHOULDER; a light gun's trigger is SOUTH."""

    UP = 1 << 0
    DOWN = 1 << 1
    LEFT = 1 << 2
    RIGHT = 1 << 3
    SOUTH = 1 << 4
    EAST = 1 << 5
    WEST = 1 << 6
    NORTH = 1 << 7
    LEFT_SHOULDER = 1 << 8
    RIGHT_SHOULDER = 1 << 9
    LEFT_TRIGGER = 1 << 10
    RIGHT_TRIGGER = 1 << 11
    LEFT_STICK = 1 << 12
    RIGHT_STICK = 1 << 13
    START = 1 << 14
    SELECT = 1 << 15
    EXTRA = 1 << 16
    HOME = 1 << 17
    C = 1 << 18
    Z = 1 << 19
    D = 1 << 20
    UP2 = 1 << 21
    DOWN2 = 1 << 22
    LEFT2 = 1 << 23
    RIGHT2 = 1 << 24
    TOUCH_CLICK = 1 << 25


class Axis(IntEnum):
    """The channels of `axes`. A cabinet's analog channels take them from 0 in board order."""

    WHEEL = 0
    BRAKE = 1
    GAS = 2
    CLUTCH = 3
    THROTTLE = 4
    TWIST = 5
    HAT_X = 6
    HAT_Y = 7


class Switch(IntFlag):
    """The cabinet switches of one player's side."""

    COIN = 1
    SERVICE = 2
    TEST = 4
    TILT = 8
