"""Host lifecycle for one private Live account slot, with retained originals.

No command writes to research or Paper. An ambiguous launch owns the account slot
until the runner observes it flat (natively, or the whole account at Binance), or every
runner it started is proven to have exited without arming. A dead container is never flat evidence. An ended run gives
up its containers and network; its directory remains the execution record.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import time

from engine.config import Refusal as EngineRefusal, read_universe
from engine.live_errors import LiveRefusal
from engine.live_stop import ENDED_EVENTS, MODES, STOP_EVENTS, begun_stop, first_stop
from engine.live_venue import MANIFEST_FORMAT, read_credentials
from ledger import db, strategies
from runtime import image
from live import host as host_runtime
from live import admission, configuration, key, state


# The runner's flat events and the states they end a run in; venue_flat is the whole account at Binance only.
FLAT = {"clean_stop": "clean_stopped", "reconciled_flat": "reconciled_flat", "venue_flat": "venue_flat"}
ENDED = {*FLAT.values(), "not_armed", "preflight_complete", "preflight_failed"}
UNRESOLVED_NOTE = ("Exposure may remain at Binance and nothing will close it: follow 'Unresolved Live runs' in "
                   "live/README.md now (live stop, close and cancel at Binance, then Reconcile account on the "
                   "Live page).")
FLAT_NOTE = ("The run did not end cleanly, but the account was flat when it ended: Reconcile account on the Live page frees "
             "the account.")
REPEATABLE = {"preflight_complete", "preflight_failed"}  # no slot and no order: this run may still start
# The runner's own exit statuses for a failure (1) and a refusal (2), engine.live.main. A start that ended so decided
# to end, even where it could write no ending event (a refusal before its journal, a failed write); a killed runner
# (137 and other signal statuses) and one that gives the start back (3) did not.
FAILED_EXITS = frozenset({1, 2})
KEY_EVENTS = frozenset({"key_check_failed", "key_check_passed"})  # live.control.check_key_locked's lifecycle rows
RESTARTS_PER_HOUR = 3  # automatic starts of an interrupted run; beyond them the user is told and it waits (design §3.4)
HOUR_NS = 3600 * 10**9
EVIDENCE_MISSING = ("no passed run, or audited explore inside a research window, of this source on these instruments in "
                    "bars runs the replay code of this execution image; replay it at the wallet's balance on a matching "
                    "replay image (engine/README.md) and prepare a new run")


def inspect_runner(root: Path, run_id: str, directory: Path, manifest: dict, launch: dict) -> dict | None:
    started = next((row for row in reversed(host_events(directory))
                    if row["event"] == "container_started" and row.get("container") == launch["container"]), None)
    return host_runtime.container_identity(root, run_id, directory, manifest, launch["container"], "runner", mode=launch["mode"],
                      credentials_path=launch.get("credentials_path"),
                      container_id=started.get("container_id") if started else None)


def identified(root: Path, run_id: str) -> tuple[Path, dict]:
    """A run of this version in this root, by its manifest alone: all a STOP needs, and all that observing it, reading
    its log and releasing its slot read, whatever became of the declared inputs. A STOP: the runner that is up polls
    only out/STOP, and an interrupted run with one is started again only to finish a stop it had begun."""
    directory = state.directory(root, run_id)
    manifest = state.read(directory / "inputs" / "manifest.json")
    if manifest.get("format") != MANIFEST_FORMAT:  # state.earlier(): to this version no such run exists
        raise state.malformed()
    if manifest.get("run_id") != run_id:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the private manifest does not identify this run")
    if not isinstance(manifest.get("research_at"), str) or not db.COMMIT_HASH.fullmatch(manifest["research_at"]):
        raise state.malformed()
    return directory, manifest


DIGESTS = ("source.source_sha256", "universe_sha256")
RUNTIME = ("runtime.image_ref", "runtime.platform", "config.environment", "config.memory")  # what its containers are made of
CHOSEN = ("candidate.strategy_id", "candidate.revision", "symbols")
SHOWN = ("candidate", "source", "runtime.image_ref", "symbols")  # what its status tells


def read_manifest(root: Path, run_id: str, *parts: str) -> tuple[Path, dict]:
    """identified, with the declared inputs whole and unchanged, and the `parts` the caller reads (state.declared)."""
    directory, manifest = identified(root, run_id)
    state.declared(manifest, *DIGESTS, *parts)
    for filename, digest in (("strategy.py", manifest["source"]["source_sha256"]),
                             ("universe.json", manifest["universe_sha256"])):
        path = directory / "inputs" / filename
        try:
            whole = not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest() == digest
        except OSError:
            whole = False
        if not whole:
            raise state.fail("LIVE_IDENTITY_CHANGED", "the declared Live inputs have changed or cannot be read")
    return directory, manifest


def host_events(directory: Path) -> list[dict]:
    return state.events(directory / "lifecycle.jsonl")


def launches(rows: Iterable[dict]) -> list[dict]:
    """The launches among a run's lifecycle rows, but those proven never to have run (host.never_ran): such a launch
    says nothing of the run, which stands as before it."""
    rows = list(rows)
    never = {row.get("container") for row in rows if row.get("event") == "launch_never_ran"}
    return [row for row in rows if row.get("event") == "launch_requested" and row.get("container") not in never]


def latest_launch(directory: Path) -> dict | None:
    return next(reversed(launches(host_events(directory))), None)


def _flat(directory: Path, run_id: str) -> str | None:
    """The state a flat event of the latest launch ends the run in."""
    launch = latest_launch(directory)
    if launch is None:
        return None
    return next((FLAT[row["event"]] for row in state.journal(directory / "out" / "events.jsonl", FLAT)[0]
                 if row.get("run_id") == run_id
                 and row.get("observed_ns", 0) >= launch["observed_ns"]), None)


def _interrupted(directory: Path, launch: dict | None, actual: dict | None) -> bool:
    """The latest start was a run that armed, no start of the run journalled an ending event, no stop was asked for (or
    a stop that ends the run was begun, of any reason, which the start again finishes: issue 4213), and its runner
    (`actual`, the inspected container, when there is one) did not end by its own failure or refusal. A run whose native
    journal was cut short is never interrupted: the cut line may have been its end, so it only reconciles (#5455)."""
    if launch is None or launch["mode"] != "run" or not os.path.lexists(directory / "out" / "armed.json") \
            or os.path.lexists(directory / "out" / "STOP") and stop_reason(directory, begun_stop) is None:
        return False
    if state.was_cut(directory / "out" / "events.jsonl", launch):
        return False
    if actual is not None and actual["State"].get("ExitCode") in FAILED_EXITS:
        return False
    return not state.events(directory / "out" / "events.jsonl", ENDED_EVENTS)


def started(directory: Path) -> bool:
    """Whether any launch ran the run's strategy: a start after one is a restart, which needs no Paper check or passphrase."""
    return any(row.get("mode") == "run" for row in launches(host_events(directory)))


def month_due_locked(root: Path, run_id: str, now_ns: int) -> tuple[str, list[str]] | None:
    """The month whose membership file the run is to get next, as Paper's (engine.membership.month_due), and its contracts."""
    from engine.membership import month_due
    directory, manifest = read_manifest(root, run_id, "market.market_day", "symbols")
    month = month_due(directory / "inputs", str(manifest["market"]["market_day"])[:7], now_ns)
    return None if month is None else (month, list(manifest["symbols"]))


def write_month_locked(root: Path, run_id: str, month: str, data: bytes) -> None:
    """inputs/membership/<YYYY-MM>.json, durable and whole, as the runner reads it; the control's one maintenance pass is
    its only writer, and month_due_locked never names a written month."""
    from engine.membership import MONTHS
    folder = state.private_directory(state.directory(root, run_id) / "inputs" / MONTHS)
    state.replace(folder / f"{month}.json", data)


def restarts_due(directory: Path, now_ns: int) -> bool:
    """Whether the control may start an interrupted run again: fewer than RESTARTS_PER_HOUR restarts (the run
    launches after the first start, one that never ran included) in the last hour."""
    rows = host_events(directory)
    asked = [row for row in rows if row["event"] == "launch_requested" and row.get("mode") == "run"]
    first = next((row for row in launches(rows) if row.get("mode") == "run"), None)
    again = asked[asked.index(first) + 1:] if first else []
    return sum(now_ns - row.get("observed_ns", 0) < HOUR_NS for row in again) < RESTARTS_PER_HOUR


def active_run(root: Path) -> str | None:
    return holder(state.events(root / "account.jsonl"))


def holder(rows: Iterable[dict]) -> str | None:
    """The run holding the account slot by the rows of account.jsonl."""
    active = None
    for row in rows:
        if row["event"] == "reserved":
            active = row["run_id"]
        elif row["event"] == "released" and row["run_id"] == active:
            active = None
    return active


def _never_armed(root: Path, run_id: str, directory: Path, manifest: dict) -> bool:
    """A runner constructs its source only after arming, so an exited unarmed runner placed no order."""
    # Containers first: a runner still alive could arm between the file check and its inspection.
    for launch in launches(host_events(directory)):
        if launch["mode"] != "preflight":
            # Every launch: a timed-out `docker run` can stay alive behind a later one, and a missing
            # container proves nothing.
            actual = inspect_runner(root, run_id, directory, manifest, launch)
            if actual is None or actual["State"].get("Status") != "exited":
                return False
    output = directory / "out"
    return (not os.path.lexists(output / "armed.json")
            and not state.journal(output / "events.jsonl", ("connecting",))[0])


def _release_if_resolved(root: Path, run_id: str, directory: Path) -> None:
    launch = latest_launch(directory)
    # The proof is the verified container, its exit and the journal, never the declared inputs: the owner allowed a run
    # with damaged ones to be released on it (2026-12-23, #6176).
    _, manifest = identified(root, run_id)
    actual = inspect_runner(root, run_id, directory, manifest, launch) if launch else None
    if active_run(root) != run_id:
        return
    flat = _flat(directory, run_id)
    if actual and not actual["State"].get("Running") and actual["State"].get("ExitCode") == 0 and flat:
        state.append(root / "account.jsonl", "released", run_id,
                     reason="venue_flat" if flat == "venue_flat" else "native_and_venue_flat")
    elif _never_armed(root, run_id, directory, manifest):
        state.append(root / "account.jsonl", "released", run_id, reason="never_armed")


def _release_reason(root: Path, run_id: str, launch: dict) -> str | None:
    """The reason of a release after the latest launch: one before it says nothing about that launch (#4134)."""
    return next((row.get("reason") for row in reversed(state.events(root / "account.jsonl"))
                 if row["event"] == "released" and row["run_id"] == run_id
                 and row["observed_ns"] >= launch["observed_ns"]), None)


def recycled(directory: Path) -> dict | None:
    """The record of a removal that still describes the run; a later launch starts over."""
    rows = host_events(directory)
    ran = launches(rows)
    for row in reversed(rows):
        if row["event"] == "launch_requested" and row in ran:
            return None
        if row["event"] == "recycled":
            return row
    return None


def settled_state(root: Path, run_id: str, launch: dict | None) -> str | None:
    """A release after the latest launch already decided the run, so no container has to be read."""
    if launch is None or active_run(root) == run_id:
        return None
    reason = _release_reason(root, run_id, launch)
    if reason == "never_armed" and launch["mode"] != "preflight":  # after a check it is of a start that never ran
        return "not_armed"
    if reason == "native_and_venue_flat":
        return "reconciled_flat" if launch["mode"] == "reconcile" else "clean_stopped"
    return "venue_flat" if reason == "venue_flat" else None


def over(root: Path, run_id: str, directory: Path, manifest: dict) -> bool:
    """Whether the proof a release rests on (_release_if_resolved) shows the run over: a release after its latest
    launch was written on it, or the run holds no slot and never armed. None of it reads the declared inputs."""
    return (settled_state(root, run_id, latest_launch(directory)) is not None
            or active_run(root) != run_id and _never_armed(root, run_id, directory, manifest))


def ownership_manifest(root: Path, run_id: str) -> tuple[Path, dict]:
    """read_manifest for a check of whether retained runs still hold the account or a key: damaged declared inputs of a
    run proven over hide no owner (the owner, 2026-12-23, #6176, #6223)."""
    try:
        return read_manifest(root, run_id)
    except LiveRefusal:
        directory, manifest = identified(root, run_id)
        state.declared(manifest, *DIGESTS)  # without them no input can be called damaged: it never counts as over
        if not over(root, run_id, directory, manifest):
            raise
        return directory, manifest


def _log_file(directory: Path, container: str) -> Path:
    return directory / "containers" / (container + ".log")


# Each run whose resources a removal gave up, with its lifecycle journal's _identity and the monotonic time then: only a
# later row (a launch, a start's resources) brings resources back, so until one is written the control asks Docker
# again only after REMOVED_SECONDS, which also finds what a start in another process made but failed to record.
_REMOVED: dict[Path, tuple[tuple[int, int, int, int], float]] = {}
REMOVED_SECONDS = 600


def _recycle(root: Path, run_id: str, directory: Path, result: str, launch: dict | None) -> None:
    """Give up the resources of an ended run, or of one no launch of which ran, keeping what `live logs` reads. Never
    changes the run's result."""
    lifecycle = directory / "lifecycle.jsonl"
    identity = _identity(lifecycle)
    removed = _REMOVED.get(directory)
    if identity is not None and removed is not None and removed[0] == identity \
            and time.monotonic() - removed[1] < REMOVED_SECONDS:
        return
    try:
        recorded = recycled(directory)
        containers = host_runtime.owned_containers(root, run_id)
        if recorded is None:
            if any(item["Config"]["Labels"].get(f"{host_runtime.LABEL}.role") != "egress"
                   and item["State"].get("Status") != "exited" for item in containers):
                return  # A runner from an earlier launch that timed out could still be alive.
            state.private_directory(directory / "containers")
            exit_code = 0 if result in FLAT.values() else None
            for item in containers:
                name = item["Name"].removeprefix("/")
                if launch and name == launch["container"]:
                    exit_code = item["State"].get("ExitCode")
                output = host_runtime.docker("logs", item["Id"])
                if output.returncode:
                    return
                # Whole or absent: the container is removed on the strength of this file.
                state.replace(_log_file(directory, name), (output.stdout + output.stderr).encode())
            # Recorded first: a removal cut short is finished later and never leaves a run that looks unended.
            state.append(directory / "lifecycle.jsonl", "recycled", run_id, state=result, exit_code=exit_code)
        elif state.since_removal(directory):
            # Resources made by a start that never launched: without a new record they would look still present.
            state.append(directory / "lifecycle.jsonl", "recycled", run_id, state=recorded["state"],
                         exit_code=recorded["exit_code"])
        host_runtime.remove_resources(root, run_id, containers)
    except (LiveRefusal, OSError):
        return
    identity = _identity(lifecycle)
    if identity is not None:
        _REMOVED[directory] = identity, time.monotonic()


def _recycle_others(root: Path, current: str) -> None:
    """Runs nobody asks about again would otherwise keep their proxy until the host is rebuilt."""
    try:
        template = f'{{{{.Label "{host_runtime.LABEL}.run"}}}}'
        found = host_runtime.checked("ps", "-a", "--no-trunc", "--filter", f"label={host_runtime.LABEL}.run", "--format", template)
        found += "\n" + host_runtime.checked("network", "ls", "--filter", f"label={host_runtime.LABEL}.run", "--format", template)
    except (LiveRefusal, OSError):
        return
    for run_id in sorted(set(found.split()) - {current}):
        try:
            directory, manifest = read_manifest(root, run_id)
            launch = latest_launch(directory)
            if launch is None or active_run(root) == run_id:
                continue
            recorded = recycled(directory)
            result = (recorded["state"] if recorded else settled_state(root, run_id, launch)
                      or _outcome(root, run_id, directory, manifest, launch)[0])
            if result in ENDED:
                _recycle(root, run_id, directory, result, launch)
        except (LiveRefusal, OSError, KeyError):
            continue


def _credentials(path: Path, binding: str | None = None) -> str:
    found = read_credentials(path)
    if binding is not None and found.binding != binding:
        raise state.fail("LIVE_ACCOUNT_CHANGED", "this run cannot use a different API key")
    return found.binding


def _settings(root: Path, run_id: str, environment: str, drawdown_brake: str, duration_seconds: int | None,
              leverage: str) -> dict:
    """A run's settings as its manifest records them, as configuration.run_config checked them; its runner's `memory`
    is no choice and joins them in stage."""
    return {"environment": environment, "drawdown_brake": drawdown_brake,
            "duration_seconds": duration_seconds, "leverage": leverage,
            "proxy_url": f"http://{host_runtime.resource_names(root, run_id)['egress']}:3128"}


def prepared_locked(root: Path, run_id: str, request_id: str, candidate: str, symbols: list[str], credential_ref: str,
                    **settings) -> dict | None:
    """The manifest of `run_id` when `request_id` already prepared it with these choices (a request sent again), None
    when no run of that ID was published. The same ID with other choices is LIVE_REQUEST_CONFLICT; a run another
    request prepared, LIVE_RUN_CONFLICT. Nothing is read again at the research head."""
    directory = state.directory(root, run_id)
    if not os.path.lexists(directory):
        return None
    _, prior = read_manifest(root, run_id, *CHOSEN, "config")
    prepared = next((row for row in host_events(directory) if row["event"] == "prepared"), None)
    if prepared is None or prepared.get("request_id") != request_id:
        raise state.fail("LIVE_RUN_CONFLICT", "run-id was already prepared by another request")
    if (f"{prior['candidate']['strategy_id']}@{prior['candidate']['revision']}" != candidate
            or prior["symbols"] != symbols or prepared.get("credential_ref") != credential_ref
            or {key: value for key, value in prior["config"].items() if key != "memory"} != _settings(root, run_id, **settings)):
        raise state.fail("LIVE_REQUEST_CONFLICT", "request-id already prepared this run with other choices")
    return prior


def clear_staging(staging: Path) -> None:
    """A preparation that stopped before it was published left only inputs: no secret, nothing started."""
    if not os.path.lexists(staging):
        return
    if staging.is_symlink() or not staging.is_dir():
        raise state.fail("LIVE_DIRECTORY", "the private staging directory is unavailable")
    shutil.rmtree(staging)
    state.fsync_parent(staging)


def probe(runtime: str, symbols: list[str]) -> admission.Probe:
    """The execution image `runtime` a run of `symbols` is prepared on: a build of main's."""
    identity, argv = image.resolve(runtime, execution=True), admission.describe(symbols)
    found = admission.Probe(identity, image.inspect_runtime(identity, argv), argv)
    image.require_main_build(identity, found.inspection, execution=True)
    return found


def stage(root: Path, run_id: str, universe: bytes, symbols: list[str], credentials: Path, runtime: str,
          material: Callable[[admission.Probe], dict], *, credential_ref: str, request_id: str, **settings) -> Path:
    """Capture immutable inputs, before any account effect: the membership `universe`, the pinned image, and the
    run's material (live.dossier) that `material` gives for that image (probe): its source and manifest with the
    run's `settings` (_settings). Each attempt writes its own staging directory (a
    request sent again shares none), which publish_locked renames into runs/ whole. Its reads (ledger, Docker,
    replays: minutes) take no account lock (#4995); the control checked the request and that no run of `run_id` is
    published (prepared_locked), and checks again under the lock before publish_locked."""
    config = _settings(root, run_id, **settings)
    binding = _credentials(credentials)
    staging = state.private_directory(root / "staging") / f"{run_id}.{secrets.token_hex(8)}"
    try:
        for part in (staging, staging / "inputs", staging / "out", staging / "egress"):
            state.private_directory(part)
        state.write_new(staging / "inputs" / "universe.json", universe)
        try:
            read_universe(staging / "inputs" / "universe.json", symbols)
        except EngineRefusal as exc:
            raise state.fail("LIVE_UNIVERSE", str(exc)) from None
        probed = probe(runtime, symbols)
        # Its evidence may be none: a run without it may still check the account (and read the wallet a replay must
        # start near), but never starts (launch_locked, engine.live_venue.require_evidence).
        found = material(probed)
        source = found["source_text"].encode()
        state.write_new(staging / "inputs" / "strategy.py", source)
        warmup = image.declared_warmup(probed.identity, source, found["source"]["entry_class"], staging / "inputs")
        config["memory"] = configuration.runner_memory(len(symbols), warmup)
        key = hashlib.sha256(run_id.encode()).hexdigest()[:12]
        manifest = {"format": MANIFEST_FORMAT, "run_id": run_id, "research_at": found["research_at"],
                    "candidate": found["candidate"], "source": found["source"],
                    "runtime": probed.identity, "symbols": symbols, "config": config, "credential_binding": binding,
                    "trader_id": f"LIVE-{key}", "account_id": f"BINANCE-LIVE-{key}",
                    "strategy_file": "/inputs/strategy.py", "universe_file": "/inputs/universe.json",
                    "universe_sha256": hashlib.sha256(universe).hexdigest(), "market": found["market"],
                    "evidence": found["evidence"]}
        state.write_new(staging / "inputs" / "manifest.json", state.encode(manifest))
        state.append(staging / "lifecycle.jsonl", "prepared", run_id, request_id=request_id,
                     credential_ref=credential_ref)
    except Exception:
        clear_staging(staging)
        raise
    return staging


def publish_locked(root: Path, run_id: str, staging: Path, credentials: Path) -> dict:
    """Rename a staged run into runs/ under the account lock, once no run of `run_id` is published (the caller's
    prepared_locked) and `credentials`, the environment's selected key read again now, is still the one staged."""
    manifest = state.read(staging / "inputs" / "manifest.json")
    _credentials(credentials, manifest["credential_binding"])
    directory = state.directory(root, run_id)
    if not os.path.lexists(directory.parent):
        state.private_directory(directory.parent)
    os.rename(staging, directory)
    state.fsync_parent(staging)
    state.fsync_parent(directory)
    for other in staging.parent.iterdir():  # other requests' stagings of this run: it is published
        if other.name.partition(".")[0] == run_id:
            clear_staging(other)
    return manifest


def review(research: db.LedgerProfile | None, manifest: dict) -> dict:
    """What the operator reads before start: the pinned source and image and the facts at the run's research commit,
    no gate and no conclusion. An absent candidate is refused; without a research ledger (an execution-only control) the
    run's own inputs stand, which read_manifest checked."""
    candidate, source, research_at = manifest["candidate"], manifest["source"], manifest["research_at"]
    if research is not None:
        with db.read_as_of(research, research_at) as reader:
            found = strategies.read_candidate(reader, f"{candidate['strategy_id']}@{candidate['revision']}")
            if found["source_sha256"] != source["source_sha256"]:
                raise state.fail("LIVE_IDENTITY_CHANGED", "the prepared source is not this candidate's")
    return {"research_at": research_at, "candidate": candidate, "source_sha256": source["source_sha256"],
            "entry_class": source["entry_class"], "image_ref": manifest["runtime"]["image_ref"],
            "evidence": manifest["evidence"]}


def require_confirmed_locked(root: Path, run_id: str, source_sha256: str) -> None:
    _, manifest = read_manifest(root, run_id)
    if source_sha256 != manifest["source"]["source_sha256"]:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the confirmation must be the source_sha256 this run's "
                                                  "preflight or status shows; nothing was started")


