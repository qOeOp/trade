"""Candidates: source checks without execution, publication, lineage and exact reads."""

from __future__ import annotations

import hashlib
import unittest
from unittest.mock import patch

from ledger import db, strategies
from tests.ledger.dolt import BINARY, SKIP, SOURCE, Service, source
from cli.candidate_commands import HEADER_TEMPLATE, TEMPLATES
from tests.helpers import refused


class SourceCheckTests(unittest.TestCase):
    def code(self, data, entry) -> str:
        return refused(strategies.check_source, data, entry).code

    def test_a_source_parses_without_running(self):
        strategies.check_source(SOURCE, "Fixture")
        strategies.check_source(b"raise SystemExit(1)\nclass Fixture:\n    pass\n", "Fixture")

    def test_source_refusals(self):
        self.assertEqual(self.code(b"", "Fixture"), "SOURCE_SIZE")
        self.assertEqual(self.code("class Fixture: pass", "Fixture"), "SOURCE_SIZE")
        with patch.object(strategies, "MAX_SOURCE_BYTES", 10):
            self.assertEqual(self.code(SOURCE, "Fixture"), "SOURCE_SIZE")
        self.assertEqual(self.code(SOURCE, "not-a-name"), "ENTRY_CLASS_INVALID")
        self.assertEqual(self.code(b"def broken(:\n", "Fixture"), "SOURCE_SYNTAX")
        self.assertEqual(self.code(b"\xff\xfe", "Fixture"), "SOURCE_SYNTAX")
        # It names where: an Agent with only the MCP tools cannot run the parser itself.
        broken = refused(strategies.check_source, b"class Fixture:\n    pass\n" * 40 + b"def broken(self:\n", "Fixture")
        self.assertIn("at line 81, column", broken.message)
        self.assertIn("position 0", refused(strategies.check_source, b"\xff\xfe", "Fixture").message)
        self.assertEqual(self.code(SOURCE, "Missing"), "ENTRY_CLASS_NOT_UNIQUE")
        self.assertEqual(self.code(b"class A:\n  pass\nclass A:\n  pass\n", "A"), "ENTRY_CLASS_NOT_UNIQUE")
        self.assertEqual(self.code(b"def f():\n  class A:\n    pass\n", "A"), "ENTRY_CLASS_NOT_UNIQUE")


class DutyHeaderTests(unittest.TestCase):
    def code(self, data) -> str:
        return refused(strategies.check_header, data).code

    def test_a_header_of_the_27_duty_lines_passes(self):
        strategies.check_header(source("x"))
        written = source("x").replace(b"E2 fixture duty: default", b"E2 Portfolio exposure: not applicable")
        strategies.check_header(written.replace(b"A1 fixture duty: default", b"  A1 Investable: adopted"))

    def test_a_missing_line_or_stance_is_refused(self):
        self.assertEqual(self.code(SOURCE), "DUTY_HEADER_INVALID")
        self.assertEqual(self.code(source("x").replace(b"I2 fixture duty", b"Z2 fixture duty")), "DUTY_HEADER_INVALID")
        self.assertEqual(self.code(source("x").replace(b"G1 fixture duty: default", b"G1 fixture duty: maybe")),
                         "DUTY_HEADER_INVALID")
        self.assertEqual(self.code(source("x").replace(b"H2 fixture duty: default", b"H2 fixture duty: not applicable")),
                         "DUTY_HEADER_INVALID")

    def test_the_unfilled_header_template_is_refused(self):
        text = TEMPLATES.joinpath(HEADER_TEMPLATE).read_text(encoding="utf-8")
        header = text.split("```text\n", 1)[1].split("```", 1)[0]
        self.assertEqual(self.code((header + SOURCE.decode()).encode()), "DUTY_HEADER_INVALID")


class FakeConnection:
    def __init__(self, row):
        self.row = row

    def one(self, statement, params):
        return dict(self.row) if self.row else None


