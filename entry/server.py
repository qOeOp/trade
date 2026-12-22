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
  patch): the release list (deploy/release-list.md) is read here, since the service image reads no network, at
  `status` and at those calls, one read serving ten minutes;
- the services upgrade themselves (§15.2): when that read names a newer release of their line and none of their tasks
  is queued or running, the entry starts that release's service image as the setup container under its fixed name,
  which moves them (deploy/setup.py); a running task is waited for and held meanwhile (the services' unlisted
  `task_hold`: a `line history` starts no other segment, so a test of days ends, #5898). Forward only. A later line
  moves only once the user confirmed that release on the IDE's page (`status` gives its link, CONFIRM_IN_IDE), read
  here as the page wrote it (deploy/setup.py CONFIRMED) through the ledger's container. An unreadable list moves nothing. While the
  services' last own move (docker_api.upgrade_outcome) was refused, failed or did not start, `status` and the release
  check say so (UPGRADE_REFUSED) instead of telling the Agent to wait; the next read of the list tries it again, so a
  refusal that passes (BUSY: a replay, or Paper at work) clears by itself.

- the services' skills (the MCP Skills extension: `skills/list`, `skills/get`, and each file by `resources/read`)
  are forwarded as they serve them, so this entry declares that extension too;
- the services declare the oldest entry version they speak to (extension `io.github.qoeop/entry`,
  `minEntryVersion`): an older entry still forwards, and `status` asks for the plugin's update.

Its own tools: `status` reports the three versions; `prepare`, the owner's (§12.15), installs, adopts or updates the
services by the setup container in the background (entry/docker_api.py) and answers how it ended;
`check_environment` says what `prepare` would do.
"""

from __future__ import annotations

import argparse
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
import http.client
import json
import os
from pathlib import Path
import socket
import threading
import time
from typing import Any

import anyio
import mcp
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.server import NotificationOptions
from mcp.server.stdio import stdio_server
from mcp.server.subscriptions import InMemorySubscriptionBus, ListenHandler, ToolsListChanged
from mcp.shared.exceptions import MCPError
import mcp_types as types
from pydantic import TypeAdapter

from entry import docker_api
from entry.releases import (DEADLINE, RELEASE_SECONDS, Release, Unlisted, Withdrawn, line, line_name, newest,
                            parse, releases)
from entry.rules import RULES


SERVICE = "http://mcp:13340/mcp"  # the services' MCP server, by its compose name on the `mcp` network
NETWORK = "trade-ide_mcp"  # the compose project's `mcp` network (deploy/compose.yaml, project trade-ide)
# A list entry's fields but `withdrawn`: the release the setup container installs (deploy/setup.py KEYS).
SKILLS = "io.modelcontextprotocol/skills"  # the MCP Skills extension, which the services serve and this forwards
ENTRY_EXTENSION = "io.github.qoeop/entry"  # where the services name the oldest entry version they speak to
INTERNAL_ERROR = -32603
# §7: these read the release list first: the tools of `registration add`, `replay run` and `line history`, which the
# services serve as tasks (mcp_service/tools.py LONG): the check runs before the call that submits one. It replaced
# the checkout's STALE_CHECKOUT one for one (§12.2), which guarded exactly registration add and the sealed
# `replay.entry.run`, which line history's replays go through. Nothing else is checked.
RELEASE_CHECKED = frozenset({"registration_add", "replay_run", "line_history"})
HOLD = "task_hold"  # the services' unlisted tool the entry alone calls (upgrade_once)
CONFIRM_SECONDS = 60  # how often the user's confirmation of a later line is read, at most
WATCH_SECONDS = 15  # how often a session reads the services' version and tools, to tell the client of a change
LIST_SECONDS_FIRST = 5  # a first listing waits this long for the services before it lists the entry's own tools
SET_UP = ("Call `check_environment` for what setting up or starting the services would do here, show it to the user, "
          "and on their yes call `prepare` until it says `done`; then call `status`.")
CALL_SECONDS = 55  # a forwarded call, joining and checks included, answers within Codex's 60 s; long work is a task


def refusal(code: str, message: str, *actions: str) -> dict:
    return {"code": code, "message": message, "next_actions": list(actions)}


class Refused(Exception):
    def __init__(self, answer: dict):
        super().__init__(answer["message"])
        self.answer = answer


def join_network(socket_path: str | None = None, network: str = NETWORK, container: str | None = None) -> None:
    """Connect this container to the services' `mcp` network through the Docker API; already connected is fine."""
    container = container or socket.gethostname()  # Docker names a container's host after its id
    socket_path = socket_path or docker_api.SOCKET
    try:
        status, body = docker_api._docker(socket_path, "POST", f"/networks/{network}/connect", {"Container": container})
    except (OSError, http.client.HTTPException) as error:
        raise Refused(refusal("SERVICES_UNREACHABLE", f"the Docker connection {socket_path} cannot be used: {error}",
                              "Check the plugin's Docker connection setting, then call `status`.")) from error
    if status == 200 or (status == 403 and "already exists" in body):
        return
    if status == 404 and f"network {network}" in body:
        raise Refused(refusal("SERVICES_NOT_READY", f"the services' network {network} does not exist yet", SET_UP))
    raise Refused(refusal("SERVICES_UNREACHABLE", f"Docker refused to join {network}: {status} {body[:300]}",
                          "Call `status` again; if it persists, check Docker."))


@dataclass(frozen=True)
class Listing:
    """What one read of the services found: their version, their tools and the oldest entry they speak to."""
    version: str
    tools: tuple[types.Tool, ...]
    min_entry: str | None = None

    def names(self) -> set[str]:
        return {tool.name for tool in self.tools}


@dataclass
class Entry:
    """What a session's entry server knows and reaches; tests replace the callables."""
    version: str
    service: Callable[[], Any] = lambda: SERVICE  # what `mcp.Client` connects to
    join: Callable[[], None] = join_network
    listed: Callable[[], list[Release]] = releases
    setup: Callable[[], bool] = lambda: docker_api.setup_running(docker_api.SOCKET)
    start: Callable[..., None] = lambda *args: docker_api.start_setup(docker_api.SOCKET, *args)
    finished: Callable[[str], dict | None] = lambda action: docker_api.finished_setup(docker_api.SOCKET, action)
    confirmed: Callable[[], dict | None] = lambda: docker_api.confirmation(docker_api.SOCKET)
    outcome: Callable[[], dict | None] = lambda: docker_api.upgrade_outcome(docker_api.SOCKET)
    port: Callable[[], str] = lambda: docker_api.ide_port(docker_api.SOCKET)
    clock: Callable[[], float] = time.monotonic
    known: Listing | None = None  # the services' last listing, None while they do not answer
    changed: Callable[[], Awaitable[None]] | None = None  # tells the client the tool list changed (build sets it)
    _release: tuple[float, list[Release]] | None = field(default=None, init=False)
    _tried: tuple[float, str] | None = field(default=None, init=False)  # the list read and the release last started
    _asked: float | None = field(default=None, init=False)  # when the user's confirmation was last read
    _starting: tuple[threading.Thread, str] | None = field(default=None, init=False)  # an entry tool's start, its
    # action: the pull takes minutes
    _start_error: str | None = field(default=None, init=False)  # why that start failed, said at the next call
    _unstarted: dict | None = field(default=None, init=False)  # the services' own upgrade this session failed to start
    _reads: int = field(default=0, init=False)  # reads of the services started
    _recorded: int = field(default=0, init=False)  # the read `known` came from: an older one finishing later is dropped

    def released(self) -> list[Release]:
        if self._release is None or self.clock() - self._release[0] > RELEASE_SECONDS:
            self._release = (self.clock(), self.listed())
        return self._release[1]

    def newest(self, version: str) -> tuple[Release, Release]:
        """The newest release of `version`'s line, and the newest release of any line; Withdrawn when the list
        withdraws `version` itself."""
        found = self.released()
        if any(release.withdrawn and release.version == parse(version) for release in found):
            raise Withdrawn(f"release {version} is withdrawn from the release list")
        return newest(found, version)

    def target(self, services: str) -> Release | None:
        """The release to move the services to, by the list a status or research call read last and not one started
        on that read already: a newer one of their line, else the newest of a later line (which moves only on the
        user's confirmation). None reads nothing."""
        if self._release is None or self.clock() - self._release[0] > RELEASE_SECONDS:
            return None
        try:
            found, latest = newest(self._release[1], services)
        except (Unlisted, ValueError):
            return None
        found = found if found.version > parse(services) else latest
        if found.version <= parse(services) or self._tried == (self._release[0], found.text):
            return None
        return found

    def tried(self, release: Release) -> None:
        assert self._release is not None
        self._tried = (self._release[0], release.text)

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
    declared = (client.server_capabilities.extensions or {}).get(ENTRY_EXTENSION, {}) \
        if client.server_capabilities else {}
    tools: list[types.Tool] = []
    cursor = None
    while True:
        page = await client.list_tools(cursor=cursor) if cursor else await client.list_tools()
        tools.extend(page.tools)
        cursor = page.next_cursor
        if not cursor:
            return Listing(info.version if info else "", tuple(tools), declared.get("minEntryVersion"))


async def _listing(entry: Entry) -> Listing:
    """One read of the services; Refused when they cannot be reached."""
    await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
    async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
        return await _read(client)


async def _unready(entry: Entry, error: BaseException) -> dict:
    """Why research waits: the setup container moving the services (retry soon), or services that do not answer."""
    if await anyio.to_thread.run_sync(entry.setup, abandon_on_cancel=True):
        return refusal("UPGRADING", f"the services are being set up or upgraded ({docker_api.SETUP} runs)",
                       "Call the tool again in a minute; `status` says when research is ready.")
    if isinstance(error, Refused) and error.answer["code"] != "SERVICES_NOT_READY":
        return error.answer
    return refusal("SERVICES_NOT_READY", f"the services do not answer: {error}", SET_UP)


def _version_refusal(services: str) -> dict | None:
    """The services report a release version, which the release check compares; None when they do."""
    try:
        parse(services)
    except ValueError:
        return refusal("SERVICES_VERSION_UNKNOWN", f"the local services report no release version ({services!r})",
                       "Ask the user to set up the services from a release.")
    return None


async def _outcome(entry: Entry) -> dict:
    """How the services' last own upgrade ended: the setup container's outcome while it runs (another session's
    start), else this session's start that failed, else the container's; {} when nothing says."""
    try:
        ended = await anyio.to_thread.run_sync(entry.outcome, abandon_on_cancel=True) or {}
    except Exception:  # noqa: BLE001 - Docker that cannot say says nothing
        ended = {}
    return ended if ended.get("state") == "running" or entry._unstarted is None else entry._unstarted


def _unmoved(ended: dict, release: str) -> dict | None:
    """UPGRADE_REFUSED when the services' last own upgrade, to `release`, was refused or failed; None otherwise."""
    if ended.get("state") not in ("refused", "failed") or ended.get("version") != release:
        return None
    return refusal(
        "UPGRADE_REFUSED", f"the services' move to release {release} {ended['state']} in the setup container "
                           f"({ended.get('code')}: {ended.get('message')}); registration, replays and the history test "
                           "refuse until they run the newest release of their line",
        "Tell the user, with this refusal. Research reads and the other tools still run. A `status` ten minutes or more "
        "after the last try has the move tried again, so call it once what refused it has passed (BUSY: a replay, or a "
        "Paper run starting or stopping); a refusal that repeats waits for a later release of the line, or for the user "
        "(BUSY that says open Paper runs cannot keep running: they end, or the user stops them on the Paper page).")


async def _release_refusal(entry: Entry, services: str) -> dict | None:
    """Whether the services run the newest release of their line (§7): None when they do."""
    newest, _, refused = await _newest(entry, services, "call the tool again; research waits for the list")
    if newest is None:  # the list was not read, or names no release of the services' line
        return refused
    if newest.version > parse(services):
        return _unmoved(await _outcome(entry), newest.text) or refusal(
            "UPGRADE_REQUIRED", f"release {newest.text} is newer than the services' {services}: research runs on the "
                                "newest release of its line",
            "The services move to it once none of their tasks runs; call the tool again then.")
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


async def _newest(entry: Entry, version: str, again: str = "call `status` again") \
        -> tuple[Release | None, Release | None, dict | None]:
    """The newest release of `version`'s line and of any line, or Nones and the refusal that says why (whose hint
    ends: Check the network, then `again`)."""
    try:
        found, any_line = await anyio.to_thread.run_sync(entry.newest, version, abandon_on_cancel=True)
        return found, any_line, None
    except Withdrawn as error:
        return None, None, refusal("RELEASE_WITHDRAWN", f"{error}: research does not run on it",
                                   "The services move to a newer release of their line by themselves when one is "
                                   "listed; otherwise tell the user.")
    except Exception as error:  # noqa: BLE001 - any failure to read the list refuses, as a missing fetch did
        return None, None, _list_refusal(error, again)


def _list_refusal(error: Exception, again: str) -> dict:
    """A release list that was read and names nothing to run, or one that could not be read."""
    if isinstance(error, Unlisted):
        return refusal("RELEASE_NOT_LISTED", str(error),
                       "Tell the user: services of a line the list does not name answer research reads only; "
                       "registration, replays and the history test wait until it names one.")
    return refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {error}",
                   f"Check the network, then {again}.")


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
                "SERVICES_NOT_READY", f"the services did not answer within {part:g} s", SET_UP)

    async def releases() -> None:
        version = entry.known.version if entry.known and _version_refusal(entry.known.version) is None \
            else entry.version
        try:
            with anyio.fail_after(part):
                in_line, any_line, found["release_refusal"] = await _newest(entry, version)
            found["newest_in_line"], found["newest_release"] = (in_line.text if in_line else None), \
                (any_line.text if any_line else None)
        except TimeoutError:
            found["newest_in_line"] = found["newest_release"] = None
            found["release_refusal"] = refusal("RELEASE_LIST_UNREADABLE", f"the release list was not read within "
                                                                          f"{part:g} s",
                                               "Check the network, then call `status` again.")

    async def port() -> None:  # the IDE's, for a link to its page: the default unless read in time
        found["port"] = docker_api.IDE_PORT
        with suppress(TimeoutError), anyio.fail_after(part):
            found["port"] = await anyio.to_thread.run_sync(entry.port, abandon_on_cancel=True)

    async def outcome() -> None:  # the services' last own upgrade: none unless read in time
        found["outcome"] = {}
        with suppress(TimeoutError), anyio.fail_after(part):
            found["outcome"] = await _outcome(entry)

    async with anyio.create_task_group() as group:
        group.start_soon(services)
        group.start_soon(releases)
        group.start_soon(port)
        group.start_soon(outcome)
    answer: dict[str, Any] = {"version": entry.version, "services": found["services"],
                              "newest_in_line": found["newest_in_line"], "newest_release": found["newest_release"]}
    unknown = _version_refusal(answer["services"]) if answer["services"] is not None else None
    answer["research"] = "ready" if answer["services"] and unknown is None else "waiting"
    if answer["services"]:  # the IDE runs beside them: its pages are where the user acts
        answer["ide"] = f"http://127.0.0.1:{found['port']}/"
    if unknown or found["services_refusal"]:
        answer["services_refusal"] = unknown or found["services_refusal"]
    oldest = entry.known.min_entry if entry.known and answer["services"] else None
    with suppress(ValueError):  # a declaration that names no version asks nothing
        if oldest and parse(entry.version) < parse(oldest):
            answer["plugin_refusal"] = refusal(
                "PLUGIN_UPDATE", f"this plugin's entry {entry.version} is older than the {oldest} the services "
                                 f"{answer['services']} speak to: research still runs, some tools may refuse",
                "Ask the user to update the atelier plugin in their Agent (Claude Code: `/plugin update "
                "atelier@atelier`; Antigravity: `agy plugin install plugins/atelier` from an updated clone of "
                "qOeOp/atelier), then start a new session.")
    refused = _unmoved(found["outcome"], answer["newest_in_line"]) if answer["services"] and unknown is None and \
        answer["newest_in_line"] and parse(answer["newest_in_line"]) > parse(answer["services"]) else None
    confirm = None
    if found["release_refusal"]:
        answer["release_refusal"] = found["release_refusal"]
    elif answer["newest_release"] and answer["newest_in_line"] and \
            line(parse(answer["newest_release"])) != line(parse(answer["newest_in_line"])):
        confirm = refusal(
            "CONFIRM_IN_IDE", f"release {answer['newest_release']} is of a later line: moving to it ends this line's "
                              "ledger and Paper runs, so only the user starts it",
            "Tell the user a new line is out and give them this page, where they confirm it (stopping their Paper "
            "runs first); the services then move once idle. Research goes on on this line meanwhile: "
            f"http://127.0.0.1:{found['port']}/?confirm=cutover"
            f"&version={answer['newest_release']}")
    if refused and not found["release_refusal"]:  # a later line's page stays given: its move may be the way past
        answer["research"], answer["upgrade_refusal"] = "waiting", {
            **refused, "next_actions": [*refused["next_actions"], *(confirm["next_actions"] if confirm else ())]}
    elif confirm:
        answer["upgrade_refusal"] = confirm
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


