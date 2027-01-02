"""The rules of a move of this machine's compose deployment (deploy/setup.py makes it; README.md here, Updating).

What a move would interrupt (`paper_busy`, `in_progress`) and when Paper's open runs keep running through it
(`kept_running`, as the release host's service moves allow); what it removes afterwards (`clean`); and, for a version of
a later line than this ledger, the new data generation it starts (`Cutover`, deploy/generation.py), once the Paper
controller has stopped and sealed every run of the old one.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, UTC
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
import urllib.request

from . import generation, names
from .durable import write_file
from .images import env_line, write_env
from .names import PROJECT, container
from .paper_host import (CONTROLLER_PROBE, DATABASES, PAPER_LISTING_SECONDS, barrier_run, lifecycle_barrier, mismatch,
                         open_runs, profiles, quiet, read_only, runner_names, schema_check)
from .release_host import LEDGER, UNPRIVILEGED, answered, limits


# The services a move starts and waits on; market-import starts with them, unwaited. live is among them: the IDE reads
# its socket (compose.yaml).
FIRST = ("ide", "ledger", "paper", "docker-api", "docker-api-mcp", "mcp", "docker-api-live", "live")
MARKET_IMPORT = "market-import"
# In $TRADE_DATA/deploy, put there by hand once, for the cutover from v0.9: the looks of v0.4 to v0.8, which v0.9's
# ledger does not hold (docs/plans/carry-holdout-looks-20261225.zh.md §3). The next line removes it.
SEED = "earlier-looks.json"
# Beside the journal: what the old ledger counted, {"archive": the journal's, "looks"}. Not in the journal, whose keys an
# earlier line's version checks when it drops a cutover that archived nothing (deploy/setup.py).
COUNTED = "generation-looks.json"
PROFILE = ("--profile", "mcp")  # mcp is off unless named (compose.yaml)
REPOSITORIES = tuple(f"ghcr.io/qoeop/trade-{name}" for name in ("ide", "service", "runtime", "docker-api"))
DOWN = ("", "created", "exited")  # a container's states in which nothing in it runs or is about to ("": there is none)
# Run in the ledger's image with Paper's profiles: the runs its Paper database holds without a seal, and how the names of
# its runs' containers begin (paper/runs.py names).
UNSEALED = ("import json\nfrom ledger import db, paper\nfrom paper import runs\nprofile = db.load_profile('paper')\n"
            "with db.connect(profile, 'reader') as conn:\n found = [{'id': run['paper_id'], "
            "'candidate': run['config'].get('candidate')} for run in paper.paper_runs(conn) if run['seal'] is None]\n"
            "print(json.dumps({'runs': found, 'prefix': 'trade-paper-' + runs.ledger_key(profile) + '-'}))")
# Run in an open run's runtime image and in the release's: what a runner writes that a Paper controller reads, nothing
# when it names none. No exit code says that: the docker CLI's own failures share them.
FORMATS = ("try:\n    from engine.config import RUNTIME_CONTRACT\n    from engine.paper_checkpoint import FORMAT\n"
           "    print(RUNTIME_CONTRACT, FORMAT)\nexcept ImportError:\n    pass")
REPLAY_AGE = timedelta(hours=1)  # a replay removes its own container right after it exits (replay/seams.py)
# Run in the ledger's container: what its first start's port answers (ledger/first_run.py; compose.yaml --setup).
FIRST_START = ("import http.client, json\nc = http.client.HTTPConnection('ledger', 8770, timeout=10)\n"
               "c.request('GET', '/api/setup/')\nvalue = json.load(c.getresponse())\n"
               "print(json.dumps({key: value.get(key) for key in ('state', 'local', 'refusal')}))")
FIRST_POLL = 5  # how often a first start just begun is looked at
# On every container a move starts beside the deployment (`beside`): one whose `docker run` was killed between making
# and starting it stays, and holds its image, until the next move's `clean`.
HELPER = "trade.setup.helper"
# In a service image: the replay runtime it pairs with, empty in one CI built without a pair (deploy/Dockerfile).
REPLAY_RUNTIME = Path("/etc/trade/replay-runtime")
MOVE_SECONDS, MOVE_POLL = 1800, 20  # how long a wait for the ledger lasts, and how often it looks
PORT_SECONDS = 60  # how long a ledger container just started may take to open its first-start port or be healthy
# In $TRADE_DATA/deploy: written by the first cutover of a ledger kept here. Its archives are the only copy of those
# lines, and a repository connected later publishes only the ledger then in use (plan §4.5), so from then on every
# cutover keeps every archive's ledgers, whatever the origin.
ARCHIVES_KEPT = "archives-kept"


class Refused(RuntimeError):
    """A step that must not run here now; `code` says which (the entry container passes it on)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def beside(args: tuple[str, ...] | list[str]) -> list[str]:
    """`docker` arguments, a `run`'s container labelled HELPER."""
    return ["run", "--label", HELPER, *args[1:]] if args[0] == "run" else [*args]


