"""The tool registry: one MCP tool per product command (cli.main.COMMANDS), named `<noun>_<verb>`.

A tool's input schema comes from its command's own options (argparse), so a tool takes what the command takes,
under the option's name with - as _, and the command's parser refuses as it does on the command line. A call runs
the command line in its own process and returns its JSON: the result on success, the refusal (code, message,
missing, expected, ...) as an error result. A result larger than INLINE_BYTES is written to the workspace, and the
tool returns its path, size and top-level keys, so a large answer does not fill the Agent's context. A long tool's
(LONG, LONG_READS) call runs as a task (tasks.py): the call answers a task id at once, and its command runs without a time limit.

The WRITES tools write the research ledger with the service's own profile. A file they read or a path they make is
named by a PATHS option, which must lie in the workspace (a relative path is taken from it). A file a command reads is
copied first, through the workspace with no link followed, into a directory of the service's own, and the command
reads the copy: the Agent shares the workspace and could otherwise swap a directory for a link between the check and
the read, and the command would read whatever the link names with the service's access. For the same reason a write
runs with that private directory as its TMPDIR, makes its --output there, and the service then copies what it made
into the workspace, again through no link and over no existing file; the answer names the workspace paths.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import jsonschema

from cli.common import RUNNER_EPILOG, RUNNER_REQUIRED, Command, _count
from ledger import server as ledger_server
from ledger.execution import WORKDIR_MARKER
from mcp_service import temporary
from shared import pools
from shared.errors import Refusal, WriteStatus
from shared.refusals import CATALOGUE, refuse

# Commands served now: those that write nothing (docs/plans/product-distribution-20261208.zh.md §5.3).
READ_ONLY = (("line", "list"), ("line", "progress"), ("candidate", "show"), ("candidate", "list"), ("hypothesis", "compare"),
             ("research", "status"), ("research", "runs"), ("research", "history"),
             ("research", "multiple-testing"), ("research", "graph"), ("research", "comparison"), ("ledger", "sql"),
             ("market", "coverage"), ("market", "state"), ("market", "bars"), ("research", "state"))
# The writes that run Docker (a replay's stages, a runtime image's probe), and so may outlast a client's wait for one
# call (§5.7): each runs as a task. So does replay report, which writes nothing to the ledger but reads a replay's
# directory (a long run's native reports are hundreds of MB, read for tens of seconds) and writes a source reviewer's,
# and market lifecycle, which reads every month's bars of the pool (about 90 s for the full market).
LONG = (("registration", "add"), ("source", "review"), ("replay", "explore"), ("replay", "precheck"),
        ("replay", "run"), ("replay", "reproduce"), ("line", "history"), ("replay", "report"),
        ("replay", "analyze"), ("replay", "source"), ("market", "lifecycle"))
# Those of them that wait in their command for room among the host's replays (replay.room), for hours on a small
# engine (a registration for its identity probe's, #6254): the tasks count them apart from the others (tasks.py RUNNING).
ROOM = (("registration", "add"), ("replay", "explore"), ("replay", "precheck"), ("replay", "run"), ("replay", "reproduce"), ("line", "history"),
        ("replay", "analyze"))
# The reads that decode the market's minute bars over a line's window (market.daily_returns, some 15 s of CPU for three
# years of the full pool), most of them growing with the ledger too: on a busy machine they passed TIMEOUT_SECONDS
# (#6458). Each runs as a task, in no replay's room.
LONG_READS = (("research", "status"), ("research", "runs"), ("research", "graph"), ("research", "comparison"),
              ("hypothesis", "compare"))
WRITES = (("line", "select"), ("line", "close"), ("candidate", "new"), ("candidate", "publish"),
          ("candidate", "export"), ("evidence", "add"), ("evidence", "export"), ("judgment", "add"), *LONG)
# The options of WRITES that name a file the command reads (INPUTS) or a new path it makes: in the workspace, nowhere
# else. A read-only tool takes none of them, so it changes no file either.
INPUTS = frozenset({"--summary", "--file", "--body", "--source", "--strategy-file", "--items", "--directory",
                    "--reproduction", "--first-precheck", "--script", "--inputs"})
OUTPUTS = frozenset({"--output", "--review"})
PATHS = INPUTS | OUTPUTS
INPUT_BYTES = 64 * 1024 * 1024  # evidence add's own limit for one file; one of WHOLE may be larger
CALL_BYTES = 4 * INPUT_BYTES  # all the files one call copies, in or out
TASK_BYTES = 64 * 2**30  # a task's: a replay's --output holds its native reports
# The inputs whose one file may be as large as all its call copies, by command: the directory `replay run` kept or
# `replay reproduce` wrote, which `replay report` reads back. Its account report alone passes INPUT_BYTES on an
# ordinary pool run (#6514), and the service copied all of it out under the same limit. It is still copied: the report
# checks the directory against the sealed capture and then reads its files again, so they must not change in between.
WHOLE = {("replay", "report"): frozenset({"--directory", "--reproduction", "--first-precheck"})}
CALL_FILES = 10_000
CALL_DEPTH = 64  # directory levels of a path below the workspace, and below a directory input or output
# Options no tool takes: the service reads its own ledger and market profiles, and --workers would let one call start
# any number of processes.
WITHHELD = frozenset({"--ledger", "--market", "--workers"})
# Of those, the two the service sets itself on every command that takes them (server.py --ledger, --market).
PROFILES = ("--ledger", "--market")
ROOT = Path(__file__).resolve().parents[1]  # where `python -m cli.main` finds the product, whatever the server's cwd
INLINE_BYTES = 64 * 1024
RESULT_BYTES = 32 * 1024 * 1024  # a larger answer is stopped, not kept in memory or written to the workspace
TIMEOUT_SECONDS = 50  # under Codex's 60 s per tool call (§5.7); a long tool runs as a task, without a limit
# A timed tool's command gives up on a ledger that does not answer in time to say so within TIMEOUT_SECONDS (#6301).
LEDGER_PATIENCE = 35
GRACE_SECONDS = 50  # a command sent SIGTERM is waited for this long (compose's stop_grace_period is 60 s)
# Where a command's stdout and stderr files are made: the container's own file system, not the service's TMPDIR,
# which compose mounts from the host. There, on Docker Desktop's file sharing (VirtioFS), an open file with no name
# answered fstat ENOENT while its replay ran, ending the call mid-replay (#5974).
OUTPUT_ROOT = "/tmp"
# The notes the product itself writes for the Agent beside a tool's output (a source reviewer's brief, a working
# copy's notes from candidate new and export), by the command that writes them. They are rewritten as they are copied
# into the workspace (wording.py); every other file, an exported evidence note too, is copied as made.
NOTES = {("replay", "report"): frozenset({"brief.md"}), ("replay", "precheck"): frozenset({"brief.md"}),
         ("candidate", "new"): frozenset({"AGENTS.md", "strategy-header.md"}),
         ("candidate", "export"): frozenset({"AGENTS.md", "strategy-header.md"})}
TASK_NOTE = ("Runs as a task: the call answers {task_id, state} at once; task_status shows its progress (the "
             "command's stderr as it runs), task_result its result, the command's own JSON or refusal; with "
             "wait_seconds either waits for the task's end.")


# What a tool does to what is there, which its listing tells a client that asks before a call (server.list_tools).
READS, ADDS, REMOVES = "reads", "adds", "removes"


class Words(Protocol):
    """wording.Wording, which imports this module."""

    def about(self, tool: Tool) -> Words: ...
    def text(self, text: str) -> str: ...
    def answer(self, answer: Any, error: bool) -> Any: ...


Started = Callable[[subprocess.Popen, Any], None]  # (the command's process, its stderr file)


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
    long: bool = False  # one of LONG or LONG_READS: a task
    runner: bool = False  # its command takes runner arguments after -- (the `runner` argument)


def registry(commands: list[Command], parser: argparse.ArgumentParser) -> dict[str, Tool]:
    """The tools of READ_ONLY and WRITES, from `commands` and the product `parser` (cli.main.build_parser)."""
    tools = {}
    for command in commands:
        if (command.noun, command.verb) not in (*READ_ONLY, *WRITES):
            continue
        verb = _verb_parser(parser, command.noun, command.verb)
        every = verb._actions
        writes = (command.noun, command.verb) in WRITES
        withheld = WITHHELD if writes else WITHHELD | PATHS
        actions = tuple(action for action in every if not isinstance(action, argparse._HelpAction)
                        and not withheld.intersection(action.option_strings))
        profiles = frozenset(option for action in every for option in action.option_strings if option in PROFILES)
        name = f"{command.noun}_{command.verb}".replace("-", "_")
        long = (command.noun, command.verb) in (*LONG, *LONG_READS)
        schema = _schema(actions, frozenset())
        if "--ledger" in profiles:  # a temporary ledger in place of the service's (ledgers.py)
            schema["properties"]["ledger"] = temporary.ARGUMENT
        if command.runner:
            schema["properties"]["runner"] = {"type": "array", "items": {"type": "string"},
                                              "description": RUNNER_ARGUMENT}
        description = _description(command, long)
        tools[name] = Tool(name, command.noun, command.verb, description, schema, actions, profiles, writes, long,
                           command.runner)
    missing = {*READ_ONLY, *WRITES} - {(tool.noun, tool.verb) for tool in tools.values()}
    if missing:
        raise RuntimeError(f"no product command for {sorted(missing)}")
    return tools


def _description(command: Command, long: bool) -> str:
    """What an Agent reads to choose and read the tool: the command's help line, what it writes and returns, and its
    notes, as one paragraph each, without the --help layout's column indent. How it refuses (cli.main.REFUSES) is
    left out: it is the same for every tool and arrives as the call's error result, code, message and next_actions
    included. What it returns stays, since it says how to read some fields (a verdict that decides nothing, a
    slice that is no fresh replay) and nothing else tells an Agent working through MCP."""
    writes, returns = command.contract
    return "\n\n".join(part for part in (f"{command.help}. Writes {writes}. Returns {returns}.", command.epilog,
                                           TASK_NOTE if long else None) if part)


def _runner_argument() -> str:
    """The `runner` argument's description: the runner arguments --help lists after a runner command (RUNNER_EPILOG),
    each option and its text on one line without the column layout. It sits on the argument the Agent fills rather
    than in the tool's description, which a client may cut (Claude Code keeps its first 4,096 characters)."""
    title, *lines = RUNNER_EPILOG.splitlines()
    options: list[list[str]] = []
    for line in lines:
        if line.startswith("  --"):
            options.append(line.strip().split("   ", 1))
        else:
            options[-1][1] += " " + line.strip()
    listed = "\n".join(f"{name}: {text.strip()}" for name, text in options)
    return (f"the runner arguments, each word one item, as given after the command line's {RUNNER_REQUIRED}, with "
            f"any of these ({title.removeprefix('runner arguments after -- (').rstrip('):')}):\n{listed}")


