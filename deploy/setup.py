"""The setup container's engine: first install and updates within a version line of a distribution machine
(docs/plans/product-distribution-20261208.zh.md §4.2, §4.3, §4.7, §4.8).

The entry container starts it in the background (`docker run -d --name trade-setup`, the fixed name being the lock
between Agent sessions) on the service image of the release it installs (§15.2, entry/server.py start_setup), with
that release's entry of the release list as a file (RELEASE: the images by digest, the revision, the version and its
line). So this code and its compose.yaml are the release's own and an update reads nothing from GitHub, and
`deploy.update` holds its rules:

- One definition owns the deployment: `$TRADE_DATA/deploy/<revision>/compose.yaml` with RELEASE beside it, and `current`
  naming the last one installed; every compose call names it, the env file `$TRADE_DATA/deploy/.env` and the project
  `atelier` (names.py; a 0.9 deployment's, `trade-ide`, until its cutover).
- One manager: a project whose containers were made from another env file, or data without a release this code
  installed, is refused, never taken over.
- A move starts from the release things stand on (`standing`): the one the env file names, `current`'s unless a move
  did not finish, which the next session goes on from. A cutover that did not end is finished by any release of its
  line; until its archive exists, a release of another line may move instead, as if it had not begun.
- Forward only (`direction`): an older release is refused. A later line ends the ledger in use and Paper's runs, so it
  moves only once the user confirmed this very release on the IDE's page (§4.4, CONFIRMED; refused with the page's link
  until then), as a new data generation (`deploy.update.Cutover`, resumed from its journal), which first stops and
  seals Paper's runs and checks the ledger's own line.
- Nothing moves while a replay runs, or Paper compares or has another operation under way (`idle`). Within the line a
  move goes ahead around open Paper runs (`deploy.update.kept_running`, the owner's 「同线内升级不停运行」, #5290), each
  on the runtime image it started on; their containers are not the project's and are checked untouched after.
- A move ends by removing what nothing uses any more (`deploy.update.clean`), of this product's only.
- A first install starts every service, with the ledger kept on this computer (TRADE_RESEARCH_ORIGIN=local,
  ledger/service.py LOCAL). Every move starts them all and makes the host directories they mount, without waiting on
  market-import's health (a long first round, or Binance refusing this host, keeps it starting for hours).
- The same release again only starts what stopped: nothing it runs changes, so nothing is checked for idleness.

It prints lines of JSON on stdout (`Progress`): the task's state as it starts, each step, and the whole state with how
it ended. The entry container answers from this log, which the ended container keeps (entry/docker_api.py `_ended`).
`check` runs the checks and changes nothing; it leaves out the ledger's own line, which needs the version's image
pulled (deploy.update Cutover), so a move still checks it. Standard library only, like the rest of deploy/.
"""

import argparse
from contextlib import redirect_stdout, suppress
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import tempfile

from . import generation, release_list
from .durable import write_file
from .images import ARCHITECTURES, write_env
from .names import EARLIER, PROJECT, container, in_place, volume
from .paper_host import profiles
from .release_host import identities, paper_runs
from .update import (EARLIER_REMEDY, MARKET_IMPORT, Cutover, Docker, Refused, clean, compose, containers, hashes,
                     in_progress, kept_references, kept_running, ledger_health, left, only_by_cutover, paper_busy,
                     read_env, replays, runners, services, settle, start_ledger)

LOST = ("where that directory or what it held is gone, it is to be restored; its containers, and the volume that holds its "
        "ledger, are only the user's to remove")
RELEASE = "release.json"  # kept in each `$TRADE_DATA/deploy/<revision>/` (the container's --release)
KEYS = release_list.FIELDS[:-1]  # all but whether it was withdrawn
IMAGES = tuple(release_list.IMAGES)  # those the env file names
LEDGER_SERVICE = "ledger"  # its compose service
FOLLOWS = "TRADE_ENTRY_FOLLOWS"  # an entry that finds the services under any name sets it (entry/docker_api.py)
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
                      "line": None, "code": None, "message": None, "started_at": now(), "updated_at": now()}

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


