"""The setup container's engine: first install and updates within a version line of a distribution machine
(docs/plans/product-distribution-20261208.zh.md §4.2, §4.3, §4.7, §4.8).

The entry container starts it in the background (`docker run -d --name trade-setup`, the fixed name being the lock
between Agent sessions) on the service image of the release it installs (§15.2, entry/server.py start_setup), with
that release's entry of the release list as a file (RELEASE: the images by digest, the revision, the version and its
line). So this code and its compose.yaml are the release's own and an update reads nothing from GitHub, and
`deploy.update` holds its rules:

- One definition owns the deployment: `$TRADE_DATA/deploy/<revision>/compose.yaml` with
  `images.env` and RELEASE beside it, and `current` naming the last one; every compose call names it, the env file
  `$TRADE_DATA/deploy/.env` (ENV) and the project `trade-ide`.
- One manager: a project whose containers were made from another env file, or data without a release this code
  installed, is refused, never taken over.
- Forward only: a release older than the installed one is refused. A later line ends the ledger in use and Paper's
  runs, so it moves only once the user confirmed this very release on the IDE's page (§4.4, CONFIRMED; refused with
  the page's link until then), as a new data generation (`deploy.update.Cutover`, resumed from its journal), which
  first stops and seals Paper's runs; the ledger's own line is checked by `deploy.update.Cutover`.
- Nothing moves while a replay runs, or Paper compares or has another operation under way. Within the line a move
  goes ahead around open Paper runs (`deploy.update.kept_running`, the owner's 「同线内升级不停运行」, #5290) while
  new runs start on the same runtime image; their containers are not the project's and are checked untouched after.
- A move ends by removing what nothing uses any more (`deploy.update.clean`), of this product's only: the machine may
  hold another project's volumes and images.
- A first install starts every service, with the ledger kept on this computer (TRADE_RESEARCH_ORIGIN=local,
  ledger/service.py LOCAL); market-import waits, healthy, until market_follow sets a range. Every move starts them all
  and makes the host directories they mount, without waiting on market-import's health (a long first round, or
  Binance refusing this host, keeps it starting for hours). A first install that failed after writing its release is
  resumed.
- The same release again only starts what stopped: nothing it runs changes, so nothing is checked for idleness.

It prints lines of JSON on stdout (`Progress`): the task's state as it starts, each step, and the whole state with how
it ended. The entry container answers from this log, which the ended container keeps (entry/docker_api.py `_ended`).
`check` runs the checks and changes nothing; it leaves out the ledger's own line, which needs the version's image
pulled (deploy.update Cutover), so a move still checks it. Standard library only, like the rest of deploy/.
"""

import argparse
from contextlib import redirect_stdout
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import shutil
import sys

from . import generation, release_list
from .durable import write_file
from .images import ARCHITECTURES, write_env
from .paper_host import profiles
from .release_host import identities, paper_runs
from .update import (LEDGER, PROJECT, Cutover, Docker, Refused, clean, compose, hashes, in_progress, kept_references,
                     kept_running, paper_busy, read_env, replays, runners, services, settle)

LOST = ("where that directory or what it held is gone, it is to be restored; its containers, and the volume that holds its "
        "ledger, are only the user's to remove")
RELEASE = "release.json"  # kept in each `$TRADE_DATA/deploy/<revision>/` (the container's --release)
KEYS = release_list.FIELDS[:-1]  # all but whether it was withdrawn
# Waited on; market-import starts with them, unwaited. live is among them: the IDE reads its socket (compose.yaml).
FIRST = ("ide", "ledger", "paper", "docker-api", "mcp", "docker-api-live", "live")
MARKET_IMPORT = "market-import"
LEDGER_SERVICE = "ledger"  # its compose service; LEDGER is its container
# README.md here; mcp's workspace, its temporary directory and the market range it writes too (compose.yaml), which
# dockerd would otherwise make as root. Made at every move, so an update makes those a later version mounts.
DIRECTORIES = ("dolt/paper", "ledgers", "dolt-backups", "dolthub", "market", "paper-tmp", "workspace", "remote",
               "market-scope", "mcp-tmp", "notice-requests",
               "notices", "live-admission")
