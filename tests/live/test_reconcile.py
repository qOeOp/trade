"""Live admission needs a reconciled Paper run (20261120-06, decided 2026-11-21): the bar a comparison must meet, the
serving control's background answer, and preparation's question to it over the control socket. Only MatchingTests has
a database; elsewhere the Paper runs, images and comparisons are stand-ins, and ReplayEvidenceTests covers the check
inside preparation."""

from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import unittest.mock
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from ledger import db, paper, strategies
from live import configuration, control, reconcile, serve
from shared.refusals import refuse
from tests.helpers import refused
from tests.ledger.dolt import BINARY, SKIP, Service, sha, source
from tests.live.authority_fixture import serve_control

CODE = {"source_files_sha256": "1" * 64, "audit_source_sha256": "2" * 64, "dependency_lock_sha256": "3" * 64}
LIVE_IMAGE = "ghcr.io/qoeop/trade-runtime@sha256:" + "b" * 64
SOURCE = "5" * 64


def comparison(**changes) -> dict:
    """A comparison.json that reconciles, with `changes`."""
    value = {"data_source": "archive", "preliminary": None, "replay": {"status": "passed"},
             "window": {"start": "2026-12-05T16:24:00Z", "end": "2026-12-07T00:10:00Z"},
             "summary": {"groups": 2, "look_ahead_suspects": 0, "equity_unexplained_minutes": 0},
             "groups": [{"class": "same"}, {"class": "differs", "cause": "consequence"}]}
    for key, item in changes.items():
        value[key] = {**value[key], **item} if isinstance(item, dict) and isinstance(value.get(key), dict) else item
    return value


def config(directory: Path) -> configuration.Configuration:
    return configuration.Configuration(root=directory / "live-root", socket=directory / "socket" / "control.sock",
                                       research_ledger=directory / "profiles" / "research.json", runtime=LIVE_IMAGE,
                                       market_root=directory / "market")


class BarTests(unittest.TestCase):
    def test_only_an_archive_comparison_with_orders_and_nothing_unexplained_reconciles(self):
        self.assertIsNone(reconcile.unreconciled(comparison()))
        for changes, reason in (
                ({"data_source": "rest", "preliminary": {"minutes": 3}}, "preliminary"),
                ({"replay": {"status": "invalid"}}, "did not pass"),
                ({"summary": {"groups": None}}, "did not pass"),
                ({"summary": {"groups": 0}, "groups": []}, "no order group"),
                ({"groups": [{"class": "differs", "cause": "unexplained"}, {"class": "same"}]}, "1 order group"),
                ({"groups": [{"class": "differs", "cause": "late_bar"}, {"class": "differs", "cause": "consequence"}]},
                 "no order group agrees"),
                ({"summary": {"look_ahead_suspects": 1}}, "look-ahead"),
                ({"summary": {"equity_unexplained_minutes": 4}}, "4 equity minute"),
                ({"window": None}, "no readable")):
            with self.subTest(changes=changes):
                self.assertIn(reason, reconcile.unreconciled(comparison(**changes)) or "")

    def test_a_run_reconciles_only_over_two_utc_day_boundaries_each_ten_minutes_behind(self):
        """Gate A (docs/plans/paper-parity-gates-20261207.zh.md): #4825 parted Paper from its replay at the first."""
        for start, end, crossed in (("2026-12-06T16:24:00Z", "2026-12-07T23:59:00Z", 1),
                                    ("2026-12-05T16:24:00Z", "2026-12-07T00:09:59Z", 1),
                                    ("2026-12-06T00:00:00Z", "2026-12-08T00:09:59Z", 1),  # a start on one is not across it
                                    ("2026-12-05T16:24:00Z", "2026-12-07T00:10:00Z", 2)):
            with self.subTest(start=start, end=end):
                found = reconcile.unreconciled(comparison(window={"start": start, "end": end})) or ""
                self.assertEqual(f"crosses {crossed} UTC day" in found, crossed < 2, found)


