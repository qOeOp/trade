"""Docker transport and full resource identity for Live's existing host lifecycle.

This module has no account-custody, credential-version or request policy. Callers
retain the lock, decide lifecycle actions and write the original receipts.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time

from engine.live_errors import LiveRefusal
from engine.live_stop import MODES
from runtime import container
from live import configuration, state


LABEL = "trade.live"
# The egress container, as egress_command starts it and container_identity verifies it (egress_argv).
EGRESS_ARGV = ("--port", "3128", "--log", "/reports/egress.log")
EGRESS_MEMORY = "256m"


def egress_argv(manifest: dict) -> list[str]:
    """The egress's arguments: it admits the hosts of the run's environment alone (engine.egress.ALLOWED)."""
    return [*EGRESS_ARGV, "--environment", manifest["config"]["environment"]]


class DockerFailed(LiveRefusal):
    """Docker's client ended with a status of its own, so the call is over; one that timed out may still act."""

    def __init__(self, verb: str, status: int):
        # Docker output can include deployment paths; logs are read by a separate bounded command.
        super().__init__("LIVE_DOCKER_UNAVAILABLE", f"Docker {verb} failed; retained execution needs inspection")
        self.status = status


def docker(*argv: str, timeout: float = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *argv], capture_output=True, text=True, check=False, timeout=timeout,
                              env=container.docker_env())
    except subprocess.TimeoutExpired as exc:
        raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker did not answer; account custody remains unresolved") from exc
    except OSError as exc:
        raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the Docker client cannot run; account custody remains unresolved") from exc



def checked(*argv: str) -> str:
    result = docker(*argv)
    if result.returncode:
        raise DockerFailed(argv[0], result.returncode)
    return result.stdout.strip()



def _bytes(memory: str) -> int:
    """A container limit such as 256m or 2g, in bytes."""
    return container.size_bytes(memory.upper() + "iB")


def _growth(root: Path, run_id: str) -> int:
    """What the running Paper and Live containers but this run's own may still grow to their limits, in MiB."""
    listed = checked("ps", "--filter", "status=running", "--format",
                     f'{{{{.Names}}}}|{{{{.Label "trade.paper.role"}}}}{{{{.Label "{LABEL}.role"}}}}|{{{{.Label "{LABEL}.run"}}}}')
    base = resource_names(root, run_id)["network"] + "-"
    running = [name for name, role, run in (line.split("|") for line in listed.splitlines())
               if role and not (run == run_id and name.startswith(base))]
    if not running:
        return 0
    limits = checked("container", "inspect", "--format", "{{.Name}} {{.HostConfig.Memory}}", *running)
    usage = checked("stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", *running)
    used = {name: container.size_bytes(size.split("/")[0])
            for name, _, size in (line.partition(" ") for line in usage.splitlines())}
    return sum(max(int(limit) - used.get(name.lstrip("/"), 0), 0)
               for name, limit in (line.split() for line in limits.splitlines())) // 2**20


def require_room(root: Path, run_id: str, manifest: dict) -> None:
    """Refuses this run's runner and its egress where the host's available memory, less what the other running Paper
    and Live containers may still grow to their limits, does not hold them: a pool's runner grows for days, and a
    host that runs out of memory kills one with a position open (#6510). So does a run prepared with less than its
    contracts take. What a release's handover, a daily comparison or a held replay may take is not counted. A host whose memory cannot be read (a macOS shell, whose Docker runs in a VM) is not judged."""
    memory, contracts = manifest["config"]["memory"], len(manifest["symbols"])
    least = configuration.runner_memory(contracts, {})  # a WARMUP is counted when a run is prepared (live.runs.stage)
    if _bytes(memory) < _bytes(least):
        raise state.fail("LIVE_MEMORY", f"This run was prepared with {_bytes(memory) // 2**20} MiB of memory, and its {contracts} "
                                        f"contracts take {_bytes(least) // 2**20} MiB. Nothing was started. Prepare it again.")
    host = container.host_memory()
    if host is None:
        return
    for again in (True, True, False):
        try:
            growth = _growth(root, run_id)
            break
        except (LiveRefusal, ValueError):  # a container that ended since it was listed (#6384, #6426): listed anew
            if not again:
                raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker did not say what the running containers use") from None
    need, free = (_bytes(memory) + _bytes(EGRESS_MEMORY)) // 2**20, max(host["MemAvailable"] - growth, 0)
    if need > free:
        raise state.fail("LIVE_MEMORY", f"This run needs {need} MiB of memory and the host has {free} MiB for it: "
                                        f"{host['MemAvailable']} MiB available, of which the runs there may still take {growth} MiB. "
                                        "Nothing was started. Stop another run there, or give the host more memory.")


