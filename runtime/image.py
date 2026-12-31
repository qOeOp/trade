"""Runtime image identity read from the image (`runtime.resolve`,
`runtime.inspect_runtime`, `runtime.require_ci_build`, `runtime.require_main_build`).

An identity is read from the image itself (its manifest digest, platform and labels), never written
by a caller. A tag reference is pulled every time, so `main` means the latest main build; a digest
reference is pulled only when it is not local. The probe runs inside the pinned image and reports
the code and effective configuration a replay would use.
"""

from __future__ import annotations

import ast
from collections.abc import Sequence
import contextlib
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import subprocess
import tempfile
import time

from engine.config import ROOT as CHECKOUT, config_sha256, dependency_lock_sha256
from shared.refusals import refuse
from runtime import container
from runtime.identity import LAYOUT, REVISION, validate_identity


SHA256 = re.compile(r"[0-9a-f]{64}\Z")
# CI pushes both images here (.github/workflows/runtime-image.yml). `main` is the current replay image, rebuilt only
# when a replay input changes; `exec-main` is the current execution image, for Paper and Live.
REPOSITORY = "ghcr.io/qoeop/trade-runtime"
CURRENT = REPOSITORY + ":main"
EXECUTION = REPOSITORY + ":exec-main"
REVISION_LABEL = "org.opencontainers.image.revision"
# What tells the two images apart (engine/runtime/Dockerfile and replay.Dockerfile): Paper and Live need the execution
# image, the replay image holds the replay closure alone.
TITLE_LABEL = "org.opencontainers.image.title"
EXECUTION_TITLE = "Trade native execution runtime"
CONTRACT_LABEL = "trade.runtime.contract"
PROBE_FIELDS = ("runtime_contract", "engine_version", "python_version", "dependency_lock_sha256",
                "source_files_sha256", "effective_config", "effective_config_sha256",
                "audit_source_sha256")


CONFIG_PATH = "engine/config.py"  # declares RUNTIME_SOURCE_PATHS, so it is among the sources it lists


def _source_layout(paths) -> bool:
    """A layout an image or revision may declare: distinct normalized relative paths, among them the configuration
    that declares them. An image is checked against its own declaration (owner decision on #4620, remedy B), never
    the checkout's, so a closure change within a contract leaves the images built before it replayable."""
    return (isinstance(paths, (list, tuple))
            and all(isinstance(path, str) and path and posixpath.normpath(path) == path
                    and not path.startswith("/") and path != ".." and not path.startswith("../") for path in paths)
            and len(set(paths)) == len(paths) and CONFIG_PATH in paths)


# Seconds a docker client call may take before the runtime counts as unavailable; uncalibrated example values.
INSPECT_TIMEOUT = 60
PULL_TIMEOUT = 300
PROBE_TIMEOUT = 300
PLAN_TIMEOUT = 3600  # reads every kline of the export, for each history its sources declare
GIT_TIMEOUT = 120  # one git call, the fetch of origin/main included
HUNG_PULL = ("a credential helper that never answers (credsStore or credHelpers in the Docker config) blocks a "
             "pull; the public runtime image pulls anonymously")


def _unavailable(what: str, timeout: float, reference: str, why: str = ""):
    return refuse("RUNTIME_UNAVAILABLE", f"{what} did not finish within {timeout:g} s" + (f": {why}" if why else ""),
                  missing=(reference,))


def _docker(*argv: str, timeout: float, reference: str) -> subprocess.CompletedProcess:
    """One docker client call; past `timeout` seconds it is killed and the runtime is unavailable."""
    try:
        return subprocess.run(["docker", *argv], capture_output=True, text=True, check=False, timeout=timeout,
                              env=container.docker_env())
    except subprocess.TimeoutExpired as exc:
        verb = " ".join(value for value in argv if not value.startswith("-") and value != reference)
        raise _unavailable(f"docker {verb} {reference}", timeout, reference,
                           HUNG_PULL if argv[0] == "pull" else "") from exc
    except OSError as exc:
        raise refuse("RUNTIME_UNAVAILABLE", f"the docker client could not run ({exc}): every replay runs in a "
                                            "container, so Docker must be installed and running",
                     missing=("docker",)) from exc


