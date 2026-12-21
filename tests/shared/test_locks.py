"""Where a lock file lies (shared.locks). If this fails, a lock on a Docker Desktop bind mount, where an flock does
not exclude another process (#5884), is taken for nothing, or locks of two directories share one file."""

import os
import unittest
from unittest.mock import patch

from shared import locks
from shared.errors import Refusal
from tests.helpers import bind_mounted, tempdir


class LockPlaceTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="a dir ")
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": ""}))

    def test_a_lock_on_a_bind_mount_is_refused_and_one_on_a_volume_inside_it_is_not(self):
        inner = self.root / "volume"
        inner.mkdir()
        with bind_mounted(self.addCleanup, self.root):
            for call in (lambda: locks.directory(self.root / "locks"), lambda: locks.place(self.root / "lock", "x")):
                with self.assertRaises(Refusal) as caught:
                    call()
                self.assertEqual(caught.exception.code, "LOCK_UNSAFE")
        with bind_mounted(self.addCleanup, self.root, volumes=(inner,)):
            self.assertEqual(locks.directory(inner / "locks"), inner / "locks")
        with bind_mounted(self.addCleanup, volumes=(self.root,)):
            self.assertEqual(locks.place(self.root / "lock", "x"), self.root / "lock")

    def test_trade_locks_takes_each_lock_under_its_own_name(self):
        elsewhere = self.root / "locks"
        with bind_mounted(self.addCleanup, self.root / "market"), \
                patch.dict(os.environ, {"TRADE_LOCKS": str(elsewhere)}):
            one, two = locks.place(self.root / "market" / "lock", "market"), locks.place(self.root / "b" / "lock", "market")
            self.assertEqual(locks.directory(self.root / "unused"), elsewhere)
        self.assertEqual((one.parent, two.parent), (elsewhere, elsewhere))
        self.assertNotEqual(one, two)
        self.assertTrue(one.name.startswith("market-"))

    def test_no_mount_table_checks_nothing(self):
        with patch.object(locks, "MOUNTINFO", self.root / "absent"):
            self.assertEqual(locks.place(self.root / "lock", "x"), self.root / "lock")


if __name__ == "__main__":
    unittest.main()