def resource_names(root: Path, run_id: str) -> dict[str, str]:
    base = f"trade-live-{state.root_key(root)}-{run_id}"  # a Live root is absolute (configuration.absolute)
    return {"network": base, "egress": base + "-egress"}



def inspect(kind: str, name: str) -> dict | None:
    result = docker(kind, "inspect", name)
    if result.returncode:
        missing = (f"No such {kind}: {name}", f"No such object: {name}", f"network {name} not found")
        if any(line in result.stderr for line in missing):
            return None
        raise state.fail("LIVE_DOCKER_UNAVAILABLE", f"Docker cannot establish the {kind} identity")
    try:
        rows = json.loads(result.stdout)
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError
        return rows[0]
    except (ValueError, TypeError) as exc:
        raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker returned no unique resource identity") from exc



def never_ran(name: str, run_id: str, failure: Exception) -> bool:
    """Whether the runner `name`, whose `docker run` just ended in `failure`, is proven never to have run: the client
    gave its own answer (125 to 127) and Docker answers that no such container exists, or that it is the run's own,
    created and never started, which is then removed. The client asks for the start itself, after the creation, so none
    can follow its end; one still on its way makes the removal fail. Anything else is False: it may be alive."""
    if not isinstance(failure, DockerFailed) or failure.status not in (125, 126, 127):
        return False
    try:
        found = inspect("container", name)
        if found is None:
            return True
        labels, status = (found.get("Config") or {}).get("Labels") or {}, found.get("State") or {}
        if (labels.get(f"{LABEL}.run") != run_id or labels.get(f"{LABEL}.role") != "runner"
                or status.get("Status") != "created" or status.get("Running") is not False
                or not str(status.get("StartedAt")).startswith("0001-01-01T00:00:00")):
            return False
        checked("rm", found["Id"])  # without force: Docker refuses it for a container that runs
        return inspect("container", name) is None
    except LiveRefusal:
        return False


def network_identity(name: str, run_id: str | None, expected_id: str | None = None) -> dict | None:
    found = inspect("network", name)
    if found is not None and (found.get("Name") != name or found.get("Driver") != "bridge"
                              or found.get("Internal") is not (run_id is not None)
                              or run_id is not None and found.get("Labels", {}).get(f"{LABEL}.run") != run_id
                              or not found.get("Id") or expected_id is not None and found.get("Id") != expected_id):
        raise state.fail("LIVE_IDENTITY_CHANGED", "the retained network does not match its declared identity")
    return found



def runner_args(mode: str) -> list[str]:
    return ["--manifest", "/inputs/manifest.json", "--credentials-file", "/run/secrets/binance.json",
            "--output", "/reports", "--mode", mode]