@unittest.skipUnless(BINARY, SKIP)
class MatchingTests(unittest.TestCase):
    def test_only_sealed_complete_runs_of_the_source_on_exactly_its_contracts_match_newest_first(self):
        """#6598: another strategy's Paper run would admit a candidate to Live on evidence that is not its own."""
        service = Service()
        self.addCleanup(service.close)
        research, profile = service.ledger("research"), service.ledger("paper", holds="paper")
        for name in ("own", "other"):
            strategies.publish_candidate(research, source(name), name, "Fixture", "template root")
            with db.connect(research, "reader") as conn:
                paper.copy_source(profile, strategies.read_runnable(conn, f"{name}@1"))
        pair, complete, runs = ["BTCUSDT", "ETHUSDT"], {"reasons": []}, {}
        with db.connect(profile, "writer") as conn:
            for number, (label, name, symbols, seal) in enumerate((
                    ("older", "own", pair, complete), ("newer", "own", pair[::-1], complete),
                    ("another strategy", "other", pair, complete), ("fewer contracts", "own", pair[:1], complete),
                    ("more contracts", "own", [*pair, "SOLUSDT"], complete), ("not sealed", "own", pair, None),
                    ("invalid", "own", pair, {"reasons": ["EGRESS_DENIED"]}))):
                image = "ghcr.io/x/y@sha256:" + str(number) * 64
                opened = paper.open_paper_run(conn, sha(source(name)), image, symbols, "2026-03-01", {}, f"paper-start:{number}")
                runs[label] = {"paper_id": opened["paper_id"], "image_ref": image}
                if seal is not None:
                    paper.seal_paper_run(conn, opened["paper_id"], {"seal.json": json.dumps(seal).encode()})
        with patch.object(reconcile, "_paper", return_value=profile):
            self.assertEqual(reconcile.matching(Path("unread"), sha(source("own")), pair), [runs["newer"], runs["older"]])


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.config = config(Path("/unused"))
        self.runs = [{"paper_id": 7, "image_ref": "paper@sha256:" + "7" * 64},
                     {"paper_id": 5, "image_ref": "paper@sha256:" + "5" * 64}]
        listed = patch.object(reconcile, "matching", side_effect=lambda *_: self.runs)
        self.listed = listed.start()
        self.addCleanup(listed.stop)
        self.codes = {LIVE_IMAGE: CODE, self.runs[0]["image_ref"]: CODE, self.runs[1]["image_ref"]: CODE}
        self.results = {7: {"paper_id": 7, "market_day": "2026-11-20", "retry": False, "reason": None},
                        5: {"paper_id": 5, "market_day": "2026-11-20", "retry": False, "reason": None}}
        self.compared = []

        def compare(_, paper_id):
            self.compared.append(paper_id)
            return self.results[paper_id]
        self.probed = []

        def replay_code(image_ref, _):
            self.probed.append(image_ref)
            return self.codes.get(image_ref)
        self.reconciliation = reconcile.Reconciliation(compare, replay_code)

    def answer(self, symbols=("BTCUSDT",)):
        return self.reconciliation.answer(self.config, (SOURCE, symbols))

    def test_the_newest_matching_run_that_reconciles_is_the_answer(self):
        self.assertEqual(self.answer(), {"state": "reconciled", "paper_id": 7, "reasons": [],
                                         "replay_code": CODE})  # what an execution-only first start holds
        self.assertEqual(self.listed.call_args.args, (self.config.paper_ledger, SOURCE, ["BTCUSDT"]))
        self.assertEqual(self.config.paper_ledger, Path("/unused/profiles/paper.json"), "beside the research reader")
        self.results[7] = {**self.results[7], "reason": "1 order group(s) differ for no known cause"}
        self.reconciliation._compared.clear()
        self.assertEqual(self.answer(), {"state": "reconciled", "paper_id": 5, "reasons": [], "replay_code": CODE})
        self.assertEqual(self.compared, [7, 7, 5])
        self.answer()
        self.assertEqual(self.compared, [7, 7, 5], "a run is compared once in the control's life")

    def test_an_image_is_probed_once_whatever_contracts_are_asked(self):
        for symbols in (("BTCUSDT",), ("ETHUSDT",), ("BTCUSDT", "ETHUSDT")):
            self.assertEqual(self.answer(symbols)["state"], "reconciled")
        self.assertEqual(sorted(self.probed), sorted([LIVE_IMAGE, *(row["image_ref"] for row in self.runs)]))

    def test_a_run_on_other_replay_code_or_none_at_all_is_no_reconciliation(self):
        self.codes[self.runs[0]["image_ref"]] = {**CODE, "audit_source_sha256": "4" * 64}
        self.codes.pop(self.runs[1]["image_ref"])  # an image that cannot be read now
        found = self.answer()
        self.assertEqual((found["state"], found["paper_id"]), ("unreconciled", None))
        self.assertIn("no sealed, complete Paper run", found["reasons"][0])
        self.assertEqual(self.compared, [])
        self.runs.clear()
        self.assertEqual(self.answer()["state"], "unreconciled")

    def test_lives_own_replay_code_that_cannot_be_read_is_failed_and_read_again(self):
        self.codes.pop(LIVE_IMAGE)
        found = self.answer()
        self.assertEqual((found["state"], found["paper_id"]), ("failed", None), "Live's image, not Paper, is at fault")
        self.assertIn("Live's runtime image", found["reasons"][0])
        self.assertEqual(self.compared, [])
        self.codes[LIVE_IMAGE] = CODE
        self.assertEqual(self.answer()["state"], "reconciled")

    def test_a_comparison_not_done_is_checking_and_is_compared_again_later(self):
        self.runs.pop()
        self.results[7] = {**self.results[7], "retry": True, "reason": reconcile.UNCOVERED}
        found = self.answer()
        self.assertEqual(found, {"state": "checking", "paper_id": None,
                                 "reasons": [f"Paper run 7: {reconcile.UNCOVERED}"]})
        self.answer()
        self.assertEqual(self.compared, [7], "not before RETRY_NS")
        self.results[7] = {**self.results[7], "retry": False, "reason": None}
        with patch.object(reconcile.time, "monotonic_ns", return_value=self.reconciliation._compared[7]["at"]
                          + reconcile.Reconciliation.RETRY_NS):
            self.assertEqual(self.answer()["state"], "reconciled")
        self.assertEqual(self.compared, [7, 7])

    def test_a_key_is_checking_until_the_background_check_answers_it(self):
        key = (SOURCE, ("BTCUSDT",))
        with patch.object(reconcile.threading, "Thread") as thread:
            self.assertEqual(self.reconciliation.request(self.config, key)["state"], "checking")
        thread.assert_called_once()
        self.reconciliation.check(self.config)
        self.assertEqual(self.reconciliation.view(key)["state"], "reconciled")
        self.listed.side_effect = OSError("the Paper database is down")
        self.reconciliation.check(self.config)
        found = self.reconciliation.view(key)
        self.assertEqual(found["state"], "failed", "a failure is said, never 'checking' for ever (#3912)")
        self.assertIn("could not be read now (OSError)", found["reasons"][0])

    def test_a_failed_comparison_is_failed_with_its_reason_and_compared_again_later(self):
        self.runs.pop()
        def compare(_, paper_id):
            self.compared.append(paper_id)
            raise reconcile.ComparisonFailed("LIVE_RECORD_UNAVAILABLE: the root cannot be read")
        self.reconciliation._compare = compare
        self.assertEqual(self.answer(), {"state": "failed", "paper_id": None, "reasons": [
            "Paper run 7: the comparison failed: LIVE_RECORD_UNAVAILABLE: the root cannot be read"]})
        self.answer()
        self.assertEqual(self.compared, [7], "not before RETRY_NS")
        self.reconciliation._compare = lambda _, paper_id: self.results[paper_id]
        with patch.object(reconcile.time, "monotonic_ns", return_value=self.reconciliation._compared[7]["at"]
                          + reconcile.Reconciliation.RETRY_NS):
            self.assertEqual(self.answer()["state"], "reconciled")

    def test_a_key_asked_while_a_check_runs_is_answered_without_another_request(self):
        """Gemini audit 2026-11-22: a check reads the asked keys once, so a key asked while it ran waited for the
        next request."""
        first, second = (SOURCE, ("BTCUSDT",)), (SOURCE, ("ETHUSDT",))
        comparing, release, started, make = threading.Event(), threading.Event(), [], threading.Thread
        compare = self.reconciliation._compare

        def blocking(config, paper_id):
            comparing.set()
            release.wait(10)
            return compare(config, paper_id)
        self.reconciliation._compare = blocking

        def thread(**kwargs):
            started.append(make(**kwargs))
            return started[-1]
        with patch.object(reconcile.threading, "Thread", side_effect=thread):
            self.reconciliation.request(self.config, first)
            self.assertTrue(comparing.wait(10))
            self.assertEqual(self.reconciliation.request(self.config, second)["state"], "checking")
        release.set()
        started[0].join(10)
        self.assertEqual((len(started), started[0].is_alive()), (1, False), "one check, which answered both")
        self.assertEqual([self.reconciliation.view(key)["state"] for key in (first, second)], ["reconciled"] * 2)

    def test_a_newly_asked_key_is_answered_before_keys_due_again(self):
        """#5000: every answered key is due again at each read; a key asked now must not wait behind them."""
        order = []
        asked = reconcile.Asked(lambda config, key: order.append(key) or {"state": key}, lambda found, age: True,
                                {"state": "waiting"})
        for key in ("old", "older-still"):
            asked.view(key)
        asked.check(self.config)
        order.clear()
        asked.view("new")
        asked.check(self.config)
        self.assertEqual(order, ["new", "older-still", "old"])


