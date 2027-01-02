"""The entry container's Docker API calls over the Docker connection it is given: the setup container (deploy/setup.py)
started, found and read, and what the running services' containers say (the data directory, its owner, the IDE's port,
the user's confirmation of a later line)."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
import http.client
import io
from itertools import pairwise
import json
import os
from pathlib import Path
import re
import socket
import tarfile
import time
from typing import Any
import urllib.parse

from entry.releases import Release, _left

SOCKET = "/var/run/docker.sock"
# The services' containers and network are found by the labels compose gives them, never by name. The projects are
# deploy/names.py PROJECT and BEFORE_0_10: this entry still serves a deployment of 0.9 and starts the 0.10 setup that moves it.
PROJECT, SERVICE, NETWORK = (f"com.docker.compose.{label}" for label in ("project", "service", "network"))
PROJECTS = ("atelier", "trade-ide")
MCP = "mcp"  # the service whose labels name the data directory and its user the owner, and the network it answers on
LEDGER = "ledger"  # the service that mounts the service directory, where the IDE's page writes CONFIRMED
CONFIRMED = "dolt/cutover-confirmed.json"  # under the data directory: the user's move to a later line (deploy/setup.py)
IDE, IDE_PORT = "ide", "8765"  # the IDE's service and the port it publishes unless set
PULL_SECONDS = 300  # a pull may report nothing this long while it extracts a layer
SETUP = "trade-setup"  # the setup container's fixed name (§4.2): while it runs, the services are being moved
JOIN_SECONDS = 30  # a Docker API step, at most; less when the call has less time left (_left)
FOLLOWS = "TRADE_ENTRY_FOLLOWS=1"  # tells 0.10's deploy/setup.py, the last to ask, that this entry finds the services under both names
KIND, KEPT = "trade.setup", ("prepare", "check")  # the setup container's label: the action of one kept to be read
KEPT_SECONDS = 600  # how long an entry tool's ended setup is its outcome, unread, to everyone (_unread)
START_SECONDS = 2 * JOIN_SECONDS  # a setup container's creation and start: two steps
NAME_TRIES, NAME_SECONDS = 5, 1  # a start asks again for a name that is being freed


def _docker(socket_path: str, method: str, path: str, body: dict | None = None,
            seconds: float = JOIN_SECONDS, raw: bool = False) -> tuple[int, Any]:
    """One Docker API request over its Unix socket: the status and the body (bytes with `raw`, else text)."""
    class Connection(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(_left(seconds))
            self.sock.connect(socket_path)

    connection = Connection("docker")
    try:
        connection.request(method, path, None if body is None else json.dumps(body),
                           {"Content-Type": "application/json"} if body is not None else {})
        response = connection.getresponse()
        answered = response.read()
        return response.status, answered if raw else answered.decode(errors="replace")
    finally:
        connection.close()


def _caller(socket_path: str) -> Callable[..., str]:
    """A Docker API step that raises RuntimeError on any answer but those it accepts."""
    def call(method: str, path: str, body: dict | None = None, ok: tuple[int, ...] = (200,),
             seconds: float = JOIN_SECONDS) -> str:
        status, text = _docker(socket_path, method, path, body, seconds)
        if status not in ok:
            raise RuntimeError(f"Docker answered {method} {path.split('?')[0]} with {status}: {text[:300]}")
        return text
    return call


def _labelled(call: Callable[..., str], path: str, label: str) -> list[dict]:
    """What Docker lists at `path` with `label`, of the services' projects."""
    query = urllib.parse.urlencode({"all": "1", "filters": json.dumps({"label": [label]})})
    return [item for item in json.loads(call("GET", f"{path}?{query}"))
            if (item["Labels"] or {}).get(PROJECT) in PROJECTS]


def held(call: Callable[..., str], name: str) -> dict | None:
    """The container of compose service `name`, as Docker lists it: the running one, else the newest (a move to another
    line has both projects' for a while). None when there is none; a read that fails raises."""
    return max(_labelled(call, "/containers/json", f"{SERVICE}={name}"), default=None,
               key=lambda item: (item["State"] == "running", item["Created"]))


def service(call: Callable[..., str], name: str) -> dict:
    """The container `held` finds; RuntimeError when there is none."""
    if (found := held(call, name)) is None:
        raise RuntimeError(f"there is no {name} service here")
    return found


def services_network(socket_path: str) -> str | None:
    """The name of the network the mcp service answers on, None while there is none."""
    call = _caller(socket_path)
    if (found := held(call, MCP)) is None:
        return None
    networks = {item["Name"] for item in _labelled(call, "/networks", f"{NETWORK}={MCP}")}
    return next((name for name in found["NetworkSettings"]["Networks"] if name in networks), None)


