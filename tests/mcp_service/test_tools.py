"""The MCP tools: each listed product command is one tool whose schema is its own options, a call runs the command
line and answers its JSON, a refusal stays the product's refusal, and a path names a file in the workspace only. If
this fails, an Agent calling the service would get a tool that does not match the command, an answer the command line
would not give, or a tool that reads or makes a file outside the workspace."""

from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import anyio
import mcp
import uvicorn

from cli.main import COMMANDS, build_parser
from mcp_service import server, tools


WINDOW = {"start": "2026-01-01", "end": "2026-01-02"}


def registry() -> dict[str, tools.Tool]:
    return tools.registry(COMMANDS, build_parser())


class RegistryTests(unittest.TestCase):
    def test_every_listed_command_is_one_tool(self) -> None:
        found = {(tool.noun, tool.verb) for tool in registry().values()}
        self.assertEqual(found, {*tools.READ_ONLY, *tools.WRITES})
        self.assertEqual({(tool.noun, tool.verb) for tool in registry().values() if tool.writes}, set(tools.WRITES))

    def test_a_read_only_tool_takes_no_path(self) -> None:
        for tool in registry().values():
            if not tool.writes:
                for action in tool.actions:
                    self.assertFalse(tools.PATHS.intersection(action.option_strings), (tool.name, action.dest))
        self.assertNotIn("output", registry()["market_bars"].schema["properties"])

    def test_a_tool_takes_no_withheld_option(self) -> None:
        for tool in registry().values():
            for action in tool.actions:
                self.assertFalse(tools.WITHHELD.intersection(action.option_strings), (tool.name, action.dest))

    def test_the_schema_follows_the_command_options(self) -> None:
        tool = registry()["market_bars"]
        self.assertFalse(tool.schema["additionalProperties"])
        for action in tool.actions:
            self.assertIn(action.dest, tool.schema["properties"])
        self.assertEqual(sorted(tool.schema["required"]),
                         sorted(action.dest for action in tool.actions if action.required))

    def test_an_unknown_command_in_the_list_is_refused_at_start(self) -> None:
        with patch.object(tools, "READ_ONLY", (*tools.READ_ONLY, ("line", "nonexistent"))):
            with self.assertRaises(RuntimeError):
                registry()


