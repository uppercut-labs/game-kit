"""Build, check and convert controller replay files and capture scripts for game ports, and export a replay as a Dolphin DTM."""

from ._buttons import DEFAULT_BUTTONS, ButtonTable
from ._capture import CaptureError, CaptureScript
from ._controls import (
    CONTROLS,
    DEFAULT_MAX_EVENTS,
    DEFAULT_SLOTS,
    KINDS,
    MAX_LINE,
    MAX_SLOTS,
    NEUTRAL,
    Axis,
    Button,
    Control,
    Switch,
)
from ._dtm import DtmBuilder, DtmError, GCButton, dtm_header, gc_pad, replay_to_dtm
from ._event import Event, ReplayError, get_control
from ._replay import (
    HEADER,
    PadTrack,
    Replay,
    controls_used,
    convert_replay,
    iter_state,
    parse_replay,
    read_replay,
)
from .cli import main

__all__ = [
    "Axis",
    "Button",
    "ButtonTable",
    "CONTROLS",
    "CaptureError",
    "CaptureScript",
    "Control",
    "DEFAULT_BUTTONS",
    "DEFAULT_MAX_EVENTS",
    "DEFAULT_SLOTS",
    "DtmBuilder",
    "DtmError",
    "Event",
    "GCButton",
    "HEADER",
    "KINDS",
    "MAX_LINE",
    "MAX_SLOTS",
    "NEUTRAL",
    "PadTrack",
    "Replay",
    "ReplayError",
    "Switch",
    "controls_used",
    "convert_replay",
    "dtm_header",
    "gc_pad",
    "get_control",
    "iter_state",
    "main",
    "parse_replay",
    "read_replay",
    "replay_to_dtm",
]
__version__ = "2.0.0"
