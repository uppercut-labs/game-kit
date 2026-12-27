"""A script that people also start by hand."""

from uppercut_blender_run.inside import run_main


def main(arguments: list[str]) -> None:
    print("MAIN", arguments)
    if arguments == ["fail"]:
        raise ValueError("from main")


run_main(main)
