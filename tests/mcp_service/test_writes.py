"""The MCP write tools on a real ledger, through the research writer's service file the ledger service writes for mcp
(ledger.service.write_researchers): a write lands in the ledger, and a new path a command makes is made in the
workspace. If this fails, the Agent's writes through the service are refused, or what they export lies where the
Agent cannot read it."""

from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from cli.main import COMMANDS, build_parser
from ledger import server, service as ledger_service
from mcp_service import tools
from tests.helpers import scratch, tempdir
from tests.ledger.dolt import BINARY, SKIP, Service


@unittest.skipUnless(BINARY, SKIP)
class ResearchWriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.ledger = cls.service.ledger("mcp")

    def setUp(self):
        self.root = Path(os.path.realpath(tempdir(self.addCleanup, prefix="mw-", dir=scratch())))
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        researchers = self.root / "researchers"
        config = server.service_config(self.ledger.service_root)
        with patch.object(ledger_service, "LEDGER", self.ledger.database):  # the test ledger's database name
            ledger_service.write_researchers(researchers, config)
        self.assertNotIn("root_password", json.loads((researchers / "service.json").read_text(encoding="utf-8")))
        profile = self.root / "research.json"
        profile.write_text(json.dumps({"name": "research", "holds": "research", "kind": None,
                                       "database": self.ledger.database, "service": str(researchers)}),
                           encoding="utf-8")
        self.profiles = {"--ledger": str(profile)}
        self.registry = tools.registry(COMMANDS, build_parser())

    def call(self, name: str, arguments: dict) -> dict:
        answer, error = tools.call(self.registry[name], arguments, self.workspace, self.profiles)
        self.assertFalse(error, answer)
        return answer

    def test_a_bundle_written_from_the_workspace_is_exported_into_it(self):
        (self.workspace / "notes").mkdir()
        (self.workspace / "notes" / "finding.md").write_text("the spread widens at the open\n", encoding="utf-8")
        added = self.call("evidence_add", {"bundle": "mcp-finding", "files": ["notes/finding.md"],
                                           "note": "from the MCP service"})
        self.assertEqual(added["write_status"], "written")
        stored = self.service.sql(self.ledger, "SELECT bundle FROM evidence_bundle WHERE bundle = 'mcp-finding'")
        self.assertEqual(stored, [("mcp-finding",)])
        exported = self.call("evidence_export", {"bundle": "mcp-finding", "output": "exports/finding"})
        target = Path(exported["path"])
        self.assertEqual(target, self.workspace / "exports" / "finding")
        self.assertEqual((target / "finding.md").read_text(encoding="utf-8"), "the spread widens at the open\n")
        self.assertEqual((target / "note.md").read_text(encoding="utf-8"), "from the MCP service")
        self.assertEqual(sorted(path.name for path in self.workspace.iterdir()), ["exports", "notes"],
                         "the note's working copy is removed")


if __name__ == "__main__":
    unittest.main()
