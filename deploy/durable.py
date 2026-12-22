"""Files replaced in one rename after an fsync, for the release host's state and a workstation's deployment: what a
crash leaves is the old file or the new one, never a part."""

import json
import os
from pathlib import Path


def sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace(path: Path, data: bytes, mode: int | None) -> None:
    """Replace `path` with `data` and sync its directory; `mode` None leaves the mode the umask gives a new file."""
    temporary = path.with_name(path.name + ".pending")
    with temporary.open("wb") as out:
        out.write(data)
        if mode is not None:
            os.fchmod(out.fileno(), mode)
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)
    sync_directory(path.parent)


def durable_json(path: Path, value: dict, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    replace(path, (json.dumps(value, separators=(",", ":")) + "\n").encode(), mode)


def durable_copy(source: Path, target: Path) -> None:
    """Copy a regular file's bytes to `target` (0644)."""
    replace(target, source.read_bytes(), 0o644)


def write_file(path: Path, text: str) -> None:
    """Replace `path` with `text`, keeping its mode (0600 for a new file)."""
    replace(path, text.encode(), path.stat().st_mode & 0o777 if path.exists() else 0o600)