def _image(reference: str) -> dict:
    result = _docker("image", "inspect", reference, timeout=INSPECT_TIMEOUT, reference=reference)
    if result.returncode:
        raise refuse("RUNTIME_UNAVAILABLE", f"runtime image {reference} cannot be inspected: {result.stderr.strip()}",
                     missing=(reference,))
    try:
        images = json.loads(result.stdout)
        if len(images) != 1 or not isinstance(images[0], dict):
            raise ValueError("expected exactly one image")
        return images[0]
    except (ValueError, TypeError) as exc:
        raise refuse("RUNTIME_UNAVAILABLE", f"the inspection of {reference} is not one image") from exc


def repository(reference: str) -> str:
    """The image name of a reference, without its tag or digest."""
    name = reference.split("@", 1)[0]
    slash = name.rfind("/")
    return name[:slash + 1] + name[slash + 1:].split(":", 1)[0]


def _labels(image: dict) -> dict:
    return (image.get("Config") or {}).get("Labels") or {}


def _pull(reference: str) -> None:
    pulled = _docker("pull", "--quiet", reference, timeout=PULL_TIMEOUT, reference=reference)
    if pulled.returncode:
        raise refuse("RUNTIME_UNAVAILABLE", f"cannot pull runtime image {reference}: {pulled.stderr.strip()}",
                     missing=(reference,))


def resolve(reference: str | None = None, *, execution: bool = False) -> dict:
    """Pin a tag or digest reference (default: the main tag) to its single manifest digest and read
    the identity from the image; with `execution` (Paper, Live), an image that is not the execution image is refused
    RUNTIME_NOT_EXECUTION."""
    reference = reference or CURRENT
    if not isinstance(reference, str) or not reference.strip():
        raise refuse("RUNTIME_UNAVAILABLE", "the runtime reference is empty", missing=("runtime",))
    if "@" not in reference or _docker("image", "inspect", reference, timeout=INSPECT_TIMEOUT,
                                       reference=reference).returncode:
        _pull(reference)
    image = _image(reference)
    name = repository(reference)
    digests = sorted({value for value in image.get("RepoDigests") or [] if value.split("@", 1)[0] == name})
    if "@" in reference:  # the digest asked for, which one image may carry beside others (a manifest list's and its own)
        asked = f"{name}@{reference.rsplit('@', 1)[1]}"
        if asked not in digests:
            raise refuse("RUNTIME_MISMATCH", f"the local image of {reference} does not carry that manifest digest",
                         missing=(reference,))
        digests = [asked]
    elif len(digests) != 1:
        raise refuse("RUNTIME_DIGEST_AMBIGUOUS", f"runtime image {reference} has no single manifest digest in {name}",
                     missing=(reference,))
    if "@" not in reference:
        _pull(digests[0])  # a tag alone names it: the next pull that moves the tag leaves the digest unreachable
    labels = _labels(image)
    if not labels.get(CONTRACT_LABEL):
        raise refuse("RUNTIME_IDENTITY_INVALID", f"runtime image {reference} carries no {CONTRACT_LABEL} label",
                     missing=(CONTRACT_LABEL,))
    if execution and labels.get(TITLE_LABEL) != EXECUTION_TITLE:
        raise refuse("RUNTIME_NOT_EXECUTION", f"runtime image {reference} is no execution image (its {TITLE_LABEL} "
                                              f"is {labels.get(TITLE_LABEL)!r}): it holds no Paper or Live code",
                     expected=EXECUTION_TITLE)
    revision = labels.get(REVISION_LABEL)
    return validate_identity({
        "image_ref": digests[0], "image_digest": digests[0].split("@", 1)[1],
        "platform": f"{image.get('Os')}/{image.get('Architecture')}", "runtime_contract": labels[CONTRACT_LABEL],
        "build_revision": revision if isinstance(revision, str) and REVISION.fullmatch(revision) else None})


