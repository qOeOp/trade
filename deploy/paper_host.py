"""The Paper controller release boundary. Strategy containers are inspect-only here."""

from contextlib import contextmanager, suppress
import json
from pathlib import Path
import re
import select
import subprocess

from .release_host import (BACKEND, DOCKER_API_NETWORK, LEDGER, PAPER_ROUTER, UNPRIVILEGED, Config, DockerHost,
                           RUNTIME_REF, answered, contained, limits, durable_json, printed_refusal, proxy, revision,
                           router, until_ready, upstream)
from .refusals import DockerFailure, ReaderFailure

# Like release_host.PROBE: selected public facts, the HTTP status or the error class, never a body.
# The listing's facts are whether it is a list, how many runs are starting and each run's state (`quiet`). The optional
# second argument is the Host the controller is asked under (a workstation's allows only paper:8767).
CONTROLLER_PROBE = """import json,sys,urllib.error,urllib.request
path,host=sys.argv[1],(sys.argv[2:] or ["paper-router:8767"])[0]
try:
 with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8767"+path,headers={"Host":host}),timeout=20) as r:
  d=json.load(r)
  runs=d.get("runs") if isinstance(d.get("runs"),list) else None
  out={"status":r.status,"runs":runs is not None,"starting":len(d.get("starting") or []),"states":[x.get("state") for x in runs or []]} if path.endswith("/runs") else {"status":r.status,"runtime":d.get("runtime"),"active":d.get("active")}
except urllib.error.HTTPError as e:
 e.close(); out={"status":e.code}
except Exception as e:
 out={"status":None,"error":type(e).__name__}
print(json.dumps(out))
"""
# Run in a Paper controller: the runs it has not sealed (id, candidate, state), each asked to stop (paper serve's POST
# .../stop, whose `paper stop` cancels the run's working orders and seals it with its journal and runner log). Like
# CONTROLLER_PROBE: a stop's or the listing's HTTP status, or the error class.
CONTROLLER_STOP = """import json,urllib.error,urllib.request
base,head="http://127.0.0.1:8767/api/paper/runs",{"Host":"paper:8767","Content-Type":"application/json"}
def call(url,data=None):
 with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=head),timeout=60) as r:
  return json.load(r)
try:
 runs=[{"id":int(x["paper_id"]),"candidate":x.get("candidate"),"state":x["state"]} for x in call(base)["runs"] if x["state"]!="sealed"]
 for x in runs:
  try:
   call(base+"/"+str(x["id"])+"/stop",b"{}"); x["stop"]=202
  except urllib.error.HTTPError as e:
   e.close(); x["stop"]=e.code
 out={"status":200,"runs":runs}
except urllib.error.HTTPError as e:
 e.close(); out={"status":e.code}
except Exception as e:
 out={"status":None,"error":type(e).__name__}
print(json.dumps(out))
"""
PAPER = "trade-release-paper-"
CONTROLLERS = "trade-ide_trade-paper-controller"
# The databases a version reads on the host's ledger service, each by its profile in CONTROLLERS.
DATABASES = ("research", "paper")
# glibc arenas of the controller (compose.yaml's paper service alike): each request thread otherwise takes its own, up to
# 8 per CPU, and keeps its peak; measured in the release image, a page's streams left 477 MiB instead of 134 (#4901).
MALLOC_ARENAS = 2
GENERATION = re.compile(r"[0-9]{1,4}\Z")
PAPER_LISTING_SECONDS = 3  # past the Paper controller's listing cache (paper/serve.py LIST_SECONDS)
# Paper states whose run the controller is about to stop, resume or seal: a lifecycle operation is due.
PAPER_OPERATIONS = frozenset({"stopping", "ended", "unsealed"})


def quiet(starting: int, states) -> bool:
    """No Paper operation is in progress: no run is starting, stopping, or ended or unsealed and so about to be resumed
    or sealed. Open runs and their containers are allowed (the user, 2026-11-16, 「放宽」): runners never reach the
    ledger, and what the controller does with an open run across a restart either fails before any effect or replays,
    and is retried every 15 s. Both the release host's service moves and a workstation's update ask it."""
    return not starting and not any(state in PAPER_OPERATIONS for state in states)


