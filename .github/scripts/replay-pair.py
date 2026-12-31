"""Decide, before a main commit's service image is built, the replay runtime that image pairs with.

The service image records the replay runtime its release pairs with (docs/plans/product-distribution-20261208.zh.md
section 7). The pair is the index `trade-runtime:main` names once it holds this commit's replay content, as research
resolves it (runtime/image.py resolve). A replay image is rebuilt only when a replay input changes
(replay-changed.py), so that content comes from the main build of this commit or of an earlier one with the same replay
inputs: the revision `main-built` names once those builds have published. `main` then holds that content when it
moved to that build, or kept an index equal to it in all but the revision label (publish-platform-image.sh, #4582).

So this first waits while a runtime-image push run of this commit or an ancestor can still publish a replay image,
or, when this commit's replay inputs differ from `main-built`'s, while its own run has yet to appear; then it reads `main-built` and `main`. Anything else
pairs with none: `main-built` names a revision with other replay inputs (a build failed, or a later one published),
`main` holds another content. A service image without a pair runs no research from it, so no release is made on one
(release.cjs). A registry that cannot be read says nothing about the pair: it is read again for FAILED_WAIT, and then
this fails, so the commit is not taken for an unpaired one, its checks withhold it, and running the job again pairs it
unless a later replay build has published.

On a line's release branch `main` and `main-built` are its own tags (replay-changed.py replay_tag).

Writes `replay=<image>@sha256:...` or an empty `replay=` to GITHUB_OUTPUT.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.parse

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("replay_changed", HERE / "replay-changed.py")
assert _spec is not None and _spec.loader is not None
selector = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(selector)
from deploy.registry import MANIFESTS, Registry  # noqa: E402  (the selector put the checkout on the path)

DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
REVISION = re.compile(r"[0-9a-f]{40}\Z")
PAIR = re.compile(r"ghcr\.io/[a-z0-9._-]+/trade-runtime@sha256:[0-9a-f]{64}\Z")
INDEX_KINDS = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")
WORKFLOW = "runtime-image.yml"
READS = 5  # reads of a tag ghcr may serve late, 3 s apart
WAIT = 30 * 60  # the longest wait for running runtime builds; the job's timeout is longer
POLL = 30
FAILED_WAIT = 10 * 60  # how long failed reads of the registry are repeated, POLL apart
START = timedelta(minutes=15)  # a run GitHub created gets its first job well within this


def warn(message: str) -> None:
    print(f"::warning title=Replay pair::{message}", file=sys.stderr)


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], check=False, capture_output=True, text=True)


def index(image: str, tag: str) -> tuple[str, str, str]:
    """The manifest index digest `image:tag` names, the revision label of its amd64 image, and its content: both
    native platforms' configuration, root filesystem, architecture and OS without the revision label, as
    publish-platform-image.sh compares them. Reads the registry anonymously (deploy/registry.py)."""
    registry = Registry()
    raw, headers = registry.read(image, f"manifests/{tag}", MANIFESTS)
    announced = headers.get("Docker-Content-Digest")
    digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    if announced and announced != digest:
        raise ValueError(f"{image}:{tag} announced {announced} for a manifest whose digest is {digest}")
    manifest = json.loads(raw)
    if manifest.get("mediaType") not in INDEX_KINDS or not isinstance(manifest.get("manifests"), list):
        raise ValueError(f"{image}:{tag} is no manifest index of native platforms")
    platforms = {arch: registry.config(image, next(item["digest"] for item in manifest["manifests"]
                                                   if item.get("platform", {}).get("architecture") == arch))
                 for arch in ("amd64", "arm64")}
    revision = platforms["amd64"]["config"]["Labels"]["org.opencontainers.image.revision"]
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise ValueError(f"{image}:{tag} has no valid revision label")
    for value in platforms.values():
        value["config"]["Labels"].pop("org.opencontainers.image.revision", None)
    content = json.dumps([{key: platforms[arch].get(key) for key in ("config", "rootfs", "architecture", "os")}
                          for arch in ("amd64", "arm64")], sort_keys=True)
    return digest, revision, content


def ancestor(revision: object, head: str) -> bool:
    return (isinstance(revision, str) and bool(REVISION.fullmatch(revision))
            and git("merge-base", "--is-ancestor", revision, head).returncode == 0)


def same_inputs(base: str) -> bool:
    """Whether HEAD's replay inputs equal `base`'s in what the replay image reads; False for a revision this
    history lacks."""
    if git("cat-file", "-e", f"{base}^{{commit}}").returncode:
        return False
    return not selector.differs(base, selector.replay_paths())


def api(path: str) -> dict:
    return json.loads(subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True,
                                     timeout=60).stdout)


def replaying(repository: str, run: dict, now: datetime) -> bool:
    """Whether an unfinished runtime-image run can still move `main`: its `changes` job has yet to finish, or it
    builds the replay image and has yet to publish it. A run that builds only the execution image cannot, nor one
    that has no job START after GitHub created it: such a run never started (one stayed queued for weeks)."""
    jobs = api(f"repos/{repository}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
    if not jobs:
        return now - datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")) < START
    named: dict[str, list[dict]] = {}
    for job in jobs:  # a matrix job is named `replay-image (arm64, ...)`, a skipped one `replay-image`
        named.setdefault(job["name"].split(" (", 1)[0], []).append(job)
    def done(name: str) -> bool:
        return bool(named.get(name)) and all(job["status"] == "completed" for job in named[name])
    def passed(name: str) -> bool:
        return done(name) and all(job["conclusion"] == "success" for job in named[name])
    if not done("changes"):
        return True
    if not passed("changes"):
        return False
    if not done("replay-image"):
        return True  # listed a moment after `changes` finished, or still building
    return passed("replay-image") and not done("replay-manifest")


def building(image: str, repository: str, head: str, now: datetime | None = None) -> bool:
    """Whether a runtime-image push run of HEAD or an ancestor can still move `main`, or HEAD's replay inputs differ
    from `main-built`'s, as runtime-image's `changes` job compares them, and its own run is not listed yet (GitHub
    creates the runs of one push a moment apart)."""
    now = now or datetime.now(UTC)
    runs = api(f"repos/{repository}/actions/workflows/{WORKFLOW}/runs?event=push&branch="
               f"{urllib.parse.quote(selector.branch(), safe='')}&per_page=100")[
        "workflow_runs"]
    if any(run["status"] != "completed" and ancestor(run["head_sha"], head) and replaying(repository, run, now)
           for run in runs):
        return True
    if any(run["head_sha"] == head for run in runs):
        return False
    built = selector.last_built(image)
    return not built or not REVISION.fullmatch(built) or not same_inputs(built)


def settle(image: str, repository: str, head: str, sleep: Callable[[float], None], clock: Callable[[], float]) -> None:
    """Wait until no runtime build that can move `main` toward HEAD's content still runs, at most WAIT seconds."""
    deadline = clock() + WAIT
    while True:
        try:
            if not building(image, repository, head):
                return
        except Exception as error:  # noqa: BLE001  (an unreadable listing is waited out, never a failed build)
            warn(f"cannot tell whether a runtime build still runs ({error}); reading again")
        if clock() >= deadline:
            warn(f"runtime builds still ran, or could not be listed, after {WAIT} s: pairing with what is published")
            return
        sleep(POLL)


