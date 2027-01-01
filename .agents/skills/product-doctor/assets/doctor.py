"""Run an audit's commands and probes and derive its claims from what they returned, so that the audit does not grade
itself. Evidence is kept in one directory under the temporary root; beside it only each tree's detached worktree is
written, and removed after. Advice only: it edits no issue and gates nothing.

Run from a checkout under the project environment: `uv run --frozen python .agents/skills/product-doctor/assets/doctor.py`.
Trees are detached worktrees of a commit, so a probe never sees uncommitted changes or the checkout the environment
points at, and the product's own git calls find a checkout.

A probe is a Python file whose `probe()` returns (observed, expected): equal means the property holds, unequal shows
the defect, an exception or exit means the probe is broken. Its `control()` returns the same for an input on
which both the state and the observed reading must be the other: one reading for every input proves nothing; whole
readings are compared, only their start is shown. A probe reads a defect where the claim is one: for a removal, that the
copy without the part still passes. A cost probe's `setup(n)` returns the callable to time at size n.

A SUBJECT is OBJECT:SCENARIO. An object is a path of the tree, two joined with `+` for the contract between them, or
`@name` for something outside the tree. A path counts for the object of `scan` that holds it; the files of the root are
`.`, and `scan` percent-encodes what a subject gives a meaning. It divides the whole tree, so an audit does not choose
what it could have examined and no layout hides a file.
"""

from __future__ import annotations

import argparse
import ast
import ctypes
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from typing import Any, cast
from urllib.parse import unquote, urlsplit

SKILL = Path(__file__).resolve().parents[1]
LENSES = SKILL / "references/lenses.md"
ITEM = re.compile(r"^- \*\*([a-z]+)\*\* \[([a-z -]+)\]:", re.MULTILINE)
ANY = "any"
ROOT = "."  # no path of a tree has this name
SPLIT, ALONE = 0.1, 0.01  # shares of the tree's lines: above the first an object splits, above the second a part stands alone
THEMES = ("harm", "slim", "architecture", "find", "friction")
NOT_PRODUCT = ("tests/", "docs/", "changelog.d/", ".agents/evals/")
TEST = re.compile(r"(^|/)tests/|[._]test[.-]")  # also a test file beside its code: x.test.mjs, x_test.go
REPEATS = 3
FIXED = 10  # fixes in the window from which a file's next fix restates it
CODE = re.compile(r"\.(py|tsx?|m?js)$")
STRING = r"""("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)"""
# A name a comment mentions is no use of it.
# A JavaScript one opens at a line's start or after a space: `\//` in a regular expression opens none.
COMMENT = {True: re.compile(STRING + r"|#[^\n]*"),
           False: re.compile(STRING + r"|(?<!\S)//[^\n]*|(?<!\S)/\*.*?\*/", re.DOTALL)}
TOKEN = re.compile(STRING + r"""|(\d[\w.]*)|([A-Za-z_$][\w$]*)|(\S)""")
KEYWORDS = set(re.findall(r"\w+", """and as async await break case catch class const continue def elif else except export extends
finally for function if in is lambda let match new not of or raise return switch throw try while with yield"""))
COPY = 60  # tokens two places must share, names and values aside, to count as one mechanism written twice
SHOWN = 400  # characters of a value kept
ISSUES = 20000  # findings read at most; reaching it reads none

# Runs in a child process: argv is (tree, result file, probe file, function, size or "").
CHILD = r'''
import hashlib, json, pathlib, runpy, sys, time
tree, out, probe, name, size = sys.argv[1:]
found = runpy.run_path(probe, run_name="doctor_probe")
if size:
    call, seconds = found["setup"](int(size)), []
    for _ in range(int(name) + 1):
        began = time.perf_counter(); call(); seconds.append(time.perf_counter() - began)
    result = {"seconds": seconds}
elif name not in found:
    result = {"state": "none"}
else:
    observed, expected = found[name]()
    result = {"state": "holds" if observed == expected else "defect", "observed": repr(observed)[:SHOWN],
              "observed_sha256": hashlib.sha256(repr(observed).encode()).hexdigest(), "expected": repr(expected)[:SHOWN]}
root = pathlib.Path(tree).resolve()
names = {path.name for path in root.iterdir() if path.is_dir()}
for module in list(sys.modules.values()):
    file = getattr(module, "__file__", None)
    if file and module.__name__.split(".")[0] in names and not pathlib.Path(file).resolve().is_relative_to(root):
        raise SystemExit(f"{module.__name__} was imported from {file}, not from {root}")
pathlib.Path(out).write_text(json.dumps(result))
'''.replace("SHOWN", str(SHOWN))

# Runs in a child process: argv is (result file, test module...). Every test's own outcome.
TESTS = r'''
import json, pathlib, sys, unittest
seen = {}
class Result(unittest.TestResult):
    def put(self, test, state):
        order = ("ok", "skip", "fail", "error")
        seen[test.id()] = max(seen.get(test.id(), "ok"), state, key=order.index)
    def addSuccess(self, test): self.put(test, "ok")
    def addFailure(self, test, err): self.put(test, "fail")
    def addError(self, test, err): self.put(test, "error")
    def addSkip(self, test, reason): self.put(test, "skip")
    def addSubTest(self, test, subtest, err):
        if err: self.put(test, "fail" if issubclass(err[0], test.failureException) else "error")
    def addExpectedFailure(self, test, err): self.put(test, "ok")
    def addUnexpectedSuccess(self, test): self.put(test, "fail")
unittest.defaultTestLoader.loadTestsFromNames(sys.argv[2:]).run(Result())
pathlib.Path(sys.argv[1]).write_text(json.dumps(seen))
'''

# Runs in Node: argv is (result file, test file...). Every node:test test's own outcome; only an assertion fails one.
NODE_TESTS = r'''
import { run } from "node:test";
import { writeFileSync } from "node:fs";
import { relative } from "node:path";
const [out, ...files] = process.argv.slice(2);
const order = ["ok", "skip", "fail", "error"], seen = {};
for await (const { type, data } of run({ files, execArgv: ["--experimental-vm-modules"] })) {
  const error = data.details?.error, cause = error?.cause ?? error;
  if (!["test:pass", "test:fail"].includes(type) || data.details?.type === "suite" || error?.failureType === "subtestsFailed") continue;
  const state = type === "test:pass" ? (data.skip || data.todo ? "skip" : "ok") : cause?.code === "ERR_ASSERTION" ? "fail" : "error";
  const key = `${relative(process.cwd(), data.file ?? "")}::${data.name}`;
  if (!(key in seen) || order.indexOf(state) > order.indexOf(seen[key])) seen[key] = state;
}
writeFileSync(out, JSON.stringify(seen));
'''

# A run's or probe's Python processes import it first (sitecustomize): each notes, once, every file one of whose
# functions runs. A test runner, and what it starts, notes nothing: a passing test examines nothing new.
REACH = r'''
import os, sys
here, argv = os.path.dirname(os.path.abspath(__file__)), getattr(sys, "orig_argv", [])
if os.environ.get("DOCTOR_TESTS") or argv[1:2] and argv[1].endswith("pytest") or any(
        a == "-m" and b in ("unittest", "pytest") for a, b in zip(argv, argv[1:])):
    os.environ["DOCTOR_TESTS"] = "1"
    os.environ.pop("NODE_V8_COVERAGE", None)  # nor what a test starts in Node
elif os.environ.get("DOCTOR_REACH") and sys.version_info >= (3, 12) and sys.monitoring.get_tool(4) is None:
    # Opened now: a process the run leaves behind keeps writing to it once its directory is gone.
    noted = set()
    notes = os.open(os.path.join(os.environ["DOCTOR_REACH"], str(os.getpid())), os.O_WRONLY | os.O_APPEND | os.O_CREAT)
    mine = os.fstat(notes)[1:3]  # a number the process closed and reused names another file
    def start(code, offset):
        file = code.co_filename  # CO_NEWLOCALS: a function, no module or class body; a file, not <frozen os>
        if code.co_flags & 2 and file not in noted and os.path.isabs(file) and "site-packages" not in file:
            noted.add(file)
            try:  # a process that closed what it inherited, or a full disk, is only not measured
                if os.fstat(notes)[1:3] == mine:
                    os.write(notes, (os.path.realpath(file) + "\n").encode())
            except OSError:
                pass
        return sys.monitoring.DISABLE
    sys.monitoring.use_tool_id(4, "doctor")
    sys.monitoring.register_callback(4, sys.monitoring.events.PY_START, start)
    sys.monitoring.set_events(4, sys.monitoring.events.PY_START)
path, sys.path[:] = sys.path[:], [entry for entry in sys.path if os.path.abspath(entry or ".") != here]
me = sys.modules.pop("sitecustomize", None)  # the one this hides runs as before
try:
    import sitecustomize
except ModuleNotFoundError as error:
    if error.name != "sitecustomize":
        raise
    sys.modules["sitecustomize"] = me
finally:
    sys.path[:] = path
# A run's other checkouts of this repository (an editable install's .pth, the caller's PYTHONPATH) import nothing,
# but the one a command went into.
cwd = os.path.join(os.path.realpath("."), "")
hidden = {os.path.realpath(entry) for entry in os.environ.get("DOCTOR_HIDDEN", "").split(os.pathsep)
          if entry and not cwd.startswith(os.path.join(os.path.realpath(entry), ""))}
sys.path[:] = [entry for entry in sys.path if os.path.realpath(entry or ".") not in hidden]
'''

# A run's or probe's Node processes load it first (NODE_OPTIONS): a test runner, a test, and what either starts note
# nothing, in Node or in Python.
NODE_REACH = r'''
if (process.env.NODE_TEST_CONTEXT || process.execArgv.includes("--test")) {
  delete process.env.NODE_V8_COVERAGE;
  process.env.DOCTOR_TESTS = "1";
}
'''

# Runs in Node: stdin is {path: TypeScript}; prints each without its types, so that a function type is no function.
STRIP = r'''
const { stripTypeScriptTypes } = require("node:module");
const out = {};
for (const [path, text] of Object.entries(JSON.parse(require("node:fs").readFileSync(0, "utf8")))) {
  try { out[path] = stripTypeScriptTypes(text); } catch { out[path] = text; }
}
process.stdout.write(JSON.stringify(out));
'''


def git(*args: str) -> bytes:
    # From the top: ls-tree and archive read their paths, and their whole, from the current directory.
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    done = subprocess.run(["git", *args], capture_output=True, check=False, cwd=top.stdout.strip() or None)
    if done.returncode:
        raise SystemExit(f"git {' '.join(args)}: {done.stderr.decode().strip()}")
    return done.stdout


def commit(rev: str) -> str:
    return git("rev-parse", "--verify", rev + "^{commit}").decode().strip()


def installs(folder: Path, lock: Path) -> bool:
    """`folder` holds packages: each one `lock` needs, at the version it names (any, without a lock)."""
    try:
        held = json.loads((folder / ".package-lock.json").read_text())["packages"]
        named = json.loads(lock.read_text())["packages"] if lock.exists() else {}
    except (OSError, ValueError, KeyError):
        return False
    return bool(held) and all(path in held and held[path].get("version") == entry.get("version")
                              for path, entry in named.items() if path and not entry.get("optional"))


