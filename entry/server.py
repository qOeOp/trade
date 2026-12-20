"""The entry container's MCP server over standard input and output (`python -m entry`).

The Agent starts one entry container per session (`docker run -i --rm`, distribution plan §4.2). It is a stable
pass-through (§15.2): it carries no research tools of its own. It reads them live from the services' MCP server over
the dedicated `mcp` network, which it joins through the Docker connection (§5.1), and forwards each call there:

- while the services do not answer, it lists only its own tools, and a research call is refused, retryably: the
  services are being set up or upgraded (`trade-setup` runs) or are not ready;
- when the services come up, change version or change their tools, it sends `notifications/tools/list_changed`,
  so a client that supports it lists again without reconnecting; a tool the services no longer have is refused;
- the services' version need not be this entry's: a newer one is the normal state after an upgrade;
- before registration, replay and the history test, that the services run the newest release of their version
  line (§7; a newer line waits for the user's confirmation, §4.7, so research goes on on the old line's newest
  patch): the release list is read here, since the service image reads no network, once per ten minutes. Until the
  plugin repository exists the list is this repository's GitHub releases.

Its own tool, `status`, reports the three versions. Setup and upgrade are the setup container's (§4.2), not here.
"""

from __future__ import annotations

import argparse
from collections.abc import Awaitable, Callable
from contextlib import suppress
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
from mcp.server.lowlevel.server import NotificationOptions
from mcp.server.stdio import stdio_server
from mcp.server.subscriptions import InMemorySubscriptionBus, ListenHandler, ToolsListChanged
import mcp_types as types


SERVICE = "http://mcp:13340/mcp"  # the services' MCP server, by its compose name on the `mcp` network
NETWORK = "trade-ide_mcp"  # the compose project's `mcp` network (deploy/compose.yaml, project trade-ide)
SOCKET = "/var/run/docker.sock"
RELEASES = "https://api.github.com/repos/qOeOp/trade/releases?per_page=100"
RELEASE_SECONDS = 600  # one read of the release list serves the calls of the next ten minutes
# §7: these read the release list first: the tools of `registration add`, `replay run` and `line history`, which the
# services serve as tasks (mcp_service/tools.py LONG): the check runs before the call that submits one.
RELEASE_CHECKED = frozenset({"registration_add", "replay_run", "line_history"})
SETUP = "trade-setup"  # the setup container's fixed name (§4.2): while it runs, the services are being moved
WATCH_SECONDS = 15  # how often a session reads the services' version and tools, to tell the client of a change
LIST_SECONDS_FIRST = 5  # a first listing waits this long for the services before it lists the entry's own tools
CALL_SECONDS = 55  # a forwarded call, joining and checks included, answers within Codex's 60 s; long work is a task
JOIN_SECONDS = 30  # a Docker API step, at most; less when the call has less time left (_left)
LIST_SECONDS = 15  # a read of the release list, at most; less when the call has less time left
# When the call in progress must have answered (a time.monotonic() value): the Docker join and the release read cap
# their socket timeouts at the time left, so a thread a timed-out call leaves behind ends with it (anyio copies this
# into the worker thread). A DNS lookup takes no timeout and can outlast it.
DEADLINE: contextvars.ContextVar[float | None] = contextvars.ContextVar("deadline", default=None)
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)\Z")
INSTRUCTIONS = ("Research tools of trade-research, read from and forwarded to the local services, and `status`, which "
                "reports this plugin's version, the services' and the newest release. While the services start or "
                "upgrade only `status` is listed and research calls answer UPGRADING or SERVICES_NOT_READY: call "
                "again later. A refusal (code, message, next_actions) says what to do.")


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


