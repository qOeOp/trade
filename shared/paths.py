"""Temporary working locations (`temporary_path`), the source checkout (`REPOSITORY`) and regular-file reads
(`read_regular`, `open_regular`, `digest_regular`).

Working copies (exploration and precheck output, sealed replay working directories, temporary
ledger services) must lie strictly under a platform temporary root and be new; the active ledger
uses the same test in reverse to refuse a temporary location. Pure: reads the file system, never
writes it.
"""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import tempfile

from shared.errors import Refusal
from shared.refusals import refuse


REPOSITORY = Path(__file__).resolve().parents[1]
# A working copy is mounted into a container by its path, and Docker's --mount reads these as separators.
MOUNT_SEPARATORS = (",", '"', "\n", "\r")


def _roots() -> tuple[Path, ...]:
    resolved = []
    for root in (Path(tempfile.gettempdir()), Path("/tmp")):
        root = Path(root).expanduser().resolve()
        if root not in resolved:
            resolved.append(root)
    return tuple(resolved)


def temporary_path(path: str | Path, require_new: bool = True) -> Path:
    """The resolved absolute path when it lies strictly under a temporary root (and is new, with no character a
    container mount cannot carry)."""
    expanded = Path(os.path.abspath(Path(path).expanduser()))
    resolved = expanded.resolve()
    roots = _roots()
    if not any(resolved != root and resolved.is_relative_to(root) for root in roots):
        raise refuse("NOT_TEMPORARY_PATH", f"{resolved} is not strictly under a temporary root",
                     expected="a path under one of: " + ", ".join(str(root) for root in roots))
    if require_new and any(mark in str(resolved) for mark in MOUNT_SEPARATORS):
        raise refuse("NOT_TEMPORARY_PATH", f"{str(resolved)!r} holds a comma, double quote or line break, which a "
                     "container mount cannot carry", expected="a path without , \" or a line break")
    if require_new and (os.path.lexists(expanded) or os.path.lexists(resolved)):
        raise refuse("PATH_EXISTS", f"{resolved} already exists; working copies are always new",
                     expected="a path that does not exist yet")
    return resolved


def is_temporary(path: Path) -> bool:
    try:
        temporary_path(path, require_new=False)
    except Refusal:
        return False
    return True


def inside(path: Path, root: Path) -> bool:
    return Path(path).expanduser().resolve().is_relative_to(root.resolve())


def read_regular(path: Path) -> bytes | None:
    """The bytes of a regular file, never through a link; None when there is none."""
    try:
        return path.read_bytes() if path.is_file() and not path.is_symlink() else None
    except OSError:
        return None


def open_regular(path: Path) -> io.BufferedReader:
    """A file opened to read its bytes as a stream, never through a link (OSError)."""
    return open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb")


def digest_regular(path: Path) -> tuple[str, int] | None:
    """(SHA-256, length) of a regular file's bytes, read a piece at a time and never through a link; None when there
    is none."""
    try:
        if not path.is_file() or path.is_symlink():
            return None
        with open_regular(path) as file:
            return hashlib.file_digest(file, "sha256").hexdigest(), file.tell()
    except OSError:
        return None
