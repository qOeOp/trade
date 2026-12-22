"""Move this workstation's compose deployment to an admitted version (README.md here, Updating; deploy/update.sh).

One definition owns the deployment: the admitted revision's own compose.yaml, kept at
$TRADE_DATA/deploy/<revision>/compose.yaml with the images it admitted (images.env), and `current` naming the one the
services were last moved to. Every later recreate uses that file with the same env file and project, so no service runs
from a scratch or deleted definition.

It refuses while a Paper comparison or another Paper operation is under way. Open Paper runs keep running through a version of this ledger's line
(`kept_running`, as the release host's service moves allow), and a new data generation ends them (below). It reports
each service's revision against the admitted one (flagging one on a build the version does not contain), names the
images in the env file, pulls, runs `up -d` (compose recreates exactly the services whose definition or image changed,
ledger only when its own did), checks every service now runs the definition, and then removes what nothing uses:
replay containers left exited over an hour, dangling anonymous volumes, and images no container runs that the
definition, the env file or a non-`pr-` tag does not name: this repository's and nameless (dangling) ones. `--check`
reports and changes nothing.

Before `up -d`, a version of a later line than this ledger starts a new data generation here (`Cutover`,
deploy/generation.py), once the Paper controller has stopped and sealed every run of the old one.
"""

import argparse
from datetime import datetime, timedelta, UTC
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.request

from . import generation
from .durable import write_file
from .images import CHANNELS, admitted, architecture_of, channel_source, env_line, records, resolve, withheld, write_env
from .paper_host import (CONTROLLER_PROBE, DATABASES, PAPER_LISTING_SECONDS, barrier_run, lifecycle_barrier, mismatch,
                         open_runs, profiles, quiet, read_only, runner_names, runtime_default, schema_check)
from .release_host import Registry, answered, identities, paper_runs


PROJECT = "trade-ide"
LEDGER = f"{PROJECT}-ledger-1"
PAPER = f"{PROJECT}-paper-1"  # the Paper controller
NETWORK = f"{PROJECT}_default"
SERVICES = ("ide", "ledger", "market-import", "paper", "docker-api", "mcp")
VERSIONED = ("ide", "ledger", "market-import", "paper", "mcp")  # docker-api moves with its pin, not the revision
MOVED = "recreate (another env file)"  # plan: a service whose labels name another env file
PROFILE = ("--profile", "mcp")  # mcp is off unless named (compose.yaml); a workstation running it has it moved too
REPOSITORIES = tuple(f"ghcr.io/qoeop/trade-{name}" for name in ("ide", "service", "runtime", "docker-api"))
REVISION_LABEL = "org.opencontainers.image.revision"
REPLAY_AGE = timedelta(hours=1)  # a replay removes its own container right after it exits (replay/seams.py)
# Run in the ledger's container: what its first start's port answers (ledger/first_run.py; compose.yaml --setup).
FIRST_START = ("import http.client, json\nc = http.client.HTTPConnection('ledger', 8770, timeout=10)\n"
               "c.request('GET', '/api/setup/')\nprint(json.load(c.getresponse())['state'])")
MOVE_SECONDS, MOVE_POLL = 1800, 20  # how long a wait for the ledger lasts, and how often it looks
PORT_SECONDS = 60  # how long a ledger container just started may take to open its first-start port or be healthy
# In $TRADE_DATA/deploy: written by the first cutover of a ledger kept here. Its archives are the only copy of those
# lines, and a repository connected later publishes only the ledger then in use (plan §4.5), so from then on every
# cutover keeps every archive's ledgers, whatever the origin.
ARCHIVES_KEPT = "archives-kept"


class Docker:
    def __init__(self, run=subprocess.run):
        self.run = run

    def __call__(self, *args: str, check: bool = True) -> str:
        result = self.run(["docker", *args], capture_output=True, text=True, check=False)
        if check and result.returncode != 0:
            raise RuntimeError(f"docker {shlex.join(args)} failed: {result.stderr.strip()}")
        return result.stdout if result.returncode == 0 else ""

    def inspect(self, kind: str, ids: list[str]) -> list[dict]:
        return json.loads(self(kind, "inspect", *ids)) if ids else []

    def result(self, *args: str) -> subprocess.CompletedProcess:
        """The whole outcome, a failure included (its stderr holds a product refusal)."""
        return self.run(["docker", *args], capture_output=True, text=True, check=False)


def read_env(path: Path) -> dict[str, str]:
    """The keys and values of a compose env file (images.env_line)."""
    return dict(found for line in path.read_text().splitlines() if (found := env_line(line)) is not None)


def runners(docker: Docker) -> list[str]:
    return [f"Paper runner {name}" for name in runner_names(docker)]


def paper_busy(docker: Docker) -> list[str]:
    """What a restart of paper or docker-api would interrupt: running Paper runners and a comparison in paper."""
    busy = runners(docker)
    papers = docker("ps", "-q", "--filter", f"label=com.docker.compose.project={PROJECT}",
                    "--filter", "label=com.docker.compose.service=paper").split()
    busy += ["a Paper comparison" for container in papers if "paper compare" in docker("top", container, check=False)]
    return busy