def _network(root: Path, run_id: str, directory: Path, manifest: dict) -> dict:
    names = host_runtime.resource_names(root, run_id)
    events = state.since_removal(directory)
    network_created = next((row for row in reversed(events) if row["event"] == "network_created"), None)
    network_id = network_created.get("network_id") if network_created else None
    network = host_runtime.network_identity(names["network"], run_id, network_id)
    if network is None:
        if network_created:
            raise state.fail("LIVE_IDENTITY_CHANGED", "the original private network is missing; no replacement is created")
        host_runtime.checked("network", "create", "--internal", "--label", f"{host_runtime.LABEL}.run={run_id}", names["network"])
        network = host_runtime.network_identity(names["network"], run_id)
        if network is None:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the created private network cannot be verified")
        state.append(directory / "lifecycle.jsonl", "network_created", run_id, network_id=network["Id"])
    created = next((row for row in reversed(events) if row["event"] == "egress_created"), None)
    actual = host_runtime.retained_egress(root, run_id, directory, manifest, names["egress"],
                                          created.get("container_id") if created else None)
    if actual is None:
        if created:
            raise state.fail("LIVE_IDENTITY_CHANGED", "the original egress container is missing; no replacement is created")
        command = host_runtime.egress_command(manifest, directory, run_id, names)
        identifier = host_runtime.checked(*command[1:])
        if not re.fullmatch(r"[0-9a-f]{64}", identifier):
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker did not return the created egress identity")
        host_runtime.checked("network", "connect", "bridge", names["egress"])
        if host_runtime.container_identity(root, run_id, directory, manifest, names["egress"], "egress", container_id=identifier) is None:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the created egress container cannot be verified")
        state.append(directory / "lifecycle.jsonl", "egress_created", run_id, container_id=identifier)
    elif not actual["State"].get("Running"):
        host_runtime.checked("start", actual["Id"])
    return names