def _docker(socket_path: str, method: str, path: str, body: dict | None = None) -> tuple[int, str]:
    """One Docker API request over its Unix socket: the status and the body."""
    class Connection(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(_left(JOIN_SECONDS))
            self.sock.connect(socket_path)

    connection = Connection("docker")
    try:
        connection.request(method, path, None if body is None else json.dumps(body),
                           {"Content-Type": "application/json"} if body is not None else {})
        response = connection.getresponse()
        return response.status, response.read().decode(errors="replace")
    finally:
        connection.close()


def join_network(socket_path: str = SOCKET, network: str = NETWORK, container: str | None = None) -> None:
    """Connect this container to the services' `mcp` network through the Docker API; already connected is fine."""
    container = container or socket.gethostname()  # Docker names a container's host after its id
    try:
        status, body = _docker(socket_path, "POST", f"/networks/{network}/connect", {"Container": container})
    except (OSError, http.client.HTTPException) as error:
        raise Refused(refusal("SERVICES_UNREACHABLE", f"the Docker connection {socket_path} cannot be used: {error}",
                              "Check the plugin's Docker connection setting, then call `status`.")) from error
    if status == 200 or (status == 403 and "already exists" in body):
        return
    if status == 404 and f"network {network}" in body:
        raise Refused(refusal("SERVICES_NOT_READY", f"the services' network {network} does not exist yet",
                              "Start or set up the services, then call `status`."))
    raise Refused(refusal("SERVICES_UNREACHABLE", f"Docker refused to join {network}: {status} {body[:300]}",
                          "Call `status` again; if it persists, check Docker."))


def setup_running(socket_path: str = SOCKET) -> bool:
    """Whether the setup container runs now (§4.2), moving the services; False when Docker cannot say."""
    try:
        status, body = _docker(socket_path, "GET", f"/containers/{SETUP}/json")
        return status == 200 and bool(json.loads(body).get("State", {}).get("Running"))
    except (OSError, http.client.HTTPException, ValueError):
        return False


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


@dataclass(frozen=True)
class Listing:
    """What one read of the services found: their version and their tools."""
    version: str
    tools: tuple[types.Tool, ...]

    def names(self) -> set[str]:
        return {tool.name for tool in self.tools}


@dataclass
class Entry:
    """What a session's entry server knows and reaches; tests replace the callables."""
    version: str
    service: Callable[[], Any] = lambda: SERVICE  # what `mcp.Client` connects to
    join: Callable[[], None] = join_network
    listed: Callable[[], list[tuple[int, int, int]]] = releases
    setup: Callable[[], bool] = setup_running
    clock: Callable[[], float] = time.monotonic
    known: Listing | None = None  # the services' last listing, None while they do not answer
    changed: Callable[[], Awaitable[None]] | None = None  # tells the client the tool list changed (build sets it)
    _release: tuple[float, list[tuple[int, int, int]]] | None = field(default=None, init=False)
    _reads: int = field(default=0, init=False)  # reads of the services started
    _recorded: int = field(default=0, init=False)  # the read `known` came from: an older one finishing later is dropped

    def released(self) -> list[tuple[int, int, int]]:
        if self._release is None or self.clock() - self._release[0] > RELEASE_SECONDS:
            self._release = (self.clock(), self.listed())
        return self._release[1]

    def newest(self, version: str) -> tuple[str, str]:
        """The newest release of `version`'s line, and the newest release of any line."""
        found = self.released()
        own = line(parse(version))
        same = [listed for listed in found if line(listed) == own]
        if not same:  # a list that names nothing of this line cannot say this version is its newest
            raise Unlisted(f"the release list names no release of version {version}'s line")
        text = lambda listed: ".".join(map(str, listed))  # noqa: E731
        return text(max(same)), text(max(found))

    def begin(self) -> int:
        """Number a read of the services as it starts."""
        self._reads += 1
        return self._reads

    def record(self, listing: Listing | None, read: int) -> bool:
        """Keep what read `read` found unless a later read was kept already; whether the listing changed."""
        if read < self._recorded:
            return False
        self._recorded = read
        if listing == self.known:
            return False
        self.known = listing
        return True

    async def saw(self, listing: Listing | None, read: int) -> None:
        """Record the services' listing; tell the client when it differs from the last (§15.2)."""
        if self.record(listing, read) and self.changed is not None:
            await self.changed()


async def _read(client: mcp.Client) -> Listing:
    """The services' version and all their tools, over a connected client."""
    info = client.server_info
    tools: list[types.Tool] = []
    cursor = None
    while True:
        page = await client.list_tools(cursor=cursor) if cursor else await client.list_tools()
        tools.extend(page.tools)
        cursor = page.next_cursor
        if not cursor:
            return Listing(info.version if info else "", tuple(tools))


async def _listing(entry: Entry) -> Listing:
    """One read of the services; Refused when they cannot be reached."""
    await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
    async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
        return await _read(client)


async def _unready(entry: Entry, error: BaseException) -> dict:
    """Why research waits: the setup container moving the services (retry soon), or services that do not answer."""
    if await anyio.to_thread.run_sync(entry.setup, abandon_on_cancel=True):
        return refusal("UPGRADING", f"the services are being set up or upgraded ({SETUP} runs)",
                       "Call the tool again in a minute; `status` says when research is ready.")
    if isinstance(error, Refused) and error.answer["code"] != "SERVICES_NOT_READY":
        return error.answer
    return refusal("SERVICES_NOT_READY", f"the services do not answer: {error}",
                   "Start or set up the services, then call `status` again.")


def _version_refusal(services: str) -> dict | None:
    """The services report a release version, which the release check compares; None when they do."""
    try:
        parse(services)
    except ValueError:
        return refusal("SERVICES_VERSION_UNKNOWN", f"the local services report no release version ({services!r})",
                       "Ask the user to set up the services from a release.")
    return None


async def _release_refusal(entry: Entry, services: str) -> dict | None:
    """Whether the services run the newest release of their line (§7): None when they do."""
    try:
        newest, _ = await anyio.to_thread.run_sync(entry.newest, services, abandon_on_cancel=True)
    except Unlisted as error:
        return refusal("RELEASE_NOT_LISTED", str(error), "Ask the user to set up the services from a listed release.")
    except Exception as error:  # noqa: BLE001 - any failure to read the list refuses, as a missing fetch did
        return refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {error}",
                       "Check the network, then call the tool again; research waits for the list.")
    if parse(newest) > parse(services):
        return refusal("UPGRADE_REQUIRED", f"release {newest} is newer than the services' {services}: research "
                                           "runs on the newest release of its line",
                       "Call `status`; call the tool again once the services run it.")
    return None


