"""Counting from a census: only what a build proved, once each, at the size the census gives."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

import pytest

from uppercut_decomp_progress import (
    CensusColumns,
    Count,
    Progress,
    ProgressError,
    count_census,
    read_census,
    read_matched,
)

CENSUS: Final[str] = """unit,name,addr,size,part
game/main,main_loop,0x100000,900,game
game/main,main_init,0x100384,4,game
game/pad,pad_read,0x100388,120,game
sdk/libc,memcpy,0x100400,0x40,library
"""
COLUMNS: Final[CensusColumns] = CensusColumns(file="unit", group="part")


def saved(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def counted(tmp_path: Path, matched: str, columns: CensusColumns = COLUMNS) -> Progress:
    census: Path = saved(tmp_path / "census.csv", CENSUS)
    return count_census(read_census(census, columns), read_matched(saved(tmp_path / "matched.txt", matched)))


def test_counts_with_the_sizes_of_the_census(tmp_path: Path) -> None:
    progress: Progress = counted(tmp_path, "main_init\npad_read\n")
    assert progress.all.functions == Count(2, 4)
    assert progress.all.code_bytes == Count(124, 1088)
    assert progress.groups["game"].files == Count(1, 2)
    assert progress.groups["library"].functions == Count(0, 1)


def test_functions_that_only_exist_as_source_do_not_count(tmp_path: Path) -> None:
    """A counter that reads the source sees two functions here and calls them matched, at 64 bytes each."""
    source: Path = saved(tmp_path / "main.c", "void main_init(void) {\n}\nvoid main_loop(void) {\n    /* later */\n}\n")
    with pytest.raises(ProgressError, match="not a list of matched functions"):
        read_matched(source)
    nothing_proved: Progress = counted(tmp_path, "# no function matches yet\n")
    assert nothing_proved.all.functions == Count(0, 4)
    assert nothing_proved.all.code_bytes == Count(0, 1088)


def test_an_address_written_two_ways_is_one_function(tmp_path: Path) -> None:
    progress: Progress = counted(
        tmp_path, "0x00100388\n0x100388\n0X100384\n", CensusColumns(function="addr", file="unit")
    )
    assert progress.all.functions == Count(2, 4)
    assert progress.groups == {}


def test_a_name_that_is_not_in_the_census_is_refused(tmp_path: Path) -> None:
    names: str = "\n".join(f"helper_{number}" for number in range(7))
    with pytest.raises(ProgressError, match="not in the census: helper_0, .*helper_4 and 2 more"):
        counted(tmp_path, names)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("unit,name,size,part\n", "lists no functions"),
        ("name,size\nmain,4\n", "no column unit, part"),
        (CENSUS + "game/x,main_loop,0x200000,8,game\n", "main_loop is listed twice"),
        (CENSUS + "game/x,stub,0x200000,0,game\n", "a size above zero"),
        (CENSUS + "game/x,stub,0x200000,big,game\n", "'big' is not a size"),
        (CENSUS + "game/x,stub\n", "'' is not a size"),
        (CENSUS + 'game/x,stub,"0x200000,8,game\ngame/x,other,0x200008,8,game\n', "not a CSV file"),
    ],
)
def test_a_census_that_cannot_be_trusted(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ProgressError, match=message):
        read_census(saved(tmp_path / "census.csv", text), COLUMNS)


def test_matched_functions_from_csv_and_json(tmp_path: Path) -> None:
    ledger: Path = saved(tmp_path / "accepted.csv", "address,bytes\n0x10,8\n0x20,8\n\n0x10,8\n")
    assert read_matched(ledger, column="address") == {"0x10", "0x20"}
    plain: Path = saved(tmp_path / "list.json", '["main_init"]')
    assert read_matched(plain) == {"main_init"}
    build: Path = saved(tmp_path / "result.json", json.dumps({"identical": True, "linked": ["main_init"]}))
    assert read_matched(build, field="linked", requires=["identical"]) == {"main_init"}


def test_a_row_without_the_columns_that_are_read_is_not_left_out(tmp_path: Path) -> None:
    census: Path = saved(tmp_path / "census.csv", "unit,name,size\ngame/main,main_init,4\n , ,\ngame/pad,,\n")
    with pytest.raises(ProgressError, match="census.csv:4: '' is not a size"):
        read_census(census, CensusColumns())
    ledger: Path = saved(tmp_path / "matched.csv", "name,addr\nmain_init,0x10\n,0x20\n")
    with pytest.raises(ProgressError, match="matched.csv:3: a matched function without a name"):
        read_matched(ledger)


@pytest.mark.parametrize("name", ["list.txt", "list.csv", "list.json"])
def test_text_files_from_windows_programs(tmp_path: Path, name: str) -> None:
    text: str = {"list.txt": "main_init\n", "list.csv": "name\nmain_init\n", "list.json": '["main_init"]'}[name]
    path: Path = tmp_path / name
    path.write_text(text, encoding="utf-8-sig")
    assert read_matched(path) == {"main_init"}
    path.write_bytes(text.replace("init", "in\u00eft").encode("latin-1"))
    with pytest.raises(ProgressError, match="UTF-8"):
        read_matched(path)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('{"identical": false, "linked": ["main_init"]}', "identical is not true"),
        ('{"linked": ["main_init"]}', "identical is not true"),
        ('{"identical": true}', "linked is not a JSON list"),
        ('{"identical": true, "linked": [3]}', "is not a name"),
        ('["main_init"]', "not a JSON object"),
        ('{"identical": true, "lin', "is not JSON"),
    ],
)
def test_a_build_that_proves_nothing(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ProgressError, match=message):
        read_matched(saved(tmp_path / "result.json", text), field="linked", requires=["identical"])


def test_a_list_that_cannot_say_what_is_required(tmp_path: Path) -> None:
    with pytest.raises(ProgressError, match="cannot say whether identical is true"):
        read_matched(saved(tmp_path / "matched.txt", "main_init\n"), requires=["identical"])


@pytest.mark.parametrize(
    ("matched", "total", "percent"),
    [(0, 5, "0.00%"), (99_999, 100_000, "99.99%"), (5, 5, "100.00%"), (1, 3, "33.33%"), (0, 0, "0.00%")],
)
def test_a_percentage_is_rounded_down(matched: int, total: int, percent: str) -> None:
    assert Count(matched, total).percent == percent


def test_more_matched_than_there_is(tmp_path: Path) -> None:
    with pytest.raises(ProgressError, match="is not a count"):
        Count(6, 5)
