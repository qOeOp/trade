"""Where an fcntl lock file lies (`directory`, `place`): `TRADE_LOCKS` when set, else the place its caller names.

An flock excludes the processes of one kernel, and only on a file system that carries it. A Docker Desktop bind mount
(mount type `fakeowner`) does not: a second process in the container, in another container or on the host takes a
lock the first holds (measured, #5884). So compose sets `TRADE_LOCKS` for each service that takes a lock to a
directory in its own file system or on a named volume, where every writer of that lock runs, and a lock on such a
mount is refused (LOCK_UNSAFE) instead of being taken for nothing.

One file there is no lock: `HOLD`, the services' pending upgrade (`hold`, `held`; #5898).
"""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

from shared.refusals import refuse

MOUNTINFO = Path("/proc/self/mountinfo")  # Linux only; elsewhere (the macOS host) no mount is checked
NOT_EXCLUDING = frozenset({"fakeowner"})


def directory(default: Path) -> Path:
    """The lock directory: TRADE_LOCKS when set, else `default`; made, and refused on a mount flock does not hold on."""
    folder = Path(os.environ["TRADE_LOCKS"]) if os.environ.get("TRADE_LOCKS") else Path(default)
    folder.mkdir(parents=True, exist_ok=True)
    _check(folder)
    return folder


def place(default: Path, label: str) -> Path:
    """The lock file `default` names, or under TRADE_LOCKS one named by `label` and `default`, so locks of two
    directories never share a file there. Its directory must exist when TRADE_LOCKS is unset."""
    if not os.environ.get("TRADE_LOCKS"):
        _check(Path(default).parent)
        return Path(default)
    digest = hashlib.sha256(str(Path(default).absolute()).encode()).hexdigest()[:16]
    return directory(Path(os.environ["TRADE_LOCKS"])) / f"{label}-{digest}"


HOLD = "upgrade-pending"
HOLD_SECONDS = 6 * 3600  # a hold the entry no longer renews lapses: its release went, or no session watches


def hold() -> bool:
    """Mark the services' upgrade pending (the entry, through mcp_service.tasks): touch HOLD in TRADE_LOCKS, the
    services' own file system, which their upgrade recreates without it. Whether it is marked: not without
    TRADE_LOCKS."""
    if not os.environ.get("TRADE_LOCKS"):
        return False
    (directory(Path(os.environ["TRADE_LOCKS"])) / HOLD).touch()
    return True


def held(folder: Path) -> bool:
    """Whether `folder` (a lock directory) holds a HOLD touched within HOLD_SECONDS."""
    try:
        return time.time() - (Path(folder) / HOLD).stat().st_mtime < HOLD_SECONDS
    except FileNotFoundError:
        return False


def _check(folder: Path) -> None:
    kind = _mount_type(folder)
    if kind in NOT_EXCLUDING:
        raise refuse("LOCK_UNSAFE", f"{folder} is on a {kind} mount, where an flock does not exclude another "
                                    "process; nothing was locked", missing=(str(folder),))


def _mount_type(folder: Path) -> str | None:
    """The type of the mount holding `folder` (the longest mount point above it), or None without a mount table."""
    try:
        lines = MOUNTINFO.read_text().splitlines()
    except OSError:
        return None
    path, best, kind = Path(folder).resolve(), -1, None
    for line in lines:
        fields = line.split(" - ", 1)
        if len(fields) != 2:
            continue
        point = Path(_unescape(fields[0].split()[4]))
        if path.is_relative_to(point) and len(point.parts) >= best:  # a later mount over the same point wins
            best, kind = len(point.parts), fields[1].split()[0]
    return kind


def _unescape(text: str) -> str:
    """A mountinfo path, whose space, tab, newline and backslash are written as octal escapes."""
    for code in ("040", "011", "012", "134"):
        text = text.replace("\\" + code, chr(int(code, 8)))
    return text
