"""Execution captures, independent source reviews, precheck admission, the precheck exposure
exemption and the prechecked start of a research line, on a throwaway ledger."""

from __future__ import annotations

import hashlib
import json
import unittest
from unittest.mock import patch

from ledger import db, evidence, execution, lines, problems, strategies, trials
from registration import precheck
from tests.ledger.dolt import (BINARY, IDENTITY, MARKET_DAY, RUNTIME, SKIP, coverage, market,
                               product_bundle, sha)
from tests.registration.world import World, capture, config
from tests.helpers import refused

OTHER_RUNTIME = {**RUNTIME, "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "c" * 64,
                 "image_digest": "sha256:" + "c" * 64}
LIFECYCLE = "lifecycle-" + MARKET_DAY


def forge_capture(conn, trial_id: int, listed: list[tuple], stored: dict[str, bytes]) -> None:
    """A completed capture whose trial_file rows are `listed` (path, status, sha256, length) and whose
    capture bundle holds `stored`, as no product write would pair them."""
    def insert(c, op):
        c.rows("INSERT INTO trial_capture (trial_id, native_state, native_exit_code, audit_state, audit_exit_code, "
               "outcome_kind) VALUES (%s, 'exited', 0, 'exited', 0, 'completed')", (trial_id,))
        c.many("INSERT INTO trial_file (trial_id, path, status, sha256, length) VALUES (%s, %s, %s, %s, %s)",
               [(trial_id, *row) for row in listed])
        if stored:
            evidence.write_files(c, f"trial-{trial_id}-capture", stored, kind="capture", trial_id=trial_id)
        return {"trial_id": trial_id}
    db.write(conn, "forged_capture", {"trial_id": trial_id}, "trial_capture", insert, key=("trial_id", trial_id))


