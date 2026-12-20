"""The entry container's MCP server over standard input and output (`python -m entry`).

The Agent starts one entry container per session (`docker run -i --rm`, distribution plan §4.2). It answers at once,
lists the research tools before the services run (`tools.json`, made at image build time by
`python -m mcp_service.listing`), and forwards each research call to the services' MCP server over the dedicated
`mcp` network, which it joins through the Docker connection (§5.1). Before forwarding it checks:

- the services run this entry image's version (§5.6): older services wait for an upgrade, newer ones mean this
  session started before the plugin was upgraded and the Agent restarts;
- before registration, replay and the history test, that this version is the newest release of its version line
  (§7; a newer line waits for the user's confirmation, §4.7, so research goes on on the old line's newest patch):
  the release list is read here, since the service image reads no network, once per ten minutes. Until the plugin
  repository exists the list is this repository's GitHub releases.

Its own tools: `status` reports the three versions; `prepare`, `check_environment` and `prepare_status` start the
setup container and read its progress (entry/setup.py). Setup and upgrade themselves are the setup container's (§4.2).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import contextvars
from dataclasses import dataclass, field
import http.client
import json
import os
from pathlib import Path
import re
import socket
import time
from typing import Any
import urllib.request

import anyio
import mcp
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
import mcp_types as types

from entry.setup import Setup, SetupRefused


SERVICE = "http://mcp:13340/mcp"  # the services' MCP server, by its compose name on the `mcp` network
NETWORK = "trade-ide_mcp"  # the compose project's `mcp` network (deploy/compose.yaml, project trade-ide)
SOCKET = "/var/run/docker.sock"
RELEASES = "https://api.github.com/repos/qOeOp/trade/releases?per_page=100"
RELEASE_SECONDS = 600  # one read of the release list serves the calls of the next ten minutes
# §7: these read the release list first: the tools of `registration add`, `replay run` and `line history`, which the
# services serve once they come with the long tasks (mcp_service/tools.py WRITES); until then they are unknown tools.
RELEASE_CHECKED = frozenset({"registration_add", "replay_run", "line_history"})
CALL_SECONDS = 55  # a forwarded call, joining and checks included, answers within Codex's 60 s; long work is a task
JOIN_SECONDS = 30  # a Docker API step, at most; less when the call has less time left (_left)
LIST_SECONDS = 15  # a read of the release list, at most; less when the call has less time left
# When the call in progress must have answered (a time.monotonic() value): the Docker join and the release read cap
# their socket timeouts at the time left, so a thread a timed-out call leaves behind ends with it (anyio copies this
# into the worker thread). A DNS lookup takes no timeout and can outlast it.
DEADLINE: contextvars.ContextVar[float | None] = contextvars.ContextVar("deadline", default=None)
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)\Z")
INSTRUCTIONS = ("Research tools of trade-research, forwarded to the local services, and `status`, which reports this "
                "plugin's version, the services' and the newest release. A refusal (code, message, next_actions) "
                "says what to do; an upgrade is the user's, in the IDE or by updating the plugin.")


def parse(version: str) -> tuple[int, int, int]:
    found = VERSION.fullmatch(version.strip())
    if found is None:
        raise ValueError(f"not a release version: {version!r}")
    major, minor, patch = (int(part) for part in found.groups())
    return major, minor, patch


def line(version: tuple[int, int, int]) -> tuple[int, ...]:
    """A version's line, as deploy/generation.py line: the minor version before 1.0, the major from 1.0."""
    return version[:2] if version[0] == 0 else version[:1]


def refusal(code: str, message: str, *actions: str) -> dict:
    return {"code": code, "message": message, "next_actions": list(actions)}


class Unlisted(ValueError):
    """The release list was read and names no release of this version's line."""


def _left(cap: float) -> float:
    """`cap` seconds, or the time the call in progress has left when that is less; TimeoutError when none is."""
    deadline = DEADLINE.get()
    if deadline is None:
        return cap
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("the call has no time left")
    return min(cap, left)


class Refused(Exception):
    def __init__(self, answer: dict):
        super().__init__(answer["message"])
        self.answer = answer


