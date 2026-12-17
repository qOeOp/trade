"""The tool registry: one MCP tool per product command (cli.main.COMMANDS), named `<noun>_<verb>`.

A tool's input schema comes from its command's own options (argparse), so a tool takes what the command takes,
under the option's name with - as _, and the command's parser refuses as it does on the command line. A call runs
the command line in its own process and returns its JSON: the result on success, the refusal (code, message,
missing, expected, ...) as an error result. A result larger than INLINE_BYTES is written to the workspace, and the
tool returns its path, size and top-level keys, so a large answer does not fill the Agent's context.
"""

from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

from cli.common import Command, refusal_json
from shared.refusals import refuse

# Commands served now: those that write nothing (docs/plans/product-distribution-20261208.zh.md §5.3).
READ_ONLY = (("line", "list"), ("candidate", "show"), ("candidate", "list"), ("hypothesis", "compare"),
             ("research", "status"), ("research", "runs"), ("research", "history"), ("research", "unchanged"),
             ("research", "counts"), ("research", "multiple-testing"), ("research", "graph"),
             ("research", "comparison"), ("ledger", "sql"), ("market", "coverage"), ("market", "state"),
             ("market", "bars"), ("replay", "report"))
# Options no tool takes: the service reads its own ledger and market profiles, and a path option would name a file
# or directory of the service, not of the Agent's workspace.
WITHHELD = frozenset({"--ledger", "--market", "--output", "--review", "--directory"})
INLINE_BYTES = 64 * 1024
TIMEOUT_SECONDS = 50  # under Codex's 60 s per tool call (§5.7); the long commands come as tasks later


@dataclass(frozen=True)
class Tool:
    name: str
    noun: str
    verb: str
    description: str
    schema: dict[str, Any]
    actions: tuple[argparse.Action, ...]  # the command's own options this tool takes, in their parser order


def registry(commands: list[Command], parser: argparse.ArgumentParser) -> dict[str, Tool]:
    """The tools of READ_ONLY, from `commands` and the product `parser` (cli.main.build_parser)."""
    tools = {}
    for command in commands:
        if (command.noun, command.verb) not in READ_ONLY:
            continue
        actions = tuple(action for action in _verb_parser(parser, command.noun, command.verb)._actions
                        if not isinstance(action, argparse._HelpAction)
                        and not WITHHELD.intersection(action.option_strings))
        name = f"{command.noun}_{command.verb}".replace("-", "_")
        reads, writes, returns, refuses = command.contract
        tools[name] = Tool(name, command.noun, command.verb,
                           f"{command.help}.\nreads: {reads}\nreturns: {returns}\nrefuses: {refuses}",
                           _schema(actions), actions)
    missing = set(READ_ONLY) - {(tool.noun, tool.verb) for tool in tools.values()}
    if missing:
        raise RuntimeError(f"no product command for {sorted(missing)}")
    return tools


def _verb_parser(parser: argparse.ArgumentParser, noun: str, verb: str) -> argparse.ArgumentParser:
    nouns = next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))
    verbs = next(action for action in nouns.choices[noun]._actions if isinstance(action, argparse._SubParsersAction))
    return verbs.choices[verb]


def _schema(actions: tuple[argparse.Action, ...]) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for action in actions:
        if isinstance(action, argparse._StoreTrueAction):
            value: dict[str, Any] = {"type": "boolean"}
        else:
            value = {"type": "integer"} if action.type is int else {"type": "string"}
            if action.choices:
                value["enum"] = list(action.choices)
            if action.nargs in ("+", "*"):
                value = {"type": "array", "items": value, **({"minItems": 1} if action.nargs == "+" else {})}
        if action.help:
            value["description"] = action.help
        properties[action.dest] = value
    return {"type": "object", "properties": properties, "additionalProperties": False,
            "required": [action.dest for action in actions if action.required]}


def argv(tool: Tool, arguments: dict[str, Any]) -> list[str]:
    """The command line of one call; raises jsonschema.ValidationError when `arguments` do not fit the schema."""
    jsonschema.validate(arguments, tool.schema)
    line = [tool.noun, tool.verb]
    for action in tool.actions:
        if action.dest not in arguments:
            continue
        value = arguments[action.dest]
        if not action.option_strings:
            line.append(str(value))
        elif isinstance(action, argparse._StoreTrueAction):
            line.extend([action.option_strings[-1]] if value else [])
        elif isinstance(value, list):
            line.extend([action.option_strings[-1], *map(str, value)])
        else:
            line.append(f"{action.option_strings[-1]}={value}")  # one word, so a value starting with - stays a value
    return line


def call(tool: Tool, arguments: dict[str, Any], workspace: Path) -> tuple[Any, bool]:
    """(the JSON the command printed, whether it is an error) for one call of `tool`."""
    try:
        line = argv(tool, arguments)
    except jsonschema.ValidationError as invalid:
        return refusal_json(refuse("USAGE_ERROR", f"{tool.name}: {invalid.message}",
                                   expected=", ".join(tool.schema["properties"]) or "no arguments")), True
    try:
        done = subprocess.run([sys.executable, "-m", "cli.main", *line], capture_output=True, text=True,
                              timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return refusal_json(refuse("TOOL_TIMEOUT", f"{tool.name} did not finish within {TIMEOUT_SECONDS} s")), True
    for stream, error in ((done.stdout, done.returncode != 0), (done.stderr, True)):
        try:
            printed = json.loads(stream)
        except ValueError:
            continue
        return _inline(tool.name, printed, workspace), error
    return refusal_json(refuse("TOOL_FAILED", f"{tool.name} exited {done.returncode} without a JSON result: "
                                              f"{done.stderr[-2000:]}")), True


def _inline(name: str, printed: Any, workspace: Path) -> Any:
    text = json.dumps(printed, ensure_ascii=False)
    if len(text.encode()) <= INLINE_BYTES:
        return printed
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = workspace / "outputs" / f"{name}-{stamp}-{secrets.token_hex(4)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    keys = sorted(printed) if isinstance(printed, dict) else None
    return {"output_file": str(path.relative_to(workspace)), "bytes": len(text.encode()), "keys": keys,
            "items": len(printed) if isinstance(printed, list) else None}

