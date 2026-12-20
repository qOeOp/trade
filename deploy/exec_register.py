"""Register the remote execution host on this workstation (deploy/README.md, Remote execution):

    python3 -m deploy.exec_register --data <TRADE_DATA> --host <host> [--port 22]

Writes <TRADE_DATA>/remote/: a new ed25519 key for the host's trade-exec account, the host's key as the user confirmed
it (no first-use trust: the fingerprint is printed and must be compared with the one the host prints), and host.json.
Prints the authorized_keys line to add on the host (deploy/remote/install-exec.sh). The IDE mounts the directory
read-only (ide/research_graph/exec_remote.py). Registering again replaces the host and its key, and only after the user
confirms, file by file inside the same directory (a running IDE reads the new ones); the old key stays in the host's
authorized_keys until the operator removes it there.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

USER = "trade-exec"
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z")  # as ide/research_graph/exec_remote.py reads it
FORCED = "/opt/trade-exec/exec-gateway /var/lib/trade-exec/run/api.sock"


def _fingerprints(known_hosts: Path) -> list[str]:
    done = subprocess.run(["ssh-keygen", "-l", "-E", "sha256", "-f", str(known_hosts)],
                          capture_output=True, text=True, check=True)
    return done.stdout.splitlines()


def register(data: Path, host: str, port: int, ask=input) -> str:
    """The authorized_keys line for the host; raises SystemExit when the user does not confirm the host key."""
    if not HOST.fullmatch(host) or not 1 <= port <= 65535:
        raise SystemExit("exec_register: give a host name or address and a port")
    target = data / "remote"
    scanned = subprocess.run(["ssh-keyscan", "-T", "15", "-t", "ed25519", "-p", str(port), host],
                             capture_output=True, text=True, check=False).stdout
    lines = [line for line in scanned.splitlines() if line and not line.startswith("#")]
    if len(lines) != 1:
        raise SystemExit(f"exec_register: {host}:{port} offered no single ed25519 host key")
    with tempfile.TemporaryDirectory(dir=data, prefix=".remote-") as scratch:  # same file system: os.replace
        staging = Path(scratch) / "remote"
        staging.mkdir(mode=0o700)
        (staging / "known_hosts").write_text(lines[0] + "\n")
        print("The host offered this key:\n  " + "\n  ".join(_fingerprints(staging / "known_hosts")))
        print("On the host, run: ssh-keygen -l -E sha256 -f /etc/ssh/ssh_host_ed25519_key.pub")
        if ask("Type yes if the two fingerprints are the same: ").strip() != "yes":
            raise SystemExit("exec_register: not registered; nothing was changed")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "trade-exec-workstation",
                        "-f", str(staging / "id_ed25519")], check=True)
        (staging / "host.json").write_text(json.dumps({"host": host, "port": port, "user": USER}) + "\n")
        for name in ("known_hosts", "host.json", "id_ed25519.pub"):
            os.chmod(staging / name, 0o644)
        os.chmod(staging / "id_ed25519", 0o600)
        public = (staging / "id_ed25519.pub").read_text().strip()
        # Each file replaced inside the existing directory, never the directory: the IDE's bind mount keeps reading
        # the directory it mounted. The key and host key go before host.json, which IDE reads first.
        target.mkdir(mode=0o700, exist_ok=True)
        for name in ("id_ed25519", "id_ed25519.pub", "known_hosts", "host.json"):
            os.replace(staging / name, target / name)
    return f'restrict,command="{FORCED}" {public}'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m deploy.exec_register", description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", type=Path, required=True, help="the deployment's TRADE_DATA")
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=22)
    args = parser.parse_args(argv)
    line = register(args.data, args.host, args.port)
    print("Add this line to /etc/trade-exec/authorized_keys on the host (as root):\n" + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