RUNNER_ARGUMENT = _runner_argument()


def _verb_parser(parser: argparse.ArgumentParser, noun: str, verb: str) -> argparse.ArgumentParser:
    nouns = next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))
    verbs = next(action for action in nouns.choices[noun]._actions if isinstance(action, argparse._SubParsersAction))
    return verbs.choices[verb]


def _schema(actions: tuple[argparse.Action, ...], required: frozenset[str]) -> dict[str, Any]:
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
        if action.help:  # as --help prints it: %% is %, %(default)s the default
            value["description"] = argparse.HelpFormatter("")._expand_help(action)
        if PATHS.intersection(action.option_strings):
            made = "" if INPUTS.intersection(action.option_strings) else (
                "; the service makes it in a directory of its own, then copies it to this path")
            value["description"] = (value.get("description", "") + f" (a path in the workspace{made}; a relative path "
                                    "is taken from the workspace)")
        if value.get("pattern") or value.get("items", {}).get("pattern"):
            # A positional or list value that starts with - would be read as an option (one that is withheld, too).
            value["description"] = value.get("description", "") + " (must not start with -)"
        properties[action.dest] = value
    return {"type": "object", "properties": properties, "additionalProperties": False,
            "required": [action.dest for action in actions if action.required or action.dest in required]}


