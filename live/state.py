"""Private immutable inputs and append-only host observations for one execution account."""

from __future__ import annotations

from collections.abc import Callable, Collection
from contextlib import contextmanager, suppress
import fcntl
import json
import hashlib
import os
from pathlib import Path
import re
import stat
import time

from engine.live_errors import LiveRefusal
from engine.live_venue import MANIFEST_FORMAT


RUN_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,23}\Z")


def root_key(root: Path) -> str:
    """A Live root's part of its replays' stage container names, the same for any spelling of the root: Docker names
    are global to the host, so another Live root's replays never share them (#4998)."""
    return hashlib.sha256(str(Path(root).expanduser().absolute()).encode()).hexdigest()[:10]


def fail(code: str, message: str):
    return LiveRefusal(code, message)


def private_directory(path: Path) -> Path:
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise fail("LIVE_DIRECTORY", "Live custody cannot use a symbolic-link directory")
    path = path.resolve()
    if not path.exists():
        created = []
        parent = path
        while not parent.exists():
            created.append(parent)
            parent = parent.parent
        path.mkdir(mode=0o700, parents=True)
        for item in created:
            fsync_parent(item)
    mode = path.stat()
    if not stat.S_ISDIR(mode.st_mode) or mode.st_mode & 0o077:
        raise fail("LIVE_DIRECTORY", "Live custody requires a private directory (mode 0700)")
    return path


def directory(root: Path, run_id: str) -> Path:
    path = os.path.normpath(f"runs/{run_id}")
    # RUN_ID admits no separator or dot; CodeQL's path query recognizes only the containment check.
    if not RUN_ID.fullmatch(run_id) or not path.startswith("runs/"):
        raise fail("LIVE_RUN_ID", "run-id must contain 1–24 lowercase letters, digits or hyphens")
    return root / path


