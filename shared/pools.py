"""A pool of worker processes that keep to one thread per native library and that an error or a stop ends at once
(`pools.worker_pool`, `pools.stop`), the refusal of what met the container's limits (`pools.coded`) and the room the
work of every process in the container takes from its memory limit (`pools.room`)."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
import contextlib
from contextlib import contextmanager
import errno
import fcntl
import multiprocessing
import os
from pathlib import Path
import sys
import threading
import time
import uuid

from shared import locks
from shared.errors import Refusal
from shared.refusals import refuse

# A worker is the parallelism: its libraries' own thread pools, sized by the host's CPUs, only count against the
# service's process limit. On 16 CPUs one export held 184 tasks (#6054), and 89 with Nautilus's tokio runtime alone left
# at its 16 threads, so that six at once met the MCP service's 512. With these six hold 230, and the bytes are the same.
WORKER_THREADS = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "ARROW_IO_THREADS": "1",
                  "TOKIO_WORKER_THREADS": "1"}

_POOLS: list[dict[str, str | None]] = []  # this process's open worker pools; the first holds what the names were
_OPEN: list[ProcessPoolExecutor] = []
_POOLS_LOCK = threading.Lock()

CGROUP = Path("/sys/fs/cgroup")  # cgroup v2, the container's own; elsewhere (macOS) there is no limit to meet
# A pool with work left whose workers used no CPU in QUIET looks LOOK seconds apart, after a thread or process was
# refused, waits for good (_watch).
LOOK, QUIET = 5.0, 12


def _count(file: str, name: str) -> int:
    """The counter `name` of the cgroup's `file`; 0 without one."""
    try:
        return int(dict(line.split() for line in (CGROUP / file).read_text().splitlines())[name])
    except (OSError, ValueError, KeyError):
        return 0


def _met() -> tuple[int, int]:
    """How often this container's process limit refused a thread or process, and how many processes the kernel killed
    at its memory limit."""
    return _count("pids.events", "max"), _count("memory.events", "oom_kill")


# The room of a container's memory (#6182). The MCP service runs four tool calls and six tasks in one container, each
# a process that exports, scans or reads reports beside the others: each use holds what it measured to need, as a
# replay holds its limit in the engine's memory (replay.room), and one that finds no room waits for it.
ROOM = Path("/dev/shm/trade-room")  # the container's own, where an flock excludes; TRADE_LOCKS when set (room-*)
HELD_MEMORY = 2**30  # the container's processes beside the work that holds room: the service, each command's own
POLL = 2.0  # seconds between looks while a use waits for room


