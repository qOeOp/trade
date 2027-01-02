"""The entry container's MCP server over standard input and output (`python -m entry`).

The Agent starts one entry container per session (`docker run -i --rm`, distribution plan §4.2). It is a stable
pass-through (§15.2): it reads the research tools and skills live from the services' MCP server over the dedicated `mcp`
network, which it joins through the Docker connection (§5.1), and forwards each call there. The services' version need
not be its own.

- Research waits, retryably, while the services do not answer or `trade-setup` moves them; the client is told
  (`notifications/tools/list_changed`) when their tools or version change.
- Before registration, replay and the history test the services must run the newest release of their line (§7), by the
  release list (deploy/release-list.md), read here since the service image reads no network: at `status` and at those
  calls, one read serving ten minutes.
- The services upgrade themselves (§15.2, `upgrade_once`): a newer release of their line starts that release's service
  image as the setup container (deploy/setup.py) once none of their tasks runs; long tasks are held for it (`_hold`).
  A later line moves only once the user confirmed that release on the IDE's page (CONFIRM_IN_IDE). Forward only; an
  unreadable list moves nothing. A move that was refused, failed or did not start is said by `status` and the release
  check, and tried again at the next read of the list.
- The services declare the oldest entry version they speak to (extension `io.github.qoeop/entry`, `minEntryVersion`):
  an older entry still forwards, and `status` asks for the plugin's update. One they do speak to that is older than the
  newest release of their line gets a notice there (`plugin_notice`), which holds nothing up.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
import http.client
import json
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
from entry.releases import (DEADLINE, RELEASE_SECONDS, Release, Unlisted, Withdrawn, later, line, line_name, newest,
                            parse, releases)
from entry.rules import RULES

SERVICE = "http://mcp:13340/mcp"  # the services' MCP server, by its compose name on the `mcp` network
SKILLS = "io.modelcontextprotocol/skills"  # the MCP Skills extension, which the services serve and this forwards
ENTRY_EXTENSION = "io.github.qoeop/entry"  # where the services name the oldest entry version they speak to
# §7: these read the release list first: the tools of `registration add`, `replay run` and `line history`, which the
# services serve as tasks (mcp_service/tools.py LONG): the check runs before the call that submits one. It replaced
# the checkout's STALE_CHECKOUT one for one (§12.2), which guarded exactly registration add and the sealed
# `replay.entry.run`, which line history's replays go through. Nothing else is checked.
RELEASE_CHECKED = frozenset({"registration_add", "replay_run", "line_history"})
HOLD = "task_hold"  # the services' unlisted tool the entry alone calls (upgrade_once)
CONFIRM_SECONDS = 60  # how often the user's confirmation of a later line is read, at most
WATCH_SECONDS = 15  # how often a session reads the services' version and tools, to tell the client of a change
LIST_SECONDS_FIRST = 5  # a first listing waits this long for the services before it lists the entry's own tools
SET_UP = ("Call `check_environment`, first with no arguments, for what setting up or starting the services would do "
          "here, show it to the user, and on their yes call `prepare` until it says `done`; then call `status`.")
# How a user updates the plugin; Claude Code reads its own copy of the marketplace, which only the first command renews.
PLUGIN_STEPS = ("in Claude Code, `/plugin marketplace update atelier`, then `/plugin update atelier@atelier`; in "
                "Antigravity, `git pull` in their clone of qOeOp/atelier, then `agy plugin install plugins/atelier` "
                "there (it replaces an edited `mcp_config.json`); then restart the Agent")
CALL_SECONDS = 55  # a forwarded call, joining and checks included, answers within Codex's 60 s; long work is a task


def refusal(code: str, message: str, *actions: str) -> dict:
    return {"code": code, "message": message, "next_actions": list(actions)}


class Refused(Exception):
    def __init__(self, answer: dict):
        super().__init__(answer["message"])
        self.answer = answer


def join_network(socket_path: str | None = None, network: str | None = None, container: str | None = None) -> None:
    """Connect this container to the services' `mcp` network through the Docker API; already connected is fine."""
    socket_path, container = socket_path or docker_api.SOCKET, container or socket.gethostname()  # the host is its id
    try:
        if (network := network or docker_api.services_network(socket_path)) is None:
            raise Refused(refusal("SERVICES_NOT_READY", "there are no services, or they have no network yet", SET_UP))
        status, body = docker_api._docker(socket_path, "POST", f"/networks/{network}/connect", {"Container": container})
    except (RuntimeError, OSError, http.client.HTTPException) as error:  # RuntimeError: Docker refused a read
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
    setup: Callable[[], docker_api.Setup | None] = lambda: docker_api.setup_container(docker_api.SOCKET)
    start: Callable[..., None] = lambda *args: docker_api.start_setup(docker_api.SOCKET, *args)
    remove: Callable[[str], None] = lambda container: docker_api.remove_setup(docker_api.SOCKET, container)
    confirmed: Callable[[], dict | None] = lambda: docker_api.confirmation(docker_api.SOCKET)
    earlier: Callable[[], tuple[Path, str] | None] = lambda: docker_api.earlier_home(docker_api.SOCKET)
    port: Callable[[], str] = lambda: docker_api.ide_port(docker_api.SOCKET)
    clock: Callable[[], float] = time.monotonic
    known: Listing | None = None  # the services' last listing, None while they do not answer
    changed: Callable[[], Awaitable[None]] | None = None  # tells the client the tool list changed (build sets it)
    _release: tuple[float, list[Release]] | None = field(default=None, init=False)
    _tried: set[str] = field(default_factory=set, init=False)  # the releases started since that read
    _asked: float | None = field(default=None, init=False)  # when the user's confirmation was last read
    _starting: tuple[threading.Thread, str, Any] | None = field(default=None, init=False)  # an entry tool's start,
    # its action and `home`: the pull takes minutes
    _line: tuple[Any, str] | None = field(default=None, init=False)  # a `home` setup refused to move, and the line it
    # said goes on there: all that names it while the services are down
    _ended: dict[str, dict] = field(default_factory=dict, init=False)  # how a setup ended that the setup container
    # does not hold, as it would say it: an entry tool's failed start by its action; the services' own move by its
    # release, one that did not start or one whose container the next move's replaced
    _reads: int = field(default=0, init=False)  # reads of the services started
    _recorded: int = field(default=0, init=False)  # the read `known` came from: an older one finishing later is dropped

    def released(self) -> list[Release]:
        if self._release is None or self.clock() - self._release[0] > RELEASE_SECONDS:
            self._release, self._tried = (self.clock(), self.listed()), set()
        return self._release[1]

    def newest(self, version: str | None) -> tuple[Release, Release]:
        """The newest release of the line of `version`, the services' (None: they give none, so this entry's line), and
        the newest release of any line; Withdrawn when the list withdraws `version` itself."""
        found = self.released()
        if version and any(release.withdrawn and release.version == parse(version) for release in found):
            raise Withdrawn(f"release {version} is withdrawn from the release list")
        return newest(found, version or self.version)

    def due(self, services: str) -> list[Release]:
        """The releases to move the services to (`later`), by the list a status or research call read last: each is
        started once a read, so a refused or failed one is tried again on the next, and one of their line that is
        refused does not hold a later line the user confirmed. Reads nothing."""
        if self._release is None or self.clock() - self._release[0] > RELEASE_SECONDS:
            return []
        try:
            return [release for release in later(self._release[1], services) if release.text not in self._tried]
        except (Unlisted, ValueError):
            return []

    def launch(self, release: Release, task: str, home: tuple[Path, str] | None = None,
               action: str | None = None) -> None:
        """Start the setup container on `release`: for the entry tool of `action`, else the services' own upgrade. One
        that does not start is kept in `_ended`."""
        kept = action or release.text
        try:
            self.start(release, task, home, action)
            self._ended.pop(kept, None)
        except Exception as error:  # noqa: BLE001 - said by the tool, or by status and the release check
            self._ended[kept] = {"version": release.text, "state": "failed", "code": "SETUP_FAILED",
                                 "message": f"the setup container did not start: {str(error)[:500]}"}

    def begin(self) -> int:
        """Number a read of the services as it starts."""
        self._reads += 1
        return self._reads

    def record(self, listing: Listing | None, read: int) -> bool:
        """Keep what read `read` found unless a later read was kept already; whether the listing changed."""
        if read < self._recorded:
            return False
        self._recorded = read
        if listing is not None:  # they say their line themselves, and may move to another
            self._line = None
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


