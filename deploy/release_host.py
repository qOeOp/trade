"""The Docker boundary of the release plane: fixed names, routes, image admission and the pruning of every managed
kind. WebHost (web_host.py) and PaperHost build on it, LiveHost holds the WebHost; Live reads its names and routes."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from .durable import durable_copy, durable_json, sync_directory
from .refusals import DockerFailure, HostCondition, ReleaseRefusal
from .registry import Registry


REVISION = re.compile(r"[0-9a-f]{40}\Z")
# A product version, X.Y.Z (pyproject.toml): ASCII digits, no leading zeros. The isolated packages, release-ready.cjs,
# release.yml and the IDE page's ConfirmCutover.tsx keep copies of FORM; tests/test_version_form.py pins them to it.
FORM = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
VERSION = re.compile(FORM + r"\Z")
WEB = "trade-release-web-"
# What compose (project `trade-ide`, deploy/compose.yaml and deploy/remote/) names: fixed, not settings.
LEDGER = "trade-ide-ledger-1"
MARKET_IMPORT = "trade-ide-market-import-1"
ROUTER = "trade-ide-ide-router-1"
PAPER_ROUTER = "trade-ide-paper-router-1"
DOCKER_API = "trade-ide-docker-api-1"
EXEC = "trade-ide-exec-1"  # the execution interface for the trade-exec SSH account (remote/compose.yaml `exec`)
EXEC_SOCKET = "/run/trade-exec/api.sock"  # its socket, in its container
OAUTH2, EDGE = "trade-ide-oauth2-1", "trade-ide-edge-1"
DOCKER_API_NETWORK = "trade-ide_docker-api"
BACKEND = "trade-ide_default"
FRONTEND = "trade-ide_frontend"
READERS = "trade-ide_trade-ledger-readers"
MARKET_STATUS = "trade-ide_trade-market-import"  # market-import's volume, its status file for the Web status bar
WARM_SECONDS, PROBE_SECONDS = 1800, 5  # how long a candidate may take to warm, and the interval between probes
# CD serves the author's own deployment only: the source, image names and digest patterns below are the
# author's repository and GHCR namespace, deliberately not settings (deploy/remote/README.md, Who this is for).
SOURCE = "https://github.com/qOeOp/trade"
IMAGE = "ghcr.io/qoeop/trade-ide"
IMAGE_REF = re.compile(re.escape(IMAGE) + r"@sha256:[0-9a-f]{64}\Z")
SERVICE_REF = re.compile(r"ghcr\.io/qoeop/trade-service@sha256:[0-9a-f]{64}\Z")
RUNTIME_REF = re.compile(r"ghcr\.io/qoeop/trade-runtime@sha256:[0-9a-f]{64}\Z")
DOCKER_API_REF = re.compile(r"ghcr\.io/qoeop/trade-docker-api@sha256:[0-9a-f]{64}\Z")  # pinned in deploy/compose.yaml
KEPT_RELEASES = 2  # per kind of container: the routed version and the previous good one, to return to by hand
# A release needs this much MemAvailable before it starts a candidate, and Paper admission keeps it free after a new
# run's limit (paper/runs.py): starting a run never takes the host below it. A handoff runs a candidate Paper control
# and Live control beside the routed ones, and a Live idle inspection (its own 256 MiB limit) during the barrier; the
# Web is replaced in place (ceremony audit D1). Their measured peaks, cgroup memory.peak since the v0.6.15 handoff on
# the release host (2026-12-08, docs/plans/derived-host-limits-20261208.zh.md), times HANDOFF_SAFETY, not their
# limits: the limits are ceilings far above what they hold (1024 and 768 MiB).
HANDOFF_PEAK_MIB = {"paper control": 354, "live control": 587}
HANDOFF_SAFETY = 1.5
INSPECT_MIB = 256
RELEASE_MEMORY_MIB = -(-int(HANDOFF_SAFETY * sum(HANDOFF_PEAK_MIB.values())) // 64) * 64 + INSPECT_MIB
MEMINFO = Path("/proc/meminfo")


def revision(name: str, prefix: str = WEB) -> str:
    value = name.removeprefix(prefix)
    if not name.startswith(prefix) or not REVISION.fullmatch(value):
        raise RuntimeError(f"not a managed release container: {name}")
    return value


def proxy(name: str, port: int, **options) -> dict:
    """A router route to one release container, streaming without a whole-request deadline."""
    return {"handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": f"{name}:{port}"}], **options,
                        "flush_interval": -1, "stream_close_delay": 30_000_000_000}]}


def router(server: str, port: int, routes: list[dict]) -> dict:
    """A whole internal Caddy configuration: one server, reloaded only through its local admin endpoint."""
    return {"admin": {"listen": "127.0.0.1:2019", "config": {"persist": False}},
            "apps": {"http": {"servers": {server: {"listen": [f":{port}"], "routes": routes}}}}}


def upstream(config: dict, server: str, port: int, prefix: str) -> str:
    """The managed container the last route of `server` proxies to."""
    dial = config["apps"]["http"]["servers"][server]["routes"][-1]["handle"][0]["upstreams"][0]["dial"]
    if not isinstance(dial, str) or not dial.endswith(f":{port}"):
        raise RuntimeError("unrecognized router upstream")
    name = dial.removesuffix(f":{port}")
    revision(name, prefix)
    return name


def route_config(name: str) -> dict:
    """The committed Web; with Live installed its own control owns the account."""
    return router("ide", 8765, [proxy(name, 8765)])


def route_name(config: dict) -> str:
    return upstream(config, "ide", 8765, WEB)


def limits(memory: str, cpus: str) -> list[str]:
    """Its own memory, without swap, a CPU share and a PID ceiling far above the ~25 a workstation's Web holds."""
    return ["--memory", memory, "--memory-swap", memory, "--cpus", cpus, "--pids-limit", "512"]


