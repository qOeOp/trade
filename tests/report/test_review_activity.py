"""20261029-01: resolved activity reviews, using only a throwaway ledger."""

from __future__ import annotations

import unittest

from ledger import db, strategies
from registration import availability, precheck, register, seams
from replay import entry
from report import single
from tests.ledger.dolt import BINARY, IDENTITY, MARKET_DAY, RUNTIME, SKIP, sha
from tests.registration.world import RUNNER_ARGV, capture
from tests.replay.world import ReplayWorld
from tests.helpers import refused


QUIET = {"status": "unresolved", "note": "no fills to inspect"}
FAILED = {"status": "failed", "note": "no activity"}
OTHER_RUNTIME = {**RUNTIME, "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "c" * 64,
                 "image_digest": "sha256:" + "c" * 64}


@unittest.skipUnless(BINARY, SKIP)
class ReviewActivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = ReplayWorld("review-activity")
        cls.addClassCleanup(cls.world.close)

    def reviewed(self, data, fills=0, positions=0, *, verdict="failed", runtime=None, fingerprinted=True, **items):
        world = self.world
        trial_id = world.open_precheck(data, runtime=runtime)
        fingerprint = {name: {"rows": rows, "sha256": "1" * 64}
                       for name, rows in (("fills", fills), ("orders", fills), ("positions", positions))}
        capture(world.conn, trial_id, data, fingerprint=fingerprint if fingerprinted else None)
        body = world.review_body(trial_id, verdict, **items)
        return precheck.record_review(world.profile, body, "reviewer-b")["review_id"]

    def check(self, data, scope=None):
        return availability.source_reviews(self.world.conn, {"source_sha256": sha(data),
                                                            "image_digest": IDENTITY["image_digest"]}, scope=scope)

    def test_resolved_review_unmasks_the_sealed_report_without_rewriting_it(self):
        world = self.world
        candidate = world.publish("resolved", parent=None)
        data, ref = candidate["source"], candidate["candidate"]
        old = self.reviewed(data, activity=QUIET)
        original = precheck.read_review(world.conn, old)
        passed = self.reviewed(data, 2, 1, verdict="passed")
        registration = world.register(world.body([ref], {ref: passed}))["registration_id"]
        run = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        self.assertEqual(run["status"], "passed")
        sealed_commit = db.head_commit(world.conn)
        report = single.report(world.profile, run["trial_id"])
        self.assertIsNotNone(report["headline"])
        with db.read_as_of(world.profile) as conn:
            value = availability.require(conn, {"trial_id": run["trial_id"]})
            with seams.use(qualification_assess=availability.assess):
                self.assertFalse(register.retryable(conn, run["trial_id"]))
            identity = conn.one(f"SELECT image_ref, {', '.join(precheck.PRECHECK_COLUMNS)} FROM trial WHERE trial_id = %s",
                                (precheck.read_review(conn, old)["trial_id"],))
            caught = refused(precheck.require_precheck, conn, old, sha(data), identity)
        self.assertEqual(caught.code, "SOURCE_PRECHECK_FAILED")
        self.assertEqual([item["review_id"] for item in value["source_check"]["reviews"]], [passed])
        self.assertEqual(value["source_check"]["ignored"][0]["review_id"], old)
        self.assertEqual(precheck.read_review(world.conn, old), original)
        self.assertEqual(db.head_commit(world.conn), sealed_commit)

    def test_only_the_original_three_conditions_release_the_failure(self):
        """The later pass resolves an activity failure without a fill, or an unresolved activity whatever traded: an
        order path the change adds may never run in a precheck that did trade."""
        cases = [("activity-failed", 0, 0, {"activity": FAILED}, 2, False),
                 ("unresolved-traded", 3, 1, {"activity": QUIET}, 2, False),
                 ("missing-counts", None, 0, {"activity": FAILED}, 2, False),
                 ("api", 0, 0, {"api": QUIET, "activity": QUIET}, 2, False),
                 ("causal", 0, 0, {"causal": QUIET, "activity": QUIET}, 2, False),
                 ("readiness", 0, 0, {"readiness": QUIET, "activity": QUIET}, 2, False),
                 ("fills", 1, 0, {"activity": FAILED}, 2, False),
                 ("positions", 0, 1, {"activity": FAILED}, 2, False),
                 ("later-quiet", 0, 0, {"activity": QUIET}, 0, False),
                 ("later-failed", 0, 0, {"activity": QUIET}, 2, True)]
        released = ("activity-failed", "unresolved-traded")
        for label, fills, positions, items, later_fills, failed in cases:
            with self.subTest(label=label):
                data = self.world.publish(label)["source"]
                old = self.reviewed(data, fills or 0, positions, fingerprinted=fills is not None, **items)
                self.assertEqual(self.check(data)["status"], "failed")
                later = self.reviewed(data, later_fills, later_fills, verdict="passed")
                if failed:
                    trial_id = precheck.read_review(self.world.conn, later)["trial_id"]
                    precheck.record_review(self.world.profile, self.world.review_body(
                        trial_id, "failed", activity=QUIET), "reviewer-c")
                found = self.check(data)
                if label in released:
                    self.assertEqual(found["status"], "passed")
                    continue
                self.assertEqual(found["status"], "failed")
                self.assertIn(old, [item["review_id"] for item in found["reviews"]])

    def test_recovery_requires_a_later_traded_review_of_this_source(self):
        for label in ("absent", "earlier", "another-source"):
            with self.subTest(label=label):
                data = self.world.publish(label)["source"]
                if label == "earlier":
                    self.reviewed(data, 2, 1, verdict="passed")
                self.reviewed(data, activity=QUIET)
                if label == "another-source":
                    self.reviewed(self.world.publish("different")["source"], 2, 1, verdict="passed")
                self.assertEqual(self.check(data)["status"], "failed")

    def test_a_failed_review_on_another_image_fails_the_source_and_recovers_on_any(self):
        data = self.world.publish("failed-elsewhere")["source"]
        self.reviewed(data, 2, 1, verdict="passed", runtime=OTHER_RUNTIME)
        self.assertEqual(self.check(data)["status"], "unreviewed", "a pass on another image reviews no run here")
        self.reviewed(data, 2, 1, verdict="passed")
        self.reviewed(data, runtime=OTHER_RUNTIME, causal=QUIET)
        self.assertEqual(self.check(data)["status"], "failed")
        quiet = self.world.publish("quiet-elsewhere")["source"]
        self.reviewed(quiet, runtime=OTHER_RUNTIME, activity=QUIET)
        self.assertEqual(self.check(quiet)["status"], "failed")
        self.reviewed(quiet, 2, 1, verdict="passed")
        self.assertEqual(self.check(quiet)["status"], "passed", "#6446: a pass on this image resolves it")
        back = self.world.publish("passed-elsewhere")["source"]
        self.reviewed(back, activity=QUIET)
        self.reviewed(back, 2, 1, verdict="passed", runtime=OTHER_RUNTIME)
        self.assertEqual(self.check(back)["status"], "unreviewed", "resolved there, but no pass on this image")

    def test_recovery_obeys_the_review_scope(self):
        data = self.world.publish("scope")["source"]
        old = self.reviewed(data, activity=QUIET)
        passed = self.reviewed(data, 2, 1, verdict="passed")
        self.assertNotEqual(self.check(data, {"review_ids": [old]})["status"], "passed")
        self.assertEqual(self.check(data, {"review_ids": [old, passed]})["status"], "passed")
        self.assertEqual(self.check(data, {"review_ids": [passed]})["status"], "passed")
        trial_id = precheck.read_review(self.world.conn, passed)["trial_id"]
        precheck.record_review(self.world.profile, self.world.review_body(
            trial_id, "failed", causal=QUIET), "reviewer-c")
        self.assertEqual(self.check(data)["status"], "failed")
        self.assertEqual(self.check(data, {"review_ids": [old, passed]})["status"], "passed")

    def test_a_failed_review_of_the_same_code_fails_the_source_and_its_pass_reviews_nothing(self):
        """A comment-only copy of a source whose review failed keeps that failure (precheck.same_code), as
        registration does; the copy's own passed review is no review of the original (#4240)."""
        world = self.world
        original = world.publish("same-code")
        data = original["source"]
        copy = data + b"\n# a comment-only copy\n"
        strategies.publish_candidate(world.profile, copy, "rsi", "Fixture", "add a comment",
                                     parent=original["candidate"], difference="add a comment")
        self.reviewed(data, 2, 1, verdict="passed")
        self.reviewed(copy, 2, 1, verdict="passed")
        self.assertEqual(self.check(data)["status"], "passed")
        failed = self.reviewed(copy, 2, 1, causal={"status": "failed", "note": "reads the next close"})
        found = self.check(data)
        self.assertEqual(found["status"], "failed")
        self.assertIn(failed, [item["review_id"] for item in found["reviews"]])
        records = precheck.review_records(world.conn)
        self.assertEqual(availability.source_reviews(world.conn, {"source_sha256": sha(data),
                                                                  "image_digest": IDENTITY["image_digest"]},
                                                     records=records)["status"], "failed")
        bare = world.publish("same-code-unreviewed")
        twin = bare["source"] + b"\n# twin\n"
        strategies.publish_candidate(world.profile, twin, "rsi", "Fixture", "twin", parent=bare["candidate"],
                                     difference="add a comment")
        self.reviewed(twin, activity=QUIET)
        self.reviewed(twin, 2, 1, verdict="passed")
        self.assertEqual(self.check(twin)["status"], "passed")
        bare = bare["source"]
        self.assertEqual(self.check(bare)["status"], "unreviewed", "a twin's pass reviews no run of this source")
