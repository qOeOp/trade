"""The start-up sweep of the service's temporary directory: what an earlier run left (call directories, temporary
ledgers, scratch directories, old kept replays, dead or old export cache entries) goes, and what is still of use (a
recent kept replay, a current cache entry, anything else such as HOME's Docker config) stays. If this fails, mcp-tmp
grows without bound on host disk, or a restart removes what a replay is about to read."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from market import export
from mcp_service import sweep, temporary
from shared.errors import Refusal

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

    def test_a_replays_directory_goes_only_once_sealed_and_old_a_calls_output_too(self) -> None:
        """#6303: a restart of every service ends a replay unsealed; removing its directory spends its grid point."""
        new, old = [self.root / "mcp-call-new/in/out", self.root / "replay-run-new"], \
            [self.root / "mcp-call-old/in/out", self.root / "replay-run-old"]
        for workdir in (*new, *old):
            workdir.mkdir(parents=True)
            for name in ("trial.json", "process.json"):
                (workdir / name).write_text("{}")
        for name in ("mcp-call-old", "replay-run-old"):
            os.utime(self.root / name, (0, 0))
        (new[1] / "process.json").unlink()  # stopped before its first stage was recorded (#6313)
        self.made("mcp-call-no-trial/in/out")
        self.assertEqual(sweep.sweep(self.root, NOW)["calls"], 1)
        replays = sweep.unsealed(self.root)
        self.assertEqual(replays, sorted((*new, *old)))
        asked = []
        for code, left in ((1, replays), (0, sorted(new))):
            sweep.seal(self.root, replays, "one", lambda command, code=code, **_: asked.append(command)
                       or subprocess.CompletedProcess(command, code))
            self.assertEqual(sweep.unsealed(self.root), left)
        self.assertEqual(asked[0][2:], ["replay.watchdog", "--left", "one", *map(str, replays)])

    def test_the_work_directory_a_killed_exporter_leaves_goes(self) -> None:
        # A SIGKILL skips export_episode's finally, which removes its work directory beside the window (#5972).
        current = export.exporter_sha256()[:16]
        windows = (self.root / "market-export-qzac", self.root / f"trade-market-catalog/2026-12-19/1-2-q1-x{current}-f")

        def killed(job, path):
            (path / "data").mkdir(parents=True)
            raise KeyboardInterrupt  # as far as the finally: rmtree is stubbed below, as a kill never runs it

        for window in windows:
            with patch.object(export, "_export_episode", killed), \
                    patch.object(export, "shutil", type("Killed", (), {"rmtree": staticmethod(lambda *a, **k: None)})), \
                    self.assertRaises(KeyboardInterrupt):
                export.export_episode({"path": str(window / "1INCHUSDT")})
        for window in windows:  # the window's guard removes a fresh one; a cache entry never completed is empty
            window.rmdir()
        left = sorted(found for directory in (self.root, windows[1].parent) for found in directory.iterdir()
                      if found.name.startswith("."))
        self.assertEqual(len(left), 2, left)
        sweep.sweep(self.root, NOW)
        self.assertEqual([path for path in left if path.exists()], [])

    def test_an_emptied_cache_day_goes_and_an_empty_root_is_swept(self) -> None:
        self.made(f"trade-market-catalog/2026-01-01/1-2-q1-x{'0' * 16}-f")
        sweep.sweep(self.root, NOW)
        self.assertEqual(list((self.root / "trade-market-catalog").iterdir()), [])
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(sweep.sweep(Path(empty), NOW), {"calls": 0, "scratch": 0, "kept": 0, "cache": 0})

    def test_a_temporary_ledger_an_upgrade_s_restart_removed_tells_the_agent_to_make_a_new_one(self) -> None:
        """#5824: an in-line upgrade restarts the service, whose sweep removes its temporary ledgers; the upgrade does
        not wait for them (plan §15.2). A call naming one is refused TEMP_LEDGER_UNKNOWN, whose next action says the
        restart ended it. If this fails, the Agent loses its trial without a word or reads it as a new installation."""
        (self.made("ledger-0123abcd") / "temp-0123abcd.json").write_text("{}")
        sweep.sweep(self.root, NOW)
        with patch.object(tempfile, "tempdir", str(self.root)), self.assertRaises(Refusal) as ended:
            temporary.root("temp-0123abcd")
        self.assertEqual(ended.exception.code, "TEMP_LEDGER_UNKNOWN")
        self.assertIn("an upgrade of the services included", " ".join(ended.exception.as_dict()["next_actions"]))


