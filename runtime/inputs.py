"""A market export in a Docker volume on Docker Desktop, kept as long as the export is (`mounted`, `release`).

On Docker Desktop a bind mount reaches the VM through VirtioFS, and a native stage reading its export there takes
about twice its CPU time in wall time (#5907, measured with the owner's history tests running beside it: 30 against
14 min for one 525-contract replay, 178 against 94 s for 66 contracts, the same CPU time). Where this process's
TMPDIR is a Docker Desktop share (a macOS host, or a fakeowner bind mount in a container: mcp's), an export root is
copied into an inputs volume (runtime.container.INPUTS_VOLUME) through a fill container that is never started
(`docker cp`, about 60 MiB/s), and the identity probe and the stages mount that volume read-only.

The copy is made once for an export, not once for a replay (#6190). The volume's name is the export: its root and
what every file under it is (`_content`), so each process of one temporary root finds the volume an earlier one
filled, and a root that changed in any way (a cached root gains contracts) is another volume, never a stale one. A
volume is whole exactly when its keeper exists (runtime.container.fill_commands); a process reading it holds a
shared lock on the volume's lock file, one filling or removing it the exclusive lock, so no volume goes while a
replay is between two stages. What removes it: the release of a fresh export, whose root goes with its replay; the
next fill under this temporary root, once its export root is gone or has changed, or the volumes no process holds
exceed KEPT_BYTES (a killed filler's partial volume too); and the start of the service that owns the temporary root (mcp_service.sweep), which removes them all when Docker answers it at once.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import suppress
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading

from runtime import container
from shared import locks
from shared.errors import Refusal
from shared.refusals import refuse

REFUSED = "DOCKER_API_REFUSED"  # deploy/docker-api's answer: one older than the inputs volumes refuses the fill
# A file up to this size is named by its bytes, a larger one by its modification time: an export writes its lifecycle
# evidence (notices of some KiB) again each time, the same bytes. Opening them costs about 3 ms a file through
# VirtioFS: 5 s for a 525-contract root's 1 600 such files, against the 2 min its copy takes.
SMALL = 1 << 16
# The volumes no process holds stay up to this many bytes, the newest first: the Docker VM's disk also holds the
# images and the volumes in use, and a kept volume only saves a copy.
KEPT_BYTES = 16 << 30
_held: dict[str, tuple[Path | container.Volume, int | None]] = {}  # each export root's mount source and held lock
_filling: dict[str, threading.Lock] = {}
_lock = threading.Lock()


def wanted() -> bool:
    """Whether stages read exports from a volume: on Docker Desktop, where TMPDIR reaches the VM through VirtioFS."""
    return sys.platform == "darwin" or locks.mount_type(Path(tempfile.gettempdir())) == container.DESKTOP_SHARE


def _content(root: Path) -> tuple[str, int]:
    """What a copy of `root` would hold, and its bytes: the root, each directory, and each file with its size and its
    bytes' hash (up to SMALL) or its modification time."""
    lines, total = [os.path.realpath(root)], 0
    for directory, names, files in os.walk(root):
        names.sort()
        lines += [(Path(directory) / name).relative_to(root).as_posix() + "/" for name in names]
        for name in sorted(files):
            path = Path(directory) / name
            found = path.lstat()
            small = stat.S_ISREG(found.st_mode) and found.st_size <= SMALL
            what = hashlib.sha256(path.read_bytes()).hexdigest() if small else found.st_mtime_ns
            lines.append(f"{path.relative_to(root).as_posix()}\0{found.st_size}\0{what}")
            total += found.st_size
    return "\n".join(lines), total