def join_network(socket_path: str = SOCKET, network: str = NETWORK, container: str | None = None) -> None:
    """Connect this container to the services' `mcp` network through the Docker API; already connected is fine."""
    container = container or socket.gethostname()  # Docker names a container's host after its id

    class Connection(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(_left(JOIN_SECONDS))
            self.sock.connect(socket_path)

    connection = Connection("docker")
    try:
        connection.request("POST", f"/networks/{network}/connect", json.dumps({"Container": container}),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        body = response.read().decode(errors="replace")
    except (OSError, http.client.HTTPException) as error:
        raise Refused(refusal("SERVICES_UNREACHABLE", f"the Docker connection {socket_path} cannot be used: {error}",
                              "Check the plugin's Docker connection setting, then call `status`.")) from error
    finally:
        connection.close()
    if response.status == 200 or (response.status == 403 and "already exists" in body):
        return
    if response.status == 404 and f"network {network}" in body:
        raise Refused(refusal("SERVICES_NOT_READY", f"the services' network {network} does not exist yet",
                              "Start or set up the services, then call `status`."))
    raise Refused(refusal("SERVICES_UNREACHABLE", f"Docker refused to join {network}: {response.status} {body[:300]}",
                          "Call `status` again; if it persists, check Docker."))


def releases(url: str = RELEASES) -> list[tuple[int, int, int]]:
    """The published release versions of the release list (drafts, pre-releases and other tags left out)."""
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "trade-entry"})
    with urllib.request.urlopen(request, timeout=_left(LIST_SECONDS)) as response:
        listed = json.load(response)
    found = []
    for item in listed:
        if item.get("draft") or item.get("prerelease"):
            continue
        try:
            found.append(parse(str(item.get("tag_name", ""))))
        except ValueError:
            continue
    if not found:
        raise ValueError("the release list names no release")
    return found


@dataclass
class Entry:
    """What a session's entry server knows and reaches; tests replace the three callables."""
    version: str
    tools: list[dict]
    service: Callable[[], Any] = lambda: SERVICE  # what `mcp.Client` connects to
    join: Callable[[], None] = join_network
    listed: Callable[[], list[tuple[int, int, int]]] = releases
    clock: Callable[[], float] = time.monotonic
    setup: Setup | None = None  # the setup tools' reach; None lists them but refuses their calls
    _release: tuple[float, list[tuple[int, int, int]]] | None = field(default=None, init=False)

    def released(self) -> list[tuple[int, int, int]]:
        if self._release is None or self.clock() - self._release[0] > RELEASE_SECONDS:
            self._release = (self.clock(), self.listed())
        return self._release[1]

    def newest(self) -> tuple[str, str]:
        """The newest release of this version's line, and the newest release of any line."""
        found = self.released()
        own = line(parse(self.version))
        same = [version for version in found if line(version) == own]
        if not same:  # a list that names nothing of this line cannot say this version is its newest
            raise Unlisted(f"the release list names no release of this version's line ({self.version})")
        text = lambda version: ".".join(map(str, version))  # noqa: E731
        return text(max(same)), text(max(found))


def _version_refusal(own: str, services: str) -> dict | None:
    """Whether the services may run this session's tools (§5.6): None when they run this version."""
    try:
        found = parse(services)
    except ValueError:
        return refusal("SERVICES_VERSION_UNKNOWN", f"the local services report no release version ({services!r})",
                       "Ask the user to set up the services from this plugin's release.")
    if found == parse(own):
        return None
    if found < parse(own):
        return refusal("UPGRADE_REQUIRED", f"the local services run {services}, older than this plugin's {own}",
                       "Ask the user to upgrade the services (the IDE shows the upgrade), then call the tool again.")
    return refusal("RESTART_AGENT", f"the local services run {services}, not this session's {own}: this session "
                                    "started before the plugin changed",
                   "Ask the user to restart the Agent, so the session runs the plugin's current version.")


async def _release_refusal(entry: Entry) -> dict | None:
    """Whether this version is the newest release of its line (§7): None when it is."""
    try:
        newest, _ = await anyio.to_thread.run_sync(entry.newest, abandon_on_cancel=True)
    except Unlisted as error:
        return refusal("RELEASE_NOT_LISTED", str(error),
                       "Ask the user to update the plugin to a listed release, then restart the Agent.")
    except Exception as error:  # noqa: BLE001 - any failure to read the list refuses, as a missing fetch did
        return refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {error}",
                       "Check the network, then call the tool again; research waits for the list.")
    if parse(newest) > parse(entry.version):
        return refusal("UPGRADE_REQUIRED", f"release {newest} is newer than this plugin's {entry.version}: research "
                                           "runs on the newest release of its line",
                       "Ask the user to update the plugin, then restart the Agent.")
    return None


async def _services_version(entry: Entry) -> tuple[str | None, dict | None]:
    """The services' version, or None and the refusal that says why they gave none."""
    try:
        await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
        async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
            info = client.server_info
            return (info.version if info else None), None
    except Refused as refused:
        return None, refused.answer
    except Exception as error:  # noqa: BLE001 - status reports what it cannot reach
        return None, refusal("SERVICES_NOT_READY", f"the services do not answer: {error}",
                             "Start or set up the services, then call `status` again.")


