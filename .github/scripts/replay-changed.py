"""Select the replay image build: does HEAD's replay input differ from the build it would replace?

Usage: python3 .github/scripts/replay-changed.py            (writes `changed` to GITHUB_OUTPUT)
       python3 .github/scripts/replay-changed.py --current IMAGE   (prints the branch's current replay image)

A pull request compares with its base, as ci-paths.py does. A push to main compares with the revision the last main
replay build (`main-built`; `main` itself moves only to a different image, publish-platform-image.sh) was built from,
read from its label: a replay input changed since that build, or no such build can be read, selects a build. Comparing
with the image, not with the previous push, means a cancelled or failed run leaves the next one to build, so `main`
never stays behind the replay inputs on main. Any other event builds.
A line's release branch `release/0.N` has tags of its own, `release-0.N` and `release-0.N-built`. Until its first build
it stands on the image its line's newest release runs on, so a fix that changes no replay input keeps every replay
identity of that release.
A difference only in what the image copies but never reads selects no build, since a new digest would leave every
passed run behind the image: `pyproject.toml`'s `project.version`, `build-system` and `tool.uv.build-backend`, which
an install with `--no-install-project` never reads, nor its `dependency-groups`, which `--no-dev` never installs; and in
`uv.lock` whatever `dependency_lock_sha256` (engine/config.py runtime_lock) leaves out: the project's own version, so
a release changes no replay identity, and the dev group and what only it reaches. Any other `uv.lock` difference
builds: Live backs a run only with replays whose `dependency_lock_sha256` equals its execution image's
(live/admission.py REPLAY_CODE).
"""

import os
import re
import shlex
from pathlib import Path
import subprocess
import sys
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deploy.registry import Registry  # noqa: E402  (stdlib only)
from deploy.release_host import VERSION  # noqa: E402
from engine.config import runtime_lock  # noqa: E402  (stdlib only; the image's own reading of uv.lock)


RELEASE = re.compile(r"release/(0\.(?:0|[1-9][0-9]*))")  # a line's release branch
WORKFLOW = ".github/workflows/runtime-image.yml"
DOCKERFILE = "engine/runtime/replay.Dockerfile"


def replay_paths(root: str = ".") -> list[str]:
    """What a replay build reads: the workflow that builds it, its Dockerfile and ignore file, and every file the
    Dockerfile copies from the build context (the replay closure, pyproject.toml and uv.lock). `root` is the
    checkout."""
    copied = []
    with open(os.path.join(root, DOCKERFILE), encoding="utf-8") as source:
        for line in source:
            words = [] if line.lstrip().startswith("#") else shlex.split(line)
            if words[:1] == ["COPY"] and not any(word.startswith("--from=") for word in words):
                copied += [word for word in words[1:-1] if not word.startswith("--")]
    # A release branch's workflow differs from the released one in what makes it a release branch, not in the image.
    return [*([] if branch() != "main" else [WORKFLOW]), DOCKERFILE, f"{DOCKERFILE}.dockerignore", *copied]


def branch() -> str:
    """The branch this run builds for: a release branch or main."""
    name = os.environ.get("GITHUB_BASE_REF") or os.environ.get("GITHUB_REF_NAME") or "main"
    return name if RELEASE.fullmatch(name) else "main"


def replay_tag() -> str:
    """The tag of the current replay image of `branch`: `main`, or `release-0.N`. Its last build is `<tag>-built`."""
    return branch().replace("/", "-")


def released(image: str) -> str | None:
    """The replay image `image@sha256:...` the newest release of this release branch's line runs on, which its commits
    keep until one changes a replay input; None on main or when it cannot be read."""
    if (found := RELEASE.fullmatch(branch())) is None:
        return None
    tags = [tag for tag in subprocess.run(["git", "tag", "-l", f"v{found[1]}.*"], check=True, capture_output=True,
                                          text=True).stdout.split() if VERSION.fullmatch(tag[1:])]
    if not tags:
        return None
    newest = max(tags, key=lambda tag: int(tag.rsplit(".", 1)[1]))
    revision = subprocess.run(["git", "rev-parse", f"{newest}^{{commit}}"], check=True, capture_output=True,
                              text=True).stdout.strip()
    service = f"{image.rsplit('/', 1)[0]}/trade-service:sha-{revision}"
    done = subprocess.run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", service,
                           "/etc/trade/replay-runtime"], check=False, capture_output=True, text=True)
    pair = done.stdout.strip()
    return pair if done.returncode == 0 and pair.startswith(f"{image}@sha256:") else None


