"""Reading objdiff's report, and the command line. ``objdiff-report.json`` was written by objdiff-cli 3.8.3 from two
small C files compiled for these tests: in one of them a constant was changed, and a third unit has no source yet."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

import pytest

from uppercut_decomp_progress import Count, Progress, ProgressError, badge_json, read_objdiff_report
from uppercut_decomp_progress.cli import main

REPORT: Final[Path] = Path(__file__).parent / "objdiff-report.json"


def test_counts_of_a_real_report() -> None:
    progress: Progress = read_objdiff_report(REPORT)
    assert (progress.all.functions, progress.all.code_bytes, progress.all.files) == (
        Count(3, 6),
        Count(37, 81),
        Count(1, 3),
    )
    assert progress.groups["game"].functions == Count(3, 4)


def test_objdiff_leaves_zeros_out() -> None:
    assert "matched_code" not in REPORT.read_text(encoding="utf-8").split('"name": "Library"')[1]
    assert read_objdiff_report(REPORT).groups["library"].code_bytes == Count(0, 29)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{}", "is not an objdiff report"),
        ('{"measures": {}}', "measured no code"),
        ('{"measures": {"total_code": "8", "matched_code": "9", "total_functions": 1}}', "9 matched of 8"),
        ('{"measures": {"total_code": "8.5", "total_functions": 1}}', "not a whole number"),
        ('{"measures": {"total_code": "8", "total_functions": true}}', "not a whole number"),
        ("[", "is not JSON"),
        ("[" * 200_000, "is not JSON"),
    ],
)
def test_a_report_that_cannot_be_counted(tmp_path: Path, text: str, message: str) -> None:
    report: Path = tmp_path / "report.json"
    report.write_text(text, encoding="utf-8")
    with pytest.raises(ProgressError, match=message):
        read_objdiff_report(report)


def test_badge_of_a_group() -> None:
    badge: str = badge_json(read_objdiff_report(REPORT).part("game"), "game code")
    assert json.loads(badge) == {"schemaVersion": 1, "label": "game code", "message": "71.15%", "color": "yellow"}


def test_write_then_check_then_edit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out: Path = tmp_path / "progress.json"
    badge: Path = tmp_path / "badge.json"
    command: list[str] = ["objdiff", str(REPORT), "--out", str(out), "--badge", str(badge), "--badge-group", "game"]
    assert main([*command, "--check"]) == 1
    assert "progress.json is out of date" in capsys.readouterr().err
    assert not out.exists()

    assert main(command) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["all"]["functions"] == {"matched": 3, "total": 6}
    assert main([*command, "--check"]) == 0
    out.write_bytes(out.read_bytes().replace(b"\n", b"\r\n"))
    assert main([*command, "--check"]) == 0

    badge.write_text(badge.read_text(encoding="utf-8").replace("71.15", "99.15"), encoding="utf-8")
    assert main([*command, "--check"]) == 1
    assert "99.15" in badge.read_text(encoding="utf-8")


def test_census_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    census: Path = tmp_path / "census.csv"
    census.write_text("entry,bytes,part\n0x10,40,game\n0x40,24,library\n", encoding="utf-8")
    result: Path = tmp_path / "result.json"
    result.write_text('{"identical": true, "linked": ["0x10"]}', encoding="utf-8")
    command: list[str] = ["census", str(census), "--id-column", "entry", "--size-column", "bytes"]
    command += ["--group-column", "part", "--matched", str(result), "--matched-field", "linked"]
    assert main([*command, "--requires", "identical", "--markdown"]) == 0
    assert "| all | 1/2 (50.00%) | 40/64 (62.50%) | none |" in capsys.readouterr().out
    assert main([*command, "--requires", "signed"]) == 2
    assert "signed is not true" in capsys.readouterr().err


def test_missing_files_and_groups(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["objdiff", str(tmp_path / "none.json")]) == 2
    assert "none.json: No such file" in capsys.readouterr().err
    badge: Path = tmp_path / "badge.json"
    assert main(["objdiff", str(REPORT), "--badge", str(badge), "--badge-group", "music"]) == 2
    assert "the groups are game, library" in capsys.readouterr().err
    assert not badge.exists()


def test_one_file_for_two_things_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    census: Path = tmp_path / "census.csv"
    matched: Path = tmp_path / "matched.txt"
    census.write_text("name,size\nmain_init,4\n", encoding="utf-8")
    matched.write_text("main_init\n", encoding="utf-8")
    command: list[str] = ["census", str(census), "--matched"]
    for option in ("--out", "--badge"):
        for source in (census, matched):
            assert main([*command, str(matched), option, str(source)]) == 2
            assert "is what the counts are read from" in capsys.readouterr().err
    assert matched.read_text(encoding="utf-8") == "main_init\n"
    both: str = str(tmp_path / "progress.json")
    assert main([*command, str(matched), "--out", both, "--badge", both]) == 2
    assert "--out and --badge both name" in capsys.readouterr().err
    assert main([*command, str(census)]) == 2
    assert "names the census itself" in capsys.readouterr().err


def test_a_group_with_a_bar_in_its_name_stays_in_its_cell(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    census: Path = tmp_path / "census.csv"
    matched: Path = tmp_path / "matched.txt"
    census.write_text("name,size,part\nmain_init,4,a|b\n", encoding="utf-8")
    matched.write_text("main_init\n", encoding="utf-8")
    assert main(["census", str(census), "--matched", str(matched), "--group-column", "part", "--markdown"]) == 0
    assert "| a\\|b | 1/1" in capsys.readouterr().out


def test_a_check_of_nothing_is_refused() -> None:
    with pytest.raises(SystemExit) as stop:
        main(["objdiff", str(REPORT), "--check"])
    assert stop.value.code == 2