@unittest.skipUnless(BINARY, SKIP)
class PrecheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World("precheck")
        cls.addClassCleanup(cls.world.close)
        cls.candidate = cls.world.publish("prechecked")
        cls.data = cls.candidate["source"]
        product_bundle(cls.world.conn, LIFECYCLE, {"lifecycle.json": b"{}"}, kind="lifecycle")

    def setUp(self):
        self.conn = self.world.conn

    def sealed(self, data=None, runtime=None, identity=None, **options) -> int:
        data = data or self.data
        trial_id = self.world.open_precheck(data, identity, runtime=runtime)
        capture(self.conn, trial_id, data, **options)
        return trial_id

    def review(self, trial_id: int, verdict="passed", **items) -> int:
        return precheck.record_review(self.world.profile, self.world.review_body(trial_id, verdict, **items),
                                      "reviewer-b")["review_id"]

    def identity(self, effective_config: dict | None = None, **overrides) -> dict:
        """The execution identity a registration over both symbols and January fixes."""
        return {"image_ref": IDENTITY["image_ref"], "market_day": MARKET_DAY, "universe_rule": "usdt-perp-listed30d-v1",
                "lifecycle_bundle": None,
                "comparable_config_sha256": trials.comparable_config_sha256(effective_config or config()),
                "symbols": ["AAAUSDT", "BBBUSDT"], **overrides}

    # Captures

    def test_a_capture_is_read_with_every_identity_and_file_checked(self):
        trial_id = self.sealed(runtime_errors=b'{"callback": "on_bar"}\n')
        read = execution.read_capture(self.conn, trial_id)
        self.assertEqual((read["status"], read["purpose"], read["stages"]["native"]["exit_code"]),
                         ("captured", "precheck", 0))
        self.assertEqual(read["listed"]["source/strategy.py"]["sha256"], hashlib.sha256(self.data).hexdigest())
        self.assertEqual(read["statuses"]["native.stderr.txt"], "captured_empty")
        self.assertEqual(read["runtime_failures"], [{"callback": "on_bar"}])
        self.assertEqual(read["input_coverage"]["effective_config"]["symbols"], ["AAAUSDT"])
        unsealed = self.world.open_precheck(self.data)
        self.assertEqual(execution.read_capture(self.conn, unsealed)["status"], "missing")
        self.assertEqual(refused(execution.read_capture, self.conn, 999_999).code, "TRIAL_NOT_FOUND")

    def test_a_capture_that_disagrees_with_its_trial_or_listing_is_refused(self):
        def forged(listed, stored) -> str:
            trial_id = self.world.open_precheck(self.data)
            forge_capture(self.conn, trial_id, listed, stored)
            return refused(execution.read_capture, self.conn, trial_id).code

        ran = ("native.stdout.txt", "captured", None, None)
        self.assertEqual(forged([ran], {"native.stdout.txt": b"ran", "extra.txt": b"x"}), "LEDGER_CORRUPT")
        self.assertEqual(forged([ran, ("lost.txt", "captured", None, None)], {"native.stdout.txt": b"ran"}),
                         "LEDGER_CORRUPT")
        self.assertEqual(forged([ran, ("source/strategy.py", "captured", None, None)],
                                {"native.stdout.txt": b"ran", "source/strategy.py": self.data}), "EXECUTION_IDENTITY",
                         "the source is hashed, never stored")
        self.assertEqual(forged([ran, ("source/strategy.py", "hashed", sha(b"other"), 5)], {"native.stdout.txt": b"ran"}),
                         "EXECUTION_IDENTITY")

    # Reviews

    def test_a_review_is_bound_to_the_precheck_and_appended_once(self):
        trial_id = self.sealed()
        recorded = precheck.record_review(self.world.profile, self.world.review_body(trial_id), "reviewer-b")
        self.assertEqual((recorded["trial_id"], recorded["source_sha256"], recorded["image_digest"], recorded["replayed"]),
                         (trial_id, sha(self.data), IDENTITY["image_digest"], False))
        again = precheck.record_review(self.world.profile, self.world.review_body(trial_id), "reviewer-b")
        self.assertEqual((again["review_id"], again["replayed"], again["ledger_commit"]),
                         (recorded["review_id"], True, recorded["ledger_commit"]))
        stored = self.world.service.sql(self.world.profile, "SELECT trial_id, source_sha256, verdict, reviewer FROM "
                                        "source_review WHERE review_id = %s", (recorded["review_id"],))
        self.assertEqual(stored, [(trial_id, sha(self.data), "passed", "reviewer-b")])

    def test_malformed_reviews_and_reviews_without_a_precheck_capture_are_refused(self):
        trial_id = self.sealed()
        body = self.world.review_body(trial_id)
        malformed = [{**body, "extra": 1}, {k: v for k, v in body.items() if k != "api"}, {**body, "trial_id": "1"},
                     {**body, "trial_id": True}, {**body, "verdict": "maybe"},
                     {**body, "api": {"status": "fine", "note": "n"}}, {**body, "api": {"status": "passed", "note": " "}},
                     {**body, "activity": {"status": "no_opportunity", "note": "no signal in three days"}},
                     {**body, "api": {"status": "passed", "note": "n", "score": 1}},
                     {**body, "causal": {"status": "unresolved", "note": "lookahead unclear"}},
                     {**body, "verdict": "failed"}, "not a body"]
        seq = self.world.seq()
        for value in malformed:
            with self.subTest(value=value):
                self.assertEqual(refused(precheck.record_review, self.world.profile, value, "b").code, "REVIEW_INVALID")
        self.assertEqual(self.world.seq(), seq)
        self.assertEqual(refused(precheck.record_review, self.world.profile,
                                 self.world.review_body(999_999), "b").code, "TRIAL_NOT_FOUND")
        unsealed = self.world.open_precheck(self.data)
        explored = trials.open_trial(self.conn, "explore", sha(self.data), RUNTIME,
                                     coverage(effective_config=config(), symbols=["AAAUSDT"]),
                                     {"start": 0, "trade_start": 60 * 10**9, "end": 120 * 10**9},
                                     self.world.start(self.data))["trial_id"]
        capture(self.conn, explored, self.data, purpose="explore")
        seq = self.world.seq()
        for target in (unsealed, explored):
            with self.subTest(target=target):
                self.assertEqual(refused(precheck.record_review, self.world.profile,
                                         self.world.review_body(target), "b").code, "PRECHECK_CAPTURE_MISSING")
        self.assertEqual(self.world.seq(), seq)

    def test_a_review_naming_its_candidate_and_image_must_name_those_of_the_precheck(self):
        trial_id, other = self.sealed(), self.world.publish("another")
        body, seq = self.world.review_body(trial_id), self.world.seq()
        for candidate, digest, target in ((other["candidate"], IDENTITY["image_digest"], trial_id),
                                          (self.candidate["candidate"], OTHER_RUNTIME["image_digest"], trial_id),
                                          (self.candidate["candidate"], IDENTITY["image_digest"], 999_999)):
            with self.subTest(candidate=candidate, digest=digest, target=target):
                self.assertEqual(refused(precheck.record_review, self.world.profile, {**body, "trial_id": target}, "b",
                                         candidate=candidate, image_digest=digest).code, "PRECHECK_NOT_FOUND")
        named = {"candidate": self.candidate["candidate"], "image_digest": IDENTITY["image_digest"]}
        source = sha(self.data)
        for brief in (None, "", precheck.brief_code(trial_id + 1, source)):  # none read, or another precheck's (#4061)
            self.assertEqual(refused(precheck.record_review, self.world.profile, body, "b", **named, brief=brief).code,
                             "REVIEW_BRIEF_UNREAD")
        self.assertEqual(self.world.seq(), seq)
        recorded = precheck.record_review(self.world.profile, body, "b", **named, brief=precheck.brief_code(trial_id, source))
        self.assertEqual(recorded["trial_id"], trial_id)
        broken = self.world.publish("broken")
        crashed = self.sealed(broken["source"], native_exit=1)  # it may have left nothing to write a brief from
        failed = precheck.record_review(self.world.profile, self.world.review_body(
            crashed, "failed", activity={"status": "failed", "note": "the replay crashed"}), "b", **{**named, "candidate": broken["candidate"]})
        self.assertEqual(failed["trial_id"], crashed)

    # Admission

    def test_a_review_of_another_source_runtime_or_input_is_required_again(self):
        review = self.review(self.sealed())
        other = self.world.publish("other source")
        cases = [(999_999, sha(self.data), self.identity()), (str(review), sha(self.data), self.identity()),
                 (review, sha(other["source"]), self.identity()),
                 (review, sha(self.data), self.identity(image_ref=OTHER_RUNTIME["image_ref"])),
                 (review, sha(self.data), self.identity(market_day="2026-03-02"))]
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(refused(precheck.require_precheck, self.conn, *case).code, "SOURCE_PRECHECK_REQUIRED")
        self.assertIn("not the precheck's trial_id", refused(precheck.require_precheck, self.conn, 999_999,
                                                             sha(self.data), self.identity()).expected)

    def test_review_records_are_the_product_reviews_of_a_source(self):
        trial_id = self.sealed()
        recorded = precheck.record_review(self.world.profile, self.world.review_body(trial_id), "reviewer-q")
        found = {item["review_id"]: item for item in precheck.review_records(self.conn, sha(self.data))}
        record = found[recorded["review_id"]]
        self.assertEqual((record["trial_id"], record["verdict"], record["reviewer"], record["image_digest"],
                          record["api"]["status"]), (trial_id, "passed", "reviewer-q", IDENTITY["image_digest"], "passed"))
        self.assertTrue(all(item["source_sha256"] == sha(self.data) for item in found.values()))
        self.assertNotIn(recorded["review_id"], {item["review_id"] for item in precheck.review_records(
            self.conn, sha(self.world.publish("unreviewed")["source"]))})

    def test_lifecycle_inputs_are_compared_both_ways(self):
        with_lifecycle = self.review(self.sealed(identity={"lifecycle_bundle": LIFECYCLE}))
        without = self.review(self.sealed())
        self.assertEqual(refused(precheck.require_precheck, self.conn, with_lifecycle, sha(self.data),
                                 self.identity()).code, "SOURCE_PRECHECK_REQUIRED")
        self.assertEqual(refused(precheck.require_precheck, self.conn, without, sha(self.data),
                                 self.identity(lifecycle_bundle=LIFECYCLE)).code, "SOURCE_PRECHECK_REQUIRED")
        self.assertIsInstance(precheck.require_precheck(self.conn, with_lifecycle, sha(self.data),
                                                        self.identity(lifecycle_bundle=LIFECYCLE)), int)

    def test_a_review_admits_only_the_configuration_its_precheck_ran(self):
        trial_id = self.sealed()
        review = self.review(trial_id)
        wider = config(symbols=["AAAUSDT", "ZZZUSDT"], start="2024-12-31T00:00:00Z", trade_start="2025-01-01T00:00:00Z",
                       end="2026-02-01T00:00:00Z")
        for effective in (config(), wider):
            with self.subTest(effective=effective):
                self.assertEqual(precheck.require_precheck(self.conn, review, sha(self.data),
                                                           self.identity(effective)), trial_id)
        for effective in ({**config(), "execution_bar_minutes": 5}, config(account={"balance_usdt": "5000"})):
            with self.subTest(effective=effective):
                self.assertEqual(refused(precheck.require_precheck, self.conn, review, sha(self.data),
                                         self.identity(effective)).code, "SOURCE_PRECHECK_REQUIRED")

    def test_any_failed_review_of_the_precheck_fails_admission(self):
        data = self.world.publish("failed-later")["source"]  # a failed review fails its source for the class
        trial_id = self.sealed(data)
        passed = self.review(trial_id)
        self.assertEqual(precheck.require_precheck(self.conn, passed, sha(data), self.identity()), trial_id)
        self.review(trial_id, "failed", causal={"status": "failed", "note": "reads the next bar's close"})
        self.assertEqual(refused(precheck.require_precheck, self.conn, passed, sha(data), self.identity()).code,
                         "SOURCE_PRECHECK_FAILED")
        quiet = self.world.publish("activity-failed-later")["source"]
        cited = self.sealed(quiet)
        passed = self.review(cited)
        self.review(cited, "failed", activity={"status": "unresolved", "note": "the added order path never ran"})
        self.review(self.sealed(quiet, fingerprint=untraded(3, 3)))
        self.assertEqual(refused(precheck.require_precheck, self.conn, passed, sha(quiet), self.identity()).code,
                         "SOURCE_PRECHECK_FAILED", "a later traded precheck does not clear the one cited")

    def test_a_failed_source_review_of_an_earlier_precheck_fails_admission_on_any_image(self):
        def precheck_of(data: bytes, fills: int, verdict="passed", runtime=None, **items) -> tuple[int, int]:
            trial_id = self.sealed(data, runtime=runtime, fingerprint=untraded(fills, fills))
            return trial_id, self.review(trial_id, verdict, **items)

        failed = self.world.publish("failed-earlier")["source"]
        precheck_of(failed, 3, "failed", causal={"status": "failed", "note": "reads the next bar's close"})
        _, passed = precheck_of(failed, 3)
        self.assertEqual(refused(precheck.require_precheck, self.conn, passed, sha(failed), self.identity()).code,
                         "SOURCE_PRECHECK_FAILED")
        elsewhere = self.world.publish("failed-on-another-image")["source"]
        precheck_of(elsewhere, 3, "failed", runtime=OTHER_RUNTIME, causal={"status": "failed", "note": "lookahead"})
        _, passed = precheck_of(elsewhere, 3)
        self.assertEqual(refused(precheck.require_precheck, self.conn, passed, sha(elsewhere), self.identity()).code,
                         "SOURCE_PRECHECK_FAILED")
        across = self.world.publish("quiet-on-another-image")["source"]
        precheck_of(across, 0, "failed", runtime=OTHER_RUNTIME, activity={"status": "unresolved", "note": "no fill"})
        trial_id, passed = precheck_of(across, 3)
        self.assertEqual(precheck.require_precheck(self.conn, passed, sha(across), self.identity()), trial_id,
                         "#6446: a later traded precheck resolves an activity failure on any image")
        quiet = self.world.publish("quiet-earlier")["source"]
        precheck_of(quiet, 0, "failed", activity={"status": "unresolved", "note": "no order filled"})
        trial_id, passed = precheck_of(quiet, 3)
        self.assertEqual(precheck.require_precheck(self.conn, passed, sha(quiet), self.identity()), trial_id)

    def test_an_activity_only_failure_yields_only_to_a_later_traded_pass_with_no_other_failure(self):
        """review_activity.resolved, as the first registration reads it (moved here from line select's own copy,
        ceremony audit B4): each case keeps the earlier failure counted."""
        quiet = {"status": "unresolved", "note": "no order filled, so activity cannot be judged"}

        def reviewed(data: bytes, fills: int, *verdicts: dict) -> int | None:
            """One precheck sealing `fills` fills and positions, a review per items mapping; the last passed one."""
            trial_id, passed = self.sealed(data, fingerprint=untraded(fills, fills)), None
            for items in verdicts:
                failed = any(item["status"] in ("failed", "unresolved") for item in items.values())
                review = self.review(trial_id, "failed" if failed else "passed", **items)
                passed = passed if failed else review
            return passed

        failed_too = {"activity": quiet, "causal": {"status": "failed", "note": "reads the next close"}}
        cases = {"a later pass without fills": ((0, {"activity": quiet}), (0, {})),
                 "a source item failed too": ((0, failed_too), (3, {})),
                 "readiness unresolved": ((0, {"activity": quiet, "readiness": {"status": "unresolved",
                                                                                "note": "indicator cold"}}), (3, {})),
                 "the failed precheck traded": ((2, {"activity": {"status": "failed", "note": "fills off the signal"}}),
                                                (3, {})),
                 "the later traded precheck failed too": ((0, {"activity": quiet}),
                                                          (3, {}, {"activity": {"status": "failed",
                                                                                "note": "one fill only"}})),
                 "the traded pass came first": ((3, {}), (0, {"activity": quiet}))}
        for label, (first, later) in cases.items():
            with self.subTest(label=label):
                data = self.world.publish(label.replace(" ", "-"))["source"]
                passed = [reviewed(data, *first), reviewed(data, *later)]
                review = next(item for item in reversed(passed) if item is not None)
                self.assertEqual(refused(precheck.require_precheck, self.conn, review, sha(data),
                                         self.identity()).code, "SOURCE_PRECHECK_FAILED")

    def test_a_comment_or_layout_rewrite_keeps_the_failed_review_of_the_same_code(self):
        failed = self.world.publish("reworded")
        self.review(self.sealed(failed["source"]), "failed", causal={"status": "failed", "note": "reads the next close"})
        parent = failed["candidate"]
        for change, data, code in (
                ("reword a comment", failed["source"].replace(b"TAG = 'reworded'", b"TAG = (  'reworded')") + b"\n# note\n",
                 "SOURCE_PRECHECK_FAILED"),
                ("correct the header", failed["source"].replace(b"Fixture strategy.", b"A fixture strategy."), None),
                ("change the code", failed["source"] + b"LIMIT = 5\n", None)):
            with self.subTest(change=change):
                strategies.publish_candidate(self.world.profile, data, "rsi", "Fixture", change, parent=parent,
                                             difference=change)
                trial_id = self.sealed(data)
                passed = self.review(trial_id)
                if code is None:
                    self.assertEqual(precheck.require_precheck(self.conn, passed, sha(data), self.identity()), trial_id)
                else:
                    self.assertEqual(refused(precheck.require_precheck, self.conn, passed, sha(data),
                                             self.identity()).code, code)
                digests = precheck.code_digests(self.conn, {sha(data), sha(failed["source"])})
                self.assertEqual(digests[sha(data)] == digests[sha(failed["source"])], code is not None,
                                 "#4756: one digest decides the same code for registration and availability")
        self.assertEqual(precheck.same_code(self.conn, sha(failed["source"].replace(
            b"TAG = 'reworded'", b"TAG = (  'reworded')") + b"\n# note\n")), [sha(failed["source"])])

    def test_a_failed_precheck_or_review_item_fails_admission(self):
        cases = [{"native_exit": 1}, {"audit_exit": 2}, {"audit_exit": None}, {"outcome": "interrupted"},
                 {"runtime_errors": b'{"callback": "on_bar", "error": "KeyError"}\n'}]
        for options in cases:
            with self.subTest(options=options):
                trial_id = self.sealed(**options)
                self.assertEqual(refused(self.review, trial_id).code, "REVIEW_INVALID",
                                 "a precheck that did not complete cleanly shows no running source")
                with patch.object(execution, "completed_cleanly", return_value=True):
                    review = self.review(trial_id)  # a passed review record_review once admitted
                self.assertEqual(refused(precheck.require_precheck, self.conn, review, sha(self.data),
                                         self.identity()).code, "SOURCE_PRECHECK_FAILED")
        for status in ("failed", "unresolved"):
            with self.subTest(status=status):
                data = self.world.publish(f"readiness-{status}")["source"]
                review = self.review(self.sealed(data), "failed", readiness={"status": status, "note": "indicator cold"})
                self.assertEqual(refused(precheck.require_precheck, self.conn, review, sha(data),
                                         self.identity()).code, "SOURCE_PRECHECK_FAILED")

    # Exposure exemption

    def test_only_a_matching_declared_precheck_is_exempt_from_exposure(self):
        identity = self.identity()
        exempt = self.sealed()
        self.assertTrue(precheck.exposure_exempt(self.conn, exempt, sha(self.data), identity))
        unsealed = self.world.open_precheck(self.data)
        moved = self.sealed(identity={"market_day": "2026-03-02"})
        wider = self.sealed(identity={"symbols": ["AAAUSDT", "ZZZUSDT"]})
        other_image = self.sealed(runtime=OTHER_RUNTIME)
        lifecycle = self.sealed(identity={"lifecycle_bundle": LIFECYCLE})
        for trial_id in (unsealed, moved, wider, other_image, lifecycle):
            with self.subTest(trial_id=trial_id):
                self.assertFalse(precheck.exposure_exempt(self.conn, trial_id, sha(self.data), identity))
        for effective in ({**config(), "execution_bar_minutes": 5}, config(account={"balance_usdt": "5000"})):
            with self.subTest(effective=effective):
                self.assertFalse(precheck.exposure_exempt(self.conn, exempt, sha(self.data), self.identity(effective)))
        self.assertFalse(precheck.exposure_exempt(self.conn, exempt, sha(self.world.publish("x")["source"]), identity))
        self.assertEqual(refused(precheck.exposure_exempt, self.conn, 999_999, sha(self.data), identity).code,
                         "TRIAL_NOT_FOUND")
        ran = ("native.stdout.txt", "captured", None, None)
        damaged = self.world.open_precheck(self.data)
        forge_capture(self.conn, damaged, [ran, ("lost.txt", "captured", None, None)], {"native.stdout.txt": b"ran"})
        self.assertEqual(refused(precheck.exposure_exempt, self.conn, damaged, sha(self.data), identity).code,
                         "LEDGER_CORRUPT")
        malformed = self.world.open_precheck(self.data)
        forge_capture(self.conn, malformed, [ran, ("source/strategy.py", "hashed", sha(b"other"), 5)],
                      {"native.stdout.txt": b"ran"})
        self.assertEqual(refused(precheck.exposure_exempt, self.conn, malformed, sha(self.data), identity).code,
                         "SOURCE_PRECHECK_REQUIRED")

    def test_a_precheck_longer_than_seven_trading_days_is_not_exempt(self):
        for days, exempt in ((precheck.PRECHECK_MAX_DAYS, True), (precheck.PRECHECK_MAX_DAYS + 1, False)):
            trial_id = self.world.open_precheck(self.data, days=days)
            capture(self.conn, trial_id, self.data)
            with self.subTest(days=days):
                self.assertIs(precheck.exposure_exempt(self.conn, trial_id, sha(self.data), self.identity()), exempt)

    def test_only_a_precheck_that_failed_before_market_data_leaves_the_source_unexposed(self):
        def failures(*stages):
            return b"".join(json.dumps({"stage": stage, "exception_type": "Refusal"}).encode() + b"\n"
                            for stage in stages)
        for stage in sorted(problems.PRE_STRATEGY_STAGES):
            with self.subTest(stage=stage):
                trial_id = self.sealed(runtime=OTHER_RUNTIME, native_exit=1, audit_exit=None,
                                       runtime_errors=failures(stage))
                self.assertTrue(precheck.sealed_no_result(self.conn, trial_id, sha(self.data)))
                self.assertFalse(precheck.sealed_no_result(self.conn, trial_id,
                                                           sha(self.world.publish("other")["source"])))
        for code in sorted(problems.PRE_STRATEGY_REPLAY_CODES):
            with self.subTest(code=code):
                planned = json.dumps({"stage": "replay", "exception_type": "Refusal", "code": code}).encode() + b"\n"
                self.assertTrue(precheck.sealed_no_result(self.conn, self.sealed(
                    runtime=OTHER_RUNTIME, native_exit=1, audit_exit=None, runtime_errors=planned), sha(self.data)))
        cases = {"replay stage": {"native_exit": 1, "runtime_errors": failures("replay")},
                 "a later stage beside it": {"native_exit": 1, "runtime_errors": failures("inputs", "replay")},
                 "no failure receipt": {"native_exit": 1},
                 "native exit zero": {"runtime_errors": failures("inputs")}}
        for label, options in cases.items():
            with self.subTest(label=label):
                self.assertFalse(precheck.sealed_no_result(self.conn, self.sealed(**options), sha(self.data)))
        self.assertFalse(precheck.sealed_no_result(self.conn, self.world.open_precheck(self.data), sha(self.data)))

    def test_a_short_precheck_that_sealed_no_fill_and_no_position_leaves_the_source_unexposed(self):
        def sealed(fills=0, positions=0, days=precheck.PRECHECK_MAX_DAYS, **options) -> int:
            trial_id = self.world.open_precheck(self.data, runtime=OTHER_RUNTIME, days=days)
            capture(self.conn, trial_id, self.data, fingerprint=untraded(fills, positions), **options)
            return trial_id
        quiet = sealed()
        self.assertTrue(precheck.sealed_no_result(self.conn, quiet, sha(self.data)))
        self.assertFalse(precheck.sealed_no_result(self.conn, quiet, sha(self.world.publish("other-quiet")["source"])))
        cases = {"a fill": {"fills": 1}, "a position": {"positions": 1},
                 "a longer window": {"days": precheck.PRECHECK_MAX_DAYS + 1}, "a failed audit": {"audit_exit": 2},
                 "an interrupted run": {"outcome": "interrupted"},
                 "a runtime failure": {"runtime_errors": b'{"stage": "replay", "exception_type": "KeyError"}\n'}}
        for label, options in cases.items():
            with self.subTest(label=label):
                self.assertFalse(precheck.sealed_no_result(self.conn, sealed(**options), sha(self.data)))
        unfingerprinted = self.world.open_precheck(self.data)
        capture(self.conn, unfingerprinted, self.data)
        self.assertFalse(precheck.sealed_no_result(self.conn, unfingerprinted, sha(self.data)))
        self.assertFalse(precheck.sealed_no_result(self.conn, self.world.open_precheck(self.data), sha(self.data)))


