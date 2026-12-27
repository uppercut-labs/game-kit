# uppercut-decomp-progress

Counts the functions, code bytes and files that a matching decompilation has proved, and keeps its progress file and badge true. The counts come from an [objdiff](https://github.com/encounter/objdiff) report, or from a census (a table of every function in the original program) and the list of functions a verified build linked.

It never counts source code. A function counts when a build proved it, once, at the size the census gives it.

## Install

```sh
pip install uppercut-decomp-progress
```

Python 3.10 or later, no dependencies. The command is `decomp-progress`. To compile functions and compare them with the original in a PlayStation 2 project, see [uppercut-ps2-match](../uppercut-ps2-match).

## Use

From a census:

```console
$ cat census.csv
unit,name,size,part
game/main,main_loop,900,game
game/main,main_init,4,game
game/pad,pad_read,120,game
sdk/libc,memcpy,64,library
$ cat result.json
{"identical": true, "linked": ["main_init", "pad_read"]}
$ decomp-progress census census.csv --file-column unit --group-column part \
    --matched result.json --matched-field linked --requires identical \
    --out progress.json --badge badge.json --badge-group game --badge-label "game code"
all: functions 2/4 (50.00%), bytes 124/1,088 (11.39%), files 1/3 (33.33%)
game: functions 2/3 (66.66%), bytes 124/1,024 (12.10%), files 1/2 (50.00%)
library: functions 0/1 (0.00%), bytes 0/64 (0.00%), files 0/1 (0.00%)
```

From the report that `objdiff-cli report generate` writes:

```console
$ decomp-progress objdiff report.json --markdown
| Part | Functions | Code bytes | Files |
| --- | ---: | ---: | ---: |
| all | 3/6 (50.00%) | 37/81 (45.67%) | 1/3 (33.33%) |
| game | 3/4 (75.00%) | 37/52 (71.15%) | 1/2 (50.00%) |
| library | 0/2 (0.00%) | 0/29 (0.00%) | 0/1 (0.00%) |
```

Commit `progress.json` and `badge.json`, and run the same command with `--check` in CI. It fails when one of them no longer says what the report or the census says. [shields.io](https://shields.io/badges/endpoint-badge) draws the badge from the address of `badge.json`.

## Options

| Option | What it does |
| --- | --- |
| `--out FILE` | Writes the counts as JSON, for the whole program and for each group |
| `--badge FILE`, `--badge-label TEXT`, `--badge-group GROUP` | Writes a badge with the share of code bytes that match, of everything or of one group |
| `--markdown` | Prints a table, for example for a CI summary |
| `--check` | Writes nothing, and exits 1 when a file is missing or out of date |

For `census`:

| Option | What it does |
| --- | --- |
| `--matched FILE` | The functions a build proved: a `.csv`, a `.txt` with one a line, or a `.json` list |
| `--id-column`, `--size-column` | What names a function, and its bytes. Default: `name` and `size`. An address works as a name |
| `--file-column`, `--group-column` | The source file, and the group it is counted in as well |
| `--matched-column` | The column of a `.csv` list. Default: the same as `--id-column` |
| `--matched-field`, `--requires` | For a JSON object: where the list is, and a field that must be `true`, such as one that says the build was identical |

| Exit code | Meaning |
| --- | --- |
| 0 | Counted, and with `--check` every file is current |
| 1 | `--check` found a file that is missing or out of date |
| 2 | There is no honest count: a file is missing or damaged, or a rule below was broken |

From Python, `read_census`, `read_matched` and `count_census`, or `read_objdiff_report`, return the counts as a `Progress`. `progress_json`, `badge_json`, `summary_text` and `summary_markdown` turn one into text.

## Rules it keeps

- A list of matched functions must be a list. A `.c` file is refused.
- A matched function that the census does not have is an error, and so is a census that is empty, lists a function twice or gives one no size. Only a row where every cell is empty is left out.
- The census is not taken as the list of matched functions, and `--out` and `--badge` never write over a file the counts come from.
- `0x00100008` and `0x100008` are the same function, and a function listed as matched twice counts once.
- Percentages are rounded down. 99.996% shows as 99.99%, and 100.00% means nothing is left.
- objdiff leaves zeros out of its report and writes byte counts as text. Both are read as the numbers they are.
- A file counts when all its functions match. From an objdiff report it is the units that the project marked complete.

## Limits

- It counts and does not compare code. The list or the report is only as good as the build that made it.
- Data is not counted.
- It does not tell whether the source changed after the report was made.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/uppercut-decomp-progress
```

`tests/objdiff-report.json` was written by objdiff-cli 3.8.3 from small C files made for the tests. Tested on macOS (Apple silicon) and Linux (arm64), and on Windows 11 (x64).

## License

MIT