def argv(tool: Tool, arguments: dict[str, Any], service: dict[str, str] | None = None,
         workspace: Path | None = None, staging: Staging | None = None) -> list[str]:
    """The command line of one call, with the service's own `service` profiles ({option: profile}) on a command that
    takes them and each PATHS value as its absolute path in `workspace`, or, with `staging`, as its private stand-in
    there (Staging.place); raises jsonschema.ValidationError when `arguments` do not fit the schema and a Refusal
    (USAGE_ERROR) when a path lies outside the workspace or an input is no regular file in it."""
    jsonschema.validate(arguments, tool.schema)
    if "ledger" in arguments and "--ledger" in tool.profiles:
        service = {**(service or {}), "--ledger": temporary.profile(arguments["ledger"])}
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
            if staging is not None and workspace is not None:
                items = [staging.place(item, workspace, action) for item in items]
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
    if tool.runner and arguments.get("runner"):
        line.extend(["--", *arguments["runner"]])
    return line


def invalid(name: str, schema: dict[str, Any], why: Exception) -> tuple[dict[str, Any], bool]:
    """The refusal of a call whose arguments the tool `name` does not take (outside `schema`, or no command line can
    carry them), naming the tool and the arguments it does take."""
    return refuse("USAGE_ERROR", f"{name}: {getattr(why, 'message', why)}",
                  expected=", ".join(schema["properties"]) or "no arguments").as_dict(), True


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