def _live(folder: Path, pattern: str) -> dict[str, str]:
    """The files of `pattern` whose holder runs, by name, with their text; one whose holder ended is removed."""
    found = {}
    for path in sorted(folder.glob(pattern)):
        try:
            with open(path) as reserved:
                try:
                    fcntl.flock(reserved.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    found[path.name] = reserved.read()
                else:
                    path.unlink(missing_ok=True)
        except FileNotFoundError:  # released while listed
            continue
    return found


def _held(path: Path, text: str = ""):
    """`path`, new, flocked by this process and holding `text`: it goes with the process that holds it."""
    handle = open(path, "w")  # noqa: SIM115 (held until its holder closes it)
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    handle.write(text)
    handle.flush()
    return handle


# What a command holds until its answer is written, which cli.main then gives back: the room of a read whose rows are
# read as they are printed. Its loaded reports stay until then; given back at once, six reads printing held 3.4 GiB
# of a 4 GiB container against 3 GiB of room (#6277).
ANSWER = contextlib.ExitStack()


def until_answered(held: contextlib.AbstractContextManager) -> None:
    """Enter `held` until the command's answer is written. A command holds one such at a time: an earlier one is given
    back first, here and by every later `room` of the process, which so never waits for its own."""
    ANSWER.close()
    ANSWER.enter_context(held)


@contextmanager
def room(each: int, most: int, label: str) -> Iterator[int]:
    """Holds room in this container's memory limit (cgroup memory.max) for up to `most` uses of `each` bytes, among
    the uses every process in the container holds; gives how many it holds, at least one. The room is the limit less
    what is held and HELD_MEMORY, or less what the container's processes hold now (memory.stat anon) when that is
    more. While not one use fits and another holds room, it waits, saying so on stderr (a task's progress), in arrival
    order; a use larger than the whole room runs alone. Without a limit (a workstation, a container without one)
    nothing is held and `most` is given."""
    ANSWER.close()
    try:
        limit = int((CGROUP / "memory.max").read_text())
    except (OSError, ValueError):  # "max", or no cgroup v2
        yield most
        return
    folder, name, ticket, began = locks.directory(ROOM), uuid.uuid4().hex, None, time.monotonic()
    try:
        while True:
            with open(folder / "room", "a") as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                waiting = sorted(_live(folder, "room-wait-*"))
                held = sum(int(text) for text in _live(folder, "room-held-*").values())
                free = limit - max(held + HELD_MEMORY, _count("memory.stat", "anon"))
                if (not waiting or ticket and waiting[0] == Path(ticket.name).name) and (free >= each or not held):
                    count = max(1, min(most, free // each))
                    handle = _held(folder / f"room-held-{name}", str(count * each))
                    break
                if ticket is None:  # made under the lock: a look never meets a ticket its holder has not locked yet
                    ticket = _held(folder / f"room-wait-{time.time_ns():020d}-{name}")
                    print(f"{label} waits for memory in this container ({each / 2**30:.2f} GiB needed, "
                          f"{held / 2**30:.2f} GiB held of {limit / 2**30:g})", file=sys.stderr, flush=True)
            time.sleep(POLL)
    finally:
        if ticket is not None:
            _release(ticket)
    if ticket is not None:
        print(f"{label} starts after waiting {round(time.monotonic() - began)} s for memory", file=sys.stderr, flush=True)
    try:
        yield count
    finally:
        _release(handle)


def _release(handle) -> None:
    Path(handle.name).unlink(missing_ok=True)
    handle.close()


def _workers(pool: ProcessPoolExecutor) -> list:
    return list((pool._processes or {}).values())


def _spent(pool: ProcessPoolExecutor) -> list[tuple[str, ...]]:
    """The CPU time each worker has used, in clock ticks."""
    found = []
    for worker in _workers(pool):
        try:
            found.append(tuple(Path(f"/proc/{worker.pid}/stat").read_text().rsplit(")", 1)[1].split()[11:13]))
        except OSError:  # it ended, which the pool sees itself
            continue
    return found


def _watch(pool: ProcessPoolExecutor, ended: threading.Event, before: tuple[int, int]) -> None:
    """Kill the workers of a pool that waits for good, which breaks it. tokio (in Nautilus's Catalog writer) takes a
    refused thread for a passing shortage and leaves the task to a busy thread; when those are its runtime's own, which
    never end, the write never returns, and no error says so (#6151). Only for workers that compute: one that waits for
    another process uses no CPU either."""
    quiet, spent = 0, None
    while not ended.wait(LOOK):
        now = _spent(pool)
        quiet = quiet + 1 if now == spent and pool._pending_work_items and _met()[0] > before[0] else 0
        spent = now
        if quiet >= QUIET:
            _kill(pool)
            return


def _kill(pool: ProcessPoolExecutor) -> None:
    for worker in _workers(pool):
        worker.kill()


def stop() -> None:
    """Kill the workers of every pool open in this process: a thread waiting for one gets WORKERS_LOST."""
    with _POOLS_LOCK:
        for pool in _OPEN:
            _kill(pool)


def _lost(exc: Exception, before: tuple[int, int]) -> Refusal | None:
    """WORKERS_LOST with the limit this container met since `before`, when `exc` says that a worker ended before its
    work or that a thread or process could not start; None for any other error."""
    if not (isinstance(exc, BrokenExecutor) or isinstance(exc, OSError) and exc.errno == errno.EAGAIN
            or isinstance(exc, RuntimeError) and "can't start new thread" in str(exc)):
        return None
    refused, killed = (now - then for now, then in zip(_met(), before, strict=True))
    causes = [text for count, text in (
        (refused, f"this container met its process limit (pids.max), which refused {refused} threads or processes"),
        (killed, f"the kernel killed {killed} processes at this container's memory limit (memory.max)")) if count > 0]
    return refuse("WORKERS_LOST", f"the worker processes did not start or ended before their work "
                  f"({type(exc).__name__}: {exc}); since then {' and '.join(causes) or 'no process or memory limit was seen met'}")


@contextmanager
def coded() -> Iterator[None]:
    """Refuses with WORKERS_LOST what the block could not start or lost at this container's limits (_lost)."""
    before = _met()
    try:
        yield
    except Exception as exc:
        if (lost := _lost(exc, before)) is not None:
            raise lost from exc
        raise


@contextmanager
def worker_pool(workers: int, initializer=None, initargs: tuple = (), *,
                computes: bool = False) -> Iterator[ProcessPoolExecutor]:
    """`workers` spawn processes, each started with WORKER_THREADS: a spawned process takes this one's environment
    when it starts, at any submit, so the names are set while any pool of this process lives (a line history exports
    on threads) and put back when the last one ends. This process's own libraries, loaded before, are not changed.
    An error or a stop in the block kills the workers instead of waiting for their work; a pool that broke is refused
    WORKERS_LOST. `computes`: the workers wait for no other process, so a pool that waits for good is ended (_watch)."""
    with _POOLS_LOCK:
        _POOLS.append(_POOLS[0] if _POOLS else {name: os.environ.get(name) for name in WORKER_THREADS})
        os.environ.update(WORKER_THREADS)
    ended, pool = threading.Event(), None
    try:
        with coded():
            before = _met()
            # spawn: Linux's default forkserver chmods a socket under TMPDIR, which paper's TMPDIR, a macOS bind mount,
            # refuses (EINVAL, measured).
            pool = ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"),
                                       initializer=initializer, initargs=initargs)
            with _POOLS_LOCK:
                _OPEN.append(pool)
            try:
                if computes and (CGROUP / "pids.events").exists():
                    threading.Thread(target=_watch, args=(pool, ended, before), daemon=True).start()
                yield pool
                pool.shutdown()
            except BaseException:
                started = _workers(pool)
                pool.kill_workers()
                for worker in started:
                    worker.join()
                raise
    finally:
        ended.set()
        with _POOLS_LOCK:
            if pool is not None:
                _OPEN.remove(pool)
            kept = _POOLS.pop()
            if not _POOLS:
                os.environ.update({name: value for name, value in kept.items() if value is not None})
                for name in (name for name, value in kept.items() if value is None):
                    os.environ.pop(name, None)
