"""Temporary ledgers over MCP: ledger_temp makes one in the service's own temporary directory, a tool's `ledger`
argument reads and writes it in place of the service's research ledger, and ledger_temp_stop stops and removes it.
If this fails, an Agent cannot try a source before the research ledger, or a call could name a ledger the service did
not make."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cli.main import COMMANDS, build_parser
from ledger import server
from mcp_service import ledgers, tools


class TemporaryLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        own = tempfile.TemporaryDirectory(prefix="mcp-", dir="/tmp")  # a Dolt socket path stays under 100 bytes
        self.addCleanup(own.cleanup)
        self.tmp = Path(own.name).resolve()
        for patcher in (patch.dict("os.environ", {"TMPDIR": str(self.tmp)}), patch.object(tempfile, "tempdir",
                                                                                          str(self.tmp))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.registry = tools.registry(COMMANDS, build_parser())

    def test_a_tool_reads_the_temporary_ledger_it_names_until_it_is_stopped(self) -> None:
        made, error = ledgers.make()
        self.assertFalse(error, made)
        name = made["ledger"]
        root = ledgers.root(name)
        self.addCleanup(lambda: server.stop_service(root / "s") if root.exists() else None)
        self.assertTrue(root.is_relative_to(self.tmp), root)  # the service's own directory, never a call's
        answer, error = tools.call(self.registry["ledger_sql"], {"query": "SELECT 1 AS one", "ledger": name},
                                   self.tmp, {"--ledger": "/nonexistent/research.json"})
        self.assertFalse(error, answer)
        self.assertEqual(ledgers.stop(name), {"ledger": name, "stopped": True, "removed": True})
        self.assertFalse(root.exists())
        answer, error = tools.call(self.registry["ledger_sql"], {"query": "SELECT 1", "ledger": name}, self.tmp)
        self.assertEqual((answer["code"], error), ("LEDGER_UNKNOWN", True))

    def test_only_a_ledger_this_service_made_can_be_named(self) -> None:
        tool = self.registry["research_status"]
        self.assertEqual(tool.schema["properties"]["ledger"], ledgers.ARGUMENT)
        for name in ("temp-0123abcd", "temp-0123abcd/../x", "research"):
            with self.subTest(name=name):
                answer, error = tools.call(tool, {"ledger": name}, self.tmp)
                self.assertTrue(error)
                self.assertIn(answer["code"], ("LEDGER_UNKNOWN", "USAGE_ERROR"))
        self.assertNotIn("ledger", self.registry["market_state"].schema["properties"])

    def test_past_the_limit_a_new_one_is_refused(self) -> None:
        with patch.object(ledgers, "running", return_value=ledgers.LIMIT):
            answer, error = ledgers.make()
        self.assertEqual((answer["code"], error), ("TEMP_LEDGER_LIMIT", True))


if __name__ == "__main__":
    unittest.main()
