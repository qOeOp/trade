"""The Paper lifecycle lock and a run's recovery identity (paper.runs resumes a run with them).

All Docker/ledger lifecycle operations share a database advisory lock. A host file lock cannot
coordinate the macOS CLI with the daemon in Docker's Linux VM.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from typing import Literal

from ledger import db
from shared.files import atomic_write
from shared.errors import Refusal
from shared.refusals import refuse


LOCAL = threading.local()
PREPARING = "paper-start"  # held by a start from its preparation on, and by a release, which stops the controller it runs in
WAIT_SECONDS = 120  # how long a lifecycle operation waits for another to release the lock


def lock_name(profile: db.LedgerProfile, part: str = "paper-lifecycle") -> str:
    return f"{profile.database}/{part}"


@contextmanager
def operation(profile: db.LedgerProfile, part: str = "paper-lifecycle"):
    """Hold the profile's lock `part`: the lifecycle lock, or another one a lifecycle operation takes before it."""
    key = (str(profile.service_root.resolve()), profile.database, part)
    held: set[tuple[str, str, str]] = getattr(LOCAL, "held", set())
    if key in held:
        yield
        return
    with db.connect(profile, "reader") as conn:
        name = lock_name(profile, part)
        if conn.rows("SELECT GET_LOCK(%s, %s)", (name, WAIT_SECONDS)) != [(1,)]:
            raise refuse("PAPER_LIFECYCLE_BUSY", "another Paper lifecycle operation is still in progress")
        holders = getattr(LOCAL, "holders", {})
        LOCAL.held, LOCAL.holders = held | {key}, {**holders, key: (conn, name)}
        try:
            yield conn
        finally:
            LOCAL.held, LOCAL.holders = held, holders
            with suppress(Refusal):  # a lost connection: the server released the lock with its session
                conn.rows("SELECT RELEASE_LOCK(%s)", (name,))


def require_held(profile: db.LedgerProfile, write_status: Literal["not_written", "written"] = "not_written") -> None:
    """Refuse PAPER_LIFECYCLE_BUSY unless this thread still holds the lifecycle lock (operation). A ledger service
    restart ends the holding session and releases its lock without telling the holder, and another operation may take
    it (#5183); each step that cannot be undone checks first. `write_status` says what the operation wrote before."""
    key = (str(profile.service_root.resolve()), profile.database, "paper-lifecycle")
    conn, name = LOCAL.holders[key]  # a KeyError: called outside the lifecycle lock
    try:
        kept = conn.rows("SELECT IS_USED_LOCK(%s) = CONNECTION_ID()", (name,)) == [(1,)]
    except Refusal:  # the connection is gone, and its lock with it
        kept = False
    if not kept:
        raise refuse("PAPER_LIFECYCLE_BUSY", "the Paper lifecycle lock was released while this operation ran (the "
                     "ledger service restarted); another operation may hold it now", write_status=write_status)


def serialized(function):
    @wraps(function)
    def call(profile, *args, **kwargs):
        with operation(profile):
            return function(profile, *args, **kwargs)
    return call


def identity(row: dict, universe: bytes) -> str:
    # op_id binds the point to the logical declaration and survives moving that ledger to a server.
    value = {key: row[key] for key in ("paper_id", "op_id", "source_sha256", "image_ref", "symbols",
                                       "market_day", "config")}
    value["universe_sha256"] = hashlib.sha256(universe).hexdigest()
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def bind(row: dict, directory: Path, terms: bool = False) -> None:
    """Bind the run's checkpoint to its declaration and, for a run another computer prepared (`terms`), its contract
    terms, which this host has no market to export again (bound_terms)."""
    value = {"identity": identity(row, (directory / "inputs" / "universe.json").read_bytes())}
    if terms:
        value["terms_sha256"] = hashlib.sha256((directory / "inputs" / "terms.json").read_bytes()).hexdigest()
    atomic_write(directory / "inputs" / "recovery.json", json.dumps(value).encode())


def bound_terms(directory: Path) -> str | None:
    """The hash of the contract terms bound at the start of a run another computer prepared, None for any other."""
    try:
        return json.loads((directory / "inputs" / "recovery.json").read_bytes()).get("terms_sha256")
    except (OSError, ValueError):
        return None


def launched(directory: Path, action: str) -> None:
    path = directory / "out" / "launches.jsonl"
    # Preserve an interrupted administrative line rather than joining the next attempt onto it.
    data = path.read_bytes() if path.exists() else b""
    with path.open("ab", buffering=0) as stream:
        if data and not data.endswith(b"\n"):
            stream.write(b"\n")
        stream.write(json.dumps({"action": action, "wall_ns": time.time_ns()}).encode() + b"\n")
        os.fsync(stream.fileno())