def checkouts() -> list[Path]:
    """This repository's checkouts, this one first."""
    return [Path(git("rev-parse", "--show-toplevel").decode().strip()), *(Path(line[9:]) for line in git(
        "worktree", "list", "--porcelain").decode(errors="replace").splitlines() if line.startswith("worktree "))]


def own(rev: str) -> dict[str, Any]:
    """The doctor that runs: its checkout's commit (none outside one), whether that has changes in the skill, and
    whether the skill's files are those `rev` holds at the same path, so that an audit says which method it ran."""
    def at(*args: str) -> str | None:
        done = subprocess.run(["git", "-C", str(SKILL), *args], capture_output=True, text=True, check=False)
        return done.stdout if not done.returncode else None
    held, where = {}, "/".join(SKILL.parts[-3:])  # .agents/skills/product-doctor
    for entry in git("ls-tree", "-r", "-z", rev, "--", where).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            held[os.fsdecode(path)[len(where) + 1:]] = meta.split()[2].decode()
    # What git ignores there (a cache, .DS_Store) is no part of the skill; outside a checkout every file is.
    listed = at("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".")
    files = sorted(set(listed.split("\0")) - {""} if listed is not None else (
        str(path.relative_to(SKILL)) for path in SKILL.rglob("*") if path.is_file() and "__pycache__" not in path.parts))
    files = [name for name in files if (SKILL / name).is_file()]  # a tracked file deleted here is not held
    hashed = subprocess.run(["git", "hash-object", "--no-filters", "--stdin-paths"], input="\n".join(
        str(SKILL / name) for name in files), capture_output=True, text=True, check=True).stdout.split()
    head = at("rev-parse", "HEAD")
    return {"commit": head.strip() if head else None, "changed": bool((at("status", "--porcelain", "--", ".") or "").strip()),
            "same_as_tree": held == dict(zip(files, hashed, strict=True))}


def node_ran(folder: Path) -> set[str]:
    """The files a function of which ran in a Node process that wrote its V8 coverage to `folder` on exit (one killed
    writes none), but for a process that loaded a test file: a passing test examines nothing new."""
    found: set[str] = set()
    for notes in folder.glob("*.json") if folder.is_dir() else ():
        with suppress(OSError, ValueError, KeyError, TypeError):
            scripts = [(os.path.realpath(unquote(urlsplit(script["url"]).path)), script["functions"])
                       for script in json.loads(notes.read_text())["result"] if script["url"].startswith("file://")]
            # An install's or a build's output is no file of the checkout.
            mine = [(file, functions) for file, functions in scripts if not {"node_modules", ".next"} & set(Path(file).parts)]
            if not any(TEST.search(file) for file, _ in mine):
                # The first is the script's own body: a file only loaded is no path run.
                found |= {file for file, functions in mine if any(one["ranges"][0]["count"] for one in functions[1:])}
    return found


@contextmanager
def reach(path: str) -> Iterator[tuple[dict[str, str], list[str]]]:
    """(the environment under which Python and Node processes note what ran; once it is left, the files of this
    repository's checkouts a function of which ran), `path` kept on the import path."""
    with tempfile.TemporaryDirectory(prefix="doctor-reach-") as name:
        (Path(name) / "sitecustomize.py").write_text(REACH)
        (Path(name) / "reach.cjs").write_text(NODE_REACH)
        ran: list[str] = []
        options = " ".join(filter(None, (os.environ.get("NODE_OPTIONS"), f"--require={Path(name) / 'reach.cjs'}")))
        yield {"PYTHONPATH": os.pathsep.join(filter(None, (name, path))), "DOCTOR_REACH": name, "DOCTOR_TESTS": "",
               "NODE_V8_COVERAGE": str(Path(name) / "node"), "NODE_OPTIONS": options}, ran
        roots = sorted((f"{home.resolve()}/" for home in checkouts()), key=len, reverse=True)  # innermost first
        python = {line for notes in Path(name).iterdir() if notes.name.isdigit() for line in notes.read_text().splitlines()}
        for file in python | node_ran(Path(name) / "node"):
            ran += [file[len(root):] for root in roots if file.startswith(root)][:1]
        ran.sort()


def copy(source: Path, target: Path) -> None:
    """`target` a copy of the folder `source`, its links kept as links: on APFS one clone of the hierarchy (about a second
    for docs-site's install), elsewhere file by file."""
    if sys.platform != "darwin" or ctypes.CDLL(None, use_errno=True).clonefile(bytes(source), bytes(target), 0):
        shutil.copytree(source, target, symlinks=True)


def gone(pid: str) -> bool:
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass  # another user's live process
    return False


@contextmanager
def trees_held() -> Iterator[Path]:
    """This repository's git folder, held while a doctor adds or removes its trees: concurrent doctors share it."""
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
    with open(common / "doctor-tree.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield common


def sweep(common: Path) -> None:
    """Remove what a doctor now gone left: its tree, and its folder under the temporary root. Each is named for its
    doctor's pid; no other worktree or folder is touched."""
    for left, pid in re.findall(r"^worktree (.+/doctor-tree-(\d+)-[^/]+/tree)$", git(
            "worktree", "list", "--porcelain").decode(errors="replace"), re.MULTILINE):
        if gone(pid):
            with suppress(SystemExit):
                git("worktree", "remove", "--force", "--force", left)  # twice: one killed in its add is locked
            # Its folder gone too, no `remove`, `unlock` or `prune` takes such an entry: its own record goes.
            for record in (common / "worktrees").glob("*/gitdir"):
                if record.read_text().strip() == f"{left}/.git" and not Path(left).exists():
                    shutil.rmtree(record.parent)
            if not Path(left, ".git").exists():  # its folder, under whichever temporary root it had
                shutil.rmtree(Path(left).parent, ignore_errors=True)
    for folder in Path(tempfile.gettempdir()).glob("doctor-tree-*"):
        named = re.fullmatch(r"doctor-tree-(\d+)-[^/]+", folder.name)
        if named and gone(named[1]) and not (folder / "tree/.git").exists():  # one with a tree is another checkout's
            shutil.rmtree(folder, ignore_errors=True)


@contextmanager
def tree(rev: str, reverted: Sequence[str] = ()) -> Iterator[Path]:
    """A detached worktree of `rev`, with the paths in `reverted` as its parent holds them."""
    with trees_held() as common:  # what a killed doctor left goes before the next is made
        sweep(common)
    with tempfile.TemporaryDirectory(prefix=f"doctor-tree-{os.getpid()}-") as name:
        root = Path(name).resolve() / "tree"
        try:
            # A stop during the add would leave a worktree without its .git, which no `remove` takes: it waits.
            signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
            try:
                with trees_held():
                    git("worktree", "add", "--quiet", "--detach", str(root), rev)
            finally:
                signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM, signal.SIGINT})
            for path in reverted:
                (root / path).unlink(missing_ok=True)
            before = [path for path in reverted if git("ls-tree", "--name-only", f"{rev}^", "--", path).strip()]
            if before:
                git("-C", str(root), "checkout", f"{rev}^", "--", *before)
            # A tree has no installed packages: each package reads an install of this repository's checkouts (this
            # one first) that holds every package at the version the tree's lock names.
            homes = checkouts()
            for package in {Path(path).parent for path in git("ls-tree", "-r", "--name-only", rev).decode(
                    errors="replace").splitlines() if Path(path).name == "package.json"}:
                found = next((home / package / "node_modules" for home in homes if installs(
                    home / package / "node_modules", root / package / "package-lock.json")), None)
                if found and not (root / package / "node_modules").exists():
                    # Next's Turbopack builds no package whose install leaves its root: that one gets a copy, the
                    # rest a link (a copy of ide/web's costs minutes to delete).
                    if "next" in json.loads((root / package / "package.json").read_text()).get("dependencies", {}):
                        copy(found, root / package / "node_modules")
                    else:
                        (root / package / "node_modules").symlink_to(found)
            yield root
        finally:
            with trees_held(), suppress(SystemExit):  # what is left the next doctor's sweep removes
                git("worktree", "remove", "--force", str(root))


@contextmanager
def _group_process(argv: Sequence[str], **kwargs: Any) -> Iterator[tuple[subprocess.Popen[Any], list[bool]]]:
    """Start `argv` in its own session and SIGKILL its group on exit; defer SIGTERM/SIGINT across Popen()."""
    caught: list[int] = []
    saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
    def restore() -> None:
        signal.pthread_sigmask(signal.SIG_BLOCK, saved)
        try:
            for sig, prev in saved.items():
                signal.signal(sig, prev)
        finally:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, saved)
        if caught:
            hit = signal.Signals(caught[0])
            handler = saved[hit]
            if callable(handler):
                handler(hit, None)
            else:
                sys.exit(128 + hit)
    try:
        for sig, prev in saved.items():
            if prev is not signal.SIG_IGN:
                signal.signal(sig, lambda signum, *_: caught.append(signum))
        started = subprocess.Popen(argv, start_new_session=True, **kwargs)
    except BaseException:
        restore()
        raise
    killed = [False]
    with started:
        try:
            restore()
            yield started, killed
        finally:
            try:
                os.killpg(started.pid, signal.SIGKILL)
                killed[0] = True
            except (ProcessLookupError, PermissionError):  # macOS refuses a group whose processes have all ended
                pass
            started.wait()


def child(root: Path, code: str, args: Sequence[str], timeout: float, node: bool = False,
          extra: dict[str, str] | None = None) -> tuple[Any, str]:
    """(the child's result or None, the end of its output); only `root` is importable as product code. `node` runs
    `code` as a Node module instead of Python; `extra` is added to its environment."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "GIT_"))}
    with tempfile.TemporaryDirectory(prefix="doctor-out-") as name:
        out, script = Path(name) / "result.json", Path(name) / "child.mjs"
        script.write_text(code)
        argv = [*(["node", str(script)] if node else [sys.executable, "-c", code]),
                *(str(out) if arg == "OUT" else arg for arg in args)]
        try:
            with _group_process(
                argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                errors="replace", env={**environment, "PYTHONPATH": str(root), **(extra or {})},
            ) as (started, _):
                try:
                    output = started.communicate(timeout=timeout)[0]
                except subprocess.TimeoutExpired:
                    return None, f"timed out after {timeout:g} s"
        except FileNotFoundError:
            return None, "node is not installed"
        result = json.loads(out.read_text()) if out.exists() else None
        return result, output[-SHOWN:].strip()


def ask(root: Path, probe: Path, name: str, timeout: float) -> dict:
    with reach(str(root)) as (environment, ran):
        result, tail = child(root, CHILD, [str(root), "OUT", str(probe.resolve()), name, ""], timeout, extra=environment)
    return {**(result or {"state": "broken", "why": tail or "it returned nothing"}), "reached": ran}


def verdict(main: dict, control: dict | None) -> str:
    if main["state"] in ("broken", "none") or (control and control["state"] in ("broken", "none")):
        return "broken"
    if control is None:
        return "uncontrolled"
    if main["state"] == control["state"] or main["observed_sha256"] == control["observed_sha256"]:
        return "indiscriminate"  # one reading for both inputs may be a constant, whatever was expected of each
    return "shown" if main["state"] == "defect" else "absent"


def keep(directory: Path, row: dict) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "evidence.jsonl").open("a") as stream:
        stream.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **row}) + "\n")
    print(json.dumps(row, ensure_ascii=False, indent=1))


def rows(directory: Path) -> list[dict]:
    path = directory / "evidence.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def items() -> dict[str, list[str]]:
    """lenses.md's full-audit list: {item: what it must cover}."""
    found = ITEM.findall(LENSES.read_text())
    if not found or len({name for name, _ in found}) != len(found):
        raise SystemExit(f"{LENSES} names no audit items, or one twice")
    return {name: subjects.split() for name, subjects in found}