class CompareOneTests(unittest.TestCase):
    """live paper-compare, the comparison container's command: one run, its own working directory, removed after."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lp-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "live-root"
        self.root.mkdir(mode=0o700)
        (self.root / "account.lock").touch(mode=0o600)
        self.journal = [{"kind": "started"}]
        self.outcome = comparison()
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ))  # the command sets its own TMPDIR
        stack.enter_context(patch.object(tempfile, "tempdir", None))
        stack.enter_context(patch.object(reconcile, "_paper"))
        stack.enter_context(patch.object(reconcile.db, "connect"))
        stack.enter_context(patch("ledger.paper.paper_files"))
        stack.enter_context(patch("crosscheck.run_journal.JournalFile", side_effect=lambda _: self.journal))

    def compare(self, profile, market, at, paper_id, output):
        self.assertEqual((market, at), ({"name": "live", "holds": "market", "root": "/market"}, None), "the archive, never REST")
        self.assertTrue(str(output).startswith(str(self.root / reconcile.TMP)))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        output.mkdir(parents=True)
        (output / "comparison.json").write_text(json.dumps({**self.outcome, "market_day": "2026-11-20"}))
        return {"path": str(output / "comparison.json")}

    def run_one(self) -> dict:
        found = reconcile.compare_one(self.root, Path("/profiles/paper.json"), Path("/market"), 7,
                                      compare=self.compare)
        self.assertEqual(list((self.root / reconcile.TMP).iterdir()), [], "its working directory is removed")
        return found

    def test_one_run_is_compared_on_the_archive(self):
        self.assertEqual(self.run_one(), {"paper_id": 7, "market_day": "2026-11-20", "retry": False, "reason": None})
        self.outcome = comparison(summary={"look_ahead_suspects": 2})
        self.assertEqual(self.run_one()["reason"], "2 look-ahead suspect(s)")
        self.outcome = refuse("COMPARE_UNCOVERED", "the market lacks the run's minutes")
        self.assertEqual(self.run_one(), {"paper_id": 7, "market_day": None, "retry": True,
                                          "reason": reconcile.UNCOVERED})
        self.outcome = refuse("PAPER_COMPARE_EMPTY", "the run stopped before its first bar closed")
        self.assertEqual(self.run_one(), {"paper_id": 7, "market_day": None, "retry": False, "reason":
                                          "PAPER_COMPARE_EMPTY: the run stopped before its first bar closed"},
                         "no later comparison of a sealed run finds an interval")
        self.journal = [{"kind": "started", "recovery_declared": False}, {"kind": "resumed", "wall_ns": 1}]
        self.assertEqual(self.run_one(), {"paper_id": 7, "market_day": None, "retry": False,
                                          "reason": "the run was held after an interruption"})

    def test_a_stop_never_waits_behind_a_comparison(self):
        """#3915: the comparison held account.lock shared for up to 6 h, so runs.stop's exclusive hold waited."""
        compare, held = self.compare, []

        def comparing(*args):
            with reconcile.state.lock(self.root / "account.lock", blocking=False) as free:
                held.append(free)
            return compare(*args)
        self.compare = comparing
        self.run_one()
        self.assertEqual(held, [True])


