"""Worker pools (shared.pools). If this fails, each worker of an export or a research graph starts a thread pool per
native library, sized by the host's CPUs, and concurrent calls meet the MCP service's process limit (#6054); or an
export that met it hangs, cannot be cancelled, or tells its Agent a traceback instead of the cause (#6151); or the
exports and report reads of the service's commands, each sized as if alone, meet its memory limit together (#6182)."""

import contextlib
import errno
import io
import multiprocessing
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from market import importers, store
from shared import pools
from tests.helpers import assert_refused
from tests.market.exchange import serving
from tests.market.test_store import JAN, exchange

HANGS = 20.0  # a stand-in for a worker that waits for good: far over what a pool may take to end it, yet it ends


def works(seconds: float) -> str:
    end = time.process_time() + seconds
    while time.process_time() < end:
        pass
    return "done"


def named(pids: str, seconds: float = HANGS) -> None:
    with open(pids, "a") as out:
        out.write(f"{os.getpid()}\n")
    time.sleep(seconds)


def reading(job: dict) -> None:
    named(str(Path(job["cache"]) / "pids"))


def hold(kind: str, pids: str) -> None:
    """Opens the pool of `kind`, whose worker names itself in `pids` and works on."""
    if kind == "export":
        with pools.worker_pool(1) as pool:
            pool.submit(named, pids).result()
    if kind == "bars":
        home = Path(pids).parent
        (home / "market").mkdir()
        with serving(exchange()), patch.object(store, "flat", reading):
            store.import_month({"root": str(home / "market")}, JAN, home, 2, ["BBBUSDT", "BTCUSDT"])
    multiprocessing.set_start_method(kind)
    with patch.object(importers.files, "place"):
        importers.contract_files(None, [pids, pids], named, 2, print)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class OrphanTests(unittest.TestCase):
    def test_a_killed_process_leaves_no_worker_whatever_starts_them(self):
        """#6605 D3: under forkserver, Linux's default, the worker's parent process is the server, not the killed one."""
        script = "import sys\nfrom tests.shared import test_pools\ntest_pools.hold(*sys.argv[1:])"
        for kind in ("export", "bars", "spawn", "forkserver"):
            with self.subTest(kind), tempfile.TemporaryDirectory() as home:
                pids, count = Path(home) / "pids", 1 if kind in ("export", "bars") else 2
                process = subprocess.Popen([sys.executable, "-c", script, kind, str(pids)], stderr=subprocess.DEVNULL,
                                           cwd=Path(__file__).parents[2])
                self.addCleanup(process.wait)
                self.addCleanup(process.kill)
                deadline = time.monotonic() + 60
                while (not pids.exists() or pids.read_text().count("\n") < count) and time.monotonic() < deadline:
                    time.sleep(0.05)
                workers = [int(pid) for pid in pids.read_text().split()]
                process.kill()
                deadline = time.monotonic() + HANGS / 4
                while any(map(alive, workers)) and time.monotonic() < deadline:
                    time.sleep(0.05)
                left = [pid for pid in workers if alive(pid)]
                for pid in left:
                    os.kill(pid, signal.SIGKILL)
                self.assertEqual((len(workers), left), (count, []))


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

    def test_the_work_of_one_container_shares_its_memory_limit_and_waits_for_room(self):
        """#6182: six exports at one worker each, sized from the whole limit, were killed in the service's 4 GiB."""
        gib, started = 2**30, []
        with pools.room(gib, 4, "no limit") as alone:  # a workstation: nothing to share
            self.assertEqual((alone, list(self.cgroup.glob("room*"))), (4, []))
        (self.cgroup / "memory.max").write_text(f"{4 * gib}\n")
        (self.cgroup / "memory.stat").write_text("anon 0\n")

        def waits(need: int, label: str) -> threading.Thread:
            def use():
                with pools.room(need, 1, label):
                    started.append(label)
            thread = threading.Thread(target=use)
            thread.start()
            time.sleep(0.5)
            return thread

        with patch.dict(os.environ), patch.object(pools, "ROOM", self.cgroup), patch.object(pools, "POLL", 0.05), \
                contextlib.redirect_stderr(io.StringIO()) as said:
            os.environ.pop("TRADE_LOCKS", None)
            with pools.room(8 * gib, 1, "larger than the limit") as large:  # runs alone, as a first replay does
                pass
            with pools.room(gib, 2, "first") as first:  # two of the three GiB beside HELD_MEMORY
                with pools.room(gib, 4, "second") as second:  # the one left
                    report, export = waits(3 * gib, "report"), waits(gib, "export")
                    self.assertEqual(started, [])
                export.join(5)  # second's GiB is free, but the report read came first and still does not fit
                self.assertEqual(started, [])
            for thread in (report, export):
                thread.join(5)
            (self.cgroup / "memory.stat").write_text(f"anon {int(2.5 * gib)}\n")  # a ledger write, which holds no room
            with pools.room(gib, 4, "beside what the container holds now") as beside:
                pass
        self.assertEqual((large, first, second, beside, started), (1, 2, 1, 1, ["report", "export"]))
        self.assertIn("report waits for memory in this container (3.00 GiB needed, 3.00 GiB held of 4)", said.getvalue())
        self.assertEqual(list(self.cgroup.glob("room-*")), [], "every use released what it held")


if __name__ == "__main__":
    unittest.main()