def services(docker: Docker) -> dict[str, dict]:
    """The project's containers by service: state, revision label, compose config hash, definition and env file."""
    ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}").split()
    found = {}
    for item in docker.inspect("container", ids):
        labels = item["Config"]["Labels"] or {}
        found[labels.get("com.docker.compose.service", item["Name"])] = {
            "state": item["State"]["Status"], "revision": labels.get(REVISION_LABEL), "hash": labels.get("com.docker.compose.config-hash"),
            "definition": labels.get("com.docker.compose.project.config_files"),
            "env": labels.get("com.docker.compose.project.environment_file")}
    return found


def relation(running: str | None, admitted: str, ancestor) -> str:
    if running == admitted:
        return "admitted"
    if running and ancestor(running, admitted):
        return "older"
    return "NOT IN THE ADMITTED VERSION"


def plan(hashes: dict[str, str], running: dict[str, dict], env: Path) -> dict[str, str]:
    """What an update does to each service: compose recreates one whose hash differs and starts a stopped one; one
    started from another env file is recreated too (MOVED), since its hash does not name the file (#5914)."""
    def step(service: str, value: str) -> str:
        item = running.get(service)
        if item is None or item["hash"] != value:
            return "recreate"
        if item.get("env") != str(env.resolve()):
            return MOVED
        return "keep" if item["state"] == "running" else "start"

    return {service: step(service, value) for service, value in hashes.items()}


def report(running: dict[str, dict], admitted: str, ancestor, steps: dict[str, str] | None = None) -> list[str]:
    lines = []
    for service in (*SERVICES, *sorted(set(steps or {}) - set(SERVICES))):  # live's too, which nothing else here names
        item = running.get(service)
        if item is None:
            lines.append(f"{service}: not created")
            continue
        line = f"{service}: {item['state']}, revision {(item['revision'] or 'unlabelled')[:12]}"
        if service in VERSIONED:
            line += f" ({relation(item['revision'], admitted, ancestor)})"
        line += f", from {item['definition']}"
        if steps:
            line += f"; {steps.get(service, 'keep')}"
        lines.append(line)
    return lines


def compose(env: Path, definition: Path, mcp: bool = False) -> list[str]:
    """A compose command of the deployment; with `mcp`, one that moves mcp with the default profile's services."""
    return ["compose", "-p", PROJECT, "--env-file", str(env.resolve()), "-f", str(definition.resolve()),
            *(PROFILE if mcp else ())]


def hashes(docker: Docker, base: list[str]) -> dict[str, str]:
    pairs = (line.split() for line in docker(*base, "config", "--hash", "*").splitlines() if line.strip())
    return {pair[0]: pair[1] for pair in pairs if len(pair) == 2}


def stale_replays(docker: Docker, now: datetime) -> list[str]:
    """Replay stage containers exited over REPLAY_AGE ago: their replay is gone, or it would have removed them."""
    ids = docker("ps", "-aq", "--filter", "status=exited", "--filter", "label=trade.runtime.contract").split()
    stale = []
    for item in docker.inspect("container", ids):
        labels = item["Config"]["Labels"] or {}
        if not item["Name"].lstrip("/").startswith("replay-") or any(
                key.startswith(("com.docker.compose.", "trade.paper", "trade.live")) for key in labels):
            continue
        finished = datetime.fromisoformat(item["State"]["FinishedAt"].split(".")[0].removesuffix("Z")).replace(
            tzinfo=UTC)
        if now - finished > REPLAY_AGE:
            stale.append(item["Name"].lstrip("/"))
    return stale


def removable(images: list[dict], kept: set[str]) -> list[dict]:
    """This repository's images that no container runs and nothing kept names: untagged, or tagged only pr-N;
    and any other image with no name at all (dangling)."""
    out = []
    for image in images:
        names = [*(image.get("RepoTags") or []), *(image.get("RepoDigests") or [])]  # null before Docker 28
        ours = all(name.startswith(REPOSITORIES) for name in names)  # true of a dangling image too
        # The containerd image store lists repo@digest names among RepoTags too: they are not tags.
        tags = [tag.rsplit(":", 1)[1] for tag in image.get("RepoTags") or [] if "@" not in tag]
        if ours and image["Id"] not in kept and all(tag.startswith("pr-") for tag in tags):
            out.append(image)
    return out