def deployed(docker: Docker, project: str) -> list[dict]:
    """The containers of the `project` in place, and of PROJECT too while a cutover between them is under way."""
    return [item for name in dict.fromkeys((project, PROJECT)) for item in containers(docker, name)]


def manager(docker: Docker, env: Path, project: str) -> dict[str, dict]:
    """The containers of the `project` in place, refused when another env file made them: that deployment has its own
    manager."""
    others = sorted({(item["Config"]["Labels"] or {}).get("com.docker.compose.project.environment_file", "")
                     for item in deployed(docker, project)}
                    - {str(env.resolve())})
    if others:
        raise Refused("NOT_MANAGED_HERE", f"the {project} services here were started from {', '.join(others) or 'no env file'}, "
                                          f"not {env}: composed by hand or by another manager, which nothing here "
                                          f"moves, or set up in another data directory, which is the one to give; {LOST}")
    return services(docker, project)


def renamed(docker: Docker, project: str) -> bool:
    """Give the services the container names back that an interrupted `compose up` left changed; whether it did. Compose
    replaces a container by one created as `<old id>_<name>`, renamed once the old one is removed, and never renames one
    it finds later (#6389); this code and the entry container find the services by name. One whose name the old
    container still has was never started: it goes, for `up` to make it again."""
    names = {item["Name"].lstrip("/"): item["State"]["Status"] for item in deployed(docker, project)}
    left = [(name, name.partition("_")[2]) for name in names
            if name.partition("_")[2].startswith((f"{project}-", f"{PROJECT}-"))]
    for name, own in sorted(left, key=lambda pair: names[pair[0]] == "created"):  # one that ran before one that did not
        if own not in names:
            docker("rename", name, own)
            names[own] = names[name]
        elif names[name] == "created":
            docker("rm", name)
    return bool(left)


def confirm_link(env: Path, version: str) -> str:
    """The IDE's page where the user confirms a move to `version`'s line (§4.4), at the port the env file names."""
    port = (read_env(env) if env.exists() else {}).get("TRADE_IDE_PORT") or "8765"
    return f"http://127.0.0.1:{port}/?confirm=cutover&version={version}"


def confirmed(data: Path, release: dict, stands: dict | None, version: bool = True) -> bool:
    """Whether the user confirmed in the IDE the move from `stands`'s line to this very release, or, without `version`,
    to any of its line; any other confirmation, or one this code cannot read, confirms nothing."""
    try:
        value = json.loads((data / CONFIRMED).read_text())
    except (OSError, ValueError):
        return False
    return (stands is not None and isinstance(value, dict)
            and (not version or value.get("version") == release["version"])
            and value.get("line") == release["line"] and value.get("from_line") == stands["line"])


def direction(finished: dict | None, stands: dict | None, release: dict, agreed: bool) -> str:
    """"first", "same" (nothing to move but what is stopped) or "update"; anything else is refused. `finished` is the
    installed release (`current`), `stands` the one things stand on (`standing`): newer than `finished` where a move did
    not finish. Without `finished` nothing was installed, so any release of `stands`'s line may take it on. A later line
    is the user's move: `agreed`, it is an update."""
    if stands is None:
        return "first"

    def newer(held: dict) -> bool:
        return generation.parse(held["version"]) > generation.parse(release["version"])
    held = finished or stands
    if newer(held) and (finished is not None or held["line"] != release["line"]):
        raise Refused("NEWER_INSTALLED", f"version {held['version']} is installed here, newer than "
                                         f"{release['version']}; nothing moves back: a later release moves it on")
    if finished is not None and newer(stands):
        raise Refused("UPDATE_UNFINISHED", f"an update to version {stands['version']}, newer than this session's "
                                           f"{release['version']}, did not finish; nothing moves back: the next "
                                           f"release after {stands['version']} moves it on")
    if stands["line"] != release["line"] and not agreed:
        raise Refused("CONFIRM_IN_IDE", f"version {release['version']} starts line {release['line']}, which ends the "
                                        f"ledger of line {stands['line']} in use and Paper's runs; that is the user's to "
                                        "confirm in the IDE")
    if finished is None:
        return "first" if stands["revision"] == release["revision"] else "update"
    return "same" if finished["revision"] == release["revision"] else "update"


