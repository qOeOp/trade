"""The read-time views that facts recorded after sealing must not bend: a retry after a later source
review and a run whose records no longer verify. One
throwaway ledger whose lineage is base, a and b (both children of base) and ab and sibling (both
children of a); the tests run in order and the later ones tamper with it. Never the active ledger."""

from __future__ import annotations

import contextlib
import unittest
from unittest.mock import patch

from ledger import db, problems, sealed_runs, strategies
from registration import availability, precheck, register, seams as registration_seams
from replay import entry
from report import candidates, comparison, seams, single, status
from tests.ledger.dolt import BINARY, MARKET_DAY, SKIP, duty_line, source
from tests.registration.world import OUTCOMES, RUNNER_ARGV, capture
from tests.replay.world import ReplayWorld
from tests.report.test_reports import FINGERPRINT, market_returns


BASE = source("lattice") + b"FIRST = 1\nMIDDLE = 0\nSECOND = 2\n"
A = BASE.replace(b"FIRST = 1", b"FIRST = 10").replace(duty_line("F3"), duty_line("F3", "first"))
B = BASE.replace(b"SECOND = 2", b"SECOND = 20").replace(duty_line("F3"), duty_line("F3", "second"))
AB = A.replace(b"SECOND = 2", b"SECOND = 20").replace(duty_line("F3", "first"), duty_line("F3", "both"))
SIBLING = A.replace(b"SECOND = 2", b"SECOND = 21").replace(duty_line("F3", "first"), duty_line("F3", "sibling"))
RETURNS = {"a": [0.001, -0.0005], "b": [0.0005, -0.0006, 0.0002], "ab": [0.002, -0.001, 0.0005],
           "sibling": [0.0015, -0.0002]}