def same(one: dict, other: dict) -> bool:
    """Whether two identities resolve() read here are one image under two digests: a platform index and the image it
    holds for this CPU carry the same layers and configuration."""
    first, second = (_image(identity["image_ref"]) for identity in (one, other))
    return bool(first.get("RootFS")) and all(first.get(part) == second.get(part)
                                             for part in ("RootFS", "Config", "Created", "Os", "Architecture"))


def _probe_invalid(why: str):
    return refuse("RUNTIME_PROBE_INVALID", f"the runtime identity probe {why}")


def inspect_runtime(identity: dict, runner_args: list[str],
                    mounts: Sequence[tuple[Path | container.Volume, str, bool]] = (), memory: int | None = None,
                    held: container.Held | None = None) -> dict:
    """Run the identity probe inside the image of an identity runtime.resolve just read from it, which this does not
    check again (ceremony audit A5).

    `mounts` are the read-only inputs the probe reads (the exported market, which it reads so an image that
    cannot read the export refuses before a trial, and the universe membership file, whose bytes enter the
    effective configuration); a writable mount is refused. `memory` is the probe's limit in bytes when it reads an
    export (container.probe_memory); without one, a probe's own small limit. `held` is the room it runs in."""
    if any(not readonly for _, _, readonly in mounts):
        raise _probe_invalid("may not have a writable mount")
    actual = _image(identity["image_ref"])
    name = f"runtime-probe-{os.getpid()}-{time.time_ns()}"
    first, _, rest = _printed(container.command(identity, list(mounts), LAYOUT["runner_module"], ["--describe", *runner_args],
                                                name=name, memory=memory, held=held), name, identity["image_ref"]).partition("\n")
    declared, value = _json(first), _json(rest)
    if not isinstance(value, dict) or not set(PROBE_FIELDS) <= set(value):
        raise _probe_invalid("omitted execution identities")
    hashes = value["source_files_sha256"]
    if not isinstance(hashes, dict) or not hashes:
        raise _probe_invalid("returned no source hashes")
    for path, digest in hashes.items():
        if not isinstance(digest, str) or not SHA256.fullmatch(digest):
            raise _probe_invalid(f"returned an invalid source digest for {path}")
    for field in ("dependency_lock_sha256", "audit_source_sha256", "effective_config_sha256"):
        if not isinstance(value[field], str) or not SHA256.fullmatch(value[field]):
            raise _probe_invalid(f"returned an invalid {field}")
    if not isinstance(value["effective_config"], dict):
        raise _probe_invalid("returned an effective configuration that is no object")
    if value["runtime_contract"] != identity["runtime_contract"]:
        raise refuse("RUNTIME_MISMATCH", "the image's runtime contract disagrees with its identity",
                     expected=identity["runtime_contract"])
    if not _source_layout(declared):
        raise _probe_invalid("read no valid RUNTIME_SOURCE_PATHS declaration from the image")
    if set(hashes) != set(declared):
        raise refuse("RUNTIME_MISMATCH", "the probe's source paths are not the layout the image declares")
    if config_sha256(value["effective_config"]) != value["effective_config_sha256"]:
        raise refuse("RUNTIME_MISMATCH", "the probe's effective configuration does not hash to its recorded hash")
    return {**value, "image_config_digest": actual.get("Id"), "platform": identity["platform"]}


def declared_warmup(identity: dict, source: bytes, entry_class: str, held: Path | None = None) -> dict[str, int]:
    """The WARMUP of `declared`."""
    return declared(identity, source, entry_class, held)[0]


