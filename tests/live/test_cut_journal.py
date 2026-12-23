"""A run's journal whose final line is cut short (#5455): unresolved, never started again, released only once flat."""

import os
from types import SimpleNamespace
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import compare, daily, notify, release, runs, state, views
from tests.helpers import refused
from tests.live.authority_fixture import launch, maintain
from tests.live.test_runs import LiveFixture

CUT = b'{"event":"clean_st'


class CutJournalTests(LiveFixture):
    def setUp(self):
        super().setUp()
        self.journal = self.directory / "out" / "events.jsonl"
        for name in ("_recycle", "_recycle_others"):
            patching = patch.object(runs, name)
            patching.start()
            self.addCleanup(patching.stop)

    def started(self, *, cut=CUT, armed=True):
        self.launch_record()
        if armed:
            (self.directory / "out" / "armed.json").write_text('{"observed_ns":1}')
        state.append(self.journal, "preflight", self.run_id, mode="run")
        state.append(self.journal, "stopping", self.run_id, reason="drawdown")
        with self.journal.open("ab") as stream:
            stream.write(cut)

    def ended(self, code, running=False):
        return patch.object(runs, "inspect_runner", return_value={"State": {
            "Running": running, "Status": "running" if running else "exited", "ExitCode": code}})

    def reconcile(self):
        with patch.object(runs.host_runtime, "checked", return_value="a" * 64), \
                patch.object(runs.host_runtime, "container_identity", return_value={}), \
                patch.object(runs.host_runtime, "runner_command", return_value=["docker", "run"]), \
                patch.object(runs, "_network", return_value={"network": "n"}):
            return launch(self.root, self.run_id, self.credentials, "reconcile", scope=self.scope)

    def test_it_is_unresolved_and_told_whatever_the_exit_and_never_interrupted(self):
        self.started()
        for code in (1, 2, 3, 137):
            with self.subTest(code=code), self.ended(code):
                self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
                view = views.run_view(self.root, self.run_id)
                self.assertEqual((view["host"]["state"], view["host"]["account_owned"]), ("unresolved", True))
                self.assertIsNone(view["orders"], "what the run did stays unknown")
                fact, = notify.collect(SimpleNamespace(root=self.root), set())
                (key, text), = notify.messages(fact)
                self.assertIn("UNRESOLVED", text)
                self.assertIn("drawdown", text)
        self.assertEqual(runs.active_run(self.root), self.run_id)

    def released_by_reconcile(self, code):
        self.started()
        before = self.journal.read_bytes()
        with self.ended(code):
            self.reconcile()
            self.assertEqual(self.journal.read_bytes(), before[:-len(CUT)])
            aside, = self.journal.parent.glob("events.jsonl.cut-*")
            self.assertEqual(aside.read_bytes(), CUT)
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            self.assertEqual(runs.active_run(self.root), self.run_id)
        state.append(self.journal, "venue_flat", self.run_id)
        with self.ended(0):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "venue_flat")
        self.assertIsNone(runs.active_run(self.root))

    def test_a_reconcile_keeps_a_failed_run_s_line_aside_and_only_a_flat_account_releases_the_slot(self):
        self.released_by_reconcile(2)

    def test_a_reconcile_does_the_same_for_a_killed_run(self):
        self.released_by_reconcile(137)

    def test_a_launch_lost_after_the_line_was_set_aside_never_makes_the_run_interrupted(self):
        self.started()
        with patch.object(state.time, "time_ns", return_value=1):  # whatever the clock says then
            state.set_cut_aside(self.journal, runs.latest_launch(self.directory))
        with self.ended(137):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")

    def test_a_line_cut_before_the_latest_launch_does_not_count_against_it(self):
        """An account check's cut line, set aside by the first start, leaves that start restartable."""
        self.started()
        state.set_cut_aside(self.journal, runs.latest_launch(self.directory))
        self.launch_record()
        with self.ended(137):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "interrupted")

    def test_a_run_cut_before_it_armed_releases_the_slot(self):
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id)
        self.started(armed=False)
        with self.ended(2):
            self.assertEqual(release.idle_locked(self.root), "busy")
            self.assertEqual(maintain(self.root, self.run_id)["state"], "not_armed")
            self.assertIsNone(runs.active_run(self.root))
            self.assertEqual(release.idle_locked(self.root), "idle", "its cut journal holds up no deploy")
            with self.journal.open("ab") as stream:
                stream.write(b"\n")
            self.assertEqual(release.idle_locked(self.root), "unavailable")

    def test_a_runner_still_up_behind_a_cut_line_is_told_as_unreadable(self):
        run = {"run_id": "r", "host": {"state": "running", "mode": "run"}, "custody": {"released": False},
               "evidence": [{"source": "native", "state": "cut"}]}
        self.assertEqual(notify._trouble(run, 0, None)[0], "r:unreadable")
        run["host"]["state"] = "unresolved"
        self.assertIsNone(notify._trouble(run, 0, None), "told as unresolved")

    def test_a_damaged_line_elsewhere_or_in_the_control_s_journals_is_still_refused(self):
        self.started(cut=CUT + b"\n")
        with self.ended(137):
            self.assertEqual(refused(maintain, self.root, self.run_id, error=LiveRefusal).code, "LIVE_JOURNAL_UNAVAILABLE")
        with self.ended(0, running=True):  # its page and Telegram say its records cannot be read
            self.assertEqual(runs.status(self.root, self.run_id)["state"], "running")
        self.assertEqual(refused(compare.read_pack, self.directory, error=LiveRefusal).code, "LIVE_JOURNAL_UNAVAILABLE")
        self.assertEqual(refused(state.set_cut_aside, self.journal, {}, error=LiveRefusal).code, "LIVE_JOURNAL_UNAVAILABLE")
        for path in (self.directory / "lifecycle.jsonl", self.root / "account.jsonl"):
            with path.open("ab") as stream:
                stream.write(CUT)
            self.assertEqual(refused(state.events, path, error=LiveRefusal).code, "LIVE_JOURNAL_UNAVAILABLE")

    def test_a_running_run_s_damaged_journal_fails_its_day_by_name(self):
        day, now = 86400 * 10**9, 20000 * 86400 * 10**9
        self.launch_record()
        state.append(self.journal, "preflight", self.run_id, mode="run")
        state.append(self.journal, "warmup", self.run_id, at_ns=now - 2 * day)
        state.append(self.journal, "minute_result", self.run_id, minute_ns=now - day, result="1")
        with self.ended(0, running=True):
            self.assertEqual(list(daily.needed(self.root, now)), [self.run_id])
            with self.journal.open("ab") as stream:
                stream.write(CUT + b"\n")
            self.assertEqual(list(daily.needed(self.root, now)), [self.run_id])
            for at, on, failures in ((now, "2024-10-03", 1), (now + day, "2024-10-04", 2)):
                record = daily.compare_run(self.root, {}, self.run_id, at, self.root / "none")
                self.assertEqual((record["state"], record["code"], record["day"], record["failures"]),
                                 ("failed", "LIVE_JOURNAL_UNAVAILABLE", on, failures))
                daily._write(self.root, self.run_id, record)
                self.assertEqual(daily.needed(self.root, at), {}, "once a day")

    def test_a_control_s_append_that_fails_partway_leaves_whole_lines(self):
        self.launch_record()
        path, write = self.directory / "lifecycle.jsonl", os.write
        before = path.read_bytes()

        def full(descriptor, data):
            if len(data) < 20:
                raise OSError(28, "No space left on device")
            return write(descriptor, data[:20])

        with patch.object(state.os, "write", side_effect=full), self.assertRaises(OSError):
            state.append(path, "stop_requested", self.run_id, filler="x" * 5)
        self.assertEqual(path.read_bytes(), before)
