"""Name the images CI admitted in a compose env file (README.md here, Image versions).

The channel admits amd64 digests. This host may be arm64, so each admitted digest must sit in its
build's published platform manifest, and the env file gets this CPU's image from that manifest.
Everything read is public and read with no credential. Nothing is pulled or recreated; a workstation's
deploy/update.sh (deploy/update.py) also keeps the admitted revision's own compose.yaml and moves the services.
The default channel, deploy-ready, admits versions (production; a server runs this too); main-ready admits
every checked main build (staging).
"""

import argparse
import json
import os
from pathlib import Path
import platform
import sys
import tempfile

from .source import GitSource
from .registry import Registry
from .release_host import IMAGE_REF, REVISION, RUNTIME_REF, SERVICE_REF, SOURCE, sync_directory


# Field, env key and pattern.
FIELDS = (
    ("image", "TRADE_IDE_IMAGE", IMAGE_REF),
    ("service", "TRADE_SERVICE_IMAGE", SERVICE_REF),
    ("runtime", "TRADE_RUNTIME_IMAGE", RUNTIME_REF),
)
# The tag prefix of a field's platform index. The release's runtime is the execution image for Paper and Live
# (`exec-sha-REV` in ghcr.io/qoeop/trade-runtime, beside the replay image's `sha-REV`).
PREFIXES = {"runtime": "exec-"}
# The env key of the replay runtime the release pairs with: empty when it recorded none.
REPLAY = "TRADE_REPLAY_IMAGE"
CHANNELS = {"deploy": "deploy-ready", "main": "main-ready"}
ARCHITECTURES = {"arm64": "arm64", "aarch64": "arm64", "amd64": "amd64", "x86_64": "amd64"}


def records(source: GitSource, branch: str = CHANNELS["deploy"]):
    """The channel's records, newest first."""
    for commit in source.git("log", "--format=%H", f"refs/heads/{branch}", "--", "release.json").splitlines():
        yield json.loads(source.git("show", f"{commit}:release.json"))


def admitted(history, revision: str | None = None) -> dict:
    """The newest admitted record, or that of one revision. A later null record withholds its revision only."""
    withheld = set()
    for record in history:
        sha = record.get("revision")
        if record.get("image") is None:
            withheld.add(sha)
        elif sha not in withheld and record.get("service") and record.get("runtime") and revision in (None, sha):
            return record
    raise RuntimeError(f"no admitted record for {revision or 'any revision'} names all three images")


def withheld(history) -> set:
    """The revisions the channel withholds above its newest admitted record (the one `admitted` picks)."""
    held = set()
    for record in history:
        if record.get("image") is None:
            held.add(record.get("revision"))
        elif record.get("revision") not in held:
            break
    return held


def native(registry: Registry, reference: str, pattern, architecture: str, revision: str | None,
           prefix: str = "") -> tuple[str, str]:
    """This CPU's image of an admitted digest's build, and the revision it was built from. `prefix` is the tag
    prefix of the build's platform index."""
    if not isinstance(reference, str) or not pattern.fullmatch(reference):
        raise RuntimeError(f"not an admitted image reference: {reference!r}")
    repository, digest = reference.split("@")

    def built(candidate: str, expected: str) -> str:
        config = registry.config(repository, candidate)
        labels = config["config"]["Labels"]
        source = labels.get("org.opencontainers.image.revision")
        if (
            config["architecture"] != expected
            or labels.get("org.opencontainers.image.source") != SOURCE
            or not isinstance(source, str)
            or not REVISION.fullmatch(source)
        ):
            raise RuntimeError(f"{repository}@{candidate} is not a {expected} image of this repository")
        return source

    source = built(digest, "amd64")
    if revision is not None and source != revision:
        raise RuntimeError(f"{reference} was built from {source}, not the admitted {revision}")
    index = registry.manifest(repository, f"{prefix}sha-{source}")
    children = {
        item.get("platform", {}).get("architecture"): item["digest"]
        for item in index.get("manifests", [])
    }
    if children.get("amd64") != digest:
        raise RuntimeError(f"{reference} is not in the published manifest of {source}")
    child = children.get(architecture)
    if child is None:
        raise RuntimeError(f"{source} has no {architecture} image in {repository}")
    if built(child, architecture) != source:
        raise RuntimeError(f"{repository}@{child} was not built from {source}")
    return f"{repository}@{child}", source


