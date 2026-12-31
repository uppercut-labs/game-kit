"""This package against pad-replay's C code, when the C package is beside this one and a C compiler exists: the same table of
controls, the same refusals, and files passed from one to the other byte for byte. Skipped in an sdist, where neither is
there."""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from replay_cases import INVALID, PLAYBACK, edge_events
from uppercut_pad_replay_tools import (
    CONTROLS,
    DEFAULT_BUTTONS,
    DEFAULT_MAX_EVENTS,
    DEFAULT_SLOTS,
    KINDS,
    MAX_LINE,
    MAX_SLOTS,
    Button,
    Event,
    Replay,
    ReplayError,
    Switch,
    iter_state,
    parse_replay,
)

C_PACKAGE = Path(__file__).resolve().parents[2] / "pad-replay"
COMPILER = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")

pytestmark = pytest.mark.skipif(
    not (C_PACKAGE / "src" / "padr.c").exists() or not COMPILER, reason="needs pad-replay beside this package and a C compiler"
)


@pytest.fixture(scope="module")
def tool(tmp_path_factory):
    """pad-replay's own coverage test, which can also print the table and copy a replay."""
    exe = tmp_path_factory.mktemp("c-reader") / "tool"
    sources = [*sorted((C_PACKAGE / "src").glob("*.c")), C_PACKAGE / "tests" / "padr_coverage_test.c"]
    subprocess.run([COMPILER, "-std=c11", "-I", C_PACKAGE / "include", *sources, "-o", exe], check=True)
    return exe


def run(tool, *arguments):
    return subprocess.run([tool, *arguments], capture_output=True, text=True, check=True).stdout.splitlines()


def test_both_packages_have_the_same_table(tool):
    ours = [
        f"{c.name} {c.token or '-'} {c.count} {c.lowest} {c.rest} {c.highest}" for c in CONTROLS
    ]
    ours += [f"button {DEFAULT_BUTTONS.names(button)} {int(button)}" for button in Button]
    ours += [f"kind {kind}" for kind in KINDS]
    ours += [f"limits {MAX_LINE} {MAX_SLOTS} {DEFAULT_SLOTS} {DEFAULT_MAX_EVENTS}"]
    assert run(tool, "--table") == ours


def lines_of(events):
    """The file a recorder writes for these events: a line for each pad when it is first seen and when it changes."""
    lines = []
    for boot in (True, False):
        track = [replace(event, boot=False) for event in events if event.boot == boot]
        written = {}
        for frame, state in enumerate(iter_state(track, max((event.frame for event in track), default=-1) + 1)):
            for slot, event in enumerate(state):
                pad = replace(event or Event(0, slot, connected=0), frame=frame, boot=boot)
                if slot not in written or pad != replace(written[slot], frame=frame):
                    lines.append(pad.line())
                    written[slot] = replace(pad, mouse=(0, 0, 0))
    return "".join(line + "\n" for line in lines).encode()


def pass_through(tool, folder, text):
    """Python's text, read and played by C, recorded by C, and what came out."""
    source, target = folder / "python.input", folder / "c.input"
    source.write_bytes(text.encode())
    status = run(tool, "--copy", source, target)
    assert status[0].startswith("OK"), status
    return target.read_bytes()


def test_every_edge_value_goes_there_and_back_byte_for_byte(tool, tmp_path):
    events = [event for _, _, _, event in edge_events()]
    for boot in (False, True):
        track = [replace(event, boot=boot) for event in events]
        text = "\n".join(event.line() for event in track) + "\n"
        came_back = pass_through(tool, tmp_path, text)
        assert came_back == lines_of(track)
        read_back = parse_replay(came_back)
        assert "".join(event.line() + "\n" for event in read_back).encode() == came_back
        # every pad that went in came out, wherever a recorder left out one that was in that state already
        assert {replace(e, frame=0, slot=0) for e in track} <= {replace(e, frame=0, slot=0) for e in read_back}
        assert pass_through(tool, tmp_path, came_back.decode()) == came_back


def test_a_built_replay_plays_the_same_in_both(tool, tmp_path):
    replay = Replay().event(0, 0).event(0, 1, connected=0).left_stick(1, 0, 9, 8).tap(3, 0, 0x4080, rt=77)
    replay.event(5, 2, 1, 7, 250, kind="wheel", axes=(32768, 0, 0)).mouse(5, 0, dx=-3, frames=2).unreadable(6, 2)
    replay.touch(6, 3, (1, 2)).keys(7, 4, 0xE0, 4).switch(7, 0, Switch.COIN).disconnect(8, 2)
    replay.boot.tap(0, 0, Button.START).set(1, 1, aim=(5, 6))
    assert pass_through(tool, tmp_path, replay.text()) == lines_of(replay.events)


def test_the_older_line_reads_the_same_in_both(tool, tmp_path):
    assert pass_through(tool, tmp_path, PLAYBACK) == lines_of(parse_replay(PLAYBACK))


def test_both_readers_refuse_the_same_files(tool, tmp_path):
    path = tmp_path / "bad.input"
    cases = [(label, contents.encode()) for label, contents in INVALID]
    cases.append(("a NUL byte", b"0 0 0008 0 255 1\0junk\n"))
    cases.append(("a long line", b"0 0 0008 0 255 1".ljust(512) + b"\n"))
    for label, contents in cases:
        path.write_bytes(contents)
        with pytest.raises(ReplayError) as info:
            parse_replay(contents)
        (status,) = run(tool, "--copy", path, tmp_path / "none.input")
        assert status.startswith("REFUSED") and status.endswith(f"line {info.value.line}"), (label, status)


def test_both_readers_accept_the_same_long_line(tool, tmp_path):
    text = "0 0 0008 0 255 1".ljust(511) + "\r\n# caf\u00e9\n"
    assert pass_through(tool, tmp_path, text) == lines_of(parse_replay(text))
