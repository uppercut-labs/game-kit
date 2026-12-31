"""The replay file: build one control by control, write it, and read it back as strictly as the C reader does."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Iterator, Mapping, Sequence, TypeVar, Union

from ._controls import (
    CONTROLS,
    DEFAULT_MAX_EVENTS,
    DEFAULT_SLOTS,
    MAX_LINE,
    MAX_SLOTS,
    PRESSURES,
)
from ._event import Controls, Event, OtherControls, ReplayError, TapControls, read_line, uses

if TYPE_CHECKING:
    from typing_extensions import Unpack

HEADER = "# tick player held left_x left_y right_x right_y left_trigger right_trigger connected [name=value ...]"
OLD_HEADER = "# frame slot buttons_hex lx ly connected"

SlotArg = Union[int, Iterable[int]]
_Change = Callable[[Event], Event]
_Track = TypeVar("_Track", bound="PadTrack")


@dataclass
class _Step:
    """What happens to a pad at one frame: the whole pad if one was given, then changes in the order of the calls."""

    whole: Event | None = None
    changes: list[_Change] = field(default_factory=list)


@dataclass(frozen=True)
class _Hold:
    """A change that lasts from `start` up to `end` and then is gone."""

    start: int
    end: int
    change: _Change


def _slots(slot: SlotArg) -> list[int]:
    return [slot] if isinstance(slot, int) else list(slot)


def _bit_number(button: int) -> int:
    number = int(button).bit_length() - 1
    if button != 1 << max(number, 0) or number >= PRESSURES:
        raise ReplayError(f"pressure is for one button of bits 0 to {PRESSURES - 1}, got {button:#x}")
    return number


class PadTrack:
    """The pads over one row of frames, under construction. Methods return the track, so calls chain, and take one slot or
    several.

    `event` gives a whole pad. Every other method changes the controls it names and leaves the rest as they are at that
    frame, whatever the order of the calls. Changing a pad that is not there plugs it in.
    """

    def __init__(self, slots: int = DEFAULT_SLOTS, *, boot: bool = False) -> None:
        if not 1 <= slots <= MAX_SLOTS:
            raise ReplayError(f"slots must be from 1 to {MAX_SLOTS}, got {slots}")
        self.slots = slots
        self._boot = boot
        self._steps: dict[int, dict[int, _Step]] = {}  # by slot, then frame
        self._holds: dict[int, list[_Hold]] = {}

    # ---- whole pads

    def event(
        self: _Track,
        frame: int,
        slot: SlotArg,
        buttons: int = 0,
        lx: int = 128,
        ly: int = 128,
        connected: int = 1,
        **controls: Unpack[OtherControls],
    ) -> _Track:
        """From `frame` on, the pad is exactly this: every control not named is at rest. With no other argument it is a
        connected pad at rest, which is how a scenario brings a pad in. A later call for the same frame and slot replaces the
        earlier one, with the changes made to it."""
        for one in self._checked(slot):
            whole = Event(frame, one, buttons, lx, ly, connected, boot=self._boot, **controls)  # type: ignore[arg-type]
            self._steps.setdefault(one, {})[frame] = _Step(whole)
        return self

    def disconnect(self: _Track, frame: int, slot: SlotArg) -> _Track:
        """The pad is unplugged from `frame` on."""
        return self.event(frame, slot, connected=0)

    # ---- one control at a time

    def set(self: _Track, frame: int, slot: SlotArg, **controls: Unpack[Controls]) -> _Track:
        """From `frame` on, the controls named have these values and the others keep theirs."""
        return self._change(frame, slot, lambda pad: replace(pad, **controls))  # type: ignore[arg-type]

    def tap(
        self: _Track, frame: int, slot: SlotArg, buttons: int = 0, hold: int = 1, **controls: Unpack[TapControls]
    ) -> _Track:
        """Press `buttons` at `frame` and let go `hold` frames later. Everything else the pad does goes on: a stick stays
        held, and so do other buttons. `keys` and `switches` are pressed the same way; any other control has the given value
        for that time and then its own again (`tap(9, 0, Button.RIGHT_TRIGGER, hold=5, rt=200)`)."""
        if isinstance(hold, bool) or not isinstance(hold, int) or hold < 1:
            raise ReplayError(f"hold must be at least 1 frame, got {hold!r}")
        for name in ("mouse", "connected"):
            if name in controls:
                raise ReplayError(f"tap does not take {name}: use {'mouse()' if name == 'mouse' else 'disconnect()'}")
        added = dict(controls)
        keys = frozenset(added.pop("keys", ()))  # type: ignore[call-overload]
        switches = added.pop("switches", 0)

        def press(pad: Event) -> Event:
            return replace(
                pad,
                buttons=pad.buttons | buttons,
                keys=keys.union(pad.keys),
                switches=pad.switches | switches,  # type: ignore[operator]
                **added,  # type: ignore[arg-type]
            )

        for one in self._checked(slot):
            press(Event(frame, one, buttons, keys=tuple(keys), switches=switches))  # type: ignore[arg-type]
            Event(frame + hold, one)  # and the frame it is let go at
            self._holds.setdefault(one, []).append(_Hold(frame, frame + hold, press))
        return self

    def kind(self: _Track, frame: int, slot: SlotArg, kind: str) -> _Track:
        """What the device is: one of KINDS."""
        return self.set(frame, slot, kind=kind)

    def unreadable(self: _Track, frame: int, slot: SlotArg, hold: int = 1) -> _Track:
        """The pad is there but gives no sample for `hold` frames."""
        return self.tap(frame, slot, hold=hold, read="unreadable")

    def left_stick(self: _Track, frame: int, slot: SlotArg, x: int = 128, y: int = 128) -> _Track:
        """0 is left or up, 128 the middle, 255 right or down. With no position the stick is let go."""
        return self.set(frame, slot, lx=x, ly=y)

    def right_stick(self: _Track, frame: int, slot: SlotArg, x: int = 128, y: int = 128) -> _Track:
        return self.set(frame, slot, rx=x, ry=y)

    def left_trigger(self: _Track, frame: int, slot: SlotArg, value: int) -> _Track:
        """The analog trigger, 0 to 255. Its button is a bit of its own: set or tap that too when the pad has one."""
        return self.set(frame, slot, lt=value)

    def right_trigger(self: _Track, frame: int, slot: SlotArg, value: int) -> _Track:
        return self.set(frame, slot, rt=value)

    def pressure(self: _Track, frame: int, slot: SlotArg, pressures: Mapping[int, int]) -> _Track:
        """How hard buttons are pressed, as `{Button.SOUTH: 90}`. Buttons not named keep their pressure, and the button bits
        are not touched."""
        places = {_bit_number(button): value for button, value in pressures.items()}
        return self._change(
            frame, slot, lambda pad: replace(pad, pressure=tuple(places.get(i, old) for i, old in enumerate(pad.pressure)))
        )

    def axes(self: _Track, frame: int, slot: SlotArg, *values: int) -> _Track:
        """Every analog channel the device has, in the order of Axis: a wheel with two pedals has three."""
        return self.set(frame, slot, axes=values)

    def axis(self: _Track, frame: int, slot: SlotArg, channel: int, value: int) -> _Track:
        """One channel of a device whose channels an earlier `axes` gave."""
        Event(frame, 0, axes=(value,))

        def change(pad: Event) -> Event:
            if not 0 <= channel < len(pad.axes):
                raise ReplayError(f"frame {frame}, slot {pad.slot}: no axis {channel}, the device has {len(pad.axes)}")
            return replace(pad, axes=pad.axes[:channel] + (value,) + pad.axes[channel + 1 :])

        return self._change(frame, slot, change, check=False)

    def motion(
        self: _Track, frame: int, slot: SlotArg, acceleration: Sequence[int] = (0, 0, 0), turn: Sequence[int] = (0, 0, 0)
    ) -> _Track:
        """The motion sensor's x, y and z of each, held until the next call."""
        return self.set(frame, slot, motion=(*acceleration, *turn))

    def aim(self: _Track, frame: int, slot: SlotArg, x: int, y: int) -> _Track:
        """A light gun or pointer at 0 to 65535 from the top left of the screen."""
        return self.set(frame, slot, aim=(x, y))

    def aim_off(self: _Track, frame: int, slot: SlotArg) -> _Track:
        """The gun points away from the screen."""
        return self.set(frame, slot, aim=None)

    def mouse(self: _Track, frame: int, slot: SlotArg, dx: int = 0, dy: int = 0, wheel: int = 0, frames: int = 1) -> _Track:
        """The mouse moves by this much in each of `frames` frames."""
        for one in range(frame, frame + frames):
            self.set(one, slot, mouse=(dx, dy, wheel))
        return self

    def touch(self: _Track, frame: int, slot: SlotArg, *points: tuple[int, int]) -> _Track:
        """The fingers on the touch pad, 0 to 65535 each way. With none they are lifted."""
        return self.set(frame, slot, touch=points)

    def keys(self: _Track, frame: int, slot: SlotArg, *codes: int) -> _Track:
        """The keys down from `frame` on, as USB HID usage codes. For a key press, `tap(frame, slot, keys=[code])`."""
        return self.set(frame, slot, keys=codes)

    def switch(self: _Track, frame: int, slot: SlotArg, switches: int, hold: int = 1) -> _Track:
        """Press cabinet switches (`Switch.COIN`) for `hold` frames."""
        return self.tap(frame, slot, hold=hold, switches=switches)

    # ---- what it comes to

    @property
    def events(self) -> list[Event]:
        """The lines, by frame and then slot: one where a whole pad was given and one where something changes."""
        found = [event for slot in self._steps.keys() | self._holds.keys() for event in self._resolve(slot)]
        return sorted(found, key=lambda event: (event.frame, event.slot))

    @property
    def last_frame(self) -> int:
        return max((event.frame for event in self.events), default=0)

    def _checked(self, slot: SlotArg) -> list[int]:
        slots = _slots(slot)
        for one in slots:
            if one >= self.slots:
                raise ReplayError(f"slot {one} is out of range for {self.slots} slots")
        return slots

    def _change(self: _Track, frame: int, slot: SlotArg, change: _Change, check: bool = True) -> _Track:
        for one in self._checked(slot):
            pad = Event(frame, one, boot=self._boot)
            if check:
                change(pad)  # a value out of range is an error at this call, not when the file is written
            self._steps.setdefault(one, {}).setdefault(frame, _Step()).changes.append(change)
        return self

    def _resolve(self, slot: int) -> Iterator[Event]:
        steps = self._steps.get(slot, {})
        holds = self._holds.get(slot, [])
        rest = Event(0, slot, boot=self._boot)
        pad = written = replace(rest, connected=0)
        for frame in sorted({*steps, *(h.start for h in holds), *(h.end for h in holds)}):
            step = steps.get(frame, _Step())
            if step.whole:
                pad = step.whole
            if not pad.connected and (step.changes or any(h.start == frame for h in holds)):
                pad = rest
            for change in step.changes:
                pad = change(pad)
            shown = pad
            for h in holds:
                if h.start <= frame < h.end and shown.connected:
                    shown = h.change(shown)
            shown = replace(shown, frame=frame)
            if step.whole or shown != replace(written, frame=frame):
                yield shown
            written = replace(shown, mouse=(0, 0, 0))  # movement is over after its own frame
            pad = replace(pad, mouse=(0, 0, 0))


