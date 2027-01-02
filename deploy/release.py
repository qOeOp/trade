"""Pull admitted versions into the isolated Web release plane: the public `deploy-ready` channel, which CI moves
only for the commit of the newest version tag (`main-ready`, every checked main build, is staging and never read here).

The host runs only the control code inside the CI-built, digest-pinned service image `deploy-ready` names: each
version's own control releases it (deploy/control.py). Git and Docker use no existing credential configuration.
"""

import argparse
import contextlib
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import traceback

from .control import HANDOFF, NOTICED, hand_off, running
from .generation import Generation, new_line
from .live_host import LIVE, AccountLockBusy, AccountLockWaitExpired, LiveBusy, LiveHost
from .paper_host import PAPER, PaperHost
from .paper_release import PaperRelease, mark_failed
from .durable import durable_json, sync_directory
from .release_host import IMAGE_REF, SERVICE_REF, RUNTIME_REF, WEB, Config, read_journal, revision, until_ready
from .web_host import WebHost
from .refusals import DockerFailure, HostCondition, ReaderFailure, ReleaseRefusal
from .notices import Notices
from .names import BEFORE_0_10, PROJECT, before_0_10
from .services import Follow, drift, settled
from .source import GitSource, SourceUnreachable


KINDS = (WEB, PAPER, LIVE)  # the release containers of a version, pruned alike


def source_line(error: BaseException, outside: str | None = None) -> str | None:
    """The innermost product source line the exception passed outside the function named `outside`."""
    root = Path(__file__).resolve().parent.parent
    where = None
    for frame, line in traceback.walk_tb(error.__traceback__):
        path = Path(frame.f_code.co_filename).resolve()
        if path.is_relative_to(root) and "site-packages" not in path.parts and frame.f_code.co_name != outside:
            where = f"{path.relative_to(root)}:{line}"
    return where


def failure_origin(error: BaseException) -> str:
    """The exception class and the innermost product source line it passed, never its payload."""
    kind = type(error)
    name = kind.__qualname__ if kind.__module__ == "builtins" else f"{kind.__module__}.{kind.__qualname__}"
    where = source_line(error)
    return f"{name} at {where}" if where else name


def failure_summary(error: Exception) -> str:
    """Only fixed classifications and code identity cross the journal boundary; exception payloads
    stay private. An unclassified failure names its class and source line so the operator can find
    it without rerunning the release under a traceback wrapper."""
    if isinstance(error, AccountLockWaitExpired):
        return "account lock wait expired"
    if isinstance(error, AccountLockBusy):
        return "account lock occupied"
    if isinstance(error, LiveBusy):
        return "Live account admission unavailable"
    if isinstance(error, subprocess.TimeoutExpired):  # where it was called, never its command line
        return f"external operation timed out after {error.timeout:g} s (called at {source_line(error, 'docker')})"
    if isinstance(error, subprocess.CalledProcessError):
        return "external operation failed"
    if isinstance(error, OSError):
        return "filesystem or operating-system operation failed"
    if isinstance(error, AssertionError):
        return "invariant check failed"
    if isinstance(error, ReaderFailure):  # doctor 20261117-02: which reader, which path, what it answered
        return f"{error.reader} unhealthy at {error.path}: {error.answer}"
    if isinstance(error, SourceUnreachable):
        return f"GitHub source unreachable (public git {error.command} failed)"
    if isinstance(error, DockerFailure):  # its stderr can quote what a container printed
        return f"docker {error.command} exited {error.status} (called at {source_line(error, 'docker')})"
    if isinstance(error, (ValueError, KeyError, TypeError)):
        return "release metadata unavailable"
    if isinstance(error, ReleaseRefusal):  # its raise names its classification
        return error.summary
    if type(error) is RuntimeError:
        return f"unclassified runtime failure ({failure_origin(error)})"
    return f"unexpected release failure ({failure_origin(error)})"


