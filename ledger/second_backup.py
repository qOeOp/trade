"""A second backup location for a ledger kept on this computer (docs/plans/product-distribution-20261208.zh.md §4.5).

The service backs such a ledger up beside itself (`<backup-root>/research/backup`), which survives a mistake but not
a lost disk; the IDE's page offers a second location, an external disk say, named by the user. It must be an existing
directory under the media directory the deployment shares with the ledger service (`--backup-media`, the directory
removable disks are mounted under, at the same path as on the host): the service never makes the location itself, so
a disk that is not plugged in is never stood in for by an empty directory where it would be mounted. The location
holds the same full-history backup as the first (`<location>/backup`, admin.sync_backup).

The choice is the service directory's `second-backup.json` (FILE), with the head and time of the last sync there. The
service's rounds sync the location whenever it is reachable and behind the ledger's head; while it is not (the disk
is unplugged) the first backup goes on and the page shows when the second one last synced.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path

from ledger import admin, db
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
    nothing was done. Its refusals are admin.sync_backup's."""
    named = chosen(service_root)
    if named is None or named.get("head") == head or not available(Path(named["path"])):
        return None
    synced = admin.sync_backup(profile, admin.backup_path(profile, Path(named["path"])), head)
    if chosen(service_root) == named:  # not renamed meanwhile
        profiles.private_write(service_root / FILE, {**named, "head": synced,
                                                     "synced_at": datetime.now(UTC).isoformat(timespec="seconds")})
    return synced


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
    named) with whether it is reachable now, and whether the deployment shares a disk directory at all."""
    first = admin.backup_path(profile)
    named = chosen(service_root)
    return {"first": {"path": None if first is None else str(first), "synced_at": synced_at(first)},
            "second": None if named is None else {"path": named["path"], "available": available(Path(named["path"])),
                                                  "synced_at": named.get("synced_at")},
            "media": None if media is None else str(media)}
