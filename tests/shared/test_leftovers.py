"""Directories removed when their process ends (shared.leftovers). If this fails, a SIGKILLed replay leaves its market
export in TMPDIR for good (#5902)."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest

from shared import leftovers
from tests.helpers import tempdir

ROOT = Path(__file__).resolve().parents[2]


def _gone(path: Path, seconds: float = 20) -> bool:
    deadline = time.monotonic() + seconds
    while path.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    return not path.exists()


class LeftoverTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup)

    def test_a_killed_process_leaves_no_guarded_directory(self):
        made = self.root / "market-export-a"
        script = ("import pathlib, sys, time; from shared import leftovers; p = pathlib.Path(sys.argv[1]); "
                  "(p / 'x').mkdir(parents=True); leftovers.guard(p); print('ready', flush=True); time.sleep(600)")
        child = subprocess.Popen([sys.executable, "-c", script, str(made)], cwd=ROOT, stdout=subprocess.PIPE,
                                 start_new_session=True)
        self.addCleanup(lambda: child.poll() is None and child.kill())
        self.assertEqual(child.stdout.readline().strip(), b"ready")
        self.assertTrue(made.exists())
        os.killpg(child.pid, signal.SIGKILL)  # as a host's Stop: the whole process group, no handler runs
        child.wait(timeout=30)
        child.stdout.close()
        self.assertTrue(_gone(made), "the guard removes the directory once its process is gone")

    def test_release_removes_now_and_ends_the_guard(self):
        made = self.root / "registration-inputs-a"
        made.mkdir()
        leftovers.guard(made)
        leftovers.release(made)
        self.assertFalse(made.exists())
        self.assertNotIn(str(made), leftovers._held)
        leftovers.release(made)  # a second release, or one of an unguarded directory, is harmless

    def test_a_process_ending_unreleased_leaves_no_warning_and_no_directory(self):
        """CI fails on a ResourceWarning: a process that ends holding a guard leaves no child or file of it open."""
        made = self.root / "market-export-b"
        script = ("import pathlib, sys; from shared import leftovers; p = pathlib.Path(sys.argv[1]); p.mkdir(); "
                  "leftovers.guard(p)")
        done = subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-X", "dev", "-c", script, str(made)],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertTrue(_gone(made))


if __name__ == "__main__":
    unittest.main()
