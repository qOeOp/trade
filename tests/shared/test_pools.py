"""Worker pools (shared.pools). If this fails, each worker of an export or a research graph starts a thread pool per
native library, sized by the host's CPUs, and concurrent calls meet the MCP service's process limit (#6054); or an
export that met it hangs, cannot be cancelled, or tells its Agent a traceback instead of the cause (#6151)."""

import errno
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from shared import pools
from tests.helpers import assert_refused

HANGS = 20.0  # a stand-in for a worker that waits for good: far over what a pool may take to end it, yet it ends


def works(seconds: float) -> str:
    end = time.process_time() + seconds
    while time.process_time() < end:
        pass
    return "done"


class WorkerPoolTests(unittest.TestCase):
    def test_a_worker_starts_with_one_thread_per_library_and_the_caller_keeps_its_own_setting(self):
        with patch.dict(os.environ, {"OMP_NUM_THREADS": "7"}):
            os.environ.pop("OPENBLAS_NUM_THREADS", None)
            # The research graph's pool gives its workers an initializer, here one that names itself in the worker.
            with pools.worker_pool(1, os.putenv, ("TRADE_TEST_POOL", "started")) as pool:
                with pools.worker_pool(1):  # a line history's other export, ending first, takes nothing from this one
                    pass
                # Read where the libraries read them, in the spawned process: 16 threads each met the MCP service's
                # process limit and broke the pool (#6054).
                inside = dict(zip(pools.WORKER_THREADS, pool.map(os.getenv, pools.WORKER_THREADS), strict=True))
                started = pool.submit(os.system, 'test "$TRADE_TEST_POOL" = started').result()
            after = {name: os.environ.get(name) for name in pools.WORKER_THREADS}
        self.assertEqual(inside, {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "ARROW_IO_THREADS": "1",
                                  "TOKIO_WORKER_THREADS": "1"})
        self.assertEqual(after, {"OPENBLAS_NUM_THREADS": None, "OMP_NUM_THREADS": "7", "ARROW_IO_THREADS": None,
                                 "TOKIO_WORKER_THREADS": None})
        self.assertEqual(started, 0, "the pool's initializer ran in the worker")

    def test_a_stopped_caller_kills_its_workers_instead_of_waiting_for_them(self):
        began = time.monotonic()
        with self.assertRaises(KeyboardInterrupt), pools.worker_pool(1) as pool:
            pool.submit(time.sleep, HANGS)
            raise KeyboardInterrupt  # as a SIGTERM leaves the wait for an export (replay.seams.stopping)
        self.assertLess(time.monotonic() - began, HANGS / 2)

    def test_stop_ends_a_pool_another_thread_waits_for(self):
        began, timer = time.monotonic(), threading.Timer(1, pools.stop)
        timer.start()
        with self.assertRaises(Exception) as caught, pools.worker_pool(1) as pool:
            pool.submit(time.sleep, HANGS).result()
        self.assertEqual(getattr(caught.exception, "code", None), "WORKERS_LOST")
        self.assertLess(time.monotonic() - began, HANGS / 2)


class LimitTests(unittest.TestCase):
    """The container's cgroup counters, which a file stands in for."""

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.cgroup = Path(home.name)
        self.met(0, 0)
        for name, value in (("CGROUP", self.cgroup), ("LOOK", 0.1), ("QUIET", 10)):
            patcher = patch.object(pools, name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def met(self, refused: int, killed: int) -> None:
        (self.cgroup / "pids.events").write_text(f"max {refused}\n")
        (self.cgroup / "memory.events").write_text(f"oom {killed}\noom_kill {killed}\n")

    def run_one(self, job, *args, refused: int = 0, killed: int = 0, computes: bool = True):
        with pools.worker_pool(1, computes=computes) as pool:
            pool.submit(os.getpid).result()  # the worker runs
            self.met(refused, killed)
            return pool.submit(job, *args).result()

    def test_a_worker_that_waits_for_good_after_a_refused_thread_ends_its_pool(self):
        """#6151: tokio leaves the task of a thread the process limit refused to a busy thread, and when none ends the
        write never returns: a precheck's export hung for 80 minutes."""
        began = time.monotonic()
        lost = assert_refused(self, "WORKERS_LOST", self.run_one, time.sleep, HANGS, refused=3)
        self.assertLess(time.monotonic() - began, HANGS / 2)
        self.assertIn("process limit (pids.max), which refused 3", lost.message)
        self.assertNotIn("memory", lost.message)

    @unittest.skipUnless(sys.platform == "linux", "a worker's CPU time is read in /proc")
    def test_a_working_pool_outlives_a_refused_thread(self):
        """Another command's refused thread, or one a library did without, ends no export that works."""
        self.assertEqual(self.run_one(works, 2.0, refused=1), "done")

    def test_a_pool_whose_workers_wait_for_another_process_is_not_watched(self):
        """A research graph's worker waits for the ledger's answer without using CPU."""
        self.assertIsNone(self.run_one(time.sleep, 2.0, refused=1, computes=False))

    def test_a_full_container_is_refused_too_and_leaves_the_callers_setting(self):
        full = BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable")
        before = {name: os.environ.get(name) for name in pools.WORKER_THREADS}
        with patch.object(pools, "ProcessPoolExecutor", side_effect=full):
            assert_refused(self, "WORKERS_LOST", self.run_one, os.getpid)
        self.assertEqual({name: os.environ.get(name) for name in pools.WORKER_THREADS}, before)
        self.assertEqual((pools._POOLS, pools._OPEN), ([], []))

        @pools.coded()
        def guards():  # an export's directory guards start before its pool (registration.inputs.market_inputs)
            raise full
        assert_refused(self, "WORKERS_LOST", guards)

    def test_a_waiting_pool_without_a_refused_thread_is_left_alone(self):
        self.assertIsNone(self.run_one(time.sleep, 2.0))

    def test_a_broken_pool_names_the_limit_it_met(self):
        for refused, killed, said in ((0, 1, "killed 1 processes at this container's memory limit"),
                                      (2, 0, "process limit (pids.max), which refused 2"),
                                      (0, 0, "no process or memory limit was seen met")):
            with self.subTest(said):
                self.met(0, 0)
                lost = assert_refused(self, "WORKERS_LOST", self.run_one, os._exit, 1, refused=refused, killed=killed)
                self.assertIn(said, lost.message)
                self.assertEqual(lost.write_status, "not_written")

    def test_a_workers_own_error_reaches_the_caller_as_it_is(self):
        with self.assertRaises(ValueError):
            self.run_one(int, "x", refused=1)


if __name__ == "__main__":
    unittest.main()
