"""If this fails, Gate B (docs/plans/paper-parity-gates-20261207.zh.md) misses a running Paper run that decides
unlike its replay: the in-run comparison reads lines written after its cut, judges a run without a verdict, is not
started after a UTC day boundary or is started again for one already judged, or a divergence is not named on the
run or sent as a notice."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from deploy import notices as notices_module
from engine import paper_checkpoint, paper_journal, paper_redis
from paper import compare, comparisons, parity, serve
from crosscheck import comparison, preliminary, rerun, run_journal
from registration import seams as registration_seams
from shared import paths
from tests.helpers import refused
from tests.paper.test_serve import new_daemon

DAY = parity.DAY_NS
D = 20_430 * DAY  # a UTC midnight (2025-12-08)
TOKEN = "123456789:" + "A" * 35
NEED = 3000  # MiB
RUN = {"paper_id": 3, "source_sha256": "a" * 64, "image_ref": "image"}


def result(groups=(), status="passed", **summary) -> dict:
    return {"format": comparison.FORMAT, "until": "2025-12-08T00:10:00Z", "replay": {"status": status},
            "summary": {"groups": len(groups), **summary}, "groups": list(groups)}


def written(root: Path, paper_id: int, boundary: int, value: dict) -> Path:
    output = root / f"{paper_id}-{boundary}"
    output.mkdir(parents=True)
    (output / "comparison.json").write_text(json.dumps(value))
    return output


class Verdict(unittest.TestCase):
    def test_the_cut_keeps_only_the_lines_written_before_its_minute(self):
        """#5514: a cut inside a minute kept fills of that minute, which the replay (to a minute before it) cannot have."""
        minute, second = 60 * 10**9, 10**9
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "events.jsonl"
            written = (minute, 2 * minute + 5 * second, 3 * minute, minute + 59 * second)
            path.write_text("".join(json.dumps({"kind": "bar", "wall_ns": at}) + "\n" for at in written))
            until = 2 * minute + 45 * second
            self.assertEqual([line["wall_ns"] for line in compare.Cut(path, until)], [minute, minute + 59 * second])
            self.assertEqual([line["wall_ns"] for line in compare.Cut(path, until)], [minute, minute + 59 * second],
                             "read again on each pass")

    def test_a_resume_during_a_pass_changes_nothing_the_comparison_reads(self):
        """The recovery's own steps on a run's files (NativeCache, Journal), its Redis process aside."""
        with tempfile.TemporaryDirectory() as name, \
                mock.patch("engine.redis_child.start", return_value=(SimpleNamespace(poll=lambda: None), 1)), \
                mock.patch("engine.redis_child.ready", return_value=True), \
                mock.patch.object(paper_redis, "RedisCacheDatabase"):
            output, rdb = Path(name), Path(name) / "dump.rdb"
            journal, spool = output / "events.jsonl", output / paper_checkpoint.ACCOUNT_SPOOL
            journal.write_text("".join(json.dumps({"kind": "bar", "n": n, "wall_ns": D + n, "text": "x" * 1000}) + "\n"
                                       for n in range(5000)))
            spool.write_bytes(b"a state\n")
            rdb.write_bytes(b"cache")
            (output / "recovery").mkdir()
            paper_checkpoint.publish(output, "run", rdb)
            spool.write_bytes(b"a state\nafter the checkpoint\n")
            until = D + parity.CUT_NS
            without = list(compare.Cut(journal, until))
            reading = iter(compare.Cut(journal, until))
            read = [next(reading)]
            paper_redis.NativeCache(output, "run", "TRADER-001").working.cleanup()
            resumed = paper_journal.Journal(output)
            resumed.write("resumed")
            resumed.close()
            self.assertEqual(spool.read_bytes(), b"a state\n", "the recovery cut back what it does")
            self.assertEqual(len(list(run_journal.JournalFile(journal))), 5001)
            self.assertEqual(read + list(reading), without)
            self.assertEqual(list(compare.Cut(journal, until)), without)
            reading = iter(compare.Cut(journal, until))
            next(reading)
            journal.unlink()  # the run is sealed
            for passed in (reading, compare.Cut(journal, until)):
                self.assertIn("sealed meanwhile", refused(list, passed).message)

    def test_a_difference_with_no_known_cause_diverges_and_a_known_one_does_not(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            agrees = parity.result(written(root, 1, D, result([{"class": "differs", "cause": "unbooked_funding"},
                                                                       {"class": "same"}])), D)
            self.assertEqual((agrees["state"], agrees["reason"], parity.shown(agrees)["boundary"]),
                             ("agrees", None, "2025-12-08T00:00:00Z"))
            diverged = parity.result(written(root, 2, D, result([{"class": "run_only", "cause": "unexplained"}])), D)
            self.assertEqual(diverged["state"], "diverged")
            self.assertIn("no known cause", diverged["reason"])
            self.assertEqual(parity.result(written(root, 3, D, result(look_ahead_suspects=1)), D)["state"],
                             "diverged")
            self.assertEqual(parity.result(written(root, 4, D, result(status="failed")), D)["state"], "failed",
                             "a replay that did not pass judges nothing")
            self.assertIsNone(parity.result(written(root, 5, D, {"format": "older"}), D))
            self.assertIsNone(rerun.divergence(result()),
                             "a run with no order yet does not diverge")

    def test_the_wait_holds_the_comparison_process_which_grows_with_the_runs_age(self):
        run = {"symbols": ["BTCUSDT"] * 209, "readings": {"input_start_ns": D - 30 * DAY, "fills": 0}}
        stages = compare.in_run_stage_mib(209, 0, 0)
        self.assertGreaterEqual(parity.need_mib(run, D, 0) - stages, 1372, "#5241: the process tree's measured peak")
        older = {**run, "readings": {"input_start_ns": D - 300 * DAY, "fills": 0}}
        self.assertGreater(parity.need_mib(older, D, 0) - stages,
                           parity.need_mib(run, D, 0) - stages)
        self.assertEqual(parity.need_mib(run, D, 4) - parity.need_mib(run, D, 0), compare.in_run_stage_mib(209, 0, 4) - stages,
                         "it waits for the limit its comparison takes, its kline periods included")
        self.assertGreater(compare.in_run_stage_mib(209, 0, 4) - stages, 209 * 4 * 2.4)

    def test_the_latest_boundary_is_read_back(self):
        with tempfile.TemporaryDirectory() as name:
            written(Path(name), 7, D, result([{"class": "run_only", "cause": "unexplained"}]))
            written(Path(name), 7, D + DAY, result())
            written(Path(name), 71, D + 2 * DAY, result())
            self.assertEqual(parity.latest(Path(name), 7)["boundary_ns"], D + DAY)
            self.assertIsNone(parity.latest(Path(name), 8))
            note = Path(name) / "7-unjudged.json"
            for unread in ("{", "[]", '{"state": "failed"}', '{"state": "failed", "failures": 1}'):
                note.write_text(unread)
                self.assertEqual(parity.latest(Path(name), 7)["state"], "agrees", unread)
            note.write_text(json.dumps({"state": "failed", "failures": 1, "boundary_ns": D + DAY}))
            self.assertEqual(parity.latest(Path(name), 7)["state"], "failed")


class Scheduling(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.daemon = new_daemon(market_args=list)
        self.daemon.parity.root = self.root
        self.keeper = self.daemon.comparisons
        self.gate = self.daemon.parity
        self.calls: list[tuple] = []
        self.answer = result()

        def cli(*args, **kwargs):
            self.calls.append(args)
            output = paths.temporary_path(args[args.index("--output") + 1])  # refused when it exists, as the command does
            output.mkdir(parents=True)
            (output / "comparison.json").write_text(json.dumps(self.answer))
            return {}
        self.daemon.cli = cli
        patches = [mock.patch.object(comparisons.threading, "Thread",
                                     side_effect=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))),
                   mock.patch.object(parity.runs, "containers", return_value=[]),
                   mock.patch.object(parity.runs, "paused_runs", return_value=set()),
                   mock.patch.object(parity, "need_mib", return_value=NEED),
                   mock.patch.object(self.gate, "periods", return_value=0),
                   mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED, "room": NEED}),
                   mock.patch.object(parity.runs, "run_dir", return_value=self.root / "run")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def restart(self):
        self.keeper.states.clear()

    def check(self, now):
        self.gate.check({**RUN, "readings": {"input_start_ns": D - 8 * 3600 * 10**9}}, now)

    def test_a_running_run_is_compared_once_per_boundary_cut_ten_minutes_after_it(self):
        self.check(D + parity.WAIT_NS - 1)
        self.assertEqual(self.calls, [], "not before the boundary's decisions are in")
        self.check(D + parity.WAIT_NS)
        self.assertEqual(len(self.calls), 1)
        argv = self.calls[0]
        self.assertEqual(argv[argv.index("--until") + 1], "2025-12-08T00:10:00Z")
        self.assertIn("--preliminary", argv)
        self.assertNotIn("--timeout-seconds", argv, "its silence is limited, not its time (#6416)")
        self.assertEqual(self.gate.of(3)["state"], "agrees")
        self.check(D + DAY - 1)
        self.assertEqual(len(self.calls), 1, "a judged boundary is not compared again")
        self.check(D + DAY + parity.WAIT_NS)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual([path.name for path in self.root.iterdir()], [f"3-{D + DAY}"], "only the latest is kept")

    def test_it_is_compared_on_run_days_1_2_4_8_16(self):
        """Owner 2026-12-13 (#5367): 「按天数指数间隔比对」, not every UTC day; each comparison replays from the start."""
        for day in range(1, 18):
            self.check(D + (day - 1) * DAY + parity.WAIT_NS)
        self.assertEqual([argv[argv.index("--until") + 1][:10] for argv in self.calls],
                         ["2025-12-08", "2025-12-09", "2025-12-11", "2025-12-15", "2025-12-23"])
        self.assertEqual(self.gate.of(3)["boundary_ns"], D + 15 * DAY, "day 17 still shows day 16's")

    def test_a_run_deleted_while_compared_keeps_nothing(self):
        compare, during = self.daemon.cli, []

        def deleted_meanwhile(*args, **kwargs):
            self.keeper.forget(self.gate.place(3))
            during.append((self.gate.of(3), self.keeper.busy(self.root)))
            return compare(*args, **kwargs)
        self.daemon.cli = deleted_meanwhile
        self.check(D + parity.WAIT_NS)
        self.assertEqual((list(self.root.iterdir()), self.gate.of(3)), ([], {"state": "none"}))
        self.assertEqual(during, [({"state": "none"}, True)], "no other run's starts beside the one still running")
        self.assertFalse(self.keeper.busy(self.root))

    def test_a_killed_comparison_leaves_no_market_among_the_locks(self):
        """#6550: a kill runs no `finally` of the comparison, and its market lies outside its output."""
        locked, compare = self.root.parent / f"{self.root.name}-locks", self.daemon.cli
        self.addCleanup(shutil.rmtree, locked, ignore_errors=True)

        def killed(*args, **kwargs):
            compare(*args, **kwargs)
            (preliminary.place(Path(args[args.index("--output") + 1])) / "bar").mkdir(parents=True)
            self.assertEqual(len(list(locked.iterdir())), 1)
            raise serve.Failure(500, "PAPER_FAILED", "killed")
        self.daemon.cli = killed
        with mock.patch.dict(os.environ, {"TRADE_LOCKS": str(locked)}):
            self.check(D + parity.WAIT_NS)
        self.assertEqual((self.gate.of(3)["state"], list(locked.iterdir())), ("failed", []))

    def test_a_run_started_after_the_boundary_waits_for_the_next(self):
        self.gate.check({**RUN, "readings": {"input_start_ns": D + 60 * 10**9}},
                                 D + parity.WAIT_NS)
        self.assertEqual(self.calls, [])

    def test_a_failure_is_tried_again_after_an_hour_and_counted(self):
        self.daemon.cli = mock.Mock(side_effect=serve.Failure(409, "SOURCE_UNREACHABLE", "429"))
        self.check(D + parity.WAIT_NS)
        self.check(D + parity.WAIT_NS)
        self.assertEqual(self.daemon.cli.call_count, 1)
        self.keeper.states[self.gate.place(3)]["at"] -= parity.RETRY_SECONDS
        self.check(D + parity.WAIT_NS)
        found = self.gate.of(3)
        self.assertEqual((found["state"], found["failures"], found["reason"]), ("failed", 2, "SOURCE_UNREACHABLE: 429"))

    def test_a_boundary_left_unjudged_is_judged_by_a_later_try(self):
        """`paper compare` refuses an output that exists: what a boundary left behind made each later try of it fail."""
        cli, passes = self.daemon.cli, D + parity.WAIT_NS

        def waiting():
            with mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED - 1, "room": NEED}):
                self.check(passes)

        def failed():
            self.daemon.cli = mock.Mock(side_effect=serve.Failure(409, "SOURCE_UNREACHABLE", "429"))
            self.check(passes)

        def failed_halfway():
            def partly(*args, **kwargs):
                cli(*args, **kwargs)
                raise serve.Failure(409, "REPLAY_TIMEOUT", "late")
            self.daemon.cli = partly
            self.check(passes)

        def replay_failed():
            self.answer = result(status="failed")
            self.check(passes)
            self.assertTrue(Path(self.gate.of(3)["path"]).exists(), "what the failed replay wrote can be read")
            self.answer = result()

        def cut_off():  # the controller ended during the comparison
            (self.root / f"3-{D}" / "market").mkdir(parents=True)

        for before in (waiting, failed, failed_halfway, replay_failed, cut_off):
            with self.subTest(before=before.__name__):
                before()
                self.restart()  # a restart
                self.daemon.cli = cli
                self.check(passes)
                self.assertEqual((self.gate.of(3)["state"], self.gate.of(3).get("reason")), ("agrees", None))
                self.keeper.forget(self.gate.place(3))
                self.keeper.deleted.clear()
                self.restart()

    def test_failures_in_a_row_outlive_a_restart_and_a_failed_boundary_drops_an_earlier_agreement(self):
        """Production 2026-12-12: 27 failed tries read back after a restart as the day before's `agrees`."""
        cli = self.daemon.cli
        self.check(D + parity.WAIT_NS)
        self.assertEqual(self.gate.of(3)["state"], "agrees")
        self.daemon.cli = mock.Mock(side_effect=serve.Failure(409, "SOURCE_UNREACHABLE", "403"))
        self.check(D + DAY + parity.WAIT_NS)
        self.keeper.states[self.gate.place(3)]["at"] -= parity.RETRY_SECONDS
        self.check(D + DAY + parity.WAIT_NS)
        self.restart()  # a restart reads it back
        found = self.gate.of(3)
        self.assertEqual((found["state"], found.get("failures"), found.get("boundary_ns"), found.get("reason")),
                         ("failed", 2, D + DAY, "SOURCE_UNREACHABLE: 403"))
        self.assertEqual({path.name for path in self.root.iterdir()}, {f"3-{D}", "3-unjudged.json"})
        self.check(D + DAY + parity.WAIT_NS)  # tried again at once, and still counted
        self.assertEqual(self.gate.of(3)["failures"], 3)
        self.daemon.cli = cli
        self.restart()
        self.check(D + DAY + parity.WAIT_NS)
        self.assertEqual((self.gate.of(3)["state"], self.gate.of(3)["failures"]), ("agrees", 0))
        self.assertEqual([path.name for path in self.root.iterdir()], [f"3-{D + DAY}"])

    def test_a_boundary_left_failed_or_waiting_in_check_outlives_a_restart(self):
        self.gate.root = self.root / "in-run"  # not there before the first comparison
        with mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED - 1, "room": NEED - 1}):
            self.check(D + DAY + parity.WAIT_NS)  # too big even with every run stopped
        self.restart()
        self.assertEqual((self.gate.of(3)["state"], self.gate.of(3).get("failures")), ("failed", 1))
        with mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED - 1, "room": NEED}):
            self.check(D + 2 * DAY + parity.WAIT_NS)
            self.check(D + 3 * DAY + parity.WAIT_NS)
        self.restart()
        self.assertEqual((self.gate.of(3)["state"], self.gate.of(3).get("failures")), ("waiting", 2))

    def test_the_wait_counts_every_period_the_source_declares_read_once_off_the_pass(self):
        """An in-run comparison's killed stage is not replayed at a higher limit, and a period declared with no history
        has no warmup line: if this fails, a pool run with several is killed at every try, or a slow or failed read
        keeps the daemon from sealing and stopping the other runs."""
        declared = mock.Mock(return_value={"1-MINUTE": 0, "1-HOUR": 0, "4-HOUR": 24, "FUNDING": 3})
        with mock.patch.object(parity.db, "connect"), \
                mock.patch.object(parity.records, "read_source", return_value={"source": b"", "entry_class": "E"}), \
                registration_seams.use(resolve_runtime=lambda ref: {"image_ref": ref}, declared_warmup=declared):
            self.assertEqual(parity.Gate(self.daemon).periods(RUN), 2)
        held = []
        with mock.patch.object(parity.threading, "Thread",
                               side_effect=lambda target, args, daemon: SimpleNamespace(start=lambda: held.append(target))):
            self.check(D + parity.WAIT_NS)
            self.check(D + parity.WAIT_NS)
        self.assertEqual((len(held), self.calls), (1, []), "one read, and the pass goes on")
        with mock.patch.object(self.gate, "periods", side_effect=OSError("no space left")):
            held[0]()
        self.assertEqual((self.gate.of(3)["state"], self.gate.of(3)["failures"]), ("failed", 1))
        self.restart()
        with mock.patch.object(parity, "need_mib", return_value=NEED) as need, \
                mock.patch.object(self.gate, "periods", return_value=2):
            self.check(D + parity.WAIT_NS)
        self.assertEqual((need.call_args.args[2], len(self.calls)), (2, 1), "tried again, and compared")

    def test_a_try_that_wrote_a_comparison_and_then_failed_reads_back_failed(self):
        cli = self.daemon.cli

        def written_then_failed(*args, **kwargs):
            cli(*args, **kwargs)
            raise serve.Failure(409, "REPLAY_TIMEOUT", "late")
        self.daemon.cli = written_then_failed
        self.check(D + parity.WAIT_NS)
        self.restart()
        self.assertEqual((self.gate.of(3)["state"], self.gate.of(3).get("failures")), ("failed", 1))

    def test_it_waits_for_free_paper_memory_and_a_boundary_left_waiting_counts_as_a_failure(self):
        with mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED - 1, "room": NEED}):
            self.check(D + parity.WAIT_NS)
            self.assertEqual((self.calls, self.gate.of(3)["state"]), ([], "waiting"))
            self.check(D + DAY + parity.WAIT_NS)
        found = self.gate.of(3)
        self.assertEqual((found["state"], found["failures"]), ("waiting", 1))
        self.check(D + DAY + parity.WAIT_NS)
        self.assertEqual(len(self.calls), 1, "compared once memory allows")

    def test_a_wait_counts_at_each_day_boundary_between_comparison_days(self):
        """#5367 change check: a run left waiting on day 4 is marked uncompared on day 5, not day 8."""
        for day in (1, 2):
            self.check(D + (day - 1) * DAY + parity.WAIT_NS)
        with mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED - 1, "room": NEED}):
            for day in (4, 5, 5, 6):
                self.check(D + (day - 1) * DAY + parity.WAIT_NS)
        found = self.gate.of(3)
        self.assertEqual((found["state"], found["boundary_ns"], found["failures"]), ("waiting", D + 3 * DAY, 2))

    def test_a_comparison_paper_cannot_hold_with_every_run_stopped_fails_at_once(self):
        """#5236: not left waiting for memory that never comes, nor started to be killed."""
        with mock.patch.object(parity.runs, "memory_state", return_value={"free": NEED, "room": NEED - 1}):
            self.check(D + parity.WAIT_NS)
        found = self.gate.of(3)
        self.assertEqual((self.calls, found["state"], found["failures"]), ([], "failed", 1))
        self.assertIn(f"needs {NEED} MiB", found["reason"])

    def test_a_paused_runs_memory_counts_as_taken(self):
        with mock.patch.object(parity.runs, "paused_runs", return_value={5}), \
                mock.patch.object(parity.runs, "memory_state",
                                  side_effect=lambda present, paused=frozenset(): {"free": NEED - 1024 * len(paused),
                                                                                  "room": NEED}):
            self.check(D + parity.WAIT_NS)
        self.assertEqual((self.calls, self.gate.of(3)["state"]), ([], "waiting"))

    def test_a_diverged_run_is_not_compared_again(self):
        self.answer = result([{"class": "run_only", "cause": "unexplained"}])
        self.check(D + parity.WAIT_NS)
        self.assertEqual(self.gate.of(3)["state"], "diverged")
        self.check(D + DAY + parity.WAIT_NS)
        self.assertEqual(len(self.calls), 1)
        self.restart()  # a restart reads it back
        self.check(D + 2 * DAY + parity.WAIT_NS)
        self.assertEqual(len(self.calls), 1)

    def test_a_result_is_taken_when_the_run_resumed_during_the_comparison(self):
        cli = self.daemon.cli

        def resumed(*args, **kwargs):
            (self.root / "run" / "out").mkdir(parents=True)
            (self.root / "run" / "out" / "launches.jsonl").write_text(json.dumps({"action": "resume", "wall_ns": 1}) + "\n")
            return cli(*args, **kwargs)
        self.daemon.cli = resumed
        self.check(D + parity.WAIT_NS)
        self.assertEqual((self.gate.of(3)["state"], self.gate.of(3)["failures"]), ("agrees", 0))

    def test_one_comparison_at_a_time(self):
        """A comparison takes a controller's memory (#5241): a second run's waits for the next pass."""
        cli, during = self.daemon.cli, []

        def beside(*args, **kwargs):
            during.append(self.gate.of(3))
            self.gate.check({"paper_id": 4, "readings": {"input_start_ns": D - 8 * 3600 * 10**9}}, D + parity.WAIT_NS)
            return cli(*args, **kwargs)
        self.daemon.cli = beside
        self.check(D + parity.WAIT_NS)
        self.assertEqual((len(self.calls), self.gate.of(4)), (1, {"state": "none"}))
        self.assertEqual(during, [{"state": "comparing", "boundary_ns": D, "at": mock.ANY, "failures": 0}])

    def test_one_the_page_asked_for_does_not_hold_it_back(self):
        self.keeper.hold(self.daemon.requested.place(5), {"state": "comparing"})
        self.check(D + parity.WAIT_NS)
        self.assertEqual(len(self.calls), 1)


