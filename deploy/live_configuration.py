"""Shared, stdlib-only parsing of the Live control snapshots a release writes."""

import json
import os
from pathlib import Path
import re
import stat


# The head of `python -c` code run in a Live control's container: `c`, an HTTP connection to the socket at argv[1].
# Standard library only, so it runs in any version's image (the release host checks the old Web's control, too).
SOCKET_CLIENT = ("import http.client,json,socket,sys;s=socket.socket(socket.AF_UNIX);s.settimeout(900);"
                 "s.connect(sys.argv[1]);c=http.client.HTTPConnection('live-control',timeout=900);c.sock=s;")

# What every release host gives its controls: the custody root and research reader, both fixed under the release
# state, and the market directory the Web reads. A snapshot adds the release's runtime digest and the control's socket.
HOST_FIELDS = frozenset({"root", "research_ledger", "market_root"})
# An execution-only control's start passphrase hash (deploy/remote/exec-passphrase), mounted read-only at
# live.passphrase.FILE's directory.
PASSPHRASE_DIR = Path("/var/lib/trade-exec/passphrase")
PASSPHRASE_MOUNT = "/run/trade/passphrase"
CONTROL = "live-control-v2"
# A release host's control that only executes (TRADE_LIVE_EXECUTION_ONLY, live.configuration.Configuration): the same
# fields, of which it reads neither the research reader nor the market directory.
EXECUTION = "live-execution-v1"
# A workstation's Demo-only control (deploy/live_demo.py): its snapshot is its own directory's, never a release's.
LOCAL = "live-demo-v1"
# A workstation's research-only control (deploy/compose.yaml `live`): it reads remote Live's research for the IDE
# (candidates, evidence and replays at a wallet, the closing history test, Paper reconciliation and a run's material,
# live.dossier), compares the registered remote machines' Live runs (live.remote) and takes no account action. Its snapshot is a compose config; its root is its own data directory.
ADMISSION = "live-admission-v1"
RELEASE_STATE = Path("/var/lib/trade-release")
ROOT = "live-root"  # beside live/, whose revision directories pruning removes
READER = "profiles/research.json"  # the reader profile every release tick writes (deploy/release_host.py)
RUNTIME = re.compile(r"ghcr\.io/qoeop/trade-runtime@sha256:[0-9a-f]{64}\Z")


def _pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate Live configuration field")
        value[key] = item
    return value


def read_object(path: Path) -> dict:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "r") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise RuntimeError("Live deployment configuration is not a regular file")
        value = json.load(stream, object_pairs_hook=_pairs)
    if not isinstance(value, dict):
        raise RuntimeError("Live deployment configuration is not an object")
    return value


def absolute(value) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute() or "," in value:
        raise RuntimeError("Live deployment inputs need explicit absolute bind paths")
    return Path(value)


def _matches(value: dict, kind: str, socket: Path, root: Path, reader: Path) -> bool:
    return (set(value) == HOST_FIELDS | {"format", "runtime", "socket"}
            and value["format"] == kind and isinstance(value["runtime"], str)
            and bool(RUNTIME.fullmatch(value["runtime"])) and value["socket"] == str(socket)
            and value["root"] == str(root) and value["research_ledger"] == str(reader))


def snapshot(path: Path, socket: Path) -> dict:
    """The snapshot at `<state>/live/<revision>/configuration.json` of a full or an execution-only control; its root
    and reader are that state's own."""
    value = read_object(path)
    state = path.parents[2]
    if not any(_matches(value, kind, socket, state / ROOT, state / READER) for kind in (CONTROL, EXECUTION)):
        raise RuntimeError("Live configuration cache does not match its release")
    absolute(value["market_root"])
    return value


def local_snapshot(path: Path) -> dict:
    """The snapshot at `<directory>/configuration.json` of a workstation's Demo-only control; its root, socket and
    reader are that directory's own, and no release state holds it."""
    value = read_object(path)
    directory = path.parent
    if (not _matches(value, LOCAL, directory / "socket/control.sock", directory / "root", directory / READER)
            or directory == RELEASE_STATE or RELEASE_STATE in directory.parents):
        raise RuntimeError("Live Demo configuration does not match its directory")
    absolute(value["market_root"])
    return value


def admission_snapshot(path: Path) -> dict:
    """The snapshot at `<directory>/configuration.json` of a workstation's research-only control: its reader is that
    directory's own; its root, socket and registered remote machines are absolute paths of its own, never a release state's."""
    value = read_object(path)
    if (set(value) != HOST_FIELDS | {"format", "runtime", "socket", "machines"} or value["format"] != ADMISSION
            or not isinstance(value["runtime"], str) or not RUNTIME.fullmatch(value["runtime"])
            or value["research_ledger"] != str(path.parent / READER)):
        raise RuntimeError("Live research configuration does not match its directory")
    for name in ("root", "socket", "market_root", "machines"):
        found = absolute(value[name])
        if found == RELEASE_STATE or RELEASE_STATE in found.parents:
            raise RuntimeError("Live research configuration names a release state")
    return value