def ready(docker: Docker, running: dict[str, dict], project: str) -> bool:
    """Whether the ledger runs and is healthy, so its line can be read: a hung one keeps running, unhealthy."""
    return (running.get(LEDGER_SERVICE, {}).get("state") == "running"
            and ledger_health(docker, False, container(LEDGER_SERVICE, project)) in ("", "healthy"))


def standing(data: Path, env: Path) -> dict | None:
    """The release things stand on, None when no session wrote one under deploy/ (a damaged release directory is not
    one): what runs, or starts next, is on its definition, and the ledger is of its line. It is the one whose images
    the env file names, which a move writes before it starts anything and a cutover only once the old ledger is
    archived. Where the env file names none of them, it is the newest."""
    return max(written(data), key=lambda found: (names(env, found), generation.parse(found["version"])), default=None)


def written(data: Path) -> list[dict]:
    """The releases sessions wrote under deploy/."""
    found = []
    for path in (data / "deploy").glob(f"*/{RELEASE}"):
        with suppress(Refused):
            found.append(release_of(path))
    return found


def names(env: Path, release: dict) -> bool:
    """Whether the env file names `release`'s images."""
    named = read_env(env) if env.exists() else {}
    return all(named.get(key) == release[key] for key in IMAGES)


def idle(docker: Docker, project: str, within: bool, data: Path | None = None, ends: bool = False) -> bool:
    """Nothing a move would interrupt: a comparison, another Paper operation, a replay; and Paper's open runs, unless
    they can keep running through a move `within` the ledger's line (update.kept_running), or the move `ends` them: a
    cutover the user confirmed, which stops and seals them before its journal (Cutover.seal_paper). Whether runs keep
    running. With `data`, right before the move, Paper's lifecycle lock is taken and released first, so a run admitted
    before is among those listed."""
    if data:
        try:
            user = docker("inspect", "--format", "{{.Config.User}}", container(LEDGER_SERVICE, project)).strip()
            settle(docker, profiles(user, data, project), project)
        except RuntimeError as error:  # a lock held past its wait
            raise Refused("BUSY", f"not idle ({error}); prepare again once they end") from error
    open_runs = runners(docker)
    waits = [work for work in paper_busy(docker, project) if work not in open_runs] + replays(docker)
    held = None  # why open runs cannot go on: one without an end never clears by itself
    try:
        if open_runs and not ends:
            held = kept_running(docker) if within else "it leaves the ledger's line"
    except RuntimeError as error:  # Docker's failure, which another try may not meet: no run to stop for it
        waits.append(str(error))
    if (operation := in_progress(docker, project, ends)) is not None:
        waits.append(operation)
    refused = [f"not idle ({', '.join(waits)}); prepare again once they end"] if waits else []
    if held is not None:
        refused.append(f"Paper runs cannot keep running through this update ({', '.join(open_runs)}): {held}; ask the "
                       "user to stop them on the Paper page (a run with no end runs until stopped), then prepare again")
    if refused:
        raise Refused("BUSY", ". Also, ".join(refused))
    return bool(open_runs) and not ends


def volumes(docker: Docker, project: str) -> set[str]:
    """The volumes the project's containers mount."""
    return {mount["Name"] for item in containers(docker, project) for mount in item.get("Mounts") or []
            if mount.get("Type") == "volume"}


def media(named: dict, data: Path, desktop: bool) -> dict:
    """On a Mac, its disks as the backup location's choices, unless the env file names one already."""
    mac = desktop and data.is_relative_to("/Users")
    return {"TRADE_BACKUP_MEDIA": MAC_MEDIA} if mac and "TRADE_BACKUP_MEDIA" not in named else {}