@asynccontextmanager
async def _connected(entry: Entry) -> AsyncIterator[mcp.Client]:
    """A client of the services, their network joined first; Refused when it cannot be."""
    await anyio.to_thread.run_sync(entry.join, abandon_on_cancel=True)
    async with mcp.Client(entry.service(), read_timeout_seconds=CALL_SECONDS) as client:
        yield client


async def _listing(entry: Entry) -> Listing:
    """One read of the services; Refused when they cannot be reached."""
    async with _connected(entry) as client:
        return await _read(client)


async def _setup(entry: Entry) -> docker_api.Setup | None:
    """The setup container, None also where Docker cannot say."""
    with suppress(Exception):
        return await anyio.to_thread.run_sync(entry.setup, abandon_on_cancel=True)
    return None


async def _unready(entry: Entry, error: BaseException) -> dict:
    """Why research waits: the setup container moving the services (retry soon), or services that do not answer."""
    setup = await _setup(entry)
    if setup and setup.running:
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


async def _outcomes(entry: Entry) -> dict[str, dict]:
    """How the services' own moves last ended, by release: as the setup container says, or this session keeps
    (Entry._ended); {} while one runs, whichever session started it, or when nothing says."""
    setup = await _setup(entry)
    if setup is None or setup.kind != "upgrade":
        return entry._ended
    return {} if setup.running else {setup.state.get("version", ""): setup.state, **entry._ended}


