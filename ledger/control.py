"""`ledger init`, `ledger service start | stop | status` and `ledger temp`: a ledger on a service this host starts and
stops (the compose service is ledger.service).

`init` makes the database (db.init) and reads it back with its reader account. `temp` makes one under a new
directory of the temporary root with its own profile file; until that file names the service, only `temp` can stop
it, so a failure or SIGTERM midway stops the service, shows the end of its log on stderr and removes the directory.
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import shutil
import signal
import sys
import tempfile
import threading

from ledger import db, publish, server
from shared import paths, profiles
from shared.errors import Refusal
from shared.refusals import refuse


def init(name: str, kind: profiles.Kind, service_root: Path, backup_root: Path | None = None,
         holds: str = "research") -> dict:
    """A new research ledger or Paper database profile (database = the profile name with - as _), its accounts and
    branch grant, read back with the reader account; administration happens only here."""
    database = name.replace("-", "_") if isinstance(name, str) else name
    created = db.init(name, database, Path(service_root), kind, backup_root, holds=holds)
    profile = created["profile"]
    with db.read_as_of(profile) as conn:  # refuses SCHEMA_MISMATCH on any other schema version
        head = conn.rows("SELECT seq, op_id FROM ledger_head WHERE singleton = 1")
        commit = conn.resolved_commit
    if [tuple(row) for row in head] != [(0, "schema")]:
        raise refuse("LEDGER_CORRUPT", f"ledger {name} does not read back as initialized", missing=(name,))
    accounts = (server.service_config(profile.service_root) or {}).get("databases", {}).get(profile.database, {})
    return {"profile": str(profiles.home() / f"{name}.json"), "name": name, "database": profile.database,
            "kind": profile.kind, "holds": profile.holds, "service_root": str(profile.service_root),
            "accounts": {role: accounts.get(role, {}).get("user") for role in db.ROLES},
            "branch_grant": created["branch_grant"], "schema_version": created["schema_version"],
            "ledger_commit": commit}


def start(profile: db.LedgerProfile) -> dict:
    """Start the profile's service and read its research branch head; one that started unreadable is stopped again
    unless compose runs it."""
    config = server.service_config(profile.service_root)
    if config is None or profile.database not in config.get("databases", {}):
        raise refuse("LEDGER_NOT_INITIALIZED", f"{profile.service_root} holds no initialized ledger {profile.database}",
                     missing=(profile.database,))
    started = server.start_service(profile.service_root)
    try:
        with db.read_as_of(profile) as conn:
            commit = conn.resolved_commit
    except Refusal as exc:
        if not server.managed(config):
            server.stop_service(profile.service_root)
        raise refuse("SERVICE_START_FAILED", f"the service started but the ledger is not readable ({exc.code})",
                     missing=(profile.database,)) from exc
    return {"action": "start", "running": True, "pid": started.get("pid"), "address": server.address(config),
            "branch": db.BRANCH, "ledger_commit": commit}


def stop(profile: db.LedgerProfile) -> dict:
    """Stop the profile's service (every database on that service root)."""
    if server.service_config(profile.service_root) is None:
        return {"action": "stop", "running": False}
    return {"action": "stop", "running": server.stop_service(profile.service_root)["running"]}


def status(profile: db.LedgerProfile) -> dict:
    """Whether the ledger is readable, its research branch head and where it is published; not running when it is
    not readable."""
    config = server.service_config(profile.service_root)
    address = server.address(config) if config is not None else None
    try:
        with db.connect(profile, "reader") as conn:
            commit = db.head_commit(conn)
            published = publish.state(conn)
    except Refusal:
        return {"action": "status", "running": False, "address": address}
    return {"action": "status", "running": True, "pid": server.server_pid(profile.service_root),
            "address": address, "branch": db.BRANCH, "ledger_commit": commit, **published}


LOG_TAIL = 40  # lines of a failed temporary service's log kept on stderr


def _terminated(received, frame) -> None:
    """SIGTERM out through `temp`'s cleanup, as SIGINT goes; a second one must not interrupt that cleanup."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise SystemExit(128 + received)


# A temporary ledger's service runs beside its writers, in the MCP service inside that container's memory limit. Go
# lets a heap double before it collects; with this limit (GOMEMLIMIT) it collects sooner once the service holds this
# much, and nothing is refused past it. One 64 MiB evidence content: 0.37 GiB instead of 0.90 and 1.48 after three;
# four at once 0.86 instead of 2.26 (#6216).
SERVICE_MEMORY = "256MiB"


def temp(root: str | None) -> dict:
    """An isolated temporary ledger under the temporary root, with its own profile file, database name, port and
    service; later commands name it with --ledger <profile>."""
    token = secrets.token_hex(4)
    given = Path(root) if root else Path(tempfile.gettempdir()) / f"ledger-{token}"
    root_path = paths.temporary_path(given, require_new=True)
    name = f"temp-{token}"
    root_path.mkdir(mode=0o700, parents=True)
    # The profile file is written into the new root; the service starts with this process's environment.
    previous = {name: os.environ.get(name) for name in ("TRADE_LEDGER_HOME", "GOMEMLIMIT")}
    os.environ.update(TRADE_LEDGER_HOME=str(root_path), GOMEMLIMIT=previous["GOMEMLIMIT"] or SERVICE_MEMORY)
    # Until the profile file names the service, only this command can stop it (#4209); a handler can be set
    # only on the main thread.
    main = threading.current_thread() is threading.main_thread()
    handler = signal.signal(signal.SIGTERM, _terminated) if main else None
    try:
        created = init(name, "temporary", root_path / "s")
    except BaseException:
        if (root_path / "s" / "service.json").exists():
            server.stop_service(root_path / "s")
        log = root_path / "s" / "server.log"
        if log.is_file():  # the log a failed start pointed to goes with the root: its end goes to stderr first
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_TAIL:]
            print(f"ledger temp: the end of {log}, removed with its temporary root:", *tail, sep="\n",
                  file=sys.stderr)
        shutil.rmtree(root_path, ignore_errors=True)
        raise
    finally:
        if main:
            signal.signal(signal.SIGTERM, signal.SIG_DFL if handler is None else handler)
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    config = server.service_config(root_path / "s")
    return {"profile": created["profile"], "root": str(root_path),
            "address": server.address(config) if config is not None else None,
            "accounts": created["accounts"], "ledger_commit": created["ledger_commit"]}