async def _answering(entry: Entry, listing: bool = False) -> bool:
    """Whether the services answer, after a session's first read of them when the watch has made none yet: it
    waits a little for them, and tells the client their tools changed unless `listing` (a tools/list, whose answer
    is the listing)."""
    if entry.known is None:
        read = entry.begin()
        with anyio.move_on_after(LIST_SECONDS_FIRST), suppress(Exception):  # unanswered: they do not answer
            found = await _listing(entry)
            entry.record(found, read) if listing else await entry.saw(found, read)
    return entry.known is not None


def _agreed(entry: Entry, release: Release, services: str) -> bool:
    """Whether the user confirmed in the IDE the move from `services`' line to this very release."""
    agreed = entry.confirmed() or {}
    return (agreed.get("version"), agreed.get("line"), agreed.get("from_line")) == (
        release.text, line_name(release.version), line_name(parse(services)))


async def _busy(entry: Entry) -> bool:
    """Whether a task of the services is queued or running (mcp_service/tasks.py task_status); True unless they say."""
    try:
        with anyio.fail_after(CALL_SECONDS):
            await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
            async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
                result = await client.call_tool("task_status", {})
        tasks = (result.structured_content or {})["tasks"]  # a KeyError, as any other, is services that cannot say
        return result.is_error or any(task["state"] != "finished" for task in tasks)
    except Exception:  # noqa: BLE001 - services that cannot say are not moved
        return True


