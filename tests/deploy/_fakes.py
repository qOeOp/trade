"""Stand-ins shared by the deploy tests: the Web, Paper and Live sides of a release and the version image's archive.
Each answers only what the release code asks of it, in memory or on temporary directories; never a host, ledger or
venue."""

from contextlib import contextmanager, redirect_stdout
import fcntl
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock, patch

from deploy import generation
from deploy.live_host import LIVE, LiveHost
from deploy.paper_host import PAPER, route_config as paper_route, route_name as paper_name
from deploy.paper_release import PaperRelease
from deploy.release_host import AGENT, WEB, Config, DockerHost, revision, route_config, route_name
from deploy.refusals import HostCondition

# The keys of a `line list` entry DockerHost.lines reads besides `candidates` (graph.line_list), written out: the
# release controller's tests run on the host's system Python, which cannot import the ledger.
# tests/ledger/test_lines.py holds them within ledger.lines.LISTED.
HOST_LINE_KEYS = ("name", "created_at")

A, B, C, D = (letter * 40 for letter in "abcd")
TARGET = {"revision": B, "image": "ghcr.io/qoeop/trade-ide@sha256:" + "e" * 64,
          "service": "ghcr.io/qoeop/trade-service@sha256:" + "e" * 64,
          "runtime": "ghcr.io/qoeop/trade-runtime@sha256:" + "e" * 64}
SERVICE = "ghcr.io/qoeop/trade-service@sha256:" + "d" * 64
RUNTIME = "ghcr.io/qoeop/trade-runtime@sha256:" + "f" * 64
PAIR = {**TARGET, "service": SERVICE, "runtime": RUNTIME}
OWNER = (os.getuid(), os.getgid())  # root's on a host (LiveHost.owner); this test's own here


class Crash(BaseException):
    pass


class IdleLive:
    """A Live control that is always idle; every release pairs one (tests/deploy/test_live_release.py covers it)."""

    def __init__(self, host):
        self.host = host

    def current(self, owner):
        return True

    def prepare(self, owner, target):
        pass

    @contextmanager
    def barrier(self, name, service=None, *, idle=False, wait_for_lock=False):
        yield lambda: None

    def create(self, *args):
        pass

    start = warm = health = restore = create

    def socket(self, name):
        return self.host.state / "live" / revision(name) / "socket"

    def stop_others(self, kept):
        pass

    def runtimes(self):
        return set()

    def prune(self, kept):
        pass


class WebHost:
    """The Web release's DockerHost: containers, routes and readers in memory."""

    route_config, route_name = staticmethod(route_config), staticmethod(route_name)  # DockerHost's

    def __init__(self, state):
        self.state = state
        self.config = Config(state=state)  # names no TRADE_RESEARCH_ORIGIN: nothing to compare a version's line with
        self.routes = state / DockerHost.ROUTES
        self.disk = self.live = WEB + A
        self.containers = {WEB + A: True, AGENT + D: True}
        self.calls = []
        self.readings = []  # each warm and health read: whether it read the Paper controller
        self.fail = None
        self.rollback_fails = False
        self.protected_identity = {"paper-worker": {"id": "original", "started": "original"}}

    def prepare(self):
        pass

    def checked(self, name, prefix=WEB):
        revision(name, prefix)
        return self.inspect(name)

    def inspect(self, name):
        return {
            "running": self.containers[name],
            "revision": name.rsplit("-", 1)[-1],
            "image": TARGET["image"],
        }

    def exists(self, name):
        return name in self.containers

    def managed(self, prefix, running_only=False):
        return [
            name
            for name, running in self.containers.items()
            if name.startswith(prefix) and (running or not running_only)
        ]

    def agent(self):
        names = [name for name, running in self.containers.items() if running and name.startswith(AGENT)]
        if len(names) > 1:
            raise AssertionError("two Agent writers")
        return names[0] if names else None

    def protected(self):
        return json.loads(json.dumps(self.protected_identity))

    def ensure_protected(self, before):
        assert self.protected() == before

    def memory_available(self):
        return True

    def disk_route(self):
        return self.disk

    def live_route(self):
        return self.live

    def pull(self, reference, pattern, sha=None):
        if getattr(self, "on_pull", None):
            self.on_pull()
        return sha

    def definition(self, service, sha):
        return []

    def create(self, name, image, agent=False, live_socket=None):
        if self.containers.get(name):  # DockerHost.discard_failed removes only a stopped one of this revision
            raise RuntimeError("retained identity is not reusable")
        self.calls.append(("create", name))
        self.containers[name] = False

    def start(self, name):
        self.calls.append(("start", name))
        self.containers[name] = True
        self.agent()  # assert the single-writer invariant at every process transition

    def stop(self, name):
        self.calls.append(("stop", name))
        if name.startswith(AGENT):
            assert (self.state / "transaction.json").exists(), "must journal before any Agent mutation"
        self.containers[name] = False

    def lines(self, name, paper=True):
        return ["active-paper-line"] if paper else ["newest-line"]

    def warm(self, name, protected, paper=True):
        if getattr(self, "on_warm", None):
            self.on_warm(name)
        if self.fail == "warm" and name == WEB + B:
            raise RuntimeError("bad candidate")
        if self.fail == "protected" and name == WEB + B:
            raise RuntimeError("protected identity changed")
        self.readings.append(("warm", name, paper))
        return self.lines(name, paper)

    def health(self, name, lines, routed=False, paper=True):
        self.readings.append(("health", name, tuple(lines), paper))

    def auth_denied(self):
        pass

    def switch(self, name):
        self.calls.append(("route", name))
        if self.rollback_fails and name == WEB + A:
            raise RuntimeError("router unavailable")
        self.live = name
        if self.fail == "crash" and name == WEB + B:
            raise Crash()

    def persist_route(self, name):
        self.disk = name

    def observe(self, name, lines, protected):
        if getattr(self, "on_observe", None):
            self.on_observe()
        if self.fail == "observe":
            raise RuntimeError("failed after switch")