def sent_locked(root: Path, run_id: str, request_id: str) -> bool:
    """Whether launch `request_id` was already made of this run (a request sent again), which is not made twice; one
    that never ran is made by the same request. A request ID already used for another mode or run was refused before (control._require_unused)."""
    directory, _ = read_manifest(root, run_id)
    return any(row.get("request_id") == request_id for row in launches(host_events(directory)))


def launch_locked(root: Path, run_id: str, credentials: Path, mode: str, *, request_id: str | None = None,
                  reconciled: Callable[[dict], None] | None = None) -> dict:
    """Start the run's runner once. `launch_requested` (with `request_id`) is durable before `docker run`, so the same
    request never starts a second one (sent_locked). While the latest launch's container cannot be found and was not
    recycled, nothing new is launched: it may still be alive. One proven never to have run (`launch_never_ran`) leaves
    the run as it was: a first start gives the account back and is asked again with all its checks."""
    if mode not in MODES:
        raise state.fail("LIVE_MODE", "unknown Live operation")
    directory, manifest = read_manifest(root, run_id, *RUNTIME, "credential_binding", *["evidence"] * (mode == "run"))
    if mode == "run" and not manifest["evidence"]:
        raise state.fail("LIVE_EVIDENCE_MISSING", EVIDENCE_MISSING)
    if mode == "run" and not started(directory):
        if reconciled is None:  # live.reconcile.run_reconciled, asked at a first start only (#3894)
            raise state.fail("LIVE_PAPER_UNRECONCILED", "a first start must ask for the Paper reconciliation")
        state.declared(manifest, *CHOSEN)
        reconciled(manifest)
    _credentials(credentials, manifest["credential_binding"])
    recorded = recycled(directory)
    if recorded and recorded["state"] in {*REPEATABLE, "prepared"} and not state.since_removal(directory):
        # A removal cut short must not leave old resources for this launch to adopt unrecorded.
        host_runtime.remove_resources(root, run_id, host_runtime.owned_containers(root, run_id))
    active = active_run(root)
    if active and active != run_id:
        other, _ = read_manifest(root, active)
        _release_if_resolved(root, active, other)
        if active_run(root):
            raise state.fail("LIVE_ACCOUNT_OWNED", f"run {active} still owns this account slot")
    latest = latest_launch(directory)
    if latest:
        actual = inspect_runner(root, run_id, directory, manifest, latest)
        if actual is None and recorded is None:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the latest runner of this run cannot be found; nothing new "
                                                        "is launched while it may still be alive")
        if actual and actual["State"].get("Running"):
            if latest["mode"] == mode:
                return {"run_id": run_id, "mode": mode, "state": "running", "write_status": "replayed"}
            raise state.fail("LIVE_RUNNING", "the previous Live process must end before another mode starts")
        if mode == "run" and started(directory) and not _interrupted(directory, latest, actual):
            raise state.fail("LIVE_RESTART_REQUIRES_RECONCILIATION",
                             "only an interrupted Live run starts again; after not_armed, prepare a new run-id")
        # Before the slot, removed or not (#4235): an ended run's state must not become this launch's, nor a preflight
        # (which comes before a first start) the latest launch of a started run that may hold the slot and exposure
        # (#4994: interrupted or unresolved, whose restart and unresolved notice it would end).
        if mode != "run" and (mode == "preflight" and any(row.get("mode") not in {None, "preflight"}
                                                          for row in launches(host_events(directory)))
                              or (recorded["state"] if recorded else settled_state(root, run_id, latest)
                                  or _outcome(root, run_id, directory, manifest, latest)[0]) in ENDED - REPEATABLE):
            raise state.fail("LIVE_RUN_MISSING", "this run was started or has ended; prepare a new run-id")
    if mode == "reconcile" and not os.path.lexists(directory / "out" / "armed.json"):
        # Checked here too: a released run must not take the slot back only to be refused by its runner.
        raise state.fail("LIVE_RUN_MISSING", "reconciliation needs the original armed execution")
    if mode == "preflight" or mode == "run" and not started(directory):  # a started run, which may hold a position, goes on
        host_runtime.require_room(root, run_id, manifest)
    if mode != "reconcile":
        key.require_limits(credentials, manifest["config"]["environment"])
    if latest:
        state.set_cut_aside(directory / "out" / "events.jsonl", latest)  # the next event must start its own line
    _recycle_others(root, run_id)
    if mode != "preflight" and active_run(root) is None:
        state.append(root / "account.jsonl", "reserved", run_id)
    _REMOVED.pop(directory, None)  # this start makes resources, even where it fails to record them
    names = _network(root, run_id, directory, manifest)
    attempt = sum(row["event"] == "launch_requested" for row in host_events(directory)) + 1
    runner = names["network"] + f"-{mode}-{attempt}"
    command = host_runtime.runner_command(manifest, directory, run_id, credentials, mode, runner, names)
    credentials_path = str(credentials.resolve())
    state.append(directory / "lifecycle.jsonl", "launch_requested", run_id, mode=mode, container=runner,
                 credentials_path=credentials_path,
                 **({"request_id": request_id} if request_id is not None else {}))
    try:
        identifier = host_runtime.checked(*command[1:])
        if not re.fullmatch(r"[0-9a-f]{64}", identifier):
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker did not return the launched runner identity")
        if host_runtime.container_identity(root, run_id, directory, manifest, runner, "runner", mode=mode,
                      credentials_path=credentials_path, container_id=identifier) is None:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the launched runner cannot be verified")
    except Exception as exc:
        if not host_runtime.never_ran(runner, run_id, exc):
            state.append(directory / "lifecycle.jsonl", "launch_unresolved", run_id, mode=mode)
            raise
        state.append(directory / "lifecycle.jsonl", "launch_never_ran", run_id, container=runner)
        with suppress(LiveRefusal, OSError):  # else the control's next pass gives back the account and what was made for it
            maintain_locked(root, run_id)
        raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker could not start the runner, which never ran: the run is as "
                                                    "it was before, and may be asked for again") from exc
    state.append(directory / "lifecycle.jsonl", "container_started", run_id, mode=mode, container=runner,
                 container_id=identifier)
    return {"run_id": run_id, "mode": mode, "state": "starting", "write_status": "written",
            "directory": str(directory), "container": runner}


