"""What a script gets inside Blender. Each case is a real script, started by the launcher."""

import json
import subprocess
from pathlib import Path

import pytest
from printed import printed

from uppercut_blender_run.glb import GlbFacts, read_glb
from uppercut_blender_run.launcher import Blender, BlenderRun, run_script


def export(blender: Blender, scripts: Path, file: Path, case: str) -> BlenderRun:
    return run_script(scripts / "exports.py", [str(file), case], blender=blender)


def test_run_main_fails_even_when_blender_was_started_without_the_flag(blender: Blender, scripts: Path) -> None:
    package: Path = Path(run_script.__code__.co_filename).parents[1]

    def by_hand(argument: str) -> int:
        command: list[str] = [
            blender.path,
            "--background",
            "--python-expr",
            f"import sys; sys.path.append({str(package)!r})",
        ]
        command += ["--python", str(scripts / "run_main.py"), "--", argument]
        return subprocess.run(command, capture_output=True, check=False).returncode

    assert by_hand("fail") == 1
    assert by_hand("fine") == 0


def test_a_cpu_render(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    picture: Path = tmp_path / "x.png"
    run: BlenderRun = run_script(scripts / "renders.py", [str(picture), "cpu"], blender=blender, outputs=[picture])
    assert run.ok, run.stderr
    backend, names, engine, device = json.loads(printed(run, "DEVICE"))
    assert (backend, engine, device) == ("CPU", "CYCLES", "CPU")
    assert names and names[0]


def test_auto_and_gpu_agree_about_this_machine(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    picture: Path = tmp_path / "x.png"
    auto: BlenderRun = run_script(scripts / "renders.py", [str(picture), "auto"], blender=blender, outputs=[picture])
    assert auto.ok, auto.stderr
    has_gpu: bool = json.loads(printed(auto, "DEVICE"))[0] != "CPU"
    demanded: BlenderRun = run_script(scripts / "renders.py", [str(picture), "gpu"], blender=blender)
    assert demanded.ok is has_gpu
    if not has_gpu:
        assert "NoGpuError" in demanded.stderr + demanded.stdout


def test_an_export_is_read_back(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    file: Path = tmp_path / "new folder" / "scene.glb"
    run: BlenderRun = export(blender, scripts, file, "all")
    assert run.ok, run.stderr
    facts: dict[str, object] = json.loads(printed(run, "FACTS"))
    assert facts == {
        "meshes": {"first": ["COLOR_0", "NORMAL", "POSITION"], "second": ["NORMAL", "POSITION"]},
        "triangles": 2,
        "materials": ["first paint", "second paint"],
        "animations": 0,
    }
    outside: GlbFacts = read_glb(file)
    assert [mesh.vertices for mesh in outside.meshes] == [3, 3]
    assert [path.name for path in file.parent.iterdir()] == ["scene.glb"]


def test_an_animation_and_no_colors(blender: Blender, scripts: Path, tmp_path: Path) -> None:
    moving: BlenderRun = export(blender, scripts, tmp_path / "a.glb", "moving")
    assert json.loads(printed(moving, "FACTS"))["animations"] == 1
    plain: BlenderRun = export(blender, scripts, tmp_path / "b.glb", "no colors")
    assert json.loads(printed(plain, "FACTS"))["meshes"]["first"] == ["NORMAL", "POSITION"]


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("nothing", "holds no mesh and no animation"),
        ("none selected", "is anything selected?"),
        ("still", "holds no animation"),
        ("lost colors", "lost the vertex colours of first"),
        ("separate files", "writes a GLB, not GLTF_SEPARATE"),
    ],
)
def test_an_export_that_lost_something_fails_and_keeps_the_last_file(
    blender: Blender, scripts: Path, tmp_path: Path, case: str, message: str
) -> None:
    file: Path = tmp_path / "scene.glb"
    file.write_bytes(b"the last good one")
    run: BlenderRun = export(blender, scripts, file, case)
    assert run.exit_code == 1
    assert message in run.stderr + run.stdout
    assert file.read_bytes() == b"the last good one"
    assert [path.name for path in tmp_path.iterdir()] == ["scene.glb"]
