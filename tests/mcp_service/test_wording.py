"""What reaches an MCP client names tools and their arguments, never a command line or flag (#5846). If this fails, an
Agent with only the MCP tools is told to run `judgment add --kind interpretation` or give --variants, which it
cannot, and guesses a tool or argument that does not exist."""

from __future__ import annotations

import ast
import itertools
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import anyio
import mcp

from cli.candidate_commands import TEMPLATES, WORKDIR_TEMPLATE
from cli.main import COMMANDS, build_parser
from mcp_service import ledgers, server, tasks, tools, viewers, wording
from report.runs import FIRST_BRIEF, REVIEW_BRIEF, UNSEEN_BRIEF
from shared.refusals import CATALOGUE

ROOT = Path(__file__).resolve().parents[2]
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
MODULE = re.compile(r"python3? -m [\w.]+")  # a product module run as a command line (#5932)
SERVED = tools.READ_ONLY + tools.WRITES


def words() -> wording.Wording:
    registry = tools.registry(COMMANDS, build_parser())
    return wording.Wording(registry, [*registry, *tasks.TOOLS, *ledgers.TOOLS, *viewers.TOOLS, "skill_read",
                                      "market_follow", "market_import_state"], COMMANDS)


def cli_wording(text: str) -> list[str]:
    """The flags of tools' arguments and the served command lines `text` names as a command-line Agent would type them;
    a command line marked as the operator's keeps its flags."""
    text = re.sub(rf"`[^`]*`{re.escape(wording.OPERATOR)}", "", text)
    commands = [f"{noun} {verb}" for noun, verb in SERVED if re.search(rf"`{noun} {verb}[` ]", text)]
    arguments = {option for tool in tools.registry(COMMANDS, build_parser()).values() for action in tool.actions
                 for option in action.option_strings} | tools.WITHHELD | {"--help"}
    return [flag for flag in FLAG.findall(text) if flag in arguments] + MODULE.findall(text) + commands


def bare_command_lines(tree: ast.Module) -> list[str]:
    """The command lines with a flag that a string of `tree`, a docstring aside, gives outside backquotes."""
    joined = [node for node in ast.walk(tree) if isinstance(node, ast.JoinedStr)]
    aside = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)} | {
        id(part) for node in joined for part in node.values}
    texts = ["".join(part.value if isinstance(part, ast.Constant) else "X" for part in node.values) for node in joined]
    texts += [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in aside]
    commands = "|".join(f"{command.noun} {command.verb}" for command in COMMANDS)
    return [line for text in texts for part in re.split("`[^`]*(?:`|$)", text)
            for line in re.findall(rf"\b(?:{commands}) --[a-z-]+", part)]


