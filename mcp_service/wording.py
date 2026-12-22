"""What reaches an MCP client names tools and their arguments, not command lines and flags (#5846).

The product's refusals, next steps, help and the notes it writes speak to a command-line Agent: `judgment add --kind
interpretation`, --variants K. An Agent over MCP has no command line, only the tools, so the service rewrites that
wording where it crosses into a client, from the same registry the tools are built from: a served command line in
backquotes becomes its tool call (`judgment_add(kind=interpretation)`), a command line no tool runs is marked as the
operator's, and a flag becomes the argument that carries it (`variants`). It rewrites only the advice: a refusal's
message, missing, expected and next_actions, each next_actions of a result, the tools' own descriptions and the
notes the product writes for an Agent (tools.NOTES); never a record, a row, a source or an exported file, which keep
their bytes.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
from collections.abc import Iterable
from typing import Any

from cli.common import Command
from mcp_service import tools as registry_tools

FLAG = re.compile(r"(?<![\w-])--([a-z][a-z0-9]*(?:-[a-z0-9]+)*)(?![\w-])")
# A temporary ledger as the command line names it, by name or by its profile file (ledger temp's, outside the
# profile directory), and as the `ledger` argument takes it (temporary.ARGUMENT).
TEMPORARY = re.compile(r"(?:^|/)(temp-[0-9a-f]{8})(?:\.json)?$")
SPAN = re.compile(r"`([^`]*)`")
ADVICE = ("message", "missing", "expected", "next_actions")  # a refusal's or a gate's fields an Agent acts on
OPERATOR = " (a command line for the operator; no tool runs it)"


class Wording:
    """The rewrite for one registry: `tools` the command tools (tools.registry), `listed` every tool name the service
    lists (a command such as `ledger temp` may be served by a tool of its own), `commands` every product command."""

    def __init__(self, tools: dict[str, registry_tools.Tool], listed: Iterable[str], commands: list[Command]) -> None:
        self.tools = {(tool.noun, tool.verb): tool for tool in tools.values()}
        listed = set(listed)
        self.served = {(c.noun, c.verb): f"{c.noun}_{c.verb}".replace("-", "_") for c in commands
                       if f"{c.noun}_{c.verb}".replace("-", "_") in listed}
        self.unserved = {(c.noun, c.verb) for c in commands} - set(self.served)
        names: dict[str, set[str]] = {}
        for tool in tools.values():
            for action in tool.actions:
                for option in action.option_strings:
                    names.setdefault(option, set()).add(action.dest)
        # An option every tool takes under one argument name is that name; else its own name with _ for -.
        self.options = {option: dests.pop() if len(dests) == 1 else option[2:].replace("-", "_")
                        for option, dests in names.items()}
        pairs = sorted((f"{noun} {verb}" for noun, verb in {*self.served, *self.unserved}), key=len, reverse=True)
        self.command = re.compile(rf"(?<![\w-])({'|'.join(map(re.escape, pairs))})(?![\w-])")
        # A command line outside backquotes: the command and the flags (with their values) right after it.
        self.bare = re.compile(rf"(?<![\w`-])({'|'.join(map(re.escape, pairs))})((?:\s+--[a-z][\w-]*"
                               rf"(?:[= ](?!--)[^\s,;)`]+)?)+)")

    # --- text

    def text(self, text: str, tool: registry_tools.Tool | None = None) -> str:
        """`text` with each command line and flag in it as the tool call or argument an MCP Agent gives; a flag
        alone is `tool`'s argument when `tool` (the one that answered or is described) takes it."""
        if not isinstance(text, str) or ("--" not in text and "`" not in text and not self.command.search(text)):
            return text
        if FLAG.fullmatch(text):  # a missing field's item, `--output`
            return self._argument(text, tool)
        out, at = [], 0
        for span in SPAN.finditer(text):
            out.append(self._prose(text[at:span.start()], tool))
            out.append(self._span(span.group(1), tool))
            at = span.end()
        out.append(self._prose(text[at:], tool))
        return "".join(out)

    def _prose(self, text: str, tool: registry_tools.Tool | None) -> str:
        text = self.bare.sub(lambda found: self._call(found.group(1), found.group(2)), text)
        return FLAG.sub(lambda found: f"`{self._argument(found.group(0), tool)}`", text)

    def _span(self, inner: str, tool: registry_tools.Tool | None) -> str:
        found = self.command.match(inner.strip())
        if found is None:
            return "`" + FLAG.sub(lambda flag: self._argument(flag.group(0), tool), inner) + "`"
        return self._call(found.group(1), inner.strip()[found.end():])

    def _argument(self, option: str, tool: registry_tools.Tool | None = None) -> str:
        if option == "--help":
            return "description"  # the tool's own, which says what --help says
        own = next((action.dest for action in (tool.actions if tool else ()) if option in action.option_strings),
                   None)
        return own or self.options.get(option, option[2:].replace("-", "_"))

    def _call(self, pair: str, rest: str) -> str:
        """The tool call of the command line `pair rest` (rest: its words after the command)."""
        noun, verb = pair.split(" ", 1)
        if (noun, verb) not in self.served:
            shown = FLAG.sub(lambda flag: self._argument(flag.group(0)), rest)
            return f"`{pair}{shown}`{OPERATOR}"
        name = self.served[(noun, verb)]
        tool = self.tools.get((noun, verb))
        try:
            words = shlex.split(rest)
        except ValueError:  # an unbalanced quote: the words as they are
            words = rest.split()
        arguments = self._arguments(tool, words)
        return f"`{name}({', '.join(arguments)})`" if arguments else f"`{name}`"

    def _arguments(self, tool: registry_tools.Tool | None, words: list[str]) -> list[str]:
        actions = {option: action for action in (tool.actions if tool else ()) for option in action.option_strings}
        positionals = [action for action in (tool.actions if tool else ()) if not action.option_strings]
        arguments, index = [], 0
        while index < len(words):
            word = words[index]
            index += 1
            if word == "--":  # the runner arguments
                arguments.append(f"runner={json.dumps(words[index:])}")
                break
            if not word.startswith("--"):
                name = positionals.pop(0).dest if positionals else "value"
                arguments.append(f"{name}={_value(word)}")
                continue
            option, given, value = word.partition("=")
            if option in registry_tools.WITHHELD - {"--ledger"}:  # the service sets it
                if not given and index < len(words) and not words[index].startswith("--"):
                    index += 1
                continue
            if option == "--ledger":  # only a temporary ledger is an argument; any other is the service's own
                if not given and index < len(words) and not words[index].startswith("--"):
                    value, given = words[index], "="
                    index += 1
                temporary = TEMPORARY.search(value)
                if temporary:
                    arguments.append(f"ledger={temporary.group(1)}")
                continue
            action = actions.get(option)
            flag = isinstance(action, argparse._StoreTrueAction)
            if not given and not flag and index < len(words) and not words[index].startswith("--"):
                value, given = words[index], "="
                index += 1
            arguments.append(f"{self._argument(option, tool)}={_value(value) if given else 'true' if flag or action is None else '...'}")
        return arguments

    # --- answers

    def answer(self, answer: Any, error: bool, tool: registry_tools.Tool | None = None) -> Any:
        """`tool`'s answer with its advice rewritten: a refusal's ADVICE fields, each gate's (research_state's
        line.gates, refusals it holds), each next_actions at any depth; nothing else, so a stored record that has a
        code and a message (a problem reason) keeps its bytes."""
        return self._walk(answer, tool, top=error)

    def _walk(self, value: Any, tool: registry_tools.Tool | None, top: bool = False) -> Any:
        if isinstance(value, list):
            return [self._walk(item, tool) for item in value]
        if not isinstance(value, dict):
            return value
        return {key: (self._advice(item, tool) if key == "next_actions" or (top and key in ADVICE)
                      else [self._walk(gate, tool, top=True) for gate in item]
                      if key == "gates" and isinstance(item, list) else self._walk(item, tool))
                for key, item in value.items()}

    def schema(self, schema: Any, tool: registry_tools.Tool | None = None) -> Any:
        """`tool`'s input schema with each description in it rewritten."""
        if isinstance(schema, list):
            return [self.schema(item, tool) for item in schema]
        if not isinstance(schema, dict):
            return schema
        return {key: self.text(item, tool) if key == "description" and isinstance(item, str)
                else self.schema(item, tool)
                for key, item in schema.items()}

    def _advice(self, value: Any, tool: registry_tools.Tool | None) -> Any:
        if isinstance(value, str):
            return self.text(value, tool)
        if isinstance(value, list):
            return [self._advice(item, tool) for item in value]
        return value


def _value(word: str) -> str:
    return json.dumps(word) if re.search(r"[\s,()]", word) else word
