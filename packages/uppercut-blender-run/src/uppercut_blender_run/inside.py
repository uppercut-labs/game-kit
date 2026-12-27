"""For the script that Blender runs: its arguments, an empty scene, a render device that exists, a checked export.

Works in Blender itself, when `blender-run` started it, and with the `bpy` package in an ordinary Python.
"""

import sys
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, Protocol, TypeAlias

import bpy

from .glb import GlbFacts, read_glb

ARGUMENT_MARK: Final[str] = "--"
CPU: Final[str] = "CPU"
NO_BACKEND: Final[str] = "NONE"
VERTEX_COLOR: Final[str] = "COLOR_0"
# On any one machine at most OPTIX and CUDA are both there, and OPTIX is the faster of the two.
GPU_BACKENDS: Final[tuple[str, ...]] = ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI")

WantedDevice: TypeAlias = Literal["auto", "gpu", "cpu"]


class NoGpuError(RuntimeError):
    """A GPU was asked for and Cycles has none it can use."""


class ExportError(RuntimeError):
    """The export finished without what the scene holds."""


@dataclass(frozen=True)
class RenderDevice:
    """What Cycles renders on: `backend` is CPU or the GPU interface, `names` the devices in use."""

    backend: str
    names: tuple[str, ...]


class CyclesDevice(Protocol):
    name: str
    type: str
    use: bool


class CyclesPreferences(Protocol):
    """The part of Blender's Cycles preferences that choosing a device needs."""

    compute_device_type: str

    @property
    def devices(self) -> Iterable[CyclesDevice]: ...

    def refresh_devices(self) -> None: ...

    def has_active_device(self) -> bool: ...


class CyclesSettings(Protocol):
    device: str


class RenderSettings(Protocol):
    engine: str


class RenderScene(Protocol):
    @property
    def render(self) -> RenderSettings: ...

    @property
    def cycles(self) -> CyclesSettings: ...


def script_args(argv: Sequence[str] | None = None) -> list[str]:
    """What follows the first `--` on the command line. Run by an ordinary Python with no `--`, all of it."""
    words: list[str] = list(sys.argv if argv is None else argv)
    if ARGUMENT_MARK in words:
        return words[words.index(ARGUMENT_MARK) + 1 :]
    # Blender's own command line holds its flags and the script's name, none of them meant for the script.
    inside_blender: bool = bool(bpy.app.binary_path)
    return [] if inside_blender else words[1:]


def run_main(main: Callable[[list[str]], None]) -> None:
    """Call `main` with the script's arguments and make an exception exit 1, however Blender was started.

    `blender-run` needs no help with that. This is for a script that people also start by hand, because Blender
    exits 0 after a Python error unless it is told not to. In a Blender window the error is shown as usual.
    """
    try:
        main(script_args())
    except Exception:
        if not bpy.app.background:
            raise
        traceback.print_exc()
        sys.exit(1)