@unittest.skipUnless(BINARY, SKIP)
class IntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("integrity")
        cls.addClassCleanup(world.close)
        cls.market = seams.use(market_returns=market_returns)
        cls.market.__enter__()
        cls.addClassCleanup(cls.market.__exit__, None, None, None)
        world.fingerprint = FINGERPRINT
        cls.cadence = patch.object(register, "REVIEW_EVERY", 50)  # more research trials than the breaker
        cls.cadence.start()
        cls.addClassCleanup(cls.cadence.stop)
        cls.refs, cls.runs, cls.registrations = {}, {}, {}
        cls.publish("base", BASE, None, None)
        cls.registrations["base"] = world.register(world.body([cls.refs["base"]],
                                                              {cls.refs["base"]: world.prechecked(BASE)}))["registration_id"]
        cls.replay("base")
        cls.derive("a", A, "base", "base", "the first change")
        cls.derive("b", B, "base", "base", "the second change")
        cls.derive("ab", AB, "a", "a", "the second change")
        cls.derive("sibling", SIBLING, "a", "a", "another second change")

    @classmethod
    def publish(cls, name: str, data: bytes, parent: str | None, difference: str | None) -> None:
        cls.refs[name] = strategies.publish_candidate(cls.world.profile, data, "lattice", "Fixture", f"candidate {name}",
                                                      parent=cls.refs[parent] if parent else None,
                                                      difference=difference)["candidate"]

    @classmethod
    def register_child(cls, name, data, control) -> None:
        world = cls.world
        prediction = {"mechanism": [{"slice": "capital_scaled", "measure": "unit_return", "direction": "up",
                                     "duty": "F3", "reason": "fixture"}], "outcomes": dict(OUTCOMES)}
        cls.registrations[name] = world.register(world.body(
            [cls.refs[name]], {cls.refs[name]: world.prechecked(data)},
            control_trial_id=cls.runs[control]["trial_id"], duties=["F3"], prediction=prediction))["registration_id"]

    @classmethod
    def derive(cls, name, data, parent, control, change) -> None:
        cls.publish(name, data, parent, change)
        cls.register_child(name, data, control)
        cls.replay(name)

    @classmethod
    def replay(cls, name: str) -> None:
        world = cls.world
        world.scenario = {"returns": RETURNS[name]} if name in RETURNS else {}
        try:
            cls.runs[name] = entry.run(world.profile, world.market, MARKET_DAY, cls.refs[name], None, RUNNER_ARGV,
                                       registration=cls.registrations[name])
        finally:
            world.scenario = {}
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": cls.runs[name]["trial_id"]}])

    def setUp(self):
        self.world = self.__class__.world
        self.profile = self.world.profile

    def test_1_a_source_review_recorded_after_sealing_does_not_make_a_passed_attempt_retryable(self):
        trial_id = self.world.open_precheck(BASE)
        capture(self.world.conn, trial_id, BASE)
        precheck.record_review(self.profile, self.world.review_body(
            trial_id, "failed", api={"status": "failed", "note": "found after the run was sealed"}), "reviewer-d")
        with db.read_as_of(self.profile) as conn:
            now = availability.assess(conn, {"trial_id": self.runs["base"]["trial_id"]})
        self.assertTrue(any(reason.startswith("SOURCE_REVIEW_FAILED") for reason in now["reasons"]),
                        "the read-time view counts the later review")
        with registration_seams.use(qualification_assess=availability.assess,
                                    qualification_require=availability.require):
            with db.read_as_of(self.profile) as conn:
                self.assertFalse(register.retryable(conn, self.runs["base"]["trial_id"]))
                self.assertFalse(register.retryable(conn, self.runs["a"]["trial_id"]))

    def admin_sql(self, *statements: tuple[str, tuple | None]) -> None:
        conn = self.world.service.admin(self.profile)
        try:
            with conn.cursor() as cursor:
                for statement, params in statements:
                    cursor.execute(statement, params)
        finally:
            conn.close()

    @contextlib.contextmanager
    def reads(self):
        """The trial IDs of the runs read from the ledger inside the block (sealed_runs.load_runs, which load_run reads
        through)."""
        loads: list[int] = []
        real = sealed_runs.load_runs

        def counted(conn, trial_ids, *args, **kwargs):
            trial_ids = list(trial_ids)
            loads.extend(trial_ids)
            return real(conn, trial_ids, *args, **kwargs)
        with patch.object(sealed_runs, "load_runs", counted):
            yield loads

    def test_1b_a_report_a_comparison_and_their_tables_read_each_run_once(self):
        """#4952: facts, availability, the annual-return interval and the tables share one read of a run."""
        trial_id, control = self.runs["ab"]["trial_id"], self.runs["a"]["trial_id"]
        with self.reads() as loads:
            single.report(self.profile, trial_id, None, None, True, None, None, False, False)
        self.assertEqual(loads, [trial_id])
        with self.reads() as loads:
            comparison.compare(self.profile, self.registrations["ab"], trial_id)
        self.assertEqual(sorted(loads), sorted([trial_id, control]))

    def test_3_a_run_whose_records_do_not_verify_does_not_stop_the_lists_and_counts(self):
        trial_id = self.runs["sibling"]["trial_id"]
        self.admin_sql(("INSERT IGNORE INTO evidence_content (content) VALUES ('{}')", None),
                       ("UPDATE evidence SET sha256 = SHA2('{}', 256) WHERE bundle = %s AND path = %s",
                        (f"trial-{trial_id}-start", problems.COVERAGE)),
                       ("CALL DOLT_COMMIT('-a', '-m', 'tamper: a start receipt', '--skip-verification')", None))
        listed = candidates.candidates(self.profile)
        attempts = {item["trial_id"]: item for row in listed["candidates"] for item in row["attempts"]}
        broken = attempts[trial_id]["availability"]
        self.assertFalse(broken["economic_evidence_available"])
        self.assertTrue(broken["reasons"][0].startswith("EXECUTION_IDENTITY: "))
        self.assertTrue(attempts[self.runs["ab"]["trial_id"]]["availability"]["economic_evidence_available"])
        counted = status.research_status(self.profile)
        self.assertEqual(counted["unverified_runs"], [{"trial_id": self.runs["sibling"]["trial_id"],
                                                       "reason": broken["reasons"][0]}])
        self.assertEqual(counted["valid_research_runs"] + counted["diagnostic_only_research_runs"]
                         + counted["invalid_research_runs"] + counted["unfinished_research_attempts"],
                         counted["research_attempts"])
        state = status.research_state(self.profile, full=True)
        facts = [fact for item in state["interpretations"] for fact in item["facts"]
                 if (fact.get("trial") or {}).get("trial_id") == trial_id]
        self.assertEqual((facts[0]["availability"]["economic_evidence_available"], facts[0]["headline"]), (False, None))
