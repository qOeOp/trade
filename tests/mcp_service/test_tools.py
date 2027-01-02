"""The MCP tools: each listed product command is one tool whose schema is its own options, a call runs the command
line and answers its JSON, a refusal stays the product's refusal, and a path names a file in the workspace only. If
this fails, an Agent calling the service would get a tool that does not match the command, an answer the command line
would not give, or a tool that reads or makes a file outside the workspace."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import signal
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

from cli.main import COMMANDS, REFUSES, build_parser
from ledger import server as ledger_server
from mcp_service import ledgers, market, temporary, server, sweep, tasks, tools, viewers
from shared import pools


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

    def test_judgment_add_names_its_subjects_as_the_skill_does(self) -> None:  # research-round: options are arguments (#7063)
        self.assertIn("subject", tools.registry(COMMANDS, build_parser())["judgment_add"].schema["properties"])

    def test_an_option_description_reads_as_help_prints_it(self) -> None:
        tools_ = registry()
        for tool in tools_.values():
            for name, value in tool.schema["properties"].items():
                self.assertNotIn("%%", value.get("description", ""), (tool.name, name))
                self.assertNotIn("%(", value.get("description", ""), (tool.name, name))

    def test_a_description_says_what_the_tool_writes_and_returns_but_not_how_it_refuses(self) -> None:
        for tool in registry().values():
            first = tool.description.split("\n")[0]
            self.assertIn(". Writes ", first, tool.name)
            self.assertIn(". Returns ", first, tool.name)
            self.assertNotIn(REFUSES, tool.description, tool.name)  # the call's error result says how

    def test_an_unknown_command_in_the_list_is_refused_at_start(self) -> None:
        with patch.object(tools, "READ_ONLY", (*tools.READ_ONLY, ("line", "nonexistent"))):
            with self.assertRaises(RuntimeError):
                registry()


class ArgvTests(unittest.TestCase):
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

    def test_a_lifecycle_bundle_is_a_ledger_bundle_name(self) -> None:
        tool = registry()["market_coverage"]
        self.assertEqual(tool.schema["properties"]["lifecycle_bundle"]["type"], "string")
        self.assertIn("--lifecycle-bundle=lifecycle-2025-03-01", tools.argv(tool, {"lifecycle_bundle": "lifecycle-2025-03-01",
                                                         **self.required(tool, "lifecycle_bundle")}))
        self.assertIn("market_lifecycle", registry())
        self.assertTrue(registry()["market_lifecycle"].long)  # the pool's halts outlast one call's 50 s (#5929)

    def test_a_read_of_a_lines_whole_market_window_is_a_task_and_no_write(self) -> None:
        found = {name: (tool.long, tool.writes) for name, tool in registry().items()}
        for name in ("research_status", "research_runs", "research_graph", "research_comparison", "hypothesis_compare"):
            self.assertEqual(found[name], (True, False), name)  # they passed one call's 50 s on a busy machine (#6458)
        self.assertEqual(found["research_state"], (False, False))

    def test_no_tool_takes_a_service_path(self) -> None:
        for name in ("replay_report", "market_coverage", "research_graph"):
            properties = registry()[name].schema["properties"]
            for withheld in ("workers", "market"):
                self.assertNotIn(withheld, properties, name)
            # `ledger` names only a temporary ledger of the service's own (ledgers.py), never a profile file.
            self.assertEqual(properties.get("ledger", temporary.ARGUMENT), temporary.ARGUMENT, name)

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
        line = self.argv("evidence_add", {"bundle": "b", "file": ["a.txt", "b.txt"]})
        self.assertEqual(line[-2:], [f"--file={self.workspace / 'a.txt'}", f"--file={self.workspace / 'b.txt'}"])
        with self.assertRaises(tools.Refusal):
            self.argv("evidence_add", {"bundle": "b", "file": ["a.txt", "../b.txt"]})

    def test_every_path_option_is_held_to_the_workspace(self) -> None:
        for tool in registry().values():
            for action in tool.actions:
                if tools.PATHS.intersection(action.option_strings):
                    self.assertIn("in the workspace", tool.schema["properties"][action.dest]["description"])

    def test_a_write_makes_its_temporary_paths_outside_the_workspace(self) -> None:
        script = "import json, os, tempfile; print(json.dumps({'tmp': os.environ.get('TMPDIR')}))"
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]):
            answer, error = tools.call(registry()["line_select"], {"start": "s@1", "slug": "s"},
                                       self.workspace)
            self.assertFalse(error)
            private = Path(answer["tmp"])
            self.assertFalse(private.resolve().is_relative_to(self.workspace), private)
            self.assertFalse(private.exists(), "the private directory outlived the call")
            answer, _ = tools.call(registry()["candidate_list"], {}, self.workspace)
            self.assertNotEqual(answer["tmp"], str(private), "a read gets no TMPDIR of the call's")

    def test_a_command_starts_with_one_openblas_thread(self) -> None:
        """Its 16 on a 16-CPU host only counted against the service's process limit, which exports met (#6151)."""
        script = "import json, os; print(json.dumps(os.environ.get('OPENBLAS_NUM_THREADS')))"
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]):
            self.assertEqual(tools.call(registry()["candidate_list"], {}, self.workspace), ("1", False))

    def test_the_log_names_a_command_a_signal_ended_and_each_limit_the_container_met(self) -> None:
        """#6192: at its memory limit the kernel kills a command, not the service. If this fails, the service's log
        (docker logs) holds no trace of it, and nothing does once the task is forgotten."""
        counters = self.workspace / "cgroup"
        counters.mkdir()
        (counters / "memory.events").write_text("oom 0\noom_kill 0\n")
        (counters / "pids.events").write_text("max 1\n")
        killed = (f"import os, pathlib; pathlib.Path({str(counters / 'memory.events')!r}).write_text('oom_kill 2\\n'); "
                  f"pathlib.Path({str(counters / 'pids.events')!r}).write_text('max 3\\n'); os.kill(os.getpid(), 9)")
        tool = registry()["candidate_list"]
        with patch.object(pools, "CGROUP", counters), contextlib.redirect_stderr(io.StringIO()) as log:
            with patch.object(tools, "command", lambda line: [sys.executable, "-c", "print('{}')"]):
                tools.call(tool, {}, self.workspace)  # the counters as they stood before
            log.truncate(0)
            log.seek(0)
            with patch.object(tools, "command", lambda line: [sys.executable, "-c", killed]):
                answer, error = tools.call(tool, {}, self.workspace)
                # Six commands ending together on unchanged counters name nothing again.
                again = [threading.Thread(target=tools.call, args=(tool, {}, self.workspace)) for _ in range(6)]
                for thread in again:
                    thread.start()
                for thread in again:
                    thread.join()
        self.assertEqual((answer["code"], error), ("TOOL_FAILED", True))
        lines = log.getvalue().splitlines()
        self.assertEqual([line for line in lines if line.startswith("limit: ")], [
            "limit: this container's process limit (pids.max) refused 2 threads or processes, seen as "
            "candidate_list ended",
            "limit: the kernel killed 2 processes at this container's memory limit (memory.max), seen as "
            "candidate_list ended"])
        self.assertEqual([line.split(" (")[0] for line in lines if not line.startswith("limit: ")],
                         ["candidate_list: its command was ended by signal 9"] * 7)

    # A stand-in for candidate export: the file at --output and a note beside it, answered by their paths.
    EXPORT = ("import json, pathlib, sys; target = pathlib.Path(next(a for a in sys.argv[1:] "
              "if a.startswith('--output=')).removeprefix('--output=')); target.write_text('source'); "
              "(target.parent / 'AGENTS.md').write_text('notes'); "
              "print(json.dumps({'path': str(target), 'notes': [str(target.parent / 'AGENTS.md')]}))")

    def export(self, output: str) -> tuple[dict, bool]:
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", self.EXPORT, *line]):
            return tools.call(registry()["candidate_export"], {"candidate": "c", "output": output}, self.workspace)

    def test_an_output_is_made_privately_and_copied_into_the_workspace(self) -> None:
        answer, error = self.export("work/c/strategy.py")
        self.assertFalse(error, answer)
        target = self.workspace / "work" / "c" / "strategy.py"
        self.assertEqual(answer, {"path": str(target), "notes": [str(target.parent / "AGENTS.md")]})
        self.assertEqual(target.read_text(), "source")
        self.assertEqual((target.parent / "AGENTS.md").read_text(), "notes")

    def test_a_stopped_replays_private_output_stays_until_its_trial_is_sealed(self) -> None:
        """#6313: with the ledger stopped too, its trial is sealed from there at the next start, else never."""
        made = ("import pathlib, sys; target = pathlib.Path(next(a for a in sys.argv[1:] "
                "if a.startswith('--output=')).removeprefix('--output=')); target.mkdir(); "
                "(target / 'trial.json').write_text('{}'); ")
        for ending, kept in (("sys.exit(143)", 1), ("import os; os.kill(os.getpid(), 9)", 1), ("sys.exit(1)", 0)):
            with self.subTest(ending), tempfile.TemporaryDirectory() as own, \
                    patch.object(tempfile, "tempdir", own), contextlib.redirect_stderr(io.StringIO()), \
                    patch.object(tools, "command", lambda line, end=ending: [sys.executable, "-c", made + end, *line]):
                tools.call(registry()["replay_run"], {"candidate": "c", "registration": 1, "output": f"run{kept}{len(ending)}"},
                           self.workspace)
                self.assertEqual(len(sweep.unsealed(Path(own))), kept)
                with patch.object(tools, "_run", side_effect=OSError("disk")):  # it stops the command, then raises
                    tools.call(registry()["replay_run"], {"candidate": "c", "registration": 1, "output": "lost"},
                               self.workspace)
                self.assertEqual(len(list(Path(own).glob("mcp-call-*"))), kept, "one without a trial goes")

    def test_a_failed_replay_keeps_its_output_in_the_workspace_and_a_failed_write_does_not(self) -> None:
        kept = ("import json, pathlib, sys; target = pathlib.Path(next(a for a in sys.argv[1:] "
                "if a.startswith('--output=')).removeprefix('--output=')); target.mkdir(); "
                "(target / 'stage.stderr').write_text('why'); import os; os.mkfifo(target / 'pipe'); "
                "os.symlink('/etc/passwd', target / 'link'); (target / 'shut').write_text('x'); "
                "os.chmod(target / 'shut', 0); "
                "print(json.dumps({'code': 'RUN_FAILED', 'message': f'replay directory kept: {target}'})); sys.exit(1)")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", kept, *line]):
            answer, error = tools.call(registry()["replay_run"], {"candidate": "c", "registration": 1, "output": "run"},
                                       self.workspace)
            self.assertEqual((answer["code"], error), ("RUN_FAILED", True))
            self.assertEqual(answer["message"], f"replay directory kept: {self.workspace / 'run'}")
            self.assertEqual((self.workspace / "run" / "stage.stderr").read_text(), "why")
            self.assertFalse((self.workspace / "run" / "link").exists() or (self.workspace / "run" / "pipe").exists())
            answer, error = tools.call(registry()["candidate_export"], {"candidate": "c", "output": "export"},
                                       self.workspace)
            self.assertTrue(error)
            self.assertFalse((self.workspace / "export").exists())

    def test_a_review_directory_is_made_from_a_copy_of_the_cache_and_copied_into_the_workspace(self) -> None:
        (self.workspace / "runs" / "p" / "reports").mkdir(parents=True)
        (self.workspace / "runs" / "p" / "reports" / "fills.csv").write_text("fill")
        stand_in = ("import json, pathlib, shutil, sys; value = lambda o: next(a for a in sys.argv[1:] "
                    "if a.startswith(o + '=')).removeprefix(o + '='); cache = pathlib.Path(value('--directory')); "
                    "review = pathlib.Path(value('--review')); review.mkdir(); "
                    "shutil.copy(cache / 'reports' / 'fills.csv', review / 'report.json'); "
                    "print(json.dumps({'source': 'review', 'send_to_reviewer': f'Read {review}/brief.md', "
                    "'cache_in_workspace': str(cache).startswith(sys.argv[1])}))")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", stand_in, str(self.workspace), *line]):
            answer, error = tools.call(registry()["replay_report"], {"trial_id": 7, "directory": "runs/p",
                                                                    "review": "reviews/p"}, self.workspace)
        self.assertFalse(error, answer)
        self.assertEqual(answer, {"source": "review", "send_to_reviewer": f"Read {self.workspace / 'reviews' / 'p'}/brief.md",
                                  "cache_in_workspace": False})  # the command read the service's copy
        self.assertEqual((self.workspace / "reviews" / "p" / "report.json").read_text(), "fill")

    def test_an_output_over_an_existing_name_copies_nothing(self) -> None:
        (self.workspace / "taken.py").write_text("mine")
        with patch.object(tools, "_run", side_effect=AssertionError("ran")):
            answer, error = self.export("taken.py")
        self.assertEqual((error, answer["code"]), (True, "PATH_EXISTS"))
        (self.workspace / "AGENTS.md").write_text("mine")  # a note's name taken: found only after the run
        answer, error = self.export("new.py")
        self.assertEqual((error, answer["code"]), (True, "PATH_EXISTS"))
        self.assertIn("does not exist yet", answer["next_actions"][0], "an export is only made again (#6605)")
        self.assertFalse((self.workspace / "new.py").exists(), "copied in part")
        self.assertEqual((self.workspace / "AGENTS.md").read_text(), "mine")

    def test_an_output_directory_swapped_for_a_link_is_not_written_through(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        (self.workspace / "d").mkdir()
        script = (f"import os, shutil; os.rmdir({str(self.workspace / 'd')!r}); "
                  f"os.symlink({str(outside)!r}, {str(self.workspace / 'd')!r}); exec({self.EXPORT!r})")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            answer, error = tools.call(registry()["candidate_export"], {"candidate": "c", "output": "d/s.py"},
                                       self.workspace)
        self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"))
        self.assertEqual(list(outside.iterdir()), [])

    def staging(self) -> tools.Staging:
        directory = Path(tempfile.mkdtemp(dir=self.root))
        return tools.Staging(directory)

    def stage(self, value: str, tool: str = "judgment_add", arguments: dict | None = None) -> Path:
        staging = self.staging()
        given = arguments or {"kind": "x", "line": "a", "based_on": "b", "body": value}
        line = tools.argv(registry()[tool], given, None, self.workspace, staging)
        option = "--file=" if tool == "evidence_add" else "--body="
        staged = Path(next(item for item in line if item.startswith(option)).removeprefix(option))
        self.assertTrue(staged.is_relative_to(staging.root), staged)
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
            self.staging().place(checked, self.workspace, action)
        self.assertEqual(refused.exception.code, "USAGE_ERROR")
        (self.workspace / "d").unlink()
        (self.workspace / "e").mkdir()
        (self.workspace / "e" / "body.md").symlink_to(outside / "service.json")
        checked = str(self.workspace / "e" / "body.md")  # as if the file itself was swapped for a link
        with self.assertRaises(tools.Refusal):
            self.staging().place(checked, self.workspace, action)

    def test_a_directory_input_is_copied_as_a_tree_and_a_link_in_it_refused(self) -> None:
        (self.workspace / "run" / "sub").mkdir(parents=True)
        (self.workspace / "run" / "a.md").write_text("a")
        (self.workspace / "run" / "sub" / "b.md").write_text("b")
        staged = self.stage("run", "evidence_add", {"bundle": "x", "file": ["run"]})
        self.assertEqual(sorted(str(path.relative_to(staged)) for path in staged.rglob("*")),
                         ["a.md", "sub", "sub/b.md"])
        (self.workspace / "run" / "sub" / "c.md").symlink_to(self.root)
        with self.assertRaises(tools.Refusal):
            self.stage("run", "evidence_add", {"bundle": "x", "file": ["run"]})

    def test_a_bad_path_value_or_a_deep_tree_is_a_refusal(self) -> None:
        for summary in ("a\x00b", "a\udc80b"):
            answer, error = tools.call(registry()["line_close"], {"line": "a", "summary": summary}, self.workspace)
            self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"), summary)
        deep = self.workspace / "deep"
        deep.joinpath(*["d"] * (tools.CALL_DEPTH + 1)).mkdir(parents=True)
        answer, error = tools.call(registry()["evidence_add"], {"bundle": "x", "file": ["deep"]}, self.workspace)
        self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"))

    def test_a_failed_nested_output_leaves_no_directory(self) -> None:
        script = ("import json, sys; print(json.dumps({'code': 'X', 'message': 'refused'}), file=sys.stderr); "
                  "sys.exit(1)")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            answer, error = tools.call(registry()["candidate_new"], {"output": "a/b/c1", "strategy_id": "s"},
                                       self.workspace)
        self.assertEqual((error, answer["code"]), (True, "X"))
        self.assertEqual(list(self.workspace.iterdir()), [], "a refused write made its parent directories")

    def test_a_deep_output_is_refused_before_any_directory_is_made(self) -> None:
        deep = "/".join(["d"] * (tools.CALL_DEPTH + 1)) + "/s.py"
        with patch.object(tools, "_run", side_effect=AssertionError("ran")):
            answer, error = self.export(deep)
        self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"))
        self.assertEqual(list(self.workspace.iterdir()), [])
        answer, error = self.export("/".join(["d"] * tools.CALL_DEPTH) + "/s.py")
        self.assertFalse(error, answer)

    def test_a_walk_holds_a_bounded_number_of_descriptors(self) -> None:
        before = len(os.listdir("/dev/fd"))
        with tools._walk(self.workspace, ("d",) * tools.CALL_DEPTH, "--output", create=True) as directory:
            self.assertIsNotNone(directory)
            self.assertLessEqual(len(os.listdir("/dev/fd")) - before, 2)

    def test_the_parents_an_output_makes_count_against_the_call_limit(self) -> None:
        with patch.object(tools, "CALL_FILES", 4):  # the source and its notes, and three parents
            answer, error = self.export("a/b/c/s.py")
        self.assertEqual((error, answer.get("code")), (True, "USAGE_ERROR"))
        self.assertEqual(list(self.workspace.iterdir()), [], "a refused copy made directories")

    def test_an_output_over_the_call_limit_copies_nothing(self) -> None:
        with patch.object(tools, "CALL_BYTES", 8):
            answer, error = self.export("over.py")  # source (6 bytes) and notes (5 bytes)
        self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"))
        self.assertEqual(sorted(path.name for path in self.workspace.iterdir()), [])

    def test_a_message_naming_a_staged_path_names_the_workspace_path(self) -> None:
        script = ("import json, os, sys; out = next(a for a in sys.argv[1:] if a.startswith('--output='))[9:]; "
                  "print(json.dumps({'code': 'X', 'message': f'{out} is refused', "
                  "'real': os.path.realpath(out)})); sys.exit(1)")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            answer, error = tools.call(registry()["candidate_new"], {"output": "c1", "strategy_id": "s"},
                                       self.workspace)
        self.assertTrue(error)
        self.assertEqual(answer["message"], f"{self.workspace / 'c1'} is refused")
        self.assertEqual(answer["real"], str(self.workspace / "c1"))

    def test_a_call_copies_a_bounded_number_of_files(self) -> None:
        (self.workspace / "run").mkdir()
        for index in range(3):
            (self.workspace / "run" / f"{index}.md").write_text("x")
        with patch.object(tools, "CALL_FILES", 2), self.assertRaises(tools.Refusal):
            self.stage("run", "evidence_add", {"bundle": "x", "file": ["run"]})

    def test_a_workspace_gone_mid_call_is_an_error_result(self) -> None:
        (self.workspace / "s.md").write_text("summary")
        with patch.object(tools.Staging, "place", side_effect=FileNotFoundError(2, "gone")):
            answer, error = tools.call(registry()["line_close"], {"line": "a", "summary": "s.md"}, self.workspace)
        self.assertEqual((error, answer["code"]), (True, "TOOL_FAILED"))

    def test_an_input_that_is_no_regular_file_is_refused_without_waiting(self) -> None:
        os.mkfifo(self.workspace / "pipe")
        for value in ("pipe", "missing.md"):
            with self.assertRaises(tools.Refusal, msg=value):
                self.stage(value)

    def test_an_input_is_read_after_its_directories_are_listed(self) -> None:
        # Docker Desktop's file sharing keeps a name and size it saw for seconds after the host rewrote the file, and a
        # read then cuts the new bytes at the old size; listing each directory first makes it look again (#5831).
        (self.workspace / "d").mkdir()
        (self.workspace / "d" / "s.py").write_text("x = 1\n")
        calls: list[str] = []
        listdir, open_ = os.listdir, os.open
        with patch.object(tools.os, "listdir", lambda path: calls.append("list") or listdir(path)), \
                patch.object(tools.os, "open", lambda name, *args, **kwargs: calls.append(f"open {name}") or
                             open_(name, *args, **kwargs)):
            self.assertEqual(self.stage("d/s.py").read_text(), "x = 1\n")
        self.assertEqual(calls[calls.index("open s.py") - 2:calls.index("open s.py") + 1],
                         ["open d", "list", "open s.py"])

    def test_an_input_over_the_limit_is_refused(self) -> None:
        (self.workspace / "big.md").write_bytes(b"x" * 11)
        with patch.object(tools, "INPUT_BYTES", 10), self.assertRaises(tools.Refusal):
            self.stage("big.md")

    def test_only_the_directories_a_report_reads_hold_a_file_over_the_input_limit(self) -> None:
        # a pool run's account report alone is over INPUT_BYTES, and replay_report reads the directory replay_run kept
        # or replay_reproduce wrote (#6514)
        (self.workspace / "run" / "reports").mkdir(parents=True)
        (self.workspace / "run" / "reports" / "account.csv").write_bytes(b"x" * 11)
        read = ("import json, pathlib, sys; given = [a.split('=', 1) for a in sys.argv[2:] if a.startswith('--')]; "
                "print(json.dumps({option: [pathlib.Path(value, 'reports', 'account.csv').stat().st_size, "
                "value.startswith(sys.argv[1])] for option, value in given "
                "if option in ('--directory', '--reproduction', '--first-precheck')}))")
        report = registry()["replay_report"]
        given = {"trial_id": 7, "directory": "run", "reproduction": "run", "reproduction_trial": 8, "first_precheck": "run"}
        with patch.object(tools, "INPUT_BYTES", 10), \
                patch.object(tools, "command", lambda line: [sys.executable, "-c", read, str(self.workspace), *line]):
            self.assertEqual(tools.call(report, given, self.workspace),
                             ({"--directory": [11, False], "--reproduction": [11, False],
                               "--first-precheck": [11, False]}, False))  # each its copy
            for tool, arguments in (("evidence_add", {"bundle": "x", "file": ["run"]}),
                                    ("judgment_add", {"kind": "x", "line": "a", "based_on": "b",
                                                      "body": "run/reports/account.csv"})):
                answer, error = tools.call(registry()[tool], arguments, self.workspace)
                self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"), tool)
                self.assertIn("account.csv is over 10 bytes", answer["message"])
            with patch.object(tools, "TASK_BYTES", 10):  # all a task copies
                answer, error = tools.call(report, {"trial_id": 7, "directory": "run"}, self.workspace)
            self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"))
            (self.workspace / "linked" / "reports").mkdir(parents=True)
            (self.workspace / "linked" / "reports" / "fills.csv").symlink_to(self.root / "outside.csv")
            (self.workspace / "out").symlink_to(self.root)
            for name in ("directory", "reproduction"):
                answer, error = tools.call(report, {**given, name: "linked"}, self.workspace)
                self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"), name)
                self.assertIn("a link is refused", answer["message"])
                answer, error = tools.call(report, {**given, name: "out"}, self.workspace)
                self.assertEqual((error, answer["code"]), (True, "USAGE_ERROR"), name)
                self.assertIn("is not in the workspace", answer["message"])

    def test_a_call_removes_its_copies(self) -> None:
        (self.workspace / "s.md").write_text("summary")
        script = ("import json, os, sys; read = next(a for a in sys.argv[1:] if a.startswith('--summary='))[10:]; "
                  "print(json.dumps({'argv': sys.argv[1:], 'tmp': os.environ['TMPDIR'], "
                  "'outside': not read.startswith(os.environ['TMPDIR'] + '/') or open(read).read()}))")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            answer, error = tools.call(registry()["line_close"], {"line": "a", "summary": "s.md"}, self.workspace)
        self.assertFalse(error, answer)
        self.assertEqual(answer["outside"], "summary", "the command read the private copy")
        self.assertIn(f"--summary={self.workspace / 's.md'}", answer["argv"], "the answer names the workspace path")
        self.assertFalse(Path(answer["tmp"]).exists(), "the copy outlived the call")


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

    def test_a_refusal_after_progress_lines_is_the_refusal(self) -> None:
        script = ("import json, sys; print('line history: [0:01] segment 2023-01 started', file=sys.stderr); "
                  "print(json.dumps({'code': 'X', 'message': 'a\\n{b'}, indent=2), file=sys.stderr); sys.exit(1)")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]):
            self.assertEqual(tools.call(registry()["market_state"], {}, Path(self.home.name)),
                             ({"code": "X", "message": "a\n{b"}, True))

    def test_a_result_without_json_fails(self) -> None:
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", "print('hello')"]):
            answer, error = tools.call(registry()["market_state"], {}, Path(self.home.name))
        self.assertTrue(error)
        self.assertEqual(answer["code"], "TOOL_FAILED")

    def test_only_a_timed_command_is_told_to_give_up_on_the_ledger_early(self) -> None:
        script = f"import json, os; print(json.dumps(os.environ.get({ledger_server.PATIENCE!r})))"
        for timeout, told in ((30, str(tools.LEDGER_PATIENCE)), (None, None)):
            done = tools._run([sys.executable, "-c", script], None, timeout)
            self.assertEqual(json.loads(done.stdout), told)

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

    def test_a_write_that_ends_without_its_answer_says_what_it_wrote_is_unknown(self) -> None:
        # A replay commits its trial before its container starts, so one killed after that has written (#5971).
        home = Path(self.home.name)
        script = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]):
            write, _ = tools.call(registry()["replay_reproduce"], {"trial_id": 1, "output": "out"}, home)
            read, _ = tools.call(registry()["market_state"], {}, home)
        self.assertEqual((write["code"], write["write_status"]), ("TOOL_FAILED", "unknown"))
        self.assertIn("research state", write["next_actions"][0])
        self.assertEqual((read["code"], read["write_status"]), ("TOOL_FAILED", "not_written"))

    def test_every_code_that_may_say_unknown_says_how_to_read_what_landed(self) -> None:
        # The owner allowed write_status unknown without an operation_id only with next actions (#5990).
        from shared.refusals import CATALOGUE
        for code in ("TOOL_FAILED", "TASK_INTERRUPTED", "TOOL_TIMEOUT"):
            self.assertRegex(" ".join(CATALOGUE[code]), r"(?i)read what", code)

    def test_a_failure_of_the_service_while_a_write_runs_stops_it_and_names_the_stage(self) -> None:
        # An fstat of the command's output file failed ENOENT mid-replay, with no path; the replay ran on while its
        # call removed the directory its --output lay in, and left nothing to seal (#5973, #5974).
        home = Path(self.home.name)
        script = ("import pathlib, signal, sys, time\n"
                  "def stop(*_):\n"
                  f"    pathlib.Path({str(home / 'sealed')!r}).touch()\n"
                  "    sys.exit(143)\n"
                  "signal.signal(signal.SIGTERM, stop)\n"
                  f"pathlib.Path({str(home / 'ready')!r}).touch()\n"
                  "time.sleep(30)\n")
        real = os.fstat

        def fstat(fd):
            if sys._getframe(1).f_code is tools._run.__code__ and (home / "ready").exists():
                raise FileNotFoundError(2, "No such file or directory")
            return real(fd)

        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script]), \
                patch.object(tools.os, "fstat", fstat):
            started = time.monotonic()
            answer, error = tools.call(registry()["replay_reproduce"], {"trial_id": 1, "output": "out"}, home)
        self.assertTrue(error)
        self.assertEqual((answer["code"], answer["write_status"]), ("TOOL_FAILED", "unknown"))
        self.assertIn("running the command", answer["message"])
        self.assertIn(tools.OUTPUT_ROOT, answer["message"])
        self.assertTrue((home / "sealed").exists(), "the command was not sent SIGTERM")
        self.assertLess(time.monotonic() - started, 20, "the command ran on")

    def test_a_failed_copy_of_the_output_names_its_stage_and_the_file(self) -> None:
        home = Path(self.home.name)
        script = ("import json, pathlib, sys\n"
                  "out = pathlib.Path(next(a for a in sys.argv if a.startswith('--output=')).split('=', 1)[1])\n"
                  "out.write_text('report')\n"
                  "print(json.dumps({'path': str(out)}))\n")
        real = os.fdopen

        def fdopen(fd, mode="r", *args, **kwargs):
            if mode == "rb" and sys._getframe(1).f_code is tools.Staging._copy_out.__code__:
                os.close(fd)
                raise IsADirectoryError(21, "Is a directory")  # as a failed os.read: no file name
            return real(fd, mode, *args, **kwargs)

        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]), \
                patch.object(tools.os, "fdopen", fdopen):
            answer, error = tools.call(registry()["replay_reproduce"], {"trial_id": 1, "output": "out"}, home)
        self.assertTrue(error)
        self.assertEqual((answer["code"], answer["write_status"]), ("TOOL_FAILED", "written"))
        self.assertIn("copying its output into the workspace", answer["message"])
        self.assertIn(str(home / "out"), answer["message"])
        self.assertEqual(answer["answer"], {"path": os.path.realpath(home / "out")}, "what the command recorded is lost (#6605)")

    def test_an_output_path_taken_meanwhile_does_not_ask_for_the_replay_again(self) -> None:
        home = Path(self.home.name)
        script = ("import json, pathlib, sys\n"
                  "out = pathlib.Path(next(a for a in sys.argv if a.startswith('--output=')).split('=', 1)[1])\n"
                  f"out.write_text('report'); pathlib.Path({str(home / 'out')!r}).write_text('the Agent made it')\n"
                  "print(json.dumps({'trial_id': 7, 'path': str(out), 'long': 'x' * 100}))\n")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]), \
                patch.object(tools, "INLINE_BYTES", 50):
            answer, error = tools.call(registry()["replay_reproduce"], {"trial_id": 1, "output": "out"}, home)
        self.assertEqual((error, answer["code"], answer["write_status"]), (True, "PATH_EXISTS", "written"))
        self.assertEqual(answer["answer"], {"trial_id": 7}, "a large answer still names its trial")
        self.assertIn("not by repeating the replay", answer["next_actions"][0])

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
            answer = tools._inline(registry()["ledger_sql"], result, False, Path(workspace))
            written = Path(workspace) / answer["output_file"]
            self.assertEqual(json.loads(written.read_text(encoding="utf-8")), result)
        self.assertEqual(answer["keys"], ["rows"])
        self.assertTrue(answer["output_file"].startswith("outputs/"))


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

    def test_the_listing_says_which_tools_write_and_which_remove(self) -> None:
        # A client that asks before a destructive call asks by these hints (#6006).
        listed = self.run_client(lambda client: client.list_tools())
        self.assertEqual({tool.name for tool in listed.tools}, {*registry(), *tasks.TOOLS, *ledgers.TOOLS,
                                                                *viewers.TOOLS, "skill_read", "market_follow",
                                                                "market_import_state"})
        for tool in listed.tools:
            writes = (registry()[tool.name].writes if tool.name in registry()
                      else tool.name in ("task_cancel", "ledger_temp", "ledger_temp_stop", "market_follow"))
            self.assertEqual(tool.annotations.read_only_hint, not writes, tool.name)
            self.assertEqual(tool.annotations.destructive_hint, tool.name == "ledger_temp_stop", tool.name)

    def test_every_tool_refuses_a_wrong_argument_the_same_way(self) -> None:
        # Six hand-written refusals named the wrong argument or none (#6001).
        home = Path(self.home.name)
        given = market.Market(home / "scope.json", home / "status.json", build_parser())

        async def session():
            async with mcp.Client(server.build(home, market=given)) as client:
                return [(tool, await client.call_tool(tool.name, {"zzz": 1})) for tool in (await client.list_tools()).tools]
        for tool, result in anyio.run(session):
            with self.subTest(tool=tool.name):
                answer = json.loads(result.content[0].text)
                self.assertEqual((result.is_error, answer["code"]), (True, "USAGE_ERROR"))
                self.assertTrue(answer["message"].startswith(f"{tool.name}: "), answer["message"])
                self.assertEqual(answer["expected"], ", ".join(tool.input_schema["properties"]) or "no arguments")

    def test_a_failure_of_the_services_own_tool_says_whether_it_may_have_written(self) -> None:
        for name, arguments, owner, attribute, wrote in (
                ("source_read", {"path": "engine/run.py"}, viewers, "read", "not_written"),
                ("ledger_temp", {}, ledgers, "make", "unknown")):
            with self.subTest(tool=name), patch.object(owner, attribute, side_effect=OSError(28, "No space left")):
                result = self.run_client(lambda client, name=name, given=arguments: client.call_tool(name, given))
                answer = json.loads(result.content[0].text)
                self.assertEqual((result.is_error, answer["code"], answer["write_status"]), (True, "TOOL_FAILED", wrote))

    def test_the_command_line_serves_the_market_files_it_is_given(self) -> None:
        for given in ([], ["--market-scope", "scope.json", "--market-status", "status.json"]):
            with patch.object(uvicorn.Server, "run"), patch.object(signal, "signal"), patch.object(server, "app") as app, \
                    patch.dict(os.environ):
                server.main(["--workspace", self.home.name, *given])
            served = app.call_args.args[-1]
            self.assertEqual(served and (str(served.scope), str(served.status)),
                             ("scope.json", "status.json") if given else None)

    def test_every_description_fits_what_a_client_keeps(self) -> None:
        # Claude Code keeps the first 4,096 characters of a tool description and drops the rest silently (#5832).
        listed = self.run_client(lambda client: client.list_tools())
        over = {tool.name: len(tool.description) for tool in listed.tools if len(tool.description) > 4096}
        self.assertEqual(over, {})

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

    def test_only_its_own_names_are_answered_and_never_a_browser_origin(self) -> None:
        for host, origin, answered in ((f"127.0.0.1:{self.port}", None, True), ("mcp:13340", None, True),
                                       ("attacker.example", None, False), ("mcp:13340", "http://attacker.example", False)):
            with self.subTest(host=host, origin=origin):
                self.assertEqual(self.post(host, origin) == 200, answered)


if __name__ == "__main__":
    unittest.main()