def _docker(run: Callable, *argv: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return run(["docker", *argv], capture_output=True, text=True, check=False, timeout=timeout)


def _lock_of(volume: str) -> int:
    return os.open(locks.place(Path(tempfile.gettempdir()) / f"{volume}.lock", "inputs"), os.O_RDWR | os.O_CREAT, 0o600)


def mounted(identity: Mapping, root: Path, stage: str, run: Callable = subprocess.run) -> Path | container.Volume:
    """The mount source of the export at `root` for the stage container `stage`: `root` itself, or on Docker
    Desktop its inputs volume, which this process then holds until `release`; filled by the first process that asks
    for this export (the fill container is `stage`-fill), found whole by every later one. Where docker-api refuses
    the fill (its pinned image predates the volumes), the stages read `root` as before. A volume that cannot be filled (a
    full Docker disk) is refused RUNTIME_UNAVAILABLE."""
    if not wanted():
        return Path(root)
    try:
        return _mount(identity, root, stage, run)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise refuse("RUNTIME_UNAVAILABLE", f"the export could not be copied into a Docker volume: {exc}",
                     missing=("docker",)) from exc


def _mount(identity: Mapping, root: Path, stage: str, run: Callable) -> Path | container.Volume:
    key = str(root)
    with _lock:
        filling = _filling.setdefault(key, threading.Lock())
    with filling:
        if key in _held:
            return _held[key][0]
        volume = container.Volume(container.inputs_volume_name(_content(Path(root))[0]))
        kept = ["container", "inspect", container.keeper(volume)]
        try:
            lock = _lock_of(volume.name)
        except Refusal as exc:  # LOCK_UNSAFE: a service without TRADE_LOCKS
            print(f"the stages read {root} through its bind mount: {exc}", file=sys.stderr)
            _held[key] = (Path(root), None)
            return Path(root)
        try:
            while True:
                fcntl.flock(lock, fcntl.LOCK_SH)
                if _docker(run, *kept).returncode == 0:
                    _held[key] = (volume, lock)
                    return volume
                fcntl.flock(lock, fcntl.LOCK_UN)  # not upgraded: two readers upgrading wait for each other
                fcntl.flock(lock, fcntl.LOCK_EX)  # waits for another process's fill of this volume
                if _docker(run, *kept).returncode != 0:
                    if not _fill(identity, volume, Path(root), stage + container.FILL_SUFFIX, run):
                        os.close(lock)
                        _held[key] = (Path(root), None)
                        return Path(root)
                    with suppress(OSError, subprocess.SubprocessError):  # what it leaves, the next fill removes
                        _sweep(volume, run)
                fcntl.flock(lock, fcntl.LOCK_UN)
        except BaseException:
            os.close(lock)
            raise


def _fill(identity: Mapping, volume: container.Volume, root: Path, fill: str, run: Callable) -> bool:
    """Copy `root` into `volume` and create its keeper; False where docker-api refuses the volume. A failed copy
    leaves neither the fill container nor the volume."""
    try:
        for command in container.fill_commands(dict(identity), volume, root, fill):
            done = run(command, capture_output=True, text=True, check=False, timeout=3600)
            if done.returncode != 0 and REFUSED in done.stderr and command[1] == "create":
                print(f"the stages read {root} through its bind mount: docker-api refused the inputs volume "
                      f"({done.stderr.strip()[-300:]})", file=sys.stderr)
                return False
            if done.returncode != 0:
                raise RuntimeError(f"{' '.join(command[:3])} failed: {done.stderr.strip()[-500:]}")
    except BaseException:
        _remove(run, volume.name, fill, container.keeper(volume))
        raise
    return True


def _remove(run: Callable, volume: str, *containers: str) -> None:
    """Remove `volume` with the inputs containers that mount it, unless another container mounts it too (a stage its
    killed replay left): then all stay, for the next fill or the service's start, so that no volume is left that no
    inputs container names."""
    with suppress(OSError, subprocess.SubprocessError):
        mounting = _docker(run, "ps", "--all", "--filter", f"volume={volume}", "--format", "{{.Names}}", timeout=60)
        if mounting.returncode == 0 and set(mounting.stdout.split()) <= set(containers):
            _docker(run, "rm", "--force", *containers)
            _docker(run, "volume", "rm", volume)


def _stands(root: str, volume: str) -> int | None:
    """The bytes of the export at `root` while it is still what `volume` is the copy of; else None."""
    try:
        content, size = _content(Path(root)) if Path(root).is_dir() else ("", 0)
    except OSError:  # it changes as it is read: the next fill decides
        return 0
    return size if container.inputs_volume_name(content) == volume else None


def _sweep(filled: container.Volume, run: Callable) -> None:
    """Remove the inputs volumes of this temporary root that no process holds and that are not to be kept: one whose
    keeper names an export root that is gone or has changed since, one a killed process left half filled (only its
    fill container names it), and the older ones beyond KEPT_BYTES. A volume another process reads or fills is
    locked, and stays."""
    listed = _docker(run, "ps", "--all", "--no-trunc", "--filter", f"label={container.KEPT}", "--filter",
                     f"label={container.OWNER}={os.path.realpath(tempfile.gettempdir())}",
                     "--format", "{{.Names}}\t{{.Label \"" + container.KEPT + "\"}}\t{{.Mounts}}", timeout=60).stdout
    found: dict[str, tuple[list[str], list[str]]] = {}  # each volume's inputs containers, and its keeper's export root
    for name, made, mounts in (([*line.split("\t"), "", ""])[:3] for line in listed.splitlines()):  # the newest first
        for volume in (mount for mount in mounts.split(",") if container.INPUTS_VOLUME.fullmatch(mount)):
            names, roots = found.setdefault(volume, ([], []))
            names.append(name)
            roots += [] if name.endswith(container.FILL_SUFFIX) else [made]
    kept = 0
    for volume, (names, roots) in found.items():
        if volume == filled.name:
            continue
        lock = _lock_of(volume)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            size = _stands(roots[0], volume) if roots else None
            if size is None or kept + size > KEPT_BYTES:
                _remove(run, volume, *names)
            else:
                kept += size
        except BlockingIOError:
            pass
        finally:
            os.close(lock)


def release(root: Path, kept: bool, run: Callable = subprocess.run) -> None:
    """Let go of the inputs volume of the export at `root`, if this process holds one; unless the export is `kept`
    (a cached one, whose volume the next replay of it reads), remove it."""
    with _lock:
        volume, lock = _held.pop(str(root), (None, None))
        _filling.pop(str(root), None)
    if lock is not None:
        os.close(lock)
    if isinstance(volume, container.Volume) and not kept:
        _remove(run, volume.name, container.keeper(volume))
