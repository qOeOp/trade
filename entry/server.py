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
  which moves them (deploy/setup.py); a running task is waited for. Forward only. A later line moves only once the
  user confirmed that release on the IDE's page (`status` gives its link, CONFIRM_IN_IDE), read here as the page
  wrote it (deploy/setup.py CONFIRMED) through the ledger's container. An unreadable list moves nothing.

- the services' skills (the MCP Skills extension: `skills/list`, `skills/get`, and each file by `resources/read`)
  are forwarded as they serve them, so this entry declares that extension too;
- the services declare the oldest entry version they speak to (extension `io.github.qoeop/entry`,
  `minEntryVersion`): an older entry still forwards, and `status` asks for the plugin's update.

Its own tool, `status`, reports the three versions.
"""

from __future__ import annotations

import argparse
from collections.abc import Awaitable, Callable
from contextlib import suppress
import contextvars
from dataclasses import dataclass, field
import http.client
import io
import json
import os
from pathlib import Path
import re
import socket
import tarfile
import time
from typing import Any
import urllib.parse
import urllib.request

import anyio
import mcp
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.server import NotificationOptions
from mcp.server.stdio import stdio_server
from mcp.server.subscriptions import InMemorySubscriptionBus, ListenHandler, ToolsListChanged
from mcp.shared.exceptions import MCPError
import mcp_types as types
from pydantic import TypeAdapter


SERVICE = "http://mcp:13340/mcp"  # the services' MCP server, by its compose name on the `mcp` network
NETWORK = "trade-ide_mcp"  # the compose project's `mcp` network (deploy/compose.yaml, project trade-ide)
SOCKET = "/var/run/docker.sock"
RELEASES = "https://raw.githubusercontent.com/qOeOp/atelier/main/releases.json"  # deploy/release-list.md
RELEASE_SECONDS = 600  # one read of the release list serves the calls of the next ten minutes
# A list entry's fields but `withdrawn`: the release the setup container installs (deploy/setup.py KEYS).
RELEASE_KEYS = ("version", "revision", "line", "TRADE_IDE_IMAGE", "TRADE_SERVICE_IMAGE", "TRADE_RUNTIME_IMAGE")
SKILLS = "io.modelcontextprotocol/skills"  # the MCP Skills extension, which the services serve and this forwards
ENTRY_EXTENSION = "io.github.qoeop/entry"  # where the services name the oldest entry version they speak to
INTERNAL_ERROR = -32603
SERVICES_CONTAINER = "trade-ide-mcp-1"  # mcp's container: its labels name the data directory, its user the owner
LEDGER_CONTAINER = "trade-ide-ledger-1"  # mounts the service directory, where the IDE's page writes CONFIRMED
CONFIRMED = "dolt/cutover-confirmed.json"  # under the data directory: the user's move to a later line (deploy/setup.py)
IDE_CONTAINER, IDE_PORT = "trade-ide-ide-1", "8765"  # the IDE's container and the port it publishes unless set
PULL_SECONDS = 300  # a pull may report nothing this long while it extracts a layer
# §7: these read the release list first: the tools of `registration add`, `replay run` and `line history`, which the
# services serve as tasks (mcp_service/tools.py LONG): the check runs before the call that submits one. It replaces
# the checkout's STALE_CHECKOUT one for one (§12.2): `registration.runner.require_current` guards exactly registration
# add and the sealed `replay.entry.run`, which line history's replays go through. Nothing else is checked.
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


def line_name(version: tuple[int, int, int]) -> str:
    """A line as the release list names it: v0.<minor> before 1.0, v<major> from 1.0."""
    return "v" + ".".join(map(str, line(version)))


def refusal(code: str, message: str, *actions: str) -> dict:
    return {"code": code, "message": message, "next_actions": list(actions)}


class Unlisted(ValueError):
    """The release list was read and names no release of this version's line."""


class Withdrawn(ValueError):
    """The release list was read and withdraws this version: research refuses on it (§15.3)."""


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


