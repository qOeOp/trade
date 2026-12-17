"""Replacement of the Paper API, never of its independently running strategies.

The Paper controller moves only inside the release of the same version (deploy/release.py Release.apply): 0.x keeps
no compatibility between versions, so Web N never serves beside a Paper controller N-1 once a release settles.
`prepare` refuses before the release's journal; `start` warms the candidate beside the routed controller, unrouted;
`switch` hands it the API in one route change, under the Live account lock, right after the Web's route is committed
(ceremony audit D3: the release's one journal covers Paper too, so there is no second journal or held-starts phase).
A rollback stops the candidate, or routes the previous controller back when a return by hand routed it (`restore`).
"""

import os
from pathlib import Path
from .paper_host import PAPER, PaperHost
from .release_host import RELEASE_MEMORY_MIB, RUNTIME_REF, revision, sync_directory
from .refusals import HostCondition


def mark_failed(failed: Path, sha: str) -> None:
    """Mark revision `sha` failed, one marker per version: a failed or interrupted uncommitted attempt, not a verdict
    about strategy evidence."""
    failed.mkdir(exist_ok=True)
    with (failed / sha).open("w") as out:
        out.write("Release failed or was interrupted before commit; inspect the host service journal.\n")
        out.flush()
        os.fsync(out.fileno())
    sync_directory(failed)


class PaperRelease:
    def __init__(self, host: PaperHost, source):
        self.host, self.source = host, source

    def prepare(self, target: dict) -> dict | None:
        """The Paper side's refusals before any journal of the release, so a transient one marks nothing failed.
        None when the controller already serves this revision. Release.apply pulled the service image."""
        sha = target["revision"]
        # The release's one memory wait: its Paper and Live control candidates start beside the routed ones
        # (RELEASE_MEMORY_MIB), the Live control one also when Paper already serves this revision. The Web is replaced in
        # place.
        if not self.host.memory_available():
            raise HostCondition("insufficient memory for the release's candidates",
                                f"host memory below the {RELEASE_MEMORY_MIB} MiB a handoff needs; the release waits")
        candidate, previous = PAPER + sha, self.host.disk_route()
        self.host.normalize()  # also ends a held-starts route an earlier version's control left (ceremony audit D3)
        if previous == candidate:
            return None
        if self.host.live_route() != previous:
            raise RuntimeError("Paper disk/live routes disagree")
        # The record pairs the runtime with the service and CI checked their build inputs (ceremony audit A3);
        # the host still holds the runtime to a build commit on main, as it does the other images.
        if not self.source.ancestor(self.host.pull(target["runtime"], RUNTIME_REF), sha):
            raise RuntimeError("admitted runtime was not built from main")
        return {"candidate": candidate, "previous": previous}

    def start(self, target: dict, plan: dict) -> None:
        """Inside the release's journal: create and warm the candidate beside the routed controller, which keeps the
        API. Raising leaves the journal for Release.recover, which discards the candidate."""
        candidate = plan["candidate"]
        print(f"Preparing Paper controller {target['revision']}; new starts will use {target['runtime']}", flush=True)
        self.host.create_controller(candidate, target["service"], target["runtime"])
        self.host.start(candidate)
        self.host.warm_controller(candidate, self.host.protected())

    def switch(self, candidate: str) -> None:
        """Hand the API to the warmed `candidate` in one route change, once no lifecycle operation is in flight on the
        routed controller; nothing when it is routed already. Runs again after an interruption (Release.finish)."""
        previous = self.host.disk_route()
        if previous == candidate:
            if self.host.live_route() != candidate:  # interrupted between the route on disk and its reload
                self.host.switch(candidate)
            return
        revision(candidate, PAPER)
        self.host.checked(previous)
        if not self.host.inspect(candidate)["running"]:  # a host restart since `start`
            self.host.start(candidate)
            self.host.warm_controller(candidate, self.host.protected())
        with self.host.barrier(self.host.inspect(candidate)["image"]) as held:
            held()
            self.host.stop(previous)
            held()
            self.host.persist_route(candidate)
            self.host.switch(candidate)
        print(f"Paper API on controller {revision(candidate, PAPER)}; existing runner/egress containers were "
              "not restarted", flush=True)

    def restore(self, candidate: str, previous: str) -> None:
        """A rollback's Paper side. A candidate that was never routed stops. One that is routed (a return by hand,
        deploy/remote/README.md) hands the API back to the `previous` controller, which starts and warms first; with no
        such controller left the rollback stops and keeps its journal for the operator."""
        if self.host.disk_route() == candidate:
            if not self.host.exists(previous):
                raise RuntimeError("the previous Paper controller is gone; the rollback keeps its journal")
            self.host.start(previous)
            self.host.warm_controller(previous, self.host.protected())
            self.switch(previous)
        elif self.host.exists(candidate) and self.host.inspect(candidate)["running"]:
            self.host.stop(candidate)
