# uppercut-godot-check

Checks a Godot project with one command: it imports the project, compiles every script with type warnings as errors, loads every scene and resource, and follows every path and UID.

Godot itself says little when something is wrong. `--import` exits with 0 beside a script that does not parse, `--check-only` looks at one script at a time, and a reference to a missing file shows only when a player gets there. Nothing has to be added to the project.

## Install

```sh
uv tool install uppercut-godot-check
```

The command is `godot-check`. It needs Python 3.10 or later and Godot 4.5 or later, and uses [uppercut-godot-toolchain](../uppercut-godot-toolchain) to find Godot. `uv tool install uppercut-godot-toolchain` and `godot-toolchain install` get one.

## Use

```console
$ godot-check path/to/game
levels/first.tscn: missing-resource: res://levels/sky.png does not exist
player/enemy.gd.uid: orphan-uid-file: the file it belongs to is gone
player/player.gd: uncommitted-uid: it has no .uid file, so every computer makes up another UID for it
player/player.gd:5: warning: Variable "speed" has no static type.
godot-check: 1 script, 1 scene or resource, 4 findings
```

| Finding | What it is |
| --- | --- |
| `script` | A script that does not compile or cannot be read, or whose code fails while it or a resource that uses it is loaded |
| `warning` | A warning that counts as an error |
| `resource` | A scene or resource that does not load, for instance after a merge conflict |
| `missing-resource` | A file that a scene, a script, a shader, `project.godot` or `export_presets.cfg` names and that does not exist |
| `unknown-uid` | A `uid://` that no file has. Godot falls back to the path until the file moves |
| `orphan-uid-file`, `orphan-import-file` | A `.uid` or `.import` file whose file is gone |
| `uncommitted-uid` | A script or shader without its `.uid` file, in a project that keeps them |
| `duplicate-uid` | Two files with one UID, usually after one was copied |
| `import` | An asset Godot could not import, or an error it printed while importing |
| `start` | An error that was printed as the project started, most often by an autoload |

| Option | What it does |
| --- | --- |
| `--warnings typed` | The default. The project's own levels, and as errors in any case: `untyped_declaration`, `inferred_declaration`, `inference_on_variant`, `unsafe_call_argument`, `unsafe_cast`, `unsafe_method_access`, `unsafe_property_access` and `unsafe_void_return` |
| `--warnings project` | Only what the project's settings say |
| `--warnings all` | Every warning that is on is an error |
| `--skip FOLDER` | A folder whose scripts and resources are not yours, besides `addons` |
| `--addons` | Checks `res://addons` too, its warnings included |
| `--allow REGEX` | A finding, as it is printed, that is all right |
| `--godot PROGRAM`, `--version V` | Which Godot to use. The default is 4.7.2, from `$GODOT`, `PATH` or where godot-toolchain put it |
| `--timeout SECONDS` | The limit for each run of Godot, 600 by default |
| `--json` | Prints the counts and the findings as JSON |

| Exit code | Meaning |
| --- | --- |
| 0 | Clean |
| 1 | Something was found |
| 2 | The check could not be made, or there was nothing to check |

From Python: `uppercut_godot_check.check_project(program, folder)` returns the counts and the findings.

## Rules it keeps

- It answers clean only when the engine got through every file and wrote its report. A crash, a hang or an empty project is exit code 2.
- An error is reported once, in the script it is in.
- The project's settings are not changed. Warnings are turned into errors for the one run.
- Folders that are hidden or hold a `.gdignore` are left out, as Godot leaves them out.
- A path put together at run time is not judged, and neither is one that the same script asks about with an `exists` function.
- The runs have a `user://` folder of their own, so autoloads that save something do not touch yours.

## Limits

- It imports the project where it is, as opening the editor would. New `.uid` and `.import` files appear there, and `.godot` is written.
- It finds paths in scripts by reading them. A path in a string of several lines is missed.
- Autoloads start, as they do in every run of the project. One that needs a window or a network says so as a `start` finding: `--allow` it.
- It loads scenes but does not run them. For that there are tests.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/uppercut-godot-check
```

The tests check small projects, each with something wrong in it. They run the real engine and skip themselves when Godot 4.7.2 is not there; `uv run godot-toolchain install` gets it. With `REQUIRE_GODOT=1` a missing engine fails them. Tested with Godot 4.5.2, 4.6 and 4.7.2 on macOS (Apple silicon), and with 4.7.2 on Linux (arm64). The command was also used on Windows 11 (x64) with 4.7.2, where the tests do not run.

## License

MIT
