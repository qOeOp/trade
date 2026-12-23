"""Worker pools (shared.pools). If this fails, each worker of an export or a research graph starts a thread pool per
numeric library, sized by the host's CPUs, and concurrent calls meet the MCP service's process limit (#6054)."""

import os
import unittest
from unittest.mock import patch

from shared import pools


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
        self.assertEqual(inside, {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "ARROW_IO_THREADS": "1"})
        self.assertEqual(after, {"OPENBLAS_NUM_THREADS": None, "OMP_NUM_THREADS": "7", "ARROW_IO_THREADS": None})
        self.assertEqual(started, 0, "the pool's initializer ran in the worker")


if __name__ == "__main__":
    unittest.main()
