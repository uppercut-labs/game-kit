"""The part of the check that only the engine can do: import, compile every script, load every resource."""

from __future__ import annotations

import itertools
import json
import re
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, TypeAlias

from uppercut_godot_toolchain import GodotRun, error_lines, import_project, run_godot, run_problems

from .findings import Finding

WarningLevel: TypeAlias = Literal["project", "typed", "all"]

GATE: Final[Path] = Path(__file__).resolve().parent / "gate.gd"
REPORT_VARIABLE: Final[str] = "GODOT_CHECK_REPORT"
REQUEST_VARIABLE: Final[str] = "GODOT_CHECK_REQUEST"
# What makes GDScript's types hold: nothing untyped, nothing only inferred, nothing called on a guess.
TYPED_WARNINGS: Final[tuple[str, ...]] = (
    "untyped_declaration",
    "inferred_declaration",
    "inference_on_variant",
    "unsafe_call_argument",
    "unsafe_cast",
    "unsafe_method_access",
    "unsafe_property_access",
    "unsafe_void_return",
)
PARSE_PREFIX: Final[str] = "Parse Error: "
WARNING_ENDING: Final[str] = " (Warning treated as error.)"
RESOURCE_PATH: Final[str] = "res://"
# What gate.gd prints around its own work, each on a line of its own.
LOADING_LINE: Final[str] = "GODOT_CHECK_LOADING"
LOADED_LINE: Final[str] = "GODOT_CHECK_LOADED"
END_LINE: Final[str] = "GODOT_CHECK_END"
# Where an error happened, on the indented lines below it: "at: _ready (res://boot.gd:6)".
ERROR_PLACE: Final[re.Pattern[str]] = re.compile(r"\((res://[^)]+):(\d+)\)")
SHOWN_LINES: Final[int] = 15
COMPILE_NOISE: Final[tuple[str, ...]] = ("Compile Error: Failed to compile depended scripts", "Failed to load script")
# Errors in the text of a script. They are reported for that script, not for whatever used it.
COMPILE_ERRORS: Final[tuple[str, ...]] = (PARSE_PREFIX, "Compile Error: ", "Failed to load script")
# The import has said this already, as "Failed to create an autoload".
NO_AUTOLOAD: Final[str] = "Failed to instantiate an autoload"


class CheckError(Exception):
    """The check could not be made, which is not the same as a project with nothing wrong."""


@dataclass(frozen=True)
class EngineReport:
    """What the engine looked at, and what was wrong with it."""

    scripts: int
    resources: int
    findings: tuple[Finding, ...]


def import_errors(program: Path, project: Path, environment: Mapping[str, str], timeout_seconds: float) -> list[Finding]:
    """Imports the project, which every later step needs, and returns what went wrong."""
    run: GodotRun = import_project(program, project, environment=environment, timeout_seconds=timeout_seconds)
    if run.timed_out:
        raise CheckError("the import was stopped at the time limit")
    return [Finding("", 0, "import", problem.removeprefix("ERROR: ")) for problem in run_problems(run)]


def _list(value: object, name: str) -> list[object]:
    if not isinstance(value, list):
        raise CheckError(f"the engine's report has no list of {name}")
    return value