def fsync_parent(path: Path) -> None:
    descriptor = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_new(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    fsync_parent(path)


def replace(path: Path, data: bytes) -> None:
    """Make `data` the whole private file at `path`, durable on return: a temporary sibling written and fsynced,
    renamed over `path`, then the directory fsynced. Callers serialize the writers of `path`; a temporary left by a
    write that died is removed by the next one."""
    temporary = path.with_name("." + path.name + ".partial")
    temporary.unlink(missing_ok=True)
    try:
        write_new(temporary, data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    fsync_parent(path)


@contextmanager
def lock(path: Path, *, blocking: bool = True, wait: float = 0, regular: Callable[[], Exception] | None = None):
    """Yield whether this process holds an exclusive lock on the private file at `path` (created 0600, never through
    a link). Blocking waits for it; otherwise it is tried for up to `wait` seconds. With `regular`, a lock that is not
    a regular file raises regular()."""
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "r+") as stream:
        if regular is not None and not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise regular()
        if blocking:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield True
            return
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(.2)
        yield True


def encode(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def malformed() -> LiveRefusal:
    return fail("LIVE_RECORD_UNAVAILABLE", "the private Live record is absent or malformed")


def read(path: Path) -> dict:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError
            value = json.load(stream)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (OSError, ValueError, TypeError) as exc:
        raise malformed() from exc


SHAPES = {"source": dict, "candidate": dict, "candidate.revision": int, "config": dict, "symbols": list, "evidence": list}  # every other part is text


def declared(manifest: dict, *names: str) -> None:
    """Refuse a manifest without one of these parts ("runtime.image_ref" is runtime's image_ref) as one that cannot be
    read: valid JSON is not yet a whole manifest (#6234). Asked where a part is read, so a run is refused only what it
    lacks: its stop, and the release of a run proven over, need less than its start."""
    for name in names:
        value: object = manifest
        for part in name.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if (not isinstance(value, SHAPES.get(name, str))
                or name == "config.memory" and not re.fullmatch(r"[0-9]+[mg]", str(value))):
            raise malformed()


def append(path: Path, event: str, run_id: str, **details) -> None:
    append_row(path, {"event": event, "run_id": run_id, "observed_ns": time.time_ns(), **details})


def append_row(path: Path, row: dict) -> None:
    """`row` appended to the private journal `path` and durable (its file and directory synced) before returning; a
    write that fails partway (a full disk) is taken back, so the journal ends in a whole line and the caller raises."""
    data = encode(row)
    descriptor = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        size = os.fstat(descriptor).st_size
        try:
            while data:
                data = data[os.write(descriptor, data):]
            os.fsync(descriptor)
        except OSError:
            with suppress(OSError):
                os.ftruncate(descriptor, size)
                os.fsync(descriptor)
            raise
    finally:
        os.close(descriptor)
    fsync_parent(path)


def journal(path: Path, named: Collection[str] | None = None) -> tuple[list[dict], bytes]:
    """The journal's whole rows, those of the events `named` when given, and the bytes of a final line cut short (b""
    without one): a write that never completed, so what it was about to say never took effect. A malformed line
    anywhere else refuses, whatever is named. A run's own journal grows as long as it lasts and all its rows take
    about seven times its size, so a reader in a small container names the events it reads (#6711)."""
    if not path.exists():
        return [], b""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as stream:
            result: list[dict] = []
            for line in stream:
                if not line.endswith(b"\n"):
                    return result, line
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError
                if named is None or row.get("event") in named:
                    result.append(row)
        return result, b""
    except (OSError, ValueError, TypeError) as exc:
        raise _incomplete() from exc


def _incomplete() -> Exception:
    return fail("LIVE_JOURNAL_UNAVAILABLE", "the Live journal is incomplete; retain it for reconciliation")


def events(path: Path, named: Collection[str] | None = None) -> list[dict]:
    rows, cut = journal(path, named)
    if cut:  # evidence of an unresolved action, never a completed one
        raise _incomplete()
    return rows


def _aside(path: Path, launch: dict) -> Path:
    return path.with_name(f"{path.name}.cut-{launch['observed_ns']}")


def set_cut_aside(path: Path, launch: dict) -> None:
    """Move a final line cut short, which the runner of `launch` left, out of the journal into
    <path>.cut-<that launch's observed_ns>, kept as evidence, so what is appended next starts a line of its own. The
    copy is durable first; a call cut short is finished by the next."""
    _, cut = journal(path, ())
    if not cut:
        return
    descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        offset = os.fstat(descriptor).st_size - len(cut)
        replace(_aside(path, launch), cut)
        os.ftruncate(descriptor, offset)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def was_cut(path: Path, launch: dict) -> bool:
    """Whether the journal's final line is cut short, or the one `launch`'s runner left was set aside."""
    if journal(path, ())[1]:
        return True
    aside, kept = os.path.realpath(_aside(path, launch)), os.path.realpath(path.parent) + os.sep
    return not aside.startswith(kept) or os.path.lexists(aside)  # a link that leads out of the run is no whole journal


def since_removal(directory: Path) -> list[dict]:
    """A run's lifecycle rows after its latest removal (`recycled`): only these describe its current resources."""
    rows = events(directory / "lifecycle.jsonl")
    last = max((index for index, row in enumerate(rows) if row["event"] == "recycled"), default=-1)
    return rows[last + 1:]


@contextmanager
def serialized(root: Path):
    root = private_directory(root)
    with lock(root / "account.lock"):
        yield root


@contextmanager
def existing(root: Path, *, exclusive: bool = False, blocking: bool = True):
    """Lock an existing private root without creating or replacing its original inode.

    This coordinates with host commands only. Native journals have their own writer,
    so readers still have to treat incomplete native evidence as unknown.
    """
    root = root.expanduser().absolute()
    try:
        if root.is_symlink() or root.resolve() != root:
            raise ValueError
        mode = root.stat()
        if not stat.S_ISDIR(mode.st_mode) or mode.st_mode & 0o077:
            raise ValueError
        descriptor = os.open(root / "account.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except (OSError, ValueError) as exc:
        raise fail("LIVE_RECORD_UNAVAILABLE", "the private Live root is not available for observation") from exc
    with os.fdopen(descriptor, "rb") as stream:
        original = os.fstat(stream.fileno())
        if not stat.S_ISREG(original.st_mode):
            raise fail("LIVE_RECORD_UNAVAILABLE", "the private Live lock is not a regular file")
        fcntl.flock(stream, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | (0 if blocking else fcntl.LOCK_NB))
        current = (root / "account.lock").lstat()
        if (current.st_dev, current.st_ino) != (original.st_dev, original.st_ino):
            raise fail("LIVE_RECORD_UNAVAILABLE", "the private Live lock identity changed")
        yield root


def earlier(directory: Path) -> bool:
    """A run an earlier version prepared: its manifest names another format. 0.x keeps no compatibility between
    versions (the user, 2026-11-14): such a run stays on disk, and no listing, release check or operation reads it."""
    try:
        return read(directory / "inputs" / "manifest.json").get("format") != MANIFEST_FORMAT
    except LiveRefusal:
        return False  # no manifest yet: a preparation of this version, read and refused as it is


def listed(root: Path) -> list[str]:
    """The IDs of the account's runs of this version (earlier: no other is read); anything else under runs/ is skipped."""
    directory = root / "runs"
    return [] if not directory.is_dir() or directory.is_symlink() else sorted(
        path.name for path in directory.iterdir() if RUN_ID.fullmatch(path.name) and path.is_dir()
        and not path.is_symlink() and not earlier(path))


def retained(root: Path) -> list[Path]:
    """The account's run directories of this version (earlier: no other is read), read strictly: ValueError when runs/
    holds anything but run directories, so a check that must see every run never passes beside an unknown one."""
    directory = root / "runs"
    if not os.path.lexists(directory):
        return []
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("the retained runs directory is unavailable")
    items = sorted(directory.iterdir())
    if any(item.is_symlink() or not item.is_dir() or not RUN_ID.fullmatch(item.name) for item in items):
        raise ValueError("the retained runs directory holds an unknown entry")
    return [item for item in items if not earlier(item)]