def _outcome(root: Path, run_id: str, directory: Path, manifest: dict, launch: dict | None, *,
             release: bool = True) -> tuple[str, int | None, bool]:
    """The run's state, its runner's exit code, and whether an interrupted one was killed at its memory limit, as Docker
    says it: Docker misses some such kills (engine.signals.supervise), and False says nothing."""
    actual = inspect_runner(root, run_id, directory, manifest, launch) if launch else None
    if release:
        _release_if_resolved(root, run_id, directory)
    running = bool(actual and actual["State"].get("Running"))
    # Docker gives a running container exit code 0 too: its journal, which only grows, is not read whole for that.
    flat = _flat(directory, run_id) if actual and not running and actual["State"].get("ExitCode") == 0 else None
    result = ("running" if running else flat if flat
              else "not_armed" if launch and _release_reason(root, run_id, launch) == "never_armed"
              else "interrupted" if actual and _interrupted(directory, launch, actual)
              else "unresolved" if launch else "prepared")
    if launch and launch["mode"] == "preflight" and actual and not running:
        result = "preflight_complete" if actual["State"].get("ExitCode") == 0 else "preflight_failed"
    return (result, actual["State"].get("ExitCode") if actual else None,
            result == "interrupted" and bool(actual and actual["State"].get("OOMKilled")))