class ArgvTests(unittest.TestCase):
    def test_a_value_is_one_word(self) -> None:
        tool, option = next((tool, action) for tool in registry().values() for action in tool.actions
                            if action.option_strings and action.type is int and not tool.schema["required"])
        line = tools.argv(tool, {option.dest: 3})
        self.assertEqual(line, [tool.noun, tool.verb, f"{option.option_strings[-1]}=3"])

    def test_a_list_value_cannot_become_an_option(self) -> None:
        tool = registry()["market_coverage"]
        with self.assertRaises(tools.jsonschema.ValidationError):
            tools.argv(tool, {"symbols": ["BTCUSDT", "--market=/etc/passwd"], **WINDOW})
        self.assertEqual(tools.argv(tool, {"symbols": ["BTCUSDT", "ETHUSDT"], **WINDOW}),
                         ["market", "coverage", "--symbols", "BTCUSDT", "ETHUSDT", "--start=2026-01-01",
                          "--end=2026-01-02"])

    def test_a_positional_value_cannot_become_an_option(self) -> None:
        tool = registry()["ledger_sql"]
        for query in ("--help", "--", "--ledger=x.json"):
            with self.assertRaises(tools.jsonschema.ValidationError, msg=query):
                tools.argv(tool, {"query": query})
        self.assertEqual(tools.argv(tool, {"query": "SELECT 1"}), ["ledger", "sql", "SELECT 1"])

    def test_an_option_value_stays_one_word(self) -> None:
        tool = registry()["research_status"]
        self.assertEqual(tools.argv(tool, {"line": "-x"}), ["research", "status", "--line=-x"])

    def test_a_flag_is_given_only_when_true(self) -> None:
        tool = registry()["line_list"]
        self.assertEqual(tools.argv(tool, {"all": True, "full": False}), ["line", "list", "--all"])

    def test_a_count_is_a_whole_number_of_at_least_one(self) -> None:
        tool = registry()["market_bars"]
        self.assertEqual(tool.schema["properties"]["limit"]["type"], "integer")
        with self.assertRaises(tools.jsonschema.ValidationError):
            tools.argv(tool, {"symbol": "BTCUSDT", "limit": 0, **self.required(tool, "symbol", "limit")})

    @staticmethod
    def required(tool: tools.Tool, *given: str) -> dict[str, str]:
        return {name: "x" for name in tool.schema["required"] if name not in given}

    def test_no_tool_takes_a_service_path(self) -> None:
        for name in ("replay_report", "market_coverage", "research_graph"):
            properties = registry()[name].schema["properties"]
            for withheld in ("reproduction", "lifecycle_bundle", "workers", "directory", "ledger", "market"):
                self.assertNotIn(withheld, properties, name)

    def test_the_service_names_the_profiles_on_the_commands_that_take_them(self) -> None:
        service = {"--ledger": "/run/research.json", "--market": "/run/market.json"}
        self.assertEqual(tools.argv(registry()["market_state"], {}, service),
                         ["market", "state", "--market=/run/market.json"])
        self.assertEqual(tools.argv(registry()["candidate_list"], {}, service),
                         ["candidate", "list", "--ledger=/run/research.json"])
        self.assertEqual(tools.argv(registry()["research_history"], {"line": "a"}, service),
                         ["research", "history", "--ledger=/run/research.json", "--market=/run/market.json",
                          "--line=a"])

    def test_an_argument_outside_the_schema_is_a_usage_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as workspace:
            answer, error = tools.call(registry()["candidate_list"], {"not_an_option": 1}, Path(workspace))
        self.assertTrue(error)
        self.assertEqual(answer["code"], "USAGE_ERROR")
        self.assertIn("next_actions", answer)


class WorkspacePathTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(os.path.realpath(directory.name))
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()

    def argv(self, name: str, arguments: dict) -> list[str]:
        return tools.argv(registry()[name], arguments, None, self.workspace)

    def test_a_relative_path_is_taken_from_the_workspace(self) -> None:
        line = self.argv("judgment_add", {"kind": "x", "line": "a", "based_on": "b", "body": "notes/j.md"})
        self.assertIn(f"--body={self.workspace / 'notes/j.md'}", line)
        line = self.argv("candidate_new", {"output": str(self.workspace / "c1"), "strategy_id": "s"})
        self.assertIn(f"--output={self.workspace / 'c1'}", line)

    def test_a_path_outside_the_workspace_is_refused(self) -> None:
        (self.root / "secret").write_text("x")
        (self.workspace / "link").symlink_to(self.root / "secret")
        (self.workspace / "out").symlink_to(self.root)
        for body in (str(self.root / "secret"), "../secret", "link", "out/secret", "/etc/passwd", ".", "",
                     str(self.workspace)):
            with self.assertRaises(tools.Refusal, msg=body) as refused:
                self.argv("judgment_add", {"kind": "x", "line": "a", "based_on": "b", "body": body})
            self.assertEqual(refused.exception.code, "USAGE_ERROR")

    def test_a_refused_path_is_an_error_result_and_runs_nothing(self) -> None:
        with patch.object(tools, "_run", side_effect=AssertionError("ran")):
            answer, error = tools.call(registry()["line_close"], {"line": "a", "summary": "/etc/passwd"},
                                       self.workspace)
        self.assertTrue(error)
        self.assertEqual(answer["code"], "USAGE_ERROR")

    def test_a_repeated_option_is_given_once_per_item(self) -> None:
        line = self.argv("evidence_add", {"bundle": "b", "files": ["a.txt", "b.txt"]})
        self.assertEqual(line[-2:], [f"--file={self.workspace / 'a.txt'}", f"--file={self.workspace / 'b.txt'}"])
        with self.assertRaises(tools.Refusal):
            self.argv("evidence_add", {"bundle": "b", "files": ["a.txt", "../b.txt"]})

    def test_every_path_option_is_held_to_the_workspace(self) -> None:
        for tool in registry().values():
            for action in tool.actions:
                if tools.PATHS.intersection(action.option_strings):
                    self.assertIn("in the workspace", tool.schema["properties"][action.dest]["description"])

    def test_a_write_makes_its_temporary_paths_in_the_workspace(self) -> None:
        script = "import json, tempfile; print(json.dumps({'tmp': tempfile.gettempdir()}))"
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]):
            answer, error = tools.call(registry()["line_targets"], {"max_drawdown": "1", "annual_return": "1"},
                                       self.workspace)
            self.assertFalse(error)
            self.assertEqual(Path(answer["tmp"]).resolve(), self.workspace)
            answer, _ = tools.call(registry()["candidate_list"], {}, self.workspace)
            self.assertNotEqual(Path(answer["tmp"]).resolve(), self.workspace, "a read changes no workspace file")

    def stage(self, value: str) -> Path:
        staging = self.root / "staging"
        staging.mkdir(exist_ok=True)
        line = tools.argv(registry()["judgment_add"], {"kind": "x", "line": "a", "based_on": "b", "body": value},
                          None, self.workspace, staging)
        staged = Path(next(item for item in line if item.startswith("--body=")).removeprefix("--body="))
        self.assertTrue(staged.is_relative_to(staging), staged)
        return staged

    def test_a_command_reads_a_copy_of_its_input_outside_the_workspace(self) -> None:
        (self.workspace / "d").mkdir()
        (self.workspace / "d" / "body.md").write_text("a judgment\n")
        staged = self.stage("d/body.md")
        self.assertEqual(staged.name, "body.md")
        self.assertEqual(staged.read_text(), "a judgment\n")

    def test_a_link_swapped_in_after_the_check_is_not_followed(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "service.json").write_text("the writer's password")
        (self.workspace / "d").mkdir()
        (self.workspace / "d" / "service.json").write_text("mine")
        checked = tools._in_workspace("d/service.json", self.workspace, registry()["judgment_add"].actions[0])
        (self.workspace / "d" / "service.json").unlink()
        (self.workspace / "d").rmdir()
        (self.workspace / "d").symlink_to(outside)  # the Agent's swap, between the check and the read
        action = next(action for action in registry()["judgment_add"].actions if action.dest == "body")
        with self.assertRaises(tools.Refusal) as refused:
            tools._copy_in(checked, self.workspace, self.root, action)
        self.assertEqual(refused.exception.code, "USAGE_ERROR")
        (self.workspace / "d").unlink()
        (self.workspace / "e").mkdir()
        (self.workspace / "e" / "body.md").symlink_to(outside / "service.json")
        checked = str(self.workspace / "e" / "body.md")  # as if the file itself was swapped for a link
        with self.assertRaises(tools.Refusal):
            tools._copy_in(checked, self.workspace, self.root, action)

    def test_an_input_that_is_no_regular_file_is_refused_without_waiting(self) -> None:
        os.mkfifo(self.workspace / "pipe")
        (self.workspace / "dir").mkdir()
        for value in ("pipe", "dir", "missing.md"):
            with self.assertRaises(tools.Refusal, msg=value):
                self.stage(value)

    def test_an_input_over_the_limit_is_refused(self) -> None:
        (self.workspace / "big.md").write_bytes(b"x" * 11)
        with patch.object(tools, "INPUT_BYTES", 10), self.assertRaises(tools.Refusal):
            self.stage("big.md")

    def test_a_call_removes_its_copies(self) -> None:
        (self.workspace / "s.md").write_text("summary")
        script = "import json, sys; print(json.dumps({'argv': sys.argv[1:]}))"
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            answer, error = tools.call(registry()["line_close"], {"line": "a", "summary": "s.md"}, self.workspace)
        self.assertFalse(error, answer)
        staged = Path(next(item for item in answer["argv"] if item.startswith("--summary=")).removeprefix("--summary="))
        self.assertFalse(staged.is_relative_to(self.workspace), staged)
        self.assertFalse(staged.exists(), "the copy outlived the call")


class CallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        patcher = patch.dict(os.environ, {"TRADE_LEDGER_HOME": self.home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_refusal_is_the_command_lines_own(self) -> None:
        printed = subprocess.run([sys.executable, "-m", "cli.main", "candidate", "list"], capture_output=True,
                                 text=True, check=False)
        answer, error = tools.call(registry()["candidate_list"], {}, Path(self.home.name))
        self.assertTrue(error)
        self.assertEqual(answer, json.loads(printed.stdout or printed.stderr))

    def test_a_result_is_answered_and_a_refusal_wins_over_exit_zero_stderr(self) -> None:
        tool = registry()["market_state"]
        cases = (("print('{\"ok\": 1}')", ({"ok": 1}, False)),
                 ("import sys; print('{\"code\": \"X\"}', file=sys.stderr); sys.exit(1)", ({"code": "X"}, True)),
                 ("import sys; print('{\"code\": \"X\"}'); sys.exit(1)", ({"code": "X"}, True)))
        for script, expected in cases:
            with patch.object(tools, "command", lambda line, script=script: [sys.executable, "-c", script]):
                self.assertEqual(tools.call(tool, {}, Path(self.home.name)), expected, script)

    def test_a_result_without_json_fails(self) -> None:
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", "print('hello')"]):
            answer, error = tools.call(registry()["market_state"], {}, Path(self.home.name))
        self.assertTrue(error)
        self.assertEqual(answer["code"], "TOOL_FAILED")

    def test_a_timeout_stops_the_command_and_what_it_started(self) -> None:
        marker = Path(self.home.name) / "child-alive"
        script = ("import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', "
                  f"'import time, pathlib; time.sleep(3); pathlib.Path({json.dumps(str(marker))}).touch()']); time.sleep(30)")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]), \
                patch.object(tools, "TIMEOUT_SECONDS", 1):
            answer, error = tools.call(registry()["market_state"], {}, Path(self.home.name))
        self.assertTrue(error)
        self.assertEqual(answer["code"], "TOOL_TIMEOUT")
        time.sleep(4)
        self.assertFalse(marker.exists(), "the command's own child outlived the timeout")

    def test_a_large_result_is_not_written_through_a_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as workspace, tempfile.TemporaryDirectory() as elsewhere, \
                patch.object(tools, "INLINE_BYTES", 10):
            (Path(workspace) / "outputs").symlink_to(elsewhere)
            with patch.object(tools, "command", lambda line: [sys.executable, "-c", "print('[1, 2, 3, 4, 5, 6]')"]):
                answer, error = tools.call(registry()["market_state"], {}, Path(workspace))
            self.assertEqual(list(Path(elsewhere).iterdir()), [])
        self.assertTrue(error)
        self.assertEqual(answer["code"], "TOOL_FAILED")

    def test_an_oversized_answer_is_stopped(self) -> None:
        script = "import sys, time; sys.stdout.write('x' * 4096); sys.stdout.flush(); time.sleep(30)"
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]), \
                patch.object(tools, "RESULT_BYTES", 1024):
            started = time.monotonic()
            answer, error = tools.call(registry()["market_state"], {}, Path(self.home.name))
        self.assertTrue(error)
        self.assertEqual(answer["code"], "TOOL_FAILED")
        self.assertLess(time.monotonic() - started, 10, "the command ran on past its limit")

    def test_a_value_the_command_line_cannot_carry_is_a_usage_refusal(self) -> None:
        answer, error = tools.call(registry()["research_status"], {"line": "a\x00b"}, Path(self.home.name))
        self.assertTrue(error)
        self.assertEqual(answer["code"], "USAGE_ERROR")

    def test_a_large_result_is_not_written_over_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as workspace, patch.object(tools, "INLINE_BYTES", 10):
            (Path(workspace) / "outputs").write_text("mine", encoding="utf-8")
            with patch.object(tools, "command", lambda line: [sys.executable, "-c", "print('[1, 2, 3, 4, 5, 6]')"]):
                answer, error = tools.call(registry()["market_state"], {}, Path(workspace))
            self.assertEqual((Path(workspace) / "outputs").read_text(encoding="utf-8"), "mine")
        self.assertTrue(error)
        self.assertEqual(answer["code"], "TOOL_FAILED")

    def test_a_large_result_goes_to_the_workspace(self) -> None:
        result = {"rows": ["x" * 100] * 10}
        with tempfile.TemporaryDirectory() as workspace, patch.object(tools, "INLINE_BYTES", 200):
            answer = tools._inline("ledger_sql", result, Path(workspace))
            written = Path(workspace) / answer["output_file"]
            self.assertEqual(json.loads(written.read_text(encoding="utf-8")), result)
        self.assertEqual(answer["keys"], ["rows"])
        self.assertTrue(answer["output_file"].startswith("outputs/"))

    def test_a_small_result_is_answered_whole(self) -> None:
        with tempfile.TemporaryDirectory() as workspace:
            self.assertEqual(tools._inline("ledger_sql", {"rows": []}, Path(workspace)), {"rows": []})
            self.assertFalse((Path(workspace) / "outputs").exists())