WAIT_SECONDS = 1800
# The ledger's second backup location (compose.yaml TRADE_BACKUP_MEDIA, the IDE's "Add a backup location"): where a
# Mac mounts its disks, which Docker Desktop shares by default. This container cannot see the host's system: Docker
# Desktop with the data directory under /Users is a Mac. Elsewhere it stays unset (Linux after 0.9.0, plan §15.4), and
# the IDE says that no disk directory is shared.
MAC_MEDIA = "/Volumes"
# The user's confirmation of a move to a later line, which the IDE's page writes (ledger/running_page.py CONFIRMED) in
# the service directory, so the cutover archives it with the old ledger: {version, line, from_line, confirmed_at}.
CONFIRMED = Path("dolt") / "cutover-confirmed.json"

# The memory limits of the services whose need grows with the machine's work follow the engine's memory (#6183):
# each a share of it in whole STEPs, at least a fixed size (the ledger's: it held 1.9 GiB on a ledger of 2,700
# trials; mcp's and market-import's: what they had on every machine before). compose.yaml
# takes a limit from the user's own variable (TRADE_LEDGER_MEMORY, ...) when .env names one, else from the variable
# here, written at every move, so an engine that grew or shrank is followed at the next update. On FLOOR, the engine
# Docker Desktop gives a 32 GiB computer by default (half; the owner's 「32 GiB」, #6183), the three and mcp's proxy
# are limited to 11 GiB together, which leaves Docker's own 1 GiB (replay.room MARGIN) and an exploration's stage.
STEP = 256 * 2**20
LIMITS = {"TRADE_SIZED_LEDGER_MEMORY": (4, 2 * 2**30),  # variable: (the engine's memory divided by, at least)
          "TRADE_SIZED_MCP_MEMORY": (4, 4 * 2**30),
          "TRADE_SIZED_MARKET_IMPORT_MEMORY": (8, 3 * 2**30)}
FLOOR = 15 * 2**30  # a Docker Desktop engine set to 16 GiB reports about 15.6


def limits(memory_bytes: object) -> dict[str, str]:
    """The services' memory limits on an engine of `memory_bytes` (LIMITS), as .env values; none where the engine
    names no memory, so compose.yaml's own sizes hold."""
    if not isinstance(memory_bytes, int) or isinstance(memory_bytes, bool) or memory_bytes <= 0:
        return {}
    return {name: f"{max(least, memory_bytes // share // STEP * STEP) // 2**20}m"
            for name, (share, least) in LIMITS.items()}


def release_of(path: Path) -> dict:
    """The release a file holds, checked (release_in)."""
    try:
        return release_in(path.read_text(), str(path))
    except OSError as exc:
        raise Refused("RELEASE_UNREADABLE", f"{path} is not a release: {exc}") from exc


def release_in(text: str, source: str) -> dict:
    """The release `text` holds, checked: anything else would name what this code cannot vouch for."""
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise Refused("RELEASE_UNREADABLE", f"{source} is not a release: {exc}") from exc
    if not isinstance(value, dict) or set(value) != set(KEYS):
        raise Refused("RELEASE_UNREADABLE", f"{source} names {sorted(value) if isinstance(value, dict) else value}, "
                                            f"not {list(KEYS)}")
    try:
        release_list.parse(release_list.render([{**{key: value[key] for key in KEYS}, "withdrawn": False}]))
    except ValueError as exc:
        raise Refused("RELEASE_UNREADABLE", f"{source} is not a release: {exc}") from exc
    return value


