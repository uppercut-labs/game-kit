# godot-safe-file

Saves for Godot games that are written whole or not at all, with the save before them kept as a backup, and a version.

A plain `FileAccess` or `ConfigFile.save()` writes over the live file, so a crash or a full disk in the middle loses the save. Writing beside it and renaming is not enough either: the write can fail without a word, and on Windows Godot deletes the old file before it moves the new one.

Version 1.0.0. MIT licence.

## Install

Copy the folder `uppercut_safe_file` from the release tag `godot-safe-file@1.0.0`, its `.uid` files included, to `addons/uppercut_safe_file` in your project. [managed-copies](https://github.com/uppercut-labs/bash-kit/tree/main/packages/managed-copies) does that, and also tells you about newer versions and local edits:

```sh
managed-copies add uppercut_safe_file uppercut-labs/game-kit packages/godot-safe-file/uppercut_safe_file --version godot-safe-file@1.0.0 --to addons/uppercut_safe_file
```

There is no plugin to switch on. It needs Godot 4.5 or later.

## Use

```gdscript
const SCHEMA: String = "example.progress"
const VERSION: int = 2


func store() -> void:
	var file: SafeFile = SafeFile.new("user://progress.json", SCHEMA, VERSION)
	var error: Error = file.write_json({"level": 7, "coins": 120})
	if error != OK:
		push_warning("Progress was not saved: %s" % error_string(error))


func restore() -> Dictionary:
	var found: SafeFileResult = SafeFile.new("user://progress.json", SCHEMA, VERSION).read()
	match found.status:
		SafeFileResult.Status.OK, SafeFileResult.Status.FROM_BACKUP:
			var progress: Dictionary = found.json()
			return progress
		SafeFileResult.Status.MISSING:
			return {}
		_:
			push_warning("Progress cannot be read")
			return {}
```

The file starts with a line that says what it is, and the content follows as it was given:

```text
uppercut-safe-file 1 {"length":30,"schema":"example.progress","sha256":"6e8ece88...","version":2}
{
	"level": 7,
	"coins": 120
}
```

| `SafeFile` | What it does |
| --- | --- |
| `SafeFile.new(path, schema, version)` | Names a file, what it holds, and the newest version of that content this build reads |
| `write_json(data)`, `write_bytes(bytes)` | Saves, and returns `OK` or an `Error`. After an error the last save is still there |
| `read()` | Returns a `SafeFileResult`. Changes nothing on disk |
| `exists()`, `remove()` | Whether anything was saved, and deleting it with its backup |

| `SafeFileResult.status` | Meaning |
| --- | --- |
| `OK` | The last save, whole |
| `FROM_BACKUP` | The last save is lost or damaged, and this is the one before it |
| `MISSING` | Nothing was ever saved |
| `DAMAGED` | There was a save, and neither it nor its backup is whole |
| `NEWER` | A newer version of the game wrote it |
| `UNSEALED` | A file from before the game used SafeFile. Read it the old way, and the next save seals it |

The content is in `bytes`, `text()` and `json()`, and `version` says which version wrote it. For a `ConfigFile`, save `config.encode_to_text().to_utf8_buffer()` and read it with `config.parse(found.text())`.

## Rules it keeps

- A write goes to `.tmp`, is read back and compared, and only then takes the save's place. The save before becomes `.bak`.
- A crash between any two steps leaves the old save or the new one, also where a file cannot be replaced in one step.
- A damaged save never becomes the backup. The next write moves it to `.damaged`.
- A file from a newer version is never overwritten. `write_json` answers `ERR_FILE_UNRECOGNIZED` until `remove()` was called.
- `write_json` refuses what JSON would change without a word: a `Vector2`, a whole number past 2^53, `NaN`, a key that is not text.

## Limits

- Godot cannot make the system put a file on the disk at once. After a power cut the newest save may be damaged, and the backup is there for that.
- In a browser a save is stored a moment after the frame it was written in. A page closed in that moment keeps the save before.
- JSON has one kind of number, so `7` comes back as `7.0`.
- The SHA-256 finds damage. It does not stop a player from editing a save.
- One program at a time. Two that save to the same path can lose one of the saves.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/godot-safe-file
```

The tests stop a save at every one of its steps, once more in the save after that, and on a disk that replaces files as Godot does on Windows. They also kill a real game while it saves, and give it a disk that is full. They use the test addon in [godot-test-kit](../godot-test-kit). They run the real engine and skip themselves when Godot 4.7.2 is not there; `uv run godot-toolchain install` gets it. With `REQUIRE_GODOT=1` a missing engine fails them. The browser test needs a Chromium in `$QA_BROWSER` and `godot-toolchain install --templates web`, and the installation test `managed-copies` on the PATH or in `$MANAGED_COPIES`.

Tested with Godot 4.5.2, 4.6 and 4.7.2 on macOS (Apple silicon), and with 4.7.2 on Linux (arm64). On Windows 11 (x64) with 4.7.2 the addon's own tests pass, and the ones that kill the game or fill the disk have not been run. In a web export of 4.7.2 a save is still there after Chromium is closed and started again.