class Replay(PadTrack):
    """A replay under construction. `boot` is a track of its own, with the same methods, for the reads before frame 0 and
    inside cutscenes; its frames are the numbers of those reads."""

    def __init__(self, slots: int = DEFAULT_SLOTS) -> None:
        super().__init__(slots)
        self.boot = PadTrack(slots, boot=True)

    @classmethod
    def from_events(cls, events: Iterable[Event], slots: int = DEFAULT_SLOTS) -> "Replay":
        """A replay to go on from, such as one that `read_replay` gave: `set` and `tap` then change it."""
        made = cls(slots)
        for event in events:
            track = made.boot if event.boot else made
            for one in track._checked(event.slot):
                track._steps.setdefault(one, {})[event.frame] = _Step(event)
        return made

    @property
    def events(self) -> list[Event]:
        """Every line in file order: the boot lines, then the frames, by frame and then slot."""
        return self.boot.events + super().events

    @property
    def last_frame(self) -> int:
        """The frame of the last line that is not a boot line."""
        return max((event.frame for event in super().events), default=0)

    def text(self, header: str | None = HEADER) -> str:
        """The file's text, ending in a line break. `header` is written as a comment line first; None leaves it out."""
        lines = [] if header is None else [header if header.startswith("#") else f"# {header}"]
        lines.extend(event.line() for event in self.events)
        return "\n".join(lines) + "\n"

    def write(self, path: str | Path, header: str | None = HEADER) -> Path:
        """Write the file and return its path. An empty replay is refused: the reader would refuse the file."""
        if not self.events:
            raise ReplayError("a replay needs at least one event")
        target = Path(path)
        target.write_text(self.text(header), encoding="ascii", newline="\n")
        return target