class GuardTests(unittest.TestCase):
    def test_no_repair_names_a_flag_or_a_command_line(self) -> None:
        rewrite = words()
        found = {code: cli_wording(rewrite.text(step)) for code, steps in CATALOGUE.items() for step in steps}
        self.assertEqual({code: names for code, names in found.items() if names}, {})

    def test_no_note_a_tool_writes_names_a_flag_or_a_command_line(self) -> None:
        rewrite = words()
        brief = dict(trial_id=1, candidate="s@1", source_sha256="ab", image_ref="i@sha256:1", code="c")
        for note in (REVIEW_BRIEF.format(**brief, ledger="", first="", unseen=UNSEEN_BRIEF.format(trial=1)),
                     REVIEW_BRIEF.format(**brief, ledger=" --ledger t.json", first=FIRST_BRIEF.format(first=1), unseen=""),
                     TEMPLATES.joinpath(WORKDIR_TEMPLATE).read_text(encoding="utf-8")):
            self.assertEqual(cli_wording(rewrite.text(note)), [], note)

    def test_a_command_line_stands_in_backquotes(self) -> None:
        """The service reads a command line in backquotes only: one outside them would reach an Agent half rewritten,
        its flags as arguments behind the command's name."""
        found = {f"{package}/{path.name}": bare_command_lines(ast.parse(path.read_text(encoding="utf-8")))
                 for package in ("cli", "ledger", "market", "mcp_service", "registration", "replay", "report", "runtime",
                                 "shared") for path in (ROOT / package).glob("*.py")}
        self.assertEqual({path: lines for path, lines in found.items() if lines}, {})

    def test_an_option_is_one_argument_in_every_tool(self) -> None:
        names = {(option, action.dest) for tool in tools.registry(COMMANDS, build_parser()).values()
                 for action in tool.actions for option in action.option_strings}
        self.assertEqual(len(names), len(dict(names)), sorted(names))

    def test_a_command_line_becomes_its_tool_call(self) -> None:
        rewrite = words()
        cases = {"Add one with `judgment add --kind interpretation`.":
                     "Add one with `judgment_add(kind=interpretation)`.",
                 "record them with `source review --candidate s@1\n--runtime i --trial-id 1` (its --help gives it)":
                     "record them with `source_review(candidate=s@1, runtime=i, trial_id=1)` (its `description` "
                     "gives it)",
                 "List them with `ledger sql \"SELECT * FROM dolt_log\"`.":
                     "List them with `ledger_sql(query=\"SELECT * FROM dolt_log\")`.",
                 "`market bars --symbol X --limit 5 --market m --output`": "`market_bars(symbol=X, limit=5, output=true)`",
                 "`research state --full x --line=a,b`": '`research_state(full=true, value=x, line="a,b")`',
                 "`replay run --registration 1 -- --start T`": '`replay_run(registration=1, runner=["--start", "T"])`',
                 "`replay report --trial-id --directory D 7`":
                     "`replay_report(trial_id=..., directory=D, value=7)`",
                 "`research state-name`": "`research state-name`",
                 "`ledger sql \"SELECT`": "`ledger_sql(query=\"SELECT)`",
                 "`source review --ledger /tmp/x/temp-0a1b2c3d.json --trial-id 1`":
                     "`source_review(ledger=temp-0a1b2c3d, trial_id=1)`",
                 "`research state --ledger research --line l`": "`research_state(line=l)`",
                 "a search_exposure judgment needs --variants K": "a search_exposure judgment needs `variants` K",
                 "give --notice-code": "give `notice_codes`",
                 "--output": "output",
                 "reads its `replay report --directory`": "reads its `replay_report(directory=...)`",
                 "make one with `ledger temp`": "make one with `ledger_temp`",
                 "make one with `ledger init`": f"make one with `ledger init`{wording.OPERATOR}",
                 # the operator types it, so its flags stay (#6605)
                 "`market import --month 2026-01`": f"`market import --month 2026-01`{wording.OPERATOR}",
                 "a longer --timeout-seconds": "a longer `--timeout-seconds`"}  # no tool's argument
        for cli, mcp_text in cases.items():
            self.assertEqual(rewrite.text(cli), mcp_text, cli)

    def test_a_runner_argument_keeps_its_dashes_where_the_runner_takes_it(self) -> None:
        """The `runner` list takes `--start` as written; market_bars takes `start` (#6605)."""
        rewrite = words()
        replay, bars = (rewrite.about(rewrite.tools[name]) for name in ("replay_run", "market_bars"))
        self.assertEqual([found.text("--start") for found in (replay, bars)], ["--start", "start"])
        self.assertEqual([found.text("with --output") for found in (replay, bars)],
                         ["with `output`", "with `output (command line only)`"], "#6939: a read-only tool takes no path")
        self.assertEqual(replay.text("a market to --market, a --ledger"), "a market to `market (command line only)`, a `ledger`")
        self.assertEqual(replay.text("give --trade-start, --symbols and --output"),
                         "give `--trade-start`, `--symbols` and `output`")
        self.assertEqual(replay.text("see `market bars --symbol X --start T`"),
                         "see `market_bars(symbol=X, start=T)`")
        described = replay.schema(rewrite.tools["replay_run"].schema)["properties"]["runner"]["description"]
        self.assertEqual(wording.RUNNER - set(FLAG.findall(described)), set())
        for tool in rewrite.tools.values():  # so a flag of a tool with `runner` is one or the other
            if tool.runner:
                own = {option for action in tool.actions for option in action.option_strings}
                self.assertEqual(wording.RUNNER & own, set(), tool.name)


