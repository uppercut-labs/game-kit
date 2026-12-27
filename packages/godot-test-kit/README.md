# godot-test-kit

A small test addon for Godot projects, and a runner whose exit code can be trusted.

GDScript prints an error and carries on, and Godot still exits with 0. So a home-made runner easily passes a test that died on its first line. Here a run fails when a test hits a script or engine error, checks nothing, waits for something that never comes or quits the game, and when no test ran at all.

Version 1.0.0. MIT licence.

## Install

Copy the folder `uppercut_test` from the release tag `godot-test-kit@1.0.0`, its `.uid` files included, to `addons/uppercut_test` in your project. [managed-copies](https://github.com/uppercut-labs/bash-kit/tree/main/packages/managed-copies) does that, and also tells you about newer versions and local edits:

```sh
managed-copies add uppercut_test uppercut-labs/game-kit packages/godot-test-kit/uppercut_test --version godot-test-kit@1.0.0 --to addons/uppercut_test
```

It needs Godot 4.5 or later. There is no plugin to switch on. Leave it out of your exports with `addons/uppercut_test/*` in the preset's exclude filter.

## Use

A test is a script named `test_*.gd` or `*_test.gd`, anywhere in the project:

```gdscript
extends TestCase


func test_damage_stops_at_zero() -> void:
	var player: Player = Player.new()
	player.take_damage(5)
	check_equal(player.health, 0, "health")
	player.free()


func test_negative_damage_is_refused() -> void:
	var player: Player = Player.new()
	expect_error("negative damage")
	player.take_damage(-1)
	check_equal(player.health, 3, "health")
	player.free()
```

```console
$ python3 addons/uppercut_test/run_tests.py
TESTS_STARTED
  ok   player/test_player.gd test_damage_stops_at_zero (0 ms)
ERROR: negative damage: -1
   ...
  ok   player/test_player.gd test_negative_damage_is_refused (0 ms)
TESTS_PASSED tests=2 checks=3
```

| In a test | What it does |
| --- | --- |
| `check(condition, message)` | Fails with `message` when `condition` is false |
| `check_equal(actual, expected, label)` | Compares two values. An int equals a float of the same size, and other values of different types are different |
| `check_near(actual, expected, tolerance, label)` | Compares two floats |
| `expect_error(text)` | Says that this test causes one error with `text` in it, and fails if it does not come |
| `tree` | The running `SceneTree`, for nodes and frames. A test may `await` |
| `full` | True with `--full`, for tests that can also run much longer |

| Option | What it does |
| --- | --- |
| `--only TEXT` | Runs the tests whose `file.gd test_name` contains `TEXT` |
| `--full` | Sets `full` |
| `--time-limit SECONDS` | How long one test may wait, 60 by default. 0 is no limit |
| `--timeout SECONDS` | How long the whole run may take, 900 by default |
| `--allow-error REGEX` | An error before the first test or after the last one that is all right, such as `resources still in use at exit` |
| `--no-import` | Skips the import, which takes a few seconds, when nothing was added since the last one |
| `--godot PROGRAM` | The Godot to use. Otherwise `$GODOT`, then `godot` or `godot4` on `PATH` |
| `--project DIR` | The project, when it is not the one the addon is in |

| Exit code | Meaning |
| --- | --- |
| 0 | At least one test ran, all passed, and the engine reported no other error |
| 1 | A test failed, or the run did not get to its end |
| 2 | The run could not start |

`run_tests.py` needs Python 3.9 or later and nothing else. Without Python, run `godot --headless --path . --script res://addons/uppercut_test/run_tests.gd` after an import, and accept it only if it exits with 0 and prints a line that starts with `TESTS_PASSED`.

## Rules it keeps

- Each test gets a new instance and starts at the same point of a frame. A test that counts physics frames otherwise passes or fails with the test before it.
- `addons`, hidden folders and folders with a `.gdignore` are left out. A test file that does not load, is no `TestCase` or has no test fails the run.
- `user://` is a new folder for each run, so a test never meets real saves.
- An abstract script that extends `TestCase` can hold tests for the scripts that extend it.

## Limits

- `TestCase` is a global class. A project that has one already gives up its own.
- Godot 4.5.0 sometimes crashes as an import ends on macOS, and the run then exits with 2. 4.5.2 does not.
- A test in an endless loop cannot be stopped alone. The whole run ends at `--timeout`.
- No mocks, no editor panel, no parallel runs. GUT and gdUnit4 have those.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/godot-test-kit
```

The tests run small projects with something wrong in them. They run the real engine and skip themselves when Godot 4.7.2 is not there; `uv run godot-toolchain install` gets it. With `REQUIRE_GODOT=1` a missing engine fails them. The installation test also needs `managed-copies` on the PATH or in `$MANAGED_COPIES`. Tested with Godot 4.5.2, 4.6 and 4.7.2 on macOS (Apple silicon), and with 4.7.2 on Linux (arm64) and Windows 11 (x64), where the suite itself does not run and the addon ran a real project's tests. `run_tests.py` is also run with Python 3.9.