class Staging:
    """One write's private directory (the service's, not the workspace): the copies of the files it reads, the paths
    it makes, and its TMPDIR. Every walk of the workspace opens each directory from the workspace root down without
    following a link and makes nothing over an existing name, so a link the Agent swaps in after _in_workspace
    resolved a path is refused, never followed with the service's access."""

    def __init__(self, root: Path, limit: int = CALL_BYTES, words: Words | None = None,
                 noted: frozenset[str] = frozenset(), whole: frozenset[str] = frozenset()) -> None:
        self.root = root
        self.limit = limit
        self.whole = whole  # the input options whose one file may be as large as `limit` (WHOLE)
        self.words = words  # the rewrite of a note it copies out, so the note names tools
        self.noted = noted  # the names of the notes the product writes for this command (NOTES)
        self.outputs: list[tuple[Path, Path, str]] = []  # (the staged output, the workspace path it becomes, its option)
        self.renames: list[tuple[str, str]] = []  # (a staged path, the workspace path the answer names instead)
        self.bytes = 0
        self.files = 0
        self.stopped = False  # whether a signal ended the command, or the service did
        self.copying: Path | None = None  # what copy_out is copying, which a failed os.read or os.write does not name

    def place(self, path: str, workspace: Path, action: argparse.Action) -> str:
        """The stand-in for the workspace path `path` (an _in_workspace answer): a copy of an INPUTS file or tree, or
        a free path for an OUTPUTS option."""
        option = action.option_strings[-1]
        root = Path(os.path.realpath(workspace))
        parts = Path(path).relative_to(root).parts
        home = Path(tempfile.mkdtemp(dir=self.root))
        staged = home / parts[-1]
        if not INPUTS.intersection(action.option_strings):
            with _walk(root, parts[:-1], option, create=False) as parent:
                if parent is not None and _exists(parent, parts[-1]):
                    raise refuse("PATH_EXISTS", f"{option} {path} already exists", missing=(option,),
                                 expected="a path that does not exist yet")
            self.outputs.append((staged, Path(path), option))
        else:
            with _walk(root, parts[:-1], option, create=False) as parent:
                if parent is None:
                    raise refuse("USAGE_ERROR", f"{option} {path} is not in the workspace", missing=(option,))
                self._copy_in(parent, parts[-1], staged, option, path,
                              self.limit if option in self.whole else INPUT_BYTES)
        # temporary_path names the resolved path; the longer spelling goes first, as on macOS /tmp/x is the tail of /private/tmp/x
        for spelling in sorted({str(home), os.path.realpath(home)}, key=len, reverse=True):
            self.renames.append((spelling, str(Path(path).parent)))
        return str(staged)

    def _count(self, size: int, option: str) -> None:
        self.bytes += size
        self.files += 1
        if self.bytes > self.limit or self.files > CALL_FILES:
            raise refuse("USAGE_ERROR", f"{option}: one call copies at most {CALL_FILES} files and {self.limit} bytes",
                         missing=(option,))

    def _copy_in(self, parent: int, name: str, target: Path, option: str, shown: str, most: int,
                 depth: int = 0) -> None:
        """Copy the workspace's `name` in the open directory `parent` to `target`, no file of it over `most` bytes."""
        try:  # O_NONBLOCK: a FIFO in its place is refused below rather than waited on
            source = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        except OSError as exc:
            raise refuse("USAGE_ERROR", f"{option} {shown} cannot be read ({exc.strerror}); a link is refused",
                         missing=(option,), expected="a regular file or directory in the workspace") from exc
        try:
            mode = os.fstat(source).st_mode
            if stat.S_ISDIR(mode):
                if depth >= CALL_DEPTH:
                    raise refuse("USAGE_ERROR", f"{option} {shown} is more than {CALL_DEPTH} directories deep",
                                 missing=(option,))
                target.mkdir()
                self._count(0, option)
                for entry in sorted(os.listdir(source)):  # listing it is also what _refresh does
                    self._copy_in(source, entry, target / entry, option, f"{shown}/{entry}", most, depth + 1)
                return
            if not stat.S_ISREG(mode):
                raise refuse("USAGE_ERROR", f"{option} {shown} is no regular file or directory", missing=(option,))
            with open(target, "xb") as writer:
                copied = 0
                while chunk := os.read(source, 1 << 20):
                    copied += len(chunk)
                    if copied > most:
                        raise refuse("USAGE_ERROR", f"{option} {shown} is over {most} bytes", missing=(option,))
                    writer.write(chunk)
            self._count(copied, option)
        finally:
            os.close(source)

    def copy_out(self, workspace: Path, kept: bool = False) -> None:
        """Copy what each output made (the staged path and what the command put beside it) into the workspace,
        refusing PATH_EXISTS before copying anything when a name is taken. `kept` (a failed command's output, kept for
        diagnosis) skips what is no regular file or directory instead of refusing it."""
        root = Path(os.path.realpath(workspace))
        for staged, wanted, option in self.outputs:
            made = sorted(os.listdir(staged.parent))
            if not made:
                continue
            self._measure(staged.parent, 0, option)
            parts = wanted.relative_to(root).parts
            for _ in parts[:-1]:  # each parent directory it may make, counted before any is made
                self._count(0, option)
            with _walk(root, parts[:-1], option, create=True) as parent:
                if parent is None:  # the Agent removed a directory just made
                    raise refuse("TOOL_FAILED", f"{wanted.parent} went away while the output was copied in")
                taken = [name for name in made if _exists(parent, name)]
                if taken:
                    raise refuse("PATH_EXISTS", f"{', '.join(taken)} already in {wanted.parent}; nothing was "
                                                "copied there", missing=(option,),
                                 expected="a path that does not exist yet")
                for name in made:
                    self._copy_out(staged.parent / name, parent, name, kept)

    def _measure(self, made: Path, depth: int, option: str) -> None:
        """Count what a command made against the call's limits before any of it is copied, so a copy that would pass
        them is refused before it starts rather than half done."""
        with os.scandir(made) as entries:  # closed when a limit refuses midway
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    if depth >= CALL_DEPTH:
                        raise refuse("TOOL_FAILED", f"the command made more than {CALL_DEPTH} directory levels")
                    self._count(0, option)
                    self._measure(Path(entry.path), depth + 1, option)
                else:
                    self._count(entry.stat(follow_symlinks=False).st_size, option)

    def _copy_out(self, source: Path, parent: int, name: str, kept: bool = False) -> None:
        self.copying = source
        info = source.lstat()
        if stat.S_ISDIR(info.st_mode):
            os.mkdir(name, 0o755, dir_fd=parent)
            directory = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            try:
                for entry in sorted(os.listdir(source)):
                    self._copy_out(source / entry, directory, entry, kept)
            finally:
                os.close(directory)
        elif stat.S_ISREG(info.st_mode):
            # Opened without following a link or waiting on a FIFO: a stage still running could swap one in.
            try:
                source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except OSError:
                if kept:  # what a failed stage left unreadable is left out, as a link or a FIFO is
                    return
                raise
            with os.fdopen(source_fd, "rb") as reader:
                if not stat.S_ISREG(os.fstat(reader.fileno()).st_mode):
                    raise refuse("TOOL_FAILED", f"{name} changed while the output was copied")
                descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=parent)
                with os.fdopen(descriptor, "wb") as writer:
                    if self.words is not None and name in self.noted:  # counted in _measure, so bounded
                        data = reader.read()
                        with contextlib.suppress(UnicodeDecodeError):
                            data = self.words.text(data.decode("utf-8")).encode("utf-8")
                        writer.write(data)
                    while chunk := reader.read(1 << 20):
                        writer.write(chunk)
        elif not kept:
            raise refuse("TOOL_FAILED", f"the command made {name}, which is no regular file or directory")

    def rename(self, printed: Any) -> Any:
        """`printed` with every staged path it names replaced by the workspace path it stands for."""
        if isinstance(printed, str):  # a path, or a message that names one
            for staged, shown in self.renames:
                printed = printed.replace(staged, shown)
            return printed
        if isinstance(printed, list):
            return [self.rename(item) for item in printed]
        if isinstance(printed, dict):
            return {key: self.rename(value) for key, value in printed.items()}
        return printed