class LaunchTests(unittest.TestCase):
    """The control reads the comparison container's exit and output: a refusal, a crash or a timeout is a failed
    comparison with its reason, never a JSONDecodeError (#3912)."""

    def launch(self, returncode: int = 0, stdout: str = "", stderr: str = "", *, ran=None) -> dict:
        inspected = unittest.mock.Mock(stdout=json.dumps([{}]))
        ran = ran or unittest.mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)
        with patch.object(reconcile.daily, "CONTAINER_MARK", Path(__file__)), \
                patch.dict(os.environ, {"HOSTNAME": "control"}), \
                patch.object(reconcile.daily, "launch_argv", return_value=["docker", "run", "--name", "child"]), \
                patch.object(reconcile.daily.subprocess, "run", side_effect=[inspected, ran, None]):
            return reconcile.launch(config(Path("/unused")), 7)

    def failure(self, *args, **kwargs) -> str:
        with self.assertRaises(reconcile.ComparisonFailed) as caught:
            self.launch(*args, **kwargs)
        return str(caught.exception)

    def test_the_childs_refusal_exit_or_timeout_is_the_reason(self):
        result = {"paper_id": 7, "market_day": "2026-11-20", "retry": False, "reason": None}
        self.assertEqual(self.launch(0, json.dumps(result, indent=2)), result)
        refusal = json.dumps({"code": "LIVE_RECORD_UNAVAILABLE", "message": "the root cannot be read"}, indent=2)
        self.assertEqual(self.failure(1, "", "a warning\n" + refusal + "\n"),
                         "LIVE_RECORD_UNAVAILABLE: the root cannot be read")
        self.assertEqual(self.failure(137, "", "Traceback (most recent call last):\n  MemoryError\n"),
                         "the container exited with status 137")
        self.assertEqual(self.failure(0, "not json"), "the comparison container returned no result for its run")
        timeout = subprocess.TimeoutExpired("docker", reconcile.daily.CONTAINER_SECONDS)
        self.assertEqual(self.failure(ran=timeout), "the comparison container ran longer than 6 hours")