class Docker:
    def __init__(self, run=subprocess.run):
        self.run = run

    def __call__(self, *args: str, check: bool = True) -> str:
        result = self.run(["docker", *beside(args)], capture_output=True, text=True, check=False)
        if check and result.returncode != 0:
            raise RuntimeError(f"docker {shlex.join(args)} failed: {result.stderr.strip()}")
        return result.stdout if result.returncode == 0 else ""

    def inspect(self, kind: str, ids: list[str]) -> list[dict]:
        return json.loads(self(kind, "inspect", *ids)) if ids else []

    def result(self, *args: str) -> subprocess.CompletedProcess:
        """The whole outcome, a failure included (its stderr holds a product refusal)."""
        return self.run(["docker", *beside(args)], capture_output=True, text=True, check=False)


def read_env(path: Path) -> dict[str, str]:
    """The keys and values of a compose env file (images.env_line)."""
    return dict(found for line in path.read_text().splitlines() if (found := env_line(line)) is not None)


def runners(docker: Docker) -> list[str]:
    return [f"Paper runner {name}" for name in runner_names(docker)]


def paper_busy(docker: Docker, project: str = PROJECT) -> list[str]:
    """What a restart of paper or docker-api would interrupt: running Paper runners and a comparison in paper."""
    busy = runners(docker)
    papers = docker("ps", "-q", "--filter", f"label=com.docker.compose.project={project}",
                    "--filter", "label=com.docker.compose.service=paper").split()
    busy += ["a Paper comparison" for container in papers if "paper compare" in docker("top", container, check=False)]
    return busy


def containers(docker: Docker, project: str = PROJECT) -> list[dict]:
    """The project's containers, as Docker inspects them."""
    return docker.inspect("container", docker("ps", "-aq", "--filter",
                                              f"label=com.docker.compose.project={project}").split())


def ledger_health(docker: Docker, check: bool = True, ledger: str = LEDGER) -> str:
    """The ledger container's health, "" without a health check (or, unless `check`, without a container)."""
    return docker("inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", ledger,
                  check=check).strip()


def services(docker: Docker, project: str = PROJECT) -> dict[str, dict]:
    """The project's containers by service: state, compose config hash and the compose file that made it."""
    found = {}
    for item in containers(docker, project):
        labels = item["Config"]["Labels"] or {}
        found[labels.get("com.docker.compose.service", item["Name"])] = {
            "state": item["State"]["Status"], "hash": labels.get("com.docker.compose.config-hash"),
            "definition": labels.get("com.docker.compose.project.config_files", "")}
    return found


def compose(env: Path, definition: Path, project: str = PROJECT) -> list[str]:
    """A compose command of the deployment, mcp's profile included."""
    return ["compose", "-p", project, "--env-file", str(env.resolve()), "-f", str(definition.resolve()),
            *PROFILE]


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


def unstarted_helpers(docker: Docker) -> list[str]:
    """The helpers of a killed move that never started (HELPER). A move has none of its own when it asks: it waits for
    each, and one setup container runs at a time."""
    return docker("ps", "-aq", "--filter", f"label={HELPER}", "--filter", "status=created").split()


def removable(images: list[dict], kept: set[str]) -> list[dict]:
    """This repository's images that no container runs and nothing kept names: untagged, or tagged only pr-N.
    One with no name at all may be another project's."""
    out = []
    for image in images:
        names = [*(image.get("RepoTags") or []), *(image.get("RepoDigests") or [])]  # null before Docker 28
        ours = bool(names) and all(name.startswith(REPOSITORIES) for name in names)
        # The containerd image store lists repo@digest names among RepoTags too: they are not tags.
        tags = [tag.rsplit(":", 1)[1] for tag in image.get("RepoTags") or [] if "@" not in tag]
        if ours and image["Id"] not in kept and all(tag.startswith("pr-") for tag in tags):
            out.append(image)
    return out


def clean(docker: Docker, references: list[str], now: datetime, owned: set[str]) -> list[str]:
    """Remove what nothing uses: stale replay containers, a killed move's helpers that never started, dangling anonymous
    volumes of `owned` (those the deployment's containers mounted: another may be another project's), and this
    repository's images. Docker itself still refuses to remove an image any container uses (no --force)."""
    done = [f"container {name}" for name in stale_replays(docker, now) if docker("rm", "-v", name, check=False)]
    done += [f"container {name}" for name in unstarted_helpers(docker) if docker("rm", "-v", name, check=False)]
    volumes = docker("volume", "ls", "-q", "--filter", "dangling=true",
                     "--filter", "label=com.docker.volume.anonymous").split()
    done += [f"volume {volume}" for volume in volumes
             if volume in owned and docker("volume", "rm", volume, check=False)]
    kept = {item["Image"] for item in docker.inspect("container", docker("ps", "-aq").split())}
    for reference in references:
        identity = docker("image", "inspect", "-f", "{{.Id}}", reference, check=False).strip()
        if identity:
            kept.add(identity)
    images = docker.inspect("image", sorted(set(docker("image", "ls", "-aq", "--no-trunc").split())))
    going = {image["Id"]: sorted({*(image.get("RepoTags") or []), *(image.get("RepoDigests") or [])})
             for image in removable(images, kept)}
    for tags in going.values():  # exits 1 for a digest that went with the image's last tag, so what is left is asked
        docker("image", "rm", *tags, check=False)
    there = docker("image", "ls", "-aq", "--no-trunc").split() if going else []
    return done + [f"image {identity[:19]} ({', '.join(names)})" for identity, names in going.items()
                   if identity not in there]


