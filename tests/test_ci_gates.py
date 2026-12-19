"""Exercise the actual path selector and gate commands at their failure boundaries."""

import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock


ROOT = Path(__file__).resolve().parents[1]
SELECTOR = ROOT / ".github/scripts/ci-paths.py"
GATE = ROOT / ".github/actions/gate/action.yml"
# workflow: (gate job name, a required status check on main; jobs that run on every event; jobs left out of the gate)
GATES = {
    "docs-pages": ("docs-gate", "", {"deploy"}),  # main only, after the gate reported
    "ide-web": ("ide-web-gate", "", set()),
    "ide-image": ("ide-image-gate", "", set()),
    "quality": ("quality", "skill-names", set()),
    "release-plane": ("release-plane-gate", "", set()),
}
PUSH_FILTERED = ("docs-pages", "ide-web", "ide-image", "runtime-image", "release-plane")
TESTED = "**\n!docs/**\n!.agents/evals/**"


class CiPathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "--allow-empty", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True)

    def commit_files(self, *names):
        for name in names:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("changed\n", encoding="utf-8")
        self.git("add", ".")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", "change")

    def select(self, paths, *, base=None, event="pull_request", workflow=""):
        output = self.repo / ".git/ci-output"
        output.unlink(missing_ok=True)
        result = subprocess.run(
            [sys.executable, str(SELECTOR)],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "CI_EVENT_NAME": event,
                "CI_BASE_SHA": self.base if base is None else base,
                "CI_PATHS": paths,
                "CI_WORKFLOW": workflow,
                "GITHUB_OUTPUT": str(output),
            },
        )
        return result.returncode, output.read_text() if output.exists() else ""

    def test_unrelated_change_is_explicitly_skippable(self):
        self.commit_files("README.md")
        self.assertEqual(self.select("docs/**\ndocs-site/**"), (0, "changed=false\n"))

    def test_direct_nested_and_deleted_inputs_are_detected(self):
        for name in ("engine/run.py", "engine/nested/run.py", "engine/runtime/Dockerfile"):
            with self.subTest(name=name):
                self.commit_files(name)
                self.assertEqual(self.select("engine/**/*.py\nengine/**/Dockerfile*"), (0, "changed=true\n"))
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("rm", "engine/run.py")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", "delete")
        self.assertEqual(self.select("engine/**/*.py"), (0, "changed=true\n"))

    def test_paths_after_the_first_300_files_are_not_lost(self):
        self.commit_files(*(f"aaa/{n:03}.txt" for n in range(350)), "docs/last.md")
        self.assertEqual(self.select("docs/**"), (0, "changed=true\n"))

    def test_only_a_change_inside_the_left_out_trees_skips_the_tests(self):
        self.commit_files("docs/plans/note.md", ".agents/evals/skill/case/prompt.md")
        self.assertEqual(self.select(TESTED), (0, "changed=false\n"))
        for name in ("new/file.txt", ".agents/skills/skill/SKILL.md", "docs.py", ".github/workflows/quality.yml"):
            with self.subTest(name=name):
                self.base = self.git("rev-parse", "HEAD").stdout.strip()
                self.commit_files(name)
                self.assertEqual(self.select(TESTED), (0, "changed=true\n"))

    def test_code_moved_into_a_left_out_tree_runs_the_tests(self):
        self.commit_files("engine/run.py")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        (self.repo / "docs").mkdir()
        self.git("mv", "engine/run.py", "docs/run.py")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", "move")
        self.assertEqual(self.select(TESTED), (0, "changed=true\n"))

    def test_bad_base_and_empty_patterns_fail_without_output(self):
        for paths, base in (("docs/**", "missing-ref"), ("", self.base), ("docs/**", "")):
            with self.subTest(paths=paths, base=base):
                code, output = self.select(paths, base=base)
                self.assertNotEqual(code, 0)
                self.assertEqual(output, "")

    def test_without_named_paths_the_workflows_own_push_paths_select(self):
        workflow = self.repo / ".github/workflows/web.yml"
        workflow.parent.mkdir(parents=True)
        (self.repo / ".github/scripts").mkdir(parents=True)
        (self.repo / ".github/scripts/run-tests.py").write_text("SKIPPED_ELSEWHERE = {}\n")
        workflow.write_text("name: web\non:\n  push:\n    branches: [main]\n    # the page\n    paths:\n"
                            "      - web/**\n      - '!web/README.md'\n  pull_request:\n    branches: [main]\n")
        self.commit_files("web/README.md")
        reference = "owner/repo/.github/workflows/web.yml@refs/pull/1/merge"
        self.assertEqual(self.select("", workflow=reference), (0, "changed=false\n"))
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        self.commit_files("web/page.ts")
        self.assertEqual(self.select("", workflow=reference), (0, "changed=true\n"))
        workflow.write_text("name: web\non:\n  push:\n    branches: [main]\n")
        code, output = self.select("", workflow=reference)
        self.assertNotEqual(code, 0)
        self.assertEqual(output, "")

    def test_a_module_a_test_left_to_the_workflow_imports_selects_it_on_a_pull_request(self):
        # quality skips tests.web.test_cache because web.yml runs it; the host code that test imports is no push path.
        (self.repo / ".github/workflows").mkdir(parents=True)
        (self.repo / ".github/workflows/web.yml").write_text(
            "name: web\non:\n  push:\n    branches: [main]\n    paths:\n      - tests/web/**\n")
        (self.repo / ".github/scripts").mkdir(parents=True)
        (self.repo / ".github/scripts/run-tests.py").write_text(
            'SKIPPED_ELSEWHERE = {"tests.web.test_cache": "web.yml (its cache)", "tests.other": "other.yml (other)"}\n')
        sources = {"tests/__init__.py": "", "tests/web/__init__.py": "", "tests/other.py": "import unused\n",
                   "tests/web/test_cache.py": "import json\nfrom live import compare\n",
                   "live/__init__.py": "", "live/compare.py": "def f():\n    from .state import x\n",
                   "live/state.py": "from shared.clock import now\n", "shared/__init__.py": "", "shared/clock.py": "",
                   "unused/__init__.py": "", "unused/other.py": ""}
        for name, text in sources.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text)
        self.git("add", ".")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", "sources")
        reference = "owner/repo/.github/workflows/web.yml@refs/pull/1/merge"
        for changed, expected in (("shared/clock.py", "true"), ("live/__init__.py", "true"),
                                  ("unused/other.py", "false"), ("unused/__init__.py", "false")):
            self.base = self.git("rev-parse", "HEAD").stdout.strip()
            self.commit_files(changed)
            with self.subTest(changed=changed):
                self.assertEqual(self.select("", workflow=reference), (0, f"changed={expected}\n"))
        (self.repo / ".github/scripts/run-tests.py").write_text('SKIPPED_ELSEWHERE = {"tests.web.gone": "web.yml (x)"}\n')
        code, output = self.select("", workflow=reference)
        self.assertNotEqual(code, 0)
        self.assertEqual(output, "")

    def test_an_inline_comment_is_not_part_of_a_push_path(self):
        spec = importlib.util.spec_from_file_location("ci_paths", SELECTOR)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = ("on:\n  push:\n    paths:\n      - web/**  # the page\n      - '!web/README.md'  # not it\n"
                  "      - \"a b/**\"\n      - docs/**\t# a tab\n")
        self.assertEqual(module.push_paths(source), ["web/**", "!web/README.md", "a b/**", "docs/**"])

    def test_push_and_dispatch_run_without_a_pr_diff(self):
        for event in ("push", "workflow_dispatch"):
            self.assertEqual(self.select("", base="", event=event), (0, "changed=true\n"))