# A long-lived container's log goes to the host journal under the container's name, so it outlives the container (a
# release recreates and prunes them) and a reboot; journald's own size cap bounds it (remote/README.md, Logs).
JOURNALD = ["--log-driver", "journald", "--log-opt", "tag={{.Name}}"]


def contained(memory: str, cpus: str) -> list[str]:
    """What every long-lived release container is created with: restarted with the host, its log in the host
    journal (JOURNALD) and `limits`. The command line itself names everything else."""
    return ["--restart", "unless-stopped", *JOURNALD, *limits(memory, cpus)]


UNPRIVILEGED = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges:true"]


def until_ready(check, seconds: float, interval: float, guard=lambda: None, errors: tuple = (RuntimeError,)):
    """`check()`'s result once it stops raising `errors`, or its last error after `seconds`. `guard()` runs
    before every attempt and is never retried."""
    deadline = time.monotonic() + seconds
    while True:
        guard()
        try:
            return check()
        except errors:
            if time.monotonic() >= deadline:
                raise
            time.sleep(interval)


JOURNAL_FORMAT = "pending release journal is not in this control's format; left for the operator"
JOURNAL_REFUSED = "pending journal not in this control's format"  # its failure_summary


def read_journal(path: Path, keys: frozenset[str]) -> dict[str, str]:
    """A pending release journal, read only when it has exactly the shape this control writes: `keys` and string
    values. A newer control may recover an older one's journal (Release.tick); until 1.0 no version reads another's
    format (CHANGELOG.md), so one this control did not write is refused, never guessed."""
    try:
        value = json.loads(path.read_text())
    except ValueError:
        raise ReleaseRefusal(JOURNAL_FORMAT, JOURNAL_REFUSED) from None
    if (not isinstance(value, dict) or value.keys() != keys
            or not all(isinstance(item, str) for item in value.values())):
        raise ReleaseRefusal(JOURNAL_FORMAT, JOURNAL_REFUSED)
    return value


