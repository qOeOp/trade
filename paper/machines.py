"""Registering the remote machines this computer may run on (docs/plans/remote-machines-20261226.zh.md §1): the Paper
controller of a workstation writes `<root>/<name>/` (shared.exec_ssh.Remote reads it), for the page's user alone.

A machine is proposed first: its host key is read, a new login key is made, and both wait in `<root>/.<name>/`, which
no request uses. The page gives the user one line to run on that host, which admits the login key and prints the
host's own fingerprint; only when what it printed is the key read here does the directory take its name. There is no
first-use trust and no change in place: another address, or a changed host key, is a removal and a new registration
with a new login key, which the host's administrator admits again.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

from paper.comparisons import Failure
from shared import exec_ssh

USER = "trade-exec"
FORCED = "/opt/trade-exec/exec-gateway /var/lib/trade-exec/run/api.sock"  # deploy/remote/install-exec.sh
AUTHORIZED = "/etc/trade-exec/authorized_keys"
HOST_KEY = "/etc/ssh/ssh_host_ed25519_key.pub"
PRINTED = re.compile(r"SHA256:[A-Za-z0-9+/]{43}(?![A-Za-z0-9+/])")
READ = {"seconds": 30, "connect": 8}  # a removal's reads of the machine, which the user waits for


def refused(exc: exec_ssh.RemoteRefusal) -> Failure:
    return Failure(exc.status, exc.code, exc.message)


def _run(command: list[str], home: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=30, check=False,
                              env={**os.environ, **exec_ssh.named(home)})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failure(503, "EXEC_REMOTE_UNAVAILABLE", f"{command[0]} did not finish: {type(exc).__name__}") from exc


def admit_line(public: str) -> str:
    """The one line the user runs on the host: it admits this login key and prints the host's own fingerprint."""
    return (f"""sudo sh -c 'printf "\\n%s\\n" "$0" >> {AUTHORIZED} && ssh-keygen -l -E sha256 -f {HOST_KEY}' """
            f"""'restrict,command="{FORCED}" {public}'""")


def withdraw_line(public: str) -> str:
    """The one line that takes this login key off the host again."""
    return rf"sudo sed -i '\|{public.split()[1]}|d' {AUTHORIZED}"