async def _newest(entry: Entry) -> tuple[str | None, str | None, dict | None]:
    """The newest release of this version's line and of any line, or Nones and the refusal that says why."""
    try:
        newest, any_line = await anyio.to_thread.run_sync(entry.newest, abandon_on_cancel=True)
        return newest, any_line, None
    except Unlisted as error:
        return None, None, refusal("RELEASE_NOT_LISTED", str(error),
                                   "Ask the user to update the plugin to a listed release, then restart the Agent.")
    except Exception as error:  # noqa: BLE001
        return None, None, refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {error}",
                                   "Check the network, then call `status` again.")


async def _status(entry: Entry) -> dict:
    """Each part on its own bound, side by side, so one that hangs neither hides nor delays the other's answer."""
    part = CALL_SECONDS * 0.9  # within the call's own bound, which stays the backstop
    found: dict[str, Any] = {}

    async def services() -> None:
        try:
            with anyio.fail_after(part):
                found["services"], found["services_refusal"] = await _services_version(entry)
        except TimeoutError:
            found["services"], found["services_refusal"] = None, refusal(
                "SERVICES_NOT_READY", f"the services did not answer within {part:g} s",
                "Start or set up the services, then call `status` again.")

    async def releases() -> None:
        try:
            with anyio.fail_after(part):
                found["newest_in_line"], found["newest_release"], found["release_refusal"] = await _newest(entry)
        except TimeoutError:
            found["newest_in_line"] = found["newest_release"] = None
            found["release_refusal"] = refusal("RELEASE_LIST_UNREADABLE", f"the release list was not read within "
                                                                          f"{part:g} s",
                                               "Check the network, then call `status` again.")

    async with anyio.create_task_group() as group:
        group.start_soon(services)
        group.start_soon(releases)
    answer: dict[str, Any] = {"version": entry.version, "services": found["services"],
                              "newest_in_line": found["newest_in_line"], "newest_release": found["newest_release"]}
    mismatch = _version_refusal(entry.version, answer["services"]) if answer["services"] else None
    answer["research"] = "ready" if answer["services"] and mismatch is None else "waiting"
    if mismatch or found["services_refusal"]:
        answer["services_refusal"] = mismatch or found["services_refusal"]
    if found["release_refusal"]:
        answer["release_refusal"] = found["release_refusal"]
    return answer


async def _forward(entry: Entry, name: str, arguments: dict) -> types.CallToolResult:
    await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
    try:
        client = mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS)
        await client.__aenter__()
    except Exception as error:  # noqa: BLE001
        raise Refused(refusal("SERVICES_NOT_READY", f"the services do not answer: {error}",
                              "Call `status`; the services may still be starting.")) from error
    try:
        info = client.server_info
        mismatch = _version_refusal(entry.version, info.version if info else "")
        if mismatch is None and name in RELEASE_CHECKED:
            mismatch = await _release_refusal(entry)
        if mismatch is not None:
            raise Refused(mismatch)
        try:
            return await client.call_tool(name, arguments)
        except Exception as error:  # noqa: BLE001 - a dropped connection or a timeout is the services', said as such
            raise Refused(refusal("SERVICES_FAILED", f"the services did not answer {name}: {error}",
                                  "Call `status`; read the result with the matching read tool before repeating a "
                                  "write.")) from error
    finally:
        await client.__aexit__(None, None, None)


def _answer(value: dict, error: bool) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
                                structured_content=value, is_error=error)


STATUS = types.Tool(name="status", description=(
    "This plugin's version, the local services' version, the newest release of this version line and of any line "
    "(a newer line waits for the user's confirmation in the IDE), and whether research can run (`research`: ready "
    "or waiting, with the refusal that says why)."),
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True))


EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
PREPARE = types.Tool(name="prepare", description=(
    "Set up the local services, or bring them to this plugin's version within its version line, in a background "
    "setup container; returns a task id at once (read it with `prepare_status`). Starting it is the user's ask to "
    "start researching on this computer. Only one setup runs at a time: while one runs, this returns its task id. A "
    "move to a new version line, or anything that ends the ledger in use, is refused here and confirmed by the user in "
    "the IDE."), input_schema=EMPTY,
    annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True))
CHECK_ENVIRONMENT = types.Tool(name="check_environment", description=(
    "Check Docker, the engine's CPU and memory, the disk and what is installed, and say what `prepare` would do, "
    "changing nothing; returns a task id at once (read it with `prepare_status`)."), input_schema=EMPTY,
    annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True))