class ContainerTests(unittest.TestCase):
    """Only the containers run from under this service's temporary root go: a host checkout's on the same engine
    stay. If this fails, a restart leaves stages running with their memory, or removes another's replay."""

    def test_a_docker_api_that_starts_later_is_asked_again(self):
        away = subprocess.CalledProcessError(1, ["docker", "ps"])
        with patch.object(sweep, "containers", side_effect=[away, away, 2]), patch.object(sweep.time, "sleep"):
            self.assertEqual(sweep.containers_once_up(Path("/x")), 2)
        with patch.object(sweep, "containers", side_effect=away), patch.object(sweep, "ENGINE_SECONDS", 0), \
                self.assertRaises(subprocess.CalledProcessError):
            sweep.containers_once_up(Path("/x"))

    def test_a_docker_api_away_at_the_start_is_asked_on_and_only_the_earlier_runs_stages_go(self):
        """#6313: by then this run's own replays may have containers, and read an earlier run's inputs volume."""
        started = 1_800_000_000
        old, new = (time.strftime("%Y-%m-%d %H:%M:%S +0000 UTC", time.gmtime(started + after)) for after in (-1, 0))
        volume, calls = f"trade-inputs-0123abcd-{'0' * 32}", []
        listed = (f"replay-old\t/x\t{volume}\t{old}\t\nreplay-own\t/x\t{volume}\t{new}\t\n"
                  f"keeper\t/x\t{volume}\t{old}\t/x/export\nreplay-other\t/y\t\t{old}\t\n")

        def run(command, **_):
            calls.append(command)
            if len(calls) == 1:
                raise subprocess.CalledProcessError(1, command)
            return subprocess.CompletedProcess(command, 0, listed if command[1] == "ps" else "", "")
        with patch.object(sweep.time, "sleep"):
            sweep.containers_later(Path("/x"), started, run)
        self.assertEqual([call for call in calls if call[1] != "ps"], [["docker", "rm", "--force", "replay-old"]])

    def test_only_containers_run_from_under_its_own_root_are_removed(self):
        own = tempfile.TemporaryDirectory()
        self.addCleanup(own.cleanup)
        root = Path(os.path.realpath(own.name))
        calls = []

        def run(command, **_):
            calls.append(command)
            listed = (f"replay-a-trial-1-run\t{root}\t{own_volume},/data/x\nreplay-analysis-1\t{root}/mcp-call-x\t\n"
                      f"replay-b-trial-2-run\t/var/other\t{other_volume}\nreplay-c\t{root}-other\n")
            if command[1] == "ps":
                self.assertIn("--no-trunc", command)  # else the Mounts column cuts each name to 15 characters
            return subprocess.CompletedProcess(command, 0, listed if command[1] == "ps" else "", "")
        own_volume, other_volume = (f"trade-inputs-{owner}-{'0' * 32}" for owner in ("0123abcd", "4567cdef"))
        self.assertEqual(sweep.containers(root, run), 2)
        # The inputs volume its own containers held (a stage, a fill container, its keeper) goes after them.
        self.assertEqual(calls[1:], [["docker", "rm", "--force", "replay-a-trial-1-run", "replay-analysis-1"],
                                     ["docker", "volume", "rm", own_volume]])

    def test_a_named_container_carries_the_temporary_root_it_was_run_from(self):
        from runtime import container
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"TMPDIR": root}), \
                patch.object(tempfile, "tempdir", None):
            self.assertEqual(container._named("replay-x")[2:],
                             ["--label", f"{container.OWNER}={os.path.realpath(root)}"])


if __name__ == "__main__":
    unittest.main()
