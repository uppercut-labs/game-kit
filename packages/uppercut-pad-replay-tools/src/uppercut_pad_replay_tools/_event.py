"""One line of a replay, as a value and as text, both ways."""

from __future__ import annotations

import re
from dataclasses import dataclass, fields, replace
from typing import Any, Callable, Iterable, Optional, Sequence, TypedDict

from ._controls import KINDS, MAX_AXES, MAX_KEYS, MAX_SLOTS, MAX_TOUCHES, NEUTRAL, PRESSURES, Control


class ReplayError(ValueError):
    """A replay that is not valid. `line` is the 1-based line of the problem, 0 when it is not about one line."""

    def __init__(self, message: str, line: int = 0) -> None:
        super().__init__(f"line {line}: {message}" if line else message)
        self.line = line


class OtherControls(TypedDict, total=False):
    """The controls by name beyond the ones `event` lists itself."""

    rx: int
    ry: int
    lt: int
    rt: int
    kind: str
    read: str
    pressure: Sequence[int]
    axes: Sequence[int]
    motion: Sequence[int]
    aim: Optional[Sequence[int]]
    mouse: Sequence[int]
    touch: Sequence[Sequence[int]]
    keys: Iterable[int]
    switches: int


class TapControls(OtherControls, total=False):
    """The controls a tap may give a value for a time."""

    lx: int
    ly: int


class Controls(TapControls, total=False):
    """Every control of a pad by name, for a call that changes some of them."""

    buttons: int
    connected: int


