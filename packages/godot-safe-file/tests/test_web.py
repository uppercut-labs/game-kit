"""The addon in a real browser, where user:// is a database that the page writes a moment later.

Runs when QA_BROWSER names a Chromium and the web export templates are installed.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Final

import pytest
from safe_file_game import RELEASE

from uppercut_godot_toolchain import GodotRun, godot_folders, own_user_folder, run_godot

BROWSER: Final[str] = os.environ.get("QA_BROWSER", "")
TEMPLATE: Final[Path] = godot_folders().templates / RELEASE.dotted / "web_nothreads_release.zip"
VISIT_SECONDS: Final[float] = 90.0


@pytest.mark.skipif(not (BROWSER and shutil.which(BROWSER) and TEMPLATE.is_file()), reason="needs QA_BROWSER and `godot-toolchain install --templates web`")
def test_a_save_survives_closing_the_browser(project: Path, godot: Path, tmp_path: Path) -> None:
    site: Path = tmp_path / "site"
    site.mkdir()
    with own_user_folder(godot) as environment:
        run: GodotRun = run_godot(godot, ["--export-release", "Web", str(site / "index.html")], project=project, headless=True, environment=environment)
    assert (site / "index.wasm").is_file(), run.output
    visits: queue.Queue[str] = queue.Queue()

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.startswith("/visit/"):
                visits.put(self.path.removeprefix("/visit/"))
            super().do_GET()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server: ThreadingHTTPServer = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    command: list[str] = [
        BROWSER,
        "--headless",
        "--no-sandbox",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        f"--user-data-dir={tmp_path / 'browser'}",
        f"http://127.0.0.1:{server.server_port}/index.html",
    ]
    try:
        for expected in ("MISSING/0/0", "OK/1/0", "OK/2/0"):
            browser: subprocess.Popen[bytes] = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                assert visits.get(timeout=VISIT_SECONDS) == expected
            finally:
                browser.terminate()
                browser.wait()
    finally:
        server.shutdown()
        server.server_close()
