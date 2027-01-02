"""One request to a remote machine over SSH (docs/plans/remote-execution-ssh-20261220.zh.md §3): `ssh`
to the machine's `trade-exec` account, whose forced command (deploy/remote/exec-gateway) hands the request to the
execution interface there, and its one-line answer. The IDE's /api/exec/remote/* (ide/research_graph/exec_remote.py)
and the local Paper controller (paper.remote, paper.machines) send through it.

Each machine is registered in a directory of its own, named for it, under one root (paper.machines writes it, with the
user on the page): `host.json` ({"host", "port", "user"}), `known_hosts` (the host's key, confirmed by the user: no
first-use trust) and `id_ed25519` (the key the host's authorized_keys restricts to the forced command). No request is
retried; a refusal names the machine, and no SSH error text, key path or address reaches it. Standard library only.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import tempfile

MAX_ANSWER = 4 * 1024 * 1024  # the execution interface's answer (ide/research_graph/live_proxy.py; paper.remote.CHUNK)
# A Live preparation's body with the run's material (live.dossier): its source of up to 8 MiB
# (ledger.strategies.MAX_SOURCE_BYTES), and the rest.
MATERIAL_BODY = 16 * 1024 * 1024
MAX_RESPONSE = MAX_ANSWER + 1024  # and its frame
SECONDS = 960  # the gateway waits up to 900 seconds for a Live preparation
CONNECT_SECONDS = 15
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?\Z")  # a machine's name, its directory's
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}\Z")
# What `ssh` prints when the host's key is not the registered one (StrictHostKeyChecking=yes).
HOST_KEY_FAILED = b"Host key verification failed"
# What `ssh` prints when it never reached the forced command: nothing of the request was sent.
NOT_SENT = (b"Permission denied", b"Connection refused", b"Could not resolve hostname", b"No route to host",
            b"Connection timed out", b"Network is unreachable", b"No user exists for uid")


class RemoteRefusal(Exception):
    """Why a request for a remote machine was not sent or gave no answer, as HTTP."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def _registered(root: Path | None) -> dict[str, Path]:
    """The directory of each machine registered under `root`, whole or not, by name."""
    try:
        return {} if root is None else {path.name: path for path in sorted(root.iterdir())
                                        if NAME.fullmatch(path.name) and path.is_dir()}
    except OSError:
        return {}


def names(root: Path | None) -> list[str]:
    """The machines registered under `root`, whole or not, by name."""
    return list(_registered(root))


def fingerprint(known_hosts: str) -> str:
    """The SHA-256 fingerprint of the one ed25519 key of a known_hosts line, as `ssh-keygen -l` prints it; ValueError
    without one."""
    lines = [line.split() for line in known_hosts.splitlines() if line and not line.startswith("#")]
    if len(lines) != 1 or len(lines[0]) < 3 or lines[0][1] != "ssh-ed25519":
        raise ValueError("not one ed25519 host key")
    try:
        key = base64.b64decode(lines[0][2], validate=True)
    except binascii.Error:
        raise ValueError("not one ed25519 host key") from None
    return "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")


