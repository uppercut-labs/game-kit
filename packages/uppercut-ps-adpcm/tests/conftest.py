"""Puts this folder on the import path so the tests can share a second decoder."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
