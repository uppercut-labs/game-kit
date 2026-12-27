"""Starts a child, says both process numbers, and never ends by itself."""

import os
import subprocess
import time

child: subprocess.Popen[bytes] = subprocess.Popen(["sleep", "300"])
print(f"PIDS {os.getpid()} {child.pid}", flush=True)
time.sleep(300)