def report_failure(phase: str, error: Exception) -> None:
    labels = {"primary": "Primary release failure", "recovery": "Release recovery failure",
              "routed": "Committed release unhealthy", "control": "Previous Live control left running",
              "cleanup": "Release cleanup skipped", "release": "Release tick failed",
              "services": "Compose service move failed", "settled": "Settled check skipped",
              "paused": "Paper's writes not checked for a pause left behind"}
    with contextlib.suppress(OSError, ValueError):  # A closed diagnostic stream must not prevent transaction recovery.
        print(f"{labels.get(phase, 'Release failure')}: {failure_summary(error)}",
              file=sys.stderr, flush=True)


class Release:
    """One version moves Web, its Live control and the Paper controller together under one journal: either all reach
    it, or all stay on the previous version and `failed/<revision>` blocks it. The Web route is the commit; the Paper
    controller is switched right after it, under the same Live account lock (deploy/paper_release.py)."""

    def __init__(self, host: WebHost, github: GitSource, live=None, paper: PaperRelease | None = None):
        self.host = host
        self.github = github
        self.state = host.state
        self.transaction = self.state / "transaction.json"
        self.failed = self.state / "failed"
        self.live = live or LiveHost(host, github)
        self._paper = paper
        self._generation: Generation | None = None
        self.waits: dict[str, str] = {}  # why the admitted version waits this tick, as notice facts (deploy/notices.py)
        self.lock_held = False  # a Live operation held the account lock: an earlier wait stands as told, seen to end or not
        self.cleaned: list[str] = []  # what this tick's prune removed
        self.settled: dict[str, str] | None = None  # the routed version against its record, once a tick checked it
        self.followed = Follow(self, report_failure)  # its reads of the compose services serve the later checks

    def stop_controls(self, kept: str) -> None:
        """Inside the account lock, once the route is committed: stop every Live control but `kept`'s. A failure
        leaves one running, which the account no longer admits (live/release.py admission_locked); the next
        release stops it."""
        try:
            self.live.stop_others(kept)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            report_failure("control", error)

    def journal(self, candidate: str, previous: str) -> dict:
        revision(candidate)
        self.host.checked(previous)
        transaction = {"candidate": candidate, "previous": previous}
        durable_json(self.transaction, transaction)
        return transaction

    def clear(self) -> None:
        self.transaction.unlink()
        sync_directory(self.state)

    def finish(self, candidate: str, held) -> None:
        """Inside the Live account lock, once the Web route of `candidate` is committed: hand the Paper API to its
        controller (a candidate that is routed already, or that Paper served before, changes nothing), remove the
        journal and stop every other Live control. Runs again when an interruption left the journal (`_recover`)."""
        self.paper().switch(PAPER + revision(candidate))
        held()
        self.clear()
        self.stop_controls(candidate)  # the previous Web stopped before Live was seen idle: its control holds no run

    def recover(self, failed: bool = True) -> None:
        """Converge an interrupted release on one version. A journal whose Web route was committed rolls forward
        (`finish`); any other rolls back to the previous version, and `failed` True marks the version. `failed` False (a
        host condition stopped the release, `waits`) leaves it unmarked; a journal found at the start of a tick (an
        interrupted release) marks it."""
        try:
            self._recover(failed)
        except Exception as error:
            report_failure("recovery", error)
            raise

    def _recover(self, failed: bool) -> None:
        if not self.transaction.exists():
            return
        transaction = read_journal(self.transaction, frozenset({"candidate", "previous"}))
        candidate, previous = transaction["candidate"], transaction["previous"]
        sha = revision(candidate)
        self.host.checked(previous)
        if self.host.disk_route() == candidate:
            print(f"Web release {sha} committed; finishing its Paper controller and Live controls", flush=True)
            self.host.start(candidate)
            # No idle question: Live was idle at the commit, and only the candidate's control is reachable since.
            with self.live.barrier(candidate, wait_for_lock=True) as held:
                held()
                self.finish(candidate, held)
            return
        print(f"Rolling back uncommitted Web release {sha}", flush=True)
        self.paper().restore(PAPER + sha, PAPER + revision(previous))
        self.live.restore(previous)
        if self.host.exists(candidate):
            self.host.stop(candidate)
        self.host.start(previous)
        self.host.switch(previous)
        with self.live.barrier(candidate, wait_for_lock=True) as held:
            held()
            self.host.persist_route(previous)
            if failed:
                mark_failed(self.failed, sha)
            self.clear()
            self.stop_controls(previous)  # the candidate's control admitted no effect while the journal was open
        print(f"Restored previous Web release {previous}", flush=True)

    def unpause(self) -> None:
        """Open Paper's writes again where a tick killed inside a pause (Follow.hold, Generation.resume) left them
        refused. Ticks hold one lock, so a pause found between steps is nobody's. A router that cannot be read, or that
        an operator changed, is left as it is and does not fail the tick."""
        try:
            self.paper().host.normalize()
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            report_failure("paused", error)

    def retire_webs(self, routed: str) -> None:
        """Stop every Web but the routed one: nothing reads a Web the router left."""
        for name in self.host.managed(WEB, running_only=True):
            if name != routed:
                self.host.stop(name)

    def apply(self, target: dict) -> None:
        admitted = self.admit(target)
        if admitted is not None:
            self.roll_out(target, *admitted)

    def admit(self, target: dict) -> tuple[str, str, dict, PaperRelease, object] | None:
        """Everything before the candidate starts: the Live owner idle, the images pulled, Paper's plan and the journal
        written. None when the release waits (or has nothing to do); else what `roll_out` takes."""
        sha = target["revision"]
        candidate = f"{WEB}{sha}"
        previous = self.host.disk_route()
        if self.failed.joinpath(sha).exists():
            raise RuntimeError("this uncommitted revision is blocked from automatic retry")
        if revision(previous) == sha:
            return None
        protected = self.host.protected()
        # Every release pairs: the candidate brings its own control and takes the account, only while Live is idle
        # (0.x keeps no compatibility between versions, the user 2026-11-14).
        owner = revision(previous)
        # When this host's inputs changed only the candidate's control reads them, so its inspection answers.
        if self.live.current(owner):
            # Ask the owner's control whether Live is busy before preparing anything for the candidate, so
            # a revision waiting to pair costs one inspection per tick. A held account lock is no answer.
            try:
                with self.live.barrier(WEB + owner, idle=True):
                    pass
            except AccountLockBusy:
                print("A Live operation holds the account lock; keeping the current Web/control pair", flush=True)
                self.lock_held = True
                return None
            except LiveBusy as busy:
                print(f"{busy}; the release waits until Live is idle", flush=True)
                return None
            except HostCondition as condition:
                self.wait(sha, condition)
                return None
        image = target["image"]
        paper = self.paper()
        paper_plan = None

        def ready() -> bool:
            """The other images are pulled and the Paper side refuses nothing, before any journal; False waits."""
            nonlocal paper_plan
            self.host.pull(image, IMAGE_REF, sha)
            self.retire_webs(previous)  # a stale Web's memory is free before the release's memory wait
            try:
                paper_plan = paper.prepare(target)
            except HostCondition as condition:
                self.wait(sha, condition)
                return False
            return True

        self.host.pull(target["service"], SERVICE_REF, sha)  # all that a new data generation's question reads
        # Read before the journal (a failure here journals nothing), and before a wait, whose step uses the files.
        self.host.definition(target["service"], sha)
        # A new data generation first, the release follows next tick. It asks `ready` once the public ledger and Paper
        # runners allow it, before it changes anything: until then no other image is pulled (qOeOp/trade#3494).
        if self.generation().due(target, owner, ready) or not ready():
            return None
        self.live.prepare(owner, target)
        try:
            with self.live.barrier(candidate, target["service"], idle=True) as held:
                held()
                self.github.ensure(target)
                self.journal(candidate, previous)
        except LiveBusy as busy:
            print(f"{busy}; the next tick asks again", flush=True)  # it became busy since the owner was asked
            self.lock_held = isinstance(busy, AccountLockBusy)
            return None
        except HostCondition as condition:
            self.wait(sha, condition)
            return None
        return candidate, previous, protected, paper, paper_plan

    def roll_out(self, target: dict, candidate: str, previous: str, protected: dict, paper: PaperRelease,
                 paper_plan) -> None:
        """Start the candidate pair, switch to it, commit; a failure before the commit rolls back (`recover`)."""
        sha, image = target["revision"], target["image"]
        print(f"Preparing main Web release {sha}", flush=True)
        try:
            self.live.create(candidate, target["service"])
            self.live.start(candidate)
            self.live.warm(candidate)
            if paper_plan is not None:
                paper.start(target, paper_plan)
            self.host.create(candidate, image, live_socket=self.live.socket(candidate))
            # In place (ceremony audit D1): the previous Web stops before the candidate starts, so the remote pages are
            # out until it answers; a rollback starts the previous one again.
            self.host.stop(previous)
            self.host.start(candidate)
            self.host.switch(candidate)
            # Until `finish` the previous Paper controller serves, which the candidate Web may not read.
            self.host.warm(candidate, protected, paper=paper_plan is None)
            self.live.health(candidate)
            with self.live.barrier(candidate, idle=True, wait_for_lock=True) as held:
                held()
                self.github.ensure(target)
                self.host.ensure_protected(protected)
                held()
                self.host.persist_route(candidate)  # the commit: from here an interruption rolls forward
                self.finish(candidate, held)
            print(f"Committed Web release {sha} as {image}", flush=True)
        except Exception as error:
            # If recovery itself fails, retain the journal and every side for the next invocation/operator.
            report_failure("primary", error)
            waits = isinstance(error, (HostCondition, LiveBusy))  # Live became busy, or its lock wait expired
            self.recover(failed=not waits)
            # A Docker command that failed after the commit, and that the recovery made good, is no failed release.
            if not isinstance(error, DockerFailure) or self.host.disk_route() != candidate:
                if not waits:
                    raise
                self.wait(sha, error)
                return
        try:
            # The candidate's warm-up could not read Paper through it while Paper N-1 served: read the committed
            # release once now as the trade-exec account does. Nothing rolls back after the commit, so a failure is
            # only reported, in the service journal.
            self.host.exec_health()
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            report_failure("routed", error)

    def wait(self, sha: str, condition: Exception) -> None:
        """A host condition stopped the release of `sha` (HostCondition, a Live that became busy): nothing is marked
        failed, one notice says why, and the next tick tries again (doctor 20261122-31)."""
        summary = failure_summary(condition)
        print(f"Version {sha} waits: {summary}", flush=True)
        self.waits[f"wait:host:{sha}:{summary}"] = (
            f"Version {sha[:12]} waits for the host: {summary}. Nothing is marked failed and the next tick tries "
            "again; journalctl -u trade-release.service says more.")

    def follow(self, active: str) -> None:
        """Recreate the long-lived compose services whose definition the committed version changed (deploy/services.py),
        on a settled tick, while no Paper operation is in progress and Live is idle."""
        self.followed.run(active)

    def generation(self) -> Generation:
        if self._generation is None:
            self._generation = Generation(self)
        return self._generation

    def paper(self) -> PaperRelease:
        if self._paper is None:
            self._paper = PaperRelease(PaperHost(self.host.config), self.github)
        return self._paper

    def install(self) -> None:
        """A new host's first release: the admitted version's Paper controller, Live control and Web, with
        both routes written for the routers the installer starts next. Nothing ran before, so nothing rolls back;
        after a failure, remove the containers it created and install again."""
        paper = self.paper().host
        if (self.host.routes / "active.json").exists() or (paper.routes / "active.json").exists():
            raise RuntimeError("release routing already exists; do not overwrite it")
        target = self.github.approved()
        sha = target["revision"]
        if target["image"] is None:
            raise RuntimeError("the newest deploy-ready version is not admitted; install after a version is admitted")
        image = target["image"]
        self.host.pull(image, IMAGE_REF, sha)
        paper.pull(target["service"], SERVICE_REF, sha)
        # The record pairs the runtime with the service and CI checked their build inputs (ceremony audit A3).
        if not self.github.ancestor(paper.pull(target["runtime"], RUNTIME_REF), sha):
            raise RuntimeError("admitted runtime was not built from main")
        self.github.ensure(target)
        controller, web = PAPER + sha, f"{WEB}{sha}"
        self.live.prepare(None, target)  # creates the custody root and the control's snapshot
        self.host.definition(target["service"], sha)  # install-release.sh starts the routers from these files
        paper.persist_route(controller)  # the controller reads its own route to know it is the active one
        paper.create_controller(controller, target["service"], target["runtime"])
        self.live.create(web, target["service"])
        self.host.create(web, image, live_socket=self.live.socket(web))
        paper.start(controller)
        self.live.start(web)
        self.live.warm(web)
        self.host.start(web)
        self.host.persist_route(web)
        print(f"Created the first release {sha}; start the routers, then verify it", flush=True)

    def verify(self) -> None:
        """The installed first release: Paper and Web readiness, then the committed release through the execution
        interface. It changes nothing."""
        paper = self.paper().host
        controller, web = paper.disk_route(), self.host.disk_route()
        if paper.live_route() != controller or self.host.live_route() != web:
            raise RuntimeError("disk and loaded router state disagree")
        protected = self.host.protected()
        paper.warm_controller(controller, protected)
        self.host.warm(web, protected)
        until_ready(self.host.exec_health, 60, 3, errors=(RuntimeError, ValueError, subprocess.TimeoutExpired))  # just started
        print(f"Verified {web} and {controller}; automatic main releases can start", flush=True)

    def prune(self, target: dict | None = None) -> None:
        """Housekeeping after a settled tick: it must never fail or undo a release. `target` is the version this tick
        released or left waiting: its images stay, or the next tick would pull them all again (qOeOp/trade#3494)."""
        if self.transaction.exists():
            return
        try:
            paper_host = self.paper().host
            active = {self.host.disk_route(), paper_host.disk_route()}
            runtimes = {paper_host.runtime(name) for name in paper_host.managed(PAPER)}
            revisions = {path.name for path in self.failed.iterdir()} if self.failed.exists() else set()
            failed = {prefix + sha for sha in revisions for prefix in KINDS}
            # A failed version older than the routed one can no longer be chosen (GitSource.choose): neither its
            # marker nor its newest container is needed any more.
            routed = revision(self.host.disk_route())
            old = {sha for sha in revisions if sha != routed and self.github.ancestor(sha, routed)}
            # A Live controller and its directory survive while its Web does: a return by hand needs both.
            kept = {revision(name) for name in self.host.managed(WEB)}
            active |= {LIVE + sha for sha in kept}
            runtimes |= self.live.runtimes()  # read before its directories are pruned
            self.cleaned = self.host.prune(KINDS, active, failed, runtimes,
                                           frozenset(prefix + sha for sha in old for prefix in KINDS),
                                           frozenset(target[key] for key in ("image", "service", "runtime"))
                                           if target else frozenset())
            self.live.prune(kept)
            remaining = {revision(name, prefix) for prefix in KINDS for name in self.host.managed(prefix)}
            for sha in sorted(old - remaining):  # a running one, or one routed, stays with its marker
                (self.failed / sha).unlink()
                self.cleaned.append(f"failed/{sha}")
            if old - remaining:
                sync_directory(self.failed)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            report_failure("cleanup", error)

    def settle(self) -> None:
        """Compare the host with the routed version's admitted record (deploy/services.py `settled`). Like prune it
        never fails the tick: one it cannot read leaves the notice as it was."""
        try:
            self.settled = settled(self, self.cleaned, self.followed.present, self.followed.wanted)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            report_failure("settled", error)

    def handoff(self, control: str | None) -> bool:
        """Hand control over to the admitted version's own control code unless it is `control`, the one running;
        True when it did. A version marked failed keeps its control, which hands the next one over."""
        target = self.github.approved()
        sha = target["revision"]
        if target["image"] is None or sha == control:
            return False
        if control is not None and not self.github.ancestor(control, sha):
            return False
        hand_off(self.host, target, control)
        return True

    def tick(self) -> bool:
        """One release step under the running control; True when it handed control over instead.

        A newer admitted control takes over first, before this one prepares or recovers anything, so a control
        whose own preparation or recovery fails cannot keep out the version that fixes it (doctor 20261116-06,
        the user 2026-11-16). A pending transaction is then recovered by whichever control runs, the newer one
        included, which reads the journal only in exactly its own format (`read_journal`)."""
        control = running(self.state)
        if self.handoff(control):
            return True
        if (self.state / "paper-transaction.json").exists():
            # Earlier versions kept a second, Paper journal, which this control does not read (ceremony audit D3).
            raise ReleaseRefusal("an earlier version's Paper release journal is pending; left for the operator",
                                 "earlier Paper release journal pending")
        if control is None:
            # The bootstrap copy only hands over: it has no revision and recovers nothing.
            if self.transaction.exists():
                raise ReleaseRefusal("a pending release transaction waits for an admitted control",
                                     "pending journal waits for a control")
            print("No admitted version to hand release control to", flush=True)
            return False
        if before_0_10(self.host.docker):  # whose ledger this control would not find by its names
            raise ReleaseRefusal(f"this host's services are compose project {BEFORE_0_10}'s, and this version's are "
                                 f"{PROJECT}'s: the operator reinstalls the host (deploy/remote/README.md, A host "
                                 "installed before 0.10); nothing was changed",
                                 "the host was installed before 0.10; the operator reinstalls it")
        self.host.prepare()
        if self.generation().resume(control):  # its ledger may be down: before any recovery reads it
            return False
        pending = self.transaction.exists()
        self.recover()
        if pending:
            print("Recovered a pending release transaction; the next tick goes on from there", flush=True)
            return False
        active = self.host.disk_route()
        self.host.checked(active)
        self.unpause()
        self.live.restore(active)
        self.generation().finish(revision(active))
        target = self.github.choose(revision(active), self.failed)
        if target:
            self.apply(target)
        else:
            print(f"Nothing to release from deploy-ready (its newest version is running, withheld, "
                  f"not ahead of it, or failed here before); keeping {active}", flush=True)
        if not target:  # a tick that released something leaves the services to the next one
            self.follow(active)
        self.prune(target)
        if not target:
            self.settle()
        return False

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("handoff", "install", "verify", "tick", "failed"))
    args = parser.parse_args()
    if args.action == "failed":  # trade-release-failed.service: needs neither Docker nor the env file
        state = Config.state
        with (state / "lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            notices = Notices(state)
            notices.ended(os.environ.get("MONITOR_SERVICE_RESULT"), os.environ.get("MONITOR_EXIT_STATUS"))
            notices.send()
        return
    config = Config.installed()
    host = WebHost(config)
    config.state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (config.state / "lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "tick":
            try:
                handed = tick(host, Notices(config.state))
            except Exception as error:
                report_failure("release", error)
                raise SystemExit(NOTICED) from error
            if handed:
                raise SystemExit(HANDOFF)
            return
        host.prepare()
        release = Release(host, GitSource(config.state))
        if args.action == "handoff":  # install-release.sh: the first control, from the admitted image
            if running(config.state) is not None:
                raise RuntimeError("an installed control hands over only within a tick")
            if not release.handoff(None):
                raise RuntimeError("the newest deploy-ready version is not admitted; install after a version is admitted")
        elif args.action == "install":
            release.install()
        else:
            release.verify()


def tick(host: WebHost, notices: Notices) -> bool:
    """One timer tick, then the failure notices of what it and the routed Web saw; True when it handed control over."""
    github = GitSource(host.state)  # one fetch of the channel for the whole tick (GitSource.approved)
    release = None
    try:
        release = Release(host, github)
        handed = release.tick()  # it prepares the host after any handoff
        notices.released(None)
        if not handed:  # a handoff's second tick, under the new control, says what that version waits for
            if not release.lock_held:
                notices.observe("wait", release.waits)
            if release.settled is not None:
                notices.observe("settled", release.settled)
        return handed
    except Exception as error:
        # A fetch that failed right after one that succeeded leaves the release kind unobserved: what was sent
        # stays sent and nothing new is sent. The next tick's failure is noticed.
        if not (isinstance(error, SourceUnreachable) and error.first):
            notices.released(failure_summary(error), getattr(error, "key", None))
        raise
    finally:
        notices.watch(lambda path, routed=False: host.probe(host.disk_route(), path, routed), host.condition,
                      lambda: new_line(github, revision(host.disk_route())))
        notices.space(host.config.data, host.state)
        notices.drifted(lambda: drift(host, github, release.followed.present if release else None))
        notices.send()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        report_failure("release", error)
        raise SystemExit(1) from error