def services_home(call: Callable[..., str]) -> tuple[Path, str]:
    """The data directory and its owner, from the running services: the env file compose names, mcp's user."""
    services = json.loads(call("GET", f"/containers/{service(call, MCP)['Id']}/json"))
    env = (services["Config"]["Labels"] or {}).get("com.docker.compose.project.environment_file", "")
    data, user = Path(env).parent.parent, services["Config"]["User"]
    if not env.endswith("/deploy/.env") or not re.fullmatch(r"\d+:\d+", user or ""):
        raise RuntimeError(f"the {MCP} service was not started by the setup container (env file {env!r}, user "
                           f"{user!r})")
    return data, user


def earlier_home(socket_path: str) -> tuple[Path, str] | None:
    """The data directory and owner of a deployment whose services are down, from the mcp container Docker still holds:
    its --workspace lies there however it was started (services_home's env file may be a checkout's). None when Docker
    has no such container or it names none; a read that fails raises, never a deployment taken for none."""
    call = _caller(socket_path)
    if (found := held(call, MCP)) is None:
        return None
    config = json.loads(call("GET", f"/containers/{found['Id']}/json"))["Config"]
    given = next((item for item in config["Cmd"] or [] if item.startswith("--workspace=")), None)
    return (Path(given.split("=", 1)[1]).parent, config["User"]) if given else None


def confirmation(socket_path: str) -> dict | None:
    """The user's confirmation of a move to a later line, as the IDE's page wrote it (deploy/setup.py CONFIRMED), read
    through the ledger's container, which mounts it; None when there is none or it cannot be read."""
    with suppress(Exception):
        call = _caller(socket_path)
        data, _ = services_home(call)
        query = urllib.parse.urlencode({"path": str(data / CONFIRMED)})
        status, archive = _docker(socket_path, "GET", f"/containers/{service(call, LEDGER)['Id']}/archive?{query}", raw=True)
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
        status, text = _docker(socket_path, "GET", f"/containers/{service(_caller(socket_path), IDE)['Id']}/json")
        if status == 200:
            bound = json.loads(text)["HostConfig"]["PortBindings"][f"{IDE_PORT}/tcp"][0]["HostPort"]
            if re.fullmatch(r"[0-9]{1,5}", bound):
                return bound
    return IDE_PORT


def start_setup(socket_path: str, release: Release, task: str, home: tuple[Path, str] | None = None,
                action: str | None = None) -> None:
    """Start `release`'s service image as the setup container (§4.2, deploy/setup.py), as .github/scripts/
    fresh-setup.sh does: in the background under its fixed name, as the data directory's owner, with the Docker
    connection's group, the data directory at its own path, the release as an argument; with no capabilities, no new
    privileges and a read-only root but for a tmpfs /tmp. `action`: that of deploy/setup.py an entry tool starts, else the
    services' own upgrade (Setup.kind), a prepare. `home`, the data directory and its owner (uid:gid), else both read
    from the running services: the env file compose names, mcp's user. It stays once it ends. A name already taken is
    left to its holder: a running setup (another session's), one another call created less than START_SECONDS ago, and
    an entry tool's unread outcome (_unread). Another that never started or ended is removed, and a name its holder
    gives up meanwhile is asked for again. RuntimeError when Docker refuses a step."""
    call = _caller(socket_path)

    data, user = home or services_home(call)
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
    command = ["-m", "deploy.setup", action or "prepare", "--data", str(data), "--task", task, "--release",
               json.dumps(release.release)]
    definition = {"Image": image, "User": user, "Entrypoint": ["python"], "Cmd": command, "Env": ["HOME=/tmp", FOLLOWS],
                  "Labels": {KIND: action or "upgrade"},
                  "HostConfig": {"GroupAdd": [str(os.stat(socket_path).st_gid)],
                                 "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"], "ReadonlyRootfs": True,
                                 "Tmpfs": {"/tmp": ""},
                                 "Binds": [f"{host}:/var/run/docker.sock"],
                                 # a mount, not a bind: a data directory that does not exist is refused, not made by
                                 # dockerd as root
                                 "Mounts": [{"Type": "bind", "Source": str(data), "Target": str(data)}]}}
    created = call("POST", f"/containers/create?name={SETUP}", definition, ok=(201, 409))
    for _ in range(NAME_TRIES):  # 409: the name is taken, the lock between sessions, unless what holds it never started
        if '"Id"' in created:
            break
        held = json.loads(call("GET", f"/containers/{SETUP}/json", ok=(200, 404)) or "{}")
        status, kind = held.get("State", {}).get("Status"), (held.get("Config", {}).get("Labels") or {}).get(KIND)
        if status is None or status == "removing":  # another session removed it meanwhile (#6979)
            time.sleep(NAME_SECONDS)
        elif (status not in ("created", "exited", "dead")  # running: that session's
              or status == "created" and _since(held.get("Created")) < START_SECONDS  # its call starts it now (#6825)
              or status != "created" and _unread(kind, _since(held["State"].get("FinishedAt")), action)):
            return
        else:
            call("DELETE", f"/containers/{held['Id']}?force=1", ok=(204, 404, 409))  # by id: never a later session's
        created = call("POST", f"/containers/create?name={SETUP}", definition, ok=(201, 409))
    if '"Id"' not in created:
        raise RuntimeError(f"the name {SETUP} stays taken: {created[:300]}")
    container = json.loads(created)["Id"]
    try:
        call("POST", f"/containers/{container}/start", ok=(204,))
    except Exception:
        with suppress(Exception):  # a container never started would hold the name from every later upgrade
            call("DELETE", f"/containers/{container}?force=1", ok=(204, 404))
        raise