class ConflictMarkerTests(unittest.TestCase):
    def test_markers_are_found_and_a_lone_divider_outside_a_block_is_not(self):
        spec = importlib.util.spec_from_file_location("conflict_markers", ROOT / ".github/scripts/conflict-markers.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        text = "a\n=======\n<<<<<<< HEAD\nb\n||||||| parent of 1\nc\n=======\nd\n>>>>>>> 2\n=======\n"
        self.assertEqual(module.markers(text), [3, 5, 7, 9])
        self.assertEqual(module.markers("<<<<<<<< not one\n=======\n"), [])

    def test_the_gate_fails_only_on_a_tracked_file_with_a_marker(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / "clean.txt").write_text("a\n=======\n", encoding="utf-8")
            (repo / "untracked.txt").write_text("<<<<<<< HEAD\n", encoding="utf-8")
            subprocess.run(["git", "add", "clean.txt"], cwd=repo, check=True)

            def gate():
                return subprocess.run([sys.executable, str(ROOT / ".github/scripts/conflict-markers.py")], cwd=repo,
                                      capture_output=True, text=True)

            done = gate()
            self.assertEqual((done.returncode, done.stdout), (0, ""))
            (repo / "clean.txt").write_text("<<<<<<< HEAD\na\n=======\nb\n>>>>>>> 2\n", encoding="utf-8")
            done = gate()
            self.assertEqual(done.returncode, 1)
            self.assertEqual(re.findall(r"file=clean.txt,line=(\d+)", done.stdout), ["1", "3", "5"])


class DocsPagesCurrentTests(unittest.TestCase):
    """An older main run deploys the site only while no later main commit changes one of docs-pages.yml's paths."""

    def test_a_later_change_to_any_push_path_hands_the_deploy_to_its_run(self):
        copied = (".github/scripts/docs-pages-current.sh", ".github/scripts/ci-paths.py",
                  ".github/workflows/docs-pages.yml")
        for later, current in (("docs/index.en.mdx", "false"), ("docs/index.mdx", "false"),
                               ("docs/rd/page.zh.mdx", "false"), ("README.md", "true")):
            with self.subTest(later=later), tempfile.TemporaryDirectory() as temp:
                remote, repo = Path(temp, "origin.git"), Path(temp, "work")
                subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
                subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)

                def git(*args):
                    return subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.com", *args],
                                          cwd=repo, check=True, capture_output=True, text=True).stdout.strip()

                for name in copied:
                    (repo / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ROOT / name, repo / name)
                git("remote", "add", "origin", str(remote))
                git("add", ".")
                git("commit", "-qm", "base")
                first = git("rev-parse", "HEAD")
                (repo / later).parent.mkdir(parents=True, exist_ok=True)
                (repo / later).write_text("later\n", encoding="utf-8")
                git("add", ".")
                git("commit", "-qm", "later")
                git("push", "-q", "origin", "main")
                git("checkout", "-q", first)
                done = subprocess.run(["bash", copied[0]], cwd=repo, capture_output=True, text=True, check=True,
                                      env={**os.environ, "GITHUB_SHA": first})
                self.assertEqual(done.stdout.strip(), current)


def section(source, start, end="\n  [a-z-]+:\n"):
    """The text after the first `start` up to the next match of `end` (by default the next job)."""
    return re.split(end, source.split(start, 1)[1], maxsplit=1)[0]


