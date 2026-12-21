"""The full-history backup (`ledger.back_up`), and the two facts the whole-ledger review needs from
here: that a connection is a reader, and the head commit of the latest backup.

The backup is an incremental dolt_backup sync by the service's administrator (the only account that
may run it), to `<backup directory>/backup` outside the service directory and any Git work tree; its
head is read back by Dolt from a temporary repository linked to the backup's table files, never a
full restore.

A sync that would replace a backup whose head is no commit of the history (another database's
backup, or a rewritten commit) is refused, since dolt_backup overwrites it silently (measured on
Dolt 2.4.2 and 2.7.2).
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from typing import overload

import pymysql

from ledger import db, server
from shared import locks, paths
from shared.refusals import refuse


BACKUP = "backup"
# Dolt's chunk-store file names: table files and archives are named by their content; the journal
# has one fixed name and is appended to.
TABLE_FILE = re.compile(r"[0-9a-v]{32}(\.darc)?")
JOURNAL_FILE = "v" * 32


def require_reader(conn: db.LedgerConnection) -> None:
    """LEDGER_PERMISSION unless the connection is the reader account, which db.ledger_accounts grants SELECT only."""
    if conn.role != "reader":
        raise refuse("LEDGER_PERMISSION", "this reader needs the reader account, not the writer")


@overload
def backup_path(profile: db.LedgerProfile, destination: Path) -> Path: ...


@overload
def backup_path(profile: db.LedgerProfile, destination: None = None) -> Path | None: ...


def backup_path(profile: db.LedgerProfile, destination: Path | None = None) -> Path | None:
    """The full-history backup of a profile: `<destination or backup_root>/backup`."""
    root = destination if destination is not None else profile.backup_root
    return None if root is None else Path(root) / BACKUP


def _link_store(backup: Path, store: Path) -> None:
    """Dolt's chunk store at `store` over the files of `backup`: table files are named by their content
    and never rewritten, so they are linked; the manifest and anything else Dolt may write on open
    (a journal) are copied, and the backup's lock is left behind, so nothing reaches the backup."""
    store.mkdir()
    for path in backup.iterdir():
        if path.name == "LOCK":
            continue
        if path.is_dir():
            _link_store(path, store / path.name)
        elif TABLE_FILE.fullmatch(path.name) and path.name != JOURNAL_FILE:
            (store / path.name).symlink_to(path.resolve())
        else:
            shutil.copy2(path, store / path.name)


def backup_head(backup: Path) -> str | None:
    """The research branch head of a dolt_backup copy; None when there is no backup. Dolt lists the
    branches of a repository in a new temporary directory (deleted afterwards) whose store links the
    backup's table files, so reading a head copies no history whatever the backup's size. A backup
    without a manifest, or a listing that fails, times out or returns no readable branch list, is
    DOLT_BACKUP. Dolt is this environment's: the path in service.json is where the service was first
    set up, which may be the other side of a container boundary. Without one this is DOLT_BINARY."""
    backup = Path(backup)
    if not backup.is_dir():
        return None
    if not (backup / "manifest").is_file():
        raise refuse("DOLT_BACKUP", f"the backup at {backup} holds no Dolt manifest", missing=(str(backup),))
    work = Path(tempfile.mkdtemp(prefix="backup-head-"))
    phase = "find Dolt"
    try:
        binary = server.binary(None)
        phase = "configure"
        environment = server.dolt_env(work / "home")
        server.dolt_home(work / "home", {**server.QUIET, **server.IDENTITY})
        phase = "open"
        repository = work / "repository"
        repository.mkdir()
        subprocess.run([binary, "init"], cwd=repository, env=environment, check=True, capture_output=True,
                       timeout=60)
        shutil.rmtree(repository / ".dolt" / "noms")
        _link_store(backup, repository / ".dolt" / "noms")
        phase = "list branches"
        listed = subprocess.run([binary, "sql", "-r", "json", "-q", "SELECT name, hash FROM dolt_branches"],
                                cwd=repository, env=environment, capture_output=True, text=True, timeout=600)
        if listed.returncode:
            raise refuse("DOLT_BACKUP", f"the branches of the backup at {backup} cannot be listed",
                         missing=(str(backup),))
        value = json.loads(listed.stdout or "{}")
        rows = value.get("rows", []) if isinstance(value, dict) else None
        if not isinstance(rows, list) or not all(isinstance(row, dict) and "name" in row and "hash" in row
                                                 for row in rows):
            raise refuse("DOLT_BACKUP", f"the backup at {backup} returned no readable branch list",
                         missing=(str(backup),))
        heads = {row["name"]: row["hash"] for row in rows}
        return heads.get(db.BRANCH)
    except subprocess.TimeoutExpired as exc:
        raise refuse("DOLT_BACKUP", f"the head of the backup at {backup} cannot be read "
                     f"({phase} timed out after {exc.timeout}s)", missing=(str(backup),)) from exc
    except (subprocess.CalledProcessError, OSError, ValueError) as exc:
        raise refuse("DOLT_BACKUP", f"the head of the backup at {backup} cannot be read ({type(exc).__name__})",
                     missing=(str(backup),)) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _inside_work_tree(path: Path) -> bool:
    return any((parent / ".git").exists() for parent in (path, *path.parents))


