"""The tool registry: one MCP tool per product command (cli.main.COMMANDS), named `<noun>_<verb>`.

A tool's input schema comes from its command's own options (argparse), so a tool takes what the command takes,
under the option's name with - as _, and the command's parser refuses as it does on the command line. A call runs
the command line in its own process and returns its JSON: the result on success, the refusal (code, message,
missing, expected, ...) as an error result. A result larger than INLINE_BYTES is written to the workspace, and the
tool returns its path, size and top-level keys, so a large answer does not fill the Agent's context.

The WRITES tools write the research ledger with the service's own profile. A file they read or a path they make is
named by a PATHS option, which must lie in the workspace (a relative path is taken from it). A file a command reads is
copied first, through the workspace with no link followed, into a directory of the service's own, and the command
reads the copy: the Agent shares the workspace and could otherwise swap a directory for a link between the check and
the read. Every write runs with the workspace as its TMPDIR, so a new working copy a command makes "under the
temporary root" is made there, where the Agent reads it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

from cli.common import Command, _count, refusal_json
from shared.errors import Refusal
from shared.refusals import refuse

# Commands served now: those that write nothing (docs/plans/product-distribution-20261208.zh.md §5.3).
READ_ONLY = (("line", "list"), ("candidate", "show"), ("candidate", "list"), ("hypothesis", "compare"),
             ("research", "status"), ("research", "runs"), ("research", "history"), ("research", "unchanged"),
             ("research", "counts"), ("research", "multiple-testing"), ("research", "graph"),
             ("research", "comparison"), ("ledger", "sql"), ("market", "coverage"), ("market", "state"),
             ("market", "bars"), ("replay", "report"))
# The writes that run within one call and need neither Docker nor the product checkout's origin/main: registration,
# replay, source review (it resolves a runtime image) and line history come with the long tasks and code identity.
WRITES = (("line", "select"), ("line", "targets"), ("line", "close"), ("candidate", "new"), ("candidate", "publish"),
          ("candidate", "export"), ("evidence", "add"), ("evidence", "export"), ("judgment", "add"))
# The options of WRITES that name a file the command reads (INPUTS) or a new path it makes: in the workspace, nowhere
# else. A read-only tool takes none of them, so it changes no file either.
INPUTS = frozenset({"--summary", "--file", "--body"})
PATHS = INPUTS | {"--output"}
INPUT_BYTES = 64 * 1024 * 1024  # evidence add's own limit for one file, the largest any of them reads
# Options no tool takes: the service reads its own ledger and market profiles, these path options would name a file or
# directory of the service, not of the Agent's workspace (--reproduction is a cache directory, --lifecycle-bundle
# needs --ledger), and --workers would let one call start any number of processes.
WITHHELD = frozenset({"--ledger", "--market", "--review", "--directory", "--reproduction",
                      "--reproduction-trial", "--lifecycle-bundle", "--workers"})
# Of those, the two the service sets itself on every command that takes them (server.py --ledger, --market).
PROFILES = ("--ledger", "--market")
ROOT = Path(__file__).resolve().parents[1]  # where `python -m cli.main` finds the product, whatever the server's cwd
INLINE_BYTES = 64 * 1024
RESULT_BYTES = 32 * 1024 * 1024  # a larger answer is stopped, not kept in memory or written to the workspace
TIMEOUT_SECONDS = 50  # under Codex's 60 s per tool call (§5.7); the long commands come as tasks later


@dataclass(frozen=True)
class Tool:
    name: str
    noun: str
    verb: str
    description: str
    schema: dict[str, Any]
    actions: tuple[argparse.Action, ...]  # the command's own options this tool takes, in their parser order
    profiles: frozenset[str]  # the PROFILES options its command takes, which the service fills in
    writes: bool  # one of WRITES


def registry(commands: list[Command], parser: argparse.ArgumentParser) -> dict[str, Tool]:
    """The tools of READ_ONLY and WRITES, from `commands` and the product `parser` (cli.main.build_parser)."""
    tools = {}
    for command in commands:
        if (command.noun, command.verb) not in (*READ_ONLY, *WRITES):
            continue
        every = _verb_parser(parser, command.noun, command.verb)._actions
        writes = (command.noun, command.verb) in WRITES
        withheld = WITHHELD if writes else WITHHELD | PATHS
        actions = tuple(action for action in every if not isinstance(action, argparse._HelpAction)
                        and not withheld.intersection(action.option_strings))
        profiles = frozenset(option for action in every for option in action.option_strings if option in PROFILES)
        name = f"{command.noun}_{command.verb}".replace("-", "_")
        reads, changes, returns, refuses = command.contract
        tools[name] = Tool(name, command.noun, command.verb,
                           f"{command.help}.\nreads: {reads}\nwrites: {changes}\nreturns: {returns}\nrefuses: {refuses}",
                           _schema(actions), actions, profiles, writes)
    missing = {*READ_ONLY, *WRITES} - {(tool.noun, tool.verb) for tool in tools.values()}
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
        elif isinstance(action, argparse._AppendAction):  # the option once per item
            value = {"type": "array", "items": {"type": "string"}, "minItems": 1}
        else:
            value = ({"type": "integer"} if action.type is int else {"type": "integer", "minimum": 1}
                     if action.type is _count else {"type": "string", "pattern": "^[^-]"}
                     if not action.option_strings or action.nargs in ("+", "*") else {"type": "string"})
            if action.choices:
                value["enum"] = list(action.choices)
            if action.nargs in ("+", "*"):
                value = {"type": "array", "items": value, **({"minItems": 1} if action.nargs == "+" else {})}
        if action.help:
            value["description"] = action.help
        if PATHS.intersection(action.option_strings):
            value["description"] = (value.get("description", "") + " (a path in the workspace; a relative path is "
                                    "taken from the workspace)")
        if value.get("pattern") or value.get("items", {}).get("pattern"):
            # A positional or list value that starts with - would be read as an option (one that is withheld, too).
            value["description"] = value.get("description", "") + " (must not start with -)"
        properties[action.dest] = value
    return {"type": "object", "properties": properties, "additionalProperties": False,
            "required": [action.dest for action in actions if action.required]}


def argv(tool: Tool, arguments: dict[str, Any], service: dict[str, str] | None = None,
         workspace: Path | None = None, staging: Path | None = None) -> list[str]:
    """The command line of one call, with the service's own `service` profiles ({option: profile}) on a command that
    takes them and each PATHS value as its absolute path in `workspace`, or, with `staging`, each INPUTS file as its
    copy there (_copy_in); raises jsonschema.ValidationError when `arguments` do not fit the schema and a Refusal
    (USAGE_ERROR) when a path lies outside the workspace or an input is no regular file in it."""
    jsonschema.validate(arguments, tool.schema)
    line = [tool.noun, tool.verb,
            *(f"{option}={profile}" for option, profile in sorted((service or {}).items()) if option in tool.profiles)]
    for action in tool.actions:
        if action.dest not in arguments:
            continue
        value = arguments[action.dest]
        if isinstance(value, float):  # jsonschema takes 3.0 as an integer, the command's parser does not
            value = int(value)
        if PATHS.intersection(action.option_strings):
            items = [_in_workspace(item, workspace, action) for item in (value if isinstance(value, list) else [value])]
            if staging is not None and workspace is not None and INPUTS.intersection(action.option_strings):
                items = [_copy_in(item, workspace, staging, action) for item in items]
            value = items if isinstance(value, list) else items[0]
        if not action.option_strings:
            line.append(str(value))
        elif isinstance(action, argparse._StoreTrueAction):
            line.extend([action.option_strings[-1]] if value else [])
        elif isinstance(action, argparse._AppendAction):
            line.extend(f"{action.option_strings[-1]}={item}" for item in value)
        elif isinstance(value, list):
            line.extend([action.option_strings[-1], *map(str, value)])
        else:
            line.append(f"{action.option_strings[-1]}={value}")  # one word, so a value starting with - stays a value
    return line


def _in_workspace(value: str, workspace: Path | None, action: argparse.Action) -> str:
    """`value` as an absolute path, refused unless it resolves (links followed) to a path strictly in `workspace`."""
    option = action.option_strings[-1]
    if workspace is None:
        raise refuse("USAGE_ERROR", f"{option} names a path, and this service has no workspace")
    root = Path(os.path.realpath(workspace))
    resolved = Path(os.path.realpath(root / value))  # an absolute value replaces the root
    if resolved == root or not resolved.is_relative_to(root):
        raise refuse("USAGE_ERROR", f"{option} {value} is not in the workspace", missing=(option,),
                     expected=f"a path in {root}")
    return str(resolved)


def _copy_in(path: str, workspace: Path, staging: Path, action: argparse.Action) -> str:
    """Copy the workspace file `path` (an _in_workspace answer) to a new directory under `staging`, under its own
    name, opening each directory from the workspace down and the file itself without following a link, and answer
    the copy's path. A link swapped in after _in_workspace resolved the path is refused, not followed."""
    option = action.option_strings[-1]
    root = Path(os.path.realpath(workspace))
    parts = Path(path).relative_to(root).parts
    descriptors = [os.open(root, os.O_RDONLY | os.O_DIRECTORY)]
    try:
        for part in parts[:-1]:
            descriptors.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptors[-1]))
        # O_NONBLOCK: a FIFO in its place is refused below rather than waited on.
        source = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptors[-1])
    except OSError as exc:
        raise refuse("USAGE_ERROR", f"{option} {path} is no regular file in the workspace ({exc.strerror})",
                     missing=(option,), expected=f"a regular file in {root}, reached through no link") from exc
    finally:
        for descriptor in descriptors:
            os.close(descriptor)
    if not stat.S_ISREG(os.fstat(source).st_mode):
        os.close(source)
        raise refuse("USAGE_ERROR", f"{option} {path} is no regular file", missing=(option,))
    with os.fdopen(source, "rb") as reader:
        target = Path(tempfile.mkdtemp(dir=staging)) / parts[-1]
        with open(target, "xb") as writer:
            copied = 0
            while chunk := reader.read(1 << 20):
                copied += len(chunk)
                if copied > INPUT_BYTES:
                    raise refuse("USAGE_ERROR", f"{option} {path} is over {INPUT_BYTES} bytes", missing=(option,))
                writer.write(chunk)
    return str(target)