def _unmoved(outcomes: dict[str, dict], release: str) -> str | None:
    """How the services' own move to `release` ended when it was refused or failed; None otherwise."""
    ended = outcomes.get(release, {})
    if ended.get("state") not in ("refused", "failed"):
        return None
    return (f"the services' move to release {release} {ended['state']} in the setup container ({ended.get('code')}: "
            f"{ended.get('message')})")


def _behind(outcomes: dict[str, dict], release: str, services: str) -> dict:
    """What registration, replays and the history test answer while the services' `services` is older than `release`,
    their line's newest; `status` says the same."""
    unmoved = _unmoved(outcomes, release)
    return refusal(
        "UPGRADE_REFUSED", f"{unmoved}; registration, replays and the history test refuse until they run the newest "
                           "release of their line",
        "Tell the user, with this refusal; it needs no approval, and `status` does what the message calls prepare "
        "again. Research reads and the other tools still run. A `status` ten minutes or more after the last try has "
        "the move tried again, so call it once what refused it has passed (BUSY: a replay, or a Paper run starting or "
        "stopping; one that stays stopped did not resume, and is the user's to stop). BUSY that says Paper runs "
        "cannot keep running does not pass by itself while a run has no end: ask the user to stop them on the Paper "
        "page. Any other refusal that repeats waits for a later release of the line, or for the user.") \
        if unmoved else refusal(
        "UPGRADE_REQUIRED", f"release {release} is newer than the services' {services}: registration, replays and the "
                            "history test run on the newest release of its line",
        "The services move by themselves, with no approval or `prepare`, once none of their tasks runs (`task_status` "
        "lists them). Call `status` then, which starts it, and the tool again a minute later. If it goes on, call "
        "`status`: a move that open Paper runs hold is UPGRADE_REFUSED there, and only the user can stop them.")


async def _release_refusal(entry: Entry, services: str) -> dict | None:
    """Whether the services run the newest release of their line (§7): None when they do."""
    newest, _, refused = await _newest(entry, services, "call the tool again; research waits for the list")
    if newest is None:  # the list was not read, or names no release of the services' line
        return refused
    if newest.version > parse(services):
        return _behind(await _outcomes(entry), newest.text, services)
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


async def _newest(entry: Entry, version: str | None, again: str = "call `status` again") \
        -> tuple[Release | None, Release | None, dict | None]:
    """The newest release of `version`'s line and of any line, or Nones and the refusal that says why (whose hint
    ends: Check the network, then `again`)."""
    try:
        found, any_line = await anyio.to_thread.run_sync(entry.newest, version, abandon_on_cancel=True)
        return found, any_line, None
    except Withdrawn as error:
        return None, None, refusal("RELEASE_WITHDRAWN", f"{error}: research does not run on it",
                                   "The services move to a newer release of their line by themselves when one is "
                                   "listed; otherwise tell the user, with what `status` says of a later line.")
    except Exception as error:  # noqa: BLE001 - any failure to read the list refuses, as a missing fetch did
        return None, None, _list_refusal(error, again)