def empty_scene() -> bpy.types.Scene:
    """Drop everything, preferences included, for factory settings and a scene with nothing in it.

    Call it first: everything fetched from Blender before it is gone, and so is a render device chosen earlier.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def use_device(scene: RenderScene, want: WantedDevice = "auto", *, cpu_too: bool = False) -> RenderDevice:
    """Render `scene` with Cycles on this machine's GPU, or on the CPU when it has none.

    `want="gpu"` raises NoGpuError in place of the CPU, `want="cpu"` never looks for a GPU, and `cpu_too` lets
    the CPU render beside the GPU. Without this, Cycles set to a GPU that is not there renders on the CPU and
    says nothing.
    """
    addon: _Addon | None = bpy.context.preferences.addons.get("cycles")
    if addon is None:
        raise RuntimeError("Blender's Cycles add-on is off; start from empty_scene() or factory settings")
    chosen: RenderDevice = choose_device(addon.preferences, want, cpu_too=cpu_too)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU" if chosen.backend == CPU else "GPU"
    return chosen


def choose_device(preferences: CyclesPreferences, want: WantedDevice, *, cpu_too: bool = False) -> RenderDevice:
    """Set the preferences to the first GPU interface with a device that Cycles can really use."""
    if want != "cpu":
        for backend in GPU_BACKENDS:
            names: tuple[str, ...] = _switch_on(preferences, backend, cpu_too)
            if names:
                return RenderDevice(backend, names)
    if want == "gpu":
        raise NoGpuError("no GPU that Cycles can use on this machine")
    preferences.compute_device_type = NO_BACKEND
    preferences.refresh_devices()
    return RenderDevice(CPU, tuple(device.name for device in preferences.devices if device.type == CPU))


def _switch_on(preferences: CyclesPreferences, backend: str, cpu_too: bool) -> tuple[str, ...]:
    try:
        preferences.compute_device_type = backend
    except TypeError:
        # This Blender was built without that interface: a Mac's has only METAL, the others never have it.
        return ()
    preferences.refresh_devices()
    # The list holds the devices of every interface, so a CUDA card is in it while OPTIX is tried.
    for device in preferences.devices:
        device.use = device.type == backend or (cpu_too and device.type == CPU)
    if not preferences.has_active_device():
        return ()  # No card for this interface, or its driver is too old for this Blender.
    return tuple(device.name for device in preferences.devices if device.use)


class _Addon(Protocol):
    @property
    def preferences(self) -> CyclesPreferences: ...


def export_glb(
    path: Path,
    *,
    selection: bool = False,
    vertex_color: bool = True,
    animations: bool = False,
    images: bool = True,
    more: Mapping[str, object] | None = None,
) -> GlbFacts:
    """Export the scene, or what is selected, as one GLB, read it back and return what it holds.

    Modifiers are applied and Blender's Z axis becomes glTF's Y axis. `more` goes to Blender's exporter as it is
    and wins over what is set here. Until the file has passed, `path` keeps what it held. Raises ExportError when the
    file is empty, when a mesh lost its vertex colours, or when animations were asked for and none came out.
    """
    settings: dict[str, object] = {
        "export_format": "GLB",
        "use_selection": selection,
        "export_apply": True,
        "export_yup": True,
        "export_materials": "EXPORT",
        "export_image_format": "AUTO" if images else "NONE",
        "export_vertex_color": "ACTIVE" if vertex_color else "NONE",
        "export_all_vertex_colors": False,
        "export_active_vertex_color_when_no_material": vertex_color,
        "export_animations": animations,
    }
    settings.update(more or {})
    if settings["export_format"] != "GLB":
        raise ValueError(f"export_glb writes a GLB, not {settings['export_format']}; use Blender's exporter for that")
    target: Path = path.absolute()
    target.parent.mkdir(parents=True, exist_ok=True)
    # Written beside the target first, so a failed export leaves the last good file as it was.
    draft: Path = target.with_name(f".{target.stem}.partial.glb")
    try:
        outcome: set[str] = bpy.ops.export_scene.gltf(filepath=str(draft), **settings)
        if outcome != {"FINISHED"} or not draft.is_file():
            raise ExportError(f"Blender did not write {path}: {', '.join(sorted(outcome))}")
        facts: GlbFacts = _checked(draft, path.name, selection, vertex_color, animations)
        draft.replace(target)
    finally:
        draft.unlink(missing_ok=True)
    return facts


def _checked(draft: Path, name: str, selection: bool, vertex_color: bool, animations: bool) -> GlbFacts:
    facts: GlbFacts = read_glb(draft)
    if not facts.meshes and not facts.animations:
        raise ExportError(f"{name} holds no mesh and no animation" + (": is anything selected?" if selection else ""))
    if animations and not facts.animations:
        raise ExportError(f"{name} holds no animation")
    if vertex_color:
        _check_colors(facts, name)
    return facts


def _check_colors(facts: GlbFacts, name: str) -> None:
    painted: set[str] = {mesh.name for mesh in bpy.data.meshes if len(mesh.color_attributes) > 0}
    lost: list[str] = [
        mesh.name for mesh in facts.meshes if mesh.name in painted and VERTEX_COLOR not in mesh.attributes
    ]
    if lost:
        raise ExportError(f"{name} lost the vertex colours of {', '.join(lost)}")
