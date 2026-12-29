"""Temporary ledgers over MCP: ledger_temp makes one in the service's own temporary directory, a tool's `ledger`
argument reads and writes it in place of the service's research ledger, and ledger_temp_stop stops and removes it.
If this fails, an Agent cannot try a source before the research ledger, or a call could name a ledger the service did
not make."""

from __future__ import annotations

import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from cli.main import COMMANDS, build_parser
from ledger import server
from mcp_service import ledgers, temporary, tools
from shared.errors import Refusal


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
        root = temporary.root(name)
        self.addCleanup(lambda: server.stop_service(root / "s") if root.exists() else None)
        self.assertTrue(root.is_relative_to(self.tmp), root)  # the service's own directory, never a call's
        answer, error = tools.call(self.registry["ledger_sql"], {"query": "SELECT 1 AS one", "ledger": name},
                                   self.tmp, {"--ledger": "/nonexistent/research.json"})
        self.assertFalse(error, answer)
        self.assertEqual(ledgers.stop(name), {"ledger": name, "stopped": True, "removed": True})
        self.assertFalse(root.exists())
        answer, error = tools.call(self.registry["ledger_sql"], {"query": "SELECT 1", "ledger": name}, self.tmp)
        self.assertEqual((answer["code"], error), ("TEMP_LEDGER_UNKNOWN", True))  # never a new installation

    def test_only_a_ledger_this_service_made_can_be_named(self) -> None:
        tool = self.registry["research_status"]
        self.assertEqual(tool.schema["properties"]["ledger"], temporary.ARGUMENT)
        for name in ("temp-0123abcd", "temp-0123abcd/../x", "research"):
            with self.subTest(name=name):
                answer, error = tools.call(tool, {"ledger": name}, self.tmp)
                self.assertTrue(error)
                self.assertIn(answer["code"], ("TEMP_LEDGER_UNKNOWN", "USAGE_ERROR"))
        self.assertNotIn("ledger", self.registry["market_state"].schema["properties"])

    def test_calls_at_once_start_no_more_than_the_limit(self) -> None:
        answers: list[tuple] = []
        threads = [threading.Thread(target=lambda: answers.append(ledgers.make())) for _ in range(ledgers.LIMIT + 1)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        made = [answer["ledger"] for answer, error in answers if not error]
        for name in made:
            self.addCleanup(lambda name=name: ledgers.stop(name) if (self.tmp / f"ledger-{name[5:]}").exists()
                            else None)
        self.assertEqual(len(made), ledgers.LIMIT, answers)
        refused, = (answer for answer, error in answers if error)
        self.assertEqual(refused["code"], "TEMP_LEDGER_LIMIT")
        for name in made:  # a forgotten one is ended by the name the refusal gives (#6605)
            self.assertIn(name, refused["message"])
        self.assertIn(refused["expected"].split("ledger=")[1][:13], made)
        # One whose service ended (an earlier run's, after a restart) is no longer named.
        server.stop_service(temporary.root(made[0]) / "s")
        with self.assertRaises(Refusal) as refused:
            temporary.root(made[0])
        self.assertEqual(refused.exception.code, "TEMP_LEDGER_UNKNOWN")
        shutil.rmtree(self.tmp / f"ledger-{made[0][5:]}")

    def test_past_the_limit_a_new_one_is_refused(self) -> None:
        with patch.object(ledgers, "running", return_value=["temp-0a1b2c3d", "temp-1a2b3c4d"]):
            answer, error = ledgers.make()
        self.assertEqual((answer["code"], error), ("TEMP_LEDGER_LIMIT", True))


if __name__ == "__main__":
    unittest.main()
