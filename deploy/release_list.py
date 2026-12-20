"""What the release workflow writes to qOeOp/atelier: the release list, every released version's commit, line and
images by index digest (deploy/release-list.md), and the plugin, rendered from deploy/atelier/ (`plugin`).

The release workflow appends one entry per version (`add`) and pushes `releases.json` to the public plugin repository
`qOeOp/atelier` (.github/workflows/release.yml, job `atelier`). Its reader is to be the entry container, since the
services reach no network: it will upgrade the services by it and check by it that they run the newest release of
their line before research writes (docs/plans/product-distribution-20261208.zh.md §7, §15.2, §15.3); until then the
entry reads qOeOp/trade's GitHub releases (entry/server.py). Standard library only: the release workflow runs it with the runner's system Python.

Usage: python3 deploy/release_list.py add FILE VERSION REVISION IDE SERVICE RUNTIME
       python3 deploy/release_list.py withdraw FILE VERSION
       python3 deploy/release_list.py newest FILE
       python3 deploy/release_list.py plugin DIRECTORY VERSION ENTRY
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):  # run as a file by the release workflow
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deploy.generation import VERSION, line


REVISION = re.compile(r"[0-9a-f]{40}\Z")
# The env keys of a deployment's images (deploy/images.py FIELDS), after the version, commit and line, then the flag.
IMAGES = {"TRADE_IDE_IMAGE": "trade-ide", "TRADE_SERVICE_IMAGE": "trade-service", "TRADE_RUNTIME_IMAGE": "trade-runtime"}
FIELDS = ("version", "revision", "line", *IMAGES, "withdrawn")


def _key(version: str) -> tuple[int, int, int]:
    found = VERSION.fullmatch(version)
    if found is None:
        raise ValueError(f"version {version!r} is not X.Y.Z")
    return int(found[1]), int(found[2]), int(found[3])


def parse(text: str) -> list[dict]:
    """The entries of a release list, oldest version first; ValueError for anything the format does not allow."""
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"not JSON: {exc}") from exc
    if not isinstance(value, dict) or set(value) != {"releases"} or not isinstance(value["releases"], list):
        raise ValueError('not {"releases": [...]}')
    entries = value["releases"]
    for entry in entries:
        if not isinstance(entry, dict) or tuple(entry) != FIELDS:
            raise ValueError(f"an entry is not {{{', '.join(FIELDS)}}} in that order: {str(entry)[:200]}")
        version = entry["version"]
        if not isinstance(version, str) or VERSION.fullmatch(version) is None:
            raise ValueError(f"version {version!r} is not X.Y.Z")
        if not isinstance(entry["revision"], str) or REVISION.fullmatch(entry["revision"]) is None:
            raise ValueError(f"{version}'s revision {entry['revision']!r} is not a 40-hex commit")
        if entry["line"] != line(version):
            raise ValueError(f"{version} is of line {line(version)}, not {entry['line']!r}")
        for key, name in IMAGES.items():
            value = entry[key]
            if not isinstance(value, str) or re.fullmatch(rf"ghcr\.io/qoeop/{name}@sha256:[0-9a-f]{{64}}", value) is None:
                raise ValueError(f"{version}'s {key} {value!r} is not ghcr.io/qoeop/{name}@sha256:<index>")
        if not isinstance(entry["withdrawn"], bool):
            raise ValueError(f"{version}'s withdrawn is not true or false")
    keys = [_key(entry["version"]) for entry in entries]
    if keys != sorted(set(keys)):
        raise ValueError("versions are not listed once each, oldest first")
    return entries


def render(entries: list[dict]) -> str:
    return json.dumps({"releases": entries}, indent=2) + "\n"


def add(text: str | None, version: str, revision: str, ide: str, service: str, runtime: str) -> str:
    """The list `text` (None: none yet) with `version` appended; the same list when it already lists `version` with
    this commit and these images (a rerun). Refuses a version not above every listed one, or listed otherwise."""
    entries = parse(text) if text is not None else []
    entry = {"version": version, "revision": revision, "line": line(version), "TRADE_IDE_IMAGE": ide,
             "TRADE_SERVICE_IMAGE": service, "TRADE_RUNTIME_IMAGE": runtime, "withdrawn": False}
    parse(render([entry]))
    for listed in entries:
        if listed["version"] == version:
            if {**listed, "withdrawn": False} != entry:
                raise ValueError(f"{version} is listed with another commit or other images: {listed}")
            return render(entries)
    if entries and _key(version) < _key(entries[-1]["version"]):
        raise ValueError(f"{version} is below the newest listed version, {entries[-1]['version']}")
    return render([*entries, entry])


def withdraw(text: str | None, version: str) -> str:
    """The list `text` with `version` marked withdrawn (already withdrawn: the same list); refuses one it does not list."""
    entries = parse(text) if text is not None else []
    listed = [entry for entry in entries if entry["version"] == version]
    if not listed:
        raise ValueError(f"{version} is not listed")
    listed[0]["withdrawn"] = True
    return render(entries)


def newest(entries: list[dict]) -> str | None:
    """The newest listed version that is not withdrawn, the one the plugin's entry image comes from; None without one."""
    found = [entry["version"] for entry in entries if not entry["withdrawn"]]
    return found[-1] if found else None


TEMPLATE = Path(__file__).resolve().parent / "atelier"  # the plugin repository's files, with @VERSION@ and @ENTRY@
ENTRY = re.compile(r"ghcr\.io/qoeop/trade-entry@sha256:[0-9a-f]{64}\Z")


def plugin(directory: Path, version: str, entry: str) -> None:
    """Write the plugin of `version`, which starts `entry` (the entry image by index digest), into `directory` (the
    plugin repository's work tree): every file of TEMPLATE, replacing what is there; releases.json is not one."""
    if VERSION.fullmatch(version) is None or ENTRY.fullmatch(entry) is None:
        raise ValueError(f"not a version and the entry image by index digest: {version!r} {entry!r}")
    for source in sorted(path for path in TEMPLATE.rglob("*") if path.is_file()):
        text = source.read_text().replace("@VERSION@", version).replace("@ENTRY@", entry)
        if "@VERSION@" in text or "@ENTRY@" in text:
            raise ValueError(f"{source} still holds a placeholder")
        if source.suffix == ".json":
            json.loads(text)
        target = directory / source.relative_to(TEMPLATE)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "newest":
        try:
            print(newest(parse(Path(argv[1]).read_text())) or "")
        except (OSError, ValueError) as exc:
            print(f"{argv[1]}: {exc}", file=sys.stderr)
            return 1
        return 0
    if len(argv) == 4 and argv[0] == "plugin":
        try:
            plugin(Path(argv[1]), argv[2], argv[3])
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    if not (len(argv) == 7 and argv[0] == "add" or len(argv) == 3 and argv[0] == "withdraw"):
        print("\n".join(line.strip() for line in (__doc__ or "").strip().splitlines()[-4:]), file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        before = path.read_text() if path.exists() else None
        text = add(before, *argv[2:]) if argv[0] == "add" else withdraw(before, argv[2])
    except ValueError as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 1
    path.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