async def _hold(entry: Entry) -> None:
    """Hold the services' long work for their upgrade (mcp_service/tasks.py HOLD): a running `line history` starts no
    other segment, so its task ends and the services become idle (#5898). Best effort: the next watch holds again."""
    with suppress(Exception), anyio.fail_after(CALL_SECONDS):
        await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
        async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
            await client.call_tool(HOLD, {})


async def upgrade_once(entry: Entry, listing: Listing | None) -> None:
    """Start the setup container on the release the services should run, unless a task of theirs runs (§15.2)."""
    if listing is None or _version_refusal(listing.version) is not None:
        return
    found = entry.target(listing.version)
    if found is None or await anyio.to_thread.run_sync(entry.setup, abandon_on_cancel=True):
        return
    if line(found.version) != line(parse(listing.version)):
        # The user's move, confirmed in the IDE for this very release: read at most once a minute.
        if entry._asked is not None and entry.clock() - entry._asked < CONFIRM_SECONDS:
            return
        entry._asked = entry.clock()
        if not await anyio.to_thread.run_sync(_agreed, entry, found, listing.version, abandon_on_cancel=True):
            return
    if await _busy(entry):
        await _hold(entry)
        return
    entry.tried(found)  # one start per list read: a refused or failed one is tried again on the next read
    task = f"upgrade-{found.text}-{int(time.time())}"
    try:  # its outcome says how it went (upgrade_outcome); the services keep running until it moves them
        await anyio.to_thread.run_sync(entry.start, found, task, abandon_on_cancel=True)
        entry._unstarted = None
    except Exception as error:  # noqa: BLE001 - said by status and the release check until a start succeeds
        entry._unstarted = {"version": found.text, "state": "failed", "code": "SETUP_FAILED",
                            "message": f"the setup container did not start: {str(error)[:300]}"}


