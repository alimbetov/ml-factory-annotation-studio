"""Content-addressed storage primitive; not yet the active Studio BLOB backend."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path


class ContentStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, sha: str) -> Path:
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("Invalid SHA-256")
        parent = self.root / sha[:2]
        path = parent / sha
        if parent.is_symlink() or path.is_symlink():
            raise ValueError("Symbolic link in content store")
        return path

    def read(self, sha: str) -> bytes:
        path = self.path_for(sha)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError("Content checksum mismatch")
        return data

    @staticmethod
    def _sync_directory(path: Path):
        if os.name == "posix":
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def put(self, data: bytes, *, on_written=lambda: None) -> str:
        sha = hashlib.sha256(data).hexdigest()
        path = self.path_for(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._sync_directory(self.root)
        if path.exists():
            self.read(sha)
            return sha
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            on_written()
            # Concurrent trusted writers may publish identical bytes. No different
            # payload can use this name through this API.
            os.replace(temporary, path)
            self._sync_directory(path.parent)
            self.read(sha)
            return sha
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