def container_identity(root: Path, run_id: str, directory: Path, manifest: dict, name: str, role: str, *,
               mode: str | None = None, credentials_path: str | None = None,
               container_id: str | None = None, bridged: bool | None = True) -> dict | None:
    """Verify the full retained resource before reading it or issuing a lifecycle action. `bridged` None: an egress
    not recorded since the run's last removal (egress_created) may be one whose creation was interrupted before it
    joined Docker's bridge, which its next start finishes (retained_egress); else it must have joined it."""
    found = inspect("container", name)
    if found is None:
        return None
    state.declared(manifest, "runtime.image_ref", "runtime.platform",
                   "config.environment" if role == "egress" else "config.memory")
    runtime = manifest["runtime"]
    names = resource_names(root, run_id)
    pinned = inspect("image", runtime["image_ref"])
    network_created = next((row for row in reversed(state.since_removal(directory))
                            if row["event"] == "network_created"), None)
    network_id = network_created.get("network_id") if network_created else None
    expected_networks = {names["network"]: network_identity(names["network"], run_id, network_id)}
    if role == "egress":
        if bridged is None:
            bridged = "bridge" in ((found.get("NetworkSettings") or {}).get("Networks") or {}) or any(
                row["event"] == "egress_created" for row in state.since_removal(directory))
        if bridged:
            expected_networks["bridge"] = network_identity("bridge", None)
        expected_mounts = {"/reports": (str((directory / "egress").resolve()), True)}
        expected_command = ["-m", "engine.egress", *egress_argv(manifest)]
    else:
        if role != "runner" or mode not in MODES or not credentials_path:
            raise state.fail("LIVE_IDENTITY_CHANGED", "the retained launch lacks its complete execution binding")
        expected_mounts = {"/inputs": (str((directory / "inputs").resolve()), False),
                           "/reports": (str((directory / "out").resolve()), True),
                           "/run/secrets/binance.json": (credentials_path, False)}
        expected_command = ["-m", "engine.live", *runner_args(mode)]
    config, host = found.get("Config") or {}, found.get("HostConfig") or {}
    labels = config.get("Labels") or {}
    networks = (found.get("NetworkSettings") or {}).get("Networks") or {}
    mounts = found.get("Mounts") or []
    binds = {item.get("Destination"): (item.get("Source"), item.get("RW"))
             for item in mounts if item.get("Type") == "bind"}
    extra_mounts = [item for item in mounts if item.get("Type") != "bind"
                    and not (item.get("Type") == "tmpfs" and item.get("Destination") == "/tmp")]
    expected_env = dict(item.partition("=")[::2] for item in ((pinned or {}).get("Config") or {}).get("Env", []))
    expected_env["PYTHONDONTWRITEBYTECODE"] = "1"
    actual_env = dict(item.partition("=")[::2] for item in config.get("Env", []))
    memory = EGRESS_MEMORY if role == "egress" else manifest["config"]["memory"]
    memory_bytes = _bytes(memory)
    if (found.get("Name") != "/" + name or not found.get("Id")
            or container_id is not None and found.get("Id") != container_id
            or pinned is None or not pinned.get("Id") or found.get("Image") != pinned["Id"]
            or runtime["image_ref"] not in (pinned.get("RepoDigests") or [])
            or f"{pinned.get('Os')}/{pinned.get('Architecture')}" != runtime["platform"]
            or config.get("Image") != runtime["image_ref"]
            or labels.get(f"{LABEL}.run") != run_id or labels.get(f"{LABEL}.role") != role
            or config.get("Entrypoint") != ["python"] or config.get("Cmd") != expected_command
            or config.get("User") != f"{os.geteuid()}:{os.getegid()}"
            or actual_env != expected_env or len(actual_env) != len(config.get("Env", []))
            or binds != expected_mounts or len(binds) != sum(item.get("Type") == "bind" for item in mounts)
            or extra_mounts or set(networks) != set(expected_networks)
            # Docker gives its own bridge another ID each time its daemon starts, which a stopped egress names only once started
            or any(expected is None or key != "bridge" and networks[key].get("NetworkID") != expected["Id"]
                   for key, expected in expected_networks.items())
            or host.get("NetworkMode") != names["network"] or host.get("Privileged") is not False
            or host.get("ReadonlyRootfs") is not True or host.get("CapDrop") != ["ALL"]
            or host.get("SecurityOpt") != ["no-new-privileges"]
            or host.get("CapAdd") or host.get("PortBindings") or host.get("Devices")
            or host.get("Memory") != memory_bytes or host.get("MemorySwap") != memory_bytes
            or host.get("PidsLimit") != container.PIDS_LIMIT
            or host.get("Tmpfs") != {"/tmp": "rw,nosuid,noexec,size=1073741824"}
            or not isinstance(found.get("State"), dict)):
        raise state.fail("LIVE_IDENTITY_CHANGED", "the retained container does not match its declared execution identity")
    return found