class Machines:
    def __init__(self, root: Path | None):
        self.root = root  # None: a controller that registers none (a release host's)
        self.lock = threading.Lock()

    def _root(self) -> Path:
        if self.root is None or not self.root.is_dir():
            raise Failure(503, "EXEC_REMOTE_UNCONFIGURED", "This controller registers no remote machine.")
        return self.root

    def _require_new(self, name: str, fingerprint: str) -> None:
        root = self._root()
        if (root / name).exists():
            raise Failure(409, "EXEC_MACHINE_EXISTS", f"{name} is registered already; remove it first to register it again.")
        for other in exec_ssh.names(root):
            try:
                same = exec_ssh.Remote.load(root, other).fingerprint == fingerprint
            except exec_ssh.RemoteRefusal:
                continue
            if same:
                raise Failure(409, "EXEC_MACHINE_DUPLICATE", f"{other} is this same machine: it has the same host key.")

    def propose(self, body: dict) -> dict:
        """Read the host's key and make the login key; what the user runs on the host."""
        name, host, port = body.get("name"), body.get("host"), body.get("port", 22)
        if not isinstance(name, str) or not exec_ssh.NAME.fullmatch(name):
            raise Failure(400, "USAGE_ERROR", "A machine's name is 1 to 32 lower-case letters, digits or hyphens.")
        if not isinstance(host, str) or not exec_ssh.HOST.fullmatch(host) or type(port) is not int or not 1 <= port <= 65535:
            raise Failure(400, "USAGE_ERROR", "Give the machine's host name or IPv4 address, and a port from 1 to 65535.")
        root = self._root()
        with self.lock, tempfile.TemporaryDirectory(dir=root, prefix=".new-") as scratch:  # same file system: rename
            staging = Path(scratch) / "machine"
            staging.mkdir(mode=0o700)
            scanned = _run(["ssh-keyscan", "-T", "10", "-t", "ed25519", "-p", str(port), host], scratch).stdout
            line = "".join(f"{item}\n" for item in scanned.splitlines() if item and not item.startswith("#"))
            try:
                fingerprint = exec_ssh.fingerprint(line)
            except ValueError:
                raise Failure(502, "EXEC_REMOTE_UNAVAILABLE",
                              f"{host}:{port} did not answer with one ed25519 host key.") from None
            self._require_new(name, fingerprint)
            (staging / "known_hosts").write_text(line)
            (staging / "host.json").write_text(json.dumps({"host": host, "port": port, "user": USER}) + "\n")
            made = _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "trade-exec-workstation",
                         "-f", str(staging / "id_ed25519")], scratch)
            if made.returncode:
                raise Failure(500, "PAPER_FAILED", "ssh-keygen made no login key")
            public = (staging / "id_ed25519.pub").read_text().strip()
            waiting = root / f".{name}"
            shutil.rmtree(waiting, ignore_errors=True)
            os.replace(staging, waiting)
        return {"name": name, "host": host, "port": port, "line": admit_line(public)}

    def confirm(self, name: str, body: dict) -> dict:
        """Register the machine proposed as `name` when `printed`, what its host printed, names the key read here."""
        root = self._root()
        printed = body.get("printed")
        given = set(PRINTED.findall(printed)) if isinstance(printed, str) else set()
        if len(given) != 1:
            raise Failure(400, "USAGE_ERROR", "Paste the line the host printed: it holds one SHA256: fingerprint.")
        with self.lock:
            waiting = root / f".{name}"
            if not waiting.is_dir():
                raise Failure(409, "EXEC_REMOTE_UNCONFIGURED", f"{name} was not proposed, or is registered already.")
            try:
                found = exec_ssh.Remote.at(waiting)
            except exec_ssh.RemoteRefusal as exc:
                raise refused(exc) from None
            if given != {found.fingerprint}:
                raise Failure(409, "EXEC_REMOTE_HOST_KEY", f"{found.host}:{found.port} answered with another host key "
                              f"than {given.pop()}, which the host printed: this address is not that machine, or "
                              "something answers in its place. Nothing was registered.")  # the key read is not named: it could be pasted back
            self._require_new(name, found.fingerprint)
            os.replace(waiting, root / name)
        return {"name": name, "host": found.host, "port": found.port, "fingerprint": found.fingerprint}

    def remove(self, name: str, body: dict) -> dict:
        """Forget the machine `name`: nothing on it is stopped, so one that still has runs is kept, and one that cannot
        be read goes only when the user says so (`unread`)."""
        root = self._root()
        with self.lock:
            if not exec_ssh.NAME.fullmatch(name) or not (root / name).is_dir():
                raise Failure(404, "EXEC_REMOTE_UNCONFIGURED", f"No remote machine is registered as {name[:32]!r}.")
            try:
                self._require_idle(name)
            except Failure as found:  # `unread` excuses only not knowing: a machine that says it has runs is kept
                if found.body["code"] != "EXEC_MACHINE_UNREAD" or body.get("unread") is not True:
                    raise
            try:
                public = (root / name / "id_ed25519.pub").read_text().strip()
                line = withdraw_line(public)
            except (OSError, IndexError):  # an incomplete registration names no key to withdraw
                line = None
            gone = Path(tempfile.mkdtemp(dir=root, prefix=".gone-"))
            os.replace(root / name, gone / name)  # at once for its readers; then its files
            shutil.rmtree(gone, ignore_errors=True)
        return {"name": name, "line": line}

    def _require_idle(self, name: str) -> None:
        try:
            remote = exec_ssh.Remote.load(self.root, name)
            status, paper = exec_ssh.send(remote, "GET", "/api/paper/runs", None, **READ)
            live_status, live = exec_ssh.send(remote, "GET", "/api/live", None, **READ)
        except exec_ssh.RemoteRefusal as exc:
            raise Failure(409, "EXEC_MACHINE_UNREAD", f"{exc.message} Whether it still has runs is not known.") from None
        listed, starting, data = paper.get("runs"), paper.get("starting"), live.get("data")
        no_live = live_status == 503 and (live.get("error") or {}).get("code") == "LIVE_NOT_CONFIGURED"
        retained = [] if no_live else data.get("runs") if live_status == 200 and isinstance(data, dict) else None
        if status != 200 or not isinstance(listed, list) or not isinstance(retained, list):
            raise Failure(409, "EXEC_MACHINE_UNREAD", f"{name} did not list its runs. Whether it still has any is not known.")
        held = [f"Paper run {run.get('paper_id')}" for run in listed if run.get("state") != "sealed"]
        held += [f"a start of {one}" for one in starting or []]
        # A run whose hold on the account cannot be read counts as holding it.
        held += [f"Live run {run.get('run_id')}" for run in retained if (run.get("host") or {}).get("account_owned") is not False]
        if held:
            raise Failure(409, "EXEC_MACHINE_BUSY", f"{name} still has {', '.join(held[:3])}"
                          + (f" and {len(held) - 3} more" if len(held) > 3 else "")
                          + ". Stop them first: removing a machine stops nothing on it, and this page can no longer reach them after that.")
