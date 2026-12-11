"""A filesystem backend that keeps every file operation inside one workspace directory.

Deep Agents' `FilesystemBackend(virtual_mode=True)` already anchors paths to `root_dir`
and rejects `..`. This subclass adds defense in depth, because the filesystem is the
agent's biggest ACT surface:

- rejects null bytes, control characters, backslashes, Windows drive letters, `~`
- rejects any `..` path segment (before and after normalisation)
- refuses to follow symlinks anywhere between the workspace root and the target
- hides secret-looking files (`.env`, keys, credentials) from every operation
- error messages never reveal the real on-disk root

The agent sees a virtual tree rooted at `/`; on disk it lives under `root_dir`.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Any

from deepagents.backends import FilesystemBackend

MAX_PATH_LENGTH = 512
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_DRIVE_LETTER = re.compile(r"^[a-zA-Z]:")
SECRET_NAME_PATTERNS = (
    re.compile(r"^\.env(\..*)?$"),
    re.compile(r".*\.(pem|key|p12|pfx)$"),
    re.compile(r"^id_(rsa|ed25519|ecdsa)(\.pub)?$"),
    re.compile(r"^(credentials|secrets?)(\.[a-z]+)?$"),
)


class WorkspaceViolation(ValueError):
    """Raised when a path tries to leave, or reach a forbidden part of, the workspace."""


def normalize_virtual_path(path: str) -> str:
    """Validate an agent-supplied path and return its normalised virtual form (`/a/b`).

    Pure function, no disk access, so it is easy to test in isolation.
    """
    if not isinstance(path, str) or not path.strip():
        raise WorkspaceViolation("Path must be a non-empty string")
    if len(path) > MAX_PATH_LENGTH:
        raise WorkspaceViolation("Path is too long")
    if _CONTROL_CHARS.search(path):
        raise WorkspaceViolation("Path contains control characters")
    if "\\" in path or _DRIVE_LETTER.match(path):
        raise WorkspaceViolation("Only POSIX-style workspace paths are allowed")
    if path.startswith("~"):
        raise WorkspaceViolation("Home-directory paths are not allowed")
    raw = path if path.startswith("/") else "/" + path
    if ".." in PurePosixPath(raw).parts:
        raise WorkspaceViolation("Path traversal ('..') is not allowed")
    normalized = posixpath.normpath(raw)
    if normalized.startswith("//"):
        normalized = "/" + normalized.lstrip("/")
    for part in PurePosixPath(normalized).parts[1:]:
        if any(p.match(part.lower()) for p in SECRET_NAME_PATTERNS):
            raise WorkspaceViolation("Access to secret files is not allowed")
    return normalized


class WorkspaceBackend(FilesystemBackend):
    """`FilesystemBackend` hard-locked to `root_dir` on the real disk."""

    def __init__(self, root_dir: str | Path, max_file_size_mb: int = 2) -> None:
        root = Path(root_dir).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        super().__init__(root_dir=root, virtual_mode=True, max_file_size_mb=max_file_size_mb)
        self.root = root

    def resolve(self, path: str) -> Path:
        """Map a virtual path to a real path inside the workspace, or raise."""
        virtual = normalize_virtual_path(path)
        full = (self.root / virtual.lstrip("/")).resolve()
        if full != self.root and self.root not in full.parents:
            raise WorkspaceViolation(f"Path {virtual!r} escapes the workspace")
        # No symlinks anywhere on the way down: a link planted inside the workspace
        # must not become a door to the rest of the disk.
        current = self.root
        for part in PurePosixPath(virtual).parts[1:]:
            current = current / part
            if current.is_symlink():
                raise WorkspaceViolation(f"Symlinks are not allowed: {virtual!r}")
        return full

    # Every built-in file tool (ls, read_file, write_file, edit_file, glob, grep)
    # funnels through this method in deepagents' FilesystemBackend.
    def _resolve_path(self, key: str) -> Path:  # noqa: D401
        return self.resolve(key)

    # Bulk tools walk the tree themselves, so filter what they return as well:
    # secret files and symlinks must never be listed or searched.
    def _visible(self, virtual_path: str) -> bool:
        try:
            self.resolve(virtual_path)
        except (WorkspaceViolation, OSError):
            return False
        return True

    def ls(self, path: str):
        result = super().ls(path)
        if result.entries is not None:
            result = replace(result, entries=[e for e in result.entries if self._visible(e["path"])])
        return result

    def glob(self, pattern: str, path: str | None = None):
        result = super().glob(pattern, path)
        if result.matches is not None:
            result = replace(result, matches=[m for m in result.matches if self._visible(m["path"])])
        return result

    def grep(self, pattern: str, path: str | None = None, glob: str | None = None, **kwargs: Any):
        result = super().grep(pattern, path, glob, **kwargs)
        if result.matches is not None:
            result = replace(result, matches=[m for m in result.matches if self._visible(m["path"])])
        return result