def _identity(path: Path) -> tuple[int, int, int, int] | None:
    """What changes with every append to a journal, which only grows; None when it cannot be read."""
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def stop_reason(directory: Path, reason=first_stop) -> str | None:
    """The run's own cause (engine.live_stop.first_stop, or the given rule). A damaged journal must not hide the state."""
    try:
        return reason(state.journal(directory / "out" / "events.jsonl", STOP_EVENTS)[0])
    except LiveRefusal:
        return None


def ended_flat(directory: Path) -> bool:
    """Whether the latest ending event since the latest launch is a flat one: a run may journal one and then
    `unresolved`. A damaged journal, or one cut short, whose last line may be its end, proves none."""
    try:
        launch, rows = latest_launch(directory), state.events(directory / "out" / "events.jsonl", ENDED_EVENTS)
    except LiveRefusal:
        return False
    if launch is None or not rows:
        return False
    at = rows[-1].get("observed_ns")
    return rows[-1]["event"] in FLAT and isinstance(at, int) and at >= launch["observed_ns"]


def maintain_locked(root: Path, run_id: str) -> dict:
    """Maintain an existing run while the caller owns its original account lock."""
    return _status_view(root, run_id, maintain=True)


def observe_locked(root: Path, run_id: str) -> dict:
    """Inspect existing host evidence without release, archive, cleanup, or venue access, under the caller's lock.

    This is the host view, not an HTTP-safe response: the web projection must select
    safe fields and must not pass through arbitrary source stop reasons.
    """
    return _status_view(root, run_id, maintain=False)


