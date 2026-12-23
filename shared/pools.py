"""A pool of worker processes that keep to one thread per numeric library (`pools.worker_pool`)."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import multiprocessing
import os
import threading

# A worker is the parallelism: its numeric libraries' own thread pools, sized by the host's CPUs, only count against
# the service's process limit. On 16 CPUs one export held 184 tasks and a research graph's eight workers 156; three
# calls at once met the MCP service's 512, where a worker's thread failed to start and the pool broke. With these an
# export holds 66 and the graph's workers 20, and both give the same bytes (#6054).
WORKER_THREADS = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "ARROW_IO_THREADS": "1"}

_POOLS: list[dict[str, str | None]] = []  # this process's open worker pools; the first holds what the names were
_POOLS_LOCK = threading.Lock()


@contextmanager
def worker_pool(workers: int, initializer=None, initargs: tuple = ()):
    """`workers` spawn processes, each started with WORKER_THREADS: a spawned process takes this one's environment
    when it starts, at any submit, so the names are set while any pool of this process lives (a line history exports
    on threads) and put back when the last one ends. This process's own libraries, loaded before, are not changed."""
    with _POOLS_LOCK:
        _POOLS.append(_POOLS[0] if _POOLS else {name: os.environ.get(name) for name in WORKER_THREADS})
        os.environ.update(WORKER_THREADS)
    try:
        # spawn: Linux's default forkserver chmods a socket under TMPDIR, which paper's TMPDIR, a macOS bind mount,
        # refuses (EINVAL, measured).
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"), initializer=initializer,
                                 initargs=initargs) as pool:
            yield pool
    finally:
        with _POOLS_LOCK:
            kept = _POOLS.pop()
            if not _POOLS:
                os.environ.update({name: value for name, value in kept.items() if value is not None})
                for name in (name for name, value in kept.items() if value is None):
                    os.environ.pop(name, None)