def first_env(env: Path, data: Path, desktop: bool) -> dict:
    """What a first install's env file names beside the images: the data directory, its owner as the services' user, the
    ledger kept here, and the backup location's choices (media); a value already named is kept."""
    owner = data.stat()
    named = read_env(env) if env.exists() else {}
    return {"TRADE_UID": str(owner.st_uid), "TRADE_GID": str(owner.st_gid), "TRADE_DATA": str(data),
            "TRADE_RESEARCH_ORIGIN": named.get("TRADE_RESEARCH_ORIGIN") or generation.LOCAL, **media(named, data, desktop)}


def defined(docker: Docker, env: Path, values: dict, definition: Path, data: Path) -> tuple[list[str], list[Path]]:
    """The services of `definition` and the directories under `data` they mount, each after its parent, once the env file
    names `values`: asked with a copy of it, so a definition Compose refuses stops the move before it writes anything."""
    with tempfile.TemporaryDirectory() as scratch:
        named = Path(scratch) / ".env"
        named.write_text(env.read_text() if env.exists() else "")
        write_env(named, values)
        found = json.loads(docker(*compose(named, definition), "config", "--format", "json"))["services"]
    sources = {Path(mount["source"].replace("$$", "$"))  # as Compose prints a `$`
               for service in found.values() for mount in service.get("volumes", []) if mount["type"] == "bind"}
    return sorted(found), sorted(path for path in sources if data in path.parents)