def _list_refusal(error: Exception, again: str) -> dict:
    """A release list that was read and names nothing to run, or one that could not be read."""
    if isinstance(error, Unlisted):
        return refusal("RELEASE_NOT_LISTED", str(error),
                       "Tell the user: services of a line the list does not name answer research reads only; "
                       "registration, replays and the history test wait until it names one, or until the services move to a "
                       "later line that `status` says is out.")
    return refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {str(error) or type(error).__name__}",
                   f"Check the network, then {again}.")


async def _status(entry: Entry) -> dict:
    """Each part on its own bound, side by side, so one that hangs neither hides nor delays the other's answer. The
    newest releases are of the services' line: by the version they gave last, else this entry's."""
    bound = CALL_SECONDS * 0.9  # within the call's own bound, which stays the backstop
    last = entry.known.version if entry.known and _version_refusal(entry.known.version) is None else None
    found: dict[str, Any] = {}

    async def part(name: str, late: Any, read: Callable[[], Awaitable[Any]]) -> None:
        """`read`'s answer, or `late` where it gives none in time."""
        found[name] = late
        with suppress(TimeoutError), anyio.fail_after(bound):
            found[name] = await read()

    async def listed() -> dict | None:
        try:
            await anyio.to_thread.run_sync(entry.released, abandon_on_cancel=True)
        except Exception as error:  # noqa: BLE001 - said by the answer; not read again in this call
            return _list_refusal(error, "call `status` again")
        return None

    async with anyio.create_task_group() as group:
        group.start_soon(part, "services", (None, refusal(
            "SERVICES_NOT_READY", f"the services did not answer within {bound:g} s", SET_UP)),
            lambda: _services_version(entry))
        group.start_soon(part, "release_refusal", _list_refusal(TimeoutError(), "call `status` again"), listed)
        group.start_soon(part, "port", docker_api.IDE_PORT,  # the IDE's, for a link to its page
                         lambda: anyio.to_thread.run_sync(entry.port, abandon_on_cancel=True))
        group.start_soon(part, "outcomes", {}, lambda: _outcomes(entry))
        group.start_soon(part, "agreed", None, lambda: anyio.to_thread.run_sync(entry.confirmed, abandon_on_cancel=True))
    found["services"], found["services_refusal"] = found["services"]
    unknown = _version_refusal(found["services"]) if found["services"] is not None else None
    in_line = any_line = None
    if found["release_refusal"] is None:  # by the version the services gave in this very call (#6017)
        in_line, any_line, found["release_refusal"] = await _newest(
            entry, None if unknown else found["services"] or last)
        if in_line is None and found["services"] and unknown is None and entry._release:
            # Their own line names nothing to run (withdrawn): a later one is the way on, once the user confirms it.
            any_line = next((release for release in later(entry._release[1], found["services"])
                             if line(release.version) != line(parse(found["services"]))), None)
    answer: dict[str, Any] = {"version": entry.version, "services": found["services"],
                              "newest_in_line": in_line.text if in_line else None,
                              "newest_release": any_line.text if any_line else None}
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
                f"Ask the user to update the atelier plugin: {PLUGIN_STEPS}.")
        elif entry.known and answer["research"] == "ready" and in_line and parse(entry.version) < in_line.version:
            answer["plugin_notice"] = {
                "message": f"this plugin is {entry.version}, older than {in_line.text}, the newest of the services' "
                           "line; it holds nothing up, and the update can wait until the user's work here is done",
                "next_actions": ["Go on with what the user asked, without waiting for an answer about this. Say it "
                                 f"once in this session, in passing: {PLUGIN_STEPS}."]}
    refused = None
    if answer["services"] and unknown is None and answer["newest_in_line"] and \
            parse(answer["newest_in_line"]) > parse(answer["services"]):
        refused = _behind(found["outcomes"], answer["newest_in_line"], answer["services"])
    confirm, tried = None, ""  # `tried`: how the move to a later line that the user confirmed ended
    ready = answer["research"] == "ready"
    if found["release_refusal"]:
        answer["research"], answer["release_refusal"] = "waiting", found["release_refusal"]  # as _release_refusal
    if any_line and (in_line is None or line(any_line.version) != line(in_line.version)):
        if unmoved := _unmoved(found["outcomes"], answer["newest_release"]):
            tried = (f"; the user confirmed release {answer['newest_release']}, and {unmoved}. While the confirmation "
                     "stands and the services answer, it is tried again at a `status` ten minutes or more later")
        given = ready and _agreed(found["agreed"], any_line, answer["services"])
        confirm = refusal(
            "UPGRADE_REFUSED" if tried else "UPGRADE_REQUIRED",
            tried.removeprefix("; ") or f"the user confirmed release {answer['newest_release']}, of a later line",
            "Do not ask for the confirmation again: the services move by themselves once no task or replay runs. "
            "Tell the user what refused the move, if anything did.") if given else refusal(
            "CONFIRM_IN_IDE", f"release {answer['newest_release']} is of a later line: moving to it ends this line's "
                              f"ledger, its open research lines and Paper runs, so only the user starts it{tried}",
            "Tell the user a new line is out, which research lines are open (`research_state`'s `open_lines`) and that "
            "these can be neither continued nor closed after the move, and give them this page, where they confirm it (the "
            "move stops and seals their open Paper runs); the services then move once no replay runs. Until then this line stays as it is: "
            f"http://127.0.0.1:{found['port']}/?confirm=cutover"
            f"&version={answer['newest_release']}")
    if refused and not found["release_refusal"]:  # a later line's page stays given: its move may be the way past
        answer["research"], answer["upgrade_refusal"] = "waiting", {
            **refused, "message": refused["message"] + tried,
            "next_actions": [*refused["next_actions"], *(confirm["next_actions"] if confirm else ())]}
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