def groups() -> dict[str, str]:
    """{item: the lenses.md group it is listed under}."""
    group, found = "", {}
    for line in LENSES.read_text().splitlines():
        group = line[3:] if line.startswith("## ") else group
        if listed := ITEM.match(line):
            found[listed[1]] = group
    return found


# record.md's line naming who found a finding and with which item: `Source / lens: SOURCE (ITEM)`, as Markdown dresses
# it, ITEM perhaps followed by `/SCENARIO`; a finding of the user's bot may name no item. One that starts a line goes
# first, since a body may quote another's; else one after a sentence (`Cost paid: none. Source / lens: ...`).
SAID = r"Source / lens\W*`?(doctor|attach|user-bot|user)`?(?:\s*\(`?([a-z]+)[^\s`)]*`?\))?"
SOURCE = (re.compile(r"(?m)^[-*\s]*" + SAID), re.compile(r"(?<=[.;] )" + SAID))


def records() -> tuple[list[tuple[str, dict]], list[tuple[str, str | None, str | None]]] | str:
    """(day, coverage) of each earlier audit's record, oldest first, and (day, source, item) of each finding, none for
    one whose body names them otherwise; or why they could not be read."""
    try:
        done = subprocess.run(["gh", "issue", "list", "--label", "agent-finding", "--state", "all", "--author", "@me",
                               "--limit", str(ISSUES), "--json", "createdAt,body"], capture_output=True, text=True,
                              timeout=300)
        issues = json.loads(done.stdout) if not done.returncode else None
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return f"unread: {error}"
    if issues is None:
        return f"unread: {(done.stderr.strip().splitlines() or ['gh failed'])[-1]}"
    if len(issues) >= ISSUES:  # gh stops at its limit without saying so: the oldest records would be missing
        return f"unread: {len(issues)} issues reach the limit of {ISSUES} read"
    found, named = [], []
    for issue in issues:
        said = SOURCE[0].search(issue.get("body") or "") or SOURCE[1].search(issue.get("body") or "")
        blocks = re.findall(r"```doctor-coverage\n(.*?)\n```", issue.get("body") or "", re.DOTALL)
        named += [(issue["createdAt"][:10], *(said.groups() if said else (None, None)))] if said or not blocks else []  # a record is none
        for block in blocks:
            with suppress(ValueError):
                coverage = json.loads(block)
                if isinstance(coverage, dict):
                    found.append((issue["createdAt"], coverage))
    return [(at[:10], coverage) for at, coverage in sorted(found, key=lambda pair: pair[0])], named


