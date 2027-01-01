"""If this fails, the Live control's daily comparison (live.daily) compares the wrong day or trading starts, keeps a
record that loses a failure, a killed attempt or a reported decision, reports the same decision again, runs two
comparisons at once, leaves another comparison's leftovers, runs outside its own temporary directory, starts its
container without the control's image, user, mounts and its own memory limit, or starts one on a host where no run
needs it."""

from __future__ import annotations

from datetime import date
import hashlib
import itertools
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from engine.live_venue import MANIFEST_FORMAT
from runtime import container
from ledger import native_reports
from live import compare, daily, state
from registration import seams
from shared import clock
from shared.refusals import refuse
from tests.live.test_compare import MINUTE, RESTART, START, Pack, restart
from tests.live.durable import assert_durable_replace


DAY = daily.DAY_NS
TODAY = "2026-11-12"  # Y is 2026-11-11, the day of the Pack's trading


def measures(groups=1, fills=1, slippage=None, held=(), equity=("1", "1"), apart=0) -> dict:
    return {"groups": groups, "unclear": 1, "entries_unfilled": 0, "partial_fills": 0, "fills_paired": fills, "fills_apart": apart,
            "adverse_slippage_bps": slippage, "fees": {"run": "0.1", "replay": "0.1", "difference": "0"},
            "equity_change": {"run": equity[0], "replay": equity[1],
                              "difference": str(float(equity[0]) - float(equity[1]))},
            "holds": {"held": len(held), "held_ns": list(held), "held_ns_median": None, "held_ns_p90": None,
                      "ended_runs": 0}}


