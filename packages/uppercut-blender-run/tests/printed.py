"""Reading what a test script printed."""

from uppercut_blender_run.launcher import BlenderRun


def printed(run: BlenderRun, label: str) -> str:
    """The rest of the one line that starts with `label`."""
    lines: list[str] = [line for line in run.stdout.splitlines() if line.startswith(f"{label} ")]
    assert len(lines) == 1, run.stdout + run.stderr
    return lines[0].removeprefix(f"{label} ")