def kept_references(docker: Docker, base: list[str], values: dict[str, str]) -> list[str]:
    """The images an update never removes: the definition's, the env file's, the replay image `main` names and the one
    this release's replays run on, which this container's own image names (REPLAY_RUNTIME)."""
    paired = REPLAY_RUNTIME.read_text().split() if REPLAY_RUNTIME.exists() else []  # none outside an image
    return [*values.values(), *docker(*base, "config", "--images").split(), "ghcr.io/qoeop/trade-runtime:main", *paired]


def kept_running(docker: Docker) -> str | None:
    """Why Paper's open runs cannot keep running through this move within the ledger's line (a cutover ends them
    instead), or None. The owner, 2026-12-12 (#5290), 「同线内升级不停运行」, and 2026-12-24 (#6274): a run stays on the
    runtime image it started on, resumed in its own containers, so new runs may start on another. The release's Paper
    controller must read what it writes: each run's image, asked in a container of its own, names the runtime contract
    and format (paper_checkpoint.FORMAT) this code names, the release's. RuntimeError when Docker could not be asked. A
    Paper operation in progress is asked apart (`in_progress`)."""
    images = {docker("inspect", "--format", "{{.Config.Image}}", name, check=False).strip()
              for name in runner_names(docker)} - {""}  # "": one that ended meanwhile
    read = images and subprocess.run([sys.executable, "-c", FORMATS], cwd=Path(__file__).resolve().parents[1],
                                     capture_output=True, text=True, check=True).stdout.split()
    for image in sorted(images):
        asked = docker.result("run", "--rm", "--network", "none", "--read-only", *limits("256m", "0.5"), *UNPRIVILEGED,
                              "--entrypoint", "python", image, "-c", FORMATS)
        if asked.returncode:
            raise RuntimeError(f"an open run's image could not be asked what it writes: {asked.stderr.strip()[-300:]}")
        written = asked.stdout.split()
        if not written or written != read:
            return (f"their runtime image {image} writes {' and '.join(written) or 'no format it names'}, and the "
                    f"release's Paper controller reads {' and '.join(read)}")
    return None


@contextmanager
def settled(docker: Docker, reader: list[str], project: str) -> Iterator[Callable[[], None]]:
    """Hold the Paper lifecycle lock (`reader` is `profiles`): an operation admitted before has finished and none
    begins; what it yields checks the lock is still held. Without a Paper controller there is nothing to hold."""
    image = docker("inspect", "--format", "{{.Config.Image}}", container("paper", project), check=False).strip()
    if not image:
        yield lambda: None
        return
    with lifecycle_barrier(["docker", *beside(barrier_run(reader, image))]) as held:
        held()
        yield held


def settle(docker: Docker, reader: list[str], project: str) -> None:
    """Take and release the Paper lifecycle lock, so what is listed afterwards shows every operation admitted before."""
    with settled(docker, reader, project):
        pass
    time.sleep(PAPER_LISTING_SECONDS)


def replays(docker: Docker) -> list[str]:
    """One "a replay" for each that runs."""
    return ["a replay"] * len(docker("ps", "-q", "--filter", "label=trade.runtime.contract",
                                     "--filter", "name=replay-").split())


def in_progress(docker: Docker, project: str, ends: bool = False) -> str | None:
    """Which Paper operation the Paper controller has in progress (paper_host.quiet), or None; ask after
    `settle`. A controller that is not there, created or exited has none, and the move's `up` starts it again: one an
    interrupted move left so must not hold the next (#6015). Nor must one whose ledger is so: it
    cannot list its runs, only a move starts the ledger again, and what it was amid it resumes or seals once started
    again (#6389); but a cutover without a ledger container could not seal the open runs it `ends`, and asks. One that
    restarts may be amid one: it is asked, and refuses by not answering. A run whose runner stopped is one, about to be
    resumed or sealed, unless the move `ends` runs: one that cannot resume stays so until its stop."""
    paper, ledger = (docker("inspect", "--format", "{{.State.Status}}", name, check=False).strip()
                     for name in (container("paper", project), container("ledger", project)))
    if paper in DOWN or ledger in DOWN and (ledger or not ends):
        return None
    listed = json.loads(docker("exec", container("paper", project), "python", "-c", CONTROLLER_PROBE, "/api/paper/runs", "paper:8767",
                               check=False) or "{}")
    if listed.get("status") != 200 or listed.get("runs") is not True:
        api = container("docker-api", project)
        proxy = docker("inspect", "--format", "{{.State.Status}}", api, check=False).strip()
        down = "" if proxy == "running" else (f": {api}, its way to Docker, is {proxy}; start it (docker start {api})"
                                              if proxy else f": {api}, its way to Docker, is gone")
        return f"the Paper controller did not list its runs ({answered(listed)}){down}"
    if not quiet(listed["starting"], [state for state in listed["states"] if not (ends and state == "ended")]):
        return ("a Paper operation is in progress (a run is starting, stopping, or about to be resumed or sealed; one "
                "that stays so did not resume, and is the user's to stop on the Paper page)")
    return None


