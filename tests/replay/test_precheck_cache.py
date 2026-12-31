"""Real CLI consumers over disposable Dolt and the stand-in native runtime, never the active ledger."""

from __future__ import annotations

import contextlib
import dataclasses
from datetime import datetime
import io
import json
import shutil
import unittest
from unittest import mock

from ledger import db, execution, native_reports, problems, sealed_runs
from shared.errors import Refusal
from registration import precheck
from replay import entry, reproduce
from report import runs, single, status
from tests.ledger.dolt import BINARY, DAY, IDENTITY, JAN, MARKET_DAY, SKIP
from tests.registration.world import DEC31, FEB, RUNNER_WINDOW
from tests.replay.world import DEFAULT_FINGERPRINT, ReplayWorld
from tests.helpers import refused


ARGV = ["--start", "2026-01-05T00:00:00Z", "--trade-start", "2026-01-06T00:00:00Z",
        "--end", "2026-01-08T00:00:00Z", "--symbols", "AAAUSDT"]


@unittest.skipUnless(BINARY, SKIP)
class PrecheckCacheTests(unittest.TestCase):
    def setUp(self):
        self.world = ReplayWorld("pre-cache")
        self.addCleanup(self.world.close)

    def checked(self, name="original", candidate="rsi@1", trade_start=6, end=8, selection=("--symbols", "AAAUSDT")):
        world = self.world
        with contextlib.redirect_stderr(io.StringIO()):
            return entry.precheck(world.profile, world.market, MARKET_DAY, candidate, IDENTITY["image_ref"],
                                  [*ARGV[:3], f"2026-01-{trade_start:02}T00:00:00Z", ARGV[4], f"2026-01-{end:02}T00:00:00Z",
                                   *selection], world.output(name))

    def report(self, trial_id, directory=None, regenerated=None, reproduction_trial=None):
        return single.report(self.world.profile, trial_id, str(directory) if directory else None, None, True,
                             str(regenerated) if regenerated else None, reproduction_trial, True, True)

    def review(self, trial_id, verdict="passed"):
        body = self.world.review_body(trial_id, verdict)
        if verdict == "failed":
            body["causal"] = {"status": "failed", "note": "original causal review failed"}
        return precheck.record_review(self.world.profile, body, "fresh-reader")

    def body(self, review):
        return self.world.body(["rsi@1"], {"rsi@1": review["review_id"]}, comparison=None)

    def test_clean_native_tables_are_cache_but_original_technical_facts_remain(self):
        original = self.checked()
        trial_id = original["trial_id"]
        capture = execution.read_capture(self.world.conn, trial_id)
        for name in native_reports.REPORT_FILES.values():
            path = "reports/" + name
            self.assertEqual(capture["statuses"][path], "hashed")
            self.assertNotIn(path, capture["files"])
        self.assertIn(problems.FINGERPRINT_RESULT, capture["files"])
        before = self.world.seq()
        facts = self.report(trial_id)
        detail = self.report(trial_id, self.world.output("original"))
        self.assertFalse(facts["economic_evidence_available"])
        self.assertEqual(facts["summary"]["source_sha256"], original["source_sha256"])
        self.assertEqual((detail["reports_verified"], len(detail["reports"]["orders"])), (True, 2))
        self.assertIn("positions", detail["reports"])
        self.assertEqual(self.world.seq(), before, "verified cache reads write nothing")
        self.assertEqual(refused(sealed_runs.load_run, self.world.conn,
                                 trial_id).code, "UNKNOWN_RUN", "a precheck has no economic result")

    def test_the_reviewer_directory_holds_the_technical_cache_and_no_economics(self):
        child = self.world.publish("reviewed")
        trial_id = self.checked(candidate=child["candidate"])["trial_id"]
        written = single.report(self.world.profile, trial_id, str(self.world.output("original")), None, False, None,
                                None, False, False, str(self.world.output("review")))
        directory = self.world.output("review")
        self.assertEqual({path.name for path in directory.iterdir()}, {
            "brief.md", "strategy.py", "parent.py", "source.diff", "report.json", "input-coverage.json"})
        # #4061: the answer is the message to send; given a directory and file names, authors wrote their own
        self.assertEqual(set(written), {"source", "trial_id", "candidate", "send_to_reviewer", "ledger_commit"})
        self.assertIn(str(directory / "brief.md"), written["send_to_reviewer"])
        self.assertEqual((directory / "strategy.py").read_bytes(), child["source"])
        self.assertIn("+G3 fixture duty: adopted | reviewed", (directory / "source.diff").read_text())
        held = db.profile(self.world.profile)
        self.assertNotEqual(held.kind, "active")
        self.assertRegex((directory / "brief.md").read_text(), rf"--trial-id {trial_id} --brief-code \w+ --ledger {held.name}`",
                         "the review is recorded in the ledger the precheck is in")
        with mock.patch.object(db, "profiles", return_value={}):  # `ledger temp`'s: a profile file beside its service
            single.report(self.world.profile, trial_id, str(self.world.output("original")), None, False, None, None,
                          False, False, str(self.world.output("review-file")))
        self.assertIn(f"--ledger {held.service_root.parent / (held.name + '.json')}`",
                      (self.world.output("review-file") / "brief.md").read_text())
        with mock.patch.object(db, "profile", return_value=dataclasses.replace(held, kind=None)):  # the services'
            single.report(self.world.profile, trial_id, str(self.world.output("original")), None, False, None, None,
                          False, False, str(self.world.output("review-own")))
        self.assertRegex((self.world.output("review-own") / "brief.md").read_text(), rf"--trial-id {trial_id} --brief-code \w+` \(its")
        technical = json.loads((directory / "report.json").read_text())
        self.assertEqual(len(technical["orders"]), 2)
        handed = "".join(path.read_text() for path in directory.iterdir())
        for economic in ("realized_pnl", "native_economics", "commission", "final_equity", "returns"):
            self.assertNotIn(economic, handed)
        self.assertEqual(refused(single.report, self.world.profile, trial_id, None, None, False, None, None, False,
                                 False, str(self.world.output("again"))).code, "USAGE_ERROR")
        self.assertEqual(refused(single.report, self.world.profile, trial_id, str(self.world.output("original")), None,
                                 False, None, None, False, False, str(directory)).code, "PATH_EXISTS")

    def test_the_reviewer_is_told_when_the_precheck_traded_as_its_parent_s(self):
        """#6823: a change of selection or sizing that no order shows passed its review unsaid."""
        child = self.world.publish("unseen")
        def brief(name, **window):
            trial_id = self.checked(name, candidate=child["candidate"], **window)["trial_id"]
            single.report(self.world.profile, trial_id, str(self.world.output(name)), None,
                          review=str(self.world.output(name + "-review")))
            return (self.world.output(name + "-review") / "brief.md").read_text()

        self.assertNotIn("the parent's precheck of", brief("alone"))
        parent = self.checked("parent")["trial_id"]
        self.assertIn(f"Its orders and fills are those of trial {parent}, the parent's precheck of the same window", brief("same"))
        self.assertNotIn("the parent's precheck of", brief("later", trade_start=10, end=12))
        for table in ("fills", "orders"):  # an order that did not fill can be the change (#6851)
            self.world.fingerprint = {**DEFAULT_FINGERPRINT, table: {"rows": 2, "sha256": "1" * 64}}
            self.assertNotIn("the parent's precheck of", brief(f"other-{table}"))
        self.world.fingerprint = {**DEFAULT_FINGERPRINT, "fills": {"rows": 0, "sha256": "0" * 64}}
        self.checked("parent-idle")
        self.assertNotIn("the parent's precheck of", brief("idle"), "no fill at all says nothing of the change")

    def second_review(self, trial_id, directory, first, output):
        return single.report(self.world.profile, trial_id, str(self.world.output(directory)), None,
                             review=str(self.world.output(output)), first_precheck=str(self.world.output(first)))

    def test_a_passed_precheck_s_answer_hands_over_the_review(self):
        """#4061: an author that had to ask for the review directory wrote its own brief once its context was compacted."""
        def handed(trial_id, name):
            return runs.handed_to_review(self.world.profile, trial_id, self.world.output(name).resolve())

        first = self.checked("first")["trial_id"]
        brief = self.world.output("first").resolve() / "review" / "brief.md"
        self.assertEqual(handed(first, "first")["send_to_reviewer"], f"Read {brief} and do the source review it describes.")
        source = precheck.trial_identity(self.world.conn, first)["source_sha256"]
        self.assertIn(f"--brief-code {precheck.brief_code(first, source)} ", brief.read_text())
        again = handed(first, "first")  # its path is taken: the precheck stands, the call for another is given
        self.assertIsNone(again["send_to_reviewer"])
        self.assertIn(f"--trial-id {first} --directory {self.world.output('first').resolve()} --review NEW`", again["next_actions"][0])
        second = self.checked("second", trade_start=10, end=12)["trial_id"]
        told = handed(second, "second")  # its review reads the first one's cache too, whose path the ledger does not hold
        self.assertIsNone(told["send_to_reviewer"])
        self.assertIn(f"--first-precheck OUTPUT`, OUTPUT the output directory of the source's first precheck (trial {first})",
                      told["next_actions"][0])
        self.assertFalse((self.world.output("second") / "review").exists())

    def test_a_second_precheck_s_reviewer_gets_the_first_one_s_technical_facts_too(self):
        first = self.checked("first")["trial_id"]
        failed = self.world.review_body(first, "failed", activity={"status": "unresolved", "note": "the exit never ran"})
        precheck.record_review(self.world.profile, failed, "first-reader")
        self.world.fingerprint = {"fills": {"rows": 0, "sha256": "0" * 64}, "positions": {"rows": 0, "sha256": "0" * 64}}
        idle = self.checked("idle", trade_start=7, end=9)["trial_id"]  # it sealed no result, so it is not the first
        self.world.fingerprint = DEFAULT_FINGERPRINT
        second = self.checked("second", trade_start=10, end=12, selection=("--symbols", "AAAUSDT", "BBBUSDT"))["trial_id"]
        written = self.second_review(second, "second", "first", "both")
        directory = self.world.output("both")
        self.assertEqual({path.name for path in directory.iterdir()}, {
            "brief.md", "strategy.py", "report.json", "input-coverage.json", "first-report.json",
            "first-input-coverage.json"})
        reports = [json.loads((directory / name).read_text()) for name in ("first-report.json", "report.json")]
        self.assertEqual([report["trial_id"] for report in reports], [first, second])
        self.assertLess(reports[0]["orders"][0]["ts_last"], reports[1]["orders"][0]["ts_last"])
        self.assertEqual(json.loads((directory / "first-input-coverage.json").read_text()),
                         json.loads(execution.read_capture(self.world.conn, first)["input_coverage_bytes"]))
        brief = (directory / "brief.md").read_text()
        self.assertIn(f"trial {first}, the source's first precheck", brief)
        handed = "".join(path.read_text() for path in directory.iterdir())
        for unread in ("realized_pnl", "native_economics", "commission", "final_equity", "the exit never ran", "unresolved"):
            self.assertNotIn(unread, handed)
        self.assertEqual(written["trial_id"], second)
        for name in ("idle", "second"):  # another trial's directory is not the first precheck's
            self.assertEqual(refused(self.second_review, second, "second", name, "other").code, "REPRODUCTION_MISMATCH")
        for trial_id, name in ((first, "first"), (idle, "idle")):  # no earlier one; no result of its own
            self.assertEqual(refused(self.second_review, trial_id, name, "first", "other").code, "USAGE_ERROR")
        self.assertEqual(refused(single.report, self.world.profile, second, str(self.world.output("second")),
                                 first_precheck=str(self.world.output("first"))).code, "USAGE_ERROR")
        third = self.checked("third", trade_start=13, end=15)["trial_id"]
        caught = refused(self.second_review, third, "third", "first", "other")
        self.assertEqual(caught.code, "USAGE_ERROR")
        self.assertIn(f"{first}, {second}", caught.message)
        self.assertFalse(self.world.output("other").exists())

    def test_two_pool_prechecks_whose_members_differ_count_together_when_the_registration_trades_all(self):
        leaves = JAN + 8 * DAY
        members = {"AAAUSDT": [[DEC31, FEB]], "BBBUSDT": [[DEC31, leaves]], "CCCUSDT": [[leaves, FEB]]}
        path = {"universe_rule": "usdt-perp-listed30d-v1", "membership": members}
        with mock.patch.object(self.world.market, "membership_path", lambda *_: path):
            first = self.checked("first", selection=("--universe", "pool"))["trial_id"]
            precheck.record_review(self.world.profile, self.world.review_body(first, "failed", activity={
                "status": "unresolved", "note": "the exit never ran"}), "first-reader")
            second = self.checked("second", trade_start=10, end=12, selection=("--universe", "pool"))["trial_id"]
            self.assertEqual([precheck.trial_identity(self.world.conn, trial_id)["symbols"] for trial_id in (first, second)],
                             [["AAAUSDT", "BBBUSDT"], ["AAAUSDT", "CCCUSDT"]])
            self.second_review(second, "second", "first", "both")
            self.assertTrue((self.world.output("both") / "first-report.json").exists())
            body = self.body(self.review(second))
            for selection, code in ((("--symbols", "AAAUSDT", "CCCUSDT"), "SOURCE_ALREADY_EXPOSED"),
                                    (("--symbols", "BBBUSDT"), "SOURCE_PRECHECK_REQUIRED")):
                self.assertEqual(refused(self.world.register, body, runner_argv=[*RUNNER_WINDOW, *selection]).code, code)
            self.world.register(body)

    def test_a_first_precheck_unlike_the_second_or_not_completed_is_refused(self):
        # what a trial row of the first one holds that the second one's does not; the last one changes the precheck itself
        cases = {"configuration": {"comparable_config_sha256": "e" * 64}, "image": {"image_digest": "sha256:" + "e" * 64},
                 "contract": {"symbols": ["BBBUSDT"]}, "window": {"trade_start": datetime(2025, 12, 1)}, "unclean": {}}
        trial = precheck.trial_identity
        for case, differs in cases.items():
            with self.subTest(case=case):
                world = self.world = ReplayWorld("pre-first")
                self.addCleanup(world.close)
                world.scenario = {"audit_exit": 1, "audit_passed": False} if case == "unclean" else {}
                first = self.checked("first")["trial_id"]
                world.scenario = {}
                second = self.checked("second", trade_start=10, end=12)["trial_id"]
                with mock.patch.object(precheck, "trial_identity", lambda conn, trial_id: {
                        **trial(conn, trial_id), **(differs if trial_id == first else {})}):
                    caught = refused(self.second_review, second, "second", "first", "both")
                self.assertEqual(caught.code, "USAGE_ERROR")
                self.assertIn(f"with a result: {first})", caught.message)

    def test_original_cache_rejects_modified_missing_extra_and_linked_reports(self):
        original = self.checked()
        directory = self.world.output("original")
        for mode in ("changed", "missing", "extra", "link"):
            clone = self.world.output(mode)
            shutil.copytree(directory, clone)
            target = clone / "reports" / "orders.csv"
            if mode == "changed":
                target.write_bytes(target.read_bytes() + b"changed\n")
            elif mode == "missing":
                target.unlink()
            elif mode == "extra":
                (clone / "reports" / "unexpected.csv").write_text("extra\n")
            else:
                target.unlink()
                target.symlink_to(directory / "reports" / "orders.csv")
            with self.subTest(mode=mode):
                caught = refused(self.report, original["trial_id"], clone)
            self.assertEqual(caught.code, "REPRODUCTION_MISMATCH")

    def test_lost_cache_is_rebuilt_reviewed_and_registered_without_new_exposure(self):
        world = self.world
        original = self.checked()
        trial_id = original["trial_id"]
        shutil.rmtree(world.output("original"))
        rebuilt = reproduce.reproduce(trial_id, world.output("rebuilt"), ledger=world.profile, market=world.market)
        self.assertEqual(rebuilt["trial_id"], trial_id)
        self.assertNotEqual(rebuilt["reproduction_trial_id"], trial_id)
        detail = self.report(trial_id, regenerated=world.output("rebuilt"),
                             reproduction_trial=rebuilt["reproduction_trial_id"])
        self.assertTrue(detail["reports_verified"])
        written = runs.review_directory(world.profile, trial_id, world.output("rebuilt"), world.output("again"),
                                        reproduction=rebuilt["reproduction_trial_id"])
        self.assertIn("again", written["send_to_reviewer"])
        self.assertEqual(world.conn.rows("SELECT COUNT(*) FROM run"), [(0,)])
        self.assertEqual(world.conn.rows("SELECT COUNT(*) FROM source_review"), [(0,)],
                         "cache regeneration does not manufacture a source review")
        review = self.review(trial_id)
        world.register(self.body(review))
        counts = status.research_status(world.profile)
        self.assertIn(rebuilt["reproduction_trial_id"], counts["excluded_trials"]["reproductions"])
        self.assertEqual(counts["trials"], 1)
        # Admission and source review still work without the regenerated directory.
        shutil.rmtree(world.output("rebuilt"))
        self.assertIsNone(self.report(trial_id)["reports"])
        identity = {"image_ref": original["image_ref"], "market_day": MARKET_DAY, "lifecycle_bundle": None,
                    "comparable_config_sha256": original["comparable_config_sha256"]}
        self.assertEqual(precheck.require_precheck(world.conn, review["review_id"], original["source_sha256"], identity),
                         trial_id)

    def test_missing_fingerprint_preserves_reports_without_tightening_precheck_admission(self):
        world = self.world
        world.fingerprint = None
        original = self.checked()
        self.assertEqual(original["status"], "passed")
        capture = execution.read_capture(world.conn, original["trial_id"])
        orders = world.output("original") / "reports" / "orders.csv"
        self.assertEqual(capture["files"]["reports/orders.csv"], orders.read_bytes())
        caught = refused(reproduce.reproduce, original["trial_id"], world.output("unprinted"), ledger=world.profile,
                         market=world.market)
        self.assertEqual((caught.code, caught.write_status), ("TRIAL_NOT_FINGERPRINTED", "not_written"))
        review = self.review(original["trial_id"])
        world.register(self.body(review))

    def test_failed_or_unequal_regeneration_does_not_gain_an_exposure_exemption(self):
        world = self.world
        original = self.checked()
        review = self.review(original["trial_id"])
        world.fingerprint = {"fills": {"rows": 99, "sha256": "f" * 64}}
        caught = refused(reproduce.reproduce, original["trial_id"], world.output("changed"), ledger=world.profile,
                         market=world.market)
        self.assertEqual((caught.code, caught.write_status), ("REPRODUCTION_MISMATCH", "written"))
        self.assertEqual(refused(world.register, self.body(review)).code, "SOURCE_ALREADY_EXPOSED")
        self.assertEqual(status.research_status(world.profile)["excluded_trials"]["reproductions"], [])

    def test_later_success_never_replaces_failed_original_or_failed_review(self):
        world = self.world
        world.scenario = {"audit_exit": 1, "audit_passed": False}
        original = self.checked()
        captured = execution.read_capture(world.conn, original["trial_id"])
        self.assertIn("reports/orders.csv", captured["files"])
        failed = self.review(original["trial_id"], "failed")
        world.scenario = {}
        with self.assertRaises(Refusal):
            reproduce.reproduce(original["trial_id"], world.output("later"), ledger=world.profile, market=world.market)
        self.assertEqual(execution.read_capture(world.conn, original["trial_id"])["stages"]["audit"]["exit_code"], 1)
        self.assertEqual(refused(self.review, original["trial_id"]).code, "REVIEW_INVALID")
        self.assertEqual(refused(world.register, self.body(failed)).code, "SOURCE_PRECHECK_FAILED")

    def test_failed_review_of_a_clean_precheck_is_not_erased_by_regeneration(self):
        world = self.world
        original = self.checked()
        self.review(original["trial_id"], "failed")
        passed = self.review(original["trial_id"])
        reproduce.reproduce(original["trial_id"], world.output("again"), ledger=world.profile, market=world.market)
        self.assertEqual(refused(world.register, self.body(passed)).code, "SOURCE_PRECHECK_FAILED")
        self.assertEqual(self.report(original["trial_id"])["stages"]["native"]["exit_code"], 0)
