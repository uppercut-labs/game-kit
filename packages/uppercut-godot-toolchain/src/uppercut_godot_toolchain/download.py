"""Fetching a release file, and trusting it only when its SHA-512 is the released one."""

from __future__ import annotations

import hashlib
import http.client
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from .errors import ChecksumError, DownloadError
from .releases import PINS, RELEASES_URL, SUMS_FILE, Release

CHUNK_BYTES: Final[int] = 1 << 20
SOCKET_SECONDS: Final[float] = 60.0
TRIES: Final[int] = 3
RETRY_SECONDS: Final[float] = 2.0
BUSY_STATUSES: Final[frozenset[int]] = frozenset({408, 429, 500, 502, 503, 504})
USER_AGENT: Final[str] = "godot-toolchain"


@dataclass(frozen=True)
class ReleaseSource:
    """Where release files come from, and the hashes known beforehand. Tests give a server of their own."""

    base_url: str = RELEASES_URL
    pins: Mapping[str, str] = field(default_factory=lambda: PINS)
    retry_seconds: float = RETRY_SECONDS


def _open(url: str) -> http.client.HTTPResponse:
    request: urllib.request.Request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    response: object = urllib.request.urlopen(request, timeout=SOCKET_SECONDS)
    if not isinstance(response, http.client.HTTPResponse):
        raise DownloadError(f"{url} is not an http address")
    return response


def _fetch_once(url: str, target: Path) -> str:
    digest: hashlib._Hash = hashlib.sha512()
    received: int = 0
    with _open(url) as response, target.open("wb") as stream:
        announced: str | None = response.headers.get("Content-Length")
        while chunk := response.read(CHUNK_BYTES):
            digest.update(chunk)
            received += len(chunk)
            stream.write(chunk)
    if announced is not None and received != int(announced):
        raise http.client.IncompleteRead(b"", int(announced) - received)
    return digest.hexdigest()


def fetch(url: str, target: Path, retry_seconds: float = RETRY_SECONDS) -> str:
    """Downloads ``url`` to ``target`` and returns its SHA-512. A broken connection or a busy server is tried again."""
    for attempt in range(1, TRIES + 1):
        try:
            return _fetch_once(url, target)
        except urllib.error.HTTPError as error:
            if error.code not in BUSY_STATUSES or attempt == TRIES:
                raise DownloadError(f"{url} answered {error.code} {error.reason}") from error
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
            if attempt == TRIES:
                raise DownloadError(f"cannot download {url}: {error}") from error
        time.sleep(retry_seconds * attempt)
    raise DownloadError(f"cannot download {url}")


def _released_sum(release: Release, name: str, source: ReleaseSource, work: Path) -> str:
    """The hash the release publishes for ``name``."""
    listing: Path = work / SUMS_FILE
    fetch(f"{source.base_url}/{release.tag}/{SUMS_FILE}", listing, source.retry_seconds)
    for line in listing.read_text(encoding="utf-8").splitlines():
        parts: list[str] = line.split()
        if len(parts) == 2 and parts[1].removeprefix("*") == name:
            return parts[0].lower()
    raise ChecksumError(f"{SUMS_FILE} of {release.tag} has no line for {name}")


def fetch_verified(release: Release, name: str, source: ReleaseSource, work: Path) -> Path:
    """Downloads one file of a release into ``work``. A file with another hash is deleted, never returned."""
    expected: str = source.pins.get(name) or _released_sum(release, name, source, work)
    target: Path = work / name
    actual: str = fetch(f"{source.base_url}/{release.tag}/{name}", target, source.retry_seconds)
    if actual != expected:
        target.unlink()
        raise ChecksumError(f"{name} has SHA-512 {actual[:16]}..., expected {expected[:16]}.... It was thrown away")
    return target