def first_start(docker: Docker, ledger: str = LEDGER) -> dict:
    """What the ledger's first start answers now: its `state`, whether its ledger is kept here (`local`) and its
    `refusal`; {} when it does not answer (it serves, is not open yet, or is not there)."""
    answer = docker.result("exec", ledger, "python", "-c", FIRST_START)
    try:
        value = json.loads(answer.stdout) if answer.returncode == 0 else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def start_ledger(docker: Docker, base: list[str], page: tuple[str, ...] = (), sleep=time.sleep,
                 clock=time.monotonic, ledger: str = LEDGER) -> str:
    """Start the ledger, and the services of `page` with it, and wait at most MOVE_SECONDS while it starts; its health
    then. FIRST_START_REFUSED as soon as its first start was refused, which would otherwise read as starting until the
    wait is over. With `page`, the IDE's, the user may still answer it there: only a refusal that asks nothing of them
    ends the wait."""
    def refused() -> str | None:
        found = first_start(docker, ledger)
        why, state = found.get("refusal") or {}, found.get("state")
        if state != "blocked" and (state != "waiting" or page and not (found.get("local") and why)):
            return None
        return f"{why.get('code')}: {why.get('message')}" if why else "its log says why"
    if refused():  # by an earlier try: it waits for the page and takes no other start
        docker("stop", ledger)
    docker(*base, "up", "--detach", "ledger", *page)
    def restarts() -> int:
        return int(docker("inspect", "--format", "{{.RestartCount}}", ledger))
    deadline, before = clock() + MOVE_SECONDS, restarts()
    while (health := ledger_health(docker, ledger=ledger)) == "starting" and clock() < deadline:
        if why := refused():
            raise Refused("FIRST_START_REFUSED", f"the ledger's first start was refused ({why}); once that is fixed, "
                                                 "prepare again, which starts it again")
        sleep(FIRST_POLL)
        if restarts() > before + 1:  # Docker starts one that exits again at once; after a single exit it may go on
            return "restarting"
    return health


def left(data: Path) -> dict | None:
    """The journal of a cutover that did not end, checked; None without one."""
    journal = data / "deploy" / generation.JOURNAL
    if not journal.exists():
        return None
    value = json.loads(journal.read_text())
    keys, may = {"revision", "line", "archive", "phase", "market"}, {"origin", "looks"}  # looks: a later line's (#7090)
    if (not isinstance(value, dict) or not keys <= set(value) <= keys | may
            or value["phase"] not in generation.PHASES[:2] or not generation.ARCHIVE_NAME.fullmatch(value["archive"])
            or not isinstance(value["line"], str) or not generation.LINE.fullmatch(value["line"])
            or not isinstance(value["market"], (str, type(None))) or not isinstance(value.get("origin", ""), str)):  # market.json's text, put back as it was
        raise RuntimeError(f"{journal} is not a cutover journal this version writes; left as it is")
    return value


