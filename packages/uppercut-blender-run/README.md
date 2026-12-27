# uppercut-blender-run

Runs a Python script in Blender with no window, and fails when the script failed. It also gives that script the few things such scripts write again each time: its arguments, an empty scene, a render device that really exists, and a GLB export that is read back.

Started by hand, Blender exits 0 after a Python error. `--python-exit-code 1` changes that, but only when it stands before `--python`, and an error in a render handler still ends with 0. Cycles set to a graphics card that is not there renders on the processor and says nothing.

## Install

```sh
uv tool install uppercut-blender-run
```

`pip install uppercut-blender-run` works too. The command is `blender-run`. It needs Python 3.10 or later and Blender 5.2 or later. Nothing is installed into Blender: `blender-run` lets the script import `uppercut_blender_run`, and nothing else from your Python.

## Use

`crate.py`:

```python
from pathlib import Path

import bpy

from uppercut_blender_run.inside import empty_scene, export_glb, script_args, use_device

folder = Path(script_args()[0])
scene = empty_scene()
bpy.ops.mesh.primitive_cube_add(size=1)
facts = export_glb(folder / "crate.glb")
print(f"{facts.triangles} triangles, meshes: {[mesh.name for mesh in facts.meshes]}")
print(use_device(scene))
```

```sh
blender-run --version ">=5.2" --output out/crate.glb crate.py -- out
```

Among Blender's own lines it prints this, on a computer with no graphics card:

```text
12 triangles, meshes: ['Cube']
RenderDevice(backend='CPU', names=('Intel Xeon Processor @ 2.10GHz',))
```

With `export_glb` misspelled, plain `blender -b --factory-startup -P crate.py` exits 0, and `blender-run` ends with:

```text
NameError: name 'export_gbl' is not defined. Did you mean: 'export_glb'?
blender-run: the script failed with exit code 1
```

### The command

`blender-run [options] script.py [-- arguments for the script]`

| Option | What it does |
| --- | --- |
| `--blender PATH` | Which Blender. Otherwise `$BLENDER`, `$BLENDER_BIN`, then the first that runs and fits: `blender` on PATH, the Mac app in `/Applications` or `~/Applications`, the newest under `Program Files\Blender Foundation` |
| `--version V` | `5.2.2` for exactly that one, `5.2` for any 5.2, `">=5.2"` for that or newer |
| `--blend FILE` | Open this file before the script |
| `--output PATH` | The run must have written this. Repeat it for more |
| `--timeout SECONDS` | Stop Blender and everything it started after this long |
| `--allow-traceback` | For a script that catches Blender's errors itself: do not fail for a printed traceback when Blender exits 0 |
| `--which` | Print the version and path of the Blender it would use |

| Exit code | Meaning |
| --- | --- |
| 0 | The script ran to its end, no error was hidden, and every `--output` is there |
| 1 | The script raised an error, or exited 0 without having worked. The reason is on stderr |
| 124 | Stopped by `--timeout` |
| 125 | Not started: no Blender that fits, no such script, or wrong options |
| 128 + n | Ended by signal n |
| other | What the script gave `sys.exit` |

An `--output` file must be new or changed and not empty, and a `.glb` must be readable to its last byte. A folder must have got a file from this run and hold no empty one, so leave the option out for a render that continues an earlier one.

### In the script: `uppercut_blender_run.inside`

| Function | What it does |
| --- | --- |
| `script_args()` | What follows the first `--` |
| `empty_scene()` | Factory settings and a scene with nothing in it, in metres. Call it first: it also forgets a device chosen before |
| `use_device(scene, want="auto", cpu_too=False)` | Switches the scene to Cycles on METAL, OPTIX, CUDA, HIP or ONEAPI, whichever has a card that Cycles can use, else the processor. `"gpu"` raises `NoGpuError` in place of the processor, `"cpu"` never looks for a card. Returns the backend and the device names |
| `export_glb(path, selection=False, vertex_color=True, animations=False, images=True, more=None)` | Exports the scene or the selection, reads the file back and returns what it holds. Raises `ExportError` when it is empty, when a painted mesh lost its colours, or when no animation came out. Until the new file has passed, `path` keeps the old one. `more` goes to Blender's exporter as it is, but the file is always a GLB |
| `run_main(main)` | Calls `main(arguments)` and exits 1 on an error even when somebody starts the script with plain `blender -b -P` |

### From Python

`uppercut_blender_run.launcher` has `find_blender(explicit, version)` and `run_script(script, args, ...)`, which returns a `BlenderRun` with `ok`, `problem`, `exit_code`, `stop_reason`, `seconds`, `stdout` and `stderr`. `uppercut_blender_run.glb` has `read_glb(path)`: meshes with their vertices, triangles and attributes, materials, animations, and the number of images, lights and skins.

### With the `bpy` package

On a computer without the Blender program, `pip install bpy` gives an ordinary Python the same module. Run the script with that Python, `python crate.py -- out`; everything in `uppercut_blender_run.inside` works the same.

## Rules it keeps

- Blender always starts with factory settings and with scripts stored in `.blend` files turned off.
- A Blender that was named and does not run or does not fit is an error. It never takes another one instead.
- Ctrl-C, `kill` and the timeout stop Blender and its child processes.

## Limits

- `export_glb` applies modifiers, and Blender then leaves shape keys out. Pass `more={"export_apply": False}` for a mesh that has them.
- `use_device` is for Cycles. EEVEE needs a graphics card and picks it itself.
- In a virtual Mac, such as GitHub's, ask for `cpu`: `auto` finds the virtual graphics card, and a render on it does not end. Give the run a `--timeout` there.
- An error that a handler catches and prints in its own words cannot be noticed. Use `--output` as well.

## Tests

From this folder, against Blender's own `bpy` module behind a small stand-in for its command line. `bpy` needs Python 3.13, and is a download of 250 to 400 MB:

```sh
uv run --no-project --python 3.13 --with-editable '.[test]' pytest -q
```

Against the program itself:

```sh
BLENDER_RUN_TEST_BLENDER=/path/to/blender uv run --no-project --with pytest --with-editable . pytest -q
```

With neither, the tests that need Blender skip themselves. Tested on macOS (Apple silicon) with Blender 5.3.0 and with `bpy` 5.2.6 and 5.3.1, on the processor and through Metal, and on Linux (x64) with `bpy` 5.3.1, on the processor. Not run on Windows. The choice between other graphics cards is tested against descriptions of such computers, not on one.

## License

MIT