def observe(root: Path, run_id: str) -> dict:
    with state.existing(root) as root:
        return observe_locked(root, run_id)


def status(root: Path, run_id: str) -> dict:
    """live status: observe(), why the run first began to stop (stop_reason), and whether an unresolved one ended flat."""
    with state.existing(root) as root:
        found, directory = observe_locked(root, run_id), state.directory(root, run_id)
        if found["state"] == "unresolved" and ended_flat(directory):
            found["note"] = FLAT_NOTE
        return {**found, "stop_reason": stop_reason(directory)}


def _status_view(root: Path, run_id: str, *, maintain: bool) -> dict:
    directory, manifest = identified(root, run_id)
    launch = latest_launch(directory)
    # A slot taken after the record belongs to a start that never launched, and needs its release check.
    recorded = recycled(directory) if active_run(root) != run_id else None
    settled = settled_state(root, run_id, launch)
    killed = False
    if recorded:
        result, exit_code = recorded["state"], recorded["exit_code"]
    elif settled:
        result, exit_code = settled, 0 if settled != "not_armed" else None
    elif maintain:
        result, exit_code, killed = _outcome(root, run_id, directory, manifest, launch)
    else:
        result, exit_code, killed = _outcome(root, run_id, directory, manifest, launch, release=False)
    unused = launch is None and (recorded or any(row["event"] in {"network_created", "launch_never_ran"}
                                                 for row in host_events(directory)))
    if maintain and (launch and result in ENDED or unused) and active_run(root) != run_id:
        _recycle(root, run_id, directory, result, launch)
    state.declared(manifest, *SHOWN)
    return {"run_id": run_id, "state": result, "mode": launch["mode"] if launch else None,
            "account_owned": active_run(root) == run_id, "container": launch["container"] if launch else None,
            "candidate": manifest["candidate"], "source": manifest["source"],
            "image_ref": manifest["runtime"]["image_ref"], "symbols": manifest["symbols"],
            "exit_code": exit_code, **({"memory_killed": True} if killed else {}),
            **({"note": UNRESOLVED_NOTE} if result == "unresolved" else {})}


