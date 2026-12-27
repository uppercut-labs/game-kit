"""Prints its arguments, and whether it can reach the packages of the Python that started Blender."""

import json
import sys

from uppercut_blender_run.inside import script_args

print("ARGS " + json.dumps(script_args()))
print("PATH " + json.dumps(sys.path))
