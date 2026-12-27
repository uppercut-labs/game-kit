"""Stands in for the Blender program on a machine that has only the `bpy` package.

It is Blender's own Python module behind the part of Blender's command line that the launcher uses, with the
behaviour measured on Blender 5.3.1: options are read left to right, and a Python error ends the program with
--python-exit-code only when that came before the script. The tests run against the program itself when
BLENDER_RUN_TEST_BLENDER names one.
"""

import sys
import traceback

import bpy


def main(words: list[str]) -> int:
    if words == ["--version"]:
        print(f"Blender {bpy.app.version_string}\n\tbuild date: unknown")
        return 0
    error_code: int = 0
    position: int = 0
    while position < len(words) and words[position] != "--":
        word: str = words[position]
        if word in ("--background", "--factory-startup", "--disable-autoexec"):
            position += 1
        elif word == "--python-exit-code":
            error_code = int(words[position + 1])
            position += 2
        elif word in ("--python", "--python-expr"):
            if not _runs(word, words[position + 1]) and error_code != 0:
                return error_code
            position += 2
        else:
            bpy.ops.wm.open_mainfile(filepath=word)
            position += 1
    print("\nBlender quit")
    return 0


def _runs(option: str, value: str) -> bool:
    try:
        if option == "--python-expr":
            exec(value, {"__name__": "__main__"})
        else:
            with open(value, encoding="utf-8") as script:
                exec(compile(script.read(), value, "exec"), {"__name__": "__main__", "__file__": value})
    except Exception:
        traceback.print_exc()
        return False
    return True


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