class Notice(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name).resolve() / "release"
        root = self.state / "live-root"
        (root / "notify").mkdir(parents=True, mode=0o700)
        root.chmod(0o700)
        (root / "notify/telegram.json").write_text(json.dumps({"bot_token": TOKEN, "chat_id": 42}))
        (root / "notify/telegram.json").chmod(0o600)
        self.sent: list[str] = []

    def tick(self, parity: dict) -> None:
        run = {"id": 9, "candidate": "carry@39", "state": "running", "parity": parity}

        def probe(path, routed=False):
            if routed:
                return {"status": 200, "ok": True}
            if path == "/api/paper/runs":
                return {"runs": [run]}
            raise RuntimeError("not probed here")
        notices = notices_module.Notices(self.state, lambda token, method, body: self.sent.append(body["text"]),
                                         lambda line: None, lambda: D)
        notices.watch(probe, lambda container: None)
        with contextlib.redirect_stderr(io.StringIO()):
            notices.send()

    def test_a_divergence_is_sent_once_while_it_lasts(self):
        diverged = {"state": "diverged", "boundary": "2025-12-08T00:00:00Z",
                    "reason": "1 order group(s) differ for no known cause"}
        self.tick(diverged)
        self.tick(diverged)
        self.assertEqual(self.sent, ["Paper run 9 (carry@39) decides unlike its replay up to 2025-12-08T00:00:00Z: "
                                     "1 order group(s) differ for no known cause. It keeps running; see the Paper page "
                                     "and the comparison."])
        self.tick({"state": "agrees"})
        self.tick(diverged)
        self.assertEqual(len(self.sent), 2, "sent again after it cleared")

    def test_two_failed_tries_in_a_row_are_sent_and_one_is_not(self):
        self.tick({"state": "failed", "failures": 1, "boundary": "2025-12-08T00:00:00Z"})
        self.assertEqual(self.sent, [])
        self.tick({"state": "failed", "failures": 2, "boundary": "2025-12-08T00:00:00Z"})
        self.assertEqual(len(self.sent), 1)
        self.assertIn("could not be compared with its replay 2 times", self.sent[0])
        for state, failures in (("comparing", 2), ("failed", 3), ("comparing", 3)):  # an hourly retry is no recovery
            self.tick({"state": state, "failures": failures, "boundary": "2025-12-08T00:00:00Z"})
        self.assertEqual(len(self.sent), 1)

    def test_a_boundary_passed_waiting_for_memory_is_sent(self):
        self.tick({"state": "waiting", "failures": 0, "boundary": "2025-12-08T00:00:00Z"})
        self.assertEqual(self.sent, [])
        self.tick({"state": "waiting", "failures": 1, "boundary": "2025-12-09T00:00:00Z"})
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