def retained_egress(root: Path, run_id: str, directory: Path, manifest: dict, name: str,
                    container_id: str | None) -> dict | None:
    """The run's egress, None without one. An unrecorded one whose creation was interrupted before it joined the
    bridge is finished once all else of it is verified; started first, since Docker names the bridge's identity only on
    a running container."""
    partial = inspect("container", name) if container_id is None else None
    if partial and "bridge" not in ((partial.get("NetworkSettings") or {}).get("Networks") or {}):
        verified = container_identity(root, run_id, directory, manifest, name, "egress",
                                      container_id=partial.get("Id"), bridged=None)
        if verified is None:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the interrupted egress container cannot be verified")
        if not verified["State"].get("Running"):
            checked("start", verified["Id"])
        checked("network", "connect", "bridge", verified["Id"])
    return container_identity(root, run_id, directory, manifest, name, "egress", container_id=container_id)



def owned_containers(root: Path, run_id: str) -> list[dict]:
    listed = checked("ps", "-a", "--no-trunc", "--filter", f"label={LABEL}.run={run_id}", "--format", "{{.ID}}")
    prefix = "/" + resource_names(root, run_id)["network"]
    found = [inspect("container", identifier) for identifier in listed.split()]
    return [item for item in found if item and item.get("Name", "").startswith(prefix)]



def remove_resources(root: Path, run_id: str, containers: list[dict]) -> None:
    """Only the egress can still be running here; a runner that has not exited stops the removal earlier.

    The egress holds no state and ignores SIGTERM, so it gets a short stop rather than the 120 second default.
    """
    for item in containers:
        if item["Config"]["Labels"].get(f"{LABEL}.role") == "egress" and item["State"].get("Running"):
            checked("stop", "--time", "5", item["Id"])
        checked("rm", item["Id"])
    name = resource_names(root, run_id)["network"]
    if network_identity(name, run_id) is not None:
        checked("network", "rm", name)



def egress_command(manifest: dict, directory: Path, run_id: str, names: dict[str, str]) -> list[str]:
    return container.live_command(manifest["runtime"], [(directory / "egress", "/reports", False)],
                                         "engine.egress", egress_argv(manifest),
                                         name=names["egress"], network=names["network"], memory=EGRESS_MEMORY,
                                         labels={f"{LABEL}.run": run_id, f"{LABEL}.role": "egress"})


def runner_command(manifest: dict, directory: Path, run_id: str, credentials: Path, mode: str, runner: str,
                   names: dict[str, str]) -> list[str]:
    # Paper's admission sizes the Live daily comparison from these (runtime.container.compare_child_mib, #5028): the
    # earliest warm-up it may replay from, and when this runner was created (later, only its own starts count).
    from live import compare
    now = time.time_ns()
    since = compare.replayed_from(compare.starts(directory / "out" / "events.jsonl"),
                                  now - container.COMPARE_CARRY_DAYS * 86_400 * 10**9, now)
    return container.live_command(
        manifest["runtime"], [(directory / "inputs", "/inputs", True), (directory / "out", "/reports", False),
                              (credentials.absolute(), "/run/secrets/binance.json", True)],
        "engine.live", runner_args(mode),
        name=runner, network=names["network"], memory=manifest["config"]["memory"],
        labels={f"{LABEL}.run": run_id, f"{LABEL}.role": "runner", f"{LABEL}.since": str(since),
                f"{LABEL}.created": str(now)})