def prepare(docker: Docker, data: Path, release: dict, definition: Path, progress: Progress, check: bool) -> str:
    """Install or update to `release`; what it did ("first", "update", "same"), or with `check` what it would do."""
    env = data / "deploy" / ".env"
    machine = engine(docker)
    progress.step("engine", **machine)
    usage = shutil.disk_usage(data)
    progress.step("disk", free_bytes=usage.free)
    project = in_place(docker)
    running = manager(docker, env, project)
    if not check and renamed(docker, project):
        running = services(docker, project)
    pointer = data / "deploy" / "current"
    finished = installed(data)
    try:
        journal = left(data)
    except RuntimeError as refused:
        raise Refused("LEDGER_UNCHECKED", str(refused)) from refused
    there = running or pointer.exists() or (data / "dolt" / "service.json").exists()
    # A `current` that names no release is not this code's to go on from, whatever else is written.
    stands = standing(data, env) if there and (finished or not pointer.exists()) else None
    unarchived = journal if journal and not (data / generation.ARCHIVE / journal["archive"]).exists() else None
    # Up to 0.10.0 a cutover named its images before its archive: the newest release before it is put back. It goes with
    # the move from EARLIER (names.py), the last one such a version made.
    if unarchived and stands is not None and stands["line"] == unarchived["line"]:
        stands = max((found for found in written(data)
                      if generation.order(found["line"]) < generation.order(unarchived["line"])),
                     key=lambda found: generation.parse(found["version"]), default=None)
        if stands and not check:
            write_env(env, {key: stands[key] for key in IMAGES})
    if there and stands is None:
        raise Refused("NOT_MANAGED_HERE", f"{data} holds {project} containers, a definition or a ledger, but {pointer} "
                                          "names no release the setup container installed" +
                      (f": an earlier deployment's containers are still here; {LOST}" if running else ""))

    def agreed() -> bool:  # the user's confirmation, which alone lets a cutover end Paper's runs; read as it stands
        return confirmed(data, release, stands)
    cutover = Cutover(docker, env, data, release["revision"], release["TRADE_SERVICE_IMAGE"], agreed=agreed, project=project,
                      note=lambda text: progress.step("looks", note=text))  # its other lines stay in the container's log
    if unarchived and (unarchived["line"] != release["line"] or not confirmed(data, release, stands, version=False)):
        # Nothing is archived yet, so the earlier line goes on as it stood: a release of another line moves as if that
        # cutover had not begun, and so does any once the user took the confirmation back.
        journal = None
    # The line whose releases go on here: all that names it to the entry while the services are down.
    progress.state["line"] = stands and (journal or (release if agreed() else stands))["line"]
    try:
        # A cutover that is left is finished from its step by any release of its line, and by no other (pending refuses
        # it): nothing of that line is installed until its ledger answers. The archive took the confirmation with it.
        journal = journal and cutover.pending()
        how = "update" if journal else direction(finished, stands, release, agreed())
    except Refused as refused:
        if refused.code == "CONFIRM_IN_IDE":
            raise Refused(refused.code, f"{refused}: {confirm_link(env, release['version'])}") from None
        raise
    except RuntimeError as refused:
        raise Refused("LEDGER_UNCHECKED", str(refused)) from refused
    values = {key: release[key] for key in IMAGES}
    if how == "same":
        # Only what stopped starts again: images in the env file that no release here has, or a service on another
        # definition, were not moved by this code or not to their end, and moving them back is refused as above.
        named = read_env(env) if env.exists() else {}
        images = sorted(key for key in IMAGES if named.get(key) != release[key])
        current = hashes(docker, compose(env, data / "deploy" / release["revision"] / "compose.yaml"))
        moved = sorted(name for name, item in running.items() if name in current and item["hash"] != current[name])
        # One made from this release's file or an earlier one's: no newer session moved it, so the env file was edited.
        known = {found["revision"] for found in written(data)
                 if generation.parse(found["version"]) <= generation.parse(release["version"])}
        if images or project != PROJECT and moved or any(Path(running[name]["definition"]).resolve().parent.name not in known for name in moved):
            found = [*([f"the env file names other {', '.join(images)} than version {release['version']}"]
                       if images else []),
                     *([f"{', '.join(moved)} run another definition than version {release['version']}'s"]
                       if moved else [])]
            raise Refused("UPDATE_UNFINISHED", f"{'; '.join(found)}: an update from a newer session did not finish; "
                                               "nothing moves back: a later release moves it on")
        by = data.stat()
        fixed = {"TRADE_DATA": str(data), "TRADE_UID": str(by.st_uid), "TRADE_GID": str(by.st_gid)}
        if moved and any(named.get(key) != value for key, value in fixed.items()):
            raise Refused("SETTINGS_CHANGED", f"{env} must name {', '.join(f'{k}={v}' for k, v in fixed.items())}, the data "
                                              "directory and its owner. Nothing was changed; put them back: an edit "
                                              "moves no data and gives it to no other user")
        if moved:
            again = shlex.join(["docker", *compose(env, data / "deploy" / release["revision"] / "compose.yaml"),
                                "up", "-d", "--no-deps", *moved])
            raise Refused("SETTINGS_CHANGED", f"{env} was edited after {', '.join(moved)} started, which still run on the "
                                              "settings of before. Nothing was changed. The user starts them again on "
                                              "the new ones, once no task, replay or Paper operation runs, since that "
                                              f"ends it: {again}")
    if (how == "update" and not check and journal is None and project == EARLIER and stands
            and stands["line"] != release["line"] and FOLLOWS not in os.environ):
        # A plugin of before 0.10 starts this move once the user confirmed it, and finds the services by their old names.
        raise Refused("PLUGIN_UPDATE", f"version {release['version']} gives the services other names, and this session's "
                                       "plugin would not find them again. Nothing was changed. The user updates the atelier "
                                       "plugin first (in Claude Code, `/plugin marketplace update atelier`, then `/plugin "
                                       "update atelier@atelier`; in Antigravity, `git pull` in their clone of "
                                       "qOeOp/atelier, then `agy plugin install plugins/atelier` there), then restarts "
                                       "every open Agent session; the move they confirmed then goes on by itself")
    # The caps are sized at an install and an update alone: on the version in use they would recreate the ledger and mcp
    # unasked, their replays running.
    writes = {**values, **(first_env(env, data, machine["desktop"]) if how == "first" else {}),
              **(machine["limits"] if how != "same" else {})}
    every, directories = defined(docker, env, writes, definition, data)
    if how == "update" and not check:
        # The images first, before the checks, so the move follows them closely; nothing is written yet.
        progress.step("pull", images=sorted(values.values()))
        for image in values.values():
            docker("pull", "--quiet", image)
    target = data / "deploy" / release["revision"]
    # An update of this very release that did not finish goes on from there: it starts nothing first, and checks the
    # ledger only if it runs healthy.
    resumed = how == "update" and stands == release
    moving = how == "update" or (how == "first" and bool(running))  # resumed, it may meet moved services
    # Only a move within the ledger's line keeps Paper's runs; a cutover ends them while the confirmation stands.
    within = stands is not None and stands["line"] == release["line"]
    if moving:
        idle(docker, project, within, ends=not within and agreed())
    if how == "update" and journal is None:  # a cutover that is left goes on from its journal
        assert stands is not None  # an update has a release to move from
        # Without a ledger there is nothing to start in order to read: its first start is this release's own, below.
        held = LEDGER_SERVICE in running or (data / "dolt" / "service.json").exists()
        if (held and LEDGER_SERVICE not in running
                and volume("dolt-data", project) not in docker("volume", "ls", "--format", "{{.Name}}").split()):
            # Starting the ledger would only make an empty volume, which it refuses without a word of what is missing.
            made = EARLIER if generation.order(stands["line"]) < (0, 10) else PROJECT  # deploy/names.py
            raise Refused("LEDGER_UNCHECKED", f"{data / 'dolt'} belongs to a ledger, but this Docker has no volume "
                                              f"{volume('dolt-data', made)}, which held its data: it went with a reset of "
                                              "Docker, or stayed on another machine. Nothing was started. Restore that "
                                              "volume from a copy; without one, give an empty data directory, where a new "
                                              "ledger starts")
        if held and not resumed and not check and not ready(docker, running, project):
            progress.step("start", services=[LEDGER_SERVICE], definition=stands["version"])
            with suppress(RuntimeError):  # `ready` says how it ended
                start_ledger(docker, compose(env, data / "deploy" / stands["revision"] / "compose.yaml", project),
                             ledger=container(LEDGER_SERVICE, project))
            running = services(docker, project)
            if not ready(docker, running, project):
                if not within:
                    raise Refused("LEDGER_UNCHECKED", f"the ledger does not start healthy on version {stands['version']}'s "
                                                      "definition: a move to a later line needs its line read; its log "
                                                      "says why")
                # Refusing would hold the machine on a broken version for good. This release is of the ledger's line,
                # so it reads the same schema generation (a change needs a new line): it moves forward without reading
                # the ledger, and its own ledger starts or says why.
                progress.step("ledger", state=running.get(LEDGER_SERVICE, {}).get("state"),
                              note=f"does not start healthy on version {stands['version']}'s definition; moving forward "
                                   f"to {release['version']} without reading its line")
        if not check and (not held or ready(docker, running, project)):
            # The ledger's own line, read by the version's own code: the version check above only compared releases.
            try:
                with redirect_stdout(sys.stderr):  # its own lines; stdout is this task's JSON
                    databases, placed = cutover.assess(running)
                    still = agreed()  # the user may have taken it back while the ledger was read
                    if placed == "cutover" and still:  # its checks before it writes anything; its journal
                        idle(docker, project, False, ends=True)  # whatever the releases' lines said
                        journal = cutover.begin(databases)
            except Refused:
                raise
            except RuntimeError as refused:  # its refusals (a ledger with data but no container, for one)
                raise Refused("LEDGER_UNCHECKED", str(refused)) from refused
            if placed == "cutover" and not still:
                raise Refused("CONFIRM_IN_IDE", f"the ledger in use is of an earlier line than {release['line']}; "
                                                "moving to it is the user's to confirm in the IDE: "
                                                f"{confirm_link(env, release['version'])}")
    # `check` reads no ledger line: a move to another release line is the cutover it would start.
    crossing = journal is not None or (check and stands is not None and not within)
    if (beside := only_by_cutover(project, "cutover" if crossing else how)) is not None:
        raise Refused("EARLIER_NAMES", f"{beside}; {EARLIER_REMEDY}")
    if how == "first" and data.stat().st_uid == 0:
        raise Refused("OWNER_IS_ROOT", f"{data} belongs to root, and the services run as its owner: docker-api takes "
                                       "only an unprivileged one. Nothing was installed: give a directory of the user's own "
                                       "account, with that account's uid and gid")
    ledger = running.get(LEDGER_SERVICE, {}).get("state")
    progress.step("plan", action=how, installed=(finished or stands or {}).get("version"),
                  version=release["version"], **({"resumed": True} if resumed else {}),
                  **({"ledger": f"{ledger or 'missing'}: started first, as the env file names it"}
                     if check and how == "update" and not resumed and ledger != "running" else {}))
    if check:
        return how
    # Asked again right before the move: reading the ledger took a while. A cutover asked before its journal. The lock
    # is the ledger's, so one that does not run healthy has none to take.
    kept = moving and journal is None and idle(
        docker, project, within, data if ready(docker, services(docker, project), project) else None)
    runs = identities(docker, paper_runs(docker)) if kept else {}
    owned = volumes(docker, project) if moving else set()

    def stand() -> None:
        """From here on things stand on this release (standing)."""
        for path in directories:  # as the data directory's owner, the user this container runs as; dockerd would as root
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.mkdir(parents=True, exist_ok=True)
        write_file(target / "compose.yaml", definition.read_text())
        write_file(target / RELEASE, json.dumps(release) + "\n")
        write_env(env, writes)
    base = compose(env, target / "compose.yaml")  # mcp serves the entry container's research tools
    if journal is None:
        stand()
        (data / "deploy" / generation.JOURNAL).unlink(missing_ok=True)  # a dropped one's, once nothing refused this move
    else:  # a new data generation (deploy.update Cutover): the old ledger archived, the new started
        assert stands is not None
        progress.step("cutover", line=journal["line"], archive=journal["archive"])
        try:
            with redirect_stdout(sys.stderr):
                cutover.run(journal, base, compose(env, data / "deploy" / stands["revision"] / "compose.yaml", project),
                            stand)
        except Refused:  # Paper's runs, before anything stopped, or the new ledger's first start: it says which
            raise
        except RuntimeError as refused:  # the next session resumes it from its journal
            raise Refused("CUTOVER_FAILED", str(refused)) from refused
    # market-import from the first install too: with no range it waits, healthy, for market_follow's (§4.5); its
    # health is not waited on, since a long first round, or Binance refusing this host, keeps it starting for hours.
    progress.step("pull", services=every)
    docker(*base, "pull", "--quiet", *every)
    progress.step("start", services=every)
    health = start_ledger(docker, base, ("ide",))  # an update's too: it may follow a first start that was refused
    if health not in ("", "healthy"):
        raise Refused("SERVICES_FAILED", f"the ledger is {health} after the wait; its log says why")
    docker(*base, "up", "-d", "--wait", "--wait-timeout", str(WAIT_SECONDS),
           *(name for name in every if name != MARKET_IMPORT))
    docker(*base, "up", "-d", "--no-deps", MARKET_IMPORT)
    # One gone is a run that ended meanwhile (its seal removes it); compose never touches a container not its own.
    now_running = identities(docker, paper_runs(docker)) if kept else {}
    changed = sorted(name for name, identity in runs.items() if now_running.get(name) not in (None, identity))
    if changed:
        raise Refused("SERVICES_FAILED", f"Paper run containers changed during the update: {', '.join(changed)}; see "
                                         "the Paper page")
    after, wanted = services(docker), hashes(docker, base)
    stale = [name for name in every if name not in wanted or after.get(name, {}).get("hash") != wanted[name]
             or after[name]["state"] != "running"]
    if stale:
        raise Refused("SERVICES_FAILED", f"{', '.join(stale)} did not take the definition {target / 'compose.yaml'}")
    health = ledger_health(docker)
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
        how = prepare(docker or Docker(), data, release, args.definition, progress, args.action == "check")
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
