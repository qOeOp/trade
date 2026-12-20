"""The start-up sweep of the service's temporary directory: what an earlier run left (call directories, temporary
ledgers, scratch directories, old kept replays, dead or old export cache entries) goes, and what is still of use (a
recent kept replay, a current cache entry, anything else such as HOME's Docker config) stays. If this fails, mcp-tmp
grows without bound on host disk, or a restart removes what a replay is about to read."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from market import export
from mcp_service import sweep

NOW = time.time()


class SweepTests(unittest.TestCase):
    def setUp(self) -> None:
        own = tempfile.TemporaryDirectory()
        self.addCleanup(own.cleanup)
        self.root = Path(own.name)

    def made(self, name: str, days: float = 0) -> Path:
        path = self.root / name
        path.mkdir(parents=True)
        (path / "file").write_text("x")
        os.utime(path, (NOW - days * sweep.DAY, NOW - days * sweep.DAY))
        return path

    def test_leftovers_go_and_what_is_of_use_stays(self) -> None:
        current = export.exporter_sha256()[:16]
        day = "trade-market-catalog/2026-12-19"
        gone = [self.made(name) for name in ("mcp-call-ab12", "ledger-0123abcd", "registration-inputs-x",
                                             "trade-warmup-y", "market-export-z")]
        gone += [self.made("replay-run-old", days=sweep.KEPT_DAYS + 1),
                 self.made(f"{day}/1-2-q1-x{'0' * 16}-fabc"),  # another exporter's
                 self.made(f"{day}/1-2-q1-x{current}-fold", days=sweep.CACHE_DAYS + 1)]
        kept = [self.made("replay-run-new", days=1), self.made(f"{day}/1-2-q1-x{current}-fnew"),
                self.made(".docker"), self.made("trade-paper-compare-k")]
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        outside = Path(elsewhere.name)
        (outside / "file").write_text("x")
        os.symlink(outside, self.root / "mcp-call-link")
        os.symlink(self.root / "nowhere", self.root / day / f"1-2-q1-x{current}-fdangling")
        self.assertEqual(sweep.sweep(self.root, NOW), {"calls": 2, "scratch": 3, "kept": 1, "cache": 2})
        self.assertEqual([path for path in gone if path.exists()], [])
        self.assertEqual([path for path in kept if not path.exists()], [])
        self.assertTrue((outside / "file").exists(), "a link is never followed")

    def test_an_emptied_cache_day_goes_and_an_empty_root_is_swept(self) -> None:
        self.made(f"trade-market-catalog/2026-01-01/1-2-q1-x{'0' * 16}-f")
        sweep.sweep(self.root, NOW)
        self.assertEqual(list((self.root / "trade-market-catalog").iterdir()), [])
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(sweep.sweep(Path(empty), NOW), {"calls": 0, "scratch": 0, "kept": 0, "cache": 0})


if __name__ == "__main__":
    unittest.main()