def declared(identity: dict, source: bytes, entry_class: str, held: Path | None = None) -> tuple[dict[str, int], str]:
    """The WARMUP `source` declares ({period: bars, "FUNDING": settlements}) and its METRICS (engine.config.METRICS_RHYTHMS), read by the image `identity` names with
    its own loader, as a replay on it reads it (container.DECLARED_WARMUP): a period declared with no history included,
    which a run's warm-up record does not hold. `held`: a directory whose strategy.py is `source`, for a caller whose
    temporary directory the Docker host does not see (the Live control's)."""
    identity = validate_identity(identity)
    name = f"runtime-warmup-{os.getpid()}-{time.time_ns()}"
    with contextlib.nullcontext(held) if held else tempfile.TemporaryDirectory(prefix="trade-warmup-") as directory:
        if held is None:
            (Path(directory) / "strategy.py").write_bytes(source)
        value = _in_image(container.declared_warmup_command(identity, Path(directory), entry_class,
                                                            hashlib.sha256(source).hexdigest(), name=name),
                          name, identity["image_ref"])
    if isinstance(value, dict) and isinstance(value.get("REFUSED"), str):
        raise refuse("SOURCE_REFUSED", f"the image's loader refuses the source: {value['REFUSED'][:2000]}")
    metrics = value.pop("METRICS", "5-MINUTE") if isinstance(value, dict) else None
    if not isinstance(metrics, str) or not all(isinstance(key, str) and type(count) is int and count >= 0
                                              for key, count in value.items()):
        raise _probe_invalid("returned no WARMUP")
    return value, metrics


def planned(identity: dict, runner_args: list[str], sources: Sequence[tuple[bytes, str]],
            mounts: Sequence[tuple[Path | container.Volume, str, bool]], held: container.Held | None = None
            ) -> list[tuple[str, str] | None]:
    """What the image's own runner says to a replay of each of `sources` (source, entry class) over the export `mounts`
    give: None, or the (code, text) its plan refuses it with (container.PLANNED)."""
    name = f"runtime-plan-{os.getpid()}-{time.time_ns()}"
    with tempfile.TemporaryDirectory(prefix="trade-plan-") as directory:
        named = [(hashlib.sha256(source).hexdigest(), entry_class) for source, entry_class in sources]
        for (digest, _), (source, _) in zip(named, sources, strict=True):
            (Path(directory) / f"{digest}.py").write_bytes(source)
        value = _json(_printed(container.planned_command(identity, mounts, Path(directory), named, runner_args, name=name,
                                                         held=held), name, identity["image_ref"], PLAN_TIMEOUT))
    if not isinstance(value, list) or len(value) != len(sources) or not all(
            answer is None or isinstance(answer, list) and len(answer) == 2 and all(isinstance(text, str) for text in answer)
            for answer in value):
        raise _probe_invalid("returned no plans")
    return [None if answer is None else (answer[0], answer[1]) for answer in value]


def _in_image(command: list[str], name: str, reference: str):
    """The JSON one isolated probe container prints (`_printed`)."""
    return _json(_printed(command, name, reference))


def _json(text: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise _probe_invalid("did not return JSON") from exc


def _printed(command: list[str], name: str, reference: str, timeout: float = PROBE_TIMEOUT) -> str:
    """What one isolated probe container prints; past `timeout` seconds it is killed and the runtime counts as
    unavailable."""
    try:
        observed = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout,
                                  env=container.docker_env())
    except (subprocess.TimeoutExpired, KeyboardInterrupt, SystemExit) as exc:
        # killing the docker client alone (a timeout, an interrupt) leaves the container running
        with contextlib.suppress(subprocess.TimeoutExpired):
            subprocess.run(["docker", "kill", name], capture_output=True, check=False, timeout=INSPECT_TIMEOUT,
                           env=container.docker_env())
        if isinstance(exc, subprocess.TimeoutExpired):
            raise _unavailable("the runtime identity probe", timeout, reference) from exc
        raise
    if observed.returncode == container.CLIENT_FAILED:  # says nothing of the image: rerun
        raise refuse("RUNTIME_UNAVAILABLE", "Docker failed the runtime identity probe, or its connection was lost: "
                                            f"{observed.stderr.strip()[-2000:]}", missing=(reference,))
    if observed.returncode:
        # 137 with nothing printed: killed, as the kernel does at the memory limit (the container is gone: --rm)
        raise _probe_invalid(f"failed (exit code {observed.returncode}): {observed.stderr.strip()[-2000:]}")
    return observed.stdout


