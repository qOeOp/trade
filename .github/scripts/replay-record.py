"""Record the replay image a main commit pairs with, for release-ready's channel record (release.json).

The replay image `main` names a content, not a commit (publish-platform-image.sh): it keeps its digest and label
across builds whose image equals it in all but the revision label, so research runs identified by that digest stay
current, while `main-built` moves to every main build. A main commit's content is that of `main-built` when its replay
inputs equal, in what the image reads (replay-changed.py differs), those of the revision `main-built` was built from,
as the changes job selected; otherwise that of this run's own build (`sha-REV`), when it made one. The commit pairs
with the digest `main` names when `main` holds that content, as research resolves it (runtime/image.py resolve),
otherwise with the index of the build that does; with no such build, with none, and the record says so with null: a
release without a pair runs no research from its service image.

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
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("replay_changed", HERE / "replay-changed.py")
selector = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(selector)

DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
REVISION = re.compile(r"[0-9a-f]{40}\Z")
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


def _known(revision: str) -> bool:
    return not subprocess.run(["git", "cat-file", "-e", f"{revision}^{{commit}}"], check=False,
                              capture_output=True).returncode


def paired(image: str, revision: str, built: bool) -> str | None:
    """The replay image reference `revision` pairs with, or None."""
    built_digest, source, built_content = index(image, "main-built")
    if _known(source) and not selector.differs(source, selector.replay_paths()):
        found = built_digest, built_content
    elif built:
        own, label, content = index(image, f"sha-{revision}")
        if label != revision:
            raise ValueError(f"{image}:sha-{revision} was built from {label}")
        found = own, content
    else:
        return None
    digest, _, content = index(image, "main")
    return f"{image}@{digest if content == found[1] else found[0]}"


def main() -> None:
    image, built = os.environ["IMAGE"], os.environ["BUILT"]
    if built not in ("true", "false"):
        raise SystemExit(f"BUILT must be true or false, not {built!r}")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    replay = paired(image, revision, built == "true")
    if replay is None:
        print(f"::warning::{revision} pairs with no replay image: its replay inputs differ from those of "
              f"{image}:main-built and this run built none", file=sys.stderr)
    Path("release.json").write_text(json.dumps({"revision": revision, "replay": replay}) + "\n")
    print(f"{revision} pairs with replay image {replay}")


if __name__ == "__main__":
    main()
