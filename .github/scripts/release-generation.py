"""Refuse a version number that does not fit its data generation (docs/plans/data-generation-in-release-20261123.zh.md).

Usage: python .github/scripts/release-generation.py X.Y.Z [REF]

A version's line (until 1.0 its minor version, from 1.0 its major one; deploy/generation.py) names its ledger: a new line
starts a new data generation on every deployment, even with the same schema
(docs/plans/version-line-branches-20261123.zh.md). So a version whose ledger schema generations (`SCHEMA_VERSION` and
`PAPER_SCHEMA_VERSION` in ledger/db.py at REF, default HEAD) or market universe rule (`RULE` in market/universe.py,
which the market directory records: a deployment's cutover builds its market anew) differ from the previous version's,
the newest release tag of its own or an earlier line, must raise the line: until 1.0 the minor version (0.5.1 -> 0.6.0, never 0.5.2), from 1.0 the major version. Any
other version may raise any part. A version not above that previous one is refused (above a released one of a later line
it need not be: an earlier line's fixes come from its branch `release/0.N`).

A version of the line it follows also keeps every open Paper run going on its old runtime image beside the new
controller (deploy/paper_release.py; deploy/update.py kept_running, the owner 2026-12-12, #5290), so a version
whose changes hold a breaking Paper entry (a `- Breaking` changelog entry that names Paper anywhere, on any of its
lines, in any case: the version's section of CHANGELOG.md and changelog.d/ at REF) must raise the line as well: an
old runner's journal is not read by the new controller (#5332).
"""

import ast
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # this checkout's deploy, whatever the cwd
from deploy import generation  # noqa: E402 - the release host's versions and lines
from deploy.release_host import VERSION  # noqa: E402

SOURCES = {"ledger/db.py": {"SCHEMA_VERSION": int, "PAPER_SCHEMA_VERSION": int}, "market/universe.py": {"RULE": str}}
NAMES = tuple(name for names in SOURCES.values() for name in names)
BREAKING_PAPER = re.compile(r"- Breaking\b.*\bpaper", re.I | re.S)
ENTRY = re.compile(r"^- .*(?:\n[ \t]+\S.*)*", re.M)  # a list entry: "- " and its indented continuation lines


def generations(text: str, source: str = "ledger/db.py") -> dict[str, int | str]:
    """The generation constants `source` (a key of SOURCES) assigns, read from its text without importing it."""
    wanted, found = SOURCES[source], {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in wanted and isinstance(node.value, ast.Constant) and type(node.value.value) is wanted[name]:
                found[name] = node.value.value
    if set(found) != set(wanted):
        raise SystemExit(f"{source} does not assign {' and '.join(wanted)} as "
                         + " and ".join(sorted({kind.__name__ for kind in wanted.values()})))
    return found


def refusal(version: str, previous: str, before: dict[str, int | str], after: dict[str, int | str]) -> str | None:
    """Why `version` may not follow `previous` with these generations, or None."""
    line = next_line(version, previous)
    if before == after or line is None:
        return None
    changed = ", ".join(f"{name} {before[name]} -> {after[name]}" for name in NAMES if before[name] != after[name])
    part = "minor" if generation.parse(previous)[0] == 0 else "major"
    return (f"{version} changes the data generation since v{previous} ({changed}), which starts a new data "
            f"generation on every deployment; {'until' if part == 'minor' else 'from'} 1.0 that needs a new {part} "
            f"version: release {line}")


def next_line(version: str, previous: str) -> str | None:
    """The version that starts the next line when `version` stays on `previous`'s, else None."""
    if generation.line(version) != generation.line(previous):
        return None
    major, minor, _ = generation.parse(previous)
    return f"0.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0"


def breaking_paper(version: str, previous: str, entries: str) -> str | None:
    """Why `version` may not follow `previous` with these changelog `entries`, or None."""
    found = [" ".join(entry.split()) for entry in ENTRY.findall(entries) if BREAKING_PAPER.match(entry)]
    line = next_line(version, previous)
    if not found or line is None:
        return None
    return (f"{version} holds a breaking Paper change ({found[0][:120]}), and Paper runs keep running on their old "
            f"runtime through a version of the same line: release {line}")


def entries(version: str, ref: str) -> str:
    """The changelog entries `version` releases at `ref`: its CHANGELOG.md section and the files of changelog.d/."""
    text = git("show", f"{ref}:CHANGELOG.md")
    section = re.search(rf"^## {re.escape(version)} \(.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    files = [name for name in git("ls-tree", "--name-only", ref, "changelog.d/").split() if name.endswith(".md")]
    return "\n".join([section[1] if section else "", *(git("show", f"{ref}:{name}") for name in files)])


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def main(version: str, ref: str = "HEAD") -> None:
    if not VERSION.fullmatch(version):
        raise SystemExit(f"{version} is not X.Y.Z")
    tags = [tag for tag in git("tag", "-l", "v*").split() if VERSION.fullmatch(tag[1:])]
    line = generation.order(generation.line(version))
    tags = [tag for tag in tags if generation.order(generation.line(tag[1:])) <= line]
    if not tags:
        return
    previous = max(tags, key=lambda tag: generation.parse(tag[1:]))[1:]
    if generation.parse(version) <= generation.parse(previous):
        raise SystemExit(f"{version} is not above the newest released version of its line or an earlier one, {previous}")
    before = {key: value for source in SOURCES for key, value in generations(git("show", f"v{previous}:{source}"),
                                                                              source).items()}
    after = {key: value for source in SOURCES for key, value in generations(git("show", f"{ref}:{source}"),
                                                                             source).items()}
    reason = refusal(version, previous, before, after) or breaking_paper(version, previous, entries(version, ref))
    if reason:
        raise SystemExit(reason)
    print(f"{version}: data generation {after} {'unchanged' if before == after else 'starts with this version'}")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("usage: release-generation.py X.Y.Z [REF]")
    main(*sys.argv[1:])