def call(tool: Tool, arguments: dict[str, Any], workspace: Path,
         service: dict[str, str] | None = None) -> tuple[Any, bool]:
    """(the JSON the command printed, whether it is an error) for one call of `tool`."""
    with tempfile.TemporaryDirectory(prefix="mcp-inputs-") as staging:  # the service's own, not the workspace
        return _call(tool, arguments, workspace, service, Path(staging))


def _call(tool: Tool, arguments: dict[str, Any], workspace: Path, service: dict[str, str] | None,
          staging: Path) -> tuple[Any, bool]:
    try:
        line = argv(tool, arguments, service, workspace, staging)
    except jsonschema.ValidationError as invalid:
        return refusal_json(refuse("USAGE_ERROR", f"{tool.name}: {invalid.message}",
                                   expected=", ".join(tool.schema["properties"]) or "no arguments")), True
    except Refusal as refusal:
        return refusal_json(refusal), True
    try:
        done = _run(command(line), workspace if tool.writes else None)
    except ValueError as invalid:  # a NUL byte or a lone surrogate in a value
        return refusal_json(refuse("USAGE_ERROR", f"{tool.name}: {invalid}",
                                   expected=", ".join(tool.schema["properties"]) or "no arguments")), True
    except Refusal as refusal:
        return refusal_json(refusal), True
    for stream, error in ((done.stdout, done.returncode != 0), (done.stderr, True)):
        try:
            printed = json.loads(stream)
        except ValueError:
            continue
        try:
            return _inline(tool.name, printed, workspace), error
        except Refusal as refusal:
            return refusal_json(refusal), True
    return refusal_json(refuse("TOOL_FAILED", f"{tool.name} exited {done.returncode} without a JSON result: "
                                              f"{done.stderr[-2000:]}")), True