class WorkflowWiringTests(unittest.TestCase):
    def test_each_gate_keeps_its_check_name_and_hands_every_other_job_to_the_shared_gate(self):
        for name, (check, always, outside) in GATES.items():
            jobs = (ROOT / f".github/workflows/{name}.yml").read_text().split("\njobs:\n", 1)[1]
            gate = jobs.split("\n  gate:\n", 1)[1]
            needs = re.fullmatch(r"    name: (\S+)\n    if: always\(\)\n    needs: \[(.*)\]", "\n".join(gate.splitlines()[:3]))
            with self.subTest(workflow=name):
                self.assertEqual(needs[1], check)
                self.assertEqual(set(needs[2].split(", ")), set(re.findall(r"^  ([a-z-]+):$", jobs, re.M)) - {"gate"} - outside)
                self.assertIn("      - uses: ./.github/actions/gate\n        with:\n          needs: ${{ toJSON(needs) }}\n"
                              + (f"          always: {always}\n" if always else ""), gate)

    def test_the_parts_hold_every_module_once_and_spread_the_slowest(self):
        spec = importlib.util.spec_from_file_location("run_tests", ROOT / ".github/scripts/run-tests.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        names = [f"m{index}" for index in range(7)]
        for n in (1, 2, 3):
            parts = [module.part(names, k, n) for k in range(1, n + 1)]
            self.assertEqual(sorted(itertools.chain(*parts)), names, n)
        self.assertEqual(module.part(names, 1, 2), ["m0", "m3", "m4"], "the slowest pair's slower module goes to part 1 only once")

    def test_each_test_quality_leaves_to_a_workflow_runs_there_when_its_imports_change(self):
        spec = importlib.util.spec_from_file_location("ci_paths", SELECTOR)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        skipped = module.skipped_elsewhere((ROOT / ".github/scripts/run-tests.py").read_text())
        for name, where in skipped.items():
            with self.subTest(module=name):
                self.assertIn(Path(where.split()[0]).stem, PUSH_FILTERED)
                self.assertTrue((ROOT / ".github/workflows" / where.split()[0]).is_file())
        files = module.test_imports(ROOT, ".github/workflows/runtime-image.yml")
        self.assertTrue({"live/compare.py", "crosscheck/comparison.py", "tests/live_loopback/harness.py"} <= set(files))

    def test_a_push_filtered_workflow_selects_with_its_own_push_paths(self):
        # release-ready.cjs reads "no push run" as "nothing to release": a PR selects at least what a push would run.
        for name in PUSH_FILTERED:
            changes = section((ROOT / f".github/workflows/{name}.yml").read_text(), "\n  changes:\n")
            with self.subTest(workflow=name):
                self.assertIn("      - uses: ./.github/actions/ci-paths\n", changes)
                self.assertNotIn("paths:", changes)


class RecordWorkflowTests(unittest.TestCase):
    def test_a_record_a_build_wakes_has_no_concurrency_group(self):
        """#5534: a group holds one pending run and cancels it when a newer one queues, so in a burst of merges
        runtime-image-sbom dropped a build's SBOMs. Only release-ready keeps one: its pending run decides again from
        everything, so the one it replaces loses nothing."""
        woken = [path.name for path in sorted((ROOT / ".github/workflows").glob("*.yml"))
                 if re.search(r"^  workflow_run:", path.read_text(), re.M)]
        self.assertIn("runtime-image-sbom.yml", woken)
        grouped = [name for name in woken
                   if re.search(r"^concurrency:", (ROOT / ".github/workflows" / name).read_text(), re.M)]
        self.assertEqual(grouped, ["release-ready.yml"])


@unittest.skipUnless(shutil.which("jq"), "main-red probes require jq (present on CI runners)")
class MainRedTests(unittest.TestCase):
    """main-red.yml files one agent-finding issue per required check that failed on main (#5295)."""

    SOURCE = (ROOT / ".github/workflows/main-red.yml").read_text()
    REQUIRED = [{"type": "required_status_checks", "parameters": {"required_status_checks": [
        {"context": "quality"}, {"context": "pr-title"}, {"context": "runtime-image-gate"}]}}]

    def file(self, jobs, issues, workflow="quality"):
        """The gh calls the step makes after a failed run with `jobs`, given open agent-finding `issues`."""
        script = textwrap.dedent(self.SOURCE.split("        run: |\n", 1)[1])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rules.json").write_text(json.dumps(self.REQUIRED))
            (root / "jobs.json").write_text(json.dumps({"jobs": jobs}))
            (root / "issues.json").write_text(json.dumps(issues))
            (root / "gh").write_text(textwrap.dedent(f"""\
                #!/usr/bin/env bash
                printf '%s\\037' "$@" >> {root}/calls; printf '\\036' >> {root}/calls
                case "$1 $2" in
                  "api repos/o/r/rules/branches/main") jq "${{@:4}}" {root}/rules.json ;;
                  "api --paginate") jq "${{@:5}}" {root}/jobs.json ;;
                  "issue list") cat {root}/issues.json ;;
                esac
                """))
            (root / "gh").chmod(0o755)
            result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env={
                **os.environ, "PATH": f"{root}:{os.environ['PATH']}", "GH_REPO": "o/r", "RUN_ID": "7", "ATTEMPT": "2",
                "RUN_URL": "https://example.com/run/7", "WORKFLOW": workflow, "HEAD_SHA": "a" * 40,
                "CONCLUSION": "failure"})
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = [call.split("\037")[:-1] for call in (root / "calls").read_text().split("\036")[:-1]]
        return [call for call in calls if call[:2] in (["issue", "create"], ["issue", "comment"])]

    def test_a_failed_required_check_opens_one_issue_and_a_repeat_comments_on_it(self):
        jobs = [{"name": "tests (1/2)", "conclusion": "failure"}, {"name": "quality", "conclusion": "failure"},
                {"name": "lint", "conclusion": "success"}]
        (create,) = self.file(jobs, [{"number": 3, "title": "ci: something else"}])
        self.assertEqual(create[create.index("--title") + 1], "ci: required check `quality` failed on main")
        self.assertEqual(create[create.index("--label") + 1], "agent-finding")
        body = create[create.index("--body") + 1]
        for text in ("a" * 40, "https://example.com/run/7", "`tests (1/2)` (failure)"):
            self.assertIn(text, body)
        self.assertNotIn("`lint`", body)
        (comment,) = self.file(jobs, [{"number": 9, "title": "ci: required check `quality` failed on main"}])
        self.assertEqual(comment[:3], ["issue", "comment", "9"])

    def test_only_required_checks_are_filed_and_a_run_without_its_gate_is_filed_by_workflow(self):
        jobs = [{"name": "image (arm64)", "conclusion": "failure"}, {"name": "runtime-image-gate", "conclusion": "failure"},
                {"name": "changes", "conclusion": "success"}]
        titles = [call[call.index("--title") + 1] for call in self.file(jobs, [], workflow="runtime-image")]
        self.assertEqual(titles, ["ci: required check `runtime-image-gate` failed on main"])
        titles = [call[call.index("--title") + 1] for call in self.file([], [], workflow="ide-web")]
        self.assertEqual(titles, ["ci: required check `ide-web` failed on main"])
        jobs = [{"name": "quality", "conclusion": "success"}, {"name": "deploy", "conclusion": "failure"}]
        self.assertEqual(self.file(jobs, []), [])

    def test_it_watches_every_workflow_that_reports_a_required_check_on_main(self):
        watched = re.search(r"workflows: \[(.*)\]", self.SOURCE)[1].split(", ")
        self.assertEqual(set(watched), {*GATES, "runtime-image"})
        # its check can land on main's head, so release-ready decides again when it ends
        release_ready = (ROOT / ".github/workflows/release-ready.yml").read_text()
        self.assertIn("main-red", re.search(r"workflow_run:.*?\n    workflows: \[(.*?)\]", release_ready, re.S)[1].split(", "))
        for name in watched:
            self.assertTrue((ROOT / f".github/workflows/{name}.yml").read_text().startswith(f"name: {name}\n"))