def history(table: dict[str, dict[str, Any]], tops: dict[str, dict[str, Any]], rev: str,
            found: list[tuple[str, dict]]) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Gives each object of `table` what the earlier audits' records say: each lens group's last day (`audits`), the
    scenarios they named not exercised or not examined that none exercised later (`unreached`) and, once audited, its
    Python and JavaScript/TypeScript files of which no function ran in any (`never_ran`). Returns the records' days
    and, per item, how many audits examined it or showed a claim under it, how many claims it showed and the last day
    it did (`lenses`)."""
    named, listed, ran = groups(), items(), set[str]()
    lenses: dict[str, dict[str, Any]] = {}
    open_: dict[str, dict[tuple[str, str], None]] = {name: {} for name in table}
    # A scenario an audit missed is missed by its whole scope, as `report` counts it: one later run of it on any
    # object reaches it.
    wide: dict[tuple[str, str], set[str]] = {}
    for day, coverage in found:
        ran |= set(coverage.get("reached", []))
        for item in {item for item, _ in [*coverage.get("examined", []), *coverage.get("shown", [])] if item in listed}:
            lenses.setdefault(item, {"audits": 0, "shown": 0, "last_shown": None})["audits"] += 1
        for item, _ in coverage.get("shown", []):
            if item in listed:
                tally = lenses.setdefault(item, {"audits": 0, "shown": 0, "last_shown": None})
                tally["shown"], tally["last_shown"] = tally["shown"] + 1, day
        for item, subject in coverage.get("examined", []):  # an item lenses.md no longer lists is history
            for top in (covers(subject, tops) & table.keys()) if item in named else ():
                table[top].setdefault("audits", {})[named[item]] = day
                for key in ((item, split(subject)[1]), (item, ANY)):
                    open_[top].pop(key, None)
            for key in ((item, split(subject)[1]), (item, ANY)):
                wide.pop(key, None)
        for item, subject in coverage.get("unexamined", []):
            for top in (covers(subject, tops) & table.keys()) if item in named else ():
                open_[top][item, split(subject)[1] or ANY] = None
        for wanted in coverage.get("missing", []):
            item, _, scenario = wanted.partition("/")
            # A scenario lenses.md dropped is history; an object missed is no scenario.
            if " " not in wanted and item in named and (scenario or ANY) in [*listed.get(item, []), ANY]:
                wide.setdefault((item, scenario or ANY), set()).update(coverage.get("objects", []))
    for key, where in wide.items():
        for top in where & table.keys():
            open_[top][key] = None
    for top, keys in open_.items():
        table[top].setdefault("audits", {})
        if keys:
            table[top]["unreached"] = [f"{item}/{scenario}" for item, scenario in keys][:10]
    for top, paths in idle(ran, rev, tops, [name for name in table if table[name]["audits"]]).items():
        table[top]["never_ran"] = paths[:10]
    return [day for day, _ in found], dict(sorted(lenses.items()))


def spelled(path: bytes) -> str:
    """A path as a subject writes it: what a subject or a table gives a meaning is percent-encoded."""
    return re.sub(r"[%+:|,@`\s\x00-\x1f\x7f\udc80-\udcff]",
                  lambda found: "".join(f"%{byte:02X}" for byte in os.fsencode(found[0])), os.fsdecode(path))


def blobs(rev: str) -> dict[str, bytes | None]:
    """{path: content} of everything the tree tracks; a submodule has none. Read from the blobs, so that no attribute
    or state of the checkout changes it."""
    entries = [entry.split(b"\t", 1) for entry in git("ls-tree", "-r", "-z", rev).split(b"\0") if entry]
    answer = subprocess.run(["git", "cat-file", "--batch"], input=b"".join(head.split()[2] + b"\n" for head, _ in entries),
                            capture_output=True, check=True).stdout
    found, at = {}, 0
    for _, path in entries:
        end = answer.index(b"\n", at)
        head, at = answer[at:end].split(), end + 1
        size = 0 if head[-1] == b"missing" else int(head[2]) + 1
        found[spelled(path)], at = None if head[1:2] != [b"blob"] else answer[at:at + size - 1], at + size
    return found


def tracked(rev: str) -> dict[str, int]:
    """{path: lines} of everything the tree tracks; what is not text has none."""
    return {path: 0 if text is None or b"\0" in text else text.count(b"\n") for path, text in blobs(rev).items()}


def objects(rev: str) -> dict[str, dict[str, Any]]:
    """{object: {lines, folded}}. Every tracked file belongs to one object, whatever the layout: the top-level
    directories, and instead of one that holds much of the tree its children. What is too small to stand alone stays
    with its parent, which names it, unless together those are much of the tree too."""
    lines = tracked(rev)
    total, found = sum(lines.values()), {}

    def part(name: str, paths: list[str]) -> None:
        size, start = sum(lines[path] for path in paths), 0 if name == ROOT else len(name) + 1
        children: dict[str, list[str]] = {}
        own = False
        for path in paths:
            if "/" in path[start:] and (name == ROOT or size > total * SPLIT):
                children.setdefault(path[:path.index("/", start)], []).append(path)
            else:
                own = True
        share = {child: sum(lines[path] for path in held) for child, held in children.items()}
        small = [child for child in children if share[child] <= (0 if name == ROOT else total * ALONE)]
        if sum(share[child] for child in small) > total * SPLIT:
            small = []
        for child in children.keys() - set(small):
            size -= share[child]
            part(child, children[child])
        if own or small:
            found[name] = {"lines": size, "folded": sorted(small)}

    part(ROOT, list(lines))
    return dict(sorted(found.items()))


def owner(path: str, tops: dict[str, dict[str, Any]]) -> str | None:
    """The object a path belongs to, or the outside name itself; none for what no object holds."""
    if path.startswith("@") or path == ROOT:
        return path
    if path.split("/", 1)[0] in tops.get(ROOT, {}).get("folded", []):
        return ROOT
    return max((top for top in tops if path == top or path.startswith(top + "/")), key=len, default=None)


def split(subject: str) -> tuple[list[str], str]:
    """(the subject's objects, its scenario); no object without both."""
    named, _, scenario = subject.partition(":")
    return [part for part in named.split("+") if scenario.strip()], scenario


def covers(subject: str, tops: dict[str, dict[str, Any]]) -> set[str]:
    """The objects a subject counts for."""
    return {found for part in split(subject)[0] if (found := owner(part.rstrip("/"), tops))}


def known(item: str, subject: str, rev: str) -> None:
    subjects = items().get(item)
    if subjects is None:
        raise SystemExit(f"{item} is not an audit item: {', '.join(items())}")
    parts, scenario = split(subject)
    if not parts or len(parts) > 2 or "|" in subject:
        raise SystemExit(f"{subject} is not OBJECT:SCENARIO, with one object or two joined by +")
    tops, paths = objects(rev), tracked(rev)
    for part in parts:
        if re.fullmatch(r"@[\w.-]+", part) or part == ROOT:
            continue
        name = part.rstrip("/")
        if not any(path == name or path.startswith(name + "/") for path in paths):
            raise SystemExit(f"{part} is no path of the tree; its top-level files are {ROOT}, something outside is @name")
        if owner(name, tops) is None:
            raise SystemExit(f"{part} is of {ROOT} or holds several objects; name one: {', '.join(tops)}")


def numstat(text: bytes) -> Iterator[tuple[int, int, str]]:
    """(added, removed, path) of each line of `git --numstat -z`; what is not text adds and removes none."""
    for line in text.split(b"\0"):
        if line.count(b"\t") >= 2:
            added, removed, raw = line.lstrip(b"\n").split(b"\t", 2)
            yield int(added) if added.isdigit() else 0, int(removed) if removed.isdigit() else 0, spelled(raw)


def scan(args: argparse.Namespace) -> None:
    rev = commit(args.tree)
    tops = objects(rev)
    table: dict[str, dict[str, Any]] = {name: {**row, "commits": 0, "fixes": 0, "added": 0, "removed": 0}
                                        for name, row in tops.items()}
    fixed: dict[str, int] = {}
    recent = set[str]()
    # One change is one commit of the main line; a merge's title is the first line of its body.
    table.setdefault(ROOT, {"lines": 0, "folded": [], "commits": 0, "fixes": 0, "added": 0, "removed": 0})
    log = git("log", "--first-parent", "-m", "--no-renames", f"--since={args.days} days ago", "--numstat", "-z",
              "--format=%x01%s%x02%b%x03", rev)
    for change in log.split(b"\x01")[1:]:
        message, _, body = change.partition(b"\x03")
        title, _, rest = message.decode(errors="replace").partition("\x02")
        is_fix = bool(re.match(r"fix(\(|:|!)", rest.lstrip() if title.startswith("Merge ") else title))
        touched = set()
        for added, removed, path in numstat(body):
            recent.add(path)
            # What no object holds counts for none (changelog.d/ entries a release consumed); top-level files for `.`.
            name = owner(path, tops) or (None if "/" in path else ROOT)
            if name:
                touched.add(name)
                table[name]["added"] += added
                table[name]["removed"] += removed
            if is_fix and not path.endswith(".md") and not TEST.search(path):
                fixed[path] = fixed.get(path, 0) + 1
        for name in touched:
            table[name]["commits"] += 1
            table[name]["fixes"] += is_fix
    most = sorted(((path, count) for path, count in fixed.items() if count >= FIXED), key=lambda pair: (-pair[1], pair[0]))[:10]
    # Each object's product code files of 50 lines or more the window left alone, changed longest ago: what no hot
    # spot brings up. The history is read only until each such file is seen.
    last: dict[str, str] = {}
    code = {path for path, size in tracked(rev).items() if size >= 50 and CODE.search(path) and path not in recent
            and not path.startswith(NOT_PRODUCT) and not TEST.search(path)}
    day = ""
    with subprocess.Popen(["git", "log", "--format=%x01%cs", "--name-only", "--no-renames", rev], text=True,
                          errors="replace", stdout=subprocess.PIPE) as reading:
        for line in reading.stdout or ():
            if len(last) == len(code):
                reading.kill()
                break
            if line.startswith("\x01"):
                day = line[1:].strip()
            elif line.strip() in code:
                last.setdefault(line.strip(), day)
    for path, day in sorted(last.items(), key=lambda pair: (pair[1], pair[0])):
        quiet = table[owner(path, tops) or ROOT].setdefault("quiet", {})
        if len(quiet) < 5:
            quiet[path] = day
    read = records()
    audits: list[str] | str = read if isinstance(read, str) else []
    lenses: dict[str, dict[str, Any]] | None = None
    sources: dict[str, Any] | None = None
    if not isinstance(read, str):
        audits, lenses = history(table, tops, rev, read[0])
        since = (datetime.now(UTC) - timedelta(days=args.days)).date().isoformat()  # gh's days are UTC
        window = [(source, item) for day, source, item in read[1] if day >= since]
        listed = items()  # a name lenses.md does not list is no item
        sources = {**Counter(source or "unread" for source, _ in window), "items": dict(Counter(
            item for source, item in window if item in listed))}
    print(json.dumps({"tree": rev, "doctor": own(rev), "days": args.days, "records": audits, "lenses": lenses,
                      "sources": sources, "objects": table, "fixed_files": dict(most)},
                     indent=1))


def net(args: argparse.Namespace) -> None:
    """A change's lines since it left its base, product code (skill text too) and tests apart; `grows` when it does."""
    base, rev = commit(args.base), commit(args.tree)
    found = {"product": [0, 0], "tests": [0, 0], "other": [0, 0]}
    for added, removed, path in numstat(git("diff", "--numstat", "-z", "--no-renames", f"{base}...{rev}")):
        kind = ("tests" if TEST.search(path) else "other" if path.startswith(NOT_PRODUCT)
                or path.endswith(".md") and not path.startswith(".agents/skills/") else "product")
        found[kind][0] += added
        found[kind][1] += removed
    keep(args.directory, {"kind": "net", "tree": rev, "base": base, "grows": found["product"][0] > found["product"][1],
                          **{kind: {"added": a, "removed": r, "net": a - r} for kind, (a, r) in found.items()}})


def tokens(text: str) -> list[tuple[str, int]]:
    """[(token, line)] with comments and imports dropped; a name stands for any name, a literal for any of its kind."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip().startswith(("#", "//", "*", "/*", "import ", "from ")):
            for match in TOKEN.finditer(line):
                string, digits, name, other = match.groups()
                if other == "#" or line[match.start():match.start() + 2] == "//":
                    break
                found.append(("S" if string else "N" if digits else name if name in KEYWORDS else "I" if name else other,
                              number))
    return found


def digest(kinds: Sequence[str]) -> bytes:
    """The same for the same tokens in every process, unlike `hash`."""
    return hashlib.blake2b(" ".join(kinds).encode(), digest_size=8).digest()


def data(kinds: Sequence[str]) -> bool:
    """A table or declarations, not a mechanism: a quarter of it literals and the keys of `{key: value, ...}` rows."""
    held, keys = ["{"], 0
    for at, kind in enumerate(kinds):
        if kind in ("(", "[", "{"):
            held.append(kind)
        elif kind in (")", "]", "}") and len(held) > 1:
            held.pop()
        keys += (kind == "I" and kinds[at + 1:at + 2] == [":"] and held[-1] == "{"
                 and (at == 0 or kinds[at - 1] in ("{", ",", ";")))
    return sum(kind in "SN" for kind in kinds) + keys >= len(kinds) * 0.25


def definitions(path: str, text: str) -> list[tuple[str, int, int, bool]]:
    """[(name, first line, last line, decorated)]: Python's top-level definitions and the methods of classes deriving
    from nothing (an override is called by its base), and what a JavaScript line starts at its margin, to its braces'
    close."""
    if path.endswith(".py"):
        with suppress(SyntaxError):
            return [(node.name, node.lineno, node.end_lineno or node.lineno, bool(node.decorator_list))
                    for top in ast.parse(text).body
                    for node in [top, *(top.body if isinstance(top, ast.ClassDef) and not top.bases else [])]
                    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)]
        return []
    found, lines = [], text.splitlines()
    for at, line in enumerate(lines):
        named = re.match(r"(?:export )?(?:async )?(?:function\*? |class |const |let )([\w$]+)", line)
        depth, end = 0, at
        for end in range(at, len(lines) if named else at):
            depth += sum(lines[end].count(sign) for sign in "{([") - sum(lines[end].count(sign) for sign in "})]")
            if depth <= 0:
                break
        found += [(named[1], at + 1, end + 1, False)] if named else []
    return found


def mechanisms(files: dict[str, str]) -> dict[str, list[dict]]:
    """Candidates of whole mechanisms to remove or merge, each with the lines that would save at most."""
    code = {path: text for path, text in files.items() if CODE.search(path) and not path.startswith(NOT_PRODUCT)
            and not TEST.search(path)}
    named, tested = Counter[str](), Counter[str]()
    for path, text in files.items():
        if not path.startswith("docs/") and not path.endswith(".md"):
            (tested if TEST.search(path) or path.startswith(NOT_PRODUCT) else named).update(
                re.findall(r"[\w$]+", COMMENT[path.endswith(".py")].sub(lambda found: found[1] or "", text)
                                  if CODE.search(path) else text))
    streams = {path: tokens(text) for path, text in code.items()}
    units, dead, enumerated, branched = [], [], defaultdict(set), []
    for path, text in code.items():
        language = path.endswith(".py")
        for name, first, end, decorated in definitions(path, text):
            if named[name] == 1 and not decorated and not name.startswith("__") and not re.search(r"(^|/)app/(.*/)?(page|layout|route|template|default)\.[jt]sx?$", path):  # Next.js reads these
                dead.append({"where": [f"{path}:{first}-{end}"], "lines": end - first + 1, "name": name,
                             "tests": tested[name]})
            kinds = [kind for kind, line in streams[path] if first <= line <= end]
            if len(kinds) >= COPY and not data(kinds):
                units.append((language, f"{path}:{first}-{end}", end - first + 1,
                              set(sorted({digest(kinds[at:at + 8]) for at in range(len(kinds) - 7)})[:24]),
                              set(re.findall(r"[A-Za-z_$][\w$]*", "\n".join(text.splitlines()[first - 1:end]))) - KEYWORDS))
        values: list[str] = []  # three or more literals, no option, in a row or compared in one Python function: one enumeration
        for match in [*TOKEN.finditer(text), None]:
            if match and match[1]:
                values.append(match[1][1:-1])
            elif not (match and values and (match[4] in tuple(",|([{") or match[3] in ("case", "or"))):
                if len(set(values)) >= 3 and not any(re.fullmatch(r"-[A-Za-z]|--[a-z][\w-]*", value) for value in values):
                    enumerated[language, frozenset(values)].add(f"{path}:{text.count(chr(10), 0, match.start() if match else len(text)) + 1}")
                values = []
        with suppress(SyntaxError):
            for node in ast.walk(ast.parse(text)) if language else []:
                inside, compared, branches = [*ast.iter_child_nodes(node)], set(), 0
                while inside and isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    inner = inside.pop()  # its own body: a nested definition counts for itself
                    if not isinstance(inner, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                        inside += ast.iter_child_nodes(inner)
                        if isinstance(inner, ast.If | ast.ExceptHandler | ast.match_case):
                            branches += 1
                        compared |= {one.value for one in getattr(inner, "comparators", [])
                                     if isinstance(one, ast.Constant) and isinstance(one.value, str)}
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    if len(compared) >= 3:
                        enumerated[True, frozenset(compared)].add(f"{path}:{node.lineno}")
                    if branches >= 12 and node.end_lineno is not None:
                        branched.append({"where": [f"{path}:{node.lineno}-{node.end_lineno} {node.name}"],
                                         "lines": node.end_lineno - node.lineno + 1, "branches": branches})
    # The same run of tokens, names and values aside, at another place: kept by the places it joins.
    opening: dict[bytes, tuple[str, int]] = {}
    copied: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for path, stream in streams.items():
        kinds, at = [kind for kind, _ in stream], 0
        while at + COPY <= len(kinds):
            seen = opening.setdefault(digest(kinds[at:at + COPY]), (path, at))
            other, start, size = streams[seen[0]], seen[1], COPY
            if seen == (path, at) or seen[0] == path and start + COPY > at:
                at += 1
                continue
            while (at + size < len(kinds) and start + size < len(other) and other[start + size][0] == kinds[at + size]
                   and (seen[0] != path or start + size < at)):
                size += 1
            run = kinds[at:at + size]  # nor one short row repeated
            if not data(run) and not any(run[row:] == run[:-row] for row in range(1, 21)):
                copied[f"{seen[0]}:{other[start][1]}-{other[start + size - 1][1]}",
                       f"{path}:{stream[at][1]}-{stream[at + size - 1][1]}"].append(stream[at + size - 1][1] - stream[at][1] + 1)
            at += size
    copies: dict[frozenset[str], dict] = {}
    for places, lines in copied.items():
        joined = copies.setdefault(frozenset(place.rpartition(":")[0] for place in places), {"where": [], "lines": 0})
        joined["where"] += [place for place in places if place not in joined["where"]]
        joined["lines"] += sum(lines)
    # Definitions in different files of one language whose bodies share most shingles, joined into groups.
    group = list(range(len(units)))

    def root(at: int) -> int:
        while group[at] != at:
            group[at] = group[group[at]]
            at = group[at]
        return at
    holders = defaultdict(list)
    for at, unit in enumerate(units):
        for shingle in unit[3]:
            holders[shingle].append(at)
    shared = Counter((a, b) for held in holders.values() if len(held) < 50 for a in held for b in held if a < b)
    for (a, b), count in shared.items():
        # A definition written twice keeps half its names; one only shaped alike does not.
        if (count >= 10 and units[a][0] == units[b][0] and units[a][1].split(":")[0] != units[b][1].split(":")[0]
                and len(units[a][4] & units[b][4]) * 2 >= len(units[a][4] | units[b][4])):
            group[root(a)] = root(b)
    similar = defaultdict(list)
    for at, unit in enumerate(units):
        similar[root(at)].append(unit)
    return {
        "dead": dead,
        "copies": list(copies.values()),
        "similar": [{"where": [unit[1] for unit in held], "lines": sum(sorted(unit[2] for unit in held)[:-1])}
                    for held in similar.values() if len(held) > 1],
        "enumerated": [{"where": sorted(places), "lines": None, "values": sorted(values)}
                       for (_, values), places in enumerated.items() if len(places) > 1],
        "branched": branched}


def slim(args: argparse.Namespace) -> None:
    rev = commit(args.tree)
    found = mechanisms({path: text.decode(errors="replace") for path, text in blobs(rev).items()
                        if text is not None and b"\0" not in text})
    print(json.dumps({"tree": rev, **{signal: sorted(rows, key=lambda row: (-(row.get("branches") or row["lines"] or len(row["where"])),
                                                                            row["where"]))[:args.top]
                                      for signal, rows in found.items()}}, indent=1))


def scope(args: argparse.Namespace) -> None:
    """What a themed audit is judged against; declared before its evidence, so that it cannot shrink to what was done."""
    if rows(args.directory):
        raise SystemExit("the scope comes before any evidence, once")
    rev = commit(args.tree)
    listed, tops = items(), objects(rev)
    for name in args.objects:
        if name not in tops and not re.fullmatch(r"@[\w.-]+", name):
            raise SystemExit(f"{name} is neither @name nor an object of scan: {', '.join(tops)}")
    for wanted in args.items:
        item, _, scenario = wanted.partition("/")
        if item not in listed or "/" in wanted and not scenario:
            raise SystemExit(f"{wanted} is not an audit item, or ITEM/SCENARIO")
    if not args.objects or not (args.items or args.theme == "harm"):
        raise SystemExit(f"{args.theme} names the objects it examines{'' if args.theme == 'harm' else ' and the items'}")
    keep(args.directory, {"kind": "scope", "theme": args.theme, "items": args.items, "objects": args.objects, "tree": rev})


def written(path: Path | None) -> int | None:
    return path.stat().st_mtime_ns if path and path.is_file() else None


def piped(command: Sequence[str]) -> list[str]:
    """The command, its `bash -c` or `zsh -c` script failing when any part of a pipe does, not only the last."""
    at = next((at for at, arg in enumerate(command[1:2], 1) if re.fullmatch(r"-[a-z]*c[a-z]*", arg)), None)
    if command and Path(command[0]).name in ("bash", "zsh") and at and len(command) > at + 1:
        return [*command[:at + 1], "set -o pipefail; " + command[at + 1], *command[at + 2:]]
    return list(command)


def run(args: argparse.Namespace) -> None:
    rev = commit(args.tree)
    known(args.item, args.subject, rev)
    status, left = None, False
    # In a worktree of the tree, as a probe runs: the caller's checkout may be another revision.
    with tree(rev) as root, tempfile.TemporaryFile() as kept, reach(os.pathsep.join(filter(None, (
            str(root), os.environ.get("PYTHONPATH"))))) as (environment, ran):
        artifact = root / args.artifact if args.artifact else None  # a relative one is the tree's
        before = written(artifact)
        began = time.monotonic()
        try:
            # A group of its own, so that what the command leaves in it is told from every other process; output to a
            # file, which no process it leaves holds open for the run to wait on.
            hidden = os.pathsep.join(str(home) for home in checkouts() if home.resolve() != root)
            with _group_process(
                piped(args.command), cwd=root, stdout=kept, stderr=subprocess.STDOUT,
                env={**os.environ, **environment, "DOCTOR_HIDDEN": hidden},
            ) as (started, killed):
                with suppress(subprocess.TimeoutExpired):
                    status = started.wait(timeout=args.timeout)
            left = status is not None and killed[0]
        except OSError as error:
            kept.write(str(error).encode())
        kept.seek(0)
        output = kept.read()
        seconds = round(time.monotonic() - began, 2)
        # A file the command did not write (its own script, an earlier run's page) shows nothing of this run.
        shown = artifact.read_bytes() if artifact and written(artifact) != before else None
    digest = hashlib.sha256(output).hexdigest()
    args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    (args.directory / f"{digest[:16]}.out").write_bytes(output)
    keep(args.directory, {
        "kind": "run", "item": args.item, "subject": args.subject, "command": args.command, "tree": rev,
        "exit": status, "seconds": seconds, "output": f"{digest[:16]}.out", "output_bytes": len(output),
        "output_sha256": digest, "stopped_in_group": left, "reached": ran,
        "skipped": sum(int(count) for count in re.findall(rb"skipped=(\d+)", output)),
        "artifact": str(args.artifact) if args.artifact else None,
        "artifact_sha256": None if not shown else hashlib.sha256(shown).hexdigest()})


def unexamined(args: argparse.Namespace) -> None:
    if args.item not in items():
        raise SystemExit(f"{args.item} is not an audit item: {', '.join(items())}")
    if not args.why.strip():
        raise SystemExit("say what stopped it")
    if args.item != "fixed":  # whose subjects are commits
        known(args.item, args.subject, commit(args.tree))
    keep(args.directory, {"kind": "unexamined", "item": args.item, "subject": args.subject, "why": args.why})


def probe(args: argparse.Namespace) -> None:
    data = args.probe.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if args.refutes and not any(row["kind"] == "probe" and row["id"] == args.id for row in rows(args.directory)):
        raise SystemExit(f"{args.id} names no probe; a claim recorded by `run` is refuted by a `run` under its subject")
    if args.refutes and any(row["kind"] == "probe" and row["id"] == args.id and row["probe_sha256"] == digest
                            for row in rows(args.directory)):
        raise SystemExit("this is the claim's own probe; a refutation is written without it")
    if args.item and args.item not in items():
        raise SystemExit(f"{args.item} is not an audit item: {', '.join(items())}")
    if args.refutes and args.item:
        raise SystemExit("a refutation is under its claim's item: give none")
    if args.refutes:  # under its claim's item
        args.item = next(row.get("lens") for row in rows(args.directory) if row["kind"] == "probe" and row["id"] == args.id)
    main_rev = commit(args.tree)
    with tree(main_rev) as root:
        main = ask(root, args.probe, "probe", args.timeout)
        control = None if args.control_tree else ask(root, args.probe, "control", args.timeout)
        if control and control["state"] == "none":
            control = None
    control_rev = commit(args.control_tree) if args.control_tree else None
    if control_rev:
        with tree(control_rev) as root:
            control = ask(root, args.probe, "probe", args.timeout)
    args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = f"{args.id}{'.refutes' if args.refutes else ''}.py"
    (args.directory / name).write_bytes(data)
    keep(args.directory, {
        "kind": "refutation" if args.refutes else "probe", "id": args.id, "lens": args.item, "probe": name,
        "probe_sha256": digest,
        "tree": main_rev, "main": main, "control_tree": control_rev, "control": control,
        "verdict": verdict(main, control)})


def growth(sizes: Sequence[int], medians: Sequence[float]) -> float:
    """The slope of log time over log size."""
    xs, ys = [math.log(size) for size in sizes], [math.log(max(value, 1e-9)) for value in medians]
    middle_x, middle_y = statistics.fmean(xs), statistics.fmean(ys)
    return (sum((x - middle_x) * (y - middle_y) for x, y in zip(xs, ys, strict=True))
            / sum((x - middle_x) ** 2 for x in xs))


def read_cost(readings: dict[int, list[float]]) -> dict:
    """The first call of each size apart (cold); over the later ones the medians, their growth, and whether
    neighbouring sizes can be told apart at all: none of their readings overlap."""
    sizes = sorted(readings)
    warm = {size: readings[size][1:] for size in sizes}
    medians = [statistics.median(warm[size]) for size in sizes]
    noisy = any(max(warm[a]) >= min(warm[b]) and max(warm[b]) >= min(warm[a])
                for a, b in zip(sizes, sizes[1:], strict=False))
    return {"cold_s": {size: round(readings[size][0], 6) for size in sizes},
            "warm_s": {size: [round(value, 6) for value in warm[size]] for size in sizes},
            "verdict": "noisy" if noisy else "measured",
            "exponent": None if noisy else round(growth(sizes, medians), 2)}


def cost(args: argparse.Namespace) -> None:
    rev, readings = commit(args.tree), {}
    known("cost", args.subject, rev)
    sizes = sorted({int(size) for size in args.sizes.split(",")})
    if len(sizes) < 3 or sizes[0] < 1:
        raise SystemExit("a growth rate needs three different sizes of at least 1")
    with tree(rev) as root:
        for size in sizes:
            result, tail = child(root, CHILD, [str(root), "OUT", str(args.probe.resolve()), str(REPEATS), str(size)],
                                 args.timeout)
            if result is None:
                keep(args.directory, {"kind": "cost", "item": "cost", "subject": args.subject, "tree": rev,
                                      "verdict": "broken", "why": f"size {size}: {tail}"})
                return
            readings[size] = result["seconds"]
    keep(args.directory, {"kind": "cost", "item": "cost", "subject": args.subject, "tree": rev,
                          "probe": str(args.probe), **read_cost(readings)})


def judge(fixed: dict[str, str], reverted: dict[str, str], now: dict[str, str]) -> tuple[str, list[str]]:
    """(verdict, the tests that decide it). Only a test that passes with the repair and fails its assertion without it
    speaks: an import error, another error or a skip says nothing there; on now, the tree's own code, an error fails."""
    telling = sorted(name for name, state in fixed.items() if state == "ok" and reverted.get(name) == "fail")
    if not telling:
        return "undecided", []
    broken = [name for name in telling if now.get(name) in ("fail", "error")]
    if broken:
        return "regressed", broken
    held = [name for name in telling if now.get(name) == "ok"]
    return ("confirmed", held) if held else ("undecided", telling)


def recheck(args: argparse.Namespace) -> None:
    rev, main_rev = commit(args.commit), commit(args.tree)
    paths = git("diff-tree", "-r", "--no-renames", "--no-commit-id", "--name-only", f"{rev}^", rev).decode().splitlines()
    product = [path for path in paths if not path.startswith(NOT_PRODUCT) and not path.endswith(".md")
               and not TEST.search(path)]
    modules = [path[:-3].replace("/", ".") for path in paths
               if path.startswith("tests/") and Path(path).name.startswith("test_") and path.endswith(".py")]
    scripts = [path for path in paths if TEST.search(path) and re.search(r"\.([cm]?js|tsx?)$", path)]
    row = {"kind": "recheck", "item": "fixed", "subject": rev[:9], "tree": main_rev, "modules": modules + scripts}
    if not product or not modules + scripts:
        keep(args.directory, {**row, "verdict": "no test", "tests": []})
        return
    found: list[dict[str, str]] = []
    notes: dict[str, dict[str, Any]] = {}
    for name, at, paths_back in (("fixed", rev, ()), ("reverted", rev, product), ("now", main_rev, ())):
        with tree(at, paths_back) as root:
            here = [module for module in modules if (root / (module.replace(".", "/") + ".py")).exists()]
            result, tail = child(root, TESTS, ["OUT", *here], args.timeout) if here else ({}, "")
            there = [path for path in scripts if (root / path).exists()]
            more, why = child(root, NODE_TESTS, ["OUT", *there], args.timeout, node=True) if there else ({}, "")
            result, tail = (result, tail) if result is None else (None, why) if more is None else ({**result, **more}, tail)
            # A package no checkout holds an install of at this tree's lock has no packages here: its tests error.
            bare = sorted({str(folder) for path in there for folder in Path(path).parents
                           if (root / folder / "package-lock.json").exists() and not (root / folder / "node_modules").exists()})
        found.append(result or {})
        notes[name] = {state: list((result or {}).values()).count(state) for state in ("ok", "fail", "error", "skip")}
        if result is None or bare:
            notes[name]["why"] = (f"no install of {', '.join(bare)} at its lock; " if bare else "") + tail
    decided, tests = judge(*found)
    keep(args.directory, {**row, "verdict": decided, "tests": tests, "outcomes": notes})


# A mutant changes one place: an operator to its opposite, a condition to its negation, a value or a returned result.
OPPOSITE = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt,
            ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.And: ast.Or, ast.Or: ast.And}


