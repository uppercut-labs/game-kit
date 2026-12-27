"""Builds encoder.c once with this computer's C compiler and calls it."""

from __future__ import annotations

import ctypes
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from array import array
from collections.abc import Sequence
from pathlib import Path
from typing import Final

_SOURCE: Final[Path] = Path(__file__).with_name("encoder.c")
_COMPILERS: Final[tuple[str, ...]] = ("cc", "clang", "gcc")
_BUILD_SECONDS: Final[float] = 120.0
_FLAGS: Final[tuple[str, ...]] = (
    "-std=c11",
    "-O2",
    "-shared",
    "-fPIC",
    "-include",
    "stdint.h",
    *(f"-D{short}={full}" for short, full in {"u8": "uint8_t", "i8": "int8_t", "i16": "int16_t"}.items()),
    *("-Di32=int32_t", "-Di64=int64_t"),
)


class NoCompilerError(RuntimeError):
    """The faster encoder was asked for and this computer cannot build it."""


def _cache_folder() -> Path:
    chosen: str | None = os.environ.get("PS_ADPCM_CACHE")
    if chosen:
        return Path(chosen)
    base: str | None = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "ps-adpcm"


def _compiler() -> str:
    if sys.platform == "win32":
        raise NoCompilerError("the C encoder is built on macOS and Linux only")
    for name in _COMPILERS:
        found: str | None = shutil.which(name)
        if found is not None:
            return found
    raise NoCompilerError(f"there is no C compiler here: looked for {', '.join(_COMPILERS)}")


def _library_path() -> Path:
    """The built encoder, made now if this version of it is not there yet."""
    build: str = f"{_SOURCE.read_text(encoding='utf-8')}{_FLAGS}{platform.machine()}{sys.platform}"
    folder: Path = _cache_folder()
    path: Path = folder / f"encoder-{hashlib.sha256(build.encode()).hexdigest()[:16]}.so"
    if path.exists():
        return path
    compiler: str = _compiler()
    folder.mkdir(parents=True, exist_ok=True)
    # A folder of its own, because two programs, or two threads of one, may build at the same time.
    with tempfile.TemporaryDirectory(prefix=".building-", dir=folder) as scratch:
        partial: Path = Path(scratch) / path.name
        try:
            done: subprocess.CompletedProcess[str] = subprocess.run(
                [compiler, *_FLAGS, "-o", str(partial), str(_SOURCE)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_BUILD_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise NoCompilerError(f"{compiler} did not finish building the encoder in {_BUILD_SECONDS:g} seconds") from error
        if done.returncode:
            raise NoCompilerError(f"{compiler} could not build the encoder: {done.stderr.strip()}")
        partial.replace(path)
    return path


def encode_native(samples: array[int], restarts: Sequence[int]) -> bytes:
    """Whole blocks of samples to whole blocks of bytes. Raises NoCompilerError where that is not possible."""
    try:
        library: ctypes.CDLL = ctypes.CDLL(str(_library_path()))
    except OSError as error:
        raise NoCompilerError(f"the built encoder does not load: {error}") from error
    blocks: int = len(samples) // 28
    out: ctypes.Array[ctypes.c_uint8] = (ctypes.c_uint8 * (blocks * 16))()
    source: ctypes.Array[ctypes.c_int16] = (ctypes.c_int16 * len(samples)).from_buffer(samples)
    starts: ctypes.Array[ctypes.c_int32] = (ctypes.c_int32 * len(restarts))(*restarts)
    library.ps_adpcm_encode(out, source, ctypes.c_int32(blocks), starts, ctypes.c_int32(len(restarts)))
    return bytes(out)