def _scan(data: str | bytes, slots: int, max_events: int) -> Iterator[tuple[str, Event | None, int]]:
    """Each line's text, its event if it is one, and that event's number of fields."""
    if not 1 <= slots <= MAX_SLOTS:
        raise ReplayError(f"slots must be from 1 to {MAX_SLOTS}, got {slots}")
    raw = data.encode("utf-8", "surrogateescape") if isinstance(data, str) else bytes(data)
    lines = raw.split(b"\n")
    if lines[-1] == b"":
        lines.pop()  # the file ended with a line break (or was empty): no unfinished last line
    count = kind = 0
    last = {False: 0, True: 0}
    for number, chunk in enumerate(lines, start=1):
        if b"\0" in chunk:
            raise ReplayError("a NUL byte", number)
        chunk = chunk[:-1] if chunk.endswith(b"\r") else chunk
        if len(chunk) > MAX_LINE:
            raise ReplayError(f"a line over {MAX_LINE} bytes", number)
        text = chunk.decode("utf-8", "surrogateescape")
        try:
            found = read_line(text, slots)
        except ReplayError as error:
            raise ReplayError(str(error), number) from None
        if found is None:
            yield text, None, 0
            continue
        event, fields = found
        if kind and fields != kind:
            raise ReplayError("six-field and ten-field lines in one file", number)
        kind = fields
        if event.frame < last[event.boot]:
            raise ReplayError("boot polls go down" if event.boot else "frames go down", number)
        last[event.boot] = event.frame
        if count == max_events:
            raise ReplayError(f"more than {max_events} events", number)
        count += 1
        yield text, event, fields
    if not count:
        raise ReplayError("no events")


