"""The whole check of one project, in the order that lets each part see what it needs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from uppercut_godot_toolchain import own_user_folder

from .engine import CheckError, EngineReport, WarningLevel, import_errors, load_everything
from .files import ProjectFiles, import_findings, list_files, path_findings, uid_findings
from .findings import Finding

PROJECT_FILE: Final[str] = "project.godot"
THIRD_PARTY: Final[tuple[str, ...]] = ("addons",)
TIMEOUT_SECONDS: Final[float] = 600.0


@dataclass(frozen=True)
class CheckReport:
    """How much was looked at, and everything found."""

    scripts: int
    resources: int
    findings: tuple[Finding, ...]


def check_project(
    program: Path,
    project: Path,
    *,
    skipped: Sequence[str] = THIRD_PARTY,
    warnings: WarningLevel = "typed",
    timeout_seconds: float = TIMEOUT_SECONDS,
) -> CheckReport:
    """Checks the project in ``project`` with the Godot at ``program``.

    It imports the project where it is, as opening it in the editor would, so ``.godot`` and missing ``.uid`` files
    appear there. A project in which there is nothing to check raises ``CheckError``.
    """
    root: Path = project.absolute()
    if not (root / PROJECT_FILE).is_file():
        raise CheckError(f"{project} has no {PROJECT_FILE}")
    folders: list[str] = [folder.strip("/").removeprefix("./") for folder in skipped]
    files: ProjectFiles = list_files(root)
    findings: list[Finding] = [*uid_findings(files, folders), *path_findings(files, folders)]
    with own_user_folder(program) as environment:
        findings += import_errors(program, root, environment, timeout_seconds)
        findings += import_findings(list_files(root))
        loaded: EngineReport = load_everything(program, root, environment, skipped=folders, warnings=warnings, timeout_seconds=timeout_seconds)
    if loaded.scripts == 0 and loaded.resources == 0:
        raise CheckError(f"{project} has no script, scene or resource outside {', '.join(folders) or 'ignored folders'}, so nothing was checked")
    # A file that is not there makes the import and the start say the same.
    imported: set[str] = {finding.message for finding in findings if finding.kind == "import"}
    findings += [finding for finding in loaded.findings if finding.kind != "start" or finding.message not in imported]
    return CheckReport(loaded.scripts, loaded.resources, tuple(sorted(set(findings))))