class Cutover:
    """A new data generation on this machine (deploy/generation.py; docs/plans/data-generation-in-release-
    20261123.zh.md, docs/plans/main-is-the-ledger-in-use-20261123.zh.md): when the admitted version is of a later line
    than this ledger, publish what the old ledger holds, check the research repository, stop every other service and
    publish again, have the old ledger count its looks at the market (`looks`), stop the ledger, archive its data under $TRADE_DATA/archive/, start the ledger alone (its first
    start archives the repository's `main` as the old line's branch and puts the new line's ledger on `main`, or
    fetches the one already there), put market.json back and keep only this archive. The journal
    $TRADE_DATA/deploy/generation.json lets the next update finish an interrupted cutover from its step."""

    def __init__(self, docker: Docker, env: Path, data: Path, sha: str, service: str, opener=None,
                 sleep=time.sleep, clock=time.monotonic, agreed: Callable[[], bool] = lambda: False,
                 note: Callable[[str], None] = print, project: str = PROJECT):
        self.project = project  # names.in_place: the old ledger's, LEDGER being the new line's
        self.ledger, self.paper = container("ledger", project), container("paper", project)
        self.docker, self.env, self.data, self.sha, self.service = docker, env, data, sha, service
        self.opener = opener or urllib.request.urlopen  # looked up now, so a patched urlopen reaches it
        self.sleep, self.clock = sleep, clock
        self.agreed = agreed  # whether the user's confirmation of this version in the IDE stands
        self.note = note  # says what the user must hear of the looks the new ledger counts
        self.journal = data / "deploy" / generation.JOURNAL
        self.wanted: dict = {}
        self.user = ""
        self.line: str | None = None  # the line of this ledger

    def pending(self) -> dict | None:
        """The journal of a cutover an earlier update left (`left`), which only a version of its line may finish."""
        value = left(self.data)
        if value is None:
            return None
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

    def assess(self, running: dict[str, dict]) -> tuple[dict[str, str], str]:
        """What the version does with this ledger (generation.place: "same" or "cutover"; "first" without
        one) and the databases its code does not read (their schema generation, "" when the refusal names none). Both
        are read by the version's own code, read-only, in containers of its service image."""
        item = running.get("ledger")
        if item is None:
            if (self.data / "dolt" / "service.json").exists():  # only whether it exists: it holds passwords
                current = self.data / "deploy" / "current" / "compose.yaml"  # none before a first update
                definition = current if current.exists() else Path(__file__).with_name("compose.yaml")
                raise RuntimeError(f"the ledger has data ({self.data / 'dolt'}) but no container, so its line cannot "
                                   f"be compared with the version's; start it (docker {' '.join(compose(self.env, definition, project=self.project))} "
                                   "up -d ledger) and prepare again")
            return {}, "first"  # a first start: there is nothing to compare
        if item["state"] != "running":
            raise RuntimeError("the ledger is not running, so its line cannot be compared with the version's; start "
                               f"it (docker start {self.ledger}) and prepare again")
        user = self.user = self.docker("inspect", "--format", "{{.Config.User}}", self.ledger).strip()
        self.docker("pull", "--quiet", self.service)
        named = read_env(self.env).get("TRADE_RESEARCH_ORIGIN")
        # Unnamed: the repository the ledger publishes to, or, with none, a ledger kept here (a first start leaves
        # no other ledger without one: ledger/service.py); named below once checked.
        base = named or self.where(user).get("remote") or generation.LOCAL
        self.wanted = generation.version(self.docker, self.service, base)
        found = {}
        for database in DATABASES:
            result = self.docker.result(*schema_check(self.service, profiles(user, self.data, self.project), database))
            if result.returncode:
                expected = mismatch(result.stderr)
                if expected is None:
                    raise RuntimeError(f"the version's ledger check of {database} failed: {result.stderr[-400:]}")
                found[database] = expected
        where = self.where(user)
        how = generation.place(where, self.wanted)
        if how == "unpublished":
            self.publish()
            where = self.where(user)
            how = generation.place(where, self.wanted)
            if how == "unpublished":
                raise RuntimeError("the ledger has not published to main; publish it (`ledger publish`) and update "
                                   "again")
        self.line = where.get("line")
        if found and how != "cutover":
            raise RuntimeError(f"version {self.sha} reads another schema generation of {' and '.join(sorted(found))} "
                               f"within this ledger's line {self.wanted['line']}; a schema change needs a new line (a "
                               "new minor version before 1.0). Nothing was changed")
        if not named:
            write_env(self.env, {"TRADE_RESEARCH_ORIGIN": base})  # once: every line is a branch of it
        return found, how

    def where(self, user: str) -> dict:
        """Where the ledger publishes (ledger/publish.py where), read by the version's own code."""
        result = self.docker.result(*read_only(profiles(user, self.data, self.project)), "--entrypoint", "python", self.service,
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
        result = self.docker.result("exec", self.ledger, "python", "-m", "cli.main", "ledger", "publish", "--ledger",
                                    "research")
        try:
            remote = json.loads(result.stdout).get("remote") if result.returncode == 0 else None
        except ValueError:
            remote = None
        if not isinstance(remote, str):
            print(f"The ledger's publish failed: {result.stderr.strip()[-300:]}", flush=True)
            return None
        print(f"Published the ledger to {remote}", flush=True)
        return remote

    def looks(self, line: str) -> list[dict]:
        """The looks the running old ledger, of a line before `line`, and the lines before it counted, by its own version's
        code (`ledger looks`): the new ledger reads none of the old one's tables, and its holdout gate goes on counting."""
        result = self.docker.result("exec", self.ledger, "python", "-m", "cli.main", "ledger", "looks", "--ledger", "research")
        try:
            if result.returncode:
                raise ValueError(result.stderr.strip()[-300:])
            return generation.looks(json.loads(result.stdout), line)
        except ValueError as error:
            raise RuntimeError("the old ledger did not count its looks at the market, which the new line's holdout gate "
                               f"needs ({error}); update to the last version of its own line first, then to this one. "
                               "Its data was not archived") from error

    def told(self, line: str, looks: list[dict]) -> None:
        """Say what the new ledger counts, by its own `ledger looks`, and remove SEED once it holds it. A ledger fetched
        from `main`, which another computer's cutover made, keeps its own count whatever this one was told."""
        result = self.docker.result("exec", LEDGER, "python", "-m", "cli.main", "ledger", "looks", "--ledger", "research")
        if result.returncode:
            raise RuntimeError(f"the new ledger did not say what it counts ({result.stderr.strip()[-300:]}); prepare "
                               "again (the cutover resumes here)")
        held = json.loads(result.stdout)["looks"]
        given = [*looks, *(row for row in self.seed(line, []) if row not in looks)]  # one put there too late too
        lost = [row for row in given if row not in held]
        self.note(f"The new ledger counts {sum(row['trials'] for row in held)} looks at the market of lines "
                  f"{', '.join(sorted({row['line'] for row in held})) or 'none'}")
        if lacking := generation.uncounted(line, {row["line"] for row in held}):
            self.note(f"NOTE: {lacking}")
        if lost:
            self.note(f"WARNING: it does not count {sum(row['trials'] for row in lost)} looks of lines "
                      f"{', '.join(sorted({row['line'] for row in lost}))} that this computer's old ledger or {SEED} gave, "
                      "which came after it was made, or main already held it; its count is fixed. Its holdout gate is lower "
                      "than it should be; report it")
        else:
            (self.data / "deploy" / SEED).unlink(missing_ok=True)  # it would count its lines twice at the next cutover

    def seed(self, line: str, counted: list[dict]) -> list[dict]:
        """The rows of SEED, none without it; refused when `counted` holds one of its lines."""
        path = self.data / "deploy" / SEED
        try:
            rows = generation.looks(json.loads(path.read_text()), line) if path.exists() else []
        except (OSError, ValueError) as error:
            raise RuntimeError(f"{path} does not give the looks of earlier lines ({error}); correct or remove it") from error
        if both := sorted({row["line"] for row in rows} & {self.line, *(row["line"] for row in counted)}):
            raise RuntimeError(f"{path} counts line {', '.join(both)}, which the old ledger counts itself; correct or "
                               "remove it")
        return rows

    def healthy(self) -> None:
        """Start the stopped ledger container as it is and wait until its health check passes."""
        self.docker("start", self.ledger)
        deadline = self.clock() + MOVE_SECONDS
        while ledger_health(self.docker, ledger=self.ledger) != "healthy":
            if self.clock() > deadline:
                raise RuntimeError(f"the old ledger did not answer healthy within {MOVE_SECONDS} s of its start, so "
                                   "its Paper runs cannot be checked nor its last publish made before the cutover; look "
                                   "at its log and prepare again")
            self.sleep(MOVE_POLL)

    def settle_first_start(self) -> None:
        """Before the `up` that follows: wait for a first start under way to end, since `up` recreates the container of
        another definition (a new version, a changed env file) and could kill it between its steps; then stop a ledger
        whose first start failed, for `up` to start it again: it runs on and waits for the IDE's page, which the
        cutover stopped. A ledger that serves (no first-start port) goes on to `up` as it is."""
        begun, seen = self.clock(), False
        while True:
            state = first_start(self.docker).get("state") or ""
            if state in ("waiting", "blocked", "done"):
                break
            # An unanswered look says nothing while the container is short of healthy: one under way missed it, or the
            # container just started and its port is not open yet (a serving ledger is healthy well within PORT_SECONDS).
            if not state and not ((seen or self.clock() - begun < PORT_SECONDS)
                                  and ledger_health(self.docker, check=False) == "starting"):
                break
            if self.clock() - begun >= MOVE_SECONDS:
                raise RuntimeError(f"the ledger's first start is still under way after {MOVE_SECONDS} s, and replacing "
                                   f"its container could kill it between its steps; follow its log (docker logs "
                                   f"--follow {LEDGER}) and prepare again once it ends (the cutover resumes here). One that is "
                                   f"stuck: docker stop --time 600 {LEDGER} lets it clean up, then prepare again")
            if state and not seen:
                print(f"The ledger's first start is under way; waiting up to {MOVE_SECONDS} s for it to end", flush=True)
            seen = seen or bool(state)
            self.sleep(MOVE_POLL)
        if state in ("waiting", "blocked"):
            print("The ledger's first start failed before (its log says why); starting it again", flush=True)
            self.docker("stop", LEDGER)

    def begin(self, found: dict[str, str]) -> dict:
        """Everything the cutover needs before it changes anything; its journal."""
        line = self.wanted["line"]
        named = "".join(f"; it does not read this ledger's {database} (the version reads generation {expected or '?'})"
                        for database, expected in sorted(found.items()))
        print(f"Version {self.sha} publishes a ledger of line {line}{named}: it starts a new data generation",
              flush=True)
        local = self.wanted["origin"] == generation.LOCAL
        if local:
            print("The line's ledger: made here; the old line's ledger stays in the archive, which is kept", flush=True)
        elif self.publish() is None:
            # The old line's public copy must hold all of it before its local copy is archived and, a generation
            # later, removed.
            raise RuntimeError("the old ledger's publish failed, so its public copy may lack what this ledger holds; "
                               "fix the publish (the ledger's log, `ledger publish`) and prepare again; nothing was "
                               "changed")
        origin = self.wanted["origin"]
        state, held, main = ("absent", None, None) if local else generation.probe(origin, generation.MAIN, self.opener)
        if state == "absent" and not local:
            raise RuntimeError(f"the research repository {origin.removeprefix(generation.HOST)} does not exist on "
                               "DoltHub; create it once on dolthub.com (public), then prepare again; nothing was "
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
        counted = self.looks(line)  # before Paper stops: a version without the command is refused here
        seed = self.seed(line, counted)
        if lacking := generation.uncounted(line, {str(self.line), *(row["line"] for row in [*seed, *counted])}):
            self.note(f"NOTE: {lacking}. Until the old ledger is archived, {self.data / 'deploy' / SEED} can still give them")
        self.seal_paper()
        try:
            if not self.agreed():
                raise Refused("CONFIRM_IN_IDE", "the user took the confirmation of this version back in the IDE; "
                                                "nothing was archived, and Paper runs already ended stay sealed")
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
        except (OSError, RuntimeError):
            self.docker("start", self.paper, check=False)  # without a journal the earlier line goes on
            raise
        return journal

    def unsealed(self, reader: list[str]) -> list[dict]:
        """The Paper runs the ledger holds without a seal, whatever their containers and the controller say, read by the
        running ledger's own code (its Paper database may be of an earlier schema than this version's). Refused while
        another ledger's runner runs, which this controller cannot stop."""
        image = self.docker("inspect", "--format", "{{.Config.Image}}", self.ledger).strip()
        found = json.loads(self.docker(*read_only(reader), "--entrypoint", "python", image, "-c", UNSEALED))
        if other := [name for name in runner_names(self.docker) if not name.startswith(found["prefix"])]:
            raise Refused("BUSY", f"not idle (another ledger's Paper runner {', '.join(other)}); prepare again once "
                                  "they end; nothing was archived")
        return found["runs"]

    def paper_stopped(self, reader: list[str]) -> bool:
        """Stop the Paper controller under its lifecycle lock, which a start declares its run in, unless a run began
        before the lock (False). Refused for a replay or a comparison, or a lock not taken or lost: it runs on."""
        stopped = False
        try:
            with settled(self.docker, reader, self.project) as held:
                if self.unsealed(reader) or runners(self.docker):
                    return False
                if busy := paper_busy(self.docker, self.project) + replays(self.docker):
                    raise RuntimeError(", ".join(busy))
                stopped = True
                self.docker("stop", self.paper)
                held()
        except Refused:
            raise
        except RuntimeError as error:
            if stopped:
                self.docker("start", self.paper)
            raise Refused("BUSY", f"not idle ({error}); prepare again once they end; nothing was archived") from error
        return True

    def seal_paper(self) -> None:
        """End the old generation's Paper runs before its archive (the owner, 2026-12-01, 「要改的」), while the user's
        confirmation stands (`agreed`): ask the Paper controller, started if it is down, to stop each run it has not
        sealed (paper_host.open_runs: its working orders cancelled, then sealed with its journal and runner log into
        the Paper database the archive keeps), until the ledger holds none unsealed and no runner runs. Then the
        controller stops (paper_stopped): no run begins after the last look. Refused with nothing archived, the
        services going on, when a run does not seal in time."""
        user = self.docker("inspect", "--format", "{{.Config.User}}", self.ledger).strip()
        reader = profiles(user, self.data, self.project)
        asked: dict[int, str] = {}
        deadline, why = self.clock() + MOVE_SECONDS, ""
        while True:
            down = self.docker("inspect", "--format", "{{.State.Status}}", self.paper, check=False).strip() in DOWN
            runs, left = self.unsealed(reader), runners(self.docker)
            if not runs and not left:
                if down or self.paper_stopped(reader):  # nothing can start a run
                    break
                continue  # one began before the lock: it ends too
            named = ", ".join(f"run {run['id']} ({run.get('candidate')}{asked.get(run['id'], '')})"
                              for run in runs) or ", ".join(left)
            if not self.agreed():
                raise Refused("BUSY", f"not idle (Paper {named}): the user's confirmation of this version in the IDE, "
                                      "which lets the move end them, is not there; prepare again once they end, or "
                                      "once it is confirmed; nothing was archived")
            if self.clock() > deadline:
                raise Refused("PAPER_NOT_SEALED", f"Paper did not stop and seal {named} within {MOVE_SECONDS} s"
                                                  f"{f': {why}' if why else ''}. Nothing was archived and the services "
                                                  "still run the earlier version. The Paper page and the paper "
                                                  f"service's log (docker logs {self.paper}) say why; prepare again once "
                                                  "the page shows it sealed")
            if down:  # with its way to Docker, which a stopped project has down too
                self.docker("start", container("docker-api", self.project), self.paper)
            try:
                for run in open_runs(self.docker, self.paper):  # a stop being made answers as one; a refused one is asked again
                    if run["id"] not in asked:
                        print(f"Ending Paper run {run['id']} ({run.get('candidate')}) of the old data generation",
                              flush=True)
                    asked[run["id"]] = ("" if run.get("stop") in (None, 202) else
                                        f"; its stop answered HTTP {run['stop']}")
                why = ""
            except RuntimeError as error:  # one just started does not answer yet
                why = str(error)
            self.sleep(MOVE_POLL)
        if asked:
            print("The old generation's Paper runs are sealed", flush=True)

    def counted(self, journal: dict) -> list[dict]:
        """The looks COUNTED holds for this cutover; without them the new ledger would count from zero, so nothing goes
        on."""
        path = self.data / "deploy" / COUNTED
        held = json.loads(path.read_text()) if path.exists() else {}
        if held.get("archive") != journal["archive"]:  # none, or one a dropped cutover left
            raise RuntimeError(f"{path} holds no count of the old ledger's looks at the market for this cutover, and its "
                               "container is not there to count them; the cutover does not go on without it. Report it")
        return held["looks"]

    def retire(self) -> None:
        """Remove what an EARLIER project (names.py) left, once the line's ledger runs: its stopped containers, its
        networks and its volumes, by their fixed names. None of it holds what a start does not write again, and Dolt's
        data is not among it. What another container still uses stays and is named, never forced."""
        def volumes() -> list[str]:
            held = self.docker("volume", "ls", "--format", "{{.Name}}").split()
            return [name for key in names.EARLIER_VOLUMES if (name := names.volume(key, names.EARLIER)) in held]

        def networks() -> list[str]:
            held = self.docker("network", "ls", "--format", "{{.Name}}").split()
            return [name for key in names.EARLIER_NETWORKS if (name := names.network(key, names.EARLIER)) in held]
        left = self.docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={names.EARLIER}").split()
        if left:
            self.docker("rm", "--force", *left)
        for name in volumes():
            self.docker("volume", "rm", name, check=False)
        # Every open Agent session's entry container joined `mcp`, whose one service is gone: it joins the new one.
        mcp = names.network("mcp", names.EARLIER)
        if mcp in networks():
            for joined in self.docker("network", "inspect", "--format", "{{range $id, $_ := .Containers}}{{$id}} {{end}}",
                                      mcp).split():
                self.docker("network", "disconnect", "--force", mcp, joined, check=False)
        for name in networks():
            self.docker("network", "rm", name, check=False)
        if used := [*volumes(), *networks()]:
            print(f"Still used by another container, so not removed: {', '.join(used)}", flush=True)

    def run(self, journal: dict, base: list[str], before: list[str], stand: Callable[[], None]) -> None:
        """The cutover from the journal's step; every step can run again after an interruption. `base` is the version's
        compose command, `before` the earlier line's own; `stand` names the version, only once the archive is made."""
        archive = self.data / generation.ARCHIVE / journal["archive"]
        # A ledger kept here publishes nothing, and its archives are the only copy of its earlier lines. The journal
        # names its origin (pending() refused an env file that changed since); an older journal's is the env file's.
        local = journal.get("origin", read_env(self.env).get("TRADE_RESEARCH_ORIGIN")) == generation.LOCAL
        if journal["phase"] == "archiving":
            state = services(self.docker, self.project).get("ledger", {}).get("state")
            if state is not None:  # asked again: an interrupted cutover's services may have started since its journal
                if state != "running":
                    self.healthy()
                self.seal_paper()
            # Nothing else writes the ledger once the other services stop: publish what it holds then, since its new
            # line's first start replaces main with the new ledger. A ledger container that is gone was removed here
            # after that; one that stopped (here, or since an interruption) started again above.
            if others := sorted(services(self.docker, self.project).keys() & hashes(self.docker, before).keys() - {"ledger"}):
                self.docker(*before, "stop", *others)
            if state is not None and not local and self.publish() is None:
                raise RuntimeError("the old ledger's publish after the other services stopped failed, so main may lack "
                                   "what it holds; fix the publish and prepare again (the cutover resumes here)")
            if state is not None:  # written before the ledger goes, for a later step to find
                own = self.looks(journal["line"])  # a SEED put there since the cutover began counts too
                write_file(self.data / "deploy" / COUNTED, json.dumps(
                    {"archive": journal["archive"], "looks": [*self.seed(journal["line"], own), *own]}) + "\n")
            self.counted(journal)
            self.docker(*before, "stop")
            self.docker("rm", "--force", self.ledger, check=False)  # it holds the volume
            generation.archive_data(self.docker, self.data, journal["archive"], self.service,
                                    source=names.volume("dolt-data", self.project))
            journal = {**journal, "phase": "archived"}
            write_file(self.journal, json.dumps(journal) + "\n")
            print(f"Archived the ledger's data in {archive}", flush=True)
        looks = self.counted(journal)
        stand()
        # After the archive, which takes what the directory holds.
        write_file(self.data / "dolt-backups" / generation.EARLIER_LOOKS, json.dumps(
            {"line": journal["line"], "looks": looks}) + "\n")
        self.docker(*base, "pull", "--quiet")
        # The ledger alone first: its first start refuses a profile directory holding any profile, and the other
        # services read market.json, which goes back once it is up.
        self.settle_first_start()
        health = start_ledger(self.docker, base, sleep=self.sleep, clock=self.clock)
        if health not in ("", "healthy"):
            raise RuntimeError(f"the line's ledger is {health} after its wait, so its first start is not done; look at "
                               "its log and prepare again (the cutover resumes here)")
        if self.project != PROJECT:  # interrupted from here on, the containers still say where the data is and that mcp
            self.docker(*base, "create")  # is wanted (entry/docker_api.py services_home, main): the new before the old go
        self.retire()
        market = self.data / "ledgers" / "market.json"
        if journal["market"] is not None and not market.exists():
            write_file(market, journal["market"])
        kept = local or (self.data / "deploy" / ARCHIVES_KEPT).exists()
        removed = self.docker(*generation.pruner(self.data, journal["archive"], self.service, kept)).strip()
        self.told(journal["line"], looks)
        self.journal.unlink()
        (self.data / "deploy" / COUNTED).unlink(missing_ok=True)
        print(f"New data generation started; old data in {archive}"
              + (f"; removed {'the market data of older archives' if kept else 'older archives'} {removed}"
                 if removed else ""), flush=True)


EARLIER_REMEDY = ("move its running ledger on with a version of a later line; where its containers are gone, start them "
                  "again with the version that made them first")


def only_by_cutover(project: str, how: str) -> str | None:
    """Why a move that is no cutover (`how`) may not touch a deployment named by an EARLIER project: the new project
    would start beside it, on an empty ledger. None where it may."""
    if project == PROJECT or how == "cutover":
        return None
    return (f"this engine holds compose project {project}'s containers or its ledger's volume "
            f"{names.volume('dolt-data', project)}, which only a new line's data generation moves to {PROJECT}, and this "
            "version starts none here")