class Progress:
    """A task's state, printed as lines of JSON: as it starts, each step, and whole as it ends."""

    def __init__(self, task: str, action: str, version: str):
        self.steps: list[dict] = []
        self.state: dict = {"task": task, "action": action, "version": version, "state": "running", "steps": self.steps,
                      "code": None, "message": None, "started_at": now(), "updated_at": now()}

    def write(self, line: dict | None = None) -> None:
        self.state["updated_at"] = now()
        print(json.dumps(line or (self.steps[-1] if self.steps else self.state)), flush=True)

    def step(self, name: str, **facts) -> None:
        self.steps.append({"step": name, **facts})
        self.write()

    def end(self, state: str, code: str | None = None, message: str | None = None) -> None:
        self.state.update(state=state, code=code, message=message)
        self.write(self.state)  # its last line, whole: the entry container's `prepare` reads it from the log


def clipped(text: str, limit: int = 2000) -> str:
    """`text` within `limit` characters: its start (what failed) and its end (a command's error follows its progress
    lines), joined by an ellipsis."""
    if len(text) <= limit:
        return text
    head = limit // 4
    return text[:head] + " … " + text[-(limit - head - 3):]


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def engine(docker: Docker) -> dict:
    """What the Docker engine is (§4.3): its CPU must be one the images are built for; and the memory limits its
    services get on it (limits), with a note where it is smaller than the supported floor."""
    info = json.loads(docker("info", "--format", "{{json .}}"))
    architecture = ARCHITECTURES.get(str(info.get("Architecture", "")).lower())
    if info.get("OSType") != "linux" or architecture is None:
        raise Refused("ENGINE_UNSUPPORTED", f"the Docker engine is {info.get('OSType')}/{info.get('Architecture')}; "
                                            "the images are built for linux/arm64 and linux/amd64")
    memory = info.get("MemTotal")
    small = isinstance(memory, int) and 0 < memory < FLOOR
    return {"architecture": architecture, "memory_bytes": memory, "cpus": info.get("NCPU"),
            "desktop": info.get("OperatingSystem") == "Docker Desktop", "limits": limits(memory),
            **({"note": f"the Docker engine has {memory / 2**30:.1f} GiB, under the smallest supported "
                        f"{FLOOR // 2**30} GiB (a 32 GiB computer at Docker Desktop's default share): the services' "
                        "limits together exceed it, and work may be killed for memory"} if small else {})}


def installed(data: Path) -> dict | None:
    """The release `current` names, None before a first install."""
    path = data / "deploy" / "current" / RELEASE
    return release_of(path) if path.exists() else None


def manager(docker: Docker, env: Path) -> dict[str, dict]:
    """The project's containers, refused when another env file made them: that deployment has its own manager."""
    ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}").split()
    others = sorted({labels.get("com.docker.compose.project.environment_file", "")
                     for labels in ((item["Config"]["Labels"] or {}) for item in docker.inspect("container", ids))}
                    - {str(env.resolve())})
    if others:
        raise Refused("NOT_MANAGED_HERE", f"the {PROJECT} services here were started from {', '.join(others) or 'no env file'}, "
                                          f"not {env}: composed by hand or by another manager, which nothing here "
                                          f"moves, or set up in another data directory, which is the one to give; {LOST}")
    return services(docker)


def confirm_link(env: Path, version: str) -> str:
    """The IDE's page where the user confirms a move to `version`'s line (§4.4), at the port the env file names."""
    port = (read_env(env) if env.exists() else {}).get("TRADE_IDE_PORT") or "8765"
    return f"http://127.0.0.1:{port}/?confirm=cutover&version={version}"


def confirmed(data: Path, release: dict, before: dict | None) -> bool:
    """Whether the user confirmed in the IDE the move from `before`'s line to this very release; any other
    confirmation, or one this code cannot read, confirms nothing."""
    try:
        value = json.loads((data / CONFIRMED).read_text())
    except (OSError, ValueError):
        return False
    return (before is not None and isinstance(value, dict) and value.get("version") == release["version"]
            and value.get("line") == release["line"] and value.get("from_line") == before["line"])


