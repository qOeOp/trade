"""Where an fcntl lock file lies (`directory`, `place`): `TRADE_LOCKS` when set, else the place its caller names.

An flock excludes the processes of one kernel, and only on a file system that carries it. A Docker Desktop bind mount
(mount type `fakeowner`) does not: a second process in the container, in another container or on the host takes a
lock the first holds (measured, #5884). So compose sets `TRADE_LOCKS` for each service that takes a lock to a
directory in its own file system or on a named volume, where every writer of that lock runs, and a lock on such a
mount is refused (LOCK_UNSAFE) instead of being taken for nothing.

`Room` is the bytes that processes share there: held by a lock file each, and waited for in arrival order.

One file there is no lock: `HOLD`, the services' pending upgrade (`hold`, `held`; #5898).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
import fcntl
import hashlib
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote, unquote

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


class Room:
    """Bytes the processes of one kernel share, given in arrival order. In `folder` (a lock directory) each holder has a
    file `<held><label>-*` with its bytes and each one that waits a ticket `<wait><time>-*`, flocked, so either goes with
    the process that made it. One more lock, `<lock>`, makes a look and the file it makes one step: no look finds a file
    before its flock and its text are on it."""

    def __init__(self, folder: Path, lock: str, held: str, wait: str):
        self.folder, self.lock, self.holds, self.waits = folder, lock, held, wait

    @contextlib.contextmanager
    def _step(self) -> Iterator[None]:
        with open(self.folder / self.lock, "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def _live(self, prefix: str) -> dict[str, str]:
        """The files of `prefix` whose holder runs, by name, with their text; one whose holder ended is removed."""
        found = {}
        for path in sorted(self.folder.glob(prefix + "*")):
            try:
                with open(path) as held:
                    try:
                        fcntl.flock(held.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    except BlockingIOError:
                        found[path.name] = held.read()
                    else:
                        path.unlink(missing_ok=True)
            except FileNotFoundError:  # released while listed
                continue
        return found

    def _bytes(self) -> int:
        return sum(int(text) for text in self._live(self.holds).values())

    def _new(self, name: str, text: str = ""):
        handle = open(self.folder / f"{name}{uuid.uuid4().hex}", "w")  # noqa: SIM115 (held until release)
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(text)
        handle.flush()
        return handle

    def held(self) -> int:
        """The bytes held now."""
        with self._step():
            return self._bytes()

    def holders(self) -> dict[str, list[int]]:
        """The bytes of each hold now, by the label it was taken with."""
        found: dict[str, list[int]] = {}
        with self._step():
            for name, text in self._live(self.holds).items():
                label = unquote(name.removeprefix(self.holds).rpartition("-")[0])
                found.setdefault(label or "an unnamed use", []).append(int(text))
        return found

    def take(self, grant: Callable[[int], int | None], ticket=None, label: str = "") -> tuple:
        """(a hold of the bytes `grant` gives beside those held now, None), or (None, the ticket to ask again with)
        while it gives None or an earlier ticket waits, in which case it is not asked. `label` says whose the hold is
        (`holders`). Give either back with `release`; a ticket goes once its hold is made."""
        with self._step():
            queued = any(ticket is None or name < Path(ticket.name).name for name in self._live(self.waits))
            size = None if queued else grant(self._bytes())
            if size is None:
                return None, ticket or self._new(f"{self.waits}{time.time_ns():020d}-")
            handle = self._new(f"{self.holds}{quote(label, safe=' ')}-", str(size))
            if ticket is not None:
                self.release(ticket)
            return handle, None

    @staticmethod
    def release(handle) -> None:
        with contextlib.closing(handle):
            Path(handle.name).unlink(missing_ok=True)

    @contextlib.contextmanager
    def hold(self, label: str, what: str, grant: Callable[[int], int | None], says: Callable[[int], str],
             poll: float) -> Iterator[None]:
        """Holds the bytes `grant` gives (`take`) while the block runs. While there are none it waits, looking every
        `poll` seconds, and tells stderr (a task's progress) that `label` waits for `what`, with what `says` makes of
        the bytes held then, and in the end for how long it did."""
        handle, ticket = self.take(grant, label=label)
        try:
            if handle is None:
                began = time.monotonic()
                print(f"{label} waits for {what} {says(self.held())}", file=sys.stderr, flush=True)
                while handle is None:
                    time.sleep(poll)
                    handle, ticket = self.take(grant, ticket, label)
                print(f"{label} starts after waiting {round(time.monotonic() - began)} s for {what}", file=sys.stderr,
                      flush=True)
            yield
        finally:
            for file in (handle, ticket):
                if file is not None:
                    self.release(file)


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
    kind = mount_type(folder)
    if kind in NOT_EXCLUDING:
        raise refuse("LOCK_UNSAFE", f"{folder} is on a {kind} mount, where an flock does not exclude another "
                                    "process; nothing was locked", missing=(str(folder),))


def mount_type(folder: Path) -> str | None:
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