PREPARE_STATUS = types.Tool(name="prepare_status", description=(
    "The progress of a `prepare` or `check_environment` task: its steps, then done (with what it did), refused or "
    "failed (code and message), or interrupted when the setup container ended mid-task."),
    input_schema={"type": "object", "properties": {"task": {"type": "string", "description": "the task id"}},
                  "required": ["task"], "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False))
SETUP_TOOLS = {tool.name: tool for tool in (PREPARE, CHECK_ENVIRONMENT, PREPARE_STATUS)}


async def _setup_call(entry: Entry, name: str, arguments: dict) -> types.CallToolResult:
    if entry.setup is None:
        return _answer(refusal("SETUP_UNAVAILABLE", "this entry container has no setup reach",
                               "Restart the Agent with the plugin's data directory and Docker connection set."), True)
    setup = entry.setup
    try:
        if name == PREPARE_STATUS.name:
            value = await anyio.to_thread.run_sync(setup.status, str(arguments.get("task", "")),
                                                   abandon_on_cancel=True)
        else:
            value = await anyio.to_thread.run_sync(setup.start, "prepare" if name == PREPARE.name else "check",
                                                   abandon_on_cancel=True)
    except SetupRefused as refused:
        return _answer(refusal(refused.code, str(refused), refused.action), True)
    return _answer(value, False)


def build(entry: Entry) -> Server:
    research = {tool["name"]: tool for tool in entry.tools}

    async def list_tools(context, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[STATUS, *SETUP_TOOLS.values(), *(
            types.Tool(name=tool["name"], description=tool["description"], input_schema=tool["input_schema"],
                       annotations=types.ToolAnnotations(read_only_hint=not tool["writes"], destructive_hint=False,
                                                         open_world_hint=False))
            for tool in research.values())])

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        token = DEADLINE.set(time.monotonic() + CALL_SECONDS)
        try:
            return await answer(params)
        finally:
            DEADLINE.reset(token)

    async def answer(params: types.CallToolRequestParams) -> types.CallToolResult:
        if params.name == STATUS.name:
            try:
                with anyio.fail_after(CALL_SECONDS):
                    return _answer(await _status(entry), False)
            except TimeoutError:
                return _answer(refusal("SERVICES_FAILED", f"status did not finish within {CALL_SECONDS} s",
                                       "Call `status` again; Docker or the network may be slow."), True)
        if params.name in SETUP_TOOLS:
            try:
                with anyio.fail_after(CALL_SECONDS):
                    return await _setup_call(entry, params.name, dict(params.arguments or {}))
            except TimeoutError:
                return _answer(refusal("SERVICES_FAILED", f"{params.name} did not answer within {CALL_SECONDS} s",
                                       "Call `prepare_status` or the tool again; Docker may be slow."), True)
        if params.name not in research:
            return _answer(refusal("USAGE_ERROR", f"no tool {params.name}", "Call one of the listed tools."), True)
        try:
            with anyio.fail_after(CALL_SECONDS):
                return await _forward(entry, params.name, dict(params.arguments or {}))
        except Refused as refused:
            return _answer(refused.answer, True)
        except TimeoutError:
            return _answer(refusal("SERVICES_FAILED", f"{params.name} did not answer within {CALL_SECONDS} s",
                                   "Call `status`; read the result with the matching read tool before repeating a "
                                   "write."), True)

    return Server("trade-research", version=entry.version, instructions=INSTRUCTIONS,
                  on_list_tools=list_tools, on_call_tool=call_tool)


def version_of(given: str, tools: Path) -> str:
    """This plugin's version: `given` (--version or TRADE_VERSION), else the VERSION file the image build writes
    beside the tools; without a leading v. ValueError when neither names a release version."""
    text = given.strip() or (tools.with_name("VERSION").read_text() if tools.with_name("VERSION").is_file() else "")
    version = text.strip().removeprefix("v")
    parse(version)
    return version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m entry", description=__doc__)
    parser.add_argument("--tools", type=Path, default=Path(__file__).with_name("tools.json"),
                        help="the research tools (python -m mcp_service.listing), made at image build time")
    parser.add_argument("--version", dest="version", default=os.environ.get("TRADE_VERSION", ""),
                        help="this plugin's version (default: TRADE_VERSION, else the VERSION file beside the tools, "
                             "which the image build writes)")
    parser.add_argument("--docker-socket", default=os.environ.get("TRADE_DOCKER_SOCKET", SOCKET),
                        help=f"the Docker connection (default: TRADE_DOCKER_SOCKET or {SOCKET})")
    parser.add_argument("--data", default=os.environ.get("TRADE_DATA", ""),
                        help="the data directory, mounted read-only at its own path (default: TRADE_DATA)")
    args = parser.parse_args(argv)
    try:
        args.version = version_of(args.version, args.tools)
    except ValueError as exc:
        parser.error(f"{exc}: give --version or TRADE_VERSION, or the VERSION file beside the tools")
    entry = Entry(args.version, json.loads(args.tools.read_text()),
                  join=lambda: join_network(args.docker_socket), setup=Setup(args.docker_socket, args.data or None))
    server = build(entry)

    async def serve() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(serve)
    return 0