class Mutant(ast.NodeTransformer):
    """Counts the places a mutant can change (`seen`, each as (line, what)) and changes the `at`-th, if any."""

    def __init__(self, at: int = -1) -> None:
        self.at, self.seen = at, list[tuple[int, str]]()

    def place(self, node: ast.AST, what: str) -> bool:
        self.seen.append((getattr(node, "lineno", 0), what))
        return len(self.seen) - 1 == self.at

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        for index, op in enumerate(node.ops):
            if type(op) in OPPOSITE and self.place(node, f"{type(op).__name__} to {OPPOSITE[type(op)].__name__}"):
                node.ops[index] = cast(ast.cmpop, OPPOSITE[type(op)]())
        return node

    def visit_BoolOp(self, node: ast.BoolOp) -> ast.AST:
        self.generic_visit(node)
        if self.place(node, f"{type(node.op).__name__} to {OPPOSITE[type(node.op)].__name__}"):
            node.op = cast(ast.boolop, OPPOSITE[type(node.op)]())
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        return node.operand if isinstance(node.op, ast.Not) and self.place(node, "not dropped") else node

    def visit_If(self, node: ast.If) -> ast.AST:
        self.generic_visit(node)
        if self.place(node, "if negated"):
            node.test = ast.UnaryOp(ast.Not(), node.test)
        return node

    def visit_Return(self, node: ast.Return) -> ast.AST:
        self.generic_visit(node)
        if node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None) \
                and self.place(node, "returns None"):
            node.value = ast.Constant(None)
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if isinstance(node.value, bool) and self.place(node, f"{node.value} to {not node.value}"):
            return ast.Constant(not node.value)
        if type(node.value) is int and self.place(node, f"{node.value} to {node.value + 1}"):
            return ast.Constant(node.value + 1)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.body = [self.visit(child) for child in node.body]  # annotations and defaults are no behaviour to test
        return node

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_Expr(self, node: ast.Expr) -> ast.AST:
        return node if isinstance(node.value, ast.Constant) else self.generic_visit(node)  # a docstring

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        node.value = node.value and self.visit(node.value)
        return node


