"""If this fails, `ledger sql` lets the reader hold a named lock the ledger's writers wait on (`ledger publish`, `ledger sync`), or
the reader account on a pinned revision can write, call a Dolt procedure, set a global or run a second statement, which the check now leaves to the server (ceremony audit D4; server files: the `ledger sql` command test)."""

from __future__ import annotations

import contextlib
import re
import time
import unittest

import pymysql

from ledger import db, sql
from tests.helpers import refused
from tests.ledger.dolt import BINARY, SKIP, Service


class CheckTests(unittest.TestCase):
    def test_the_first_word_names_a_read(self):
        for query in ("SELECT 1", "  -- why\n(SELECT 1)", "/* note */ WITH x AS (SELECT 1) SELECT * FROM x",
                      "# line\nshow tables", "EXPLAIN SELECT 1", "SELECT 1;", "SELECT 1; SELECT 2",
                      "SELECT 'INTO OUTFILE' AS `load_file`", "SELECT 1 /*!, (SELECT 2) */", "SELECT '/*!' AS a"):
            with self.subTest(query=query):
                self.assertIn(sql.check(query), sql.READ_FIRST)
        for query in ("DELETE FROM candidate", "CALL DOLT_GC()", "SET PERSIST max_connections = 1", "", "  ", "(1)",
                      "/* unclosed SELECT 1", "-- SELECT 1", "/*!SET PERSIST max_connections = */ (SELECT 7)"):
            with self.subTest(query=query):
                self.assertEqual(refused(sql.check, query).code, "WRITE_VIA_SQL")

    def test_comments_full_of_dashes_are_read_at_once(self):
        for query in ("--" * 40, "-- " + "-" * 80 + "\n1", "-" * 80 + "\n'x'", "/*" + "*/ /*" * 2000):
            with self.subTest(query=query[:20]):
                started = time.monotonic()
                self.assertEqual(refused(sql.check, query).code, "WRITE_VIA_SQL")
                self.assertLess(time.monotonic() - started, 1)

    def test_a_named_lock_is_refused_anywhere(self):
        for query in ("SELECT GET_LOCK('ledger/publish', 0)", "SELECT `GET_LOCK`('x', 0)",
                      "SELECT `get_lock` /* gap */ ('x', 0)", "SELECT 1 FROM ledger_schema WHERE version = get_lock('x', 0)"):
            with self.subTest(query=query):
                self.assertEqual(refused(sql.check, query).code, "WRITE_VIA_SQL")


# A refusal for want of a privilege, or because the pinned revision cannot change, not some other failure.
DENIED_CODES = (1044, 1142, 1143, 1227, 1370)
DENIED = re.compile(r"denied|privilege|read.only", re.I)


@unittest.skipUnless(BINARY, SKIP)
class ReaderBoundaryTests(unittest.TestCase):
    """What the check no longer refuses, measured on the pinned Dolt with the reader account on a pinned revision."""

    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("reader")
        # A remote and a backup the reader could push to, so a refusal is not just a missing target.
        cls.remote, cls.backup = cls.service.root / "remote", cls.service.root / "backup"
        for directory in (cls.remote, cls.backup):
            directory.mkdir()
        cls.service.sql(cls.profile, "CALL DOLT_REMOTE('add', 'origin', %s)", (f"file://{cls.remote}",))
        cls.service.sql(cls.profile, "CALL DOLT_BACKUP('add', 'b', %s)", (f"file://{cls.backup}",))

    def state(self) -> tuple:
        return tuple(self.service.sql(self.profile, statement) for statement in (
            "SELECT DOLT_HASHOF('HEAD')", "SELECT version FROM ledger_schema",
            "SELECT name FROM dolt_branches ORDER BY name", "SELECT tag_name FROM dolt_tags ORDER BY tag_name",
            "SELECT name FROM dolt_remotes ORDER BY name",
            "SELECT @@GLOBAL.max_connections, @@GLOBAL.read_only, @@GLOBAL.dolt_transaction_commit",
            "SHOW DATABASES")) + (sorted(self.remote.iterdir()), sorted(self.backup.iterdir()))

    def test_the_reader_is_refused_every_dolt_procedure_and_write(self):
        before = self.state()
        for statement in (
                "CALL DOLT_GC()", "CALL DOLT_GC('--shallow')", "CALL DOLT_PUSH('origin', 'main')",
                "CALL DOLT_PUSH('--force', 'origin', 'main')", "CALL DOLT_FETCH('origin')", "CALL DOLT_PULL('origin')",
                f"CALL DOLT_CLONE('file://{self.remote}', 'reader_clone')", "CALL DOLT_BACKUP('sync', 'b')",
                "CALL DOLT_BACKUP('remove', 'b')", "CALL DOLT_COMMIT('--allow-empty', '-m', 'x')",
                "CALL DOLT_BRANCH('x')", "CALL DOLT_TAG('t')", "CALL DOLT_CHECKOUT('-b', 'y')", "CALL DOLT_MERGE('main')",
                "CALL DOLT_REMOTE('add', 'r', 'file:///tmp/reader-remote')", "CALL DOLT_RESET('--hard', 'HEAD~1')",
                "CALL DOLT_UNDROP('x')", "CALL DOLT_PURGE_DROPPED_DATABASES()",
                "WITH x AS (SELECT 1) DELETE FROM ledger_schema",
                "WITH x AS (SELECT 1) UPDATE ledger_schema SET version = version + 1",
                "SET GLOBAL max_connections = 7", "SET PERSIST dolt_transaction_commit = 1",
                "/*!SET PERSIST max_connections = */ (SELECT 7)", "/*!SET GLOBAL max_connections = */ (SELECT 7)",
                "/*!80000 SET GLOBAL read_only = */ (SELECT 1)"):
            with self.subTest(statement=statement), db.read_as_of(self.profile) as conn, conn.raw.cursor() as cursor:
                with self.assertRaises(pymysql.MySQLError) as raised:
                    cursor.execute(statement)
                code, message = raised.exception.args[0], str(raised.exception.args[-1])
                self.assertTrue(code in DENIED_CODES or DENIED.search(message), (code, message))
        with db.read_as_of(self.profile) as conn, conn.raw.cursor() as cursor, self.assertRaises(pymysql.MySQLError):
            cursor.execute("EXPLAIN ANALYZE DELETE FROM ledger_schema")  # Dolt 2.7.2 does not parse it at all
        self.assertEqual(self.state(), before, "nothing changed: head, rows, branches, tags, remotes, globals, databases, pushed files")

    def test_a_second_statement_does_not_run(self):
        with db.read_as_of(self.profile) as conn, conn.raw.cursor() as cursor:
            with contextlib.suppress(pymysql.MySQLError):
                cursor.execute("SELECT 1; SET @second = 1")
            cursor.execute("SELECT @second")
            self.assertEqual(cursor.fetchall(), ((None,),))


if __name__ == "__main__":
    unittest.main()
