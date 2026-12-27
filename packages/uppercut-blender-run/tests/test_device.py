"""Which device Cycles is given, on machines this test does not run on."""

from dataclasses import dataclass
from typing import Final

import pytest

pytest.importorskip("bpy", reason="needs the bpy package; tests/test_inside.py covers this machine's own devices")

from uppercut_blender_run.inside import NoGpuError, RenderDevice, choose_device, script_args


@dataclass
class Device:
    name: str
    type: str
    use: bool = False


class Machine:
    """Cycles preferences as Blender keeps them: one list for all interfaces, filled by refresh_devices."""

    def __init__(self, built_with: tuple[str, ...], hardware: list[Device], old_drivers: tuple[str, ...] = ()) -> None:
        self._built_with: tuple[str, ...] = ("NONE", *built_with)
        self._hardware: list[Device] = hardware
        self._old_drivers: tuple[str, ...] = old_drivers
        self._backend: str = "NONE"
        self.devices: list[Device] = []

    @property
    def compute_device_type(self) -> str:
        return self._backend

    @compute_device_type.setter
    def compute_device_type(self, backend: str) -> None:
        if backend not in self._built_with:
            raise TypeError(f'enum "{backend}" not found in {self._built_with}')
        self._backend = backend

    def refresh_devices(self) -> None:
        self.devices = self._hardware

    def has_active_device(self) -> bool:
        return any(
            device.use and device.type == self._backend and device.name not in self._old_drivers
            for device in self.devices
        )

    def used(self) -> list[str]:
        return [device.name for device in self.devices if device.use]


PC_BUILD: Final[tuple[str, ...]] = ("CUDA", "OPTIX", "HIP", "ONEAPI")


def test_a_mac_uses_metal() -> None:
    machine: Machine = Machine(("METAL",), [Device("M5 (GPU)", "METAL"), Device("M5", "CPU")])
    assert choose_device(machine, "auto") == RenderDevice("METAL", ("M5 (GPU)",))
    assert (machine.compute_device_type, machine.used()) == ("METAL", ["M5 (GPU)"])


def test_optix_wins_over_cuda_and_the_cpu_joins_only_when_asked() -> None:
    hardware: list[Device] = [Device("RTX", "CUDA"), Device("RTX", "OPTIX"), Device("Core", "CPU", use=True)]
    assert choose_device(Machine(PC_BUILD, hardware), "gpu") == RenderDevice("OPTIX", ("RTX",))
    assert choose_device(Machine(PC_BUILD, hardware), "gpu", cpu_too=True) == RenderDevice("OPTIX", ("RTX", "Core"))


def test_a_card_without_optix_is_used_through_cuda() -> None:
    """Any device that is not a CPU counted for OPTIX once, and Cycles then rendered on the CPU without a word."""
    machine: Machine = Machine(PC_BUILD, [Device("GTX", "CUDA"), Device("Core", "CPU")])
    assert choose_device(machine, "auto") == RenderDevice("CUDA", ("GTX",))
    assert machine.compute_device_type == "CUDA"


def test_a_card_whose_driver_is_too_old_does_not_count() -> None:
    machine: Machine = Machine(PC_BUILD, [Device("Arc", "ONEAPI"), Device("Core", "CPU")], old_drivers=("Arc",))
    assert choose_device(machine, "auto") == RenderDevice("CPU", ("Core",))
    assert machine.compute_device_type == "NONE"
    with pytest.raises(NoGpuError):
        choose_device(machine, "gpu")


def test_cpu_leaves_the_gpu_alone() -> None:
    machine: Machine = Machine(("METAL",), [Device("M5 (GPU)", "METAL"), Device("M5", "CPU")])
    assert choose_device(machine, "cpu") == RenderDevice("CPU", ("M5",))
    assert machine.compute_device_type == "NONE"


def test_script_args_in_an_ordinary_python() -> None:
    assert script_args(["script.py", "--", "a", "--", "b"]) == ["a", "--", "b"]
    assert script_args(["script.py", "a", "b"]) == ["a", "b"]
    assert script_args(["script.py", "--"]) == []
