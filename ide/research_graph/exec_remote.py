"""The workstation's way to the remote execution host: /api/exec/remote/live/* and /api/exec/remote/paper/* go, one
request per SSH connection, to the host's `trade-exec` account, whose forced command (deploy/remote/exec-gateway)
hands it to the execution interface there (docs/plans/remote-execution-ssh-20261220.zh.md §3).

The remote is registered in one read-only directory: `host.json` ({"host", "port", "user"}), `known_hosts` (the host's
key, confirmed by the user when registering: no first-use trust) and `id_ed25519` (the key the host's authorized_keys
restricts to the forced command). The page's checks are the local Paper and Live actions' (Host, cross-site, and for a
POST same-origin and the page token). No request is retried, and no SSH error text, key path or host reaches the page.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import secrets
import subprocess
from typing import Any
from urllib.parse import urlsplit

from shared.http import body_length

PREFIX = "/api/exec/remote"
MAX_BODY = 64 * 1024  # live_proxy.MAX_BODY, and the gateway's own limit
MAX_RESPONSE = 4 * 1024 * 1024 + 1024  # the gateway's answer: live_proxy.MAX_RESPONSE plus its frame
SECONDS = 960  # the gateway waits up to 900 seconds for a Live preparation
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}\Z")
# What `ssh` prints when the host's key is not the registered one (StrictHostKeyChecking=yes).
HOST_KEY_FAILED = b"Host key verification failed"


def matches(path: str) -> bool:
    route = urlsplit(path).path
    return route == PREFIX + "/live" or route.startswith((PREFIX + "/live/", PREFIX + "/paper/"))


class RemoteRefusal(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message

    def body(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message}}


@dataclass(frozen=True)
class Remote:
    host: str
    port: int
    user: str
    known_hosts: Path
    key: Path

    @classmethod
    def load(cls, directory: Path) -> Remote:
        try:
            value = json.loads((directory / "host.json").read_text())
        except (OSError, ValueError):
            raise RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", "No remote execution host is registered.") from None
        if (not isinstance(value, dict) or set(value) != {"host", "port", "user"}
                or not isinstance(value["host"], str) or not HOST.fullmatch(value["host"])
                or type(value["port"]) is not int or not 1 <= value["port"] <= 65535
                or not isinstance(value["user"], str) or not USER.fullmatch(value["user"])):
            raise RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", "The remote host registration is malformed.")
        known, key = directory / "known_hosts", directory / "id_ed25519"
        if not known.is_file() or not key.is_file():
            raise RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", "The remote host registration is incomplete.")
        return cls(value["host"], value["port"], value["user"], known, key)

    def command(self) -> list[str]:
        """`ssh` with no configuration but these options: only this key, only this host key, no agent, no
        forwarding, no terminal. The remote command is a name no shell knows: a host whose account lacks the forced
        command runs nothing of this request."""
        options = {"BatchMode": "yes", "IdentitiesOnly": "yes", "IdentityAgent": "none",
                   "IdentityFile": str(self.key), "StrictHostKeyChecking": "yes",
                   "UserKnownHostsFile": str(self.known_hosts), "GlobalKnownHostsFile": "/dev/null",
                   "UpdateHostKeys": "no", "CheckHostIP": "no", "ForwardAgent": "no", "ForwardX11": "no",
                   "ClearAllForwardings": "yes", "PermitLocalCommand": "no", "ControlMaster": "no", "ControlPath": "none", "ConnectTimeout": "15",
                   "ServerAliveInterval": "30", "ServerAliveCountMax": "4", "LogLevel": "ERROR"}
        return ["ssh", "-F", "/dev/null", "-T",
                *(item for name, value in options.items() for item in ("-o", f"{name}={value}")),
                "-p", str(self.port), "-l", self.user, "--", self.host, "trade-exec-request"]


def send(remote: Remote, method: str, path: str, body: dict | None, run=None) -> tuple[int, dict]:
    """The remote's answer to one request: its HTTP status and JSON object. RemoteRefusal when none arrived whole;
    after the connection was made the request may have been accepted, so the page checks its request ID."""
    frame = json.dumps({"method": method, "path": path, "body": body}, separators=(",", ":")).encode() + b"\n"
    try:
        done = (run or subprocess.run)(remote.command(), input=frame, capture_output=True, timeout=SECONDS, check=False)
    except subprocess.TimeoutExpired:
        raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", "The remote host did not answer in time. "
                                                         "Check the original request.") from None
    except OSError:
        raise RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "This IDE cannot run ssh.") from None
    if done.returncode == 255 and HOST_KEY_FAILED in done.stderr:
        raise RemoteRefusal(502, "EXEC_REMOTE_HOST_KEY", "The remote host's key is not the registered one; "
                                                         "nothing was sent.")
    lines = done.stdout.split(b"\n")
    try:
        if done.returncode != 0 or len(done.stdout) > MAX_RESPONSE or len(lines) != 2 or lines[1]:
            raise ValueError
        value = json.loads(lines[0])
        if (not isinstance(value, dict) or set(value) != {"status", "body"} or type(value["status"]) is not int
                or not 100 <= value["status"] <= 599 or not isinstance(value["body"], dict)
                or type(value["body"].get("ok")) is not bool):
            raise ValueError
    except ValueError:
        raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", "The remote host did not return a confirmed response. "
                                                         "Check the original request.") from None
    return value["status"], value["body"]


def forward(handler: Any, directory: Path | None, token: str, token_header: str) -> None:
    """The page's request under PREFIX, sent to the remote as the same request under /api."""
    def refuse(failure: RemoteRefusal, *, renew: bool = False) -> None:
        handler.refuse(failure.status, failure.body(), renew)

    if handler.command not in {"GET", "POST"}:
        refuse(RemoteRefusal(405, "EXEC_METHOD", "Only GET and POST are sent to the remote host."))
        return
    if handler.command == "POST" and (
            handler.headers.get("Sec-Fetch-Site") != "same-origin"
            or not secrets.compare_digest(handler.headers.get(token_header, "").encode(), token.encode())):
        refuse(RemoteRefusal(403, "FORBIDDEN", "Remote actions must come from this page."),
               renew=handler.headers.get("Sec-Fetch-Site") == "same-origin")
        return
    try:
        length = body_length(handler)
    except ValueError:
        refuse(RemoteRefusal(400, "EXEC_REQUEST", "One explicit, valid content length is required."))
        return
    if length > MAX_BODY:
        refuse(RemoteRefusal(413, "EXEC_REQUEST", "The request is too large."))
        return
    if handler.command == "POST" and not (handler.headers.get("Content-Length") or "").strip():
        refuse(RemoteRefusal(411, "EXEC_REQUEST", "An action requires a content length."))
        return
    data = handler.rfile.read(length) if length else b""
    body = None
    if handler.command == "POST":
        try:
            body = json.loads(data)
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            refuse(RemoteRefusal(400, "EXEC_REQUEST", "An action's body is one JSON object."))
            return
    elif data:
        refuse(RemoteRefusal(400, "EXEC_REQUEST", "A read has no body."))
        return
    try:
        if directory is None:
            raise RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", "No remote execution host is registered.")
        status, value = send(Remote.load(directory), handler.command, "/api" + handler.path[len(PREFIX):], body)
    except RemoteRefusal as failure:
        refuse(failure)
        return
    handler.json(status, value)