ENV_FILE = Path("/etc/trade/remote.env")
IMAGE_DEPLOY = "/opt/trade/deploy"  # deploy/Dockerfile: WORKDIR /opt/trade, COPY . ./ (deploy/Dockerfile.dockerignore)
EXTRACTOR = "trade-release-control-extract"
# The compose files of the host's whole project, as each version's service image carries them under deploy/, and the
# files they name. The release recreates each long-lived service from its own version's files, passing only the image
# variables (deploy/services.py; docs/plans/release-moves-ledger-mirror-20261116.zh.md).
COMPOSE = ("compose.yaml", "remote/compose.yaml", "remote/cd.compose.yaml", "remote/paper-cd.compose.yaml")
# What install-release.sh installs where the release service cannot write (/opt, /etc), by each version's copy.
INSTALLED = (("remote/trade-release-tick", Path("/opt/trade-release/trade-release-tick")),
             ("remote/trade-release.service", Path("/etc/systemd/system/trade-release.service")),
             ("remote/trade-release.timer", Path("/etc/systemd/system/trade-release.timer")),
             ("remote/trade-release-failed.service", Path("/etc/systemd/system/trade-release-failed.service")))
DEFINITION = (*COMPOSE, "remote/Caddyfile", "remote/oauth2-proxy.cfg", *(name for name, _ in INSTALLED))
# The compose services of the service image: each one, its container, and whether its health check says the image
# works (market-import's says whether the data lags, so it is only seen running).
FOLLOWERS = (("ledger", LEDGER, True), ("market-import", MARKET_IMPORT, False), ("exec", EXEC, False))
# Every long-lived compose service of the host the release keeps on the routed version's definition
# (deploy/services.py), its container, and whether compose waits for its health check.
SERVICES = (*FOLLOWERS, ("docker-api", DOCKER_API, False), ("ide-router", ROUTER, False),
            ("paper-router", PAPER_ROUTER, False), ("oauth2", OAUTH2, False), ("edge", EDGE, False))
CONFIG_HASH = "com.docker.compose.config-hash"  # the label compose gives a container: its service's `config --hash`
# The variables deploy/compose.yaml takes those services' images from, and docker-api's (which defaults to its pin).
SERVICE_IMAGE, DOCKER_API_IMAGE = "TRADE_SERVICE_IMAGE", "TRADE_DOCKER_API_IMAGE"
FOLLOW_WAIT_SECONDS, FOLLOW_SETTLE_SECONDS = 600, 30
# One image pull. A tick pulls up to three (service, IDE, runtime) and then may wait WARM_SECONDS for the
# candidate: all of it must stay within trade-release.service's TimeoutStartSec (75 min),
# or systemd ends a tick whose journal the next one rolls back and marks failed.
PULL_TIMEOUT_SECONDS = 800  # all tries of one image together
# The waits between tries of a pull that failed: a name lookup or a connection that fails for seconds fails no tick.
PULL_WAIT_SECONDS = (10, 30, 60)
# Docker's reason for a failed pull, as the fixed words a notice may carry; the first that matches. A name lookup that
# fails can end as "not found": containerd tries a digest at a second path and reports that path's 404 instead.
PULL_REASONS = (
    (re.compile(r"no space left on device"), "the disk is full"),
    (re.compile(r"toomanyrequests|429 Too Many Requests", re.I), "the registry limits this host's requests"),
    (re.compile(r"failed to resolve reference|dial tcp|lookup |timeout|deadline exceeded|connection re|EOF"),
     "the registry was not reached or did not serve the image"),
)
STDERR_KEPT = 1200  # the end of a failed command's stderr a DockerFailure keeps
URL_QUERY = re.compile(r"[?&][^\s\"']*")  # a blob's download URL carries a signature there


def moment(created: str) -> tuple[str, str]:
    """Docker's RFC 3339 creation time (UTC, trailing zeros of the fraction trimmed) in an order that compares."""
    whole, _, fraction = created.removesuffix("Z").partition(".")
    return whole, fraction.ljust(9, "0")