def direction(before: dict | None, release: dict, finished: bool = True, confirmed: bool = False,
              crossed: dict | None = None) -> str:
    """"first", "same" (nothing to move but what is stopped) or "update"; anything else is refused. A first install
    that did not finish (`finished` False) installed nothing: any release of its line may take it on. A later line
    is the user's move: `confirmed` in the IDE (or a cutover under way), it is an update; from `crossed`'s line where a
    cutover to it ended before `current` moved."""
    if before is None:
        return "first"
    if (generation.parse(before["version"]) > generation.parse(release["version"])
            and (finished or before["line"] != release["line"])):
        raise Refused("NEWER_INSTALLED", f"version {before['version']} is installed here, newer than "
                                         f"{release['version']}; nothing moves back: a later release moves it on")
    if before["line"] != release["line"] and not confirmed:
        raise Refused("CONFIRM_IN_IDE", f"version {release['version']} starts line {release['line']}, which ends the "
                                        f"ledger of line {(crossed or before)['line']} in use and Paper's runs; that is "
                                        "the user's to confirm in the IDE")
    return "same" if before["revision"] == release["revision"] else "update"


def ready(docker: Docker, running: dict[str, dict]) -> bool:
    """Whether the ledger runs and is healthy, so its line can be read: a hung one keeps running, unhealthy."""
    if running.get(LEDGER_SERVICE, {}).get("state") != "running":
        return False
    return docker("inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}",
                  LEDGER, check=False).strip() in ("", "healthy")


def written(data: Path) -> list[dict]:
    """The releases a session wrote under deploy/; a damaged release directory names nothing."""
    found = []
    for path in (data / "deploy").glob(f"*/{RELEASE}"):
        try:
            found.append(release_of(path))
        except Refused:
            continue
    return found


def attempted(data: Path) -> dict | None:
    """The newest release a first install wrote and did not finish (no `current`), None when there is none."""
    return max(written(data), key=lambda value: generation.parse(value["version"]), default=None)


def unfinished(data: Path, env: Path, before: dict) -> dict | None:
    """The release of this line whose images the env file names when that is not the installed one: an update that
    wrote the env file and its definition, its checks passed, and did not finish."""
    named = read_env(env) if env.exists() else {}
    if all(named.get(key) == before[key] for key in KEYS[3:]):
        return None
    for path in sorted((data / "deploy").glob(f"*/{RELEASE}")):
        try:
            found = release_of(path)
        except Refused:  # a damaged release directory is not the one the env file names
            continue
        if found["line"] == before["line"] and all(named.get(key) == found[key] for key in KEYS[3:]):
            return found
    return None


def idle(docker: Docker, runtime: str | None, data: Path | None = None, ends: bool = False) -> bool:
    """Nothing a move would interrupt: a comparison, another Paper operation, a replay; and Paper's open runs, unless
    they can keep running through a move within the ledger's line to a release of runtime image `runtime`
    (update.kept_running; None: no such move), or the move `ends` them: a cutover the user confirmed, which stops and
    seals them before its journal (Cutover.seal_paper). Whether runs keep running. With `data`, right before the
    move, Paper's lifecycle lock is taken and released first, so a run admitted before is among those listed."""
    if data:
        try:
            settle(docker, profiles(docker("inspect", "--format", "{{.Config.User}}", LEDGER).strip(), data))
        except RuntimeError as error:  # a lock held past its wait
            raise Refused("BUSY", f"not idle ({error}); prepare again once they end") from error
    open_runs = runners(docker)
    waits = [work for work in paper_busy(docker) if work not in open_runs] + replays(docker)
    held = None  # why open runs cannot go on: unlike the rest, one without an end never clears by itself
    try:
        if open_runs and not ends:
            held = "it leaves the ledger's line" if runtime is None else kept_running(docker, runtime)
    except RuntimeError as error:  # a controller that names no runtime image
        held = str(error)
    if (operation := in_progress(docker, ends)) is not None:
        waits.append(operation)
    refused = [f"not idle ({', '.join(waits)}); prepare again once they end"] if waits else []
    if held is not None:
        refused.append(f"Paper runs cannot keep running through this update ({', '.join(open_runs)}): {held}; ask the "
                       "user to stop them on the Paper page (a run with no end runs until stopped), then prepare again")
    if refused:
        raise Refused("BUSY", ". Also, ".join(refused))
    return bool(open_runs) and not ends