class ServerTests(unittest.TestCase):
    """As a client sees it: the tools' descriptions, a refusal's advice, a result's next_actions, a note written."""

    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(os.path.realpath(home.name))
        patcher = patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_client(self, body):
        async def session():
            async with mcp.Client(server.build(self.home)) as client:
                return await body(client)
        return anyio.run(session)

    def printing(self, printed: dict, exit_code: int = 0):
        script = f"import json, sys; print(json.dumps({printed!r}), file=sys.stderr if {exit_code} else sys.stdout); " \
                 f"sys.exit({exit_code})"
        return patch.object(tools, "command", lambda line: [sys.executable, "-c", script])

    def test_no_tool_description_names_a_flag_or_a_command_line(self) -> None:
        listed = self.run_client(lambda client: client.list_tools())
        runner = {name for name, tool in words().tools.items() if tool.runner}  # its runner arguments keep their dashes
        found = {tool.name: [flag for flag in cli_wording(tool.description + json.dumps(tool.input_schema))
                             if tool.name not in runner or flag not in wording.RUNNER] for tool in listed.tools}
        self.assertEqual({name: names for name, names in found.items() if names}, {})

    def test_a_refusal_names_the_tool_and_argument(self) -> None:
        refusal = {"code": "SEARCH_EXPOSURE_VARIANTS_MISSING", "message": "a search_exposure judgment needs "
                   "--variants K, K >= 0", "missing": ["--variants"], "expected": None,
                   "next_actions": list(CATALOGUE["INTERPRETATION_REQUIRED"])}
        with self.printing(refusal, 1):
            result = self.run_client(lambda client: client.call_tool("research_state", {}))
        answer = json.loads(result.content[0].text)
        self.assertTrue(result.is_error)
        self.assertEqual((answer["message"], answer["missing"]),
                         ("a search_exposure judgment needs `variants` K, K >= 0", ["variants"]))
        self.assertIn("`judgment_add(kind=interpretation)`", answer["next_actions"][0])

    def test_the_repair_of_a_control_over_other_klines_is_a_call_its_tool_takes(self) -> None:
        """#6591: every interval reaches the tool, as the list it takes, and the path is one in the workspace."""
        from registration import comparability
        from shared.errors import Refusal
        execution = {**dict.fromkeys(comparability.IDENTITY, "same"), "image_ref": "trade-runtime@sha256:1", "klines": ["3m", "5m"]}
        run = {**execution, "trial_id": 7, "status": "passed", "purpose": "research", "export_sha256": "other"}
        with self.assertRaises(Refusal) as caught:
            comparability.check_comparable(run, execution)
        self.assertIn('`replay_reproduce(trial_id=7, image=trade-runtime@sha256:1, klines=["3m", "5m"], output=DIR)`',
                      words().text(caught.exception.message))
        workspace = Path(tempfile.mkdtemp())
        self.addCleanup(workspace.rmdir)
        line = tools.argv(tools.registry(COMMANDS, build_parser())["replay_reproduce"], {
            "trial_id": 7, "image": "trade-runtime@sha256:1", "klines": ["3m", "5m"], "output": "DIR"}, workspace=workspace)
        self.assertEqual(build_parser().parse_args(line).klines, ["3m", "5m"])

    def test_a_task_s_refusal_names_runner_arguments_as_the_runner_takes_them(self) -> None:
        refusal = {"code": "USAGE_ERROR", "message": "give --start", "missing": ["--start"], "next_actions": []}

        async def answered(client):
            submitted = json.loads((await client.call_tool("replay_run", {"candidate": "s@1", "registration": 1})).content[0].text)
            result = await client.call_tool("task_result", {"task_id": submitted["task_id"], "wait_seconds": 20})
            return json.loads(result.content[0].text)
        with self.printing(refusal, 1):
            answer = self.run_client(answered)
        self.assertEqual((answer["message"], answer["missing"]), ("give `--start`", ["--start"]))

    def test_a_results_next_actions_are_rewritten_and_its_data_is_not(self) -> None:
        printed = {"rows": [{"body": "ran judgment add --kind interpretation", "next_actions": "--line"}],
                   "problems": [{"code": "X", "message": "stored: `research state --full`"}],
                   "gates": [{"code": "INTERPRETATION_REQUIRED", "message": "see `research state --full`"}],
                   "next_actions": ["Add an interpretation with `judgment add --kind interpretation`."]}
        with self.printing(printed):
            result = self.run_client(lambda client: client.call_tool("research_state", {}))
        answer = json.loads(result.content[0].text)
        self.assertEqual(answer["rows"], [{**printed["rows"][0], "next_actions": "line"}], "a record keeps its bytes")
        self.assertEqual(answer["problems"], printed["problems"], "a stored reason keeps its bytes")
        self.assertEqual(answer["gates"][0]["message"], "see `research_state(full=true)`")
        self.assertEqual(answer["next_actions"], ["Add an interpretation with `judgment_add(kind=interpretation)`."])

    def test_a_result_written_to_the_workspace_is_worded_as_one_answered_inline(self) -> None:
        # research_state and research_history pass 64 KiB on a used ledger, so this is how an Agent reads them (#6002).
        printed = {"code": "X", "message": "give --variants", "rows": [{"body": "ran `judgment add --kind x`"}],
                   "next_actions": ["Add one with `judgment add --kind interpretation`, or `ledger init`."]}

        async def answered(client, name):
            answer = json.loads((await client.call_tool(name, {"line": "l"})).content[0].text)
            if "task_id" in answer:
                answer = json.loads((await client.call_tool("task_result", {
                    "task_id": answer["task_id"], "wait_seconds": 20})).content[0].text)
            return answer
        for name, exit_code in itertools.product(("research_state", "line_history"), (0, 1)):  # a call and a task
            shown = []
            for limit in (tools.INLINE_BYTES, 10):
                with self.printing(printed, exit_code), patch.object(tools, "INLINE_BYTES", limit):
                    shown.append(self.run_client(lambda client, name=name: answered(client, name)))
            with self.subTest(tool=name, exit_code=exit_code):
                self.assertEqual(json.loads((self.home / shown[1]["output_file"]).read_text()), shown[0])
                self.assertIn("`judgment_add(kind=interpretation)`", shown[0]["next_actions"][0])
                self.assertEqual(shown[0]["message"], "give `variants`" if exit_code else "give --variants")
                self.assertEqual(shown[0]["rows"], printed["rows"])

    def test_no_description_makes_a_call_of_the_words_after_a_flag(self) -> None:
        listed = self.run_client(lambda client: client.list_tools())
        described = " ".join(tool.description + json.dumps(tool.input_schema) for tool in listed.tools)
        self.assertNotRegex(described, r"\(output=kept|=[a-z]+\.\)")

    def test_an_exported_note_keeps_its_bytes(self) -> None:
        script = ("import json, pathlib, sys; target = pathlib.Path(next(a for a in sys.argv[1:] "
                  "if a.startswith('--output=')).removeprefix('--output=')); target.mkdir(); "
                  "(target / 'note.md').write_text('ran `judgment add --kind x`'); "
                  "print(json.dumps({'directory': str(target)}))")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            result = self.run_client(lambda client: client.call_tool(
                "evidence_export", {"bundle": "b", "output": "exported"}))
        self.assertFalse(result.is_error, result.content[0].text)
        self.assertEqual((self.home / "exported" / "note.md").read_text(), "ran `judgment add --kind x`")

    def test_a_markdown_note_a_tool_writes_names_tools(self) -> None:
        script = ("import json, pathlib, sys; target = pathlib.Path(next(a for a in sys.argv[1:] "
                  "if a.startswith('--output=')).removeprefix('--output=')); target.write_text('--kind x'); "
                  "(target.parent / 'AGENTS.md').write_text('Next: `candidate publish` then `replay precheck`.'); "
                  "print(json.dumps({'path': str(target)}))")
        with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
            result = self.run_client(lambda client: client.call_tool(
                "candidate_export", {"candidate": "c", "output": "work/strategy.py"}))
        self.assertFalse(result.is_error, result.content[0].text)
        self.assertEqual((self.home / "work" / "AGENTS.md").read_text(),
                         "Next: `candidate_publish` then `replay_precheck`.")
        self.assertEqual((self.home / "work" / "strategy.py").read_text(), "--kind x", "a source keeps its bytes")


if __name__ == "__main__":
    unittest.main()