def stop(root: Path, run_id: str) -> dict:
    # Taking the lock creates it, and a missing root: without one the run is looked for first, so a wrong root is
    # refused with nothing written and a run whose lock file is gone still stops.
    if not os.path.lexists(root.expanduser() / "account.lock"):
        identified(root.expanduser().absolute(), run_id)
    with state.serialized(root) as root:
        return stop_locked(root, run_id)


def stop_locked(root: Path, run_id: str) -> dict:
    directory, _ = identified(root, run_id)
    target = directory / "out" / "STOP"
    if not target.exists():
        state.write_new(target, b"operator stop\n")
        journal = directory / "lifecycle.jsonl"
        if not journal.exists() or journal.read_bytes()[-1:] in (b"", b"\n"):  # a row behind a cut line damages the whole journal
            state.append(journal, "stop_requested", run_id)
    return {"run_id": run_id, "state": "stop_requested", "write_status": "written",
            "note": "The runner must confirm flat; no process is killed and no external order is canceled."}


def logs(root: Path, run_id: str, tail: int = 200) -> dict:
    if not 1 <= tail <= 2000:
        raise state.fail("LIVE_LOG_LIMIT", "tail must be between 1 and 2000 lines")
    with state.existing(root) as root:
        directory, manifest = identified(root, run_id)
        launch = latest_launch(directory)
        if not launch:
            return {"run_id": run_id, "lines": []}
        if recycled(directory):
            try:
                text = _log_file(directory, launch["container"]).read_text(errors="replace")
            except OSError as exc:
                raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the retained Live log is unavailable") from exc
            return {"run_id": run_id, "lines": text[-131072:].splitlines()[-tail:]}
        actual = inspect_runner(root, run_id, directory, manifest, launch)
        if actual is None:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the retained Live container is unavailable")
        result = host_runtime.docker("logs", "--tail", str(tail), actual["Id"])
        if result.returncode:
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the retained Live log is unavailable")
        return {"run_id": run_id, "lines": (result.stdout + result.stderr)[-131072:].splitlines()[-tail:]}
