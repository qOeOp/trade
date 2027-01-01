"""The replay image holds exactly the import closure of what a replay runs (docs/plans/replay-image-20261111.zh.md).

A file missing from either list below either leaves a replay change out of the main build's source proof
or out of the image; an extra one rebuilds the replay image, and so moves research's identity, for a change no replay
executes.
"""

import ast
from importlib import metadata
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

from engine.config import AUDIT_PATH, RUNTIME_SOURCE_PATHS, runtime_lock
from replay.analysis import LIBRARIES
from tests.helpers import load_script


ROOT = Path(__file__).resolve().parents[2]
ENTRIES = ("engine.run", "engine.audit", "engine.compare")
REPLAY_DOCKERFILE = ROOT / "engine/runtime/replay.Dockerfile"
EXECUTION_DOCKERFILE = ROOT / "engine/runtime/Dockerfile"
WORKFLOW = ROOT / ".github/workflows/runtime-image.yml"
FIRST_PARTY = frozenset(path.parent.name for path in ROOT.glob("*/__init__.py"))


def imports(module: str) -> set[str]:
    """The first-party modules `module` imports, at any depth of its source."""
    found = set()
    for node in ast.walk(ast.parse((ROOT / (module.replace(".", "/") + ".py")).read_text())):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise AssertionError(f"{module} uses a relative import")
            base = node.module or ""
            names = [base]
            if base == "engine":
                names = [f"engine.{alias.name}" for alias in node.names]
        else:
            continue
        found.update(name for name in names if name.split(".")[0] in FIRST_PARTY)
    return found


def closure() -> set[str]:
    seen, pending = set(), list(ENTRIES)
    while pending:
        module = pending.pop()
        if module in seen:
            continue
        outside = {name for name in imports(module) if name.split(".")[0] != "engine"}
        if outside:
            raise AssertionError(f"{module} imports {sorted(outside)}, which the replay image does not hold")
        seen.add(module)
        pending.extend(imports(module))
    return {module.replace(".", "/") + ".py" for module in seen} | {"engine/__init__.py"}


