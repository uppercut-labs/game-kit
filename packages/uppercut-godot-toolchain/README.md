# uppercut-godot-toolchain

Gets a pinned Godot onto a computer with its hash checked, finds one that is already there, and runs a project with a `user://` folder of its own and a result that can be trusted.

It is one command for Linux, macOS and Windows, with nothing to install but Python 3.10 or later. The same functions can be imported.

To render a scene to video and check the frames, see [uppercut-godot-render](../uppercut-godot-render).

## Install

```sh
uv tool install uppercut-godot-toolchain
```

`pip install uppercut-godot-toolchain` works too, and gives a program the functions. The command is `godot-toolchain`.

## Use

```console
$ godot-toolchain install --templates linux/x86_64,web --link ~/.local/bin/godot
godot-toolchain: getting Godot 4.7.2-stable
godot-toolchain: export templates are in /home/ada/.local/share/godot/export_templates/4.7.2.stable
/home/ada/.local/share/godot-toolchain/4.7.2-stable/Godot_v4.7.2-stable_linux.x86_64
```

Only the path goes to standard output, so a script can write `GODOT="$(godot-toolchain install)"`. A second run downloads nothing.

```sh
# two players on one computer, each with their own saves and settings
godot-toolchain run --user-folder .godot/player-1 &
godot-toolchain run --user-folder .godot/player-2

# a check that must reach its last line, with no error on the way, in a folder that is deleted afterwards
godot-toolchain run --headless --own-user-folder --import --marker SMOKE_PASSED --timeout 120 -- --script res://tests/smoke.gd
```

| Command | What it does |
| --- | --- |
| `install` | Prints the path of a Godot of that version. Downloads it when there is none |
| `find` | Prints the path of an installed one: `--godot`, `$GODOT`, `PATH`, what `install` put here, and on a Mac the two Applications folders |
| `run` | Runs a project. What follows `--` goes to Godot |

| Option | For | What it does |
| --- | --- | --- |
| `--version V` | all | The release, such as `4.7.2` or `4.8-beta1`. The default is 4.7.2 |
| `--templates LIST` | `install` | Export templates too: `android`, `ios`, `linux`, `macos`, `web`, `windows`, one of them with a part of its files' names such as `linux/x86_64`, or `all` |
| `--dir DIR` | `install` | Installs the editor below this folder, even if there is one elsewhere |
| `--link FILE` | `install` | Makes a link to the program. Only another link is ever replaced |
| `--godot PROGRAM` | `find`, `run` | The Godot to use. It has to be the right version |
| `--project DIR` | `run` | The folder with `project.godot`. The default is the current one |
| `--headless` | `run` | Runs without a window |
| `--import` | `run` | Imports the project first if that was never done |
| `--own-user-folder` | `run` | A new folder for `user://` and the editor's settings, deleted afterwards |
| `--user-folder DIR` | `run` | The same in a folder that stays |
| `--timeout SECONDS` | `run` | Stops the run, and what it started, after this long |
| `--marker TEXT` | `run` | Fails unless a line starts with `TEXT` and no error line was printed |
| `--no-errors` | `run` | Fails when an error line was printed |
| `--allow-error REGEX` | `run` | An error line that is all right |

| Exit code | Meaning |
| --- | --- |
| 0 | Done |
| 1 | No: a wrong hash, no such Godot here, or a run that did not prove what it had to |
| 2 | Wrong use, or something in the way |
| 3 | A download failed |

`run` without `--marker` or `--no-errors` exits with Godot's own code.

From Python, `from uppercut_godot_toolchain import` any of `find_godot`, `install_editor`, `install_templates`, `own_user_folder`, `import_project`, `run_godot` and `run_problems`.

## Rules it keeps

- The hashes of 4.7.2 are in the package. Another version is checked against the `SHA512-SUMS.txt` of its own release. A file with another hash is deleted.
- An editor's folder appears only once everything is in it, so an install that was interrupted never passes for one.
- The template archive is one download of 1.3 GB whatever is asked for. Only the files asked for are unpacked, and a later `--templates` adds to them.
- A Godot that somebody named, with `--godot` or `$GODOT`, is used or refused. It is never passed over for another.
- Godot can exit with 0 after a script error, and when a script was cut short. That is why `run` can ask for a marker.
- A run with its own folder leaves a shared adb server alone, which Godot otherwise stops when an editor run ends. The installed export templates stay in reach.

## Limits

- An editor or template archive is trusted because it matches the hash. Nothing checks a signature.
- On a Mac Godot has no variable for its folder, so a run with its own folder gets another `HOME`.
- On Windows the link to the export templates needs developer mode or an administrator. Without it, exports do not work in a run with its own folder.
- No .NET builds of Godot, and no virtual display. For a rendered run on a Linux server, start it with `xvfb-run`.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/uppercut-godot-toolchain
```

The tests install from a release server on the same computer. The ones that run the real engine skip themselves when Godot 4.7.2 is not there; `uv run godot-toolchain install` gets it. With `REQUIRE_GODOT=1` a missing engine fails them. Tested with Godot 4.5.2, 4.6 and 4.7.2 on macOS (Apple silicon), and with 4.7.2 on Linux (arm64). On Windows 11 (x64) the commands `install`, `find` and `run` were used with 4.7.2, and the tests, which need a POSIX shell, do not run.

## License

MIT