def deployment_env(path: Path, run=subprocess.run) -> dict[str, str]:
    """The compose env file the operator writes (README.md here), as Compose itself resolves it: its quoting,
    comments and interpolation, and the process environment over the file, exactly as for `compose up`."""
    result = run(["docker", "compose", "--env-file", str(path), "-f", "-", "config", "--environment"],
                 input="services: {}\n", capture_output=True, text=True, timeout=60, check=False)
    if result.returncode:
        raise RuntimeError(f"Docker Compose 2.28 or newer could not read {path}: {result.stderr[-400:]}")
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)




@dataclass(frozen=True)
class Config:
    state: Path = Path("/var/lib/trade-release")
    data: Path = Path("/srv/trade")
    domain: str = "trade.example.com"
    paper_memory: str = ""  # TRADE_PAPER_MEMORY for the Paper controllers it creates; empty: paper/runs.py's default
    research_origin: str = ""  # TRADE_RESEARCH_ORIGIN: the DoltHub repository each generation's is named after
    # TRADE_LIVE_EXECUTION_ONLY=1: its Live controls read no research ledger or market directory; the workstation
    # sends each run's material over SSH, and a first start names the host's passphrase (live/configuration.py)
    live_execution_only: bool = False

    @classmethod
    def installed(cls, path: Path = ENV_FILE, run=subprocess.run) -> "Config":
        """The host's TRADE_DOMAIN, TRADE_DATA, optional TRADE_PAPER_MEMORY and TRADE_RESEARCH_ORIGIN, from the env
        file compose and the installer read."""
        values = deployment_env(path, run)
        domain, data = values.get("TRADE_DOMAIN", ""), Path(values.get("TRADE_DATA", ""))
        if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?", domain) or not data.is_absolute():
            raise RuntimeError(f"{path} must set TRADE_DOMAIN to a host name and TRADE_DATA to an absolute path")
        memory = values.get("TRADE_PAPER_MEMORY", "")
        if memory and not re.fullmatch(r"[1-9][0-9]{0,5}[mg]", memory):  # what paper/runs.py mib() accepts
            raise RuntimeError(f"{path} must leave TRADE_PAPER_MEMORY empty or set it to a size such as 3584m or 4g")
        execution_only = values.get("TRADE_LIVE_EXECUTION_ONLY", "")
        if execution_only not in ("", "1"):
            raise RuntimeError(f"{path} must leave TRADE_LIVE_EXECUTION_ONLY empty or set it to 1")
        return cls(data=data, domain=domain, paper_memory=memory, research_origin=values.get("TRADE_RESEARCH_ORIGIN", ""),
                   live_execution_only=execution_only == "1")


ERROR_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
# What a notice may quote from a probe: a Paper run's candidate and its refusal code.
NOTICE_TEXT = re.compile(r"[A-Za-z0-9_.@:-]{1,80}\Z")


def answered(value: dict) -> str:
    """What a probe that did not answer healthy says, bounded: `HTTP <status>` or the error class that stopped it."""
    status, error = value.get("status"), value.get("error")
    if type(status) is int:
        return f"HTTP {status}"
    return error if isinstance(error, str) and ERROR_CLASS.fullmatch(error) else "no answer"


def printed_refusal(stderr: str) -> dict | None:
    """The refusal a product command printed on stderr (cli.main: one JSON object, the stream's last output), read past
    any lines a launcher such as `uv` wrote before it; None when stderr does not end in one, as after a crash."""
    text = stderr.rstrip()
    for start in reversed([match.start() for match in re.finditer(r"^\{", text, re.MULTILINE)]):
        try:
            value = json.loads(text[start:])
        except ValueError:
            continue
        return value if isinstance(value, dict) and isinstance(value.get("code"), str) else None
    return None


# What a restart changes of a container a release or an update must leave running (`docker inspect --format`).
IDENTITY = ('{"id":{{json .Id}},"running":{{json .State.Running}},"started":{{json .State.StartedAt}},'
            '"oom":{{json .State.OOMKilled}},"restarts":{{json .RestartCount}}}')


def identities(docker, names: list[str]) -> dict[str, dict]:
    """Each container's IDENTITY by name. `docker(*args)` returns what the command printed."""
    return {name: json.loads(docker("inspect", "--format", IDENTITY, name)) for name in names}