def current(image: str) -> str:
    """The current replay image of `branch`: its tag or, before a release branch's first build, what `released` names."""
    tag = f"{image}:{replay_tag()}"
    return tag if branch() == "main" or built_from(f"{tag}-built") else released(image) or tag


def last_built(image: str) -> str | None:
    """The revision the last replay build of `branch` was made from, or, before a release branch's first, the one of
    the image its line's newest release runs on."""
    built = built_from(f"{image}:{replay_tag()}-built")
    if built is None and (pair := released(image)):
        built = built_from(pair)
    return built


def pathspec(path: str) -> str:
    return f":(top,glob,exclude){path[1:]}" if path.startswith("!") else f":(top,glob){path}"


def built_from(image: str) -> str | None:
    """The revision label of `image` (ghcr.io/name:tag or @digest; its amd64 image), read anonymously; None when it cannot be
    read."""
    name, tag = image.split("@", 1) if "@" in image else image.rsplit(":", 1)
    try:
        registry = Registry()
        manifest = registry.manifest(name, tag)
        child = next(item["digest"] for item in manifest["manifests"]
                     if item.get("platform", {}).get("architecture") == "amd64") if "manifests" in manifest else tag
        revision = registry.config(name, child)["config"]["Labels"]["org.opencontainers.image.revision"]
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        return None
    return revision if isinstance(revision, str) else None


def changed(event: str, paths: list[str], base: str, image: str) -> bool:
    if not paths or any(not path for path in paths):
        raise ValueError("nonempty path patterns are required")
    if event == "pull_request":
        if not base:
            raise ValueError("a PR base is required")
    elif event == "push":
        base = last_built(image) or ""
        if not base or subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], check=False,
                                      capture_output=True).returncode:
            return True
    else:
        return True
    return differs(base, paths)


def differs(base: str, paths: list[str]) -> bool:
    """Whether a replay input differs between `base` and HEAD in what the replay image reads."""
    result = subprocess.run(["git", "diff", "--name-only", base, "HEAD", "--", *map(pathspec, paths)], check=False,
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("cannot compare the replay inputs")
    return any(not _same_replay(name, base) for name in result.stdout.splitlines())


def _show(revision: str, name: str) -> str:
    return subprocess.run(["git", "show", f"{revision}:{name}"], check=True, capture_output=True, text=True).stdout


def _replayed(text: str) -> dict:
    """`pyproject.toml` parsed, without its project version, build backend or dependency groups."""
    data = tomllib.loads(text)
    data["project"].pop("version", None)
    data.pop("build-system", None)
    data.pop("dependency-groups", None)
    data.get("tool", {}).get("uv", {}).pop("build-backend", None)
    return data


def _locked(text: str) -> dict:
    """`uv.lock` as engine.config.dependency_lock_sha256 reads it."""
    return runtime_lock(text.encode())


def _same_replay(name: str, base: str) -> bool:
    """Whether `name` differs between `base` and HEAD only in what the replay image never reads."""
    read = {"pyproject.toml": _replayed, "uv.lock": _locked}.get(name)
    if read is None:
        return False
    try:
        return read(_show(base, name)) == read(_show("HEAD", name))
    except (subprocess.CalledProcessError, tomllib.TOMLDecodeError, KeyError, TypeError, AttributeError, ValueError,
            StopIteration):
        return False


def main() -> None:
    if sys.argv[1:2] == ["--current"]:
        print(current(sys.argv[2]))
        return
    value = changed(os.environ["CI_EVENT_NAME"], replay_paths(), os.environ.get("CI_BASE_SHA", ""),
                    os.environ.get("CI_REPLAY_IMAGE", ""))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"changed={str(value).lower()}\n")


if __name__ == "__main__":
    main()