def _since(stamp: str | None) -> float:
    """Seconds since Docker's timestamp `stamp`; infinite when Docker does not say."""
    with suppress(TypeError, ValueError):
        return time.time() - datetime.fromisoformat(stamp or "").timestamp()
    return float("inf")


def _unread(kind: str | None, age: float, action: str | None) -> bool:
    """Whether a setup of `kind` that ended `age` seconds ago is still an outcome its tool is to read, which a start of
    `action` (None: the services' own upgrade) leaves alone: an entry tool's, for KEPT_SECONDS. Then a check's says what
    `prepare` would have done, not what it would do now (#6829), and nothing else would start the services' upgrade
    (#5842). A prepare's is told at any age to the entry tools: dropping it would start an install."""
    return kind in KEPT and (age < KEPT_SECONDS or kind == "prepare" and action is not None)


@dataclass(frozen=True)
class Setup:
    """The setup container Docker holds (§4.2). `kind`: the action of one an entry tool started (KEPT), which that tool
    reads once, or "upgrade", the services' own, which every session reads until the next takes the name. `state`:
    {"state": "running"}, or, ended, the task state it printed last (its version, state done, refused or failed, code
    and message). `age`: seconds since it ended."""
    id: str
    kind: str
    state: dict
    age: float = 0

    @property
    def running(self) -> bool:
        return self.state["state"] == "running"

    def holds(self, action: str | None) -> bool:
        """Whether it keeps a start of `action` off: it runs, or is an unread outcome."""
        return self.running or _unread(self.kind, self.age, action)


def setup_container(socket_path: str) -> Setup | None:
    """The setup container, None without one that ran; a read that fails raises."""
    held = json.loads(_caller(socket_path)("GET", f"/containers/{SETUP}/json", ok=(200, 404)) or "{}")
    state = held.get("State", {})
    if not state.get("Running") and state.get("Status") not in ("exited", "dead"):
        return None  # none, or one another session creates or never started: the next start removes it
    return Setup(held["Id"], (held["Config"].get("Labels") or {}).get(KIND, ""),
                 {"state": "running"} if state.get("Running") else _ended(socket_path, held),
                 0 if state.get("Running") else _since(state.get("FinishedAt")))


def remove_setup(socket_path: str, container: str) -> None:
    """Remove the ended setup container `container`, by id: never a later session's."""
    _caller(socket_path)("DELETE", f"/containers/{container}?force=1", ok=(204, 404))


def _ended(socket_path: str, held: dict) -> dict:
    """The task state an ended setup container printed last (deploy/setup.py Progress.end), read from its log."""
    status, log = _docker(socket_path, "GET", f"/containers/{held['Id']}/logs?stdout=1", raw=True)
    lines = stdout_lines(log) if status == 200 else []
    found = next((value for value in map(_json, reversed(lines))  # the task's state, never a step's (Progress.end)
                  if isinstance(value, dict) and {"task", "state", "steps"} <= value.keys()), {})
    if found.get("state") in ("done", "refused", "failed"):
        return found
    command = held["Config"].get("Cmd") or []  # start_setup's: the version, where not even the opening line came
    sent = next((_json(value) for flag, value in pairwise(command) if flag == "--release"), None) or {}
    return {"version": sent.get("version"), **found,  # killed partway: its opening line says `running`
            "state": "failed", "code": "SETUP_FAILED",
            "message": f"{SETUP} exited with {held['State'].get('ExitCode')} before it said how it ended"}


def stdout_lines(log: bytes) -> list[str]:
    """The stdout lines of a container log without a TTY: frames of an 8-byte header (stream, size) and a payload."""
    out, at = b"", 0
    while at + 8 <= len(log):
        stream, size = log[at], int.from_bytes(log[at + 4:at + 8], "big")
        if stream == 1:
            out += log[at + 8:at + 8 + size]
        at += 8 + size
    return out.decode(errors="replace").splitlines()


def _json(text: str) -> Any:
    with suppress(ValueError):
        return json.loads(text)
    return None