def paper_runs(docker) -> list[str]:
    """Each Paper run's runner and egress container (paper/runs.py labels them with its ledger)."""
    return docker("ps", "--filter", "label=trade.paper.ledger", "--format", "{{.Names}}").split()


class DockerHost:
    CODE = Path(__file__).resolve().parent  # this control's deploy/: control/<revision>/deploy on a host
    STOP_SECONDS = "20"  # `docker stop --time` for this host's own containers

    def __init__(self, config: Config):
        self.config = config
        self.state = config.state

    def docker(self, *args: str, check: bool = True, timeout: int = 120, env: dict[str, str] | None = None,
               binary: bool = False):
        # Empty private Docker configuration: public pulls do not read a host credential helper.
        root = self.state / "docker"
        root.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            ["docker", "--config", str(root), "--host", "unix:///var/run/docker.sock", *args],
            capture_output=True,
            text=not binary,
            timeout=timeout,
            check=False,
            env=None if env is None else {**os.environ, **env},
        )
        if check and result.returncode:
            stderr = result.stderr.decode(errors="replace") if binary else result.stderr
            raise DockerFailure(args[0], result.returncode, stderr[-STDERR_KEPT:])
        return result.stdout if binary else result.stdout.strip()

    def inspect(self, name: str) -> dict:
        template = IDENTITY.removesuffix("}") + (
            ',"revision":{{json (index .Config.Labels "org.opencontainers.image.revision")}},"image":{{json .Config.Image}}}'
        )
        return json.loads(self.docker("inspect", "--format", template, name))

    def checked(self, name: str, prefix: str = WEB) -> dict:
        expected = revision(name, prefix)
        found = self.inspect(name)
        if found["revision"] != expected:
            raise RuntimeError(f"container identity mismatch: {name}")
        return found

    def exists(self, name: str) -> bool:
        return name in self.docker("ps", "-a", "--format", "{{.Names}}").splitlines()

    def created(self, name: str) -> tuple[str, str]:
        return moment(json.loads(self.docker("inspect", "--format", "{{json .Created}}", name)))

    def follower(self, name: str) -> dict | None:
        """A running compose service's image, creation time, compose configuration hash (CONFIG_HASH) and the host
        source of each bind mount by its destination; None when it is absent or stopped."""
        if not self.exists(name):
            return None
        template = ('{"running":{{json .State.Running}},"image":{{json .Config.Image}},"created":{{json .Created}},'
                    f'"hash":{{{{json (index .Config.Labels "{CONFIG_HASH}")}}}},"mounts":{{{{json .Mounts}}}}}}')
        found = json.loads(self.docker("inspect", "--format", template, name))
        if not found["running"]:
            return None
        return {"image": found["image"], "created": moment(found["created"]), "hash": found["hash"],
                "mounts": {mount["Destination"]: mount["Source"] for mount in found["mounts"] or []
                           if mount.get("Type") == "bind"}}

    def compose(self, files: list[str], *args: str, env: dict[str, str], timeout: int = 120) -> str:
        """`docker compose` on the host's project from the compose `files` (`definition`) and the env file, with `env`
        in the process environment, which compose reads over the env file (the env file is never written)."""
        return self.docker("compose", "--env-file", str(ENV_FILE), *[arg for path in files for arg in ("-f", path)],
                           "--profile", "local-research-import", "--profile", "exec", *args, timeout=timeout, env=env)

    def condition(self, name: str) -> dict | None:
        """A compose service's container as Docker last saw it: running, its health check's status (None without
        one) and what the check last printed (`output`, None without one), whether its last exit was out of memory,
        its restarts and its last start; None when it is absent."""
        if not self.exists(name):
            return None
        template = ('{"running":{{json .State.Running}},"health":{{if .State.Health}}{{json .State.Health.Status}}'
                    '{{else}}null{{end}},"log":{{if .State.Health}}{{json .State.Health.Log}}{{else}}null{{end}},'
                    '"oom":{{json .State.OOMKilled}},"restarts":{{json .RestartCount}},'
                    '"started":{{json .State.StartedAt}}}')
        found = json.loads(self.docker("inspect", "--format", template, name))
        log = found.pop("log") or []
        found["output"] = log[-1].get("Output") if log and isinstance(log[-1], dict) else None
        return found

    def extract(self, service: str, target: Path) -> None:
        """Copy IMAGE_DEPLOY out of the service image to `target`, from a container created and never started."""
        self.docker("rm", "--force", EXTRACTOR, check=False)
        self.docker("create", "--name", EXTRACTOR, "--network", "none", service, "true")
        try:
            self.docker("cp", f"{EXTRACTOR}:{IMAGE_DEPLOY}", str(target))
        finally:
            self.docker("rm", "--force", EXTRACTOR, check=False)

    def definition(self, service: str, sha: str) -> list[str]:
        """The compose files of version `sha`, the one this control runs, beside its code (CODE). The first call
        reads DEFINITION out of its admitted service image, as the handoff read the code (deploy/control.py)."""
        root = self.CODE
        if root.parent.name != sha:
            raise RuntimeError("the running control is not the version whose compose definition is read")
        if not all((root / name).is_file() for name in DEFINITION):
            self.pull(service, SERVICE_REF, sha)
            staged = root.parent / "definition.new"
            shutil.rmtree(staged, ignore_errors=True)  # an interrupted read
            staged.mkdir(mode=0o700)
            try:
                self.extract(service, staged / "image")
                for name in DEFINITION:
                    source = staged / "image" / name
                    if source.is_symlink() or not source.is_file():
                        raise RuntimeError("the admitted service image holds no compose definition")
                    (root / name).parent.mkdir(mode=0o755, exist_ok=True)
                    durable_copy(source, root / name)
            finally:
                shutil.rmtree(staged, ignore_errors=True)
            sync_directory(root / "remote")
            sync_directory(root)
            print(f"Read the compose definition of {sha} from its service image", flush=True)
        return [str(root / name) for name in COMPOSE]

    def installed(self, service: str, sha: str) -> list[str]:
        """The launcher and units install-release.sh put on the host that differ from version `sha`'s own copies.
        Read only: the release service cannot write /opt or /etc, so the owner reinstalls them."""
        self.definition(service, sha)
        return [str(path) for name, path in INSTALLED
                if not path.is_file() or path.read_bytes() != (self.CODE / name).read_bytes()]

    def recreate(self, service: str, name: str, image: str, healthy: bool, files: list[str], env: dict[str, str],
                 pull: bool = False) -> None:
        """Recreate one compose service from the compose `files` of the active version (`definition`), with the image
        variables `env` (`compose`), so compose makes it and its mounts anew. `pull` lets compose pull an image it does
        not hold (one pinned by digest in the definition, or one a move puts back); otherwise the release pulled and
        checked it."""
        wait = ["--wait", "--wait-timeout", str(FOLLOW_WAIT_SECONDS)] if healthy else []
        self.compose(files, "up", "--detach", "--no-deps", "--force-recreate", "--timeout", "60",
                     "--pull", "missing" if pull else "never", *wait, service, env=env, timeout=FOLLOW_WAIT_SECONDS + 180)
        if not healthy:
            time.sleep(FOLLOW_SETTLE_SECONDS)
        found = self.inspect(name)
        if found["image"] != image or not found["running"] or found["restarts"]:
            raise ReleaseRefusal(f"compose service did not start on its image: {service}",
                                 f"{service} did not start on its image")
        # Compose's `--wait` can time out and still exit 0 on a health check that never passed.
        health = (self.condition(name) or {"health": "gone"})["health"] if healthy else None
        if health not in (None, "healthy"):
            raise ReleaseRefusal(f"compose service is {health} after its wait: {service}",
                                 f"{service} is {health} after its wait")

    def discard_failed(self, name: str, prefix: str) -> None:
        """Remove what an earlier attempt at this revision left, before creating it again: the operator deleted
        the failed marker to retry. Only a stopped container of exactly this revision goes; any other refuses."""
        if not self.exists(name):
            return
        found = self.inspect(name)
        if found["revision"] != revision(name, prefix) or found["running"]:
            raise RuntimeError(f"release identity is already retained: {name}")
        self.docker("rm", name)

    def managed(self, prefix: str, running_only: bool = False) -> list[str]:
        return [
            name
            for name in self.docker("ps", *([] if running_only else ["-a"]), "--format", "{{.Names}}").splitlines()
            if name.startswith(prefix) and REVISION.fullmatch(name.removeprefix(prefix))
        ]

    def protected(self) -> dict:
        return identities(self.docker, [LEDGER, DOCKER_API, *paper_runs(self.docker)])

    def ensure_protected(self, before: dict) -> None:
        for name, identity in before.items():
            current = self.inspect(name)
            if any(current[key] != value for key, value in identity.items()):
                raise HostCondition(f"protected container changed during release: {name}",
                                    "protected container changed")

    # The router this host switches and the directory of its configurations (mounted at /etc/caddy/release).
    ROUTER: str = ROUTER
    ROUTES: str = "router"
    ROUTE_MODE: int | None = None
    # The configuration that routes to a container (and any arguments it takes), and the container one routes to.
    route_config = staticmethod(route_config)
    route_name = staticmethod(route_name)

    @property
    def routes(self) -> Path:
        return self.state / self.ROUTES

    def disk_config(self) -> dict:
        return json.loads((self.routes / "active.json").read_text())

    def live_config(self) -> dict:
        return json.loads(self.docker("exec", self.ROUTER, "wget", "-qO-", "http://127.0.0.1:2019/config/"))

    def write_route(self, file: str, config: dict) -> None:
        durable_json(self.routes / file, config, mode=self.ROUTE_MODE)

    def reload(self, config: dict) -> None:
        self.write_route("next.json", config)
        self.docker("exec", self.ROUTER, "caddy", "reload", "--config", "/etc/caddy/release/next.json")

    def disk_route(self) -> str:
        return self.route_name(self.disk_config())

    def live_route(self) -> str:
        return self.route_name(self.live_config())

    def switch(self, name: str) -> None:
        self.reload(route_config(name))
        if route_name(self.live_config()) != name:
            raise RuntimeError("router did not load the intended upstream")

    def persist_route(self, name: str, *freeze: str | None) -> None:
        self.write_route("active.json", self.route_config(name, *freeze))

    def fetch(self, reference: str) -> None:
        """`docker pull`, tried again after PULL_WAIT_SECONDS. Each failure's own words go to the tick's log (a pull
        runs no container, whose output they could quote); the notice names the image and one of PULL_REASONS."""
        end = time.monotonic() + PULL_TIMEOUT_SECONDS
        for tried, wait in enumerate((*PULL_WAIT_SECONDS, None), 1):
            try:
                self.docker("pull", reference, timeout=max(1, int(end - time.monotonic())))
                return
            except subprocess.TimeoutExpired:
                raise ReleaseRefusal(f"docker pull {reference} timed out",  # an admitted digest, not a payload
                                     f"docker pull {reference} did not finish in {PULL_TIMEOUT_SECONDS} s",
                                     key=f"docker pull {reference}") from None
            except DockerFailure as error:
                # A kept end that begins inside a URL's query has lost the mark URL_QUERY looks for: its first word goes.
                kept = error.stderr if len(error.stderr) < STDERR_KEPT else error.stderr.partition(" ")[2]
                said = json.dumps(" ".join(URL_QUERY.sub("", kept).split())[-600:])
                print(f"docker pull {reference} failed (try {tried}): {said}", flush=True)
                if wait is None or time.monotonic() + wait >= end:
                    reason = next((words for pattern, words in PULL_REASONS if pattern.search(error.stderr)),
                                  "Docker's reason is in the log")
                    raise ReleaseRefusal(f"docker pull {reference} failed",
                                         f"docker pull {reference} failed on every try: {reason}",
                                         key=f"docker pull {reference}") from error
                time.sleep(wait)

    def pull(self, reference: str, pattern, sha: str | None = None) -> str:
        """Pull an admitted digest this host does not hold yet and check what CI built: amd64, this repository and,
        given `sha`, that revision. The revision it was built from."""
        if not isinstance(reference, str) or not pattern.fullmatch(reference):
            raise RuntimeError("release has no immutable admitted digest")
        inspect = ("image", "inspect", "--format", "{{json .}}", reference)
        found = self.docker(*inspect, check=False)
        if not found:  # a digest names its content: the registry is not asked for one this host holds
            self.fetch(reference)
            found = self.docker(*inspect)
        value = json.loads(found)
        labels = value["Config"]["Labels"]
        source = labels.get("org.opencontainers.image.revision")
        if (
            value["Architecture"] != "amd64"
            or labels.get("org.opencontainers.image.source") != SOURCE
            or not isinstance(source, str)
            or not REVISION.fullmatch(source)
            or (sha is not None and source != sha)
            or reference not in value["RepoDigests"]
        ):
            raise RuntimeError("image source, platform or revision differs from admission")
        return source

    def start(self, name: str) -> None:
        self.checked(name)
        if not self.inspect(name)["running"]:
            self.docker("start", name)

    def stop(self, name: str) -> None:
        self.checked(name)
        if self.exists(name) and self.inspect(name)["running"]:
            self.docker("stop", "--time", self.STOP_SECONDS, name)

    def prune(self, prefixes: tuple[str, ...], active: set[str], failed: set[str],
              runtimes: set[str] | None = None, stale: frozenset[str] = frozenset(),
              waiting: frozenset[str] = frozenset()) -> list[str]:
        """Bound what releases leave behind, and name what it removed. Never a running or active container.

        A failed candidate does not use up a place meant for a good release; the newest one stays to be read, unless
        it is `stale` (a version older than the routed one).
        Paper and Live runs this host cannot enumerate pin runtime images by digest and pull a missing one
        again (runtime/image.py resolve), so a runtime image goes only when no container uses it, no kept
        release names it (`runtimes`; None keeps them all) and the registry still serves its digest. The images of a
        version that waits to be released (`waiting`) stay: no container uses them yet.
        """
        removed = []
        for prefix in prefixes:
            rows = []
            for name in self.managed(prefix):
                facts = self.docker("inspect", "--format", "[{{json .Created}},{{json .State.Running}}]", name)
                created, running = json.loads(facts)
                rows.append((created, name, running))
            rows.sort(reverse=True)
            good = [row for row in rows if row[1] not in failed]
            bad = [row for row in rows if row[1] in failed and row[1] not in stale]
            for _, name, running in good[KEPT_RELEASES:] + bad[1:] + [row for row in rows if row[1] in stale]:
                if not running and name not in active:
                    self.docker("rm", name)
                    removed.append(name)
        used = set(self.docker("ps", "-a", "--no-trunc", "--format", "{{.Image}}").splitlines())
        registry = Registry(timeout=15)  # one anonymous token for every runtime image it asks about
        for image in self.docker("images", "--digests", "--format", "{{.Repository}}@{{.Digest}}").splitlines():
            if image in used or image in waiting:
                continue
            # Without --force Docker also refuses an image that a stopped container still uses.
            if (IMAGE_REF.fullmatch(image) or SERVICE_REF.fullmatch(image) or DOCKER_API_REF.fullmatch(image)
                    or (runtimes is not None and RUNTIME_REF.fullmatch(image) and image not in runtimes
                        and registry.serves(image))) and self.docker("image", "rm", image, check=False):
                removed.append(image)  # it printed what it untagged and deleted
        return removed

    def memory_available(self) -> bool:
        values = {
            line.split(":")[0]: int(line.split()[1])
            for line in MEMINFO.read_text().splitlines()
            if line.startswith("MemAvailable:")
        }
        return values["MemAvailable"] >= RELEASE_MEMORY_MIB * 1024