def _check_destination(profile: db.LedgerProfile, destination: Path) -> Path:
    destination = Path(destination).expanduser().absolute()
    if (destination.resolve().is_relative_to(Path(profile.service_root).resolve())
            or destination.resolve().is_relative_to(paths.REPOSITORY.resolve()) or _inside_work_tree(destination)):
        raise refuse("EXPORT_PATH_INVALID", f"{destination} lies inside the ledger service directory or a Git work tree",
                     missing=(str(destination),))
    if destination.exists() and not (destination / BACKUP).is_dir():
        raise refuse("EXPORT_PATH_INVALID", f"{destination} exists and holds no backup of ledger {profile.name}",
                     missing=(str(destination),))
    return destination


LOCK_SECONDS, LOCK_POLL = 900, 1.0  # how long a sync waits for another sync of its backup, and how often it looks


@contextmanager
def _backup_lock(target: Path):
    """One sync of `target` at a time (`ledger export` and the service's rounds both sync the research ledger's): two
    first backups would remove each other's `.partial` copy. An flock, waited for, beside it or in TRADE_LOCKS
    (shared.locks; compose's ledger, every sync of whose backups runs in its one container, since an flock on its bind
    mount of the backups does not exclude, #5884)."""
    place = locks.place(target.with_name(f".{target.name}.lock"), "backup")
    try:
        lock = open(place, "a+b")  # noqa: SIM115 (closed below)
    except OSError as exc:  # an unwritable backup directory, which a sync could not write either
        raise refuse("DOLT_BACKUP", f"dolt_backup sync to {target} failed: its lock {place} cannot be written "
                                    f"({(exc.strerror or str(exc)).lower()})", missing=(str(target),)) from exc
    with lock:
        deadline = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:  # a sync hung elsewhere must not hold the service's round for good
                    raise refuse("DOLT_BACKUP", f"another sync of {target} has held it for over {LOCK_SECONDS} s; "
                                                "nothing was synced", missing=(str(target),)) from None
                time.sleep(LOCK_POLL)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def sync_backup(profile: db.LedgerProfile, target: Path, head: str) -> str:
    """Sync the whole history to `target` and return the backup's head (one sync of it at a time: _backup_lock); a
    first backup is made beside it and renamed
    once whole, since Dolt leaves files without a manifest when its sync is interrupted or fails, which backup_head
    refuses. An existing backup whose head is no commit of the branch's history (a rewritten commit, or another
    database's backup) is BACKUP_DIVERGED: dolt_backup would overwrite it silently. A commit landing after `head` was
    read leaves a newer head in the backup; the backup is accepted when `head` is in that head's history."""
    try:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if target.is_dir():
            next(target.iterdir(), None)  # readable
    except OSError as exc:
        raise refuse("EXPORT_PATH_INVALID", f"the backup directory {target} cannot be created or read "
                                            f"({type(exc).__name__}: {exc.strerror})",
                     missing=(str(target),)) from exc
    with _backup_lock(target):
        return _sync_backup(profile, target, head)


def _sync_backup(profile: db.LedgerProfile, target: Path, head: str) -> str:
    existing = target.is_dir() and any(target.iterdir())  # again, under the lock
    previous = backup_head(target) if existing else None
    made = target if existing else target.with_name(target.name + ".partial")
    if not existing:
        shutil.rmtree(made, ignore_errors=True)  # an interrupted first backup's
    admin = server.admin(profile)
    try:
        with admin.cursor() as cursor:
            if existing:
                found = server.cursor_rows(cursor, "SELECT COUNT(*) FROM dolt_log(%s) WHERE commit_hash = %s",
                                           (db.BRANCH, previous))
                if previous is None or not found[0][0]:
                    raise refuse("BACKUP_DIVERGED", f"the backup head {previous} at {target} is no commit of the "
                                                    f"history of {profile.database}; nothing was synced",
                                 missing=(str(target),))
            cursor.execute("CALL DOLT_BACKUP('sync-url', %s)", (made.resolve().as_uri(),))
        if not existing:
            made.replace(target)
        synced = backup_head(target)
        with admin.cursor() as cursor:
            holds = synced == head or synced is not None and server.cursor_rows(
                cursor, "SELECT COUNT(*) FROM dolt_log(%s) WHERE commit_hash = %s", (synced, head))[0][0]
    except (pymysql.MySQLError, OSError) as exc:
        raise refuse("DOLT_BACKUP", f"dolt_backup sync to {target} failed: {str(exc.args[-1])[-300:]}",
                     missing=(str(target),)) from exc
    finally:
        admin.close()
    if synced is None or not holds:
        raise refuse("DOLT_BACKUP", f"the backup head {synced} at {target} does not hold the ledger head {head} in "
                                    f"its history", missing=(str(target),))
    return synced


def export(profile: db.LedgerProfile) -> dict:
    """`ledger export`: back_up to the profile's backup directory."""
    if profile.backup_root is None:
        raise refuse("BACKUP_TARGET_UNSET", f"profile {profile.name} declares no backup directory", missing=("backup",))
    return back_up(profile, Path(profile.backup_root))


def back_up(profile: db.LedgerProfile, destination: Path) -> dict:
    """Sync the full history to `<destination>/backup` (sync_backup); a backup of another history there is refused."""
    destination = _check_destination(profile, destination)
    with db.read_as_of(profile) as conn:
        require_reader(conn)
        head = db.head_commit(conn)
    backup = backup_path(profile, destination)
    return {"ledger_commit": sync_backup(profile, backup, head), "backup_path": str(backup)}