def instructions(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")]


def local_copies(path: Path) -> set[str]:
    sources = set()
    for line in instructions(path):
        words = shlex.split(line)
        if words[0] == "COPY" and not words[1].startswith("--from="):
            sources.update(words[1:-1])
    return sources


# check-native-runtime.py's replay of the image, in a process that finds only the image's first-party modules and the
# tests'.
IMAGE_CHECK = """
import sys
from pathlib import Path

class OutsideTheImage:
    @staticmethod
    def find_spec(name, path=None, target=None):
        top = name.partition(".")[0]
        if top in first_party and top != "tests" and name != "engine" and name not in held:
            raise ModuleNotFoundError(f"the replay image does not hold {name}")

root, output, first_party, held = sys.argv[1], sys.argv[2], sys.argv[3].split(), sys.argv[4].split()
sys.path.insert(0, root)
sys.meta_path.insert(0, OutsideTheImage)
from tests.engine.test_fill_model import audited_replay
audit = audited_replay(Path(output))
assert audit["passed"], audit
"""

# Import each of `modules` as an analysis script would (replay.analysis), where `absent` are the packages the
# image does not install and `held` the first-party modules it holds; print the ones that do not load.
ANALYSIS_CHECK = """
import importlib, sys

class OutsideTheImage:
    @staticmethod
    def find_spec(name, path=None, target=None):
        top = name.partition(".")[0]
        if top in absent or top in first_party and top not in libraries and name not in held:
            raise ModuleNotFoundError(f"an analysis container does not hold {name}")

root, *lists = sys.argv[1:]
libraries, first_party, held, absent, modules = (text.split() for text in lists)
sys.path.insert(0, root)
sys.meta_path.insert(0, OutsideTheImage)
for module in modules:
    try:
        importlib.import_module(module)
    except ImportError as error:
        print(f"{module}: {error}")
"""


def not_installed() -> set[str]:
    """The top-level names of this environment's packages that the image, installed --no-dev from uv.lock, lacks."""
    installed = {package["name"] for package in runtime_lock((ROOT / "uv.lock").read_bytes())["package"]}
    return {top for top, owners in metadata.packages_distributions().items()
            if not installed & {re.sub(r"[-_.]+", "-", owner).lower() for owner in owners}}


REPLAY_CHANGED, CI_PATHS = (load_script(f".github/scripts/{name}.py") for name in ("replay-changed", "ci-paths"))


class ReplayClosureTests(unittest.TestCase):
    def test_both_lists_are_the_replay_closure(self):
        expected = closure()
        engine_copies = {path for path in local_copies(REPLAY_DOCKERFILE) if path.startswith("engine/")}
        for name, listed in (("RUNTIME_SOURCE_PATHS", {*RUNTIME_SOURCE_PATHS, AUDIT_PATH}),
                             ("replay.Dockerfile COPY", engine_copies)):
            with self.subTest(name=name):
                self.assertEqual(listed, expected)

    def test_the_replay_image_copies_nothing_else_and_the_filter_names_its_build_inputs(self):
        self.assertEqual(local_copies(REPLAY_DOCKERFILE) - closure(), {"pyproject.toml", "uv.lock"})
        named = {"engine/runtime/replay.Dockerfile", "engine/runtime/replay.Dockerfile.dockerignore", "pyproject.toml", "uv.lock"}
        for base, ref, workflow in (("", "main", True), ("main", "1/merge", True), ("", "release/0.9", False),
                                    ("release/0.9", "1/merge", False), ("", "release/v0.9.12", True)):
            with self.subTest(base=base, ref=ref), mock.patch.dict(os.environ, GITHUB_BASE_REF=base, GITHUB_REF_NAME=ref):
                self.assertEqual(set(REPLAY_CHANGED.replay_paths(ROOT)) - closure(),
                                 named | ({".github/workflows/runtime-image.yml"} if workflow else set()))

    def test_the_image_check_loads_no_module_the_image_lacks(self):
        """A change to a module the image does not hold builds no image, so only this fails with it (#6424)."""
        held = [path.removesuffix(".py").replace("/", ".") for path in local_copies(REPLAY_DOCKERFILE)
                if path.startswith("engine/")]
        with tempfile.TemporaryDirectory() as temp:
            done = subprocess.run([sys.executable, "-c", IMAGE_CHECK, str(ROOT), f"{temp}/reports",
                                   " ".join(FIRST_PARTY), " ".join(held)], cwd=temp, capture_output=True, text=True,
                                  timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_an_analysis_script_can_import_market_and_shared(self):
        """If this fails, `replay analyze` cannot load the module, nor scenarios.py what it needs of it (#6572). An
        import only a container with a network reaches belongs in the function that makes the request."""
        held = [path.removesuffix(".py").replace("/", ".").removesuffix(".__init__") for path in closure()]
        modules = {".".join(path.relative_to(ROOT).with_suffix("").parts).removesuffix(".__init__")
                   for library in LIBRARIES for path in (ROOT / library).rglob("*.py")}
        modules.remove("shared.version")  # the product's version: it reads pyproject.toml and deploy, which are not copied
        with tempfile.TemporaryDirectory() as temp:
            done = subprocess.run([sys.executable, "-c", ANALYSIS_CHECK, str(ROOT),
                                   *(" ".join(sorted(names)) for names in (LIBRARIES, FIRST_PARTY, held, not_installed(),
                                                                           modules))],
                                  cwd=temp, capture_output=True, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)

    def test_fresh_install_waits_for_a_replay_image_only_when_the_replay_inputs_changed(self):
        """ide-image's fresh-install replays on this commit's replay image when its replay inputs changed, else on
        the branch's current one: it must select with replay-changed.py, as runtime-image.yml does, or a change to the execution image
        or to pyproject's build backend alone would leave it waiting for a replay image no build makes."""
        job = (ROOT / ".github/workflows/ide-image.yml").read_text().split("\n  fresh-install:\n", 1)[1]
        selectors = re.findall(r"python3 (\.github/scripts/\S+\.py)", job.split("\n  gate:\n", 1)[0])
        self.assertEqual(set(selectors), {".github/scripts/replay-changed.py"})
        self.assertIn("    needs: [changes, pair, image]\n", job)
        self.assertIn("PAIR: ${{ needs.pair.outputs.replay }}\n", job)

    def test_fresh_install_runs_a_paired_build_on_its_pair_without_waiting(self):
        """#6976: a push it compared with the push before it, not with the last replay build, as `pair` does."""
        job = (ROOT / ".github/workflows/ide-image.yml").read_text().split("\n  fresh-install:\n", 1)[1]
        script = textwrap.dedent(job.split("      - name: Name this build's images", 1)[1].split("        run: |\n", 1)[1]
                                 .split("\n      - uses:", 1)[0])
        pair = "ghcr.io/o/trade-runtime@sha256:" + "a" * 64
        with tempfile.TemporaryDirectory() as temp:
            stand_ins = {"git": "echo rev", "sleep": "echo waited >&2; exit 1",
                         "python3": 'case "$*" in *--current*) echo ghcr.io/o/trade-runtime:main;; '
                                    '*) echo changed=true > "$GITHUB_OUTPUT";; esac',
                         "docker": f'echo "$*" >> {temp}/asked\n[ "$4" = --raw ] && echo \'{{"manifests": [{{"platform": '
                                   '{"architecture": "amd64"}, "digest": "sha256:amd"}]}\' || echo \'{"digest": "sha256:it"}\''}
            for name, body in stand_ins.items():
                (path := Path(temp) / name).write_text(f"#!/bin/bash\n{body}\n")
                path.chmod(0o755)
            done = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True, timeout=30, env={
                "PATH": f"{temp}:{os.environ['PATH']}", "OWNER": "O", "EVENT": "push", "BEFORE": "1", "PR_BASE": "", "PAIR": pair,
                "RUNNER_TEMP": temp, "GITHUB_OUTPUT": f"{temp}/out"})
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("runtime=ghcr.io/o/trade-runtime@sha256:amd\n", (Path(temp) / "out").read_text())
            asked = (Path(temp) / "asked").read_text()
        self.assertIn(f"--raw {pair}\n", asked)
        self.assertNotIn("trade-runtime:sha-", asked)

    def test_pyproject_holds_only_the_project_and_its_dependencies(self):
        # pyproject.toml is copied into the replay image, so a change to it selects a replay build unless only its
        # version or build backend changed (replay-changed.py): tool configuration (ruff.toml, mypy.ini) stays out.
        tables = {line.strip("[] ") for line in (ROOT / "pyproject.toml").read_text().splitlines()
                  if line.startswith("[")}
        self.assertEqual(tables, {"project", "dependency-groups", "build-system", "tool.uv.build-backend"})

    def test_the_execution_image_repeats_the_replay_image_steps_before_its_own(self):
        replay = [line for line in instructions(REPLAY_DOCKERFILE) if not line.startswith(("LABEL", "CMD"))]
        execution = [line for line in instructions(EXECUTION_DOCKERFILE) if " AS paper-cache" not in line]
        self.assertEqual(execution[:len(replay)], replay)
        self.assertIn("COPY engine/*.py ./engine/", execution[len(replay):])

    def test_every_replay_input_also_triggers_the_workflow_and_the_execution_build(self):
        push = CI_PATHS.push_paths(WORKFLOW.read_text())
        for path in (*REPLAY_CHANGED.replay_paths(ROOT), "tests/__init__.py", "tests/helpers.py"):
            with self.subTest(path=path):
                self.assertTrue(any(Path(path).full_match(pattern) for pattern in push), path)