def mutate(args: argparse.Namespace) -> None:
    """Whether the given tests fail for a wrong product: each mutant of one file is killed when a test that passes on the
    tree fails or errs on it, and survives when every one still passes."""
    rev = commit(args.tree)
    if not args.path.endswith(".py") or TEST.search(args.path) or args.path.startswith(NOT_PRODUCT):
        raise SystemExit(f"{args.path} is not a product Python file")
    first, _, last = args.lines.partition("-") if args.lines else ("0", "", "")
    if not (first.isdigit() and (last or first).isdigit()):
        raise SystemExit(f"{args.lines} is not START-END")
    row: dict[str, Any] = {"kind": "mutate", "item": "checks", "subject": f"{spelled(args.path.encode())}:mutants",
                           "path": args.path, "lines": args.lines, "tree": rev, "tests": args.tests}
    with tree(rev) as root:
        target = root / args.path
        if not target.is_file():
            raise SystemExit(f"{args.path} is not in {rev[:9]}")
        text = target.read_text()
        counted = Mutant()
        counted.visit(ast.parse(text))
        places = [(index, place) for index, place in enumerate(counted.seen)
                  if not args.lines or int(first) <= place[0] <= int(last or first)]
        chosen = [places[index * len(places) // args.most] for index in range(args.most)] if len(places) > args.most \
            else places
        # No bytecode: a mutant of the same size written in the same second would otherwise run its predecessor's.
        quiet = {"PYTHONDONTWRITEBYTECODE": "1"}
        before, why = child(root, TESTS, ["OUT", *args.tests], args.timeout, extra=quiet)
        passing = sorted(name for name, said in (before or {}).items() if said == "ok")
        mutants = []
        for at, (line, what) in chosen if passing else ():
            changed = Mutant(at)
            target.write_text(ast.unparse(changed.visit(ast.parse(text))) + "\n")
            result, tail = child(root, TESTS, ["OUT", *args.tests], args.timeout, extra=quiet)
            # A test that no longer runs (its module fails to import) is killed as surely as one that fails.
            killers = sorted(name for name in passing if (result or {}).get(name, "error") in ("fail", "error"))
            mutants.append({"line": line, "change": what, "state": "timed out" if result is None and "timed out" in tail
                            else "unread" if result is None else "killed" if killers else "survived",
                            "killers": killers[:3]})
        target.write_text(text)
    states = [mutant["state"] for mutant in mutants]
    keep(args.directory, {**row, "places": len(places), "passing": len(passing), "why": None if passing else why,
                          "killed": states.count("killed"), "survived": states.count("survived"), "mutants": mutants})
    print(f"{args.path}: {states.count('killed')} of {len(mutants)} mutants killed by {len(passing)} passing tests "
          f"({len(places)} places)" + "".join(f"\n  survived: line {one['line']}, {one['change']}"
                                              for one in mutants if one["state"] == "survived"))


def state(row: dict, seen: list[dict]) -> str:
    """What one recorded row says about its subject; only `examined` and `failed` mean it was exercised."""
    if row["kind"] == "cost":
        return "examined" if row["verdict"] == "measured" else row["verdict"]
    if row["kind"] == "recheck":
        return "examined" if row["verdict"] in ("confirmed", "regressed") else row["verdict"]
    if row["kind"] == "mutate":
        return "examined" if row["mutants"] else "no passing test" if not row["passing"] else "empty"
    if row["exit"] is None:
        return "not run"
    if not row["output_bytes"] and not row["artifact_sha256"]:
        return "empty"
    if row["artifact"] and not row["artifact_sha256"]:
        return "no artifact"
    mark = row["artifact_sha256"] or row["output_sha256"]
    if any(other["subject"] != row["subject"] and mark == (other["artifact_sha256"] or other["output_sha256"])
           for other in seen if other["kind"] == "run" and other["item"] == row["item"]):
        return "same as another"
    if row["skipped"]:
        return "skipped tests"
    return "failed" if row["exit"] else "examined"


def coverage(found: list[dict], tops: dict[str, dict[str, Any]]) -> tuple[dict[tuple[str, str], list[tuple[dict, str]]], list[str]]:
    """({(item, subject): [(row, state)]}, what of the declared scope, or of everything, is missing)."""
    listed = items()
    table: dict[tuple[str, str], list[tuple[dict, str]]] = {}
    for row in found:
        if row.get("item") in listed and row["kind"] != "unexamined":
            table.setdefault((row["item"], row["subject"]), []).append((row, state(row, found)))
    done = {key for key, entries in table.items() if any(said in ("examined", "failed") for _, said in entries)}
    declared = next((row for row in found if row["kind"] == "scope"), None)
    if declared:  # an item counts on a declared object, and an object under a declared item
        scoped = {wanted.partition("/")[0] for wanted in declared["items"]}
        done = {(item, subject) for item, subject in done
                if item in scoped and (item == "fixed" or covers(subject, tops) & set(declared["objects"]))}
    missing = []
    for wanted in declared["items"] if declared else listed:
        item, _, only = wanted.partition("/")
        if listed[item] == [ANY] and not only:
            missing += [] if any(name == item for name, _ in done) else [item]
        else:
            reached = {split(subject)[1] for name, subject in done if name == item}
            missing += [f"{item}/{scenario}" for scenario in ([only] if only else listed[item]) if scenario not in reached]
    reached = {top for _, subject in done for top in covers(subject, tops)}
    wanted_tops = tops if not declared else declared["objects"] if declared["items"] else []
    missing += [f"{top} (object)" for top in wanted_tops if top not in reached]
    if declared and declared["theme"] == "harm" and not any(
            row["kind"] == "probe" and row["verdict"] in ("shown", "absent") for row in found):
        missing.append("a probe of an open finding")
    return table, missing


def stopped(found: list[dict]) -> list[dict]:
    """The subjects named unexamined that no later row exercised."""
    late = {}
    for row in found:
        if row["kind"] == "unexamined":
            late[row["item"], row["subject"]] = row
        elif row.get("item") and state(row, found) in ("examined", "failed"):
            late.pop((row["item"], row["subject"]), None)
    return list(late.values())


def spent(found: list[dict]) -> str:
    if not found:
        return "no evidence"
    first, final = (datetime.strptime(found[at]["at"], "%Y-%m-%dT%H:%M:%SZ") for at in (0, -1))
    return f"{found[0]['at']} to {found[-1]['at']}, {(final - first).total_seconds() / 60:.0f} minutes"


def cell(value: object) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def last(reading: dict) -> str:
    """A broken reading's own error; the traceback above it names local paths, which a public record does not carry."""
    return (reading.get("why") or "none").splitlines()[-1]


def reached(found: list[dict]) -> set[str]:
    """The files a function of which ran in a run or probe outside tests."""
    return {path for row in found for reading in (row, row.get("main") or {}, row.get("control") or {})
            for path in reading.get("reached", ())}


def stripped(texts: dict[str, str]) -> dict[str, str]:
    """TypeScript without its types, by Node; as written where Node cannot (JSX, no Node)."""
    with suppress(OSError, ValueError, subprocess.SubprocessError):
        if texts:
            done = subprocess.run(["node", "--no-warnings", "-e", STRIP], input=json.dumps(texts), capture_output=True,
                                  text=True, timeout=300, check=True)
            return {**texts, **json.loads(done.stdout)}
    return texts


def defines(path: str, text: str) -> bool:
    """Whether a Python or JavaScript file (TypeScript stripped of its types) defines a function: one that does not is
    no path to run."""
    with suppress(SyntaxError, ValueError):
        if path.endswith(".py"):
            return any(isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) for node in ast.walk(ast.parse(text)))
        return bool(re.search(r"\bfunction\b|=>", COMMENT[False].sub(lambda found: found[1] or "", text)))
    return False


def idle(ran: set[str], rev: str, tops: dict[str, dict[str, Any]], wanted: Sequence[str]) -> dict[str, list[str]]:
    """{object: its product Python and JavaScript/TypeScript files defining a function, of which none is in `ran`} for
    the wanted objects."""
    left: dict[str, list[str]] = {}
    found = {path: text.decode(errors="replace") for path, text in blobs(rev).items()
             if (owner(path, tops) or "") in wanted and CODE.search(path) and text and path not in ran
             and not path.startswith(NOT_PRODUCT) and not TEST.search(path) and not path.endswith(".d.ts")}
    found |= stripped({path: text for path, text in found.items() if path.endswith(".ts")})
    for path, text in found.items():
        if defines(path, text):
            top = owner(path, tops) or ""
            left.setdefault(top, []).append(path if top == ROOT else path[len(top) + 1:])
    return left


def report(args: argparse.Namespace) -> None:
    found = rows(args.directory)
    rev = commit(args.tree)
    tops = objects(rev)
    table, missing = coverage(found, tops)
    late = stopped(found)
    declared = next((row for row in found if row["kind"] == "scope"), None)
    wanted = declared["objects"] if declared else list(tops)
    left = idle(reached(found), rev, tops, wanted)
    whole = not missing and not late
    title = (f"{'Themed' if whole else 'Partial themed'} audit: {declared['theme']}" if declared
             else "Full audit" if whole else "Partial audit")
    print(f"# {title}\n")
    if declared:
        print(f"Scope, declared first: {', '.join(declared['items']) or 'no item'}; "
              f"{', '.join(declared['objects']) or 'no object'}. Nothing else is judged here.\n")
    print("Not exercised: " + (", ".join(missing) if missing else "nothing listed") + ".\n")
    print("Files no function of which ran in a Python or Node process a run or probe started outside tests (a container, "
          "a browser, a service already running, `python -I`, an own environment and a killed Node process are not "
          "seen): "
          f"{'; '.join(f'{top}: {", ".join(paths)}' for top, paths in sorted(left.items())) or 'none'}.\n")
    print(f"Evidence: {spent(found)}.\n")
    if len(trees := Counter(row["tree"] for row in found if row.get("tree"))) > 1:
        print("Trees: " + ", ".join(f"{tree[:9]} ({n} row{'s' * (n > 1)})" for tree, n in trees.items()) + ".\n")
    for row in (row for row in found if row["kind"] == "mutate"):
        survivors = "".join(f"; survived line {one['line']}, {one['change']}" for one in row["mutants"]
                            if one["state"] == "survived")
        print(f"Mutants: {row['path']}, {row['killed']} of {len(row['mutants'])} killed by {row['passing']} passing "
              f"tests{survivors}.\n")
    doctor = own(rev)
    print(f"Doctor: {(doctor['commit'] or 'no checkout')[:9]}{' with changes' if doctor['changed'] else ''}, its skill "
          f"{'the one' if doctor['same_as_tree'] else 'not the one'} {rev[:9]} holds.\n")
    order = list(items())
    # An examined command is counted, not listed, so that the report fits one issue body: the block below names it.
    # A cost, recheck or mutation keeps its row, which holds its reading.
    passed = Counter(item for (item, _), entries in table.items()
                     if any(said == "examined" and row["kind"] == "run" for row, said in entries))
    print("Examined, by item (the `doctor-coverage` block names each, the evidence its commands): "
          + (", ".join(f"{item} {passed[item]}" for item in order if passed[item]) or "none") + ".\n")
    print("| Item | Subject | State | Evidence |\n|---|---|---|---|")
    for (item, subject), entries in sorted(table.items(), key=lambda pair: order.index(pair[0][0])):
        # Every failed attempt and every reading is printed; the others are only counted, and unexamined the last
        # one speaks.
        other = [said for _, said in entries if said not in ("examined", "failed")]
        tried = ", ".join(f"{other.count(one)} {one}" for one in dict.fromkeys(other))
        for row, said in [(row, said) for row, said in entries if said == "failed" or said == "examined"
                          and row["kind"] != "run"] or [
                entry for entry in entries[-1:] if not any(said == "examined" for _, said in entries)]:
            evidence = (f"`{cell(' '.join(row['command']))}` exit {row['exit']}, {row['tree'][:9]}" if row["kind"] == "run"
                        else f"exponent {row.get('exponent')}, warm {row.get('warm_s')}" if row["kind"] == "cost"
                        else f"{row['killed']} of {len(row['mutants'])} mutants killed" if row["kind"] == "mutate"
                        else f"{len(row['tests'])} telling tests")
            more = f" (of {len(entries)} attempts: {tried})" if tried and len(entries) > 1 else ""
            print(f"| {item} | {cell(subject)} | {said} | {evidence}{more} |")
    for row in late:  # in the table, so that the record keeps it
        print(f"| {row['item']} | {cell(row['subject'])} | not examined | {cell(row['why'])} |")
    probes = [row for row in found if row["kind"] == "probe"]
    latest = {row["id"]: row for row in probes}
    reruns = {row["id"]: row for row in found if row["kind"] == "refutation"}
    print("\n| Finding | Item | Verdict | Observed | Expected | Control | Refuter's probe |\n|---|---|---|---|---|---|---|")
    # A claim whose refuter's own probe reads the property holding on the same tree is overturned.
    verdicts = {name: "overturned" if row["verdict"] == "shown" and name in reruns
                and (reruns[name]["verdict"], reruns[name]["tree"]) == ("absent", row["tree"])
                else row["verdict"] for name, row in latest.items()}
    for name, row in latest.items():
        main, control = row["main"], row["control"] or {}
        print(f"| {cell(name)} | {row.get('lens') or '-'} | {verdicts[name]} | {cell(main.get('observed', last(main)))} | "
              f"{cell(main.get('expected', '-'))} | {cell(control.get('observed', last(control)))} | "
              f"{reruns[name]['verdict'] if name in reruns else 'none'} |")
    print(f"\nShown: {list(verdicts.values()).count('shown')} of {len(latest)} probed; overturned by a refuter's own probe: "
          f"{list(verdicts.values()).count('overturned')}. "
          f"Shown by a refuter's own probe too: "
          f"{sum(verdicts[name] == 'shown' and reruns.get(name, {}).get('verdict') == 'shown' for name in latest)}.")
    # Kept verbatim in the record, from which a later `scan` reads what this audit reached.
    print("\n```doctor-coverage\n" + json.dumps({
        "tree": rev, "doctor": doctor, "objects": wanted, "missing": missing, "unexamined": [[row["item"], row["subject"]] for row in late],
        "examined": sorted(key for key, entries in table.items() if any(said in ("examined", "failed") for _, said in entries)),
        "reached": sorted(reached(found)),
        "shown": sorted([[row["lens"], name] for name, row in latest.items() if verdicts[name] == "shown" and row.get("lens")]
                        + [[row["item"], row["subject"]] for row in found if row.get("verdict") == "regressed"])
    }) + "\n```")


RUNTIME = "ghcr.io/qoeop/trade-runtime"  # the execution image's repository (runtime/image.py)
WORKFLOW = ".github/workflows/runtime-image.yml"  # its push paths are those whose change publishes exec-sha-REV
SANDBOX_MIB = 6144  # the sandbox's Paper containers together: a 518-contract run reserves 4 736 MiB
SPARE_MIB = 4096  # what Docker's VM keeps for the user's own containers beside them
SIZE = re.compile(r"([0-9.]+)\s*([KMGT]?i?B)")


def docker(*argv: str, timeout: float = 600, check: bool = True) -> str:
    done = subprocess.run(["docker", *argv], capture_output=True, text=True, timeout=timeout, check=False)
    if check and done.returncode:
        raise SystemExit(f"docker {' '.join(argv[:2])}: {done.stderr.strip()[-SHOWN:]}")
    return done.stdout if not done.returncode else ""


def mebibytes(text: str) -> float:
    found = SIZE.match(text.strip())
    if not found:
        return 0.0
    scale = {"B": 0, "KB": 1, "KiB": 1, "MB": 2, "MiB": 2, "GB": 3, "GiB": 3, "TB": 4, "TiB": 4}[found.group(2)]
    return float(found.group(1)) * 1024 ** scale / 2**20


def product(root: Path, home: Path, *argv: str, timeout: float) -> dict:
    """One product command of the tree at `root`, on the sandbox's profile directory alone: its JSON result."""
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith(("PYTHON", "GIT_", "TRADE_"))}  # no budget, profile or data of the user's
    done = subprocess.run([sys.executable, "-m", "cli.main", *argv], cwd=root, capture_output=True, text=True,
                          timeout=timeout, check=False,
                          env={**environment, "PYTHONPATH": str(root), "TRADE_LEDGER_HOME": str(home)})
    if done.returncode:
        raise SystemExit(f"{' '.join(argv[:2])} refused: {(done.stderr or done.stdout).strip()[-SHOWN:]}")
    return json.loads(done.stdout)