async def _services_version(entry: Entry) -> tuple[str | None, dict | None]:
    """The services' version, or None and the refusal that says why they gave none."""
    read = entry.begin()
    try:
        listing = await _listing(entry)
    except Exception as error:  # noqa: BLE001 - status reports what it cannot reach
        await entry.saw(None, read)
        return None, await _unready(entry, error)
    await entry.saw(listing, read)
    return listing.version, None


async def _newest(entry: Entry, version: str) -> tuple[str | None, str | None, dict | None]:
    """The newest release of `version`'s line and of any line, or Nones and the refusal that says why."""
    try:
        newest, any_line = await anyio.to_thread.run_sync(entry.newest, version, abandon_on_cancel=True)
        return newest, any_line, None
    except Unlisted as error:
        return None, None, refusal("RELEASE_NOT_LISTED", str(error),
                                   "Ask the user to set up the services from a listed release.")
    except Exception as error:  # noqa: BLE001
        return None, None, refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {error}",
                                   "Check the network, then call `status` again.")


async def _status(entry: Entry) -> dict:
    """Each part on its own bound, side by side, so one that hangs neither hides nor delays the other's answer. The
    newest releases are of the services' line, or this entry's while the services give no version."""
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
        version = entry.known.version if entry.known and _version_refusal(entry.known.version) is None \
            else entry.version
        try:
            with anyio.fail_after(part):
                found["newest_in_line"], found["newest_release"], found["release_refusal"] = \
                    await _newest(entry, version)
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
    unknown = _version_refusal(answer["services"]) if answer["services"] is not None else None
    answer["research"] = "ready" if answer["services"] and unknown is None else "waiting"
    if unknown or found["services_refusal"]:
        answer["services_refusal"] = unknown or found["services_refusal"]
    if found["release_refusal"]:
        answer["release_refusal"] = found["release_refusal"]
    return answer


async def _forward(entry: Entry, name: str, arguments: dict) -> types.CallToolResult:
    before, read = entry.known, entry.begin()
    try:
        await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
        client = mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS)
        await client.__aenter__()
    except Exception as error:  # noqa: BLE001
        await entry.saw(None, read)
        raise Refused(await _unready(entry, error)) from error
    try:
        try:
            listing = await _read(client)
        except Exception as error:  # noqa: BLE001
            await entry.saw(None, read)
            raise Refused(await _unready(entry, error)) from error
        await entry.saw(listing, read)
        if name not in listing.names():
            if before is None or name not in before.names():  # never listed: a wrong name, not a change
                raise Refused(refusal("USAGE_ERROR", f"no tool {name}", "Call one of the listed tools."))
            raise Refused(refusal("TOOL_GONE", f"the services (version {listing.version}) have no tool {name}",
                                  "List the tools again and call one of them; the services' tools changed."))
        mismatch = _version_refusal(listing.version)
        if mismatch is None and name in RELEASE_CHECKED:
            mismatch = await _release_refusal(entry, listing.version)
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