def _git(*argv: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """One git call, in the product checkout by default; past GIT_TIMEOUT seconds it is killed and the
    runtime's revision cannot be checked (RUNTIME_UNAVAILABLE)."""
    try:
        return subprocess.run(["git", *argv], cwd=cwd or CHECKOUT, capture_output=True, check=False,
                              timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise _unavailable(f"git {' '.join(argv)}", GIT_TIMEOUT, "origin/main") from exc


def _history(scratch: Path) -> tuple[Path, str]:
    """Where origin's history and file bytes are read, and main's name there: the product checkout, or for a
    shallow one (a CI image ships only the commit it was built from) a blobless clone of origin's main in
    `scratch`, which fetches a file's bytes when they are read."""
    if _git("rev-parse", "--is-shallow-repository").stdout.strip() != b"true":
        return CHECKOUT, "origin/main"
    url = _git("remote", "get-url", "origin").stdout.decode().strip()
    clone = scratch / "main.git"
    cloned = _git("clone", "--quiet", "--bare", "--filter=blob:none", "--single-branch", "--branch", "main", url,
                  str(clone)) if url else None
    if cloned is None or cloned.returncode:
        why = cloned.stderr.decode(errors="replace").strip()[-500:] if cloned else "the checkout names no origin"
        raise refuse("RUNTIME_UNAVAILABLE", f"origin's main history could not be read: {why}", missing=("origin/main",))
    return clone, "main"


def _holds(where: Path, *check: str) -> bool:
    """Whether git `check` passes in this history, after fetching main from origin when it does not yet."""
    if _git(*check, cwd=where).returncode == 0:
        return True
    _git("fetch", "--quiet", "origin", "main", cwd=where)
    return _git(*check, cwd=where).returncode == 0


def _declared_source_paths(source: bytes, code: str = "RUNTIME_NOT_MAIN") -> tuple:
    """Read one literal declaration from trusted Git bytes, without executing them."""
    name = "RUNTIME_SOURCE_PATHS"
    try:
        tree = ast.parse(source)
        declarations = [node for node in tree.body if isinstance(node, ast.Assign)
                        and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id == name]
        writes = [node for node in ast.walk(tree) if isinstance(node, ast.Name)
                  and node.id == name and isinstance(node.ctx, (ast.Store, ast.Del))]
        if len(declarations) != 1 or len(writes) != 1:
            raise ValueError("expected one top-level assignment")
        value = declarations[0].value
        if (not isinstance(value, ast.Tuple)
                or any(not isinstance(node, ast.Constant) or not isinstance(node.value, str) for node in value.elts)):
            raise ValueError("expected a literal tuple of paths")
        paths = ast.literal_eval(value)
        if not _source_layout(paths):
            raise ValueError("duplicate or invalid source paths, or no configuration among them")
        for node in ast.walk(tree):
            if (isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.value, ast.Name)
                    and node.value.id == name and (isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Load))):
                raise ValueError("source paths may not be mutated")
        return paths
    except (SyntaxError, ValueError, TypeError, UnicodeError) as exc:
        raise refuse(code, "the revision has no unique valid literal RUNTIME_SOURCE_PATHS declaration") from exc


def require_ci_build(identity: dict, inspection: dict) -> str:
    """Research (explore, precheck): a CI image of this repository from any branch, that is a digest-pinned image of
    the product registry, which only this repository's CI pushes to, with a build revision label; returns the build
    revision. Neither the revision's history nor the image's code against that revision's files is checked, so
    `inspection` is not read: the registry is the trust (ceremony audit A1)."""
    return _require_build(identity, inspection, "RUNTIME_NOT_CI_BUILT", on_main=False)


