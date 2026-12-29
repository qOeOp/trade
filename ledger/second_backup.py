"""A second backup location for a ledger kept on this computer (docs/plans/product-distribution-20261208.zh.md §4.5).

The service backs such a ledger up beside itself (`<backup-root>/research/backup`), which survives damaged data but not
a lost disk; the IDE's page offers a second location, an external disk say, named by the user. It must be an existing
directory under the media directory the deployment shares with the ledger service (`--backup-media`, the directory
removable disks are mounted under, at the same path as on the host): the service never makes the location itself, so
a disk that is not plugged in is never stood in for by an empty directory where it would be mounted. The location
holds the same full-history backup as the first (`<location>/backup`, admin.sync_backup).

The choice is the service directory's `second-backup.json` (FILE), with the head and time of the last sync there and
why the last attempt failed, if it did. The
service's rounds sync the location whenever it is reachable and behind the ledger's head; while it is not (the disk
is unplugged) the first backup goes on and the page shows when the second one last synced.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path

from ledger import admin, db, first_run, publish
from shared import profiles
from shared.refusals import refuse

FILE = "second-backup.json"


def chosen(service_root: Path) -> dict | None:
    """The location the user named (`path`) with its last sync (`head`, `synced_at`); None when none was named."""
    try:
        found = json.loads((service_root / FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return found if isinstance(found, dict) and isinstance(found.get("path"), str) else None


def choose(service_root: Path, media: Path | None, backup_root: Path, text: str) -> dict:
    """Name `text` the second location, refused unless it is an existing, writable directory under `media` and apart
    from the first backup; one named before is replaced, its backup left where it is."""
    if media is None:
        raise refuse("BACKUP_LOCATION_INVALID", "this deployment shares no disk directory with the ledger service",
                     missing=("TRADE_BACKUP_MEDIA",), expected="TRADE_BACKUP_MEDIA in the deployment's .env, such "
                                                              "as /Volumes on macOS")
    location = Path(text.strip())
    if not location.is_absolute():
        raise refuse("BACKUP_LOCATION_INVALID", f"{text!r} is not an absolute path", missing=(text,))
    try:
        resolved = location.resolve(strict=True)
    except OSError as exc:
        raise refuse("BACKUP_LOCATION_INVALID", f"{location} does not exist: plug the disk in and make the "
                                                "directory first", missing=(str(location),)) from exc
    if not resolved.is_dir() or not resolved.is_relative_to(media.resolve()) or resolved == media.resolve():
        raise refuse("BACKUP_LOCATION_INVALID", f"{location} is not a directory under {media}", missing=(str(location),),
                     expected=f"a directory on a disk under {media}")
    if resolved.is_relative_to(backup_root.resolve()) or backup_root.resolve().is_relative_to(resolved):
        raise refuse("BACKUP_LOCATION_INVALID", f"{location} holds or is inside the first backup, {backup_root}",
                     missing=(str(location),))
    if not os.access(resolved, os.W_OK | os.X_OK):
        raise refuse("BACKUP_LOCATION_INVALID", f"the ledger service cannot write {location}", missing=(str(location),))
    value = {"path": str(location), "head": None, "synced_at": None}
    profiles.private_write(service_root / FILE, value)
    return value


def available(location: Path) -> bool:
    try:
        return location.is_dir()
    except OSError:
        return False


def sync(profile: db.LedgerProfile, service_root: Path, head: str) -> str | None:
    """Sync the second location to `head` when one is named, reachable and behind; the head synced, or None when
    nothing was done. Behind is read from the backup there, not from the file, so a backup removed or a disk swapped
    since is synced again. A failed sync is kept in the file (`error`) for the page, then raised: admin.sync_backup's
    refusals."""
    named = chosen(service_root)
    if named is None or not available(Path(named["path"])):
        return None
    target = admin.backup_path(profile, Path(named["path"]))
    if named.get("head") == head and _head(target) == head:
        return None
    try:
        synced = admin.sync_backup(profile, target, head)
    except Exception as exc:
        _note(service_root, named, error=str(exc) or type(exc).__name__)
        raise
    _note(service_root, named, head=synced, synced_at=datetime.now(UTC).isoformat(timespec="seconds"), error=None)
    return synced


def keep(ledger: str) -> None:
    """Sync the second location of the ledger named `ledger`, one kept here (no remote; a mirror has none): when the page
    names it and in each of the service's rounds. It never raises: the server outlives any failure and the next round
    tries again, while the page shows why (sync)."""
    def step() -> None:
        profile = db.load_profile(ledger)
        if profile.kind is None:
            return
        with db.connect(profile, "reader") as conn:
            if publish.state(conn)["remote"] is not None:
                return
            head = db.head_commit(conn)
        if sync(profile, Path(profile.service_root), head):
            first_run.log(f"synced the second backup to {head}")
    first_run.attempt("second backup", step)


def _head(backup: Path) -> str | None:
    try:
        return admin.backup_head(backup)
    except Exception:  # noqa: BLE001 (an unreadable backup is synced again, which says what is wrong)
        return None


def _note(service_root: Path, named: dict, **changes: str | None) -> None:
    if chosen(service_root) == named:  # not renamed meanwhile
        profiles.private_write(service_root / FILE, {**named, **changes})


def synced_at(backup: Path | None) -> str | None:
    """When a backup last synced: its manifest's time, which a sync writes last."""
    try:
        if backup is None:
            return None
        return datetime.fromtimestamp((backup / "manifest").stat().st_mtime, UTC).isoformat(timespec="seconds")
    except OSError:
        return None


def status(profile: db.LedgerProfile, service_root: Path, media: Path | None) -> dict:
    """The page's view of the backups: the first one's path and last sync, the second location (None when none is
    named) with whether it is reachable now, its last sync and why the last attempt failed (`error`, None once one
    succeeds), and whether the deployment shares a disk directory at all."""
    first = admin.backup_path(profile)
    named = chosen(service_root)
    return {"first": {"path": None if first is None else str(first), "synced_at": synced_at(first)},
            "second": None if named is None else {"path": named["path"], "available": available(Path(named["path"])),
                                                  "synced_at": named.get("synced_at"), "error": named.get("error")},
            "media": None if media is None else str(media)}