async def watch_once(entry: Entry) -> None:
    """One read of the services, recorded: the client hears when they came up, changed version or tools, or went."""
    read = entry.begin()
    try:
        with anyio.fail_after(CALL_SECONDS):
            listing = await _listing(entry)
    except Exception:  # noqa: BLE001 - not answering is a state, not a failure
        listing = None
    await entry.saw(listing, read)


async def watch(entry: Entry, seconds: float = WATCH_SECONDS) -> None:
    """Read the services every `seconds` for the whole session."""
    while True:
        await watch_once(entry)
        await anyio.sleep(seconds)


def _answer(value: dict, error: bool) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
                                structured_content=value, is_error=error)


STATUS = types.Tool(name="status", description=(
    "This plugin's version, the local services' version, the newest release of their version line and of any line "
    "(a newer line waits for the user's confirmation in the IDE), and whether research can run (`research`: ready "
    "or waiting, with the refusal that says why)."),
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True))
OWN = (STATUS,)


def build(entry: Entry) -> Server:
    """The entry's server. Its tool list changes are sent both ways a client may hear them: on the connection
    (the initialize-handshake era) and on `subscriptions/listen` streams (2026-07-28)."""
    bus = InMemorySubscriptionBus()
    # The connection's session as the latest request saw it (a session object may differ per request): an entry
    # process serves one connection, its standard input and output.
    latest: dict[str, Any] = {}

    async def changed() -> None:
        await bus.publish(ToolsListChanged())
        session = latest.get("session")
        if session is not None:
            with suppress(Exception):  # a closed connection hears nothing
                await session.send_tool_list_changed()

    entry.changed = changed

    def seen(context) -> None:
        session = getattr(context, "session", None)
        if session is not None:
            latest["session"] = session

    async def list_tools(context, params) -> types.ListToolsResult:
        seen(context)
        if entry.known is None:  # a first listing: wait a little for the services, then list what answers
            read = entry.begin()  # recorded without a notice: this listing is the answer
            with anyio.move_on_after(LIST_SECONDS_FIRST), suppress(Exception):  # unanswered: the entry's own tools
                entry.record(await _listing(entry), read)
        return types.ListToolsResult(tools=[*OWN, *(entry.known.tools if entry.known else ())])

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        seen(context)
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
        try:
            with anyio.fail_after(CALL_SECONDS):
                return await _forward(entry, params.name, dict(params.arguments or {}))
        except Refused as refused:
            return _answer(refused.answer, refused.answer["code"] != "UPGRADING")  # upgrading is not an error
        except TimeoutError:
            return _answer(refusal("SERVICES_FAILED", f"{params.name} did not answer within {CALL_SECONDS} s",
                                   "Call `status`; read the result with the matching read tool before repeating a "
                                   "write."), True)

    return Server("trade-research", version=entry.version, instructions=INSTRUCTIONS,
                  on_list_tools=list_tools, on_call_tool=call_tool, on_subscriptions_listen=ListenHandler(bus))


def options(server: Server):
    """The initialization options: the tool list may change (§15.2)."""
    return server.create_initialization_options(NotificationOptions(tools_changed=True))


VERSION_FILE = Path(__file__).with_name("VERSION")  # written by the image build


def version_of(given: str, written: Path = VERSION_FILE) -> str:
    """This plugin's version: `given` (--version or TRADE_VERSION), else the VERSION file the image build writes;
    without a leading v. ValueError when neither names a release version."""
    text = given.strip() or (written.read_text() if written.is_file() else "")
    version = text.strip().removeprefix("v")
    parse(version)
    return version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m entry", description=__doc__)
    parser.add_argument("--version", dest="version", default=os.environ.get("TRADE_VERSION", ""),
                        help="this plugin's version (default: TRADE_VERSION, else the VERSION file the image build "
                             "writes beside the server)")
    parser.add_argument("--docker-socket", default=os.environ.get("TRADE_DOCKER_SOCKET", SOCKET),
                        help=f"the Docker connection (default: TRADE_DOCKER_SOCKET or {SOCKET})")
    args = parser.parse_args(argv)
    try:
        args.version = version_of(args.version)
    except ValueError as exc:
        parser.error(f"{exc}: give --version or TRADE_VERSION, or the VERSION file beside the server")
    entry = Entry(args.version, join=lambda: join_network(args.docker_socket),
                  setup=lambda: setup_running(args.docker_socket))
    server = build(entry)

    async def serve() -> None:
        async with stdio_server() as (read, write), anyio.create_task_group() as group:
            group.start_soon(watch, entry)
            await server.run(read, write, options(server))
            group.cancel_scope.cancel()

    anyio.run(serve)
    return 0