class PaperStandIn:
    """The Paper controller host (PaperHost): its routes, controllers and lifecycle barrier in memory."""

    def __init__(self, root):
        self.state = root
        self.disk = self.live = paper_route(PAPER + A)
        self.running = {PAPER + A: True}
        self.calls = []
        self.locked = False
        self.failure = None
        self.web = Mock()
        self.web.disk_route.return_value = WEB + A  # the Web release has not committed B
        self.unread = {}  # PaperHost.generations: the databases the candidate's code does not read
        self.restarts = {}  # Docker's restart-policy restarts of a controller since it was last started
        self.down = {}  # controller: the failure its probe raises, never an answer
        self.changed = False  # a protected container changed

    def exists(self, name):
        return name in self.running

    def checked(self, name):
        return self.inspect(name)

    def inspect(self, name):
        return {"running": self.running[name], "image": TARGET["service"], "restarts": self.restarts.get(name, 0)}

    def stop_runs(self):
        return []  # the routed controller holds no open run (deploy/generation.py Generation.sealing)

    def disk_route(self):
        return paper_name(self.disk)

    def live_route(self):
        return paper_name(self.live)

    def memory_available(self):
        return True

    def generations(self, service):
        return self.unread

    def protected(self):
        return {"native-runner": {"id": "same", "started": "same", "image": "original"}}

    def ensure_protected(self, before):
        assert before == self.protected()

    def pull(self, *args):
        return A

    def known(self, names):
        if self.disk_route() not in names or self.live_route() not in names:
            raise RuntimeError("independent change")

    def pending(self, candidate, previous):
        self.known({candidate, previous})
        if paper_route(candidate) in (self.live, self.disk):
            raise RuntimeError("independent unfreeze")

    def phase(self, name, live_freeze, disk_freeze):
        if self.live != paper_route(name, live_freeze) or self.disk != paper_route(name, disk_freeze):
            raise RuntimeError("independent change during handoff")

    def create_controller(self, name, *args):
        self.running[name] = False

    def start(self, name):
        assert name.startswith(PAPER)
        self.running[name] = True

    def stop(self, name):
        assert self.locked, "must drain acknowledged lifecycle operations before stopping the controller"
        assert name.startswith(PAPER), "never stop a strategy"
        self.calls.append(("stop", name))
        self.running[name] = False

    def warm_controller(self, name, protected):
        if self.changed:
            raise HostCondition("protected container changed during release: trade-ide-ledger-1",
                                "protected container changed")
        if self.failure == "warm" and name == PAPER + B:
            raise RuntimeError("candidate never became ready")
        if name in self.down:
            raise self.down[name]

    def switch(self, name, freeze=None):
        self.live = paper_route(name, freeze)
        self.calls.append(("switch", name, freeze))
        if self.failure == "crash" and name == PAPER + B:
            raise Crash()

    def persist_route(self, name, freeze=None):
        self.disk = paper_route(name, freeze)

    def normalize(self):
        self.known({self.disk_route()})
        self.live = self.disk = paper_route(self.disk_route())

    def controller_health(self, name):
        assert self.running[name]
        if name in self.down:
            raise self.down[name]

    @contextmanager
    def barrier(self, service):
        self.locked = True

        def held():
            assert self.locked
            self.calls.append(("held",))
            if self.failure == "lock":
                raise RuntimeError("lock lost")

        try:
            yield held
        finally:
            self.locked = False