class ServerTests(unittest.TestCase):
    """The tools through an MCP client, as an Agent sees them."""

    def setUp(self) -> None:
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        patcher = patch.dict(os.environ, {"TRADE_LEDGER_HOME": self.home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_client(self, body):
        async def session():
            async with mcp.Client(server.build(Path(self.home.name))) as client:
                return await body(client)
        return anyio.run(session)

    def test_only_the_reads_are_listed_read_only(self) -> None:
        listed = self.run_client(lambda client: client.list_tools())
        self.assertEqual({tool.name for tool in listed.tools}, set(registry()))
        for tool in listed.tools:
            self.assertEqual(tool.annotations.read_only_hint, not registry()[tool.name].writes, tool.name)
            self.assertFalse(tool.annotations.destructive_hint, tool.name)

    def test_a_refusal_is_an_error_result(self) -> None:
        result = self.run_client(lambda client: client.call_tool("candidate_list", {}))
        self.assertTrue(result.is_error)
        self.assertEqual(json.loads(result.content[0].text)["code"], "LEDGER_UNKNOWN")

    def test_an_unknown_tool_names_the_tools(self) -> None:
        result = self.run_client(lambda client: client.call_tool("candidate_delete", {}))
        self.assertTrue(result.is_error)
        answer = json.loads(result.content[0].text)
        self.assertEqual(answer["code"], "USAGE_ERROR")
        self.assertIn("candidate_list", answer["expected"])


class HostTests(unittest.TestCase):
    """The HTTP service answers its own names only, so a page that points a name at its address reaches nothing."""

    def setUp(self) -> None:
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(server.app(Path(workspace.name), "127.0.0.1", ["mcp"]),
                                                    host="127.0.0.1", port=self.port, log_level="error"))
        thread = threading.Thread(target=self.server.run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(setattr, self.server, "should_exit", True)
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)

    def post(self, host: str, origin: str | None = None) -> int:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
        headers = {"Host": host, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if origin:
            headers["Origin"] = origin
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("POST", "/mcp", body, headers)
            return connection.getresponse().status
        finally:
            connection.close()

    def test_its_own_names_are_answered(self) -> None:
        self.assertEqual(self.post(f"127.0.0.1:{self.port}"), 200)
        self.assertEqual(self.post("mcp:13340"), 200)

    def test_another_name_is_refused(self) -> None:
        self.assertNotEqual(self.post("attacker.example"), 200)

    def test_a_browser_origin_is_refused(self) -> None:
        self.assertNotEqual(self.post("mcp:13340", origin="http://attacker.example"), 200)


if __name__ == "__main__":
    unittest.main()
