"""Record the replay image a main commit pairs with when its push built none, for release-ready's channel record.

A main push whose replay inputs equal, in what the image reads, those of the revision `main-built` names builds no
replay image (replay-changed.py); the changes job passes that revision on as BASE. The commit holds the content of
that revision's build (`sha-BASE`), and pairs with the index `main` names when `main` holds that content, as research
resolves it (runtime/image.py resolve): `main` keeps its digest across builds equal in all but the revision label
(publish-platform-image.sh, #4582). When `main` holds another content, from a later build, the commit pairs with
none and the record says so with null: a release without a pair runs no research from its service image. A push that
builds the replay image has its pair written where the tags are decided (publish-platform-image.sh PAIR_RECORD).

Reads the registry anonymously, as replay-changed.py does; any read failure fails the job, so a rerun records again.
"""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("replay_changed", HERE / "replay-changed.py")
selector = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(selector)

DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
REVISION = re.compile(r"[0-9a-f]{40}\Z")
READS = 5  # reads of `main` before pairing with none
INDEX_KINDS = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")


def _open(url: str, token: str, accept: str | None = None):
    headers = {"Authorization": f"Bearer {token}", **({"Accept": accept} if accept else {})}
    return urlopen(Request(url, headers=headers), timeout=60)


def index(image: str, tag: str) -> tuple[str, str, str]:
    """The manifest index digest `image:tag` names, the revision label of its amd64 image, and its content: both
    native platforms' configuration, root filesystem, architecture and OS without the revision label, as
    publish-platform-image.sh compares them."""
    registry, name = image.split("/", 1)
    with urlopen(f"https://{registry}/token?scope=repository:{name}:pull", timeout=60) as response:
        token = json.load(response)["token"]
    with _open(f"https://{registry}/v2/{name}/manifests/{tag}", token, selector.ACCEPT) as response:
        raw = response.read()
        announced = response.headers.get("Docker-Content-Digest")
    digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    if announced and announced != digest:
        raise ValueError(f"{image}:{tag} announced {announced} for a manifest whose digest is {digest}")
    manifest = json.loads(raw)
    if manifest.get("mediaType") not in INDEX_KINDS or not isinstance(manifest.get("manifests"), list):
        raise ValueError(f"{image}:{tag} is no manifest index of native platforms")
    platforms = {}
    for arch in ("amd64", "arm64"):
        child = next(item["digest"] for item in manifest["manifests"]
                     if item.get("platform", {}).get("architecture") == arch)
        with _open(f"https://{registry}/v2/{name}/manifests/{child}", token, selector.ACCEPT) as response:
            config = json.load(response)["config"]["digest"]
        with _open(f"https://{registry}/v2/{name}/blobs/{config}", token) as response:
            platforms[arch] = json.load(response)
    revision = platforms["amd64"]["config"]["Labels"]["org.opencontainers.image.revision"]
    if not DIGEST.fullmatch(digest) or not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise ValueError(f"{image}:{tag} has no valid digest or revision label")
    for value in platforms.values():
        value["config"]["Labels"].pop("org.opencontainers.image.revision", None)
    content = json.dumps([{key: platforms[arch].get(key) for key in ("config", "rootfs", "architecture", "os")}
                          for arch in ("amd64", "arm64")], sort_keys=True)
    return digest, revision, content


def paired(image: str, base: str) -> str | None:
    """The replay image reference HEAD pairs with, given the revision `base` it builds the same image as, or None."""
    if not REVISION.fullmatch(base) or selector.differs(base, selector.replay_paths()):
        raise ValueError(f"HEAD builds no image of its own only when its replay inputs equal {base!r}'s")
    _, label, content = index(image, f"sha-{base}")
    if label != base:
        raise ValueError(f"{image}:sha-{base} was built from {label}")
    # The build of `base` moves `main` after `main-built`, and ghcr may serve it late: read it a few times.
    for attempt in range(READS):
        digest, _, now = index(image, "main")
        if now == content:
            return f"{image}@{digest}"
        if attempt < READS - 1:
            time.sleep(3)
    return None


def main() -> None:
    image, base = os.environ["IMAGE"], os.environ["BASE"]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    replay = paired(image, base)
    if replay is None:
        print(f"::warning::{revision} pairs with no replay image: {image}:main holds another content than "
              f"sha-{base}", file=sys.stderr)
    Path("release.json").write_text(json.dumps({"revision": revision, "replay": replay}) + "\n")
    print(f"{revision} pairs with replay image {replay}")

if __name__ == "__main__":
    main()
