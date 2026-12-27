"""What can go wrong, by what the caller can do about it."""

from __future__ import annotations


class ToolchainError(Exception):
    """A request that cannot be carried out as it was asked."""


class DownloadError(ToolchainError):
    """A release file could not be fetched: no network, a proxy that refuses, or a release that does not exist."""


class ChecksumError(ToolchainError):
    """A downloaded file is not the one that was released. It was thrown away."""


class NotFoundError(ToolchainError):
    """No Godot of the wanted version is on this computer."""
