"""Read-only viewers (distribution plan §5.3): the source a replay runs, the Nautilus it calls, and a run's kept files.

A source review checks every native call against the pinned image, and the skills cite engine files; over MCP the
Agent has no checkout. source_read and source_search serve this service's own product tree, which carries the replay
inputs of the runtime image it pairs new registrations with (.github/scripts/replay-pair.py), and the installed
`nautilus_trader` package of its uv.lock, whose `.pyi` stubs hold the compiled signatures. A line registered on an
older pair keeps that image (replay/entry.py), whose files may differ. Of the product tree only git-tracked regular
files are served, so nothing a checkout keeps beside them (an env file, a virtual environment) can be read.

A search runs in a process of its own under the short tools' time limit: a pattern Python matches slowly holds the
interpreter's lock, and in the service's own process would stall every other call.

A replay that fails after its trial was written keeps its working directory in this service's temporary directory
for diagnosis and names it on stderr ("replay directory kept for diagnosis: …"), which task_status shows; run_files
lists and reads the files in it (stage logs, the failure record). It follows no link: a stage could have left one.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from mcp_service import tools
from shared.refusals import refuse

NAUTILUS = "nautilus_trader"
_spec = importlib.util.find_spec(NAUTILUS)  # found, not imported: the service never loads the engine itself
assert _spec is not None and _spec.submodule_search_locations
PACKAGE = Path(_spec.submodule_search_locations[0]).resolve()
LINES = 400  # lines one read answers by default
MAX_LINES = 2000
FILE_BYTES = 4 * 1024 * 1024  # a larger file is no source to read here
MATCHES = 100
LINE_CHARS = 300
KEPT = re.compile(r"replay-run-[A-Za-z0-9_]+\Z")  # replay/entry.py's mkdtemp prefix
FILES = 1000  # files run_files lists
SEARCH = (sys.executable, "-m", "mcp_service.viewers")  # a search's own process

_window = {"offset": {"type": "integer", "minimum": 1, "description": "the first line, from 1 (default 1)"},
           "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LINES,
                     "description": f"at most this many lines (default {LINES})"}}
_source = ("a file of the product (a git-tracked path such as engine/run.py) or of the Nautilus package, "
           "under nautilus_trader/ (such as nautilus_trader/trading/__init__.pyi)")
TOOLS = {  # (description, input schema, what it does)
    "source_read": (f"Read {_source}: this service's product at its version, whose replay inputs are those of the "
                    "runtime new registrations pair with (a line registered on an older pair keeps that image), and "
                    "the Nautilus it calls (its `.pyi` stubs hold the compiled signatures). Answers the lines asked "
                    "for and the file's line count.",
                    {"type": "object", "properties": {"path": {"type": "string", "description": _source}, **_window},
                     "required": ["path"], "additionalProperties": False}, tools.READS),
    "source_search": ("Search the product's git-tracked files and the Nautilus package (`.pyi` stubs included) "
                      f"for a Python regular expression, line by line: at most {MATCHES} matches, each with its "
                      "path, line number and text.",
                      {"type": "object", "properties": {
                          "pattern": {"type": "string", "description": "a Python regular expression"},
                          "path": {"type": "string", "description": "only files under this directory or this file "
                                                                    "(default: all; nautilus_trader for the package)"}},
                       "required": ["pattern"], "additionalProperties": False}, tools.READS),
    "run_files": ("List or read the files a failed replay kept for diagnosis (stage logs, the failure record): "
                  "`directory` is the replay-run-… name its stderr gave (task_status). Without `path` it lists the "
                  "files and their sizes; with one it reads its lines.",
                  {"type": "object", "properties": {
                      "directory": {"type": "string", "pattern": "^replay-run-[A-Za-z0-9_]+$",
                                    "description": "the kept directory's name, replay-run-…"},
                      "path": {"type": "string", "description": "a file in it, relative to it"}, **_window},
                   "required": ["directory"], "additionalProperties": False}, tools.READS),
}


@functools.cache
def tracked() -> frozenset[str]:
    """The product's git-tracked files that exist here."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=tools.ROOT, capture_output=True, check=True).stdout
    return frozenset(name for name in listed.decode().split("\0")
                     if name and (tools.ROOT / name).is_file() and not (tools.ROOT / name).is_symlink())


@functools.cache
def package() -> frozenset[str]:
    """The Nautilus package's text files, as nautilus_trader/… paths."""
    return frozenset(f"{NAUTILUS}/{path.relative_to(PACKAGE)}" for path in PACKAGE.rglob("*")
                     if path.suffix in (".py", ".pyi", ".pyx", ".pxd", ".md", ".txt") and path.is_file()
                     and not path.is_symlink())


def _file(name: str) -> Path:
    """The served file `name` (a product or package path); USAGE_ERROR for any other."""
    clean = os.path.normpath(name).lstrip("/") if name else ""
    if clean != name.strip("/") or clean.startswith(".."):
        raise refuse("USAGE_ERROR", f"{name} is no plain relative path", missing=("path",), expected=_source)
    if clean in tracked():
        return tools.ROOT / clean
    if clean in package():
        return PACKAGE / clean.removeprefix(f"{NAUTILUS}/")
    raise refuse("USAGE_ERROR", f"{name} is no served file", missing=("path",), expected=_source)


