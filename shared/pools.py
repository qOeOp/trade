"""A pool of worker processes that keep to one thread per native library and that an error or a stop ends at once
(`pools.worker_pool`, `pools.stop`), and the refusal of what met the container's limits (`pools.coded`)."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from contextlib import contextmanager
import errno
import multiprocessing
import os
from pathlib import Path
import threading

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