def _exists(parent: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def _refresh(directory: int) -> None:
    """Have the file system look again at what `directory` holds. On Docker Desktop's file sharing (VirtioFS) the
    service's container keeps a name, size and file it saw a moment ago for seconds after the Agent rewrote, renamed
    or made it on the host, and a read then gives the new bytes cut at the old size, or the old file (#5831); listing
    the directory brings in each entry as the host has it now."""
    os.listdir(directory)


@contextlib.contextmanager
def _walk(root: Path, parts: tuple[str, ...], option: str, *, create: bool) -> Iterator[int | None]:
    """The directory `parts` below `root`, opened without following a link, made where missing with `create`; None
    when it is missing without `create`. A path deeper than CALL_DEPTH is refused before anything is opened or made;
    each parent is closed once its child is open, so a walk holds two descriptors at most."""
    if len(parts) > CALL_DEPTH:
        raise refuse("USAGE_ERROR", f"{option} is more than {CALL_DEPTH} directories deep in the workspace",
                     missing=(option,))
    current = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        _refresh(current)
        for part in parts:
            if create and not _exists(current, part):
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, 0o755, dir_fd=current)
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current)
            except FileNotFoundError:
                yield None
                return
            except OSError as exc:
                raise refuse("USAGE_ERROR", f"{option}: {part} is no directory of the workspace ({exc.strerror}); a "
                                            f"link is refused", missing=(option,)) from exc
            os.close(current)
            current = child
            _refresh(current)
        yield current
    finally:
        os.close(current)


