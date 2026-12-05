"""Atomic Paper recovery originals. No order, fill or account reconstruction lives here.

The runtime freezes a native Redis RDB on its owning thread, then publishes its journal cut.
The CLI and runtime use the same reader: a dirty or changed journal never falls back to a new account.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid

from engine.config import Refusal, atomic, sync_directory


FORMAT = "paper-native-checkpoint-v1"
HASH = re.compile(r"[0-9a-f]{64}\Z")


def fail(message: str) -> Refusal:
    return Refusal("PAPER_RECOVERY_UNAVAILABLE", message)


def digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise fail(f"recovery original is missing or a symlink: {path.name}")
    result = hashlib.sha256()
    with path.open("rb") as stream:
        remaining = path.stat().st_size
        while remaining:
            data = stream.read(min(remaining, 1 << 20))
            if not data:
                raise fail(f"recovery original is shorter than its cut: {path.name}")
            result.update(data)
            remaining -= len(data)
    return result.hexdigest()


class Prefix:
    """The SHA-256 of the append-only journal, carried from one cut to the next so a cut reads only the bytes appended
    since the previous one: a whole-file hash every second grew with the run (#4191). A prefix that changed under it
    is not hidden: the cut then binds a hash the file does not have, and `read` refuses it on recovery."""

    def __init__(self, path: Path):
        self.path = path
        self.state: tuple[int, int, int, hashlib._Hash] | None = None  # (st_dev, st_ino, bytes hashed, hash)

    def digest(self) -> tuple[int, str]:
        """(size, SHA-256) of the file as one stat saw it."""
        if self.path.is_symlink() or not self.path.is_file():
            raise fail(f"recovery original is missing or a symlink: {self.path.name}")
        with self.path.open("rb") as stream:
            found = os.fstat(stream.fileno())
            state = self.state
            if state is None or (state[0], state[1]) != (found.st_dev, found.st_ino) or state[2] > found.st_size:
                state = (found.st_dev, found.st_ino, 0, hashlib.sha256())
            result = state[3].copy()
            stream.seek(state[2])
            remaining = found.st_size - state[2]
            while remaining:
                data = stream.read(min(remaining, 1 << 20))
                if not data:
                    raise fail(f"recovery original is shorter than its cut: {self.path.name}")
                result.update(data)
                remaining -= len(data)
        self.state = (found.st_dev, found.st_ino, found.st_size, result)
        return found.st_size, result.copy().hexdigest()


def dirty(output: Path) -> None:
    path = output / "recovery" / "dirty"
    if not path.exists():
        atomic(path, b"an input or callback is not checkpointed\n")


def paused(output: Path) -> bool:
    """Whether the runner's last act was a checkpoint: a complete cut and no later dirty marker. A pause of a source
    with the recovery protocol publishes one as the runner stops; every other end leaves the marker (or no cut)."""
    root = output / "recovery"
    return (not root.is_symlink() and (root / "current.json").is_file()
            and not (root / "current.json").is_symlink() and not (root / "dirty").exists())


def read(output: Path, identity: str) -> dict:
    root = output / "recovery"
    path = root / "current.json"
    if root.is_symlink() or path.is_symlink() or not path.is_file():
        raise fail("no complete native checkpoint; the existing run is retained")
    try:
        found = json.loads(path.read_bytes())
        if (found["format"] != FORMAT or found["identity"] != identity
                or not HASH.fullmatch(found["cache_sha256"]) or not HASH.fullmatch(found["journal_sha256"])
                or type(found["journal_bytes"]) is not int or found["journal_bytes"] < 0):
            raise ValueError("checkpoint identity or cut is invalid")
    except (KeyError, TypeError, ValueError) as exc:
        raise fail(f"native checkpoint is invalid: {exc}") from exc
    if (root / "dirty").exists():
        raise fail("the last callback/input was not checkpointed; automatic recovery is refused")
    journal = output / "events.jsonl"
    if not journal.is_file() or journal.stat().st_size != found["journal_bytes"]:
        raise fail("the journal has an unhandled tail or is missing; automatic recovery is refused")
    if digest(journal) != found["journal_sha256"]:
        raise fail("the checkpoint journal prefix has changed")
    cache = root / f"{found['cache_sha256']}.rdb"
    if digest(cache) != found["cache_sha256"]:
        raise fail("the native checkpoint original has changed")
    return found


def publish(output: Path, identity: str, rdb: Path, journal: Prefix | None = None) -> dict:
    """Called only after the owner has saved hooks, drained the native FIFO and frozen Redis. `journal` carries the
    journal's hash from the previous cut; without it the whole journal is read."""
    root = output / "recovery"
    root.mkdir(parents=True, exist_ok=True)
    journal = journal or Prefix(output / "events.jsonl")
    cache_hash = digest(rdb)
    cache = root / f"{cache_hash}.rdb"
    if not cache.exists():
        temporary = root / f".{uuid.uuid4().hex}.rdb"
        try:
            with rdb.open("rb") as source, temporary.open("xb") as target:
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
            os.replace(temporary, cache)
            sync_directory(root)
        finally:
            temporary.unlink(missing_ok=True)
    size, journal_hash = journal.digest()
    found = {"format": FORMAT, "identity": identity, "cache_sha256": cache_hash,
             "journal_bytes": size, "journal_sha256": journal_hash}
    atomic(root / "current.json", json.dumps(found, sort_keys=True).encode())
    (root / "dirty").unlink(missing_ok=True)
    sync_directory(root)
    return found


def retain_used(output: Path, found: dict) -> Path:
    """Keep an actually used original, including its binding, before the next process can advance."""
    root = output / "recovery"
    used = root / "used" / hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest()
    used.mkdir(parents=True, exist_ok=True)
    target = used / "cache.rdb"
    if not target.exists():
        os.link(root / f"{found['cache_sha256']}.rdb", target)
    atomic(used / "manifest.json", json.dumps(found, sort_keys=True).encode())
    sync_directory(used)
    return target