async def watch_once(entry: Entry) -> None:
    """One read of the services, recorded: the client hears when they came up, changed version or tools, or went;
    then their upgrade, when one is due."""
    read = entry.begin()
    try:
        with anyio.fail_after(CALL_SECONDS):
            listing = await _listing(entry)
    except Exception:  # noqa: BLE001 - not answering is a state, not a failure
        listing = None
    await entry.saw(listing, read)
    await upgrade_once(entry, listing)


async def watch(entry: Entry, seconds: float = WATCH_SECONDS) -> None:
    """Read the services every `seconds` for the whole session."""
    while True:
        await watch_once(entry)
        await anyio.sleep(seconds)


class SkillParams(types.RequestParams):
    uri: str


# The Skills extension's methods and resources/read, forwarded as the services answer them (their own result
# shapes, which this does not read): what each takes.
FORWARDED: dict[str, type[types.RequestParams]] = {
    "skills/list": types.PaginatedRequestParams, "skills/get": SkillParams,
    "resources/list": types.PaginatedRequestParams, "resources/read": types.ReadResourceRequestParams}
ANSWER = TypeAdapter(dict[str, Any])


class Forward(types.Request[dict[str, Any], str]):
    """A request with its params as given: types.Request drops the fields its own params model does not name."""
    method: str