def clean(docker: Docker, references: list[str], now: datetime, remove: bool = True,
          owned: set[str] | None = None) -> list[str]:
    """Remove (or with `remove` false, list) what nothing uses. Docker itself still refuses to remove an image any
    container uses (no --force). With `owned`, the volumes the deployment's containers mounted, only those volumes and
    no image without a name: a distribution machine may hold another project's (deploy/setup.py)."""
    done = [f"container {name}" for name in stale_replays(docker, now)
            if not remove or docker("rm", "-v", name, check=False)]
    volumes = docker("volume", "ls", "-q", "--filter", "dangling=true",
                     "--filter", "label=com.docker.volume.anonymous").split()
    volumes = [volume for volume in volumes if owned is None or volume in owned]
    done += [f"volume {volume}" for volume in volumes if not remove or docker("volume", "rm", volume, check=False)]
    kept = {item["Image"] for item in docker.inspect("container", docker("ps", "-aq").split())}
    for reference in references:
        identity = docker("image", "inspect", "-f", "{{.Id}}", reference, check=False).strip()
        if identity:
            kept.add(identity)
    images = docker.inspect("image", sorted(set(docker("image", "ls", "-aq", "--no-trunc").split())))
    for image in removable(images, kept):
        names = sorted({*(image.get("RepoTags") or []), *(image.get("RepoDigests") or [])})
        if not names and owned is not None:
            continue
        names = names or [image["Id"]]
        if not remove or docker("image", "rm", *names, check=False):
            done.append(f"image {image['Id'][:19]} ({', '.join(names)})")
    return done


def kept_references(docker: Docker, base: list[str], values: dict[str, str]) -> list[str]:
    """The images an update never removes: the definition's, the env file's and the replay image `main` names."""
    return [*values.values(), *docker(*base, "config", "--images").split(), "ghcr.io/qoeop/trade-runtime:main"]


def kept_running(docker: Docker, how: str, runtime: str, reader: list[str] | None) -> str | None:
    """Why Paper's open runs cannot keep running through this update, or None. The owner, 2026-12-12 (#5290), 「同线内升
    级不停运行」: within this ledger's line (`how` "same": a cutover ends them instead), while new runs start on the
    runtime image `runtime` the running controller starts them on, and while no Paper operation is in progress
    (paper_host.quiet, which the release host's service moves ask too). With `reader` (`profiles`), the Paper
    lifecycle lock is taken and released first, so an operation admitted before has finished; --check passes None."""
    if how == "pending":
        return "a data generation cutover is pending"
    if how == "unpublished":
        return "whether the version is of this ledger's line is known once the ledger has published"
    if how != "same":
        return "there is no ledger to compare the version's line with"
    command = docker("inspect", "--format", "{{json .Config.Cmd}}", PAPER, check=False)
    if not command:
        return "there is no Paper controller to say which runtime image its runs start on"
    running = runtime_default(json.loads(command))
    if running != runtime:
        return f"new runs would start on runtime image {runtime}, not {running}"
    return in_progress(docker, reader)


def settle(docker: Docker, reader: list[str]) -> None:
    """Take and release the Paper lifecycle lock (`reader` is `profiles`), so an operation admitted before has
    finished and what is listed afterwards shows it."""
    image = docker("inspect", "--format", "{{.Config.Image}}", PAPER, check=False).strip()
    if not image:  # no Paper controller
        return
    with lifecycle_barrier(["docker", *barrier_run(reader, image)]) as drained:
        drained()
    time.sleep(PAPER_LISTING_SECONDS)


def in_progress(docker: Docker, reader: list[str] | None) -> str | None:
    """Which Paper operation the Paper controller has in progress (paper_host.quiet), or None. With `reader`
    (`profiles`), the Paper lifecycle lock is taken and released first (`settle`). A controller that is not there,
    created or exited has none, and the move's `up` starts it again: one an interrupted move left so must not hold the
    next (#6015). One that restarts may be amid one: it is asked, and refuses by not answering."""
    if reader is not None:
        settle(docker, reader)
    if docker("inspect", "--format", "{{.State.Status}}", PAPER, check=False).strip() in ("", "created", "exited"):
        return None
    listed = json.loads(docker("exec", PAPER, "python", "-c", CONTROLLER_PROBE, "/api/paper/runs", "paper:8767",
                               check=False) or "{}")
    if listed.get("status") != 200 or listed.get("runs") is not True:
        return f"the Paper controller did not list its runs ({answered(listed)})"
    if not quiet(listed["starting"], listed["states"]):
        return "a Paper operation is in progress (a run is starting, stopping, or about to be resumed or sealed)"
    return None