def untraded(fills: int = 0, positions: int = 0) -> dict:
    """A sealed fingerprint with `fills` fill rows and `positions` position rows."""
    return {"fills": {"rows": fills, "sha256": "1" * 64}, "orders": {"rows": 1, "sha256": "2" * 64},
            "positions": {"rows": positions, "sha256": "3" * 64}}


def precheck_trials(world: World, line_id: int) -> tuple[int | None, int | None]:
    """(the start's latest clean precheck now, the one the line opened with: lines.opening_precheck)."""
    line = lines.read_line(world.conn, line_id)
    return lines.clean_precheck(world.conn, line["start_sha256"]), lines.opening_precheck(world.conn, line)


@unittest.skipUnless(BINARY, SKIP)
class LineStartTests(unittest.TestCase):
    """line select starts a line at a revision with a precheck that completed cleanly; its source review is the
    first registration's (require_precheck, tested above), not the line's (ceremony audit B4). The lines take
    another window than the world's open line, which holds its own."""

    def select(self, world: World, ref: str, slug: str) -> dict:
        return lines.select_line(world.conn, MARKET_DAY, ref, slug=slug, market=market(),
                                 precheck=lines.clean_precheck)

    def test_a_start_without_a_clean_precheck_is_refused(self):
        world = World("line-start")
        self.addCleanup(world.close)
        bare = world.publish("bare")
        self.assertEqual(refused(self.select, world, bare["candidate"], "bare-start").code, "SOURCE_PRECHECK_REQUIRED")
        crashed = world.publish("crashed")
        with patch.object(execution, "completed_cleanly", return_value=True):
            world.prechecked(crashed["source"], native_exit=1)
        self.assertEqual(refused(self.select, world, crashed["candidate"], "crashed-start").code,
                         "SOURCE_PRECHECK_REQUIRED", "a precheck that did not complete cleanly")
        copy = strategies.publish_candidate(world.profile, crashed["source"] + b"# copied\n", "rsi", "Fixture",
                                            "copy", parent=crashed["candidate"], difference="add a comment")
        world.prechecked(crashed["source"] + b"# copied\n")
        self.assertEqual(refused(self.select, world, crashed["candidate"], "crashed-start").code,
                         "SOURCE_PRECHECK_REQUIRED", "a same-code twin's precheck is not this source's")
        self.assertTrue(self.select(world, copy["candidate"], "copy-start")["created"])

    def test_a_start_with_a_clean_precheck_is_selected_whatever_its_review_and_reads_the_latest(self):
        world = World("line-start-clean")
        self.addCleanup(world.close)
        failing = world.publish("failing")
        first = world.open_precheck(failing["source"])
        capture(world.conn, first, failing["source"])
        precheck.record_review(world.profile, world.review_body(
            first, "failed", causal={"status": "failed", "note": "reads the next bar's close"}), "reviewer-b")
        self.assertEqual(lines.clean_precheck(world.conn, sha(failing["source"])), first)
        latest = world.open_precheck(failing["source"])
        capture(world.conn, latest, failing["source"])
        crashed = world.open_precheck(failing["source"])
        capture(world.conn, crashed, failing["source"], native_exit=1)
        self.assertEqual(lines.clean_precheck(world.conn, sha(failing["source"])), latest,
                         "the latest precheck that completed cleanly, reviewed or not")
        running = world.open_precheck(failing["source"])
        selected = self.select(world, failing["candidate"], "failing-start")
        self.assertEqual((selected["line"], selected["created"]), ("failing-start", True))
        capture(world.conn, running, failing["source"])
        self.assertEqual(precheck_trials(world, selected["line_id"]), (running, latest),
                         "a precheck sealed after the line opened does not move the line's coverage")