async def _relay(entry: Entry, method: str, params: dict) -> dict[str, Any]:
    """One request forwarded to the services and their answer, their errors as they gave them."""
    try:
        with anyio.fail_after(CALL_SECONDS):
            await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
            async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
                # A plain dict result: the extension's shapes are the services' (typed results are pydantic models).
                return await client.session.send_request(  # type: ignore[type-var]
                    Forward(method=method, params=params), ANSWER)
    except Exception as error:  # noqa: BLE001 - services that do not answer now, said as such
        found: BaseException = error
        while isinstance(found, BaseExceptionGroup) and len(found.exceptions) == 1:  # the client's task group's
            found = found.exceptions[0]
        if isinstance(found, MCPError):  # the services' own answer, as they gave it
            raise found from None
        raise MCPError(INTERNAL_ERROR, f"the services do not answer {method} now ({found}); call `status`") from None


def _answer(value: dict, error: bool) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
                                structured_content=value, is_error=error)


STATUS = types.Tool(name="status", description=(
    "This plugin's version, the local services' version, the newest release of their version line and of any line "
    "(a newer line waits for the user's confirmation in the IDE: `upgrade_refusal` CONFIRM_IN_IDE), and whether "
    "research can run (`research`: ready or waiting, with the refusal that says why). The services move to the "
    "newest release of their line by themselves once none of their tasks runs; `upgrade_refusal` UPGRADE_REFUSED: "
    "that move was refused, tell the user. `plugin_refusal` PLUGIN_UPDATE: the "
    "services speak to a newer plugin; research still runs. `ide`, once the services run: the address of the IDE, "
    "the user's pages (Paper, Research, History, Live, confirmations); give it to the user, never open it yourself."),
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True))
PREPARE = types.Tool(name="prepare", description=(
    "Install, adopt or update the local services by the setup container. The owner's own step: "
    "ask the owner in chat before calling it. It starts in the background and answers `starting`; call it "
    "again for `running`, then the outcome once (`state` done, refused or failed, with `code` and `message`: a "
    "refusal says what to do). With the services running, the newest release of their line, its data directory and "
    "owner read from them; otherwise (a first install, or a deploy/update.sh deployment without mcp) the newest "
    "release, and give `data` (the data directory's absolute host path: an existing directory the owner owns) with "
    "`uid` and `gid` (`id -u`, `id -g`). It adopts a deploy/update.sh deployment only of that very release, and moves "
    "to a later line only once the user confirmed it in the IDE (`status`). `check_environment` says first what it "
    "would do. While that one's setup runs or its outcome is unread, `prepare` refuses SETUP_BUSY."),
    input_schema={"type": "object", "properties": {
        "data": {"type": "string"}, "uid": {"type": "integer", "minimum": 0}, "gid": {"type": "integer", "minimum": 0}},
        "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                      open_world_hint=True))
CHECK = types.Tool(name="check_environment", description=(
    "What `prepare` would do here: the setup container's check, with `prepare`'s arguments and "
    "release. It installs and moves nothing; it pulls the release's service image. Its outcome's `message` is the plan (first, adopt, update or same), or a refusal says what to do "
    "first; show it to the owner before asking for `prepare`. Answered as `prepare` is: `starting`, `running`, then "
    "the outcome once. One setup container runs at a time: while `prepare`'s runs or its outcome is unread, this "
    "refuses SETUP_BUSY."),
    input_schema=PREPARE.input_schema,
    annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                      open_world_hint=True))
OWN = (STATUS, CHECK, PREPARE)
INSTRUCTIONS = ("Research tools of trade-research, read from and forwarded to the local services, and the entry's own "
                + ", ".join(f"`{tool.name}`" for tool in OWN) + "; `status` reports this plugin's version, the "
                "services' and the newest release. While the services start or upgrade only the entry's own tools are "
                "listed and research calls answer UPGRADING (call again later) or SERVICES_NOT_READY. A refusal (code, "
                "message, next_actions; the services' also expected) says what to do. The research skills are the "
                "services' too: MCP skills, or read by `skill_read`.\n\n" + RULES)
TOOL = {"prepare": PREPARE.name, "check": CHECK.name}  # deploy/setup.py's action, and the entry tool that runs it


async def _prepare(entry: Entry, arguments: dict, action: str) -> tuple[dict, bool]:
    """`prepare` or `check_environment` (`action`): what the setup container this session started or either tool left
    says, else a new start."""
    def run(call: Callable[[], Any]) -> Awaitable[Any]:
        return anyio.to_thread.run_sync(call, abandon_on_cancel=True)

    def busy(other: str) -> tuple[dict, bool]:
        tool = TOOL[other]
        step = (f"Call `{tool}` until it gives its outcome, then call `{TOOL[action]}` again." if other == "check" else
                f"Call `{TOOL[action]}` again later. If `{tool}`'s outcome stays unread, only `{tool}` reads it (or, ten "
                f"minutes after it ended, the services' own upgrade replaces it): ask the owner before calling it, "
                f"since an outcome already read lets it start again.")
        return refusal("SETUP_BUSY", f"the setup container runs `{tool}`'s {other}, or holds its unread outcome",
                       step), True

    if entry._starting is not None:
        if entry._starting[0].is_alive():
            return ({"state": "starting", "action": action}, False) if entry._starting[1] == action else \
                busy(entry._starting[1])
        failed = None
        if entry._starting[1] == action:  # another tool's failed start is that tool's to say
            failed, entry._starting, entry._start_error = entry._start_error, None, None
        if failed:
            return refusal("SETUP_FAILED", f"the setup container did not start: {failed}",
                           "Call it again; if it persists, check Docker and the network."), True
    try:
        found = await run(lambda: entry.finished(action))
        if found is None and await run(entry.setup):
            found = {"state": "running", "message": "the services' own upgrade runs"}
    except Exception as error:  # noqa: BLE001 - Docker that cannot be asked
        return refusal("SERVICES_UNREACHABLE", f"Docker could not be asked: {error}",
                       "Check the plugin's Docker connection setting, then call it again."), True
    if found is not None and found.get("action", action) != action:
        return busy(found["action"])
    if found is not None:
        return found, found.get("state") in ("refused", "failed")
    home = None
    if arguments:
        data, uid, gid = arguments.get("data"), arguments.get("uid"), arguments.get("gid")
        if not isinstance(data, str) or not Path(data).is_absolute() or ".." in Path(data).parts \
                or not all(type(number) is int and number >= 0 for number in (uid, gid)):
            return refusal("USAGE_ERROR", "`data` is the data directory's absolute host path, with `uid` and `gid` "
                                          "its owner's", "Give all three, or none while the services run."), True
        home = (Path(data), f"{uid}:{gid}")
    elif not await _answering(entry):
        return refusal("USAGE_ERROR", "the services do not answer, so their data directory cannot be read from them",
                       "Give `data` (the data directory's absolute host path) with `uid` and `gid` (`id -u`, "
                       "`id -g`), the owner's."), True
    try:
        listed = await run(entry.released)
        services = entry.known.version if entry.known and _version_refusal(entry.known.version) is None else None
        release, latest = newest(listed, services)
        # Once the services run their line's newest, a later line's newest: when the user confirmed it in the IDE.
        if services and release.version <= parse(services) < latest.version and \
                line(latest.version) != line(release.version) and await run(lambda: _agreed(entry, latest, services)):
            release = latest
    except Exception as error:  # noqa: BLE001 - a list that cannot be read or names nothing to install
        return _list_refusal(error, "call it again"), True
    task = f"{action}-{release.text}-{int(time.time())}"

    def start() -> None:
        try:
            entry.start(release, task, home, True, action)
        except Exception as error:  # noqa: BLE001 - said at the next call
            entry._start_error = str(error)[:500]

    entry._starting, entry._start_error = (threading.Thread(target=start, daemon=True), action), None
    entry._starting[0].start()
    return {"state": "starting", "action": action, "version": release.text, "task": task}, False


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
        await _answering(entry, listing=True)
        return types.ListToolsResult(tools=[*OWN, *(entry.known.tools if entry.known else ())])

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        seen(context)
        token = DEADLINE.set(time.monotonic() + CALL_SECONDS)
        try:
            return await answer(params)
        finally:
            DEADLINE.reset(token)

    async def answer(params: types.CallToolRequestParams) -> types.CallToolResult:
        if params.name in (PREPARE.name, CHECK.name):
            action = "prepare" if params.name == PREPARE.name else "check"
            try:
                with anyio.fail_after(CALL_SECONDS):
                    return _answer(*await _prepare(entry, params.arguments or {}, action))
            except TimeoutError:
                return _answer(refusal("SERVICES_FAILED", f"{params.name} did not answer within {CALL_SECONDS} s",
                                       f"Call `{params.name}` again; Docker or the network may be slow."), True)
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

    server = Server("trade-research", version=entry.version, instructions=INSTRUCTIONS,
                    on_list_tools=list_tools, on_call_tool=call_tool, on_subscriptions_listen=ListenHandler(bus))
    for method, kind in FORWARDED.items():
        async def relay(context, params, method=method) -> dict[str, Any]:
            return await _relay(entry, method, params.model_dump(mode="json", by_alias=True, exclude_none=True,
                                                                 exclude={"meta"}))
        server.add_request_handler(method, kind, relay)
    server.extensions = {SKILLS: {}}
    return server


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
    parser.add_argument("--docker-socket", default=os.environ.get("TRADE_DOCKER_SOCKET", docker_api.SOCKET),
                        help=f"the Docker connection (default: TRADE_DOCKER_SOCKET or {docker_api.SOCKET})")
    args = parser.parse_args(argv)
    try:
        args.version = version_of(args.version)
    except ValueError as exc:
        parser.error(f"{exc}: give --version or TRADE_VERSION, or the VERSION file beside the server")
    socket_path = args.docker_socket
    entry = Entry(args.version, join=lambda: join_network(socket_path),
                  setup=lambda: docker_api.setup_running(socket_path),
                  start=lambda *args: docker_api.start_setup(socket_path, *args),
                  finished=lambda action: docker_api.finished_setup(socket_path, action),
                  confirmed=lambda: docker_api.confirmation(socket_path),
                  outcome=lambda: docker_api.upgrade_outcome(socket_path),
                  port=lambda: docker_api.ide_port(socket_path))
    server = build(entry)

    async def serve() -> None:
        async with stdio_server() as (read, write), anyio.create_task_group() as group:
            group.start_soon(watch, entry)
            await server.run(read, write, options(server))
            group.cancel_scope.cancel()

    anyio.run(serve)
    return 0