def paper_release(web):
    """The real Paper side of a release over a stand-in controller host that shares the Web's state directory
    and reads the Web's route, as PaperHost does on the host."""
    host = PaperStandIn(web.state)
    host.web = web
    return PaperRelease(host, Mock())


class PairHost(WebHost):
    def __init__(self, state):
        super().__init__(state)
        self.config = Config(state=state)
        self.socket_mounts = {}
        self.idle = "idle"
        self.lock = state / "live-root/account.lock"  # as A's pairing created it (LiveHost.ensure_root)
        self.lock.parent.mkdir(mode=0o700)
        self.lock.touch(mode=0o600)
        for path in (self.lock.parent, self.lock):
            os.chown(path, *OWNER)  # the owner's group, not the directory's
        self.containers[LIVE + A] = True
        self.controls = []
        self.inspect_hook = None
        self.inspected = []
        self.inspect_failure = False

    def create(self, name, image, agent=False, live_socket=None):
        super().create(name, image, agent, live_socket)
        if live_socket:
            self.socket_mounts[name] = live_socket

    def assert_locked(self):
        descriptor = os.open(self.lock, os.O_RDONLY)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            raise AssertionError("metadata writer does not hold the original account lock")
        finally:
            os.close(descriptor)

    def docker(self, *args, **kwargs):
        if args[0] == "run" and "release-inspect" in args:
            self.assert_locked()
            self.inspected.append(Path(args[args.index("--configuration") + 1]).parent.name)
            if self.inspect_hook:
                self.inspect_hook()
            if self.inspect_failure:
                raise RuntimeError("docker run failed: usage: cli.main live release-inspect")
            return json.dumps({"state": self.idle})
        raise AssertionError(args)

    def persist_route(self, name):
        self.assert_locked()  # a paired commit or rollback
        super().persist_route(name)


class PairLive(LiveHost):
    """Only container machinery is doubled; the production fd/lock/idle boundary is exercised."""
    def __init__(self, host, source):
        super().__init__(host, source)
        self.configs = {WEB + A: self.facts()}
        self.created = []
        self.health_failure = False

    def owner(self):
        return OWNER

    def prepare(self, owner, target):
        self.ensure_root()
        self.source.require_runtime(A, target["revision"])
        self.configs[WEB + target["revision"]] = self.facts()

    def snapshot(self, name):
        return self.configs[name]

    def common(self, name, helper=False):
        return []

    def checked(self, name):
        return {"id": "control-" + name, "image": SERVICE, "running": self.web.containers[self.name(name)]}

    def create(self, name, service):
        self.created.append((name, service))
        self.web.containers[self.name(name)] = False

    def start(self, name):
        self.web.controls.append(("start", name))
        self.web.containers[self.name(name)] = True

    def health(self, name):
        if self.health_failure and name != WEB + A:
            raise RuntimeError("control unavailable")

    warm = health

    def stop_others(self, kept):
        self.web.assert_locked()  # Live was seen idle under this lock
        if kept != self.web.disk or (self.state / "transaction.json").exists():
            raise AssertionError("a control stopped before its pair was committed or rolled back")
        for name in self.configs:
            if name != kept and self.web.containers.get(self.name(name)):
                self.web.controls.append(("stop", name))
                self.web.containers[self.name(name)] = False


def run_archive(*arguments) -> str:
    """The archive as archiver's container runs it (ARCHIVER_SCRIPT, with the version's market code): DATA NAME [VOLUME
    [SKIP]]; what it printed."""
    out = io.StringIO()
    with patch.object(sys, "argv", ["-c", "archive", *map(str, arguments)]), redirect_stdout(out):
        exec(generation.ARCHIVER_SCRIPT, {})  # noqa: S102 (the module's own script)
    return out.getvalue()


def version_image(args: tuple, volume: Path, line: str) -> str | None:
    """What a container of the version's service image prints for `docker` `args`: its archive or prune, run on the
    temporary data with `volume` mounted as the Dolt volume, or its line (`line`) and generations (ORIGIN); None for
    any other command."""
    if args[0] != "run":
        return None
    mounted = [str(volume) if item == generation.MOUNTED else item for item in args]
    if generation.ARCHIVER_SCRIPT in args:
        return run_archive(*mounted[args.index(generation.ARCHIVER_SCRIPT) + 2:])
    if "deploy.generation" in args:
        out = io.StringIO()  # the command the image runs, through main()'s dispatch
        with redirect_stdout(out):
            generation.main(mounted[args.index("deploy.generation") + 1:])
        return out.getvalue()
    if generation.ORIGIN in args:
        return json.dumps({"line": line, "research": 2, "paper": 1})
    return None
