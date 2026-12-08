"""Read-only evidence of Live containers outside the installed execution scope.

Discovery neither creates ownership nor adopts resources. Inaccessible foreign
history stays unavailable.
"""

from pathlib import Path
import re

from engine.live_errors import LiveRefusal
from live import host as host_runtime
from live import release, runs, state


def _unavailable():
    return state.fail("LIVE_ACCOUNT_OWNED", "another retained Live execution cannot be proved resolved")


def _identity(found: dict) -> tuple[Path, str, str]:
    labels = (found.get("Config") or {}).get("Labels") or {}
    run_id, role = labels.get(f"{host_runtime.LABEL}.run"), labels.get(f"{host_runtime.LABEL}.role")
    if not isinstance(run_id, str) or not state.RUN_ID.fullmatch(run_id) or role not in {"runner", "egress"}:
        raise _unavailable()
    reports = [m for m in found.get("Mounts", []) if m.get("Type") == "bind" and m.get("Destination") == "/reports"]
    if len(reports) != 1 or not isinstance(reports[0].get("Source"), str):
        raise _unavailable()
    report = Path(reports[0]["Source"])
    suffix = Path("runs") / run_id / ("out" if role == "runner" else "egress")
    if not report.is_absolute() or tuple(report.parts[-3:]) != suffix.parts:
        raise _unavailable()
    return report.parents[2], run_id, role


def _exited(found: dict) -> bool:
    return (found.get("State") or {}).get("Running") is False and (found.get("State") or {}).get("Status") == "exited"


def _verified(root: Path, run_id: str, role: str, found: dict) -> None:
    if runs.earlier(state.directory(root, run_id)):
        if not _exited(found):  # an earlier version's run is never read, and one still running is never idle
            raise _unavailable()
        return
    directory, manifest = runs.read_manifest(root, run_id)
    name = found.get("Name", "").removeprefix("/")
    if role == "runner":
        launch = next((row for row in runs.host_events(directory)
                       if row.get("event") == "launch_requested" and row.get("container") == name), None)
        actual = runs.inspect_runner(root, run_id, directory, manifest, launch) if launch else None
    else:
        # An unrecorded egress cut short before it joined the bridge is finished by the next launch
        # (host.retained_egress); it is this run's when all else of it is verified.
        networks = (found.get("NetworkSettings") or {}).get("Networks") or {}
        recorded = any(row["event"] == "egress_created" for row in state.since_removal(directory))
        actual = host_runtime.container_identity(root, run_id, directory, manifest, name, "egress",
                                                 bridged=recorded or "bridge" in networks)
    if actual is None or actual.get("Id") != found.get("Id"):
        raise _unavailable()


def require_clear(root: Path) -> None:
    """Caller holds canonical account.lock; never wait on a foreign account lock."""
    try:
        ids = host_runtime.checked("ps", "-aq", "--no-trunc", "--filter",
                                   f"label={host_runtime.LABEL}.run").splitlines()
        if len(ids) != len(set(ids)) or any(not re.fullmatch(r"[0-9a-f]{64}", item) for item in ids):
            raise _unavailable()
        for identity in ids:
            found = host_runtime.inspect("container", identity)
            if found is None or found.get("Id") != identity:
                raise _unavailable()
            owner, run_id, role = _identity(found)
            if owner == root:
                _verified(root, run_id, role, found)
                continue
            # A shared, nonblocking read keeps the original root's state consistent,
            # without an inverted wait between independently held account locks.
            with state.existing(owner, blocking=False):
                _verified(owner, run_id, role, found)
                if release.idle_locked(owner) != "idle" or not _exited(found):
                    raise _unavailable()
    except (LiveRefusal, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise _unavailable() from None
