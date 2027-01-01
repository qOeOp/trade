"""The read-only viewers: source_read and source_search serve the product's git-tracked files and the Nautilus
package's stubs and nothing else, and run_files lists and reads a failed replay's kept directory without following a
link. If this fails, an Agent over MCP cannot check a native call against the pinned engine or read why a replay
failed, or a call could read a file the service never meant to show (an env file, a ledger's service file)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import anyio
import mcp

from mcp_service import server, tools, viewers
from shared.errors import Refusal


class SourceTests(unittest.TestCase):
    def test_a_product_file_and_a_nautilus_stub_are_read_by_lines(self) -> None:
        found = viewers.read({"path": "engine/run.py", "offset": 2, "limit": 3})
        every = (tools.ROOT / "engine/run.py").read_text().splitlines()
        self.assertEqual((found["lines"], found["total_lines"]), (every[1:4], len(every)))
        stub = sorted(name for name in viewers.package() if name.endswith(".pyi"))[0]
        self.assertEqual(viewers.read({"path": stub})["path"], stub)

    def test_only_tracked_product_files_and_the_package_are_served(self) -> None:
        for name in (".venv/pyvenv.cfg", ".env", "../etc/passwd", "/etc/passwd", "engine/../.git/config",
                     "nautilus_trader/../../pyvenv.cfg", "engine"):
            with self.subTest(name=name), self.assertRaises(Refusal) as refused:
                viewers.read({"path": name})
            self.assertEqual(refused.exception.code, "USAGE_ERROR")

    def test_a_search_finds_matches_in_the_product_and_the_stubs_and_stops_at_its_limit(self) -> None:
        found = viewers.search({"pattern": r"^def ", "path": "engine/run.py"})
        self.assertTrue(found["matches"])
        self.assertEqual({match["path"] for match in found["matches"]}, {"engine/run.py"})
        stubs = viewers.search({"pattern": r"def ", "path": "nautilus_trader"})
        self.assertTrue(all(match["path"].startswith("nautilus_trader/") for match in stubs["matches"]))
        self.assertTrue(stubs["truncated"])
        self.assertEqual(len(stubs["matches"]), viewers.MATCHES)
        with self.assertRaises(Refusal):
            viewers.search({"pattern": "("})

    def test_a_slow_pattern_is_stopped_and_stalls_nothing_else(self) -> None:
        slow = (sys.executable, "-c", "import time; time.sleep(30)")  # a pattern Python matches for minutes
        with patch.object(tools, "TIMEOUT_SECONDS", 1), patch.object(viewers, "SEARCH", slow), \
                self.assertRaises(Refusal) as refused:
            viewers.search({"pattern": "x", "path": "engine/run.py"})
        self.assertEqual(refused.exception.code, "TOOL_TIMEOUT")


def served(name: str, arguments: dict) -> dict:
    """The answer of one viewer through the server, as an Agent gets it (#6007)."""
    async def session():
        async with mcp.Client(server.build(Path(tempfile.gettempdir()))) as client:
            return await client.call_tool(name, arguments)
    result = anyio.run(session)
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


class ServerTests(unittest.TestCase):
    def test_a_file_is_read_from_its_first_line_and_a_match_names_its_line(self) -> None:
        every = (tools.ROOT / "engine/run.py").read_text().splitlines()
        found = served("source_read", {"path": "engine/run.py", "limit": 2.0})  # an integer to jsonschema (#6605)
        self.assertEqual((found["offset"], found["lines"]), (1, every[:2]))
        matches = served("source_search", {"pattern": "^import ", "path": "engine/run.py"})
        self.assertEqual([(match["line"], match["text"]) for match in matches["matches"]],
                         [(number, line) for number, line in enumerate(every, 1) if line.startswith("import ")])


class RunFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        own = tempfile.TemporaryDirectory()
        self.addCleanup(own.cleanup)
        self.tmp = Path(own.name)
        patcher = patch.object(tempfile, "tempdir", str(self.tmp))
        patcher.start()
        self.addCleanup(patcher.stop)
        kept = self.tmp / "replay-run-abc_1"
        (kept / "stages").mkdir(parents=True)
        (kept / "stages" / "run.stderr").write_text("one\ntwo\nthree\n")
        (kept / "failure.json").write_text("{}\n")
        secret = self.tmp / "ledger-0123abcd"
        secret.mkdir()
        (secret / "service.json").write_text("secret\n")
        os.symlink(secret / "service.json", kept / "link")
        os.symlink(secret, kept / "linked")

    def test_the_kept_files_are_listed_and_read(self) -> None:
        listed = served("run_files", {"directory": "replay-run-abc_1"})
        self.assertFalse(listed["truncated"])
        self.assertEqual(listed["files"], [{"path": "failure.json", "bytes": 3},
                                           {"path": "stages/run.stderr", "bytes": 14}])
        found = viewers.files({"directory": "replay-run-abc_1", "path": "stages/run.stderr", "offset": 2})
        self.assertEqual((found["lines"], found["total_lines"]), (["two", "three"], 3))

    def test_no_link_is_followed_and_no_other_directory_is_named(self) -> None:
        for path in ("link", "linked/service.json", "../ledger-0123abcd/service.json", "stages", "a\0b"):
            with self.subTest(path=path), self.assertRaises(Refusal) as refused:
                viewers.files({"directory": "replay-run-abc_1", "path": path})
            self.assertEqual(refused.exception.code, "USAGE_ERROR")
        os.mkfifo(self.tmp / "replay-run-abc_1" / "pipe")  # a stage can make one: the read must not wait on it
        with self.assertRaises(Refusal):
            viewers.files({"directory": "replay-run-abc_1", "path": "pipe"})
        os.symlink(self.tmp / "ledger-0123abcd", self.tmp / "replay-run-planted")
        for directory, code in (("replay-run-planted", "DIRECTORY_NOT_FOUND"), ("replay-run-none", "DIRECTORY_NOT_FOUND"),
                                ("ledger-0123abcd", "USAGE_ERROR")):
            with self.subTest(directory=directory), self.assertRaises(Refusal) as refused:
                viewers.files({"directory": directory})
            self.assertEqual(refused.exception.code, code)


if __name__ == "__main__":
    unittest.main()
