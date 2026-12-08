"""The read-time views that facts recorded after sealing must not bend: a retry after a later source
review, each out-of-sample member's own design, and a run whose records no longer verify. One
throwaway ledger whose lineage is base, a and b (both children of base) and ab and sibling (both
children of a); the tests run in order and the later ones tamper with it. Never the active ledger."""

from __future__ import annotations

import contextlib
import unittest
from unittest.mock import patch

from cli import replay_commands
from ledger import db, metrics, problems, strategies
from registration import availability, precheck, register, seams as registration_seams
from replay import entry
from report import candidates, comparison, measures, runs, seams, status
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

    def series(self, name: str) -> list[float]:
        with db.read_as_of(self.profile) as conn:
            return [value for _, value, _ in measures.run_facts(conn, self.runs[name]["trial_id"])["returns"]]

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

    def out_of_sample(self, name: str, design: dict, op: str, bind: bool) -> int:
        """Tampering: an out-of-sample registration of `name`'s candidate on the window its research run
        traded, registered before that window; with `bind`, that run stands in for its validation replay."""
        trial_id = self.runs[name]["trial_id"]
        window = "(SELECT trade_start FROM trial WHERE trial_id = %s), window_end = (SELECT trade_end FROM trial WHERE trial_id = %s)"
        statements = [
            (f"INSERT INTO comparison_design ({', '.join(register.DESIGN_KEYS)}) VALUES "
             f"({', '.join(['%s'] * len(register.DESIGN_KEYS))})", tuple(design[key] for key in register.DESIGN_KEYS)),
            ("INSERT INTO validation_registration (source_sha256, market_day, universe_rule, window_start, window_end, "
             "comparison_design_id, retry_of, op_id, created_at) SELECT source_sha256, market_day, universe_rule, "
             "'2100-01-01', '2100-02-01', LAST_INSERT_ID(), NULL, %s, UTC_TIMESTAMP(6) FROM trial WHERE trial_id = %s",
             (op, trial_id)),
            (f"UPDATE validation_registration SET created_at = '2000-01-01', window_start = {window} WHERE op_id = %s",
             (trial_id, trial_id, op))]
        if bind:
            statements.append(("UPDATE trial SET purpose = 'validation', research_registration_id = NULL, "
                               "validation_registration_id = (SELECT registration_id FROM validation_registration "
                               "WHERE op_id = %s) WHERE trial_id = %s", (op, trial_id)))
        self.admin_sql(*statements, (f"CALL DOLT_COMMIT('-a', '-m', 'tamper: out-of-sample registration {op}', "
                                     "'--skip-verification')", None))
        (registration_id,), = self.world.service.sql(
            self.profile, "SELECT registration_id FROM validation_registration WHERE op_id = %s", (op,))
        return registration_id

    @contextlib.contextmanager
    def reads(self):
        """The trial IDs of the runs read from the ledger inside the block (metrics.load_runs, which load_run reads
        through)."""
        loads: list[int] = []
        real = metrics.load_runs

        def counted(conn, trial_ids, *args, **kwargs):
            trial_ids = list(trial_ids)
            loads.extend(trial_ids)
            return real(conn, trial_ids, *args, **kwargs)
        with patch.object(metrics, "load_runs", counted):
            yield loads

    def test_1b_a_report_a_comparison_and_their_tables_read_each_run_once(self):
        """#4952: facts, availability, the annual-return interval and the tables share one read of a run."""
        trial_id, control = self.runs["ab"]["trial_id"], self.runs["a"]["trial_id"]
        with self.reads() as loads:
            replay_commands.replay_report(self.profile, trial_id, None, None, True, None, None, False, False)
        self.assertEqual(loads, [trial_id])
        with self.reads() as loads:
            comparison.compare(self.profile, self.registrations["ab"], trial_id)
        self.assertEqual(sorted(loads), sorted([trial_id, control]))

    def test_2_each_out_of_sample_member_is_tested_by_its_own_registered_design(self):
        registered = self.world.plan(self.registrations["base"])["comparison"]
        designs = [{**registered, "seed": 3}, {**registered, "seed": 29, "block_days": 3}]
        first = self.out_of_sample("a", designs[0], "v:a", bind=True)
        self.out_of_sample("b", designs[1], "v:b", bind=True)
        with self.reads() as loads:
            found = comparison.validation_report(self.profile, first)
        self.assertEqual(sorted(loads), sorted({*loads}), "each bound run is read once")
        with db.read_as_of(self.profile) as conn:
            run_limits = runs.report_of(conn, self.runs["a"]["trial_id"])["limitations"]
        self.assertTrue(run_limits)
        self.assertEqual([item for item in run_limits if item not in found["limitations"]], [],
                         "the bound run's sealed and availability limitations")
        members = {member["candidate"]: member for member in found["family"]["members"]}
        own = comparison.single(self.series("b"), designs[1], 2)["p_one_sided"]
        borrowed = comparison.single(self.series("b"), designs[0], 2)["p_one_sided"]
        self.assertNotEqual(own, borrowed, "the fixture designs give different p values")
        self.assertEqual(members[self.refs["b"]]["p_one_sided"], own)
        self.assertEqual(members[self.refs["a"]]["p_one_sided"], found["single"]["p_one_sided"])
        self.assertEqual(found["single"]["design"], designs[0])
        # a complete family: Holm over its two observed p values, nothing provisional
        self.assertEqual((found["family"]["size"], found["family"]["provisional"], found["family"]["missing_p"]),
                         (2, False, []))
        self.assertEqual([members[self.refs[name]]["p_holm"] for name in ("a", "b")],
                         comparison.holm([members[self.refs[name]]["p_one_sided"] for name in ("a", "b")]))
        self.assertFalse(any(item.startswith("FAMILY_PROVISIONAL") for item in found["limitations"]))

    def test_2b_a_family_with_missing_p_is_corrected_over_its_registered_size_and_read_provisional(self):
        """A third registration of the same window that nothing binds, and a member whose bootstrap
        gives no p: the one observed p = 0.02 is corrected with m = 3 to 0.06, the family reads
        provisional and the limitation names the two members without a p."""
        self.out_of_sample("ab", self.world.plan(self.registrations["base"])["comparison"], "v:ab", bind=False)
        ids = {op: registration_id for registration_id, op in self.world.service.sql(
            self.profile, "SELECT registration_id, op_id FROM validation_registration WHERE op_id IN ('v:a', 'v:b', "
                          "'v:ab')")}
        real, observed = comparison.single, self.series("a")

        def one_observed(values, design, family_size):
            return {**real(values, design, family_size), "p_one_sided": 0.02 if values == observed else None}

        with patch.object(comparison, "single", one_observed):
            found = comparison.validation_report(self.profile, ids["v:a"])
        family = found["family"]
        members = {member["registration_id"]: member for member in family["members"]}
        self.assertEqual((family["size"], family["provisional"], family["missing_p"]),
                         (3, True, [ids["v:b"], ids["v:ab"]]))
        self.assertEqual((members[ids["v:a"]]["p_one_sided"], members[ids["v:a"]]["p_holm"]), (0.02, 0.06))
        self.assertEqual([(members[ids[op]]["p_one_sided"], members[ids[op]]["p_holm"]) for op in ("v:b", "v:ab")],
                         [(None, None), (None, None)])
        self.assertEqual(family["interval_coverage"], 1 - found["single"]["design"]["alpha"] / 3)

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