def _docker(socket_path: str, method: str, path: str, body: dict | bytes | None = None,
            seconds: float = JOIN_SECONDS, raw: bool = False) -> tuple[int, Any]:
    """One Docker API request over its Unix socket: the status and the body (bytes with `raw`, else text). A bytes
    body is a tar archive."""
    class Connection(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(_left(seconds))
            self.sock.connect(socket_path)

    connection = Connection("docker")
    try:
        if isinstance(body, bytes):
            connection.request(method, path, body, {"Content-Type": "application/x-tar"})
        else:
            connection.request(method, path, None if body is None else json.dumps(body),
                               {"Content-Type": "application/json"} if body is not None else {})
        response = connection.getresponse()
        answered = response.read()
        return response.status, answered if raw else answered.decode(errors="replace")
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


@dataclass(frozen=True)
class Release:
    """One entry of the release list."""
    version: tuple[int, int, int]
    release: dict  # what the setup container installs: the entry's RELEASE_KEYS
    withdrawn: bool

    @property
    def text(self) -> str:
        return ".".join(map(str, self.version))


def releases(url: str = RELEASES) -> list[Release]:
    """The release list (deploy/release-list.md), oldest first; ValueError for one not of its format, read whole."""
    request = urllib.request.Request(url, headers={"User-Agent": "trade-entry"})
    with urllib.request.urlopen(request, timeout=_left(LIST_SECONDS)) as response:
        listed = json.load(response)
    items = listed.get("releases") if isinstance(listed, dict) and set(listed) == {"releases"} else None
    if not isinstance(items, list) or not items:
        raise ValueError("the release list names no release")
    found = []
    for item in items:
        if (not isinstance(item, dict) or set(item) != {*RELEASE_KEYS, "withdrawn"}
                or not isinstance(item["withdrawn"], bool) or not isinstance(item["version"], str)):
            raise ValueError(f"the release list holds an entry not of its format: {str(item)[:200]}")
        version = parse(item["version"])
        if item["line"] != line_name(version):
            raise ValueError(f"the release list names line {item['line']!r} for version {item['version']}")
        found.append(Release(version, {key: item[key] for key in RELEASE_KEYS}, item["withdrawn"]))
    return found


def newest(found: list[Release], version: str) -> tuple[Release, Release]:
    """The newest release of `version`'s line and of any line, withdrawn ones left out (deploy/release-list.md)."""
    kept = [release for release in found if not release.withdrawn]
    own = line(parse(version))
    same = [release for release in kept if line(release.version) == own]
    if not same:  # a list that names nothing of this line cannot say this version is its newest
        raise Unlisted(f"the release list names no release of version {version}'s line")
    return max(same, key=lambda release: release.version), max(kept, key=lambda release: release.version)


def _caller(socket_path: str) -> Callable[..., str]:
    """A Docker API step that raises RuntimeError on any answer but those it accepts."""
    def call(method: str, path: str, body: dict | bytes | None = None, ok: tuple[int, ...] = (200,),
             seconds: float = JOIN_SECONDS) -> str:
        status, text = _docker(socket_path, method, path, body, seconds)
        if status not in ok:
            raise RuntimeError(f"Docker answered {method} {path.split('?')[0]} with {status}: {text[:300]}")
        return text
    return call


def services_home(call: Callable[..., str]) -> tuple[Path, str]:
    """The data directory and its owner, from the running services: the env file compose names, mcp's user."""
    services = json.loads(call("GET", f"/containers/{SERVICES_CONTAINER}/json"))
    env = (services["Config"]["Labels"] or {}).get("com.docker.compose.project.environment_file", "")
    data, user = Path(env).parent.parent, services["Config"]["User"]
    if not env.endswith("/deploy/.env") or not re.fullmatch(r"\d+:\d+", user or ""):
        raise RuntimeError(f"{SERVICES_CONTAINER} was not started by the setup container (env file {env!r}, user "
                           f"{user!r})")
    return data, user


def confirmation(socket_path: str) -> dict | None:
    """The user's confirmation of a move to a later line, as the IDE's page wrote it (deploy/setup.py CONFIRMED), read
    through the ledger's container, which mounts it; None when there is none or it cannot be read."""
    with suppress(Exception):
        data, _ = services_home(_caller(socket_path))
        query = urllib.parse.urlencode({"path": str(data / CONFIRMED)})
        status, archive = _docker(socket_path, "GET", f"/containers/{LEDGER_CONTAINER}/archive?{query}", raw=True)
        if status == 200:
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                member = tar.next()
                file = tar.extractfile(member) if member is not None and member.isfile() else None
                value = json.loads(file.read(1 << 16)) if file is not None else None
            return value if isinstance(value, dict) else None
    return None


def ide_port(socket_path: str) -> str:
    """The host port the IDE publishes (TRADE_IDE_PORT, deploy/compose.yaml), the default where it cannot be read."""
    with suppress(Exception):
        status, text = _docker(socket_path, "GET", f"/containers/{IDE_CONTAINER}/json")
        if status == 200:
            bound = json.loads(text)["HostConfig"]["PortBindings"][f"{IDE_PORT}/tcp"][0]["HostPort"]
            if re.fullmatch(r"[0-9]{1,5}", bound):
                return bound
    return IDE_PORT


def start_setup(socket_path: str, release: Release, task: str) -> None:
    """Start `release`'s service image as the setup container (§4.2, deploy/setup.py), as .github/scripts/
    fresh-setup.sh does: in the background under its fixed name, as the data directory's owner, with the Docker
    connection's group, the data directory at its own path, the release passed as a file. Both read from the
    running services: the data directory from the env file compose names, the owner from mcp's user. A name already
    taken (another session's start) is that session's upgrade. RuntimeError when Docker refuses a step."""
    call = _caller(socket_path)

    data, user = services_home(call)
    own = json.loads(call("GET", f"/containers/{socket.gethostname()}/json"))
    host = next((mount["Source"] for mount in own.get("Mounts", []) if mount.get("Destination") == socket_path), None)
    if host is None:
        raise RuntimeError(f"this container's Docker connection {socket_path} is not a mount Docker names")
    image = release.release["TRADE_SERVICE_IMAGE"]
    name, digest = image.split("@")
    pulled = call("POST", "/images/create?" + urllib.parse.urlencode({"fromImage": name, "tag": digest}),
                  seconds=PULL_SECONDS)
    if '"error"' in pulled:
        raise RuntimeError(f"the pull of {image} failed: {pulled[-300:]}")
    command = ["-m", "deploy.setup", "prepare", "--data", str(data), "--task", task, "--release", "/tmp/release.json"]
    definition = {"Image": image, "User": user, "Entrypoint": ["python"], "Cmd": command, "Env": ["HOME=/tmp"],
                  "HostConfig": {"AutoRemove": True, "GroupAdd": [str(os.stat(socket_path).st_gid)],
                                 "Binds": [f"{host}:/var/run/docker.sock", f"{data}:{data}"]}}
    created = call("POST", f"/containers/create?name={SETUP}", definition, ok=(201, 409))
    if '"Id"' not in created:  # 409: the name is taken, the lock between sessions, unless what holds it never started
        held = json.loads(call("GET", f"/containers/{SETUP}/json", ok=(200, 404)) or "{}")
        if held.get("State", {}).get("Status") != "created":  # running or ended: that session's upgrade
            return
        call("DELETE", f"/containers/{held['Id']}?force=1", ok=(204, 404))  # by id: never a later session's
        created = call("POST", f"/containers/create?name={SETUP}", definition, ok=(201,))
    container = json.loads(created)["Id"]
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        text = json.dumps(release.release).encode()
        info = tarfile.TarInfo("release.json")
        info.size, info.mode = len(text), 0o644
        tar.addfile(info, io.BytesIO(text))
    try:
        call("PUT", f"/containers/{container}/archive?path=/tmp", archive.getvalue())
        call("POST", f"/containers/{container}/start", ok=(204,))
    except Exception:
        with suppress(Exception):  # a container never started would hold the name from every later upgrade
            call("DELETE", f"/containers/{container}?force=1", ok=(204, 404))
        raise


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
    setup: Callable[[], bool] = setup_running
    start: Callable[[Release, str], None] = lambda release, task: start_setup(SOCKET, release, task)
    confirmed: Callable[[], dict | None] = lambda: confirmation(SOCKET)
    port: Callable[[], str] = lambda: ide_port(SOCKET)
    clock: Callable[[], float] = time.monotonic
    known: Listing | None = None  # the services' last listing, None while they do not answer
    changed: Callable[[], Awaitable[None]] | None = None  # tells the client the tool list changed (build sets it)
    _release: tuple[float, list[Release]] | None = field(default=None, init=False)
    _tried: tuple[float, str] | None = field(default=None, init=False)  # the list read and the release last started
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
    except Withdrawn as error:
        return refusal("RELEASE_WITHDRAWN", f"{error}: research does not run on it",
                       "The services move to a newer release of their line by themselves when one is listed; otherwise tell "
                       "the user.")
    except Exception as error:  # noqa: BLE001 - any failure to read the list refuses, as a missing fetch did
        return refusal("RELEASE_LIST_UNREADABLE", f"the release list could not be read: {error}",
                       "Check the network, then call the tool again; research waits for the list.")
    if newest.version > parse(services):
        return refusal("UPGRADE_REQUIRED", f"release {newest.text} is newer than the services' {services}: research "
                                           "runs on the newest release of its line",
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


async def _newest(entry: Entry, version: str) -> tuple[str | None, str | None, dict | None]:
    """The newest release of `version`'s line and of any line, or Nones and the refusal that says why."""
    try:
        found, any_line = await anyio.to_thread.run_sync(entry.newest, version, abandon_on_cancel=True)
        return found.text, any_line.text, None
    except Unlisted as error:
        return None, None, refusal("RELEASE_NOT_LISTED", str(error),
                                   "Ask the user to set up the services from a listed release.")
    except Withdrawn as error:
        return None, None, refusal("RELEASE_WITHDRAWN", f"{error}: research does not run on it",
                                   "The services move to a newer release of their line by themselves when one is listed; otherwise tell "
                       "the user.")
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
    oldest = entry.known.min_entry if entry.known and answer["services"] else None
    with suppress(ValueError):  # a declaration that names no version asks nothing
        if oldest and parse(entry.version) < parse(oldest):
            answer["plugin_refusal"] = refusal(
                "PLUGIN_UPDATE", f"this plugin's entry {entry.version} is older than the {oldest} the services "
                                 f"{answer['services']} speak to: research still runs, some tools may refuse",
                "Ask the user to update the atelier plugin (`/plugin update atelier@atelier`), then start a new "
                "session.")
    if found["release_refusal"]:
        answer["release_refusal"] = found["release_refusal"]
    elif answer["newest_release"] and answer["newest_in_line"] and \
            line(parse(answer["newest_release"])) != line(parse(answer["newest_in_line"])):
        answer["upgrade_refusal"] = refusal(
            "CONFIRM_IN_IDE", f"release {answer['newest_release']} is of a later line: moving to it ends this line's "
                              "ledger and Paper runs, so only the user starts it (§4.4)",
            "Tell the user a new line is out and give them this page, where they confirm it (stopping their Paper "
            "runs first); the services then move once idle. Research goes on on this line meanwhile: "
            f"http://127.0.0.1:{await anyio.to_thread.run_sync(entry.port, abandon_on_cancel=True)}/?confirm=cutover"
            f"&version={answer['newest_release']}")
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


async def upgrade_once(entry: Entry, listing: Listing | None) -> None:
    """Start the setup container on the release the services should run, unless a task of theirs runs (§15.2)."""
    if listing is None or _version_refusal(listing.version) is not None:
        return
    found = entry.target(listing.version)
    if found is None or await anyio.to_thread.run_sync(entry.setup, abandon_on_cancel=True):
        return
    if line(found.version) != line(parse(listing.version)):  # the user's move: confirmed in the IDE for this release
        agreed = await anyio.to_thread.run_sync(entry.confirmed, abandon_on_cancel=True) or {}
        if (agreed.get("version"), agreed.get("line"), agreed.get("from_line")) != (
                found.text, line_name(found.version), line_name(parse(listing.version))):
            return
    if await _busy(entry):
        return
    entry.tried(found)  # one start per list read: a refused or failed one is tried again on the next read
    task = f"upgrade-{found.text}-{int(time.time())}"
    with suppress(Exception):  # its progress file says how it went; the services keep running until it moves them
        await anyio.to_thread.run_sync(entry.start, found, task, abandon_on_cancel=True)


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
    "newest release of their line by themselves once none of their tasks runs. `plugin_refusal` PLUGIN_UPDATE: the "
    "services speak to a newer plugin; research still runs."),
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
    parser.add_argument("--docker-socket", default=os.environ.get("TRADE_DOCKER_SOCKET", SOCKET),
                        help=f"the Docker connection (default: TRADE_DOCKER_SOCKET or {SOCKET})")
    args = parser.parse_args(argv)
    try:
        args.version = version_of(args.version)
    except ValueError as exc:
        parser.error(f"{exc}: give --version or TRADE_VERSION, or the VERSION file beside the server")
    entry = Entry(args.version, join=lambda: join_network(args.docker_socket),
                  setup=lambda: setup_running(args.docker_socket),
                  start=lambda release, task: start_setup(args.docker_socket, release, task))
    server = build(entry)

    async def serve() -> None:
        async with stdio_server() as (read, write), anyio.create_task_group() as group:
            group.start_soon(watch, entry)
            await server.run(read, write, options(server))
            group.cancel_scope.cancel()

    anyio.run(serve)
    return 0