def volumes(docker: Docker) -> set[str]:
    """The volumes the project's containers mount."""
    ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}").split()
    return {mount["Name"] for item in docker.inspect("container", ids) for mount in item.get("Mounts") or []
            if mount.get("Type") == "volume"}


def media(named: dict, data: Path, desktop: bool) -> dict:
    """On a Mac, its disks as the backup location's choices, unless the env file names one already."""
    mac = desktop and data.is_relative_to("/Users")
    return {"TRADE_BACKUP_MEDIA": MAC_MEDIA} if mac and "TRADE_BACKUP_MEDIA" not in named else {}


def first_env(env: Path, data: Path, desktop: bool) -> None:
    """The env file of a first install: the data directory, its owner as the services' user, the ledger kept here,
    and the backup location's choices (media); a value already named is kept."""
    owner = data.stat()
    named = read_env(env) if env.exists() else {}
    env.parent.mkdir(exist_ok=True)
    write_env(env, {"TRADE_UID": str(owner.st_uid), "TRADE_GID": str(owner.st_gid), "TRADE_DATA": str(data),
                    **({} if named.get("TRADE_RESEARCH_ORIGIN") else {"TRADE_RESEARCH_ORIGIN": generation.LOCAL}),
                    **media(named, data, desktop)})


def prepare(docker: Docker, data: Path, release: dict, definition: str, progress: Progress, check: bool) -> str:
    """Install or update to `release`; what it did ("first", "update", "same"), or with `check` what it would do."""
    env = data / "deploy" / ".env"
    machine = engine(docker)
    progress.step("engine", **machine)
    usage = shutil.disk_usage(data)
    progress.step("disk", free_bytes=usage.free)
    running = manager(docker, env)
    # The release things are moved from: `current`'s, else that of a first install that did not finish (it wrote its
    # release, then failed), which this session resumes when it is this release and moves on from like an installed
    # one otherwise: forward only, within its line, after this release's own ledger checks.
    finished = installed(data)
    pointer = data / "deploy" / "current"
    before = finished or (None if pointer.exists() else attempted(data))  # not over a `current` that names none
    made: list[Cutover] = []

    def cutover_of() -> Cutover:  # one for the session: its checks keep what it read for the move
        made[:] = made or [Cutover(docker, env, data, release["revision"], release["TRADE_SERVICE_IMAGE"],
                                   agreed=lambda: still())]
        return made[0]
    try:
        # A cutover an earlier update began goes on: its archive took the confirmation with the old ledger.
        pending = cutover_of().pending() if finished and finished["line"] != release["line"] else None
    except RuntimeError as refused:
        raise Refused("LEDGER_UNCHECKED", str(refused)) from refused
    # A release of a later line than `current`'s is written only after a confirmed cutover's checks passed: with no
    # journal left, that cutover ended before `current` moved (its archive took the confirmation), and the ledger is
    # of that line already (`crossed`, its newest such release): any release of it goes on from there; a further line
    # is the user's move from that line, confirmed in the IDE that runs on it, its ledger read on that release's
    # definition.
    ended = not (data / "deploy" / generation.JOURNAL).exists()  # read whatever this release's line (pending)
    crossed = max((value for value in written(data) if finished is not None and ended
                   and value["line"] != finished["line"]
                   and generation.parse(value["version"]) > generation.parse(finished["version"])),
                  key=lambda value: generation.parse(value["version"]), default=None)
    moved = crossed is not None and crossed["line"] == release["line"]

    def still() -> bool:  # the user's confirmation, which alone lets a cutover end Paper's runs; read as it stands
        return confirmed(data, release, before if moved else crossed or before)
    agreed = pending is not None or moved or still()
    try:
        how = direction(before, release, finished is not None, agreed, crossed)
    except Refused as refused:
        if refused.code == "CONFIRM_IN_IDE":
            raise Refused(refused.code, f"{refused}: {confirm_link(env, release['version'])}") from None
        raise
    if how == "same" and not (data / "deploy" / "current").exists():
        how = "first"  # this very release's first install, resumed
    if before is None and (running or pointer.exists() or (data / "dolt" / "service.json").exists()):
        # Containers from this env file, or a ledger's data, with no release written: not this code's to take over.
        raise Refused("NOT_MANAGED_HERE", f"{data} holds {PROJECT} containers, a definition or a ledger, but {pointer} "
                                          "names no release the setup container installed" +
                      (f": an earlier deployment's containers are still here; {LOST}" if running else ""))
    values = {key: release[key] for key in KEYS[3:]}
    if how == "same":
        assert before is not None  # direction() names "same" only from a release
        # Only what stopped starts again; images in the env file other than `current`'s, or a service on another
        # definition, are an update another session did not finish (a newer release than `current`, which writes the
        # env file before it moves anything): moving them back here would be the backward move refused above.
        named = read_env(env) if env.exists() else {}
        images = sorted(key for key in KEYS[3:] if named.get(key) != release[key])
        current = hashes(docker, compose(env, data / "deploy" / before["revision"] / "compose.yaml"))
        moved = sorted(name for name, item in running.items() if name in current and item["hash"] != current[name])
        if images or moved:
            found = [*([f"the env file names other {', '.join(images)} than version {release['version']}"]
                       if images else []),
                     *([f"{', '.join(moved)} run another definition than version {release['version']}'s"]
                       if moved else [])]
            newer = unfinished(data, env, before)
            raise Refused("UPDATE_UNFINISHED", f"{'; '.join(found)}: an update from a newer session"
                                               f"{f' (version {newer['version']})' if newer else ''} did not finish; "
                                               "nothing moves back: a later release moves it on")
    if how == "update" and not check:
        # The images first, before the checks, so the move follows them closely; nothing is written yet.
        progress.step("pull", images=sorted(values.values()))
        for image in values.values():
            docker("pull", "--quiet", image)
    target = data / "deploy" / release["revision"]
    stopped = unfinished(data, env, before) if how == "update" and before is not None else None
    if stopped is not None and generation.parse(stopped["version"]) > generation.parse(release["version"]):
        raise Refused("UPDATE_UNFINISHED", f"an update to version {stopped['version']}, newer than this session's "
                                           f"{release['version']}, did not finish; nothing moves back: the next "
                                           f"release after {stopped['version']} moves it on")
    # An update of this very release that stopped after it wrote the env file, say on a ledger that did not start on
    # its definition, goes on from there: it starts nothing first, and checks the ledger only if it runs healthy. A
    # later release reads the ledger where it is, on the definition the env file names (the unfinished update's, else
    # the installed one): nothing moves back, and its own checks run on the ledger as it stands.
    resumed_update = stopped is not None and stopped == release
    moving = how == "update" or (how == "first" and bool(running))  # resumed, it may meet moved services
    # Only a move within the ledger's line keeps Paper's runs; a cutover ends them while the confirmation stands.
    within = pending is None and (before is None or (crossed or before)["line"] == release["line"])
    runtime = release["TRADE_RUNTIME_IMAGE"] if within else None
    if moving:
        idle(docker, runtime, ends=not within and still())
    unread = False  # a ledger that does not start as it stands: moved on from without reading it
    journal = pending
    if how == "update" and pending is None:  # a pending cutover goes on from its journal
        assert before is not None  # an update has an installed release
        named = stopped or crossed or before
        if moved:
            # The ledger is of the new line already: read by this release's code where it runs healthy, never started
            # on the earlier line's definition, and moved forward from otherwise, as within a line.
            unread = not ready(docker, running)
        elif resumed_update or (LEDGER_SERVICE not in running and not (data / "dolt" / "service.json").exists()):
            # Nothing to start in order to read: the resumed update's own ledger as it is, or no ledger at all (its
            # first start is this release's own, below).
            unread = resumed_update and not ready(docker, running)
        elif not check and not ready(docker, running):
            progress.step("start", services=[LEDGER_SERVICE], definition=named["version"])
            docker(*compose(env, data / "deploy" / named["revision"] / "compose.yaml"),
                   "up", "-d", "--wait", "--wait-timeout", str(WAIT_SECONDS), LEDGER_SERVICE, check=False)
            running = services(docker)
            if not ready(docker, running) and before["line"] != release["line"]:
                raise Refused("LEDGER_UNCHECKED", f"the ledger does not start healthy on version {named['version']}'s "
                                                  "definition: a move to a later line needs its line read; its log "
                                                  "says why")
            if not ready(docker, running):
                # A ledger that does not start as it stands cannot be read, and refusing would hold the machine on a
                # broken version for good, every later one refused alike. This release is of the same line
                # (direction), so it reads the same schema generation (a change needs a new line): it moves forward,
                # and its own ledger starts or says why.
                unread = True
                progress.step("ledger", state=running.get(LEDGER_SERVICE, {}).get("state"),
                              note=f"does not start healthy on version {named['version']}'s definition; moving forward "
                                   f"to {release['version']} without reading its line")
        if not check and not unread:
            # The ledger's own line, read by the version's own code: the version check above only compared releases.
            cutover = cutover_of()
            try:
                with redirect_stdout(sys.stderr):  # its own lines; stdout is this task's JSON
                    databases, placed = cutover.assess(running)
                    agreed = still()  # the user may have taken it back while the ledger was read
                    if placed == "cutover" and agreed:  # its checks before it writes anything; its journal
                        idle(docker, None, ends=True)  # whatever the releases' lines said
                        journal = cutover.begin(databases)
            except Refused:
                raise
            except RuntimeError as refused:  # its refusals (a ledger with data but no container, for one)
                raise Refused("LEDGER_UNCHECKED", str(refused)) from refused
            if placed == "cutover" and not agreed:
                raise Refused("CONFIRM_IN_IDE", f"the ledger in use is of an earlier line than {release['line']}; "
                                                "moving to it is the user's to confirm in the IDE: "
                                                f"{confirm_link(env, release['version'])}")
    ledger = running.get(LEDGER_SERVICE, {}).get("state")
    progress.step("plan", action=how, installed=None if before is None else before["version"],
                  version=release["version"], **({"resumed": True} if resumed_update else {}),
                  **({"ledger": f"{ledger or 'missing'}: started first, as the env file names it"}
                     if check and how == "update" and not resumed_update and ledger != "running" else {}))
    if check:
        return how
    # Asked again right before the move: reading the ledger took a while. A cutover asked before its journal. The lock
    # is the ledger's, so one that does not run healthy has none to take.
    kept = moving and journal is None and idle(docker, runtime, data if ready(docker, services(docker)) else None)
    runs = identities(docker, paper_runs(docker)) if kept else {}
    owned = volumes(docker) if moving else set()
    if how == "first":
        first_env(env, data, machine["desktop"])
    for name in DIRECTORIES:  # as the data directory's owner, the user this container runs as
        (data / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    write_file(target / "compose.yaml", definition)
    write_file(target / "images.env", "".join(f"{key}={value}\n" for key, value in values.items()))
    write_file(target / RELEASE, json.dumps(release) + "\n")
    write_env(env, {**values, **machine["limits"]})
    base = compose(env, target / "compose.yaml")  # mcp serves the entry container's research tools
    if journal is not None:  # a new data generation (deploy.update Cutover): the old ledger archived, the new started
        progress.step("cutover", line=journal["line"], archive=journal["archive"])
        try:
            with redirect_stdout(sys.stderr):
                cutover_of().run(journal, base)
        except Refused:  # Paper's runs, before anything stopped: it says which
            raise
        except RuntimeError as refused:  # the next session resumes it from its journal
            raise Refused("CUTOVER_FAILED", str(refused)) from refused
    # market-import from the first install too: with no range it waits, healthy, for market_follow's (§4.5); its
    # health is not waited on, since a long first round, or Binance refusing this host, keeps it starting for hours.
    later = [MARKET_IMPORT]
    names = [*FIRST, *later]
    progress.step("pull", services=names)
    docker(*base, "pull", "--quiet", *names)
    progress.step("start", services=names)
    docker(*base, "up", "-d", "--wait", "--wait-timeout", str(WAIT_SECONDS), *FIRST)
    docker(*base, "up", "-d", "--no-deps", *later)
    # One gone is a run that ended meanwhile (its seal removes it); compose never touches a container not its own.
    now_running = identities(docker, paper_runs(docker)) if kept else {}
    changed = sorted(name for name, identity in runs.items() if now_running.get(name) not in (None, identity))
    if changed:
        raise Refused("SERVICES_FAILED", f"Paper run containers changed during the update: {', '.join(changed)}; see "
                                         "the Paper page")
    after, wanted = services(docker), hashes(docker, base)
    stale = [name for name in names if name not in wanted or after.get(name, {}).get("hash") != wanted[name]
             or after[name]["state"] != "running"]
    if stale:
        raise Refused("SERVICES_FAILED", f"{', '.join(stale)} did not take the definition {target / 'compose.yaml'}")
    health = docker("inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", LEDGER).strip()
    if health not in ("", "healthy"):
        raise Refused("SERVICES_FAILED", f"the ledger is {health} after the wait; its log says why")
    staged = data / "deploy" / "current.pending"
    staged.unlink(missing_ok=True)
    staged.symlink_to(release["revision"])
    os.replace(staged, data / "deploy" / "current")
    if moving:
        try:
            progress.step("clean", removed=clean(docker, kept_references(docker, base, values), datetime.now(UTC), owned))
        except RuntimeError as error:  # the release is installed: the next move cleans again
            progress.step("clean", note=clipped(str(error)))
    progress.step("ready", version=release["version"])
    return how


def main(argv: list[str] | None = None, docker: Docker | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check"))
    parser.add_argument("--data", required=True, type=Path, help="TRADE_DATA, mounted at its own path")
    parser.add_argument("--task", required=True, help="the task id its state carries")
    here = Path(__file__).resolve().parent
    parser.add_argument("--release", required=True, help="the release to install, as JSON: a release list entry "
                        "without `withdrawn` (deploy/release-list.md); an argument, since the container's root is "
                        "read-only")
    parser.add_argument("--definition", type=Path, default=here / "compose.yaml", help="its compose.yaml")
    args = parser.parse_args(argv)
    data = args.data.resolve()
    if not data.is_dir():
        raise SystemExit(f"{data} is not a directory")
    try:
        release = release_in(args.release, "--release")
    except Refused as refused:
        unreadable = Progress(args.task, args.action, "unknown")
        unreadable.end("refused", refused.code, str(refused))
        return 2
    progress = Progress(args.task, args.action, release["version"])
    try:
        progress.write()
        how = prepare(docker or Docker(), data, release, args.definition.read_text(), progress, args.action == "check")
    except Refused as refused:
        progress.end("refused", refused.code, str(refused))
        return 2
    except Exception as error:
        progress.end("failed", "SETUP_FAILED", clipped(f"{type(error).__name__}: {error}"))
        return 1
    progress.end("done", message=how)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