def _agreed(confirmed: dict | None, release: Release, services: str) -> bool:
    """Whether the user `confirmed` in the IDE the move from `services`' line to this very release."""
    agreed = confirmed or {}
    return (agreed.get("version"), agreed.get("line"), agreed.get("from_line")) == (
        release.text, line_name(release.version), line_name(parse(services)))


async def _idle(entry: Entry) -> bool:
    """Whether no task of the services is queued or running (mcp_service/tasks.py task_status); False unless they say.
    Else their long work is held for their upgrade (HOLD there): a running `line history` starts no other segment, so
    its task ends and the services become idle (#5898). Best effort: the next watch holds again."""
    with suppress(Exception), anyio.fail_after(CALL_SECONDS):
        async with _connected(entry) as client:
            tasks = ((await client.call_tool("task_status", {})).structured_content or {}).get("tasks")
            if tasks is not None and all(task.get("state") == "finished" for task in tasks):
                return True
            await client.call_tool(HOLD, {})
    return False


async def upgrade_once(entry: Entry, listing: Listing | None) -> None:
    """Start the setup container on the release the services should run, unless a task of theirs runs (§15.2)."""
    if listing is None or _version_refusal(listing.version) is not None:
        return
    due = entry.due(listing.version)
    setup = await _setup(entry) if due else None
    if not due or setup and setup.holds(None):  # an unread outcome: the move waits, still to be started (#6937)
        return
    for found in due:
        if line(found.version) == line(parse(listing.version)):
            break
        # The user's move, confirmed in the IDE for this very release: read at most once a minute.
        if entry._asked is not None and entry.clock() - entry._asked < CONFIRM_SECONDS:
            return
        entry._asked = entry.clock()
        if _agreed(await anyio.to_thread.run_sync(entry.confirmed, abandon_on_cancel=True), found, listing.version):
            break
    else:
        return
    if not await _idle(entry):
        return
    entry._tried.add(found.text)
    if setup and setup.kind == "upgrade" and "version" in setup.state:  # this start replaces what says it
        entry._ended.setdefault(setup.state["version"], setup.state)
    task = f"upgrade-{found.text}-{int(time.time())}"
    # Its outcome says how it went (_outcomes); the services keep running until it moves them.
    await anyio.to_thread.run_sync(entry.launch, found, task, abandon_on_cancel=True)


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
            async with _connected(entry) as client:
                # A plain dict result: the extension's shapes are the services' (typed results are pydantic models).
                return await client.session.send_request(  # type: ignore[type-var]
                    Forward(method=method, params=params), ANSWER)
    except Exception as error:  # noqa: BLE001 - services that do not answer now, said as such
        found: BaseException = error
        while isinstance(found, BaseExceptionGroup) and len(found.exceptions) == 1:  # the client's task group's
            found = found.exceptions[0]
        if isinstance(found, MCPError):  # the services' own answer, as they gave it
            raise found from None
        raise MCPError(types.INTERNAL_ERROR, f"the services do not answer {method} now ({found}); call `status`") from None


def _answer(value: dict, error: bool) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
                                structured_content=value, is_error=error)