def _number(name: str, value: object, low: int, high: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ReplayError(f"{name} must be an integer from {low} to {high}, got {value!r}")


def _numbers(name: str, values: Iterable[int], least: int, most: int, low: int, high: int) -> tuple[int, ...]:
    out = tuple(values)
    if not least <= len(out) <= most:
        raise ReplayError(f"{name} takes {least if least == most else f'{least} to {most}'} numbers, got {len(out)}")
    for value in out:
        _number(name, value, low, high)
    return out


@dataclass(frozen=True)
class Event:
    """One line of a replay: from `frame` on, the pad in `slot` is in this state.

    `connected` 0 is a pad that is not there; everything else is then put at rest, as the recorder does. `read`
    "unreadable" is a pad that is there and gave no sample. `mouse` counts at `frame` only. `boot` makes it a boot line, and
    `frame` its poll."""

    frame: int
    slot: int
    buttons: int = 0
    lx: int = NEUTRAL
    ly: int = NEUTRAL
    connected: int = 1
    rx: int = NEUTRAL
    ry: int = NEUTRAL
    lt: int = 0
    rt: int = 0
    kind: str = "pad"
    read: str = "ok"
    pressure: tuple[int, ...] = (0,) * PRESSURES  # by button bit, 0 to 15
    axes: tuple[int, ...] = ()  # one for each channel the device has, up to 8 (see Axis)
    motion: tuple[int, ...] = (0,) * 6  # acceleration x, y, z, then turn rate x, y, z
    aim: Optional[tuple[int, int]] = None  # None points away from the screen
    mouse: tuple[int, int, int] = (0, 0, 0)  # dx, dy, wheel
    touch: tuple[tuple[int, int], ...] = ()
    keys: tuple[int, ...] = ()  # USB HID usage codes
    switches: int = 0  # see Switch
    boot: bool = False

    def __post_init__(self) -> None:
        for name, high in (("frame", 0xFFFFFFFF), ("slot", MAX_SLOTS - 1), ("buttons", 0xFFFFFFFF), ("connected", 1)):
            _number(name, getattr(self, name), 0, high)
        for name in ("lx", "ly", "rx", "ry", "lt", "rt"):
            _number(name, getattr(self, name), 0, 255)
        _number("switches", self.switches, 0, 15)
        if self.kind not in KINDS:
            raise ReplayError(f"kind must be one of {', '.join(KINDS)}, got {self.kind!r}")
        if self.read not in ("ok", "unreadable"):
            raise ReplayError(f"read must be 'ok' or 'unreadable', got {self.read!r}")
        points = tuple(_numbers("a touch", point, 2, 2, 0, 65535) for point in self.touch)
        if len(points) > MAX_TOUCHES:
            raise ReplayError(f"touch takes up to {MAX_TOUCHES} points, got {len(points)}")
        tidy = {
            "pressure": _numbers("pressure", self.pressure, PRESSURES, PRESSURES, 0, 255),
            "axes": _numbers("axes", self.axes, 0, MAX_AXES, 0, 65535),
            "motion": _numbers("motion", self.motion, 6, 6, -32768, 32767),
            "aim": None if self.aim is None else _numbers("aim", self.aim, 2, 2, 0, 65535),
            "mouse": _numbers("mouse", self.mouse, 3, 3, -32768, 32767),
            "touch": points,
            "keys": tuple(sorted(set(_numbers("keys", set(self.keys), 0, MAX_KEYS, 1, 255)))),
        }
        for name, value in tidy.items():
            object.__setattr__(self, name, value)
        if not self.connected:
            for part in fields(self):
                if part.name not in ("frame", "slot", "connected", "boot"):
                    object.__setattr__(self, part.name, part.default)

    def line(self) -> str:
        """The event as the file writes it, without a line break."""
        parts = [
            f"{'boot ' if self.boot else ''}{self.frame} {self.slot} {self.buttons:08x} "
            f"{self.lx} {self.ly} {self.rx} {self.ry} {self.lt} {self.rt} {self.connected}"
        ]
        if self.kind != "pad":
            parts.append(f"kind={self.kind}")
        if self.read != "ok":
            parts.append(f"read={self.read}")
        if any(self.pressure):
            parts.append(f"press={bytes(self.pressure).hex()}")
        if self.axes:
            parts.append(f"axes={_commas(self.axes)}")
        if any(self.motion):
            parts.append(f"motion={_commas(self.motion)}")
        if self.aim is not None:
            parts.append(f"aim={_commas(self.aim)}")
        if any(self.mouse):
            parts.append(f"mouse={_commas(self.mouse)}")
        if self.touch:
            parts.append(f"touch={';'.join(_commas(point) for point in self.touch)}")
        if self.keys:
            parts.append(f"keys={bytes(self.keys).hex(',')}")
        if self.switches:
            parts.append(f"switch={self.switches:x}")
        return " ".join(parts)


def _commas(values: Iterable[int]) -> str:
    return ",".join(str(int(value)) for value in values)


# ---- a control by its row of the table


def get_control(event: Event, control: Control, index: int = 0) -> int:
    """The value of a row of CONTROLS in an event, with 0 for a place that is not in use."""
    if control.name == "connected":
        return 0 if not event.connected else 2 if event.read == "unreadable" else 1
    value: Any = getattr(event, control.field)
    if control.name == "kind":
        return KINDS.index(value)
    if control.name == "aim_on":
        return int(value is not None)
    if control.name in ("axis_count", "touch_count"):
        return len(value)
    if control.name in ("aim_x", "aim_y"):
        return 0 if value is None else value["aim_x aim_y".split().index(control.name)]
    if control.name in ("touch_x", "touch_y"):
        return value[index]["touch_x touch_y".split().index(control.name)] if index < len(value) else 0
    if control.name in ("axes", "keys"):
        return value[index] if index < len(value) else 0
    return int(value if control.count == 1 else value[index])


def uses(event: Event, control: Control) -> bool:
    """Whether the event has a connected pad with this control away from rest."""
    return bool(event.connected) and any(get_control(event, control, i) != control.rest for i in range(control.count))


# ---- reading

_BLANKS = re.compile(r"[ \t]+")
_DECIMAL = re.compile(r"[0-9]{1,10}")
_SIGNED = re.compile(r"-?[0-9]{1,10}")
_HEX = re.compile(r"(?:0[xX])?([0-9a-fA-F]{1,8})")
_PRESS = re.compile(r"[0-9a-fA-F]{32}")
_KEY = re.compile(r"[0-9a-fA-F]{2}")


def _decimal(text: str, name: str, high: int, low: int = 0) -> int:
    if not (_SIGNED if low < 0 else _DECIMAL).fullmatch(text):
        raise ReplayError(f"{name} {text!r} is not a plain number")
    value = int(text)
    if not low <= value <= high:
        raise ReplayError(f"{name} {text!r} is not from {low} to {high}")
    return value


def _hex(text: str, name: str, high: int, digits: int = 8) -> int:
    match = _HEX.fullmatch(text)
    if not match or len(match.group(1)) > digits:
        raise ReplayError(f"{name} {text!r} is not a hexadecimal number of up to {digits} digits")
    value = int(match.group(1), 16)
    if value > high:
        raise ReplayError(f"{name} {text!r} is over {high:x}")
    return value


def _list(text: str, name: str, least: int, most: int, high: int, low: int = 0) -> tuple[int, ...]:
    return _numbers(name, [_decimal(part, name, high, low) for part in text.split(",")], least, most, low, high)


def _read_press(text: str) -> tuple[int, ...]:
    if not _PRESS.fullmatch(text):
        raise ReplayError(f"press {text!r} is not {2 * PRESSURES} hexadecimal digits")
    return tuple(bytes.fromhex(text))


def _read_keys(text: str) -> tuple[int, ...]:
    codes = text.split(",")
    if not all(_KEY.fullmatch(code) for code in codes):
        raise ReplayError(f"keys {text!r} are not two hexadecimal digits each")
    keys = [int(code, 16) for code in codes]
    if len(keys) > MAX_KEYS or keys[0] == 0 or any(low >= high for low, high in zip(keys, keys[1:])):
        raise ReplayError(f"keys {text!r} must be up to {MAX_KEYS} codes, rising, without 00")
    return tuple(keys)


_TOKENS: dict[str, tuple[str, Callable[[str], object]]] = {
    "kind": ("kind", lambda text: text),
    "read": ("read", lambda text: text),
    "press": ("pressure", _read_press),
    "axes": ("axes", lambda text: _list(text, "axes", 1, MAX_AXES, 65535)),
    "motion": ("motion", lambda text: _list(text, "motion", 6, 6, 32767, -32768)),
    "aim": ("aim", lambda text: None if text == "off" else _list(text, "aim", 2, 2, 65535)),
    "mouse": ("mouse", lambda text: _list(text, "mouse", 3, 3, 32767, -32768)),
    "touch": ("touch", lambda text: tuple(_list(point, "touch", 2, 2, 65535) for point in text.split(";"))),
    "keys": ("keys", _read_keys),
    "switch": ("switches", lambda text: _hex(text, "switch", 15)),
}


def _read_tokens(event: Event, tokens: Sequence[str]) -> Event:
    changes: dict[str, object] = {}
    order = list(_TOKENS)
    for token in tokens:
        name, equals, text = token.partition("=")
        if not equals:
            raise ReplayError(f"extra text after the last field: {token!r}")
        if name not in _TOKENS:
            raise ReplayError(f"{token!r} is not a control this format has")
        if name not in order:
            raise ReplayError(f"{token!r} is repeated or out of order")
        if not event.connected:
            raise ReplayError(f"{token!r} on a pad that is not connected")
        del order[: order.index(name) + 1]
        field, read = _TOKENS[name]
        changes[field] = read(text)
    return replace(event, **changes) if changes else event  # type: ignore[arg-type]


def read_line(text: str, slots: int) -> tuple[Event, int] | None:
    """One line without its line break, and whether it had six fields or ten; None for a line that is not an event."""
    words = [word for word in _BLANKS.split(text) if word]
    if not words or words[0].startswith("#") or words[0] == "event":
        return None
    boot = words[0] == "boot"
    if boot:
        del words[0]
    fields = next((i for i, word in enumerate(words) if "=" in word), len(words))
    if fields > 10:
        raise ReplayError("extra text after the tenth field")
    if fields not in (6, 10):
        raise ReplayError(f"a line has ten fields (or six, in the older format), this one {fields}")
    if fields == 6 and len(words) > 6:
        raise ReplayError("a six-field line takes no name=value")
    frame = _decimal(words[0], "frame", 0xFFFFFFFF)
    slot = _decimal(words[1], "slot", slots - 1)
    buttons = _hex(words[2], "buttons", 0xFFFFFFFF, 4 if fields == 6 else 8)
    names = ("lx", "ly") if fields == 6 else ("lx", "ly", "rx", "ry", "lt", "rt")
    values: dict[str, Any] = {name: _decimal(word, name, 255) for name, word in zip(names, words[3:])}
    connected = _decimal(words[fields - 1], "connected", 1)
    event = Event(frame, slot, buttons, connected=connected, boot=boot, **values)
    return _read_tokens(event, words[fields:]), fields
