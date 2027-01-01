"""What reaches an MCP client names tools and their arguments, not command lines and flags (#5846).

The product's refusals, next steps, help and the notes it writes speak to a command-line Agent, in one form: a command
line in backquotes (`judgment add --kind interpretation`), a flag anywhere (--variants K). An Agent over MCP has only
the tools, so the service rewrites that wording where it crosses into a client: a served command line becomes its tool
call (`judgment_add(kind=interpretation)`), one no tool runs stays as the operator types it and is marked as the
operator's, and a flag becomes the argument that carries it (`variants`), unless no tool has it or it is a runner
argument, which `runner` takes as written (`--start`, #6605). It rewrites only the advice: a refusal's message, missing, expected and
next_actions, each next_actions of a result, the tools' own descriptions and the notes the product writes for an Agent
(tools.NOTES); never a record, a row, a source or an exported file, which keep their bytes.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import shlex
from collections.abc import Iterable
from typing import Any

from cli.common import RUNNER_EPILOG, Command
from mcp_service import tools as registry_tools

FLAG = re.compile(r"(?<![\w-])--([a-z][a-z0-9]*(?:-[a-z0-9]+)*)(?![\w-])")
RUNNER = {f"--{name}" for name in FLAG.findall(RUNNER_EPILOG)}
# A temporary ledger as the command line names it, by name or by its profile file (ledger temp's, outside the
# profile directory), and as the `ledger` argument takes it (temporary.ARGUMENT).
TEMPORARY = re.compile(r"(?:^|/)(temp-[0-9a-f]{8})(?:\.json)?$")
SPAN = re.compile(r"(`[^`]*`)")
ADVICE = ("message", "missing", "expected", "next_actions")  # a refusal's or a gate's fields an Agent acts on
OPERATOR = " (a command line for the operator; no tool runs it)"


class Wording:
    """The rewrite for one registry: `tools` the command tools (tools.registry), `listed` every tool name the service
    lists (a command such as `ledger temp` may be served by a tool of its own), `commands` every product command."""

    def __init__(self, tools: dict[str, registry_tools.Tool], listed: Iterable[str], commands: list[Command]) -> None:
        self.tools, self.listed = tools, set(listed)
        # An option is one argument name in every tool that takes it (test_wording), so a flag needs no tool to be read.
        self.arguments = {option: action.dest for tool in tools.values() for action in tool.actions
                          for option in action.option_strings} | {"--help": "description"}
        self.runner = False  # whether the text is about a tool that takes `runner` (about)
        self.kept: frozenset[str] = frozenset()  # the command's options that tool does not take (about)
        self.command = re.compile(
            rf"\s*({'|'.join(f'{command.noun} {command.verb}' for command in commands)})(?![\w-])")

    def about(self, tool: registry_tools.Tool | None) -> Wording:
        """This rewrite for what `tool` says of itself or answers: `--symbols` is a runner argument of a tool that takes
        `runner`, and an argument of another. No tool takes a market or the
        number of workers, and a read-only one no path."""
        found = copy.copy(self)
        found.runner = tool is not None and tool.runner
        found.kept = registry_tools.WITHHELD - {"--ledger"}
        if tool is not None and not tool.writes:
            found.kept |= registry_tools.PATHS
        return found

    # --- text

    def text(self, text: str) -> str:
        """`text` with each command line in backquotes and each flag in it as the tool call or argument an MCP Agent
        gives."""
        if FLAG.fullmatch(text):  # a missing field's item, `--output`
            return self._argument(text)
        return "".join(self._span(part) if SPAN.fullmatch(part) else self._flags(part, "`")
                       for part in SPAN.split(text))

    def _flags(self, text: str, quote: str = "") -> str:
        return FLAG.sub(lambda found: f"{quote}{self._argument(found.group(0))}{quote}", text)

    def _argument(self, option: str) -> str:
        """What stands for `option` in prose: the option as written when it is a runner argument here, or no tool's; marked
        when this tool does not take it."""
        if option not in {*self.arguments, *registry_tools.WITHHELD} or (self.runner and option in RUNNER):
            return option
        return f"{self._named(option)} (command line only)" if option in self.kept else self._named(option)

    def _named(self, option: str) -> str:
        return self.arguments.get(option, option[2:].replace("-", "_"))

    def _span(self, span: str) -> str:
        found = self.command.match(span, 1)
        if found is None:
            return self._flags(span)
        name, rest = re.sub("[ -]", "_", found.group(1)), span[found.end():-1]
        if name not in self.listed:
            return f"{span}{OPERATOR}"
        try:
            words = shlex.split(rest)
        except ValueError:  # an unbalanced quote: the words as they are
            words = rest.split()
        arguments = self._arguments(self.tools.get(name), words)
        return f"`{name}({', '.join(arguments)})`" if arguments else f"`{name}`"

    def _arguments(self, tool: registry_tools.Tool | None, words: list[str]) -> list[str]:
        """The tool call's arguments for the command line's `words`."""
        actions = {option: action for action in (tool.actions if tool else ()) for option in action.option_strings}
        positionals = [action.dest for action in (tool.actions if tool else ()) if not action.option_strings]
        found: list[str] = []
        while words:
            word = words.pop(0)
            if word == "--":  # the runner arguments
                return [*found, f"runner={json.dumps(words)}"]
            if not word.startswith("--"):
                found.append(f"{positionals.pop(0) if positionals else 'value'}={_value(word)}")
                continue
            option, given, value = word.partition("=")
            action = actions.get(option)
            if action is not None and action.nargs == "+" and option not in registry_tools.WITHHELD:  # every value, as the tool's list
                values = [value] if given else []
                while words and not words[0].startswith("--"):
                    values.append(words.pop(0))
                found.append(f"{self._named(option)}={json.dumps(values) if values else '...'}")
                continue
            flag = isinstance(action, argparse._StoreTrueAction)
            if not given and not flag and words and not words[0].startswith("--"):
                given, value = "=", words.pop(0)
            if option == "--ledger":  # only a temporary ledger is an argument; any other is the service's own
                if temporary := TEMPORARY.search(value):
                    found.append(f"ledger={temporary.group(1)}")
            elif option not in registry_tools.WITHHELD:  # those the service sets
                found.append(f"{self._named(option)}="
                             f"{_value(value) if given else 'true' if flag or option not in actions else '...'}")
        return found

    # --- answers

    def answer(self, answer: Any, error: bool) -> Any:
        """A tool's answer with its advice rewritten: a refusal's ADVICE fields, each gate's (research_state's
        line.gates, refusals it holds), each next_actions at any depth; nothing else, so a stored record that has a
        code and a message (a problem reason) keeps its bytes."""
        if isinstance(answer, list):
            return [self.answer(item, False) for item in answer]
        if not isinstance(answer, dict):
            return answer
        return {key: (self._advice(item) if key == "next_actions" or (error and key in ADVICE)
                      else [self.answer(gate, True) for gate in item] if key == "gates" and isinstance(item, list)
                      else self.answer(item, False))
                for key, item in answer.items()}

    def _advice(self, value: Any) -> Any:
        if isinstance(value, list):
            return [self._advice(item) for item in value]
        return self.text(value) if isinstance(value, str) else value

    def schema(self, schema: Any) -> Any:
        """A tool's input schema with each description in it rewritten."""
        if isinstance(schema, list):
            return [self.schema(item) for item in schema]
        if not isinstance(schema, dict):
            return schema
        return {key: self.text(item) if key == "description" and isinstance(item, str) else self.schema(item)
                for key, item in schema.items()}


def _value(word: str) -> str:
    return json.dumps(word) if re.search(r"[\s,()]", word) else word