STATUS = types.Tool(name="status", description=(
    "This plugin's version, the local services' version, the newest release of their version line and of any line "
    "(a newer line waits for the user's confirmation in the IDE: `upgrade_refusal` CONFIRM_IN_IDE until given), and whether "
    "research can run (`research`: ready or waiting, with the refusal that says why). The services move to the "
    "newest release of their line by themselves once none of their tasks runs; until then `upgrade_refusal` says "
    "UPGRADE_REQUIRED, or UPGRADE_REFUSED: that move was refused, tell the user. `plugin_refusal` PLUGIN_UPDATE: the "
    "services speak to a newer plugin; research still runs. `ide`, once the services run: the address of the IDE, "
    "the user's pages (Paper, Research, History, Live, confirmations); give it to the user, never open it yourself."),
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True))
PREPARE = types.Tool(name="prepare", description=(
    "Install or update the local services by the setup container. The owner's own step: ask the owner in chat before "
    "calling it. No newer release of the services' line needs it (`status`). It starts in the background and answers "
    "`starting`; call it again for `running`, then the outcome once (`state` done, refused or failed, with `code` and "
    "`message`: a refusal says what to do). With the services running, the newest release of their line, its data "
    "directory and owner read from them; otherwise (a first install) the newest release (called again after a refusal "
    "that names another `line`, that line's newest), and give `data` (the data directory's absolute host path: an "
    "existing directory the owner owns) with `uid` and `gid` (`id -u`, `id -g`); called without them it says which "
    "directory to ask the user about. It moves to a later line only once the user confirmed it in the IDE (`status`). "
    "`check_environment` says first what it would do. While that one's setup runs or, for ten minutes, its outcome is "
    "unread, `prepare` refuses SETUP_BUSY."),
    input_schema={"type": "object", "properties": {
        "data": {"type": "string"}, "uid": {"type": "integer", "minimum": 0}, "gid": {"type": "integer", "minimum": 0}},
        "additionalProperties": False},
    annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                      open_world_hint=True))
CHECK = types.Tool(name="check_environment", description=(
    "What `prepare` would do here: the setup container's check, with `prepare`'s arguments and release. It installs and "
    "moves nothing; it pulls the release's service image. Its outcome's `message` is the plan (first, update or same), or "
    "a refusal says what to do first; show it to the owner before asking for `prepare`. Answered as `prepare` is: "
    "`starting`, `running`, then the outcome once, or a new check when it was left unread for ten minutes. One setup "
    "container runs at a time: while `prepare`'s runs or its outcome is unread, this refuses SETUP_BUSY."),
    input_schema=PREPARE.input_schema,
    annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                      open_world_hint=True))
OWN = (STATUS, CHECK, PREPARE)
INSTRUCTIONS = ("Research tools of trade-research, read from and forwarded to the local services, and the entry's own "
                + ", ".join(f"`{tool.name}`" for tool in OWN) + "; `status` reports this plugin's version, the "
                "services' and the newest release. Ask the owner before `prepare`. While the services start or "
                "upgrade only the entry's own tools are listed and research calls answer UPGRADING (call again later) "
                "or SERVICES_NOT_READY. A refusal (code, message, next_actions; the services' also expected) says "
                "what to do. The research skills are the services' too: MCP skills, or read by `skill_read`.\n\n" + RULES)