def _run(argv: list[str], workspace: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run one command line in its own process group, with `workspace` (a write's) as its TMPDIR, so a timeout or an
    oversized answer stops it and every process it started. Its output goes to files, read only once it is known to
    be at most RESULT_BYTES."""
    environment = {**os.environ, **({"TMPDIR": str(workspace)} if workspace is not None else {})}
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(argv, cwd=ROOT, stdout=stdout, stderr=stderr, start_new_session=True,
                                   env=environment)
        deadline = time.monotonic() + TIMEOUT_SECONDS
        stopped = None
        while process.poll() is None:
            if time.monotonic() > deadline:
                stopped = refuse("TOOL_TIMEOUT", f"did not finish within {TIMEOUT_SECONDS} s")
            elif max(os.fstat(stdout.fileno()).st_size, os.fstat(stderr.fileno()).st_size) > RESULT_BYTES:
                stopped = refuse("TOOL_FAILED", f"its answer passed {RESULT_BYTES} bytes; narrow the call")
            if stopped:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise stopped
            time.sleep(0.05)
        with contextlib.suppress(ProcessLookupError):  # whatever the command left running in its group
            os.killpg(process.pid, signal.SIGKILL)
        if max(os.fstat(stdout.fileno()).st_size, os.fstat(stderr.fileno()).st_size) > RESULT_BYTES:
            raise refuse("TOOL_FAILED", f"its answer passed {RESULT_BYTES} bytes; narrow the call")
        stdout.seek(0)
        stderr.seek(0)
        return subprocess.CompletedProcess(argv, process.returncode, stdout.read().decode(errors="replace"),
                                           stderr.read().decode(errors="replace"))


def command(line: list[str]) -> list[str]:
    return [sys.executable, "-m", "cli.main", *line]


def _inline(name: str, printed: Any, workspace: Path) -> Any:
    text = json.dumps(printed, ensure_ascii=False)
    if len(text.encode()) <= INLINE_BYTES:
        return printed
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    outputs = workspace / "outputs"
    path = outputs / f"{name}-{stamp}-{secrets.token_hex(4)}.json"
    try:
        with contextlib.suppress(FileExistsError):
            outputs.mkdir()
        # The directory is opened without following a link, and the file made inside that open directory, so a
        # link put in its place between the two cannot send the write elsewhere.
        directory = os.open(outputs, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            descriptor = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644,
                                 dir_fd=directory)
        finally:
            os.close(directory)
    except OSError as failed:
        raise refuse("TOOL_FAILED", f"{outputs} is not a directory of the workspace ({failed.strerror}); "
                                    f"the {len(text.encode())}-byte result was not written") from None
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
    keys = sorted(printed) if isinstance(printed, dict) else None
    return {"output_file": str(path.relative_to(workspace)), "bytes": len(text.encode()), "keys": keys,
            "items": len(printed) if isinstance(printed, list) else None}

