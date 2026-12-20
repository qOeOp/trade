"""The entry container's Docker API calls over the Docker connection it is given: the setup container (deploy/setup.py)
started, found and read, and what the running services' containers say (the data directory, its owner, the IDE's port,
the user's confirmation of a later line)."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
import http.client
import io
import json
import os
from pathlib import Path
import re
import socket
import tarfile
from typing import Any
import urllib.parse

from entry.releases import Release, _left

SOCKET = "/var/run/docker.sock"
SERVICES_CONTAINER = "trade-ide-mcp-1"  # mcp's container: its labels name the data directory, its user the owner
LEDGER_CONTAINER = "trade-ide-ledger-1"  # mounts the service directory, where the IDE's page writes CONFIRMED
CONFIRMED = "dolt/cutover-confirmed.json"  # under the data directory: the user's move to a later line (deploy/setup.py)
IDE_CONTAINER, IDE_PORT = "trade-ide-ide-1", "8765"  # the IDE's container and the port it publishes unless set
PULL_SECONDS = 300  # a pull may report nothing this long while it extracts a layer
SETUP = "trade-setup"  # the setup container's fixed name (§4.2): while it runs, the services are being moved
JOIN_SECONDS = 30  # a Docker API step, at most; less when the call has less time left (_left)
KIND, PREPARE = "trade.setup", "prepare"  # the setup container's label: `prepare`'s stays for it to read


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



def setup_running(socket_path: str) -> bool:
    """Whether the setup container runs now (§4.2), moving the services; False when Docker cannot say."""
    try:
        status, body = _docker(socket_path, "GET", f"/containers/{SETUP}/json")
        return status == 200 and bool(json.loads(body).get("State", {}).get("Running"))
    except (OSError, http.client.HTTPException, ValueError):
        return False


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


def start_setup(socket_path: str, release: Release, task: str, home: tuple[Path, str] | None = None,
                kept: bool = False) -> None:
    """Start `release`'s service image as the setup container (§4.2, deploy/setup.py), as .github/scripts/
    fresh-setup.sh does: in the background under its fixed name, as the data directory's owner, with the Docker
    connection's group, the data directory at its own path, the release passed as a file. `home`, the data directory
    and its owner (uid:gid), else both read from the running services: the env file compose names, mcp's user. `kept`:
    the container stays once it ends, for `prepare` to read (finished_setup). A name already taken by a running
    setup (another session's start) is that session's; one that never started or ended is removed. RuntimeError
    when Docker refuses a step."""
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
    command = ["-m", "deploy.setup", "prepare", "--data", str(data), "--task", task, "--release", "/tmp/release.json"]
    definition = {"Image": image, "User": user, "Entrypoint": ["python"], "Cmd": command, "Env": ["HOME=/tmp"],
                  "Labels": {KIND: PREPARE if kept else "upgrade"},
                  "HostConfig": {"AutoRemove": not kept, "GroupAdd": [str(os.stat(socket_path).st_gid)],
                                 "Binds": [f"{host}:/var/run/docker.sock"],
                                 # a mount, not a bind: a data directory that does not exist is refused, not made by
                                 # dockerd as root
                                 "Mounts": [{"Type": "bind", "Source": str(data), "Target": str(data)}]}}
    created = call("POST", f"/containers/create?name={SETUP}", definition, ok=(201, 409))
    if '"Id"' not in created:  # 409: the name is taken, the lock between sessions, unless what holds it never started
        held = json.loads(call("GET", f"/containers/{SETUP}/json", ok=(200, 404)) or "{}")
        ended = held.get("State", {}).get("Status")
        if ended not in ("created", "exited", "dead") or (  # running: that session's
                ended != "created" and (held.get("Config", {}).get("Labels") or {}).get(KIND) == PREPARE):
            return  # `prepare`'s outcome, unread: it stays until `prepare` reads it (finished_setup)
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


def finished_setup(socket_path: str) -> dict | None:
    """The setup container `prepare` started (start_setup `kept`): {"state": "running"} while it runs; once it ended,
    the task state it printed last (deploy/setup.py Progress.end), read from its log, and the container removed; None
    when there is none of `prepare`'s."""
    call = _caller(socket_path)
    held = json.loads(call("GET", f"/containers/{SETUP}/json", ok=(200, 404)) or "{}")
    if (held.get("Config", {}).get("Labels") or {}).get(KIND) != PREPARE:
        return None
    if held["State"].get("Running"):
        return {"state": "running"}
    status, log = _docker(socket_path, "GET", f"/containers/{held['Id']}/logs?stdout=1", raw=True)
    lines = stdout_lines(log) if status == 200 else []
    found = next((value for value in map(_json, reversed(lines))  # the task's state, never a step's (Progress.end)
                  if isinstance(value, dict) and {"task", "state", "steps"} <= value.keys()), None)
    call("DELETE", f"/containers/{held['Id']}?force=1", ok=(204, 404))
    return found or {"state": "failed", "code": "SETUP_FAILED",
                     "message": f"{SETUP} exited with {held['State'].get('ExitCode')} and printed no task state"}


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