TOOL = {"prepare": PREPARE.name, "check": CHECK.name}  # deploy/setup.py's action, and the entry tool that runs it
ACTION = {tool: action for action, tool in TOOL.items()}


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

    if entry._starting is not None and entry._starting[0].is_alive():
        return ({"state": "starting", "action": action}, False) if entry._starting[1] == action else \
            busy(entry._starting[1])
    if failed := entry._ended.pop(action, None):  # another tool's failed start is that tool's to say
        return refusal("SETUP_FAILED", failed["message"],
                       "Call it again; if it persists, check Docker, the network and that `data` still exists."), True
    earlier = None
    try:
        held = await run(entry.setup)
        if held and held.kind in docker_api.KEPT and held.kind != action and held.holds(action):
            return busy(held.kind)
        if held and held.running:
            return {**held.state, **({"action": action} if held.kind == action else
                                     {"message": "the services' own upgrade runs"})}, False
        if held and held.kind == action and held.holds(action):  # an old one stays until the new start takes its name
            await run(lambda: entry.remove(held.id))
            going = held.state.get("line") if held.state["state"] == "refused" else None
            if going and entry._starting and entry._starting[2] and not await _answering(entry):
                entry._line = entry._starting[2], going
                if going != line_name(parse(held.state["version"])):
                    return {**held.state, "next_actions": [
                        f"The services are down, and line {going} is the one to go on with: call `{TOOL[action]}` again "
                        "with the same arguments, which now takes that line's newest release."]}, True
            return held.state, held.state["state"] in ("refused", "failed")
        given = bool(arguments) or await _answering(entry)
        if not given:
            earlier = await run(entry.earlier)
    except Exception as error:  # noqa: BLE001 - Docker that cannot be asked
        return refusal("SERVICES_UNREACHABLE", f"Docker could not be asked: {error}",
                       "Check the plugin's Docker connection setting, then call it again."), True
    home = None
    if arguments:
        data, uid, gid = arguments.get("data"), arguments.get("uid"), arguments.get("gid")
        if not isinstance(data, str) or not Path(data).is_absolute() or ".." in Path(data).parts \
                or not all(type(number) is int and number >= 0 for number in (uid, gid)):
            return refusal("USAGE_ERROR", "`data` is the data directory's absolute host path, with `uid` and `gid` "
                                          "its owner's", "Give all three, or none while the services run."), True
        home = (Path(data), f"{uid}:{gid}")
    elif not given:
        step = f"Docker still names an earlier deployment's: {earlier[0]}, owner {earlier[1]} (uid:gid). Ask the user " \
            "whether to go on with it, then give it." if earlier else \
            "Ask the user whether Atelier was installed on this computer before, and for that directory: another one " \
            "leaves its market data unused. For a new install suggest `~/.local/share/trade`, made first."
        return refusal("USAGE_ERROR", "the services do not answer, so their data directory cannot be read from them",
                       step, "Give `data` (its absolute host path) with `uid` and `gid` (`id -u`, `id -g`), the "
                             "owner's."), True
    try:
        listed = await run(entry.released)
        services = entry.known.version if entry.known and _version_refusal(entry.known.version) is None else None
        if entry.known is None and entry._line and entry._line[0] == home:
            services = next((release.text for release in listed if release.release["line"] == entry._line[1]), None)
            if services is None:
                raise Unlisted(f"the release list names no release of line {entry._line[1]}, which is installed")
        # Once the services run their line's newest, a later line's newest: when the user confirmed it in the IDE.
        move = next(iter(later(listed, services)), None) if services else None
        if services and move and line(move.version) != line(parse(services)) and \
                _agreed(await run(entry.confirmed), move, services):
            release = move
        else:
            release, _ = newest(listed, services)
    except Exception as error:  # noqa: BLE001 - a list that cannot be read or names nothing to install
        return _list_refusal(error, "call it again"), True
    task = f"{action}-{release.text}-{int(time.time())}"
    entry._starting = (threading.Thread(target=entry.launch, args=(release, task, home, action), daemon=True),
                       action, home)
    entry._starting[0].start()
    return {"state": "starting", "action": action, "version": release.text, "task": task, "next_actions": [
        f"Call `{TOOL[action]}` again for its outcome: `task_status` knows only the services' tasks."]}, False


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
        name, arguments = params.name, dict(params.arguments or {})
        try:
            with anyio.fail_after(CALL_SECONDS):
                if name in ACTION:
                    return _answer(*await _prepare(entry, arguments, ACTION[name]))
                if name == STATUS.name:
                    return _answer(await _status(entry), False)
                return await _forward(entry, name, arguments)
        except Refused as refused:
            return _answer(refused.answer, refused.answer["code"] != "UPGRADING")  # upgrading is not an error
        except TimeoutError:
            step = (f"Call `{name}` again; Docker or the network may be slow." if name in {tool.name for tool in OWN} else
                    "Call `status`; read the result with the matching read tool before repeating a write.")
            return _answer(refusal("SERVICES_FAILED", f"{name} did not answer within {CALL_SECONDS} s", step), True)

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


VERSION_FILE = Path(__file__).with_name("VERSION")  # this plugin's version, written by the image build


def main() -> int:
    version = VERSION_FILE.read_text().strip()
    parse(version)
    entry = Entry(version)
    server = build(entry)

    async def serve() -> None:
        async with stdio_server() as (read, write), anyio.create_task_group() as group:
            group.start_soon(watch, entry)
            await server.run(read, write, options(server))
            group.cancel_scope.cancel()

    anyio.run(serve)
    return 0