def require_main_build(identity: dict, inspection: dict, *, execution: bool = False) -> str:
    """Reproduction and Live: require_ci_build's check, of a commit on origin's main; returns the build revision.
    With `execution` (Live) the image's runner, auditor, fingerprint, lock and every engine/*.py file are also those
    of its revision, the same bytes."""
    return _require_build(identity, inspection, "RUNTIME_NOT_MAIN", on_main=True, execution=execution)


def _expected(inspection: dict, required, code: str) -> dict:
    """The source, audit and lock digests the inspection reports, which must cover exactly the `required` source
    paths."""
    try:
        hashes = inspection["source_files_sha256"]
        if not isinstance(hashes, dict) or set(hashes) != set(required):
            raise ValueError("source layout differs from the trusted revision")
        expected = dict(hashes)
        expected[LAYOUT["audit_path"]] = inspection["audit_source_sha256"]
        expected[LAYOUT["lock_path"]] = inspection["dependency_lock_sha256"]
        if any(not isinstance(digest, str) or not SHA256.fullmatch(digest) for digest in expected.values()):
            raise ValueError("invalid source, audit or lock digest")
    except (KeyError, TypeError, ValueError) as exc:
        raise refuse(code, "the inspection does not completely identify the trusted revision's source "
                           "layout") from exc
    return expected


def _execution_sources(identity: dict) -> dict:
    name = f"runtime-sources-{os.getpid()}-{time.time_ns()}"
    found = _in_image(container.execution_sources_command(identity, name=name), name, identity["image_ref"])
    if (not isinstance(found, dict) or not found
            or any(not isinstance(digest, str) or not SHA256.fullmatch(digest) for digest in found.values())):
        raise _probe_invalid("returned no valid engine source hashes")
    return found


def _require_build(identity: dict, inspection: dict, code: str, on_main: bool, execution: bool = False) -> str:
    identity = validate_identity(identity)
    if repository(identity["image_ref"]) != REPOSITORY:
        raise refuse(code, f"{identity['image_ref']} is not in {REPOSITORY}, where this repository's CI pushes "
                           "its images")
    revision = identity.get("build_revision")  # runtime.resolve read it from the image's label
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise refuse(code, f"runtime image {identity['image_ref']} has no build source revision label",
                     missing=(REVISION_LABEL,))
    if not on_main:
        return revision
    with tempfile.TemporaryDirectory(prefix="main-history-") as scratch:
        where, main = _history(Path(scratch))
        if not _holds(where, "merge-base", "--is-ancestor", revision, main):
            raise refuse(code, f"runtime image revision {revision} is not on origin/main; merge first, then replay "
                               "with the main image")
        if not execution:
            return revision
        config = _git("show", f"{revision}:{CONFIG_PATH}", cwd=where)
        if config.returncode:
            raise refuse(code, f"runtime revision {revision} has no {CONFIG_PATH}")
        expected = _expected(inspection, _declared_source_paths(config.stdout, code), code)
        listed = _git("ls-tree", "--name-only", f"{revision}:engine", cwd=where)
        files = {f"engine/{entry}" for entry in listed.stdout.decode().split("\n") if entry.endswith(".py")}
        found = _execution_sources(identity)
        if listed.returncode or set(found) != files:
            raise refuse(code, f"runtime image {identity['image_ref']} does not hold its revision {revision}'s "
                               "engine/*.py files (a replay image holds the replay closure alone)",
                         missing=tuple(sorted(files - set(found))))
        checks = [*expected.items(), *found.items()]
        for path, digest in checks:
            blob = _git("show", f"{revision}:{path}", cwd=where)
            try:
                observed = None if blob.returncode else (
                    dependency_lock_sha256(blob.stdout) if path == LAYOUT["lock_path"]
                    else hashlib.sha256(blob.stdout).hexdigest())
            except ValueError:  # a lock that is no TOML
                observed = None
            if observed != digest:
                raise refuse(code, f"runtime image code differs from {path} at its revision {revision}")
    return revision