def barrier_run(reader: list[str], service: str) -> list[str]:
    """`docker run` arguments of the disposable helper that holds the Paper lifecycle lock (paper/release.py barrier)
    with `reader` (`profiles`) in a container of service image `service`. It has no Docker socket, run writes or role."""
    return ["run", "--rm", "-i", "--init", "--read-only", *limits("512m", "0.5"), "--oom-score-adj", "500", *reader,
            "--entrypoint", "python", service, "-m", "paper.release", "barrier", "--ledger=paper"]


@contextmanager
def lifecycle_barrier(command: list[str]):
    """Hold the Paper lifecycle lock through `command` (a `docker` invocation of `barrier_run`) and yield `held`, which
    checks it is still held: a lifecycle operation admitted before it has finished, and none begins while it holds."""
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1
    )
    assert process.stdin is not None and process.stdout is not None  # both are PIPE
    stdin, stdout = process.stdin, process.stdout

    def read(expected: str, seconds: int = 20) -> None:
        if not select.select([stdout], [], [], seconds)[0] or stdout.readline().strip() != expected:
            raise RuntimeError("Paper lifecycle barrier was lost or did not become ready")

    def held() -> None:
        if process.poll() is not None:
            raise RuntimeError("Paper lifecycle barrier process exited")
        stdin.write("held\n")
        stdin.flush()
        read("held")

    try:
        read("locked", 150)
        held()
        yield held
    finally:
        with suppress(OSError):
            stdin.close()
        process.stdin = None
        try:
            process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.communicate(timeout=15)
        if process.returncode != 0:
            raise RuntimeError("Paper lifecycle barrier did not release cleanly")


def open_runs(docker, name: str) -> list[dict]:
    """The runs Paper controller `name` has not sealed, each asked to stop first (CONTROLLER_STOP): a new
    data generation's cutover ends the old generation's runs this way (the owner, 2026-12-01). `docker(*args)` returns
    what the command printed."""
    value = json.loads(docker("exec", name, "python", "-c", CONTROLLER_STOP))
    if value.get("status") != 200 or not isinstance(value.get("runs"), list):
        raise RuntimeError(f"the Paper controller {name} did not list its runs ({answered(value)})")
    return value["runs"]


def runner_names(docker) -> list[str]:
    """The containers of the Paper runners that run. `docker(*args)` returns what the command printed."""
    return docker("ps", "--filter", "label=trade.paper.role=runner", "--format", "{{.Names}}").split()


def route_config(name: str, freeze: str | None = None) -> dict:
    """The Paper controller and its write barrier: all POSTs, run starts only, or none."""
    revision(name, PAPER)
    routes = []
    if freeze:
        match = {"method": ["POST"]}
        if freeze == "starts":
            match["path"] = ["/api/paper/runs"]
        elif freeze != "all":
            raise RuntimeError("unknown Paper write barrier")
        routes.append(
            {
                "match": [match],
                "handle": [
                    {
                        "handler": "static_response",
                        "status_code": 503,
                        "headers": {"Content-Type": ["application/json"], "Retry-After": ["5"]},
                        "body": '{"code":"PAPER_UPGRADING","message":"Paper release is in progress; existing strategies continue"}',
                    }
                ],
            }
        )
    routes.append(proxy(name, 8767, headers={"request": {"set": {"Host": ["paper:8767"]}}}))
    return router("paper", 8767, routes)


def route_name(config: dict) -> str:
    return upstream(config, "paper", 8767, PAPER)


def runtime_default(args: list[str]) -> str:
    """The runtime image a Paper controller starts new runs with, read from its command."""
    ref = next((arg.split("=", 1)[1] for arg in args if arg.startswith("--runtime=")), None)
    if ref is None and "--runtime" in args:
        ref = args[args.index("--runtime") + 1]
    if not ref or not RUNTIME_REF.fullmatch(ref):
        raise RuntimeError("Paper controller has no fixed runtime default")
    return ref


def profiles(user: str, data: Path) -> list[str]:
    """`docker` arguments of a container run as `user` with Paper's profiles (the research reader among them)."""
    return ["--user", user, *UNPRIVILEGED, "--network", BACKEND, "--env", "TRADE_DOLT_HOST=ledger",
            "--env", "TRADE_LEDGER_HOME=/run/trade/paper-profiles",
            "--mount", f"type=volume,src={CONTROLLERS},dst=/run/trade/paper-profiles,readonly",
            "--mount", f"type=volume,src={CONTROLLERS},dst={data / 'dolt'},readonly"]