def call(tool: Tool, arguments: dict[str, Any], workspace: Path, service: dict[str, str] | None = None,
         started: Started | None = None, words: Words | None = None) -> tuple[Any, bool]:
    """(the JSON the command printed, whether it is an error) for one call of `tool`; `started` is called with the
    command's process and its stderr file once it runs (tasks.py); `words` rewrites what the call writes into the
    workspace for the Agent, a result too large to answer inline (_inline) and the product's notes (NOTES); the
    server rewrites what is answered. The call's private directory goes with it, unless it holds the --output of a
    stopped replay: its trial may still be unsealed (the ledger stopped too), and is then sealed from it by the
    replay's watch or at the service's next start (sweep.py, #6313)."""
    staging = Staging(Path(tempfile.mkdtemp(prefix="mcp-call-")), TASK_BYTES if tool.long else CALL_BYTES,
                      None if words is None else words.about(tool),
                      NOTES.get((tool.noun, tool.verb), frozenset()),
                      WHOLE.get((tool.noun, tool.verb), frozenset()))  # the service's own, not the workspace
    try:
        return _call(tool, arguments, workspace, service, staging, started)
    finally:
        if not (staging.stopped and any((made / WORKDIR_MARKER).is_file() for made, *_ in staging.outputs)):
            shutil.rmtree(staging.root, ignore_errors=True)


def tool_failed(tool: Tool, stage: str, error: OSError | str, path: Any = None,
                wrote: WriteStatus = "unknown") -> dict[str, Any]:
    """TOOL_FAILED for the service's own failure (the workspace gone, a full disk) in one `stage` of a call, naming
    the path the error concerns (an os.read, os.write or os.fstat error names none, so `path` is said). `wrote` is
    what a write tool wrote by then: unknown once its command started and before it answered, as a replay commits its
    trial before its container starts (#5971, #5973); a read-only tool writes nothing."""
    if isinstance(error, OSError) and error.filename is None and path is not None:
        error = f"{error} ({path})"
    return refuse("TOOL_FAILED", f"{tool.name}: {stage}: {error}",
                  write_status=wrote if tool.writes else "not_written").as_dict()