def env_line(line: str) -> tuple[str, str] | None:
    """The key and value of one line of a compose env file, as Compose reads it: an `export ` prefix, one level of
    quotes and an unquoted value's ` #` comment removed; None for a blank or comment line."""
    key, equals, value = line.strip().removeprefix("export ").partition("=")
    if not equals or key.lstrip().startswith("#"):
        return None
    value = value.strip()
    if value[:1] in ("'", '"'):
        closing = value.find(value[0], 1)
        value = value[1:closing] if closing > 0 else value
    else:
        for space in (" #", "\t#"):
            value = value.split(space, 1)[0]
        value = value.strip()
    return key.strip(), value


def write_env(path: Path, values: dict) -> None:
    """Replace these keys in one step and leave every other line as it is."""
    lines = path.read_text().splitlines() if path.exists() else []
    kept = [line for line in lines if (found := env_line(line)) is None or found[0] not in values]
    write_file(path, "\n".join([*kept, *(f"{key}={value}" for key, value in values.items())]) + "\n")


def write_file(path: Path, text: str) -> None:
    """Replace `path` with `text` in one step, keeping its mode (0600 for a new file)."""
    temporary = path.with_name(path.name + ".pending")
    with temporary.open("w") as out:
        out.write(text)
        os.fchmod(out.fileno(), path.stat().st_mode & 0o777 if path.exists() else 0o600)
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)
    sync_directory(path.parent)


def resolve(source: GitSource, registry: Registry, architecture: str, revision: str | None,
            branch: str = CHANNELS["deploy"]) -> tuple[str, dict]:
    record = admitted(records(source, branch), revision)
    sha = record["revision"]
    main = source.git("rev-parse", "refs/heads/main")
    values = {}
    for field, key, pattern in FIELDS:
        # A runtime carries forward from an earlier build; the IDE and service are built from the record's revision.
        reference, built = native(registry, record[field], pattern, architecture,
                                  None if field == "runtime" else sha, PREFIXES.get(field, ""))
        if not source.ancestor(built, main):
            raise RuntimeError(f"{reference} was built from {built}, which is not on main")
        # The record pairs the runtime with the service; CI checked their build inputs (ceremony audit A3).
        values[key] = reference
    values[REPLAY] = replay_of(source, record)
    return sha, values


def replay_of(source: GitSource, record: dict) -> str:
    """The replay runtime `record` pairs with (runtime/pairing.py), or empty for none: its own `replay`, or for a
    deploy-ready record, which keeps the four fields earlier hosts read, the one main-ready recorded for the same
    revision. A digest reference of the platform index: research records the index digest, so this CPU's image
    needs no choosing."""
    value = record.get("replay")
    if "replay" not in record:
        staged: dict = next((item for item in records(source, CHANNELS["main"])
                       if item.get("revision") == record["revision"]), {})
        value = staged.get("replay") if staged.get("image") else None
    if value is None:
        return ""
    if not isinstance(value, str) or not RUNTIME_REF.fullmatch(value):
        raise RuntimeError(f"not an admitted replay runtime reference: {value!r}")
    return value


def channel_source(state: Path, channel: str) -> tuple[GitSource, str]:
    """A fresh partial clone in `state` holding main, deploy-ready and main-ready, which also names a deploy-ready
    version's replay pair (replay_of)."""
    source = GitSource(state)
    source.refresh()
    branch = CHANNELS[channel]
    # refresh fetches only the host's refs, main and deploy-ready
    source.git("fetch", "--filter=blob:none", "origin", f"refs/heads/{CHANNELS['main']}:refs/heads/{CHANNELS['main']}")
    return source, branch


def architecture_of(name: str | None) -> str:
    """The Docker engine's CPU: `name`, or this machine's."""
    architecture = name or ARCHITECTURES.get(platform.machine().lower())
    if architecture is None:
        raise RuntimeError(f"no images for {platform.machine()}")
    return architecture


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, type=Path, help="the compose env file these image keys are replaced in")
    parser.add_argument("--revision", help="an admitted revision, such as the one the host routes (default: the newest)")
    parser.add_argument("--channel", choices=tuple(CHANNELS), default="deploy",
                        help="deploy: the admitted versions (default); main: every checked main build, for staging")
    parser.add_argument("--arch", choices=("arm64", "amd64"), help="the Docker engine's CPU (default: this machine's)")
    args = parser.parse_args()
    architecture = architecture_of(args.arch)
    with tempfile.TemporaryDirectory() as state:
        source, branch = channel_source(Path(state), args.channel)
        sha, values = resolve(source, Registry(), architecture, args.revision, branch)
    write_env(args.env, values)
    print(json.dumps({"revision": sha, "channel": branch, "architecture": architecture, **values}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"No image changed: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1) from error
