"""One request to the remote execution host over SSH (docs/plans/remote-execution-ssh-20261220.zh.md §3): `ssh`
to the host's `trade-exec` account, whose forced command (deploy/remote/exec-gateway) hands the request to the
execution interface there, and its one-line answer. The IDE's /api/exec/remote/* (ide/research_graph/exec_remote.py)
and the local Paper controller's comparison of a remote run (paper.remote) send through it.

The remote is registered in one read-only directory (deploy/exec_register.py): `host.json` ({"host", "port",
"user"}), `known_hosts` (the host's key, confirmed by the user: no first-use trust) and `id_ed25519` (the key the
host's authorized_keys restricts to the forced command). No request is retried, and no SSH error text, key path or
host reaches an answer. Standard library only.
"""

from __future__ import annotations

from dataclasses import dataclass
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
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z")  # deploy/exec_register.py checks it too
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}\Z")
# What `ssh` prints when the host's key is not the registered one (StrictHostKeyChecking=yes).
HOST_KEY_FAILED = b"Host key verification failed"
# What `ssh` prints when it never reached the forced command: nothing of the request was sent.
NOT_SENT = (b"Permission denied", b"Connection refused", b"Could not resolve hostname", b"No route to host",
            b"Connection timed out", b"Network is unreachable", b"No user exists for uid")


class RemoteRefusal(Exception):
    """Why a request for the remote host was not sent or gave no answer, as HTTP."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class Remote:
    host: str
    port: int
    user: str
    known_hosts: Path
    key: Path

    @classmethod
    def load(cls, directory: Path | None) -> Remote:
        """The host registered in `directory`; None where the service was given no directory."""
        try:
            if directory is None:
                raise ValueError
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


def _named(directory: str) -> dict[str, str]:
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


def send(remote: Remote, method: str, path: str, body: dict | None, run=None) -> tuple[int, dict]:
    """The remote's answer to one request: its HTTP status and JSON object. RemoteRefusal when none arrived whole;
    after the connection was made the request may have been accepted, so the page checks its request ID."""
    frame = json.dumps({"method": method, "path": path, "body": body}, separators=(",", ":")).encode() + b"\n"
    try:
        with tempfile.TemporaryDirectory(prefix="trade-exec-ssh-") as home:
            done = (run or subprocess.run)(remote.command(), input=frame, capture_output=True, timeout=SECONDS,
                                           check=False, env={**os.environ, **_named(home)})
    except subprocess.TimeoutExpired:
        raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", "The remote host did not answer in time. "
                                                         "Check the original request.") from None
    except OSError:
        raise RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "This IDE cannot run ssh.") from None
    if done.returncode == 255 and HOST_KEY_FAILED in done.stderr:
        raise RemoteRefusal(502, "EXEC_REMOTE_HOST_KEY", "The remote host's key is not the registered one; "
                                                         "nothing was sent.")
    if done.returncode == 255 and not done.stdout and any(text in done.stderr for text in NOT_SENT):
        raise RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "The remote host cannot be reached; nothing was sent.")
    lines = done.stdout.split(b"\n")
    try:
        if done.returncode != 0 or len(done.stdout) > MAX_RESPONSE or len(lines) != 2 or lines[1]:
            raise ValueError
        value = json.loads(lines[0])
        if (not isinstance(value, dict) or set(value) != {"status", "body"} or type(value["status"]) is not int
                or not 100 <= value["status"] <= 599 or not isinstance(value["body"], dict)):
            raise ValueError
    except ValueError:
        raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", "The remote host did not return a confirmed response. "
                                                         "Check the original request.") from None
    return value["status"], value["body"]