def parse_replay(
    data: str | bytes, *, slots: int = DEFAULT_SLOTS, max_events: int = DEFAULT_MAX_EVENTS
) -> list[Event]:
    """Read a replay as strictly as the C reader in pad-replay: the first bad line raises ReplayError (with its line
    number), so there is never a half replay. It takes ten-field lines and the six-field lines of the older format, one kind
    in a file. The events come in file order, boot lines among them with `boot` set."""
    return [event for _, event, _ in _scan(data, slots, max_events) if event]


def read_replay(path: str | Path, *, slots: int = DEFAULT_SLOTS, max_events: int = DEFAULT_MAX_EVENTS) -> list[Event]:
    """parse_replay on a file."""
    return parse_replay(Path(path).read_bytes(), slots=slots, max_events=max_events)


def controls_used(events: Iterable[Event]) -> list[str]:
    """The controls that are ever away from rest, by the names a line has for them, and `boot` when there are boot lines."""
    events = list(events)
    names = [control.token or control.name for control in CONTROLS if any(uses(event, control) for event in events)]
    return list(dict.fromkeys(names)) + (["boot"] if any(event.boot for event in events) else [])


def map_buttons(event: Event, buttons: Mapping[int, int]) -> tuple[Event, int]:
    """The event with its button bits, and the pressures of bits 0 to 15, moved to other bits by `{old: new}`, and the held
    or pressed bits that `buttons` does not name."""
    held = 0
    pressure = [0] * PRESSURES
    left = event.buttons | sum(1 << i for i, value in enumerate(event.pressure) if value)
    for old, new in buttons.items():
        if event.buttons & old:
            held |= int(new)
        values = [value for i, value in enumerate(event.pressure) if old >> i & 1 and value]
        if values:
            pressure[_bit_number(new)] = max(values)
        left &= ~int(old)
    return replace(event, buttons=held, pressure=tuple(pressure)), left


def convert_replay(
    data: str | bytes,
    *,
    slots: int = DEFAULT_SLOTS,
    max_events: int = DEFAULT_MAX_EVENTS,
    buttons: Mapping[int, int] | None = None,
) -> str:
    """A replay's text with every event as a ten-field line. Comments, blank lines and `event` lines stay where they are, but
    the old format's header becomes the new one. `buttons` moves the button bits, `{0x0008: Button.START}`; a held bit it does
    not name is an error, so none is lost."""
    lines = []
    for number, (text, event, _) in enumerate(_scan(data, slots, max_events), start=1):
        if event and buttons is not None:
            event, left = map_buttons(event, buttons)
            if left:
                raise ReplayError(f"no new bit is given for the held bits {left:#x}", number)
        lines.append(event.line() if event else HEADER if text.strip() == OLD_HEADER else text)
    return "\n".join(lines) + "\n"


def iter_state(events: Iterable[Event], frames: int, slots: int = DEFAULT_SLOTS) -> Iterator[list[Event | None]]:
    """For each frame 0..frames-1, every slot's last event at or before it (None before a slot's first event). Its mouse
    movement is there at its own frame only. Boot lines are not frames and are passed over."""
    pending = sorted((event for event in events if not event.boot), key=lambda e: e.frame)
    state: list[Event | None] = [None] * slots
    index = 0
    for frame in range(frames):
        while index < len(pending) and pending[index].frame <= frame:
            state[pending[index].slot] = pending[index]
            index += 1
        yield [
            replace(event, mouse=(0, 0, 0)) if event and event.frame != frame and any(event.mouse) else event
            for event in state
        ]