def _call(tool: Tool, arguments: dict[str, Any], workspace: Path, service: dict[str, str] | None,
          staging: Staging, started: Started | None) -> tuple[Any, bool]:
    try:
        line = argv(tool, arguments, service, workspace, staging)
    except (jsonschema.ValidationError, ValueError) as unfit:  # a ValueError: a NUL byte or a lone surrogate in a path
        return invalid(tool.name, tool.schema, unfit)
    except Refusal as refusal:
        return refusal.as_dict(), True
    except OSError as lost:
        return tool_failed(tool, "copying its inputs from the workspace", lost, workspace, "not_written"), True
    staging.stopped = True  # unless it ends by itself: _run stops it when it raises
    try:
        # A task keeps the service's own TMPDIR, which names its replays' inputs volumes for docker-api-mcp (§5.4); its
        # --output is still made in its private directory, which lies in that TMPDIR.
        done = (_run(command(line), None, None, started) if tool.long
                else _run(command(line), staging.root if tool.writes else None, TIMEOUT_SECONDS))
        staging.stopped = done.returncode < 0 or done.returncode == 128 + signal.SIGTERM
        if done.returncode < 0:
            print(f"{tool.name}: its command was ended by signal {-done.returncode} "
                  f"({signal.strsignal(-done.returncode)})", file=sys.stderr)
    except ValueError as unfit:  # a NUL byte or a lone surrogate in a value
        return invalid(tool.name, tool.schema, unfit)
    except Refusal as refusal:  # stopped at its time limit or answer size: what a write wrote by then is unknown
        return refuse(refusal.code, refusal.message, write_status="unknown" if tool.writes else "not_written"
                      ).as_dict(), True
    except OSError as lost:
        return tool_failed(tool, "running the command", lost, f"its output files in {OUTPUT_ROOT}"), True
    finally:
        _log_limits(tool.name)
    try:
        printed, error = printed_json(done)
    except ValueError as failed:
        return tool_failed(tool, "reading its answer", str(failed)), True
    try:
        if not error:
            staging.copy_out(workspace)
        elif tool.long:  # a failed replay keeps its --output for diagnosis (replay/entry.py), which its refusal names
            with contextlib.suppress(Refusal, OSError):  # the answer stays the command's refusal
                staging.copy_out(workspace, kept=True)
        return _inline(tool, staging.rename(printed), error, workspace, staging.words), error
    except Refusal as refusal:  # a write that answered wrote what it answered, whatever its copy-out says
        return {**refusal.as_dict(), **({"write_status": "written"} if tool.writes and not error else {}),
                **_answered(staging, printed),
                # Another path (PATH_EXISTS) would run a replay again; an export is only made again.
                **({"next_actions": list(CATALOGUE["TOOL_FAILED"])} if tool.long and not error else {})}, True
    except OSError as lost:
        return {**tool_failed(tool, "copying its output into the workspace", lost,
                              staging.rename(str(staging.copying)), "unknown" if error else "written"),
                **_answered(staging, printed)}, True


def _answered(staging: Staging, printed: Any) -> dict[str, Any]:
    """The command's own answer beside the refusal of its copy-out, which would else lose the trial it recorded and
    what it found (#6605); past INLINE_BYTES its trial_id alone."""
    answer = staging.rename(printed)
    if len(json.dumps(answer, ensure_ascii=False).encode()) > INLINE_BYTES:
        answer = {"trial_id": answer["trial_id"]} if isinstance(answer, dict) and "trial_id" in answer else None
    return {} if answer is None else {"answer": answer}


_MET = pools._met()  # the container's limit counters as the service last read them, first at its start
_MET_LOCK = threading.Lock()


def _log_limits(ended: str) -> None:
    """Name in the service's log (stderr, `docker logs`) each time the container met a limit since the last
    command ended: at its memory limit the kernel kills one process of the container, a command or a temporary
    ledger's Dolt server sooner than the service, and nothing else records it once the task is forgotten (#6192)."""
    global _MET
    with _MET_LOCK:  # each event is named once, also when two commands end together or a counter is not read once
        refused, killed = (now - then for now, then in zip(pools._met(), _MET, strict=True))
        _MET = (_MET[0] + max(refused, 0), _MET[1] + max(killed, 0))
    if refused > 0:
        print(f"limit: this container's process limit (pids.max) refused {refused} threads or processes, "
              f"seen as {ended} ended", file=sys.stderr)
    if killed > 0:
        print(f"limit: the kernel killed {killed} processes at this container's memory limit (memory.max), "
              f"seen as {ended} ended", file=sys.stderr)


