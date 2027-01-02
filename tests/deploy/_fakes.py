"""Stand-ins shared by the deploy tests: the Paper and Live sides of a release and the version image's archive.
Each answers only what the release code asks of it, in memory or on temporary directories; never a host, ledger or
venue."""

from collections.abc import Callable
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
from deploy.release_host import WEB, Config, DockerHost, revision, route_config, route_name
from deploy.refusals import HostCondition
from deploy.update import Docker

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


class Answers(Docker):
    """Docker answering by a command's first words, with a text or a function of the whole command, and refusing any
    other: for deploy.update.Docker, and for DockerHost.docker."""

    def __init__(self, answers: dict[tuple[str, ...], str | Callable[..., str]]):
        super().__init__()
        self.answers = answers
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str, check: bool = True, **_) -> str:
        self.calls.append(args)
        for words, answer in self.answers.items():
            if args[:len(words)] == words:
                return answer(*args) if callable(answer) else answer
        raise AssertionError(f"docker {args} is not expected here")

    def ran(self, *words: str) -> list[str]:
        """The word after `words` in each command that began with them."""
        return [call[len(words)] for call in self.calls if call[:len(words)] == words]


class IdleLive:
    """A Live control that is always idle (tests/deploy/test_live_release.py covers the real one): its containers are
    the host stand-in's."""

    def __init__(self, host):
        self.host = host
        self.fail = None  # "warm": the candidate never answers; "crash": the process dies while it warms

    def name(self, release):
        return LIVE + revision(release)

    def current(self, owner):
        return True

    def checked(self, name):
        return self.host.checked(self.name(name))

    def prepare(self, owner, target):
        pass

    @contextmanager
    def barrier(self, name, service=None, *, idle=False, wait_for_lock=False):
        yield lambda: None

    def create(self, name, service):
        assert not self.host.containers.get(self.name(name)), "a running control is never replaced"
        self.host.containers[self.name(name)] = False

    def start(self, name):
        self.host.calls.append(("start", name))
        self.host.containers[self.name(name)] = True

    def warm(self, name):
        if getattr(self.host, "on_warm", None):
            self.host.on_warm(name)
        if self.fail == "warm" and name == WEB + B:
            raise RuntimeError("bad candidate")
        if self.fail == "crash" and name == WEB + B:
            raise Crash()

    def health(self, name):
        pass

    def restore(self, name):
        if self.fail == "restore":
            raise RuntimeError("previous control unavailable")
        self.start(name)

    def socket(self, name):
        return self.host.state / "live" / revision(name) / "socket"

    def stop_others(self, kept):
        for name in self.host.managed(LIVE, running_only=True):
            if name != self.name(kept):
                self.host.calls.append(("stop", WEB + revision(name, LIVE)))
                self.host.containers[name] = False

    def runtimes(self):
        return set()

    def prune(self):
        pass


class ExecHost:
    """The release's ExecHost: its containers and commit record in memory. Only the Live controls are its containers."""

    route_config, route_name = staticmethod(route_config), staticmethod(route_name)  # DockerHost's

    def __init__(self, state):
        self.state = state
        self.config = Config(state=state)  # names no TRADE_RESEARCH_ORIGIN: nothing to compare a version's line with
        self.routes = state / DockerHost.ROUTES
        self.disk = WEB + A  # the committed release
        self.containers = {LIVE + A: True}
        self.calls = []
        self.protected_identity = {"paper-worker": {"id": "original", "started": "original"}}

    def prepare(self):
        pass

    def checked(self, name, prefix=LIVE):
        revision(name, prefix)
        return self.inspect(name)

    def inspect(self, name):
        return {"running": self.containers[name], "revision": name.rsplit("-", 1)[-1], "image": TARGET["service"]}

    def exists(self, name):
        return name in self.containers

    def managed(self, prefix, running_only=False):
        return [
            name
            for name, running in self.containers.items()
            if name.startswith(prefix) and (running or not running_only)
        ]

    def protected(self):
        return json.loads(json.dumps(self.protected_identity))

    def ensure_protected(self, before):
        if self.protected() != before:
            raise RuntimeError("protected identity changed")

    def memory_available(self):
        return True

    def disk_route(self):
        return self.disk

    def pull(self, reference, pattern, sha=None):
        if getattr(self, "on_pull", None):
            self.on_pull()
        return sha

    def definition(self, service, sha):
        return []

    def exec_probe(self, path):
        raise AssertionError("the tests that read through the interface give their own answers")

    def exec_health(self, live=True):
        """The committed release through the execution interface."""
        self.calls.append(("exec", self.disk, live))

    def persist_route(self, name):
        self.calls.append(("commit", name))
        self.disk = name


class PaperStandIn:
    """The Paper controller host (PaperHost): its routes, controllers and lifecycle barrier in memory."""

    def __init__(self, root):
        self.state = root
        self.disk = self.live = paper_route(PAPER + A)
        self.running = {PAPER + A: True}
        self.calls = []
        self.locked = False
        self.failure = None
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

    def create_controller(self, name, *args):
        self.running[name] = False

    def start(self, name):
        assert name.startswith(PAPER)
        self.running[name] = True

    def stop(self, name):
        assert self.locked or name != self.disk_route(), "drain lifecycle operations before stopping the routed controller"
        assert name.startswith(PAPER), "never stop a strategy"
        self.calls.append(("stop", name))
        self.running[name] = False

    def warm_controller(self, name, protected):
        if self.changed:
            raise HostCondition("protected container changed during release: atelier-ledger",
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


def paper_release(host):
    """The real Paper side of a release over a stand-in controller host that shares the release's state directory
    as PaperHost does on the host."""
    host = PaperStandIn(host.state)
    return PaperRelease(host, Mock())


class PairHost(ExecHost):
    def __init__(self, state):
        super().__init__(state)
        self.config = Config(state=state)
        self.idle = "idle"
        self.lock = state / "live-root/account.lock"  # as A's pairing created it (LiveHost.ensure_root)
        self.lock.parent.mkdir(mode=0o700)
        self.lock.touch(mode=0o600)
        for path in (self.lock.parent, self.lock):
            os.chown(path, *OWNER)  # the owner's group, not the directory's
        self.controls = []
        self.inspect_hook = None
        self.inspected = []
        self.inspect_failure = False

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
        self.health_failure = self.crash = False

    def owner(self):
        return OWNER

    def prepare(self, owner, target):
        self.ensure_root()
        self.configs[WEB + target["revision"]] = self.facts()

    def snapshot(self, name):
        return self.configs[name]

    def common(self, name, helper=False):
        return []

    def checked(self, name):
        return {"id": "control-" + name, "image": SERVICE, "running": self.host.containers[self.name(name)]}

    def create(self, name, service):
        self.created.append((name, service))
        self.host.containers[self.name(name)] = False

    def start(self, name):
        self.host.controls.append(("start", name))
        self.host.containers[self.name(name)] = True

    def health(self, name):
        if self.health_failure and name != WEB + A:
            raise RuntimeError("control unavailable")

    def warm(self, name):
        if getattr(self.host, "on_warm", None):
            self.host.on_warm(name)
        if self.crash:
            raise Crash()
        self.health(name)

    def stop_others(self, kept):
        self.host.assert_locked()  # Live was seen idle under this lock
        if kept != self.host.disk or (self.state / "transaction.json").exists():
            raise AssertionError("a control stopped before its pair was committed or rolled back")
        for name in self.configs:
            if name != kept and self.host.containers.get(self.name(name)):
                self.host.controls.append(("stop", name))
                self.host.containers[self.name(name)] = False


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