@unittest.skipUnless(shutil.which("jq"), "CI gate probes require jq (present on CI runners)")
class CiGateTests(unittest.TestCase):
    OUTCOMES = ("success", "failure", "cancelled", "skipped")

    def passes(self, command, needs, always=""):
        result = subprocess.run(
            ["bash", "-e", "-c", command],
            env={**os.environ, "NEEDS": json.dumps(needs), "ALWAYS": always},
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def verdicts(self, command, cases, always=""):
        """The gate's verdict on each NEEDS object from one jq run of the command's own filter, read as `jq -e`
        reads it: pass only when the filter ends on a value other than false or null, without an error."""
        program = command[command.index("'") + 1:command.rindex("'")]
        result = subprocess.run(
            ["jq", "-c", "--arg", "always", always, f"[try ({program}) catch false] | last | . != null and . != false"],
            input="".join(json.dumps(needs) + "\n" for needs in cases), capture_output=True, text=True, check=True,
        )
        return [line == "true" for line in result.stdout.splitlines()]

    def assert_verdicts(self, command, cases, always=""):
        """`cases` is (subtest labels, NEEDS, expected verdict) for every combination; all go through one jq run."""
        found = self.verdicts(command, [needs for _, needs, _ in cases], always)
        self.assertEqual(len(found), len(cases))
        for (labels, _, expected), verdict in zip(cases, found, strict=True):
            with self.subTest(**labels):
                self.assertEqual(verdict, expected)

    def assert_fails_closed(self, command, jobs, always=()):
        """Every selector state and job outcome: pass only on a clean selector with each job as it selected."""
        cases = []
        for changed, selector_result, results in itertools.product(
            ("true", "false", "", "invalid"), self.OUTCOMES,
            itertools.product(self.OUTCOMES, repeat=len(jobs) + len(always)),
        ):
            needs = {"changes": {"result": selector_result, "outputs": {"changed": changed}}}
            needs.update({job: {"result": result} for job, result in zip(jobs + always, results, strict=True)})
            selected, unconditional = results[:len(jobs)], results[len(jobs):]
            expected = selector_result == "success" and all(r == "success" for r in unconditional) and (
                (changed == "true" and all(r == "success" for r in selected))
                or (changed == "false" and all(r == "skipped" for r in selected))
            )
            cases.append((dict(changed=changed, selector=selector_result, results=results, always=always), needs,
                          expected))
        self.assert_verdicts(command, cases, " ".join(always))

    def test_the_shared_gate_fails_closed_for_failed_cancelled_or_unexpectedly_skipped_jobs(self):
        command = textwrap.dedent(GATE.read_text().split("      run: |\n", 1)[1])
        self.assert_fails_closed(command, ("build",))
        self.assert_fails_closed(command, ("tests",), ("skill-names",))
        selector = {"result": "success", "outputs": {"changed": "true"}}
        # A few cases through the verbatim `bash -e` command, so its quoting and `jq -e` exit status stay tested.
        for needs, always, expected in (
            ({"changes": selector, "build": {"result": "success"}, "agent": {"result": "skipped"}}, "", False),
            ({"changes": selector, "tests": {"result": "success"}}, "skill-names", False),  # a named job not needed
            ({"changes": selector, "image": {"result": "success"}, "replay-image": {"result": "failure"}}, " image\n",
             False),
            ({"changes": selector, "tests": {"result": "success"}, "skill-names": {"result": "success"}},
             "skill-names", True),
        ):
            with self.subTest(needs=needs, always=always):
                self.assertEqual(self.passes(command, needs, always), expected)

    def test_the_runtime_image_gate_requires_each_selected_image_and_skips_each_unselected_one(self):
        source = (ROOT / ".github/workflows/runtime-image.yml").read_text()
        command = textwrap.dedent(source.split("\n  gate:\n", 1)[1].split("        run: |\n", 1)[1])
        images = {"replay": ("replay-image", "replay-manifest"), "execution": ("image", "manifest")}
        cases = []
        for replay, execution, selector_result in itertools.product(
            ("true", "false", "invalid"), ("true", "false", ""), ("success", "failure")
        ):
            for results in itertools.product(self.OUTCOMES, repeat=4):
                needs = {"changes": {"result": selector_result, "outputs": {"replay": replay, "execution": execution}}}
                jobs = dict(zip((*images["replay"], *images["execution"]), results, strict=True))
                needs.update({job: {"result": result} for job, result in jobs.items()})

                def selected(changed, names):
                    return ((changed == "true" and all(jobs[name] == "success" for name in names))
                            or (changed == "false" and all(jobs[name] == "skipped" for name in names)))
                expected = (selector_result == "success" and selected(replay, images["replay"])
                            and selected(execution, images["execution"]))
                cases.append((dict(replay=replay, execution=execution, selector=selector_result, results=results),
                              needs, expected))
        self.assert_verdicts(command, cases)
        selector = {"result": "success", "outputs": {"replay": "true", "execution": "false"}}
        for manifest, expected in (("success", True), ("cancelled", False)):
            needs = {"changes": selector, "replay-image": {"result": "success"}, "replay-manifest": {"result": manifest},
                     "image": {"result": "skipped"}, "manifest": {"result": "skipped"}}
            with self.subTest(verbatim=manifest):
                self.assertEqual(self.passes(command, needs), expected)


class ReplayHistory(unittest.TestCase):
    """A Git history of replay inputs, with .github/scripts/replay-changed.py loaded as `selector`."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("replay_changed", ROOT / ".github/scripts/replay-changed.py")
        self.selector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.selector)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.base = self.commit("README.md")
        self.built = self.commit("engine/run.py")
        self.other = self.commit("engine/paper.py")
        cwd = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, cwd)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name} {len(list(self.repo.rglob('*')))}\n")
        self.git("add", ".")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", name)
        return self.git("rev-parse", "HEAD")


class ReplaySelectorTests(ReplayHistory):
    """.github/scripts/replay-changed.py: a push compares with the revision the current replay image was built from."""

    def select(self, event, base="", built=None):
        self.selector.built_from = lambda image: built
        return self.selector.changed(event, ["engine/run.py"], base, "registry.example/name:main")

    def test_a_push_builds_only_when_a_replay_input_differs_from_the_image_build(self):
        self.assertFalse(self.select("push", built=self.built))  # only engine/paper.py changed since that build
        self.commit("engine/run.py")
        self.assertTrue(self.select("push", built=self.built))
        self.assertTrue(self.select("push", built=None))  # no readable image: build
        self.assertTrue(self.select("push", built="f" * 40))  # a revision this history lacks: build

    def test_a_release_or_dev_pin_selects_no_build_and_a_dependency_pin_does(self):
        def write(version, pinned="1.0", dev="1.0"):
            (self.repo / "pyproject.toml").write_text(
                f'[project]\nname = "trade-research"\nversion = "{version}"\ndependencies = ["a"]\n\n'
                f'[dependency-groups]\ndev = ["d=={dev}"]\n')
            (self.repo / "uv.lock").write_text(
                f'version = 1\n\n[[package]]\nname = "a"\nversion = "{pinned}"\n\n'
                f'[[package]]\nname = "d"\nversion = "{dev}"\n\n'
                f'[[package]]\nname = "trade-research"\nversion = "{version}"\n'
                'source = { editable = "." }\ndependencies = [{ name = "a" }]\n\n'
                '[package.dev-dependencies]\ndev = [{ name = "d" }]\n')
            self.git("add", ".")
            self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", version)
            return self.git("rev-parse", "HEAD")
        built = write("0.2.0")
        self.selector.built_from = lambda image: built
        def select():
            return self.selector.changed("push", ["pyproject.toml", "uv.lock"], "", "registry.example/name:main")
        write("0.3.0")
        self.assertFalse(select(), "dependency_lock_sha256 leaves out the project's own version")
        write("0.3.0", dev="2.0")
        self.assertFalse(select(), "no image installs the dev group")
        write("0.3.0", pinned="1.1")
        self.assertTrue(select(), "a dependency pin is a replay input")

    def test_a_change_only_to_the_build_backend_selects_no_build(self):
        def write(modules, dependencies='["a"]'):
            (self.repo / "pyproject.toml").write_text(
                f'[project]\nname = "trade-research"\nversion = "0.2.0"\ndependencies = {dependencies}\n\n'
                f'[build-system]\nrequires = ["uv_build>=0.12.1,<0.14"]\nbuild-backend = "uv_build"\n\n'
                f'[tool.uv.build-backend]\nmodule-name = {modules}\n')
            self.git("add", ".")
            self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", modules)
            return self.git("rev-parse", "HEAD")
        built = write('["cli", "engine"]')
        self.selector.built_from = lambda image: built
        def select():
            return self.selector.changed("push", ["pyproject.toml", "uv.lock"], "", "registry.example/name:main")
        write('["cli", "engine", "shared"]')
        self.assertFalse(select(), "the image installs with --no-install-project and never builds the package")
        write('["cli", "engine", "shared"]', dependencies='["a", "b"]')
        self.assertTrue(select(), "a declared dependency is a replay input")

    def test_a_pull_request_compares_with_its_base_and_other_events_build(self):
        self.assertFalse(self.select("pull_request", base=self.built))
        self.assertTrue(self.select("pull_request", base=self.base))
        self.assertTrue(self.select("workflow_dispatch"))
        with self.assertRaises(ValueError):
            self.select("pull_request")


class ReplayRecordTests(ReplayHistory):
    """.github/scripts/replay-record.py: the replay image a main commit pairs with in release-ready's record."""

    IMAGE = "ghcr.io/qoeop/trade-runtime"

    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("replay_record", ROOT / ".github/scripts/replay-record.py")
        self.record = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.record)
        self.record.selector.replay_paths = lambda: ["engine/run.py"]
        self.tags = {}
        self.record.index = lambda image, tag: self.tags[tag]
        self.record.time = unittest.mock.Mock()  # no waits between reads of main

    def pair(self, base):
        return self.record.paired(self.IMAGE, base)

    def test_a_commit_that_builds_none_pairs_with_main_while_main_holds_its_content(self):
        main = "sha256:" + "a" * 64
        # main kept an older build's digest and label across a same-content rebuild of self.built (#4582).
        self.tags[f"sha-{self.built}"] = ("sha256:" + "b" * 64, self.built, "same")
        self.tags["main"] = (main, self.base, "same")
        self.assertEqual(self.pair(self.built), f"{self.IMAGE}@{main}")  # only engine/paper.py changed since
        self.tags["main"] = (main, "c" * 40, "later")  # a later build of other inputs moved main since
        self.assertIsNone(self.pair(self.built))
        self.assertEqual(self.record.time.sleep.call_count, self.record.READS - 1)
        # The build of `base` moves main after main-built: main still served at its old content is read again.
        reads = iter([("sha256:" + "c" * 64, "c" * 40, "older"), (main, self.base, "same")])
        self.record.index = lambda image, tag: next(reads) if tag == "main" else self.tags[tag]
        self.assertEqual(self.pair(self.built), f"{self.IMAGE}@{main}")

    def test_the_revision_compared_must_build_this_content(self):
        self.tags["main"] = ("sha256:" + "a" * 64, self.base, "same")
        self.tags[f"sha-{self.built}"] = ("sha256:" + "b" * 64, self.base, "same")
        with self.assertRaisesRegex(ValueError, "was built from"):
            self.pair(self.built)
        self.commit("engine/run.py")
        for base in (self.built, "", "f" * 40):
            with self.subTest(base=base), self.assertRaises((ValueError, RuntimeError)):
                self.pair(base)

    def test_the_selector_passes_on_the_revision_it_compared_only_when_it_builds_none(self):
        output = self.repo / "output"
        for built, expected in ((self.built, f"changed=false\nbase={self.built}\n"), (None, "changed=true\nbase=\n")):
            output.write_text("")
            self.selector.built_from = lambda image, built=built: built
            self.selector.replay_paths = lambda: ["engine/run.py"]
            with unittest.mock.patch.dict(os.environ, {"CI_EVENT_NAME": "push", "CI_REPLAY_IMAGE": "r/n:main-built",
                                                       "GITHUB_OUTPUT": str(output)}):
                self.selector.main()
            self.assertEqual(output.read_text(), expected)
        # A label unreadable once rebuilds: a second read could compare with a revision the record never names.
        reads = iter([None, self.built])
        self.selector.built_from = lambda image: next(reads)
        output.write_text("")
        with unittest.mock.patch.dict(os.environ, {"CI_EVENT_NAME": "push", "CI_REPLAY_IMAGE": "r/n:main-built",
                                                   "GITHUB_OUTPUT": str(output)}):
            self.selector.main()
        self.assertEqual(output.read_text(), "changed=true\nbase=\n")

    def test_an_index_reads_its_digest_label_and_content_without_the_label(self):
        spec = importlib.util.spec_from_file_location("replay_record_index", ROOT / ".github/scripts/replay-record.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        def config(revision, layer="l"):
            return {"architecture": "amd64", "os": "linux", "rootfs": {"diff_ids": [layer]}, "created": revision,
                    "config": {"Labels": {"org.opencontainers.image.revision": revision}}}
        index = json.dumps({"mediaType": "application/vnd.oci.image.index.v1+json", "manifests": [
            {"digest": "sha256:amd", "platform": {"architecture": "amd64"}},
            {"digest": "sha256:arm", "platform": {"architecture": "arm64"}}]}).encode()
        blobs = {}

        class Response(io.BytesIO):
            def __init__(self, body, headers=None):
                super().__init__(body)
                self.headers = headers or {}

        def serve(url, token=None, accept=None):
            path = url.split("/v2/qoeop/trade-runtime/", 1)[-1]
            if path.startswith("manifests/sha256:"):
                return Response(json.dumps({"config": {"digest": path.split("/")[-1].replace("sha256:", "cfg-")}}).encode())
            if path.startswith("blobs/"):
                return Response(json.dumps(blobs[path.split("/")[-1]]).encode())
            return Response(index, {"Docker-Content-Digest": blobs.get("announced")})
        module._open = serve
        module.urlopen = lambda url, timeout: Response(b'{"token": "t"}')
        blobs.update({"cfg-amd": config("a" * 40), "cfg-arm": config("a" * 40)})
        digest, revision, content = module.index("ghcr.io/qoeop/trade-runtime", "main")
        self.assertEqual(digest, "sha256:" + hashlib.sha256(index).hexdigest())
        self.assertEqual(revision, "a" * 40)
        blobs.update({"cfg-amd": config("b" * 40), "cfg-arm": config("b" * 40)})
        self.assertEqual(module.index("ghcr.io/qoeop/trade-runtime", "main")[2], content,
                         "a build that differs only in its revision label holds the same content")
        blobs["cfg-arm"] = config("b" * 40, layer="other")
        self.assertNotEqual(module.index("ghcr.io/qoeop/trade-runtime", "main")[2], content)
        blobs["announced"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(ValueError, "announced"):
            module.index("ghcr.io/qoeop/trade-runtime", "main")

    def test_main_writes_the_record_release_ready_reads(self):
        self.tags["main"] = ("sha256:" + "a" * 64, self.base, "same")
        self.tags[f"sha-{self.built}"] = ("sha256:" + "b" * 64, self.built, "same")
        with unittest.mock.patch.dict(os.environ, {"IMAGE": self.IMAGE, "BASE": self.built}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.record.main()
        self.assertEqual(json.loads((self.repo / "release.json").read_text()),
                         {"revision": self.other, "replay": f"{self.IMAGE}@sha256:{'a' * 64}"})

    def test_the_workflow_records_each_main_push_under_the_name_release_ready_reads(self):
        workflow = (ROOT / ".github/workflows/runtime-image.yml").read_text()
        for job in ("changes", "replay-manifest"):
            with self.subTest(job=job):
                self.assertIn("name: replay-image-amd64-${{ github.run_attempt }}", section(workflow, f"\n  {job}:\n"))
        self.assertIn("steps.replay.outputs.changed == 'false'", section(workflow, "\n  changes:\n"))
        self.assertIn('export PAIR_RECORD="$PWD/release.json"', section(workflow, "\n  replay-manifest:\n"))
        self.assertIn("'replay-image'", (ROOT / ".github/scripts/release-ready.cjs").read_text())


class PublishPlatformImageTests(unittest.TestCase):
    """publish-platform-image.sh reads back the manifest it pushed; ghcr may serve it a moment late."""

    def publish(self, misses: int) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as directory:
            bin_ = Path(directory)
            manifest = json.dumps({"manifests": [{"platform": {"os": "linux", "architecture": arch}}
                                                 for arch in ("arm64", "amd64")]})
            (bin_ / "docker").write_text(textwrap.dedent(f"""\
                #!/usr/bin/env bash
                [ "$3" = create ] && exit 0
                count=$(($(cat "{bin_}/reads" 2>/dev/null || echo 0) + 1)); echo "$count" > "{bin_}/reads"
                if [ "$count" -le {misses} ]; then echo "ERROR: not found" >&2; exit 1; fi
                echo '{manifest}'
                """))
            (bin_ / "sleep").write_text("#!/usr/bin/env bash\n")
            for name in ("docker", "sleep"):
                (bin_ / name).chmod(0o755)
            return subprocess.run(["bash", str(ROOT / ".github/scripts/publish-platform-image.sh"), "ghcr.io/o/i",
                                   "abc", ""], env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"},
                                  capture_output=True, text=True)

    def test_a_manifest_served_late_is_read_back_and_one_never_served_fails_with_a_message(self):
        late = self.publish(misses=2)
        self.assertEqual(late.returncode, 0, late.stderr)
        self.assertIn("Published native arm64 and amd64 manifest", late.stdout)
        never = self.publish(misses=99)
        self.assertNotEqual(never.returncode, 0)
        self.assertIn("served no manifest after 5 reads", never.stderr)
        self.assertNotIn("JSONDecodeError", never.stderr)

    def test_a_rerun_leaves_an_index_whose_amd64_image_a_channel_admits(self):
        # #5029: a workstation finds its CPU's image of the admitted amd64 digest in the sha-REV index.
        for case, (read, log, fetch, creates, status) in {
            "admitted": ("", "c0ffee", 0, False, 0),
            "not admitted": ("", "", 0, True, 0),
            "channels unreadable": ("", "", 1, False, 1),
            "no index yet": ("ERROR: not found", "c0ffee", 0, True, 0),
            "index unreadable": ("ERROR: 502 Bad Gateway", "c0ffee", 0, False, 1),
        }.items():
            with tempfile.TemporaryDirectory() as directory:
                bin_ = Path(directory)
                manifest = json.dumps({"manifests": [{"platform": {"os": "linux", "architecture": arch},
                                                      "digest": f"sha256:{arch}"} for arch in ("arm64", "amd64")]})
                (bin_ / "docker").write_text(textwrap.dedent(f"""\
                    #!/usr/bin/env bash
                    [ "$3" = create ] && {{ touch "{bin_}/created"; exit 0; }}
                    if [ -n "{read}" ] && [ ! -e "{bin_}/created" ]; then echo "{read}" >&2; exit 1; fi
                    echo '{manifest}'
                    """))
                (bin_ / "git").write_text(textwrap.dedent(f"""\
                    #!/usr/bin/env bash
                    echo "$*" >> "{bin_}/git"
                    [ "$1" = fetch ] && exit {fetch}
                    echo "{log}"
                    """))
                for program in ("docker", "git"):
                    (bin_ / program).chmod(0o755)
                result = subprocess.run(["bash", str(ROOT / ".github/scripts/publish-platform-image.sh"),
                                         "ghcr.io/o/trade-ide", "abc", ""],
                                        env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}",
                                             "GITHUB_REPOSITORY": "o/r"}, capture_output=True, text=True)
                with self.subTest(case):
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual((bin_ / "created").exists(), creates)
                    if fetch == 0 and not read:
                        self.assertIn("-S ghcr.io/o/trade-ide@sha256:amd64 refs/channels/deploy-ready "
                                      "refs/channels/main-ready -- release.json", (bin_ / "git").read_text())

    def test_the_replay_main_moves_only_to_a_later_build_of_a_different_image(self):
        def config(revision, layer):
            return {"architecture": "amd64", "os": "linux", "rootfs": {"diff_ids": [layer]},
                    "config": {"Env": ["A=1"], "Labels": {"org.opencontainers.image.revision": revision}}}
        # (image, layer built, the revision `main-built` names, main moves, main-built moves); `main` is "old" with l1
        cases = {
            "same image": ("trade-runtime", "l1", "old", False, True),
            "different image": ("trade-runtime", "l2", "old", True, True),
            "a later build published first (a revert)": ("trade-runtime", "l2", "later", False, False),
            "an IDE image": ("trade-ide", "l1", None, True, False),
        }
        for case, (name, layer, last, moves, marks) in cases.items():
            with tempfile.TemporaryDirectory() as directory:
                bin_ = Path(directory)
                (bin_ / "main.json").write_text(json.dumps({arch: config("old", "l1")
                                                            for arch in ("linux/amd64", "linux/arm64")}))
                if last:
                    (bin_ / "main-built.json").write_text(json.dumps({"linux/amd64": config(last, "l1")}))
                (bin_ / "built.json").write_text(json.dumps(config("new", layer)))
                manifest = json.dumps({"manifests": [{"platform": {"os": "linux", "architecture": arch}}
                                                     for arch in ("arm64", "amd64")]})
                (bin_ / "docker").write_text(textwrap.dedent(f"""\
                    #!/usr/bin/env bash
                    [ "$3" = create ] && {{ echo "$*" > "{bin_}/created"; exit 0; }}
                    case "${{@: -1}}" in
                      *:main) cat "{bin_}/main.json";;
                      *:main-built) cat "{bin_}/main-built.json";;
                      *-amd64|*-arm64) cat "{bin_}/built.json";;
                      *) echo '{manifest}';;
                    esac
                    """))
                (bin_ / "gh").write_text('#!/usr/bin/env bash\ncase "$2" in *later...new) echo behind;; '
                                         '*) echo ahead;; esac\n')
                for program in ("docker", "gh"):
                    (bin_ / program).chmod(0o755)
                result = subprocess.run(["bash", str(ROOT / ".github/scripts/publish-platform-image.sh"),
                                         f"ghcr.io/o/{name}", "new", "main"],
                                        env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}",
                                             "GITHUB_REPOSITORY": "o/r"}, capture_output=True, text=True)
                with self.subTest(case):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    created = (bin_ / "created").read_text().split()
                    self.assertEqual(f"ghcr.io/o/{name}:main" in created, moves)
                    self.assertEqual(f"ghcr.io/o/{name}:main-built" in created, marks)

    def test_a_main_replay_build_records_the_index_main_names_once_it_holds_this_content(self):
        def config(revision, layer):
            return {"architecture": "amd64", "os": "linux", "rootfs": {"diff_ids": [layer]},
                    "config": {"Labels": {"org.opencontainers.image.revision": revision}}}
        old = json.dumps({"manifests": [{"platform": {"os": "linux", "architecture": a}, "digest": f"sha256:old-{a}"}
                                        for a in ("arm64", "amd64")]})
        new = old.replace("old-", "new-")
        digest = {raw: "sha256:" + hashlib.sha256(raw.encode()).hexdigest() for raw in (old, new)}
        # (layer built, the revision `main-built` names, main moves after the judgement, ghcr serves the moved main
        # late, the expected pair)
        cases = {
            "same image: main keeps its index": ("l1", "old", False, False, digest[old]),
            "different image: main moves to this build": ("l2", "old", False, False, digest[new]),
            "different image, its main served late": ("l2", "old", False, True, digest[new]),
            "an older build finishing last": ("l2", "later", False, False, None),
            "same image, but a later build moved main meanwhile": ("l1", "old", True, False, None),
        }
        for case, (layer, last, moved, late, expected) in cases.items():
            with tempfile.TemporaryDirectory() as directory:
                bin_ = Path(directory)
                (bin_ / "main.json").write_text(json.dumps({a: config("old", "l1") for a in ("linux/amd64", "linux/arm64")}))
                (bin_ / "main-built.json").write_text(json.dumps({"linux/amd64": config(last, "l1")}))
                (bin_ / "built.json").write_text(json.dumps(config("new", layer)))
                (bin_ / "main.raw").write_text(old)
                (bin_ / "reads").write_text("0")
                (bin_ / "docker").write_text(textwrap.dedent(f"""\
                    #!/usr/bin/env bash
                    if [ "$3" = create ]; then
                      printf '%s' '{new}' > "{bin_}/sha.raw"
                      case " $* " in *" ghcr.io/o/trade-runtime:main "*)
                        printf '%s' '{new}' > "{bin_}/main.raw"; [ {str(late).lower()} = false ] || touch "{bin_}/late";;
                      esac
                      exit 0
                    fi
                    ref="${{@: -1}}"
                    if [ "$4" = --raw ]; then
                      case "$ref" in
                        *:main) reads=$(($(cat "{bin_}/reads") + 1)); echo "$reads" > "{bin_}/reads"
                                if [ {str(moved).lower()} = true ] && [ "$reads" -gt 1 ]; then printf later
                                elif [ -e "{bin_}/late" ]; then rm "{bin_}/late"; printf '%s' '{old}'
                                else cat "{bin_}/main.raw"; fi;;
                        *:sha-new) [ -e "{bin_}/sha.raw" ] || {{ echo "ERROR: not found" >&2; exit 1; }}; cat "{bin_}/sha.raw";;
                      esac
                      exit 0
                    fi
                    case "$ref" in
                      *:main) cat "{bin_}/main.json";;
                      *:main-built) cat "{bin_}/main-built.json";;
                      *-amd64|*-arm64) cat "{bin_}/built.json";;
                    esac
                    """))
                (bin_ / "gh").write_text('#!/usr/bin/env bash\ncase "$2" in *later...new) echo behind;; '
                                         '*) echo ahead;; esac\n')
                (bin_ / "sleep").write_text("#!/usr/bin/env bash\n")
                for program in ("docker", "gh", "sleep"):
                    (bin_ / program).chmod(0o755)
                record = bin_ / "release.json"
                result = subprocess.run(["bash", str(ROOT / ".github/scripts/publish-platform-image.sh"),
                                         "ghcr.io/o/trade-runtime", "new", "main"],
                                        env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}",
                                             "GITHUB_REPOSITORY": "o/r", "PAIR_RECORD": str(record)},
                                        capture_output=True, text=True)
                with self.subTest(case):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(record.read_text()), {
                        "revision": "new", "replay": expected and f"ghcr.io/o/trade-runtime@{expected}"})

    def test_a_pair_record_is_written_only_for_the_replay_images_main_build(self):
        for argv in (["ghcr.io/o/trade-ide", "abc", "main"], ["ghcr.io/o/trade-runtime", "abc", "exec-main", "exec-"],
                     ["ghcr.io/o/trade-runtime", "abc", "pr-1"]):
            result = subprocess.run(["bash", str(ROOT / ".github/scripts/publish-platform-image.sh"), *argv],
                                    env={**os.environ, "PAIR_RECORD": "/nonexistent/release.json"},
                                    capture_output=True, text=True)
            with self.subTest(argv=argv):
                self.assertEqual(result.returncode, 1)
                self.assertIn("PAIR_RECORD is for the replay image's main build only", result.stderr)