def printed_json(done: subprocess.CompletedProcess[str]) -> tuple[Any, bool]:
    """(the JSON a finished command printed, whether it is an error): on stdout, an error when it exited non-zero, or
    else its refusal on stderr; a ValueError when it printed neither."""
    with contextlib.suppress(ValueError):
        return _last_json(done.stdout), done.returncode != 0
    with contextlib.suppress(ValueError):
        return _last_json(done.stderr), True
    raise ValueError(f"it exited {done.returncode} without a JSON result: {done.stderr[-2000:]}")


def _last_json(stream: str) -> Any:
    """The JSON a command printed last: the whole stream, or what follows its last line that starts a JSON object, as
    a refusal follows a long command's progress lines on stderr (line history's)."""
    try:
        return json.loads(stream)
    except ValueError:
        start = stream.rfind("\n{")
        while start >= 0:
            with contextlib.suppress(ValueError):
                return json.loads(stream[start + 1:])
            start = stream.rfind("\n{", 0, start)
        raise


def _run(argv: list[str], temporary: Path | None, timeout: float | None, started: Started | None = None) -> subprocess.CompletedProcess[str]:
    """Run one command line in its own process group, with `temporary` (a write's private directory) as its TMPDIR, so
    a timeout (none with `timeout` None) or an oversized answer stops it and every process it started. Its output goes
    to files, read only once it is known to be at most RESULT_BYTES."""
    # A command starts with one OpenBLAS thread, not one per CPU: they only count against this service's process limit,
    # 15 for each command that runs (#6151).
    environment = {**os.environ, "OPENBLAS_NUM_THREADS": "1",
                   **({"TMPDIR": str(temporary)} if temporary is not None else {}),
                   **({ledger_server.PATIENCE: str(LEDGER_PATIENCE)} if timeout is not None else {})}
    with tempfile.TemporaryFile(dir=OUTPUT_ROOT) as stdout, tempfile.TemporaryFile(dir=OUTPUT_ROOT) as stderr:
        process = subprocess.Popen(argv, cwd=ROOT, stdout=stdout, stderr=stderr, start_new_session=True,
                                   env=environment)
        try:
            if started is not None:
                started(process, stderr)
            deadline = None if timeout is None else time.monotonic() + timeout
            while process.poll() is None:
                if deadline is not None and time.monotonic() > deadline:
                    raise refuse("TOOL_TIMEOUT", f"did not finish within {timeout} s")
                if max(os.fstat(stdout.fileno()).st_size, os.fstat(stderr.fileno()).st_size) > RESULT_BYTES:
                    raise refuse("TOOL_FAILED", f"its answer passed {RESULT_BYTES} bytes; narrow the call")
                time.sleep(0.05)
        except Refusal:  # its time limit or answer size
            _kill(process)
            raise
        except BaseException:
            # The service's own failure while it runs: the command must not outlive its call, whose end removes
            # the private directory a replay's --output (its working directory) lies in. SIGTERM first, so a replay
            # seals its trial as interrupted (#5974).
            with contextlib.suppress(ProcessLookupError):
                process.send_signal(signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(GRACE_SECONDS)
            _kill(process)
            raise
        with contextlib.suppress(ProcessLookupError):  # whatever the command left running in its group
            os.killpg(process.pid, signal.SIGKILL)
        if max(os.fstat(stdout.fileno()).st_size, os.fstat(stderr.fileno()).st_size) > RESULT_BYTES:
            raise refuse("TOOL_FAILED", f"its answer passed {RESULT_BYTES} bytes; narrow the call")
        stdout.seek(0)
        stderr.seek(0)
        return subprocess.CompletedProcess(argv, process.returncode, stdout.read().decode(errors="replace"),
                                           stderr.read().decode(errors="replace"))


def _kill(process: subprocess.Popen) -> None:
    """Stop the command and every process it started."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def command(line: list[str]) -> list[str]:
    return [sys.executable, "-m", "cli.main", *line]


def _inline(tool: Tool, printed: Any, error: bool, workspace: Path, words: Words | None = None) -> Any:
    text = json.dumps(printed, ensure_ascii=False)
    if len(text.encode()) <= INLINE_BYTES:
        return printed
    if words is not None:  # the file is what the Agent reads, so it names tools as an answer does
        text = json.dumps(words.answer(printed, error), ensure_ascii=False)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    outputs = workspace / "outputs"
    path = outputs / f"{tool.name}-{stamp}-{secrets.token_hex(4)}.json"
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

