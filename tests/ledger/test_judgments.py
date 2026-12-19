"""Judgments: cited subjects, an exact basis commit on the line, single supersession, known kinds
only."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import pymysql

from ledger import db, judgments, strategies, trials
from tests.ledger.dolt import (BINARY, RUNTIME, SKIP, Service, binder, context, coverage, grid_point, select_line,
                               sha, source, window)
from tests.helpers import refused


class SubjectRoleTests(unittest.TestCase):
    def test_an_omitted_role_is_recommended_only_for_a_recommendation_s_one_candidate(self):
        for kind, subjects, roles in (
                ("recommendation", [{"candidate": "a@1"}, {"trial_id": 1}], ["recommended", "about"]),
                ("interpretation", [{"candidate": "a@1"}, {"candidate": "b@1"}], ["about", "about"]),
                ("recommendation", [{"role": "recommended", "candidate": "a@1"}, {"candidate": "b@1"}],
                 ["recommended", "about"]),  # one judgment recommends one version
                ("recommendation", [{"role": "parent", "candidate": "a@1"}, {"candidate": "b@2"}],
                 ["parent", "recommended"]),
                ("recommendation", [{"role": "parent", "candidate": "a@1"}], ["parent"])):
            with self.subTest(kind=kind, subjects=subjects):
                self.assertEqual([item["role"] for item in judgments._subjects(subjects, kind)], roles)
        for subjects in ([{"candidate": "a@1"}, {"candidate": "b@1"}],
                         [{"candidate": "a@1"}, {"candidate": "b@1"}, {"trial_id": 1}]):
            with self.subTest(refused=subjects):
                self.assertEqual(refused(judgments._subjects, subjects, "recommendation").code, "SUBJECT_ROLE_MISMATCH",
                                 "two role-less candidates leave the recommended one open")


@unittest.skipUnless(BINARY, SKIP)
class JudgmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("judgments")
        strategies.publish_candidate(cls.profile, source("a"), "a", "Fixture", "root")
        strategies.publish_candidate(cls.profile, source("b"), "b", "Fixture", "root")
        with db.connect(cls.profile, "writer") as conn:
            cls.before_line = db.head_commit(conn)
            line = select_line(conn, "a@1", "a-root", source("a"))
            cls.line, cls.line_id = line["line"], line["line_id"]
            cls.registration = grid_point(conn, cls.line_id, source("a"))
            cls.trial = trials.open_trial(conn, "research", sha(source("a")), RUNTIME, coverage(), window(),
                                          context(source("a")), binder(cls.line_id, cls.registration))
            other = select_line(conn, "b@1", "b-root", source("b"))["line_id"]
            cls.other_registration = grid_point(conn, other, source("b"))
            cls.other_trial = trials.open_trial(conn, "research", sha(source("b")), RUNTIME, coverage(), window(),
                                                context(source("b")), binder(other, cls.other_registration))
            cls.head = db.head_commit(conn)

    def add(self, kind="interpretation", **overrides):
        arguments = {"kind": kind, "line": self.line, "based_on_commit": self.head, "body": "see trial",
                     "subjects": [{"role": "about", "trial_id": self.trial["trial_id"]}],
                     **overrides}
        return judgments.add_judgment(self.profile, **arguments)

    def code(self, **overrides) -> str:
        return refused(lambda: self.add(**overrides)).code

    def test_a_judgment_cites_its_subjects_and_a_retry_is_a_replay(self):
        subjects = [{"role": "recommended", "candidate": "a@1"}, {"role": "about", "trial_id": self.trial["trial_id"]},
                    {"role": "about", "registration_id": self.registration}]
        first = self.add("recommendation", subjects=subjects, body="a@1 is the line's best so far")
        again = self.add("recommendation", subjects=subjects, body="a@1 is the line's best so far")
        self.assertEqual((again["judgment_id"], again["replayed"], again["ledger_commit"]),
                         (first["judgment_id"], True, first["ledger_commit"]))
        rows = self.service.sql(self.profile, "SELECT role, source_sha256, trial_id, research_registration_id "
                                              "FROM judgment_subject WHERE judgment_id = %s ORDER BY seq",
                                (first["judgment_id"],))
        self.assertEqual(rows, [("recommended", sha(source("a")), None, None),
                                ("about", None, self.trial["trial_id"], None),
                                ("about", None, None, self.registration)])
        self.assertEqual(self.service.sql(self.profile, "SELECT kind, line_id FROM judgment WHERE judgment_id = %s",
                                          (first["judgment_id"],)), [("recommendation", self.line_id)])
        (op_id,), = self.service.sql(self.profile, "SELECT op_id FROM judgment WHERE judgment_id = %s",
                                     (first["judgment_id"],))
        self.assertEqual(self.code(kind="recommendation", subjects=subjects, body="other text", op_id=op_id),
                         "OP_ID_CONFLICT")
        (stored,), = self.service.sql(self.profile, "SELECT based_on_commit FROM judgment WHERE judgment_id = %s",
                                      (first["judgment_id"],))
        self.assertEqual(stored, self.head)
        self.assertEqual(self.add(based_on_commit="main", body="by branch")["replayed"], False)

    def test_basis_and_line_refusals(self):
        self.assertEqual(self.code(line="none"), "LINE_UNKNOWN")
        self.assertEqual(self.code(line=999_999), "LINE_UNKNOWN")
        by_id = self.add(line=self.line_id, body="named by its line_id")
        self.assertEqual(self.service.sql(self.profile, "SELECT line_id FROM judgment WHERE judgment_id = %s",
                                          (by_id["judgment_id"],)), [(self.line_id,)])
        self.assertTrue(self.add(line=self.line, body="named by its line_id")["replayed"])
        self.assertEqual(self.code(based_on_commit=self.before_line), "COMMIT_BEFORE_LINE")
        self.assertEqual(self.code(based_on_commit="0" * 32), "COMMIT_NOT_ANCESTOR")
        self.service.sql(self.profile, "CALL DOLT_BRANCH('aside', 'main')")
        admin = self.service.admin(self.profile, branch="aside")
        try:
            with admin.cursor() as cursor:
                cursor.execute("CALL DOLT_COMMIT('--allow-empty', '-m', 'aside')")
                (aside,), = cursor.fetchall()
        finally:
            admin.close()
        self.assertEqual(self.code(based_on_commit=aside), "COMMIT_NOT_ANCESTOR")

    def test_subject_refusals(self):
        for subject, code in (({"role": "about", "candidate": "a@9"}, "SUBJECT_UNKNOWN"),
                              ({"role": "about", "candidate": "nonsense"}, "SUBJECT_UNKNOWN"),
                              ({"role": "about", "trial_id": 999_999}, "SUBJECT_UNKNOWN"),
                              ({"role": "about", "registration_id": 999_999}, "SUBJECT_UNKNOWN"),
                              ({"role": "about", "registration_id": str(self.registration)}, "SUBJECT_UNKNOWN"),
                              # another line's records lift no gate of this line's (#4982)
                              ({"role": "about", "trial_id": self.other_trial["trial_id"]}, "SUBJECT_UNKNOWN"),
                              ({"role": "about", "registration_id": self.other_registration}, "SUBJECT_UNKNOWN"),
                              ({"role": "about"}, "SUBJECT_UNKNOWN"),
                              ({"role": "about", "candidate": "a@1", "trial_id": 1}, "SUBJECT_UNKNOWN"),
                              ({"role": "recommended", "trial_id": self.trial["trial_id"]}, "SUBJECT_ROLE_MISMATCH"),
                              ({"role": "control", "registration_id": self.registration}, "SUBJECT_ROLE_MISMATCH"),
                              ({"role": "boss", "candidate": "a@1"}, "SUBJECT_ROLE_MISMATCH")):
            with self.subTest(subject=subject):
                self.assertEqual(self.code(subjects=[subject]), code)

    def test_a_candidate_whose_stored_source_fails_its_hash_is_refused(self):
        real = db.LedgerConnection.one

        def corrupt(conn, *args):
            row = real(conn, *args)
            return {**row, "source": bytes(row["source"]) + b"#"} if row and "source" in row else row

        with patch.object(db.LedgerConnection, "one", corrupt):
            self.assertEqual(self.code(subjects=[{"role": "about", "candidate": "a@1"}]), "SUBJECT_UNKNOWN")
        self.add(body="the same subject read intact", subjects=[{"role": "about", "candidate": "a@1"}])

    def test_an_omitted_role_follows_from_the_subject_and_the_judgment(self):
        subjects = [{"trial_id": self.trial["trial_id"]}, {"role": None, "registration_id": self.registration},
                    {"candidate": "a@1"}]  # the command line passes a missing role as None
        for kind, candidate in (("interpretation", "about"), ("recommendation", "recommended")):
            with self.subTest(kind=kind):
                written = self.add(kind, body=f"without a role, {kind}", subjects=subjects)
                rows = self.service.sql(self.profile, "SELECT role, trial_id, research_registration_id, "
                                                      "source_sha256 IS NOT NULL FROM judgment_subject "
                                                      "WHERE judgment_id = %s ORDER BY seq", (written["judgment_id"],))
                self.assertEqual(rows, [("about", self.trial["trial_id"], None, 0),
                                        ("about", None, self.registration, 0), (candidate, None, None, 1)])

    def test_supersession_and_unknown_kind(self):
        first = self.add("priority", body="first")
        second = self.add("priority", body="second", supersedes=first["judgment_id"])
        self.assertEqual(self.code(kind="priority", body="third", supersedes=first["judgment_id"]),
                         "SUPERSEDES_INVALID")
        self.assertEqual(self.code(kind="search_exposure", body="x", variants=1, supersedes=second["judgment_id"]),
                         "SUPERSEDES_INVALID")
        self.assertEqual(self.code(kind="priority", body="x", supersedes=10**9), "SUPERSEDES_INVALID")
        current = {row[0] for row in self.service.sql(self.profile, "SELECT judgment_id FROM judgment j WHERE "
                                                                    "kind = 'priority' AND NOT EXISTS (SELECT 1 FROM "
                                                                    "judgment n WHERE n.supersedes = j.judgment_id) "
                                                                    "AND judgment_id >= %s", (first["judgment_id"],))}
        self.assertEqual(current, {second["judgment_id"]})
        self.assertEqual(refused(self.add, "verdict", body="not a judgment kind").code, "DOLT_SQL_ERROR")

    def test_a_blank_body_is_refused(self):
        for kind in ("interpretation", "recommendation", "priority", "search_exposure"):
            for body in ("", " \n", "\t\r\n "):
                with self.subTest(kind=kind, body=body):
                    self.assertEqual(self.code(kind=kind, body=body), "JUDGMENT_BODY_EMPTY")

    def test_variants_are_stored_on_a_search_exposure_only(self):
        for kind, variants in (("search_exposure", None), ("search_exposure", -1), ("search_exposure", True),
                               ("interpretation", 3), ("priority", 0)):
            with self.subTest(kind=kind, variants=variants):
                self.assertEqual(self.code(kind=kind, variants=variants), "SEARCH_EXPOSURE_VARIANTS_MISSING")
        first = self.add("search_exposure", body="signal dates only", variants=0)
        second = self.add("search_exposure", body="Evaluated variants: 3\ngrid", variants=12,
                          supersedes=first["judgment_id"])
        again = self.add("search_exposure", body="Evaluated variants: 3\ngrid", variants=12,
                         supersedes=first["judgment_id"])
        self.assertEqual((again["judgment_id"], again["replayed"]), (second["judgment_id"], True))
        self.assertEqual(self.service.sql(self.profile, "SELECT variants, decision FROM judgment WHERE judgment_id = %s",
                                          (second["judgment_id"],)), [(12, None)])

    def test_a_decision_is_stored_on_a_priority_only(self):
        for kind, decision in (("interpretation", "approach_change"), ("recommendation", "line_decision"),
                               ("priority", "pivot")):
            with self.subTest(kind=kind, decision=decision):
                self.assertEqual(self.code(kind=kind, decision=decision), "DECISION_OPENING_INVALID")
        for kind, body in (("priority", "change of approach: chosen by the Agent"),
                           ("priority", "Line Decision. delegated"), ("priority", " Change of approach. chosen by the user"),
                           ("interpretation", "Change of approach. chosen by the Agent"),
                           ("priority", "Next priority (change of approach): wider legs; chosen by the Agent"),
                           ("priority", "Next priority: change-of-approach, wider legs; chosen by the user"),
                           ("priority", "Round 4 [Line decision] stop; the user delegated it")):
            with self.subTest(kind=kind, body=body):
                self.assertEqual(self.code(kind=kind, body=body), "DECISION_OPENING_INVALID")
        for kind, body in (("priority", "Priority after trial 6: exits first"),
                           ("interpretation", "Line of the decision rule held"),
                           ("interpretation", "Trial 7 held the edge; no change of approach.")):
            with self.subTest(accepted=body):
                self.assertIsNone(judgments.check_typed(kind, body, None, None))
        written = self.add("priority", body="Change of approach. Trials 1-5 undistinguished.", decision="approach_change")
        self.assertEqual(self.service.sql(self.profile, "SELECT variants, decision FROM judgment WHERE judgment_id = %s",
                                          (written["judgment_id"],)), [(None, "approach_change")])
        self.add("priority", body="Old line stopped; the user delegated the switch.", decision="line_decision")

    def test_the_schema_refuses_a_typed_field_on_the_wrong_kind(self):
        for kind, variants, decision in (("interpretation", 1, None), ("search_exposure", None, None),
                                         ("search_exposure", -1, None), ("search_exposure", 1, "line_decision"),
                                         ("recommendation", None, "approach_change")):
            with self.subTest(kind=kind, variants=variants, decision=decision), self.assertRaises(pymysql.MySQLError):
                self.service.sql(self.profile, "INSERT INTO judgment (kind, line_id, based_on_commit, body, variants, "
                                 "decision, op_id, created_at) VALUES (%s, %s, %s, 'x', %s, %s, %s, NOW())",
                                 (kind, self.line_id, self.head, variants, decision, f"check-{kind}-{variants}-{decision}"))

    def test_an_oversized_body_is_refused_with_the_cause_in_the_message(self):
        caught = refused(self.add, body="x" * 70_000)
        self.assertEqual(caught.code, "DOLT_SQL_ERROR")
        self.assertIn("too large for column", caught.message)
        self.assertLess(len(caught.message), 400)

    def test_a_recommendation_may_name_the_recommended_candidate_alone(self):
        subjects = [{"role": "recommended", "candidate": "a@1"}]
        written = self.add("recommendation", body="a alone", subjects=subjects)
        again = self.add("recommendation", body="a alone", subjects=subjects)
        self.assertEqual((again["judgment_id"], again["replayed"]), (written["judgment_id"], True))
        self.assertEqual(self.code(kind="recommendation", body="too old", subjects=subjects,
                                   based_on_commit=self.before_line), "COMMIT_BEFORE_LINE")
        self.assertEqual(self.code(kind="recommendation", body="no such",
                                   subjects=[{"role": "recommended", "candidate": "nobody@1"}]), "SUBJECT_UNKNOWN")