class Cutover:
    """A new data generation on this workstation (deploy/generation.py; docs/plans/data-generation-in-release-
    20261123.zh.md, docs/plans/main-is-the-ledger-in-use-20261123.zh.md): when the admitted version is of a later line
    than this ledger, publish what the old ledger holds, check the research repository, stop every other service and
    publish again, stop the ledger, archive its data under $TRADE_DATA/archive/, start the ledger alone (its first
    start archives the repository's `main` as the old line's branch and puts the new line's ledger on `main`, or
    fetches the one already there), put market.json back and keep only this archive. The journal
    $TRADE_DATA/deploy/generation.json lets the next update finish an interrupted cutover from its step."""

    def __init__(self, docker: Docker, env: Path, data: Path, sha: str, service: str, opener=None,
                 sleep=time.sleep, clock=time.monotonic):
        self.docker, self.env, self.data, self.sha, self.service = docker, env, data, sha, service
        self.opener = opener or urllib.request.urlopen  # looked up now, so a patched urlopen reaches it
        self.sleep, self.clock = sleep, clock
        self.journal = data / "deploy" / generation.JOURNAL
        self.wanted: dict = {}
        self.user = ""
        self.line: str | None = None  # the line of this ledger

    def pending(self) -> dict | None:
        """The journal of a cutover an earlier update left."""
        if not self.journal.exists():
            return None
        value = json.loads(self.journal.read_text())
        keys = {"revision", "line", "archive", "phase", "market"}
        if (not isinstance(value, dict) or set(value) not in (keys, keys | {"origin"})
                or value["phase"] not in generation.PHASES[:2] or not generation.ARCHIVE_NAME.fullmatch(value["archive"])
                or not isinstance(value["line"], str) or not generation.LINE.fullmatch(value["line"])
                or not isinstance(value["market"], (str, type(None))) or not isinstance(value.get("origin", ""), str)):  # market.json's text, put back as it was
            raise RuntimeError(f"{self.journal} is not a cutover journal this version writes; left as it is")
        named = read_env(self.env).get("TRADE_RESEARCH_ORIGIN") or ""
        if value.get("origin", named) != named:  # a journal from before it named its origin compares nothing
            raise RuntimeError(f"a data generation cutover is pending for TRADE_RESEARCH_ORIGIN={value['origin']}, but "
                               f"{self.env} now names {named or 'none'}; put it back to finish the cutover")
        self.docker("pull", "--quiet", self.service)
        line = generation.version(self.docker, self.service, named)["line"]
        if line != value["line"]:  # its archive is that line's ledger, which this version would not start
            raise RuntimeError(f"a data generation cutover to {value['line']} is pending, but version {self.sha} "
                               f"publishes its ledger as {line}; update to a version of {value['line']} to finish it")
        return value

    def assess(self, running: dict[str, dict], check: bool = False) -> tuple[dict[str, str], str]:
        """What the version does with this ledger (generation.place: "same" or "cutover"; "first" without
        one) and the databases its code does not read (their schema generation, "" when the refusal names none). Both
        are read by the version's own code, read-only, in containers of its service image."""
        item = running.get("ledger")
        if item is None:
            if (self.data / "dolt" / "service.json").exists():  # only whether it exists: it holds passwords
                current = self.data / "deploy" / "current" / "compose.yaml"  # none before a first update
                definition = current if current.exists() else Path(__file__).with_name("compose.yaml")
                raise RuntimeError(f"the ledger has data ({self.data / 'dolt'}) but no container, so its line cannot "
                                   f"be compared with the version's; start it (docker {' '.join(compose(self.env, definition))} "
                                   "up -d ledger) and update again")
            return {}, "first"  # a first start: there is nothing to compare
        if item["state"] != "running":
            raise RuntimeError("the ledger is not running, so its line cannot be compared with the version's; start "
                               f"it (docker start {LEDGER}) and update again")
        user = self.user = self.docker("inspect", "--format", "{{.Config.User}}", LEDGER).strip()
        self.docker("pull", "--quiet", self.service)
        named = read_env(self.env).get("TRADE_RESEARCH_ORIGIN")
        # Unnamed: the repository the ledger publishes to, or, with none, a ledger kept here (a first start leaves
        # no other ledger without one: ledger/service.py); named below once checked.
        base = named or self.where(user).get("remote") or generation.LOCAL
        self.wanted = generation.version(self.docker, self.service, base)
        found = {}
        for database in DATABASES:
            result = self.docker.result(*schema_check(self.service, profiles(user, self.data), database))
            if result.returncode:
                expected = mismatch(result.stderr)
                if expected is None:
                    raise RuntimeError(f"the version's ledger check of {database} failed: {result.stderr[-400:]}")
                found[database] = expected
        where = self.where(user)
        how = generation.place(where, self.wanted)
        if how == "unpublished" and check:
            print("The ledger has not published to main yet: an update publishes it")
        elif how == "unpublished":
            self.publish()
            where = self.where(user)
            how = generation.place(where, self.wanted)
            if how == "unpublished":
                raise RuntimeError("the ledger has not published to main; publish it (`ledger publish`) and update "
                                   "again")
        self.line = where.get("line")
        if found and how == "unpublished":  # --check: its line is known once an update publishes it
            print(f"Version {self.sha} reads another schema generation of {' and '.join(sorted(found))}; whether that "
                  "needs a new line is checked once the ledger has published")
        elif found and how != "cutover":
            raise RuntimeError(f"version {self.sha} reads another schema generation of {' and '.join(sorted(found))} "
                               f"within this ledger's line {self.wanted['line']}; a schema change needs a new line (a "
                               "new minor version before 1.0). Nothing was changed")
        if not named and not check:
            write_env(self.env, {"TRADE_RESEARCH_ORIGIN": base})  # once: every line is a branch of it
        return found, how

    def where(self, user: str) -> dict:
        """Where the ledger publishes (ledger/publish.py where), read by the version's own code."""
        result = self.docker.result(*read_only(profiles(user, self.data)), "--entrypoint", "python", self.service,
                                    "-c", generation.WHERE)
        try:
            value = json.loads(result.stdout) if result.returncode == 0 else None
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise RuntimeError(f"the ledger did not say where it publishes: {result.stderr.strip()[-300:]}")
        return value

    def publish(self) -> str | None:
        """Push what the ledger holds to its repository; the repository, or None when it failed."""
        result = self.docker.result("exec", LEDGER, "python", "-m", "cli.main", "ledger", "publish", "--ledger",
                                    "research")
        try:
            remote = json.loads(result.stdout).get("remote") if result.returncode == 0 else None
        except ValueError:
            remote = None
        if not isinstance(remote, str):
            print(f"update: the ledger's publish failed: {result.stderr.strip()[-300:]}", flush=True)
            return None
        print(f"Published the ledger to {remote}", flush=True)
        return remote

    def healthy(self) -> None:
        """Start the stopped ledger container as it is and wait until its health check passes."""
        self.docker("start", LEDGER)
        deadline = self.clock() + MOVE_SECONDS
        while self.docker("inspect", "--format", "{{.State.Health.Status}}", LEDGER).strip() != "healthy":
            if self.clock() > deadline:
                raise RuntimeError(f"the old ledger did not answer healthy within {MOVE_SECONDS} s of its start, so it "
                                   "cannot publish before the cutover; look at its log and update again")
            self.sleep(MOVE_POLL)

    def settle_first_start(self) -> None:
        """Before the `up` that follows: wait for a first start under way to end, since `up` recreates the container of
        another definition (a new version, a changed env file) and could kill it between its steps; then stop a ledger
        whose first start failed, for `up` to start it again: it runs on and waits for the IDE's page, which the
        cutover stopped. A ledger that serves (no first-start port) goes on to `up` as it is."""
        begun, seen = self.clock(), False
        while True:
            answer = self.docker.result("exec", LEDGER, "python", "-c", FIRST_START)
            state = answer.stdout.strip() if answer.returncode == 0 else ""
            if state in ("waiting", "blocked", "done"):
                break
            # An unanswered look says nothing while the container is short of healthy: one under way missed it, or the
            # container just started and its port is not open yet (a serving ledger is healthy well within PORT_SECONDS).
            if not state and not ((seen or self.clock() - begun < PORT_SECONDS) and self.docker(
                    "inspect", "--format", "{{.State.Health.Status}}", LEDGER, check=False).strip() == "starting"):
                break
            if self.clock() - begun >= MOVE_SECONDS:
                raise RuntimeError(f"the ledger's first start is still under way after {MOVE_SECONDS} s, and replacing "
                                   f"its container could kill it between its steps; follow its log (docker logs "
                                   f"--follow {LEDGER}) and update again once it ends (the cutover resumes here). One that is "
                                   f"stuck: docker stop --time 600 {LEDGER} lets it clean up, then update again")
            if state and not seen:
                print(f"The ledger's first start is under way; waiting up to {MOVE_SECONDS} s for it to end", flush=True)
            seen = seen or bool(state)
            self.sleep(MOVE_POLL)
        if state in ("waiting", "blocked"):
            print("The ledger's first start failed before (its log says why); starting it again", flush=True)
            self.docker("stop", LEDGER)

    def begin(self, found: dict[str, str], check: bool) -> dict | None:
        """Everything the cutover needs before it changes anything; its journal, or None with --check."""
        line = self.wanted["line"]
        named = "".join(f"; it does not read this ledger's {database} (the version reads generation {expected or '?'})"
                        for database, expected in sorted(found.items()))
        print(f"Version {self.sha} publishes a ledger of line {line}{named}: it starts a new data generation",
              flush=True)
        local = self.wanted["origin"] == generation.LOCAL
        if check:
            print(("An update would" if local else "An update would publish the old ledger,") + " stop and seal its "
                  f"Paper runs, archive it under {self.data / generation.ARCHIVE} and start the line's ledger")
            return None
        if local:
            print("The line's ledger: made here; the old line's ledger stays in the archive, which is kept", flush=True)
        elif self.publish() is None:
            # The old line's public copy must hold all of it before its local copy is archived and, a generation
            # later, removed.
            raise RuntimeError("the old ledger's publish failed, so its public copy may lack what this ledger holds; "
                               "fix the publish (the ledger's log, `ledger publish`) and update again; nothing was "
                               "changed")
        origin = self.wanted["origin"]
        state, held, main = ("absent", None, None) if local else generation.probe(origin, generation.MAIN, self.opener)
        if state == "absent" and not local:
            raise RuntimeError(f"the research repository {origin.removeprefix(generation.HOST)} does not exist on "
                               "DoltHub; create it once on dolthub.com (public), then update again; nothing was "
                               "changed")
        if state == "other":
            raise RuntimeError(f"main of {origin} holds no research ledger, so the line's ledger cannot start there; "
                               "nothing was changed. Report it: that branch is the owner's to look at")
        if state == "data" and main == line and held != str(self.wanted["research"]):
            raise RuntimeError(f"main of {origin} holds a ledger of line {line} and schema generation {held}, not "
                               f"{self.wanted['research']}; nothing was changed")
        if state == "data" and main not in (line, self.line):
            raise RuntimeError(f"main of {origin} holds a ledger of line {main or 'unknown (no line tag)'}, neither "
                               f"this ledger's {self.line} nor the version's {line}; nothing was changed. Report it: "
                               "that branch is the owner's to look at")
        if not local:
            print(f"The line's ledger on main of {origin}: "
                  + ("fetched (it is already there)" if main == line else
                     f"made here; the ledger of line {main} on main goes to the branch {main} first" if state == "data"
                     else "made and published here"), flush=True)
        self.seal_paper()
        market = self.data / "ledgers" / "market.json"
        # Kept here: the archive is root's, which this user may not read.
        if local:  # before the journal: from its archive on, nothing removes an earlier line's ledger
            (self.data / "deploy").mkdir(parents=True, exist_ok=True)
            write_file(self.data / "deploy" / ARCHIVES_KEPT, f"{generation.LOCAL}\n")
        journal = {"revision": self.sha, "line": line, "archive": generation.archive_name(self.sha),
                   "phase": "archiving", "market": market.read_text() if market.exists() else None,
                   "origin": origin}
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        write_file(self.journal, json.dumps(journal) + "\n")
        return journal

    def seal_paper(self) -> None:
        """End the old generation's Paper runs before its archive (the owner, 2026-12-01, 「要改的」): ask the Paper
        controller to stop each run it has not sealed (paper_host.open_runs: its working orders cancelled, then sealed
        with its journal and runner log into the Paper database the archive keeps), and wait until none is open and no
        runner runs."""
        runs = open_runs(self.docker, PAPER)
        ended = bool(runs)
        for run in runs:
            print(f"Ending Paper run {run['id']} ({run.get('candidate')}) of the old data generation"
                  + (f"; its stop answered HTTP {run['stop']}" if run.get("stop") not in (None, 202) else ""),
                  flush=True)
        deadline = self.clock() + MOVE_SECONDS
        while runs or runners(self.docker):
            if self.clock() > deadline:
                named = ", ".join(str(run["id"]) for run in runs) or ", ".join(runners(self.docker))
                raise RuntimeError(f"Paper did not seal the old generation's runs within {MOVE_SECONDS} s ({named}); "
                                   "see the Paper page and the paper service's log, then update again; nothing was "
                                   "archived")
            self.sleep(MOVE_POLL)
            runs = open_runs(self.docker, PAPER)  # a stop being made answers as one; a refused one is asked again
        if ended:
            print("The old generation's Paper runs are sealed", flush=True)

    def run(self, journal: dict, base: list[str]) -> None:
        """The cutover from the journal's step; every step can run again after an interruption."""
        archive = self.data / generation.ARCHIVE / journal["archive"]
        # A ledger kept here publishes nothing, and its archives are the only copy of its earlier lines. The journal
        # names its origin (pending() refused an env file that changed since); an older journal's is the env file's.
        local = journal.get("origin", read_env(self.env).get("TRADE_RESEARCH_ORIGIN")) == generation.LOCAL
        if journal["phase"] == "archiving":
            # Nothing else writes the ledger once the other services stop: publish what it holds then, since its new
            # line's first start replaces main with the new ledger. A ledger container that is gone was removed here
            # after that; one that stopped (here, or since an interruption) starts again to publish first.
            # mcp is named only where the command has its profile: where it was never created there is none to stop.
            self.docker(*base, "stop", *(service for service in SERVICES
                                         if service != "ledger" and (service != "mcp" or PROFILE[0] in base)))
            state = services(self.docker).get("ledger", {}).get("state")
            if state is not None and state != "running" and not local:
                self.healthy()
            if state is not None and not local and self.publish() is None:
                raise RuntimeError("the old ledger's publish after the other services stopped failed, so main may lack "
                                   "what it holds; fix the publish and update again (the cutover resumes here)")
            self.docker(*base, "stop")
            self.docker("rm", "--force", LEDGER, check=False)  # it holds the volume
            generation.archive_data(self.docker, self.data, journal["archive"], self.service)
            journal = {**journal, "phase": "archived"}
            write_file(self.journal, json.dumps(journal) + "\n")
            print(f"Archived the ledger's data in {archive}", flush=True)
        self.docker(*base, "pull", "--quiet")
        # The ledger alone first: its first start refuses a profile directory holding any profile, and the other
        # services read market.json, which goes back once it is up.
        self.settle_first_start()
        self.docker(*base, "up", "--detach", "--wait", "--wait-timeout", "1800", "ledger")
        # Compose's `--wait` can time out and still exit 0 on a health check that never passed.
        health = self.docker("inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}",
                             LEDGER).strip()
        if health not in ("", "healthy"):
            raise RuntimeError(f"the line's ledger is {health} after its wait, so its first start is not done; look at "
                               "its log and update again (the cutover resumes here)")
        market = self.data / "ledgers" / "market.json"
        if journal["market"] is not None and not market.exists():
            write_file(market, journal["market"])
        kept = local or (self.data / "deploy" / ARCHIVES_KEPT).exists()
        removed = self.docker(*generation.pruner(self.data, journal["archive"], self.service, kept)).strip()
        self.journal.unlink()
        print(f"New data generation started; old data in {archive}"
              + (f"; removed {'the market data of older archives' if kept else 'older archives'} {removed}"
                 if removed else ""), flush=True)