def read_only(reader: list[str]) -> list[str]:
    """`docker run` arguments, up to its image, of a disposable read-only container with `reader` (`profiles`)."""
    return ["run", "--rm", "--init", "--read-only", "--tmpfs", "/tmp:rw,nosuid,size=16777216", *reader,
            "--env", "HOME=/tmp"]


def schema_check(service: str, reader: list[str], database: str) -> list[str]:
    """The version of service image `service`'s `ledger service check` (the ledger's health check) of `database`."""
    return [*read_only(reader), *limits("256m", "0.5"), service, "python", "-m", "cli.main", "ledger", "service",
            "check", "--ledger", database]


def mismatch(stderr: str) -> str | None:
    """The generation a failed check's SCHEMA_MISMATCH refusal expects ("" when it names none); None otherwise."""
    refusal = printed_refusal(stderr)
    if refusal is None or refusal["code"] != "SCHEMA_MISMATCH":
        return None
    expected = refusal.get("expected")
    return expected if isinstance(expected, str) and GENERATION.fullmatch(expected) else ""


class PaperHost(DockerHost):
    ROUTER = PAPER_ROUTER
    ROUTES = "paper-router"
    ROUTE_MODE = 0o644  # public routing metadata, read by the unprivileged controller
    route_config = staticmethod(route_config)
    route_name = staticmethod(route_name)

    def __init__(self, config: Config):
        super().__init__(config)
        self.web = DockerHost(config)  # the Web's router, whose route says whether the Web release committed

    def known(self, names: set[str]) -> None:
        for value in (self.disk_config(), self.live_config()):
            name = route_name(value)
            if name not in names or value not in [route_config(name, f) for f in (None, "all", "starts")]:
                raise RuntimeError("Paper router has an independent change; preserve transaction")

    def pending(self, candidate: str, previous: str) -> None:
        self.known({candidate, previous})
        if route_config(candidate) in (self.disk_config(), self.live_config()):
            raise RuntimeError("uncommitted Paper candidate was independently unfrozen; preserve transaction")

    def phase(self, name: str, live_freeze: str | None, disk_freeze: str | None) -> None:
        if self.live_config() != route_config(name, live_freeze) or self.disk_config() != route_config(
            name, disk_freeze
        ):
            raise RuntimeError("Paper router changed during handoff; preserve transaction")

    def write_route(self, file: str, config: dict) -> None:
        self.routes.mkdir(exist_ok=True)
        self.routes.chmod(0o755)
        super().write_route(file, config)

    def switch(self, name: str, freeze: str | None = None) -> None:
        self.reload(route_config(name, freeze))
        if self.live_config() != route_config(name, freeze):
            raise RuntimeError("Paper router did not select its intended configuration")

    def normalize(self) -> None:
        name = self.disk_route()
        self.known({name})
        if self.disk_config() != route_config(name) or self.live_config() != route_config(name):
            self.persist_route(name)
            self.switch(name)

    def checked(self, name: str, prefix: str = PAPER) -> dict:
        return super().checked(name, prefix)

    def start(self, name: str) -> None:
        self.checked(name)
        if not self.inspect(name)["running"]:
            self.docker("start", name)

    def stop(self, name: str) -> None:
        self.checked(name)
        if self.inspect(name)["running"]:
            self.docker("stop", "--time", "30", name)

    def common(self) -> list[str]:
        # The service identity (TRADE_UID:TRADE_GID) the ledger runs as, which owns the execution records;
        # read from the ledger so that a new host's first controller has one too.
        user = self.docker("inspect", "--format", "{{.Config.User}}", LEDGER)
        if not user or any(char not in "0123456789:" for char in user):
            raise RuntimeError("the ledger service has no numeric unprivileged UID/GID")
        return profiles(user, self.config.data)

    def create_controller(self, name: str, service: str, runtime: str) -> None:
        revision(name, PAPER)
        self.discard_failed(name, PAPER)
        market = self.state / "paper-market.json"
        durable_json(market, {"name": "market", "holds": "market", "kind": None, "root": str(self.config.data / "market")}, mode=0o644)
        self.docker(
            "create",
            "--name",
            name,
            "--init",
            # `paper serve` (354 MiB at handoff) and Gate B's comparison, its child, each times 1.5: the comparison as
            # runtime.container.compare_child_mib sizes Live's for a run 90 days past its warm-up (#5241).
            *contained("3136m", "0.75"),
            *self.common(),
            "--oom-score-adj",
            "500",
            "--env",
            "DOCKER_HOST=tcp://docker-api:2375",
            "--env",
            "DOCKER_CONFIG=/tmp/docker-public",
            "--env",
            f"TMPDIR={self.config.data / 'paper-tmp'}",
            "--env",
            f"HOME={self.config.data / 'paper-tmp'}",
            "--env",
            f"MALLOC_ARENA_MAX={MALLOC_ARENAS}",
            *(("--env", f"TRADE_PAPER_MEMORY={self.config.paper_memory}") if self.config.paper_memory else ()),
            "--mount",
            f"type=bind,src={market},dst=/run/trade/paper-market.json,readonly",
            "--mount",
            f"type=bind,src={self.config.data / 'dolt/paper'},dst={self.config.data / 'dolt/paper'}",
            "--mount",
            f"type=bind,src={self.config.data / 'paper-tmp'},dst={self.config.data / 'paper-tmp'}",
            "--mount",
            f"type=bind,src={self.config.data / 'market'},dst={self.config.data / 'market'},readonly",
            "--mount",
            f"type=bind,src={self.routes},dst=/run/trade/paper-release,readonly",
            service,
            "python",
            "-m",
            "cli.main",
            "paper",
            "serve",
            "--ledger=paper",
            "--research-ledger=research",
            "--host=0.0.0.0",
            "--allow-host=paper-router:8767",
            "--allow-host=paper:8767",
            "--market=/run/trade/paper-market.json",
            f"--runtime={runtime}",
            "--release-route=/run/trade/paper-release/active.json",
            f"--release-name={name}",
        )
        self.docker("network", "connect", DOCKER_API_NETWORK, name)

    def generations(self, service: str) -> dict[str, str]:
        """The databases on the host's ledger service that the version of service image `service` does not read: each
        one its own `ledger service check` (the ledger's health check) refuses with SCHEMA_MISMATCH, mapped to the
        schema generation that version expects ("" when its refusal names none). The check runs read-only in a
        container of that image with the Paper controller's profiles. Any other failure raises."""
        found = {}
        for database in DATABASES:
            try:
                self.docker(*schema_check(service, self.common(), database), timeout=180)
            except DockerFailure as error:
                expected = mismatch(error.stderr)
                if expected is None:
                    raise
                found[database] = expected
        return found

    def runtime(self, name: str) -> str:
        return runtime_default(json.loads(self.docker("inspect", "--format", "{{json .Config.Cmd}}", name)))

    def controller_health(self, name: str) -> None:
        """Its runs listing (which reads the Paper database on the ledger service and Docker through docker-api),
        then its health: the runtime default and whether it is the routed controller. A failure is ReaderFailure."""
        if self.reply(name, "/api/paper/runs").get("runs") is not True:
            raise ReaderFailure("Paper controller", "/api/paper/runs", "no run list")
        found = self.reply(name, "/api/paper/health")
        if found.get("runtime") != self.runtime(name):
            raise ReaderFailure("Paper controller", "/api/paper/health", "another runtime")
        if found.get("active") is not (self.disk_route() == name):
            raise ReaderFailure("Paper controller", "/api/paper/health", "another active state")

    def stop_runs(self) -> list[dict]:
        """The routed controller's runs not sealed yet, each asked to stop (open_runs)."""
        return open_runs(lambda *args: self.docker(*args, timeout=180), self.disk_route())

    def reply(self, name: str, path: str) -> dict:
        """CONTROLLER_PROBE's facts at `path` when the controller answered 200; else ReaderFailure."""
        value = json.loads(self.docker("exec", name, "python", "-c", CONTROLLER_PROBE, path, timeout=30))
        if value.get("status") != 200:
            raise ReaderFailure("Paper controller", path, answered(value))
        return value

    def warm_controller(self, name: str, protected: dict) -> None:
        until_ready(lambda: self.controller_health(name), 180, 3, lambda: self.ensure_protected(protected))

    def barrier(self, service: str):
        """The Paper lifecycle lock (lifecycle_barrier), held by a helper of service image `service`."""
        return lifecycle_barrier(["docker", "--config", str(self.state / "docker"), "--host",
                                  "unix:///var/run/docker.sock", *barrier_run(self.common(), service)])
