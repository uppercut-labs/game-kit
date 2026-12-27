"""A release server on this computer, and the real Godot for the runs."""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from toolchain_server import ReleaseServer  # noqa: E402

from uppercut_godot_toolchain import DEFAULT_VERSION, NotFoundError, Release, find_godot, parse_release  # noqa: E402


@pytest.fixture
def server() -> Iterator[ReleaseServer]:
    state: ReleaseServer = ReleaseServer()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            name: str = self.path.rsplit("/", 1)[-1]
            state.asked.append(name)
            if state.trouble.get(name):
                self.send_error(state.trouble[name].pop(0))
                return
            content: bytes | None = state.files.get(name)
            if content is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content[: len(content) // 2] if name in state.cut_short else content)

        def log_message(self, format: str, *args: object) -> None:
            pass

    listener: ThreadingHTTPServer = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    state.port = listener.server_port
    thread: threading.Thread = threading.Thread(target=listener.serve_forever, daemon=True)
    thread.start()
    yield state
    listener.shutdown()
    listener.server_close()


@pytest.fixture
def release() -> Release:
    return parse_release("4.7.2")


@pytest.fixture(scope="session")
def godot() -> Path:
    """The real engine. Without one these tests skip themselves, unless REQUIRE_GODOT says that they must run."""
    try:
        return find_godot(parse_release(os.environ.get("GODOT_TEST_VERSION", DEFAULT_VERSION)))
    except NotFoundError as error:
        if os.environ.get("REQUIRE_GODOT"):
            raise
        pytest.skip(str(error))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder: Path = tmp_path / "project"
    folder.mkdir()
    (folder / "project.godot").write_text('config_version=5\n\n[application]\n\nconfig/name="Toolchain test"\n', encoding="utf-8")
    return folder