class Daily(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "account"
        self.root.mkdir(mode=0o700)
        (self.root / "account.lock").touch(mode=0o600)
        self.pack = Pack(self.root)
        restart(self.pack)
        self.status = {"state": "running", "mode": "run"}
        self.calls: list[tuple] = []
        self.held: list[Path | None] = []
        self.results: dict = {}
        observe = mock.patch.object(daily.runs, "observe", side_effect=lambda root, run_id: dict(self.status))
        observe.start()
        self.addCleanup(observe.stop)
        whole = mock.patch.object(daily.runs, "read_manifest")
        self.manifest = whole.start()
        self.addCleanup(whole.stop)
        compared = mock.patch.object(compare, "compare", side_effect=self.compare)
        compared.start()
        self.addCleanup(compared.stop)

    def compare(self, root, run_id, market, at, output, timeout, number, since, until, held=None, stages=None):
        self.calls.append((number, since, until, timeout))
        self.held.append(held)
        found = self.results.get(number, {})
        if isinstance(found, Exception):
            raise found
        return {"segment": {"number": number, "of": 2}, "window": {"start": "s", "end": "e"}, "market_day": "2026-11-11",
                "summary": {"look_ahead_suspects": found.get("suspects", 0)}, "replay": found.get("replay", {"status": "passed"}),
                "measures": found.get("measures", measures()), "unexplained": found.get("unexplained", [])}

    def test_a_run_with_damaged_inputs_is_not_compared(self):
        self.manifest.side_effect = state.fail("LIVE_IDENTITY_CHANGED", "changed")
        self.assertIsNone(daily.compare_run(self.root, {}, self.pack.run_id, clock.day_ns(date.fromisoformat(TODAY)),
                                            self.root / "out"))
        self.assertEqual(self.calls, [])

    def day(self, today: str = TODAY) -> dict | None:
        record = daily.compare_run(self.root, {}, self.pack.run_id, clock.day_ns(date.fromisoformat(today)), self.root / "out")
        if record is not None:
            daily.write_record(self.root, self.pack.run_id, record)
        return record

    def test_a_running_run_compares_every_trading_start_in_the_week_to_yesterday_cut_at_its_end(self):
        bound = clock.day_ns(date.fromisoformat(TODAY))
        self.results = {1: {"measures": measures(fills=1, slippage=2.0, held=(5,), equity=("1", "2"), apart=1)},
                        2: {"measures": measures(fills=3, slippage=6.0, held=(1, 9), equity=("2", "0"), apart=2),
                            "unexplained": [{"at": "b", "at_ns": RESTART + MINUTE, "class": "run_only"},
                                            {"at": "a", "at_ns": START - 8 * DAY, "class": "differs"}]}}
        record = self.day()
        self.assertEqual(self.calls, [(1, bound - 7 * DAY, bound, 3600), (2, bound - 7 * DAY, bound, 3600)])
        self.assertEqual((record["day"], record["state"], record["done"], record["failures"]),
                         ("2026-11-11", "done", "2026-11-11", 0))
        self.assertEqual([row["at"] for row in record["unexplained"]], ["b"])  # the other is outside the week
        self.assertEqual((record["unexplained_count"], record["unexplained_week"]), (1, 1))
        found = record["measures"]
        self.assertEqual(found["unclear"], 2)
        self.assertEqual((found["fills_paired"], found["fills_apart"], found["adverse_slippage_bps"]), (4, 3, 5.0))  # weighted by fills
        self.assertEqual(found["holds"]["held_ns"], [1, 5, 9])
        self.assertEqual((found["holds"]["held_ns_median"], found["equity_change"]["difference"]), (5, "1"))
        self.assertEqual(daily.read_record(self.root / "runs" / self.pack.run_id)["state"], "done")
        self.assertIsNone(self.day())  # done for the day: not compared again
        self.assertEqual(len(self.calls), 2)

    def test_a_start_without_a_replayed_equity_change_leaves_the_combined_replay_and_difference_unknown(self):
        unreplayed = measures(equity=("5", "0"))
        unreplayed["equity_change"] |= {"replay": None, "difference": None}
        self.assertEqual(daily.combine([measures(equity=("1", "2")), unreplayed])["equity_change"],
                         {"run": "6", "replay": None, "difference": None})

    def test_the_record_is_replaced_durably(self):
        record = daily.compare_run(self.root, {}, self.pack.run_id, clock.day_ns(date.fromisoformat(TODAY)), self.root / "out")
        assert_durable_replace(self, self.root / "runs" / self.pack.run_id / daily.RECORD,
                               lambda: daily.write_record(self.root, self.pack.run_id, record))

    def test_a_trading_start_outside_the_week_or_after_the_cut_is_not_replayed(self):
        kept = self.root / daily.HELD / self.pack.run_id
        self.day()
        self.assertEqual(self.held, [kept / "1", kept / "2"])  # each start's replay is held (replay.held)
        (kept / "1").mkdir()
        (kept / "2-kline-flow-premium-index").mkdir()
        self.calls.clear()
        os.remove(self.root / "runs" / self.pack.run_id / daily.RECORD)
        self.day("2026-11-19")  # Y is 11-18: the week from 11-12 holds neither start (the second runs on)
        self.assertEqual([call[0] for call in self.calls], [2])
        self.assertFalse((kept / "1").exists())  # out of the week: its held replay goes
        self.assertTrue((kept / "2-kline-flow-premium-index").exists(), "the one a later start's source asked for stays")
        self.calls.clear()
        self.status = {"state": "clean_stopped", "mode": "run"}
        os.remove(self.root / "runs" / self.pack.run_id / daily.RECORD)
        self.day("2026-11-13")  # ended on 11-11: compared to the end of that day, not yesterday
        self.assertEqual({call[2] for call in self.calls}, {clock.day_ns(date.fromisoformat("2026-11-12"))})

    def test_an_uncovered_day_waits_and_is_tried_again_and_an_empty_one_is_final(self):
        self.results = {1: refuse("COMPARE_UNCOVERED", "not yet")}
        self.assertEqual((self.day()["state"], self.day()["state"]), ("waiting", "waiting"))
        self.results = {1: refuse("LIVE_COMPARE_EMPTY", "no minute"), 2: refuse("LIVE_COMPARE_EMPTY", "no minute")}
        self.assertEqual(self.day()["state"], "empty")
        self.assertIsNone(self.day())

    def test_failures_count_days_in_a_row_and_a_killed_attempt_is_a_failure_not_retried_forever(self):
        self.results = {1: state.fail("LIVE_IDENTITY_CHANGED", "changed")}
        self.assertEqual((self.day()["code"], self.day("2026-11-12"), self.day("2026-11-13")["failures"]),
                         ("LIVE_IDENTITY_CHANGED", None, 2))
        directory = self.root / "runs" / self.pack.run_id
        stopped = {**daily.read_record(directory), "day": "2026-11-13", "state": "running", "failures": 2}
        daily.write_record(self.root, self.pack.run_id, {key: value for key, value in stopped.items() if key != "format"})
        killed = self.day("2026-11-14")
        self.assertEqual((killed["state"], killed["code"], killed["failures"]), ("failed", "stopped", 3))
        self.results = {}
        record = self.day("2026-11-15")
        self.assertEqual((record["state"], record["failures"]), ("done", 0))
        self.results = {1: state.fail("LIVE_IDENTITY_CHANGED", "changed")}
        self.assertEqual(self.day("2026-11-16")["failures"], 1)
        self.results = {1: refuse("COMPARE_UNCOVERED", "not yet")}  # the next day's first try is before its import
        self.assertEqual(self.day("2026-11-17")["state"], "waiting")
        self.results = {1: state.fail("LIVE_IDENTITY_CHANGED", "changed")}
        self.assertEqual(self.day("2026-11-17")["failures"], 2)  # a wait between failures keeps the count (#4999)

    def test_a_replay_that_did_not_pass_is_a_failed_day_that_still_gives_the_differences_found(self):
        early = {"at": "early", "at_ns": START + MINUTE, "class": "run_only"}
        self.results = {1: {"unexplained": [early]}, 2: {"replay": {"status": "invalid", "problems": [{"code": "NATIVE_EXIT_NONZERO"}]}}}
        record = self.day()
        self.assertEqual([record[key] for key in ("state", "code", "done", "failures", "unexplained_count")],
                         ["failed", "NATIVE_EXIT_NONZERO", None, 1, 1])
        self.results = {1: {"unexplained": [early]}}
        record = self.day("2026-11-13")
        self.assertEqual([record[key] for key in ("state", "code", "failures", "unexplained_count")], ["done", None, 0, 1])

    def test_a_decision_already_reported_is_not_reported_again(self):
        late = {"at": "late", "at_ns": clock.day_ns(date.fromisoformat("2026-11-12")) + DAY // 2, "class": "replay_only"}
        early = {"at": "early", "at_ns": START + MINUTE, "class": "run_only"}
        self.results = {2: {"unexplained": [early]}}
        self.assertEqual(self.day()["unexplained_count"], 1)
        self.results = {2: {"unexplained": [early, late]}}
        record = self.day("2026-11-13")
        self.assertEqual(([row["at"] for row in record["unexplained"]], record["unexplained_week"]), (["late"], 2))

    def test_a_reconciliation_a_run_that_never_traded_or_one_ended_over_a_week_ago_is_left_alone(self):
        self.status = {"state": "running", "mode": "reconcile"}
        self.assertIsNone(self.day())
        self.status = {"state": "clean_stopped", "mode": "run"}
        self.assertIsNone(self.day("2026-11-30"))
        self.assertEqual(self.calls, [])


    def test_a_failed_run_reconciled_later_is_compared_to_the_end_of_the_day_it_failed(self):
        journal = self.root / "runs" / self.pack.run_id / "out" / "events.jsonl"
        manifest = journal.parents[1] / "inputs" / "manifest.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "format": MANIFEST_FORMAT}))
        trading = [{**row, "mode": "run"} if row.get("event") == "connecting" else row for row in compare._lines(journal)]
        trading.append({"event": "unresolved", "observed_ns": RESTART + 13 * MINUTE})
        ended = clock.day_ns(date.fromisoformat(TODAY))  # the end of 2026-11-11
        for days, connected, status in ((0, True, "reconciled_flat"), (0, False, "venue_flat"), (3, True, "reconciled_flat"),
                                        (8, False, "venue_flat"), (3, True, "unresolved")):
            at = RESTART + 20 * MINUTE + days * DAY
            rows = [{"event": "preflight", "mode": "reconcile", "observed_ns": at},
                    *([{"event": "connecting", "mode": "reconcile", "observed_ns": at + 1}] if connected else []),
                    {"event": "reconcile_stopped" if status == "unresolved" else status, "observed_ns": at + 2}]
            journal.write_text("".join(json.dumps(row) + "\n" for row in [*trading, *rows]))
            today = native_reports.utc_day(max(ended, clock.day_ns(date.fromisoformat(TODAY)) + min(days, 5) * DAY))
            with self.subTest(days=days, connected=connected, status=status):
                self.calls.clear()
                (journal.parents[1] / daily.RECORD).unlink(missing_ok=True)
                state.append(journal.parents[1] / "lifecycle.jsonl", "launch_requested", self.pack.run_id, mode="reconcile",
                             container="runner")
                self.status = {"state": "running", "mode": "reconcile"}
                self.assertEqual((self.day(today), daily.needed(self.root, clock.day_ns(date.fromisoformat(today)))), (None, {}))
                self.status = {"state": status, "mode": "reconcile"}
                self.assertEqual(list(daily.needed(self.root, clock.day_ns(date.fromisoformat(today)))), [self.pack.run_id])
                self.assertEqual((self.day(today) or {}).get("day"), "2026-11-11")
                self.assertEqual({call[2] for call in self.calls}, {ended})
                self.assertEqual(daily.needed(self.root, clock.day_ns(date.fromisoformat(today))), {}, "once")
        # Not reconciled yet, and its day's archive late: the next days still wait for that day, not for one it never ran.
        journal.write_text("".join(json.dumps(row) + "\n" for row in trading))
        (journal.parents[1] / daily.RECORD).unlink()
        self.status = {"state": "unresolved", "mode": "run"}
        self.results = {1: refuse("COMPARE_UNCOVERED", "not yet")}
        self.assertEqual([(found["day"], found["state"]) for found in (self.day() or {}, self.day("2026-11-13") or {})],
                         [("2026-11-11", "waiting")] * 2)
        self.results = {}
        self.assertEqual((self.day("2026-11-14") or {}).get("state"), "done")
        self.assertIsNone(self.day("2026-11-15"), "once")
        self.status["state"] = "interrupted"  # it starts again
        self.assertEqual((self.day("2026-11-15") or {}).get("day"), "2026-11-14")


class Pass(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "account"
        self.root.mkdir(mode=0o700)
        (self.root / "account.lock").touch(mode=0o600)
        (self.root / "runs" / "run-a").mkdir(parents=True)
        tmpdir = os.environ.get("TMPDIR")
        self.addCleanup(lambda: os.environ.__setitem__("TMPDIR", tmpdir) if tmpdir else os.environ.pop("TMPDIR", None))
        self.addCleanup(setattr, tempfile, "tempdir", None)

    def test_one_pass_holds_the_lock_cleans_leftovers_and_works_in_its_own_temporary_directory(self):
        leftover = self.root / daily.TMP / "day-old"
        leftover.mkdir(parents=True)
        (leftover.parent / "inputs.lock").touch()
        seen = {}

        def compared(root, market, run_id, today, output, blocked):
            seen.update(run_id=run_id, market=market, output=output, temporary=tempfile.gettempdir(),
                        leftover=leftover.exists())
            return {"day": "2026-11-11", "state": "done"}

        key = lambda root: hashlib.sha256(str(root).encode()).hexdigest()[:10]  # noqa: E731
        own = f"trade-live-compare-{key(self.root.absolute())}-run-a-1a2b"
        other = f"trade-live-compare-{key(self.root / 'other')}-run-a-3c4d"  # another Live root's, never removed
        docker = mock.Mock(return_value=mock.Mock(stdout=f"{own}\n{other}\nother\n"))
        with mock.patch.object(daily, "compare_run", side_effect=compared), \
                mock.patch.object(daily.subprocess, "run", docker):
            found = daily.run(self.root, Path("/market"), TODAY)
        self.assertEqual(found, {"state": "done", "runs": {"run-a": "done"}})
        self.assertEqual(seen["market"]["root"], "/market")
        self.assertEqual(seen["market"].get("name"), "live")  # the replay's export reads its name (#5026)
        seams.Market(seen["market"])
        self.assertEqual(Path(seen["temporary"]), Path(seen["output"]).parent, "one root names its inputs volumes (#6550)")
        self.assertEqual(Path(seen["output"]).parent, (self.root / daily.TMP).resolve())
        self.assertFalse(seen["leftover"])
        self.assertEqual(list((self.root / daily.TMP).iterdir()), [])
        removed = [call.args[0] for call in docker.call_args_list if call.args[0][:2] == ["docker", "rm"]]
        self.assertEqual(removed, [["docker", "rm", own]])
        (self.root / daily.HELD / "run-a" / "1").mkdir(parents=True)
        (self.root / daily.HELD / "gone").mkdir()  # a run no longer listed
        for status, kept in (("running", ["run-a"]), ("clean_stopped", [])):  # an ended run's held replays go too
            with mock.patch.object(daily, "compare_run", return_value=None), \
                    mock.patch.object(daily.runs, "observe", return_value={"state": status, "mode": "run"}):
                daily.run(self.root, Path("/market"), TODAY)
            self.assertEqual([path.name for path in (self.root / daily.HELD).iterdir()], kept)
        self.assertEqual(json.loads((self.root / "runs" / "run-a" / daily.RECORD).read_text())["state"], "done")

    def test_a_second_pass_while_one_holds_the_lock_does_nothing(self):
        with state.lock(self.root / daily.LOCK, blocking=False) as held, mock.patch.object(daily, "compare_run") as compared:
            self.assertTrue(held)
            self.assertEqual(daily.run(self.root, Path("/market"), TODAY), {"state": "busy", "runs": {}})
        compared.assert_not_called()

    def test_a_record_behind_a_link_is_never_read(self):
        directory = self.root / "runs" / "run-a"
        (self.root / "elsewhere.json").write_text(json.dumps({"format": daily.FORMAT, "state": "done"}))
        (directory / daily.RECORD).symlink_to(self.root / "elsewhere.json")
        self.assertIsNone(daily.read_record(directory))


class Container(unittest.TestCase):
    INSPECTED = {"Id": "c0ffee", "Image": "sha256:" + "a" * 64,
                 "Config": {"User": "1000:1000", "Env": ["HOME=/tmp", "DOCKER_HOST=unix:///var/run/docker.sock",
                                                         "TRADE_PAGE=https://x", "DOCKER_CONFIG=/tmp/docker-public"]},
                 "HostConfig": {"NetworkMode": "trade-backend", "GroupAdd": ["988"], "CapDrop": ["ALL"],
                                "CapAdd": ["DAC_READ_SEARCH"], "SecurityOpt": ["no-new-privileges:true"]}}

    def test_the_comparison_container_is_the_controls_own_with_its_own_limits(self):
        argv = daily.launch_argv(self.INSPECTED, "trade-live-daily", [
            "live", "compare-daily", "--root", "/srv/live", "--market-root", "/srv/market", "--today", TODAY])
        self.assertEqual(argv[:4], ["docker", "run", "--rm", "--init"])
        pairs = list(itertools.pairwise(argv))
        for pair in (("--volumes-from", "c0ffee"), ("--network", "trade-backend"), ("--memory", "2g"),
                     ("--memory-swap", "2g"), ("--cpus", "1"), ("--user", "1000:1000"), ("--group-add", "988"),
                     ("--cap-drop", "ALL"), ("--cap-add", "DAC_READ_SEARCH"),
                     ("--security-opt", "no-new-privileges:true"), ("--env", "HOME=/tmp"),
                     ("--label", f"{container.ROOM}={container.UNRECORDED}")):  # counted at its limit while it runs
            self.assertIn(pair, pairs)
        self.assertNotIn(("--env", "TRADE_PAGE=https://x"), pairs)
        self.assertEqual(argv[argv.index("--entrypoint"):], [
            "--entrypoint", "python", "sha256:" + "a" * 64, "-m", "cli.main", "live", "compare-daily",
            "--root", "/srv/live", "--market-root", "/srv/market", "--today", TODAY])

    def test_it_starts_from_half_past_midnight_at_most_once_an_hour(self):
        midnight = clock.day_ns(date.fromisoformat(TODAY))
        minute = 60 * 10**9
        self.assertFalse(daily.due(midnight + 29 * minute, None))
        self.assertTrue(daily.due(midnight + 31 * minute, None))
        self.assertFalse(daily.due(midnight + 59 * minute, midnight + 31 * minute))
        self.assertTrue(daily.due(midnight + 61 * minute, midnight + 59 * minute))
        self.assertFalse(daily.due(midnight + 61 * minute + 20 * minute, midnight + 61 * minute))

    def test_outside_a_container_the_control_starts_nothing(self):
        with mock.patch.object(daily, "CONTAINER_MARK", Path("/nonexistent")), \
                mock.patch.object(daily.subprocess, "run") as docker:
            self.assertIsNone(daily.launch(Path("/r"), Path("/m"), 0, {}))
        docker.assert_not_called()


class ReplayedFrom(unittest.TestCase):
    def test_a_comparison_replays_every_trading_start_reaching_into_its_window(self):
        day = daily.DAY_NS
        events = [{"event": "connecting", "observed_ns": 0}, {"event": "warmup", "at_ns": 10 * day},
                  {"event": "connecting", "observed_ns": 100 * day}, {"event": "warmup", "at_ns": 100 * day + 5}]
        self.assertEqual(compare.replayed_from(events, 99 * day, 106 * day), 10 * day, "the first ran into it")
        self.assertEqual(compare.replayed_from(events, 114 * day, 121 * day), 100 * day + 5, "it ended before")
        self.assertEqual(compare.replayed_from(events, 0, 50 * day), 10 * day, "a later start is not replayed")
        self.assertEqual(compare.replayed_from([], 0, 110 * day), 110 * day)


class Needed(unittest.TestCase):
    """The control's comparer (daily.tick, every minute from live.serve) over three hours of TODAY."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "account"
        self.root.mkdir(mode=0o700)
        (self.root / "account.lock").touch(mode=0o600)
        self.status = {"state": "running", "mode": "run"}
        self.started: list[list[str]] = []
        for patch in (mock.patch.object(daily, "CONTAINER_MARK", self.root),
                      mock.patch.dict(os.environ, {"HOSTNAME": "control"}),
                      mock.patch.object(daily.subprocess, "run", side_effect=self.docker),
                      mock.patch.object(daily.runs, "read_manifest"),
                      mock.patch.object(daily.runs, "observe", side_effect=lambda root, run_id: dict(self.status))):
            patch.start()
            self.addCleanup(patch.stop)

    def docker(self, argv, **_):
        if argv[:2] == ["docker", "run"]:
            self.started.append(argv)
        return mock.Mock(stdout=json.dumps([Container.INSPECTED]) if argv[:2] == ["docker", "inspect"] else "")

    def hours(self) -> int:
        """`docker run`s of the comparer looking once a minute from midnight to 03:00."""
        last, midnight = None, clock.day_ns(date.fromisoformat(TODAY))
        for minute in range(3 * 60):
            last = daily.tick(self.root, Path("/market"), midnight + minute * 60 * 10**9, last)
        return len(self.started)

    def launched(self) -> Path:
        pack = Pack(self.root)
        restart(pack)
        directory = self.root / "runs" / pack.run_id
        manifest = directory / "inputs" / "manifest.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "format": MANIFEST_FORMAT}))
        state.append(directory / "lifecycle.jsonl", "launch_requested", pack.run_id, mode="run", container="runner")
        return directory

    def test_a_host_without_a_started_run_starts_no_comparison(self):
        self.assertEqual(self.hours(), 0)  # no runs
        Pack(self.root)  # prepared, never started
        self.assertEqual(self.hours(), 0)
        os.remove(self.root / "account.lock")  # no initialized root
        self.assertEqual(self.hours(), 0)

    def test_a_run_with_damaged_inputs_starts_no_comparison(self):
        self.launched()
        with mock.patch.object(daily.runs, "read_manifest", side_effect=state.fail("LIVE_IDENTITY_CHANGED", "changed")):
            self.assertEqual(self.hours(), 0)

    def test_a_started_run_gets_one_comparison_an_hour_as_before(self):
        self.launched()
        self.assertEqual(self.hours(), 3)  # 00:30, 01:00, 02:00
        self.assertEqual(self.started[0][-6:], ["--root", str(self.root), "--market-root", "/market", "--today", TODAY])

    def test_the_container_is_sized_by_the_earliest_warm_up_it_replays(self):
        directory = self.launched()
        first = clock.day_ns(date.fromisoformat(TODAY)) + 30 * 60 * 10**9  # the first look that starts one
        start = compare.segments({"events": compare._lines(directory / "out" / "events.jsonl")})[0]["start"]
        days = (first - start) // daily.DAY_NS + 1
        with mock.patch.object(daily, "room_mib", return_value=None, create=True):
            self.assertEqual(self.hours(), 3)
        argv = self.started[0]
        self.assertEqual(argv[argv.index("--memory") + 1], f"{container.compare_child_mib(days)}m")

    def test_a_host_without_room_for_it_fails_the_day_by_name_and_starts_no_container(self):
        directory = self.launched()
        with mock.patch.object(daily, "room_mib", return_value=512, create=True), \
                mock.patch.object(compare, "read_pack", side_effect=AssertionError("held the run's whole journal (#6950)")):
            self.assertEqual(self.hours(), 0)
        record = daily.read_record(directory)
        self.assertEqual((record["state"], record["code"], record["failures"]), ("failed", "LIVE_COMPARE_MEMORY", 1))
        self.assertFalse((self.root / daily.TMP).exists(), "a blocked day replays nothing")

    def test_a_record_final_for_the_day_starts_none_and_one_waiting_still_does(self):
        directory = self.launched()
        (directory / daily.RECORD).write_text(json.dumps({"format": daily.FORMAT, "day": "2026-11-11", "state": "done"}))
        self.assertEqual(self.hours(), 0)
        (directory / daily.RECORD).write_text(json.dumps({"format": daily.FORMAT, "day": "2026-11-11",
                                                          "state": "waiting"}))
        self.assertEqual(self.hours(), 3)