def refusal(reason: str, remedy: str, check: bool) -> str:
    """An update's refusal: raised, or with `check` what --check reports instead."""
    if not check:
        raise RuntimeError(f"{reason}; {remedy}")
    return f"{reason}; an update would refuse now"


HANDED = "TRADE_UPDATE_HANDED_TO"  # set for the update a hand-off runs: it never hands off again


def hand_off(source, branch: str, args: argparse.Namespace) -> int | None:
    """Run this update under the version it moves to's own deploy/*.py when this checkout's differ, as the release tick runs each
    version's own control code (deploy/control.py): an older or newer checkout never decides another version's move.
    None when they are the same. The update it starts takes the arguments below: keep them."""
    sha = args.revision or admitted(records(source, branch))["revision"]
    code = Path(__file__).resolve().parent
    names = [name for name in source.git("ls-tree", "--name-only", f"{sha}:deploy").split() if name.endswith(".py")]
    theirs = {name: source.git("show", f"{sha}:deploy/{name}", raw=True) for name in names}
    if theirs == {path.name: path.read_text() for path in code.glob("*.py")}:
        return None
    command = [sys.executable, "-B", "-m", "deploy.update", "--env", str(args.env.resolve()), "--channel", args.channel,
               "--revision", sha, *(["--arch", args.arch] if args.arch else []), *(["--check"] if args.check else [])]
    with tempfile.TemporaryDirectory() as root:
        (Path(root) / "deploy").mkdir()
        for name, text in theirs.items():
            (Path(root) / "deploy" / name).write_text(text)
        print(f"This checkout's deploy/ is not {sha[:12]}'s: its own update code moves to it", flush=True)
        return subprocess.run(command, cwd=root, env={**os.environ, HANDED: sha}, check=False).returncode