def host_key(fingerprint: str) -> str:
    """A machine's part of a lock, container or working-copy name, from its host key (`fingerprint`)."""
    return hashlib.sha256(fingerprint.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class Remote:
    name: str
    host: str
    port: int
    user: str
    known_hosts: Path
    key: Path
    fingerprint: str  # its host key's: what tells one machine from another, whatever its name or address

    @classmethod
    def load(cls, root: Path | None, name: str) -> Remote:
        """The machine registered as `name` under `root`; None where the service was given no root."""
        if (directory := _registered(root).get(name)) is None:
            raise RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", f"No remote machine is registered as {name[:32]!r}.")
        return cls.at(directory)

    @classmethod
    def at(cls, directory: Path) -> Remote:
        """The machine registered in `directory`, named for it."""
        def unusable(why: str) -> RemoteRefusal:
            return RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", f"The registration of {directory.name} is {why}.")
        known, key = directory / "known_hosts", directory / "id_ed25519"
        try:
            value = json.loads((directory / "host.json").read_text())
            printed = fingerprint(known.read_text())
        except OSError:
            raise unusable("incomplete") from None
        except ValueError:
            raise unusable("malformed") from None
        if (not isinstance(value, dict) or set(value) != {"host", "port", "user"}
                or not isinstance(value["host"], str) or not HOST.fullmatch(value["host"])
                or type(value["port"]) is not int or not 1 <= value["port"] <= 65535
                or not isinstance(value["user"], str) or not USER.fullmatch(value["user"])):
            raise unusable("malformed")
        if not key.is_file():
            raise unusable("incomplete")
        return cls(directory.name, value["host"], value["port"], value["user"], known, key, printed)

    def command(self, connect: int = CONNECT_SECONDS) -> list[str]:
        """`ssh` with no configuration but these options: only this key, only this host key, no agent, no
        forwarding, no terminal. The remote command is a name no shell knows: a host whose account lacks the forced
        command runs nothing of this request."""
        options = {"BatchMode": "yes", "IdentitiesOnly": "yes", "IdentityAgent": "none",
                   "IdentityFile": str(self.key), "StrictHostKeyChecking": "yes",
                   "UserKnownHostsFile": str(self.known_hosts), "GlobalKnownHostsFile": "/dev/null",
                   "UpdateHostKeys": "no", "CheckHostIP": "no", "ForwardAgent": "no", "ForwardX11": "no",
                   "ClearAllForwardings": "yes", "PermitLocalCommand": "no", "ControlMaster": "no", "ControlPath": "none", "ConnectTimeout": str(connect),
                   "ServerAliveInterval": "30", "ServerAliveCountMax": "4", "LogLevel": "ERROR"}
        return ["ssh", "-F", "/dev/null", "-T",
                *(item for name, value in options.items() for item in ("-o", f"{name}={value}")),
                "-p", str(self.port), "-l", self.user, "--", self.host, "trade-exec-request"]


def named(directory: str) -> dict[str, str]:
    """`ssh` exits unless its uid has a passwd entry; a service container runs as TRADE_UID, which has none, so
    nss_wrapper (the image's libnss-wrapper) names it for this ssh alone, with `directory` as its home."""
    try:
        pwd.getpwuid(os.getuid())
        return {}
    except KeyError:
        pass
    passwd, group = Path(directory) / "passwd", Path(directory) / "group"
    passwd.write_text(f"trade:x:{os.getuid()}:{os.getgid()}:trade:{directory}:/usr/sbin/nologin\n")
    group.write_text(f"trade:x:{os.getgid()}:\n")
    return {"LD_PRELOAD": "libnss_wrapper.so", "NSS_WRAPPER_PASSWD": str(passwd), "NSS_WRAPPER_GROUP": str(group),
            "HOME": directory}


def send(remote: Remote, method: str, path: str, body: dict | None, run=None, *, seconds: float = SECONDS,
         connect: int = CONNECT_SECONDS) -> tuple[int, dict]:
    """The machine's answer to one request: its HTTP status and JSON object. RemoteRefusal when none arrived whole;
    after the connection was made the request may have been accepted, so the page checks its request ID. A read that
    others wait beside gives the connection and the answer less time (`connect`, `seconds`)."""
    frame = json.dumps({"method": method, "path": path, "body": body}, separators=(",", ":")).encode() + b"\n"
    try:
        with tempfile.TemporaryDirectory(prefix="trade-exec-ssh-") as home:
            done = (run or subprocess.run)(remote.command(connect), input=frame, capture_output=True, timeout=seconds,
                                           check=False, env={**os.environ, **named(home)})
    except subprocess.TimeoutExpired:
        raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", f"{remote.name} did not answer in time. "
                                                         "Check the original request.") from None
    except OSError:
        raise RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "This computer's services cannot run ssh.") from None
    if done.returncode == 255 and HOST_KEY_FAILED in done.stderr:
        raise RemoteRefusal(502, "EXEC_REMOTE_HOST_KEY", f"The host key of {remote.name} is not the registered "
                                                         "one; nothing was sent.")
    if done.returncode == 255 and not done.stdout and any(text in done.stderr for text in NOT_SENT):
        raise RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", f"{remote.name} cannot be reached; nothing was sent.")
    lines = done.stdout.split(b"\n")
    try:
        if done.returncode != 0 or len(done.stdout) > MAX_RESPONSE or len(lines) != 2 or lines[1]:
            raise ValueError
        value = json.loads(lines[0])
        if (not isinstance(value, dict) or set(value) != {"status", "body"} or type(value["status"]) is not int
                or not 100 <= value["status"] <= 599 or not isinstance(value["body"], dict)):
            raise ValueError
    except ValueError:
        raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", f"{remote.name} did not return a confirmed response. "
                                                         "Check the original request.") from None
    return value["status"], value["body"]
