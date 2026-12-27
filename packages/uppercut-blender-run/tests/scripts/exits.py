"""Leaves with the exit code it is given."""

import sys

from uppercut_blender_run.inside import script_args

sys.exit(int(script_args()[0]))