class RequireTests(unittest.TestCase):
    """Preparation runs in `live web-command`, outside the serving control, and asks it over the socket."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lr-", dir="/tmp")  # a socket path must stay short
        self.addCleanup(temporary.cleanup)
        self.config = config(Path(temporary.name).resolve())

    def serve(self, reconciliation):
        serve_control(self, self.config, Path("/unused"), serve.Background(reconciliation=reconciliation))

    def refusal(self, source_sha256=SOURCE) -> str:
        caught = refused(reconcile.require, self.config, "example@2", source_sha256, ["ETHUSDT", "BTCUSDT"],
                         error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_PAPER_UNRECONCILED")
        return caught.message

    def test_a_start_is_refused_until_the_serving_control_holds_a_reconciled_run(self):
        self.assertIn("has not finished comparing", self.refusal(), "no control answers")
        self.serve(None)
        self.assertIn("has not finished comparing", self.refusal(), "a control that does not compare Paper runs")

    def test_the_serving_controls_answer_decides(self):
        reconciliation = reconcile.Reconciliation(compare=None, replay_code=None)
        self.serve(reconciliation)
        answer = {"state": "unreconciled", "paper_id": None, "reasons": ["Paper run 3: 1 look-ahead suspect(s)"]}
        with patch.object(control, "_head", return_value={"source_sha256": SOURCE}), \
                patch.object(reconciliation, "request", side_effect=lambda *_: answer) as asked:
            self.assertEqual(self.refusal(), "Paper run 3: 1 look-ahead suspect(s)")
            self.assertEqual(asked.call_args.args[1], (SOURCE, ("ETHUSDT", "BTCUSDT")))
            self.assertIn("source changed", self.refusal("6" * 64))
            answer = {"state": "reconciled", "paper_id": 3, "reasons": []}
            self.assertIsNone(reconcile.require(self.config, "example@2", SOURCE, ["ETHUSDT", "BTCUSDT"]))


if __name__ == "__main__":
    unittest.main()