def main(argv: list[str] | None = None, docker: Docker | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, type=Path, help="the compose env file (deploy/.env)")
    parser.add_argument("--revision", help="an admitted revision (default: the newest)")
    parser.add_argument("--channel", choices=tuple(CHANNELS), default="deploy",
                        help="deploy: the admitted versions (default); main: every checked main build, for staging")
    parser.add_argument("--arch", choices=("arm64", "amd64"), help="the Docker engine's CPU (default: this machine's)")
    parser.add_argument("--check", action="store_true", help="report the plan and each service's revision only")
    args = parser.parse_args(argv)
    docker = docker or Docker()
    if Path("/opt/trade-release").is_dir():
        raise RuntimeError("this is the release host: its release tick moves it (deploy/remote/README.md)")
    data = read_env(args.env).get("TRADE_DATA")
    if not data:
        raise RuntimeError(f"{args.env} names no TRADE_DATA (README.md here)")
    root = Path(data) / "deploy"
    if (root / "current" / "release.json").exists():  # deploy/setup.py RELEASE: the setup container adopted it
        raise RuntimeError(f"{root / 'current'} was installed by the setup container, which updates it from now on "
                           "(the plugin's `prepare`); deploy/update.sh no longer moves it")
    busy = paper_busy(docker)
    # A new data generation ends the old one's Paper runs itself (Cutover.seal_paper); a comparison still waits.
    comparing = [item for item in busy if not item.startswith("Paper runner")]
    # At most one refusal applies: a comparison is busy, kept runs need one, an operation in progress needs none.
    refused = refusal(f"Paper is not idle ({', '.join(busy)})", "update once it is", args.check) if comparing else None
    architecture = architecture_of(args.arch)
    running = services(docker)
    mcp = "mcp" in running  # created here once (README.md here, mcp): every update moves it from then on
    with tempfile.TemporaryDirectory() as state:
        source, branch = channel_source(Path(state) / "source", args.channel)
        # As the release host holds (deploy/source.py choose): while the channel withholds the version this
        # workstation runs, the newest admitted record is an older version, not the next one.
        # A pending cutover goes on below: holding would leave it half done.
        held = set() if args.revision or (Path(data) / "deploy" / generation.JOURNAL).exists() else (
            withheld(records(source, branch)) & {item["revision"] for item in running.values()})
        if held:
            print(f"{branch} withholds {', '.join(sorted(held))}, which this workstation runs: holding until it is "
                  "admitted again (--revision moves to a named version)", flush=True)
            return 0
        if HANDED not in os.environ:
            handed = hand_off(source, branch, args)
            if handed is not None:
                return handed
        sha, values = resolve(source, Registry(), architecture, args.revision, branch)
        text = source.git("show", f"{sha}:deploy/compose.yaml", raw=True)
        known = {item["revision"] for item in running.values() if item["revision"]}
        ancestors = {revision: source.ancestor(revision, sha) for revision in known}
        print(f"Admitted on {branch}: {sha} ({architecture})", flush=True)
        cutover = Cutover(docker, args.env, Path(data), sha, values["TRADE_SERVICE_IMAGE"])
        pending = cutover.pending()
        found, how = ({}, "pending") if pending else cutover.assess(running, args.check)
        # A new data generation ends the open runs (Cutover.seal_paper); otherwise they keep running when they can.
        kept = bool(busy) and not comparing and how != "cutover"
        if kept and not args.check:
            # Pulled first, so the move follows the check below within seconds: nothing holds a new start back (no
            # write barrier on a workstation), and the compose pull after the writes finds the images here.
            for image in values.values():
                docker("pull", "--quiet", image)
        reader = None if args.check else profiles(cutover.user, Path(data))
        why = kept_running(docker, how, values["TRADE_RUNTIME_IMAGE"], reader) if kept else None
        if why is not None:
            refused = refusal(f"Paper runs cannot keep running through this update ({', '.join(busy)}): {why}",
                              "update once they end, or stop them on the Paper page first (a run with no end runs "
                              "until stopped)", args.check)
        # With no runner running, the controller this recreates may still be resuming or sealing an ended run.
        stirring = in_progress(docker, reader) if not busy and how not in ("cutover", "pending") else None
        if stirring is not None:
            refused = refusal(f"Paper is not idle: {stirring}", "update once it is", args.check)
        if args.check:
            if pending:
                print(f"A data generation cutover is pending at its {pending['phase']} step; an update finishes it")
            elif how == "cutover":
                cutover.begin(found, check=True)
            env = Path(state) / "env"
            env.write_text(args.env.read_text())
            write_env(env, values)
            definition = Path(state) / "compose.yaml"
            definition.write_text(text)
            steps = plan(hashes(docker, compose(env, definition, mcp)), running, args.env)
            print("\n".join(report(running, sha, lambda before, _after: ancestors.get(before, False), steps)))
            references = kept_references(docker, compose(env, definition, mcp), values)
            for line in clean(docker, references, datetime.now(UTC), remove=False):
                print(f"would remove {line}")
            if refused is not None:
                print(refused)
            elif kept:
                print(f"{', '.join(busy)} keep running: an update moves the other services around them")
            return 0

    def ancestor(before: str, _after: str) -> bool:
        return ancestors.get(before, False)

    # Everything cutover.begin checks comes before the first write: its refusal leaves the env file naming the old
    # images. A refusal inside cutover.run comes after it, and the next update resumes the cutover from its journal.
    journal = pending or (cutover.begin(found, check=False) if how == "cutover" else None)
    target = root / sha
    target.mkdir(parents=True, exist_ok=True)
    write_file(target / "compose.yaml", text)
    write_file(target / "images.env", "".join(f"{key}={value}\n" for key, value in values.items()))
    write_env(args.env, values)
    base = compose(args.env, target / "compose.yaml", mcp)
    if journal is not None:
        cutover.run(journal, base)
        running = services(docker)
    steps = plan(hashes(docker, base), running, args.env)
    print("\n".join(report(running, sha, ancestor, steps)), flush=True)
    docker(*base, "pull", "--quiet")
    containers = identities(docker, paper_runs(docker)) if kept else {}
    docker(*base, "up", "-d")
    # A service started from another env file keeps its labels through `up -d` (the same hash): the setup container
    # then refuses the deployment as not managed here (deploy/setup.py manager), so it is recreated from this one.
    moved = sorted(service for service, step in steps.items() if step == MOVED)
    if moved:
        docker(*base, "up", "-d", "--no-deps", "--force-recreate", *moved)
    now = identities(docker, paper_runs(docker)) if kept else {}
    # One gone is a run that ended meanwhile (its seal removes it); compose never removes a container not its own.
    changed = sorted(name for name, identity in containers.items() if now.get(name) not in (None, identity))
    if changed:
        raise RuntimeError(f"Paper run containers changed during the update: {', '.join(changed)}; see the Paper page")
    after, wanted = services(docker), hashes(docker, base)
    stale = [service for service, value in wanted.items() if after.get(service, {}).get("hash") != value
             or after[service].get("env") != str(args.env.resolve())]
    if stale:
        raise RuntimeError(f"{', '.join(stale)} did not take the definition {target / 'compose.yaml'}")
    current = root / "current"
    staged = root / "current.pending"
    staged.unlink(missing_ok=True)
    staged.symlink_to(sha)
    os.replace(staged, current)
    print("\n".join(report(after, sha, ancestor)))
    for line in clean(docker, kept_references(docker, base, values), datetime.now(UTC)):
        print(f"removed {line}")
    print(f"Definition: {current}/compose.yaml (env {args.env.resolve()})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as error:
        print(f"update: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1) from error