def image_of(rev: str) -> str:
    """The execution image of the tree, by digest: CI's build of the last commit that changed its inputs. The
    product's --runtime takes a registry digest alone, which an image built here never has."""
    found = re.search(r"^  push:\n(?:    .*\n)*?    paths:\n((?:      - .*\n)+)", git("show", f"{rev}:{WORKFLOW}").decode(),
                      re.MULTILINE)
    if not found:
        raise SystemExit(f"{WORKFLOW} of {rev} names no push paths")
    paths = [":(glob)" + line.split("- ", 1)[1].strip() for line in found.group(1).splitlines()]
    last = git("log", "-1", "--format=%H", rev, "--", *paths).decode().strip()
    reference = f"{RUNTIME}:exec-sha-{last}"
    if not docker("pull", "--quiet", reference, timeout=1800, check=False):
        raise SystemExit(f"cannot pull {reference}: {WORKFLOW} publishes exec-sha-COMMIT for commits on main alone, "
                         f"so a tree whose last change to the image's inputs ({last}) is not on main has no image")
    digests = json.loads(docker("image", "inspect", "--format", "{{json .RepoDigests}}", reference) or "null") or []
    found = next((value for value in digests if value.startswith(RUNTIME + "@")), None)
    if not found:
        raise SystemExit(f"{reference} has no {RUNTIME} digest to pass as --runtime")
    return found