def paired(image: str, sleep: Callable[[float], None]) -> str | None:
    """The replay image reference HEAD pairs with, or None, from what `main-built` and `main` name now."""
    tag = selector.replay_tag()
    for attempt in range(READS):  # a `main-built` just moved may be served late
        base = selector.last_built(image)
        if base and REVISION.fullmatch(base) and same_inputs(base):
            break
        if attempt < READS - 1:
            sleep(3)
    else:
        if base is None:
            raise OSError(f"{image}:{tag}-built could not be read")
        warn(f"{image}:{tag}-built names no build with this commit's replay inputs")
        return None
    if "@" in (current := selector.current(image)):  # a release branch that built none yet: its line's newest release's
        return current
    _, label, content = index(image, f"sha-{base}")
    if label != base:
        raise ValueError(f"{image}:sha-{base} was built from {label}")
    for attempt in range(READS):  # the build of `base` moves `main` with `main-built`, and ghcr may serve it late
        digest, _, now = index(image, tag)
        if now == content:
            return f"{image}@{digest}"
        if attempt < READS - 1:
            sleep(3)
    warn(f"{image}:{tag} holds another content than sha-{base}")
    return None


def decide(image: str, repository: str, head: str, sleep: Callable[[float], None] | None = None,
           clock: Callable[[], float] | None = None) -> str | None:
    sleep, clock = sleep or time.sleep, clock or time.monotonic
    settle(image, repository, head, sleep, clock)
    deadline = clock() + FAILED_WAIT
    while True:
        try:
            pair = paired(image, sleep)
            break
        except Exception as error:  # noqa: BLE001  (whatever failed, the next read may not)
            if clock() >= deadline:
                raise
            warn(f"cannot read the replay images ({error}); reading again")
        sleep(POLL)
    if pair is not None and not PAIR.fullmatch(pair):
        raise ValueError(f"the replay pair {pair!r} is no trade-runtime digest reference")
    return pair


def main() -> None:
    head = git("rev-parse", "HEAD").stdout.strip()
    pair = decide(os.environ["IMAGE"], os.environ["GITHUB_REPOSITORY"], head)
    print(f"{head} pairs with replay image {pair or 'none'}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"replay={pair or ''}\n")


if __name__ == "__main__":
    main()