def _lines(path: Path, shown: str, arguments: dict[str, Any], opened: int | None = None) -> dict[str, Any]:
    descriptor = opened if opened is not None else os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as file:
        if os.fstat(file.fileno()).st_size > FILE_BYTES:
            raise refuse("USAGE_ERROR", f"{shown} is over {FILE_BYTES} bytes", missing=("path",))
        data = file.read()
    if b"\0" in data[:8192]:
        raise refuse("USAGE_ERROR", f"{shown} is no text file", missing=("path",))
    every = data.decode(errors="replace").splitlines()
    offset, limit = arguments.get("offset", 1), arguments.get("limit", LINES)
    return {"path": shown, "offset": offset, "lines": every[offset - 1:offset - 1 + limit], "total_lines": len(every)}


def read(arguments: dict[str, Any]) -> dict[str, Any]:
    name = arguments["path"].strip("/")
    return _lines(_file(name), name, arguments)


def search(arguments: dict[str, Any]) -> dict[str, Any]:
    """source_search, in a process of its own (_search there) stopped after the short tools' time limit."""
    try:
        re.compile(arguments["pattern"])
    except re.error as invalid:
        raise refuse("USAGE_ERROR", f"pattern: {invalid}", missing=("pattern",)) from None
    done = tools._run([*SEARCH, json.dumps(arguments)], None, tools.TIMEOUT_SECONDS)
    if done.returncode != 0:
        raise refuse("TOOL_FAILED", f"source_search exited {done.returncode}: {done.stderr[-2000:]}")
    return json.loads(done.stdout)


def _search(arguments: dict[str, Any]) -> dict[str, Any]:
    pattern = re.compile(arguments["pattern"])
    under = arguments.get("path", "").strip("/")
    matches: list[dict[str, Any]] = []
    for name in sorted(tracked() | package()):
        if under and name != under and not name.startswith(f"{under}/"):
            continue
        path = tools.ROOT / name if name in tracked() else PACKAGE / name.removeprefix(f"{NAUTILUS}/")
        try:
            text = path.read_bytes()
        except OSError:
            continue
        if len(text) > FILE_BYTES or b"\0" in text[:8192]:
            continue
        for number, line in enumerate(text.decode(errors="replace").splitlines(), 1):
            if pattern.search(line):
                if len(matches) == MATCHES:
                    return {"matches": matches, "truncated": True}
                matches.append({"path": name, "line": number, "text": line[:LINE_CHARS]})
    return {"matches": matches, "truncated": False}


def _kept(directory: str) -> int:
    """An open descriptor of the kept directory `directory` in this service's temporary directory, opened without
    following a link; DIRECTORY_NOT_FOUND unless it is one."""
    if not KEPT.match(directory):
        raise refuse("USAGE_ERROR", f"{directory} is no replay-run-… name", missing=("directory",))
    try:
        return os.open(Path(tempfile.gettempdir()) / directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise refuse("DIRECTORY_NOT_FOUND", f"no kept replay directory {directory}", missing=("directory",),
                     expected="the replay-run-… name a failed replay's stderr gave") from None


def files(arguments: dict[str, Any]) -> dict[str, Any]:
    root = _kept(arguments["directory"])
    try:
        if "path" not in arguments:
            return {"directory": arguments["directory"], **_listing(root)}
        parts = Path(arguments["path"]).parts
        if not parts or any(part in ("", ".", "..") for part in parts) or Path(arguments["path"]).is_absolute():
            raise refuse("USAGE_ERROR", f"{arguments['path']} is no relative path in the directory", missing=("path",))
        parent = root
        try:
            for part in parts[:-1]:
                parent = _opened(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent), parent,
                                 root)
            # Non-blocking: a stage may have left a FIFO, which a plain open would wait on.
            descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        except (OSError, ValueError):  # a ValueError: a NUL byte or a lone surrogate
            raise refuse("USAGE_ERROR", f"{arguments['path']} is no file in {arguments['directory']}",
                         missing=("path",)) from None
        finally:
            if parent != root:
                os.close(parent)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise refuse("USAGE_ERROR", f"{arguments['path']} is no regular file", missing=("path",))
        return {"directory": arguments["directory"], **_lines(Path(arguments["path"]), arguments["path"], arguments,
                                                              descriptor)}
    finally:
        os.close(root)


def _opened(descriptor: int, previous: int, root: int) -> int:
    if previous != root:
        os.close(previous)
    return descriptor


def _listing(root: int) -> dict[str, Any]:
    """The regular files under the open directory `root`, walked without following a link."""
    found: list[dict[str, Any]] = []
    for top, _, names, top_fd in os.fwalk(dir_fd=root, follow_symlinks=False):
        for name in sorted(names):
            info = os.stat(name, dir_fd=top_fd, follow_symlinks=False)
            if stat.S_ISREG(info.st_mode):
                if len(found) == FILES:
                    return {"files": found, "truncated": True}
                found.append({"path": os.path.normpath(os.path.join(top, name)), "bytes": info.st_size})
    return {"files": found, "truncated": False}


if __name__ == "__main__":  # search's own process
    print(json.dumps(_search(json.loads(sys.argv[1]))))