def months(count: int) -> list[str]:
    """The `count` UTC months that end with the current one, oldest first: a first import takes the oldest, each
    next one extends the market (market import)."""
    now = datetime.now(UTC)
    index = now.year * 12 + now.month - 1
    return [f"{at // 12:04d}-{at % 12 + 1:02d}" for at in range(index - count + 1, index + 1)]


def sandbox_up(args: argparse.Namespace) -> None:
    box = args.directory / "sandbox"
    if box.exists():
        raise SystemExit(f"{box} exists: one sandbox per evidence directory (`sandbox down` removes it)")
    total = int(docker("info", "--format", "{{.MemTotal}}").strip() or 0) / 2**20
    used = sum(mebibytes(line.split("/")[0]) for line in docker(
        "stats", "--no-stream", "--format", "{{.MemUsage}}", timeout=120).splitlines())
    if total - used < SANDBOX_MIB + SPARE_MIB:
        raise SystemExit(f"Docker's VM has {total - used:.0f} of {total:.0f} MiB free; the sandbox takes up to "
                         f"{SANDBOX_MIB} and leaves {SPARE_MIB} to the rest")
    home = box / "home"
    home.mkdir(mode=0o700, parents=True)
    state: dict[str, Any] = {"tree": commit(args.tree), "home": str(home)}

    def save() -> None:  # after every step, so that `down` finds whatever a failed `up` left
        (box / "sandbox.json").write_text(json.dumps(state, indent=1))

    save()
    with tree(state["tree"]) as root:
        def run_(*argv: str, timeout: float = 600) -> dict:
            return product(root, home, *argv, timeout=timeout)
        for name, holds in (("research", "research"), ("paper", "paper")):
            made = run_("ledger", "init", "--name", f"doctor-{name}", "--kind", "temporary", "--holds", holds,
                        "--service-root", str(box / name))
            state[name] = made["profile"]
            save()
        state["market"] = run_("market", "init", "--name", "doctor-market", "--kind", "temporary",
                               "--root", str(box / "market"))["profile"]
        found = subprocess.run([sys.executable, "-c", "import sys; from ledger import db; from paper.runs import "
                                "ledger_key; print(ledger_key(db.profile(sys.argv[1], holds=\"paper\")))", state["paper"]],
                               cwd=root, capture_output=True, text=True, check=False,
                               env={**os.environ, "PYTHONPATH": str(root), "TRADE_LEDGER_HOME": str(home)})
        if found.returncode:
            raise SystemExit(f"the Paper database's container label: {found.stderr.strip()[-SHOWN:]}")
        state["label"] = f"trade.paper.ledger={found.stdout.strip()}"
        save()
        state["runtime"] = image_of(state["tree"])
        save()
        for month in months(args.months):
            run_("market", "import", "--market", state["market"], "--month", month,
                 *(["--symbols", *args.symbols] if args.symbols else []), timeout=args.timeout)
        state["months"] = months(args.months)
        save()
    # The deployment's default budget stays for admission's own states; a pool-sized run takes the sandbox's.
    print(json.dumps({**state, "environment": {"TRADE_LEDGER_HOME": str(home)},
                      "pool_environment": {"TRADE_PAPER_MEMORY": f"{SANDBOX_MIB}m"}, "arguments": [
        "--ledger", state["paper"], "--research-ledger", state["research"], "--market", state["market"],
        "--runtime", state["runtime"]]}, indent=1))


def sandbox_down(args: argparse.Namespace) -> None:
    box = args.directory / "sandbox"
    if not (box / "sandbox.json").is_file():
        raise SystemExit(f"{box} holds no sandbox")
    state = json.loads((box / "sandbox.json").read_text())
    removed: dict[str, list[str]] = {"containers": [], "networks": []}
    if state.get("label"):  # its Paper runs' containers and networks alone, by the label only its database gives
        removed["containers"] = docker("ps", "--all", "--quiet", "--filter", f"label={state['label']}").split()
        if removed["containers"]:
            docker("rm", "--force", *removed["containers"])
        removed["networks"] = docker("network", "ls", "--quiet", "--filter", f"label={state['label']}").split()
        if removed["networks"]:
            docker("network", "rm", *removed["networks"])
    top = Path(git("rev-parse", "--show-toplevel").decode().strip())
    stopped, running = [], []
    for name in ("research", "paper"):
        if state.get(name):
            try:
                product(top, Path(state["home"]), "ledger", "service", "stop", "--ledger", state[name], timeout=120)
                stopped.append(name)
            except SystemExit as refused:
                if Path(state[name]).is_file():  # a profile `up` wrote names a service that may still run
                    running.append(f"{name}: {refused}")
    if state.get("label") and docker("ps", "--all", "--quiet", "--filter", f"label={state['label']}").split():
        raise SystemExit(f"containers of {state['label']} are still there; {box} is kept")
    if running:
        raise SystemExit(f"ledger services did not stop ({'; '.join(running)}); {box} is kept")
    shutil.rmtree(box)
    print(json.dumps({**removed, "services_stopped": stopped, "directory": str(box)}))


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)

    def add(name: str, function, text: str, seconds: float) -> argparse.ArgumentParser:
        added = commands.add_parser(name, help=text, description=text)
        added.add_argument("directory", type=Path, help="the audit's evidence directory, under the temporary root")
        if seconds:
            added.add_argument("--timeout", type=float, default=seconds, help="seconds per process (default: %(default)g)")
        added.set_defaults(function=function)
        return added

    def named(text: str) -> list[str]:
        return [part for part in text.split(",") if part]

    said = ("say whether this doctor's skill is the one the tree holds, and list the tree's objects with what changed and "
            "fixed in the window, their `quiet` files left longest and what earlier audits' records reached, and the "
            "files fixed most")
    zero = commands.add_parser("scan", help=said, description=said)
    zero.add_argument("--days", type=int, default=14)
    zero.set_defaults(function=scan)
    lean = commands.add_parser("slim", help="list whole mechanisms a slimming or architecture audit starts from: "
                                            "definitions nothing names, copies, similar definitions, enumerations "
                                            "written again, and heavily branched functions")
    lean.add_argument("--top", type=int, default=20, help="candidates per signal (default: %(default)s)")
    lean.set_defaults(function=slim)
    declared = add("scope", scope, "declare a themed audit's items and objects, before any evidence", 0)
    declared.add_argument("theme", choices=THEMES)
    declared.add_argument("--items", type=named, default=[], help="comma-separated: ITEM, or ITEM/SCENARIO of a listed one")
    declared.add_argument("--objects", type=named, default=[], help="comma-separated, of those scan lists")
    ran = add("run", run, "record a command that exercises an audit item; after `--`, the command, run in a worktree of "
                          "`--tree` (its working directory, first on the import path) without a shell "
                          "(`bash -c` for its syntax, with pipefail: a writer that `head` or `grep -q` stops fails it too). Its whole output is kept beside the row, so pipe "
                          "nothing to shorten it, and what it leaves in its process group is stopped; what starts a "
                          "session of its own is not. Output another subject's run of the item also gave counts for "
                          "neither: print what was checked", 3600)
    ran.add_argument("item")
    ran.add_argument("subject")
    ran.add_argument("--artifact", type=Path, help="the file the command writes that shows the result (a page's text)")
    one = add("probe", probe, "judge a finding's probe against its control", 600)
    one.add_argument("id")
    one.add_argument("probe", type=Path)
    one.add_argument("--control-tree", metavar="REV", help="run probe() there instead of control() here")
    one.add_argument("--refutes", action="store_true", help="a refuter's own probe of claim ID, beside the claim's")
    one.add_argument("--item", help="the audit item whose pass makes the claim (a refuter's takes its claim's)")
    two = add("cost", cost, "time a cost probe at three or more sizes", 600)
    two.add_argument("subject")
    two.add_argument("probe", type=Path)
    two.add_argument("--sizes", required=True, help="comma-separated")
    lines = add("net", net, "a change's lines added and removed, product code and tests apart", 0)
    lines.add_argument("base")
    three = add("recheck", recheck, "whether a repair's own tests fail without it and pass now", 1800)
    three.add_argument("commit")
    five = add("mutate", mutate, "whether a file's tests fail for wrong versions of it: mutants each changing one "
                                 "operator, condition, constant or returned value, spread over the file", 300)
    five.add_argument("path", help="a product Python file of the tree")
    five.add_argument("tests", nargs="+", help="unittest names: modules, classes or tests")
    five.add_argument("--most", type=int, default=20, help="mutants at most (default: %(default)s)")
    five.add_argument("--lines", metavar="START-END", help="only places on these lines (the merged code, a test's lines)")
    four = add("unexamined", unexamined, "name what a pass did not reach; the audit is partial until a run of the same "
                                         "ITEM and SUBJECT exercises it", 0)
    four.add_argument("item")
    four.add_argument("subject")
    four.add_argument("why", help="what stopped it")
    up = add("sandbox-up", sandbox_up, "start the audit's own Paper sandbox in DIR/sandbox, as the tree's product "
                                      "commands make it: a profile directory holding a temporary research ledger, "
                                      "Paper database and market (its last --months imported), and the tree's "
                                      "execution image by digest; prints the environment and arguments its commands "
                                      "take. Refused when Docker's VM lacks room for it beside what runs", 7200)
    up.add_argument("--months", type=int, default=3, help="months imported, ending with the current one "
                                                          "(default: %(default)s)")
    up.add_argument("--symbols", nargs="+", help="import only these contracts (default: every eligible one)")
    add("sandbox-down", sandbox_down, "remove the sandbox: its Paper containers and networks (by its database's "
                                      "label alone), its ledger services, its directory", 0)
    final = add("report", report, "print coverage and findings from the evidence", 0)
    for parsed in (zero, lean, declared, final, ran, one, two, three, lines, four, five, up):
        parsed.add_argument("--tree", metavar="REV", help="product tree (default: origin/main; in DIR, the tree its "
                                                          "first row names, so that an audit judges one commit)")
    given = list(sys.argv[1:] if argv is None else argv)
    command: list[str] = []
    if given[:1] == ["run"] and "--" in given:
        given, command = given[:given.index("--")], given[given.index("--") + 1:]
    args = parser.parse_args(given)
    args.command = command
    if args.function is run and not command:
        raise SystemExit("run needs `-- COMMAND`")
    if args.function in (scan, slim):
        args.tree = args.tree or "origin/main"
        return args.function(args)
    # A stopped command unwinds, so that it stops what it started and removes its worktrees.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    args.directory = args.directory.resolve()
    roots = {Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve()}
    if not any(args.directory.is_relative_to(root) for root in roots):
        raise SystemExit(f"{args.directory} is not under the temporary root")
    args.tree = getattr(args, "tree", None) or next((row["tree"] for row in rows(args.directory) if row.get("tree")), "origin/main")
    args.function(args)


if __name__ == "__main__":
    main()