class ReadCandidateShapeTests(unittest.TestCase):
    def test_references_and_corrupt_rows_are_refused(self):
        for ref in ("x", "x@0", "x@-1", "x@01", "x@\u00b2", "@1", None):
            with self.subTest(ref=ref):
                caught = refused(strategies.read_candidate, FakeConnection(None), ref)
            self.assertEqual(caught.code, "BAD_REF")
        self.assertEqual(refused(strategies.read_candidate, FakeConnection(None), "x@1").code, "UNKNOWN_CANDIDATE")
        row = {"source": SOURCE + b"tampered", "source_sha256": hashlib.sha256(SOURCE).hexdigest()}
        self.assertEqual(refused(strategies.read_candidate, FakeConnection(row), "x@1").code, "LEDGER_CORRUPT")


@unittest.skipUnless(BINARY, SKIP)
class PublishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("candidates")

    def publish(self, data, strategy_id="rsi", **kwargs):
        description = kwargs.pop("description", "rule")
        return strategies.publish_candidate(self.profile, data, strategy_id, "Fixture", description, **kwargs)

    def code(self, *args, **kwargs) -> str:
        return refused(lambda: self.publish(*args, **kwargs)).code

    def test_roots_children_and_retries(self):
        root = self.publish(source("root"), "lineage")
        self.assertEqual((root["candidate"], root["replayed"]), ("lineage@1", False))
        self.assertEqual(root["source_sha256"], hashlib.sha256(source("root")).hexdigest())
        child = self.publish(source("child"), "lineage", parent="lineage@1", difference="tighter stop")
        self.assertEqual(child["candidate"], "lineage@2")
        again = self.publish(source("child"), "lineage", parent="lineage@1", difference="tighter stop")
        self.assertEqual((again["candidate"], again["replayed"], again["ledger_commit"]),
                         ("lineage@2", True, child["ledger_commit"]))
        with db.connect(self.profile, "reader") as reader:
            row = strategies.read_candidate(reader, "lineage@2")
        self.assertEqual((row["source"], row["parent_source_sha256"], row["difference"]),
                         (source("child"), root["source_sha256"], "tighter stop"))

    def test_publication_refusals(self):
        self.publish(source("taken"), "taken")
        self.assertEqual(self.code(source("taken"), "other"), "SOURCE_EXISTS")
        self.assertEqual(self.code(source("x"), "bad id"), "INVALID_ID")
        self.assertEqual(self.code(source("x"), description=" "), "NOTE_INVALID")
        self.assertEqual(self.code(source("x"), description="x" * 2001), "NOTE_INVALID")
        self.assertEqual(self.code(source("x"), parent="taken@1", difference=""), "NOTE_INVALID")
        self.assertEqual(self.code(source("x"), parent="taken@1"), "LINEAGE_INCOMPLETE")
        self.assertEqual(self.code(source("x"), difference="why"), "LINEAGE_INCOMPLETE")
        self.assertEqual(self.code(source("x"), parent="taken", difference="why"), "BAD_REF")
        self.assertEqual(self.code(source("x"), parent="taken@9", difference="why"), "UNKNOWN_CANDIDATE")
        self.assertEqual(self.code(b"", "x"), "SOURCE_SIZE")
        self.assertEqual(self.code(SOURCE, "x"), "DUTY_HEADER_INVALID")
        caught = refused(self.publish, source("x").replace(b"on_load", b"on_restore"), "x")
        self.assertEqual((caught.code, caught.write_status, caught.missing),
                         ("PAPER_RECOVERY_UNDECLARED", "not_written", ("on_load",)))
        self.assertEqual(self.service.sql(self.profile, "SELECT COUNT(*) FROM candidate WHERE strategy_id = 'x'"),
                         [(0,)])

    def test_an_operation_id_never_returns_another_candidate(self):
        first = self.publish(source("op owner"), "owner", op_id="publish:fixed")
        self.assertEqual(refused(self.publish, source("op thief"), "thief",
                                 op_id="publish:fixed").code, "OP_ID_CONFLICT")
        for changed in ({"description": "another rule"},  # every stored field of the request counts (#4843)
                        {"parent": first["candidate"], "difference": "why"}):
            with self.subTest(changed=changed):
                self.assertEqual(self.code(source("op owner"), "owner", op_id="publish:fixed", **changed),
                                 "OP_ID_CONFLICT")
        again = self.publish(source("op owner"), "owner", op_id="publish:fixed")
        self.assertEqual((again["candidate"], again["replayed"]), (first["candidate"], True))
