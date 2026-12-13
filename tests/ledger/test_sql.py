"""If this fails, `ledger sql` lets the reader reach a server file or hold a named lock the ledger's writers wait on
(`ledger publish`, `ledger sync`), or refuses a read the server lexes as one read statement."""

from __future__ import annotations

import unittest

from ledger import sql
from tests.helpers import refused


class CheckTests(unittest.TestCase):
    def test_locks_and_server_files_are_refused_also_through_a_called_quoted_name(self):
        for query in ("SELECT GET_LOCK('ledger/publish', 0)", "SELECT `GET_LOCK`('x', 0)",
                      "SELECT `get_lock` /* gap */ ('x', 0)", "SELECT `LOAD_FILE`('/etc/hosts')",
                      "SELECT 1 FROM ledger_schema WHERE version = get_lock('x', 0)"):
            with self.subTest(query=query):
                self.assertEqual(refused(sql.check, query).code, "WRITE_VIA_SQL")

    def test_a_write_led_by_a_read_word_is_refused(self):
        for query in ("WITH x AS (SELECT 1) DELETE FROM candidate", "WITH x AS (SELECT 1) UPDATE candidate SET a = 1",
                      "EXPLAIN ANALYZE DELETE FROM candidate", "DESCRIBE INSERT INTO candidate VALUES (1)",
                      "SELECT * FROM candidate FOR UPDATE"):
            with self.subTest(query=query):
                self.assertEqual(refused(sql.check, query).code, "WRITE_VIA_SQL")
        self.assertEqual(sql.check("SELECT `update`, 'DELETE' FROM candidate")[0], "SELECT")

    def test_a_quoted_name_that_is_not_called_and_text_in_strings_and_comments_hide_nothing(self):
        for query in ("SELECT 1 AS `get_lock`", "SELECT 'GET_LOCK(1)' AS a", "SELECT 1 -- GET_LOCK('x', 0)",
                      "SELECT 2 --1; DELETE FROM candidate"):  # Dolt takes `--1` as a comment too (measured)
            with self.subTest(query=query):
                self.assertEqual(sql.check(query)[0], "SELECT")


if __name__ == "__main__":
    unittest.main()