def _record(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise CheckError("the engine's report is not made of records")
    return {str(key): item for key, item in value.items()}


def _script_finding(path: str, line: object, text: str) -> Finding:
    number: int = int(line) if isinstance(line, (int, float)) else 0
    message: str = text.removeprefix(PARSE_PREFIX)
    if message.endswith(WARNING_ENDING):
        return Finding(path, number, "warning", message.removesuffix(WARNING_ENDING))
    return Finding(path, number, "script", message)


def _script_findings(records: Sequence[dict[str, object]]) -> Iterator[Finding]:
    """An error is reported for the script it is in, once, however many others use that script."""
    explained: set[str] = set()
    for record in records:
        for item in _list(record.get("errors"), "errors"):
            error: dict[str, object] = _record(item)
            place: str = str(error.get("file"))
            text: str = str(error.get("text"))
            if place.startswith(RESOURCE_PATH) and not text.startswith(COMPILE_NOISE):
                explained.add(place)
                yield _script_finding(place.removeprefix(RESOURCE_PATH), error.get("line"), text)
    for record in records:
        path: str = str(record.get("path"))
        if record.get("loaded") is not True and path not in explained:
            messages: list[str] = [str(_record(item).get("text")) for item in _list(record.get("errors"), "errors")]
            yield Finding(path.removeprefix(RESOURCE_PATH), 0, "script", messages[0] if messages else "it does not load")


def _is_skipped(path: str, skipped: Sequence[str]) -> bool:
    return any(path.startswith(f"{folder}/") for folder in skipped)


def _start_findings(output: str, skipped: Sequence[str]) -> Iterator[Finding]:
    """Errors printed before and after the loading: the project's autoloads start in this run as in any other."""
    lines: list[str] = output.splitlines()
    is_loading: bool = False
    for number, line in enumerate(lines):
        if line == END_LINE:
            return
        if line in (LOADING_LINE, LOADED_LINE):
            is_loading = line == LOADING_LINE
        if is_loading or not error_lines(line):
            continue
        text: str = line.partition("ERROR: ")[2]
        below: list[str] = list(itertools.takewhile(lambda follower: follower.startswith(" "), lines[number + 1 :]))
        place: re.Match[str] | None = next((found for follower in below if (found := ERROR_PLACE.search(follower))), None)
        path: str = "" if place is None else place.group(1).removeprefix(RESOURCE_PATH)
        if not text.startswith((*COMPILE_ERRORS, NO_AUTOLOAD)) and not _is_skipped(path, skipped):
            yield Finding(path, 0 if place is None else int(place.group(2)), "start", text)


def _resource_findings(record: dict[str, object], skipped: Sequence[str]) -> Iterator[Finding]:
    path: str = str(record.get("path")).removeprefix(RESOURCE_PATH)
    is_explained: bool = False
    for item in _list(record.get("references"), "references"):
        reference: dict[str, object] = _record(item)
        uid: str = str(reference.get("uid"))
        target: str = str(reference.get("path"))
        if reference.get("uid_known") is True or (not uid and reference.get("path_exists") is True):
            continue
        is_explained = True
        if reference.get("path_exists") is True:
            yield Finding(path, 0, "unknown-uid", f"no file has {uid}, which it uses for {target}")
        else:
            yield Finding(path, 0, "missing-resource", f"{target or uid} does not exist")
    if is_explained:
        return
    errors: list[dict[str, object]] = [_record(item) for item in _list(record.get("errors"), "errors")]
    for error in errors:
        # The code of a script ran while the resource was loaded, such as the setter of one of its values, and it failed.
        place: str = str(error.get("file"))
        text: str = str(error.get("text"))
        script: str = place.removeprefix(RESOURCE_PATH)
        if script != place and not text.startswith(COMPILE_ERRORS) and not text.endswith(WARNING_ENDING) and not _is_skipped(script, skipped):
            yield _script_finding(script, error.get("line"), text)
    messages: list[str] = [str(error.get("text")) for error in errors if not str(error.get("file")).startswith(RESOURCE_PATH)]
    if messages or record.get("loaded") is not True:
        yield Finding(path, 0, "resource", messages[0].removeprefix(PARSE_PREFIX) if messages else "it does not load")


def load_everything(
    program: Path,
    project: Path,
    environment: Mapping[str, str],
    *,
    skipped: Sequence[str],
    warnings: WarningLevel,
    timeout_seconds: float,
) -> EngineReport:
    """Loads every script and resource outside ``skipped`` in one run of the engine."""
    request: dict[str, object] = {
        "skipped": list(skipped),
        "promoted": [] if warnings == "project" else list(TYPED_WARNINGS),
        "promote_all": warnings == "all",
    }
    with tempfile.TemporaryDirectory(prefix="godot-check-") as scratch:
        report: Path = Path(scratch) / "report.json"
        run: GodotRun = run_godot(
            program,
            ["--script", str(GATE)],
            project=project,
            headless=True,
            environment={**environment, REPORT_VARIABLE: str(report), REQUEST_VARIABLE: json.dumps(request)},
            timeout_seconds=timeout_seconds,
        )
        if run.exit_code != 0 or not report.is_file():
            reason: str = "was stopped at the time limit" if run.timed_out else f"exited with {run.exit_code} and left no report"
            last: str = "\n".join(run.output.splitlines()[-SHOWN_LINES:])
            raise CheckError(f"Godot {reason}. Its last lines:\n{last}")
        content: dict[str, object] = _record(json.loads(report.read_text(encoding="utf-8")))
    scripts: list[dict[str, object]] = [_record(item) for item in _list(content.get("scripts"), "scripts")]
    resources: list[dict[str, object]] = [_record(item) for item in _list(content.get("resources"), "resources")]
    findings: list[Finding] = [*_script_findings(scripts), *_start_findings(run.output, skipped)]
    for record in resources:
        findings += _resource_findings(record, skipped)
    return EngineReport(len(scripts), len(resources), tuple(findings))
