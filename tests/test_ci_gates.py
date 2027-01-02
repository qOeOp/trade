"""Exercise the actual path selector and gate commands at their failure boundaries."""

import contextlib
import datetime
import hashlib
import http.client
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

from tests.helpers import RepositoryCase, load_script, tempdir
from tests.live_loopback.harness import test_ids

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


class CiPathsTests(RepositoryCase):
    def setUp(self):
        super().setUp()
        self.git("commit", "--allow-empty", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")

    def commit_files(self, *names):
        return self.commit(dict.fromkeys(names, "changed\n"))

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
        self.base = self.git("rev-parse", "HEAD")
        self.commit({"engine/run.py": None})
        self.assertEqual(self.select("engine/**/*.py"), (0, "changed=true\n"))

    def test_paths_after_the_first_300_files_are_not_lost(self):
        self.commit_files(*(f"aaa/{n:03}.txt" for n in range(350)), "docs/last.md")
        self.assertEqual(self.select("docs/**"), (0, "changed=true\n"))

    def test_only_a_change_inside_the_left_out_trees_skips_the_tests(self):
        self.commit_files("docs/plans/note.md", ".agents/evals/skill/case/prompt.md")
        self.assertEqual(self.select(TESTED), (0, "changed=false\n"))
        for name in ("new/file.txt", ".agents/skills/skill/SKILL.md", "docs.py", ".github/workflows/quality.yml"):
            with self.subTest(name=name):
                self.base = self.git("rev-parse", "HEAD")
                self.commit_files(name)
                self.assertEqual(self.select(TESTED), (0, "changed=true\n"))

    def test_code_moved_into_a_left_out_tree_runs_the_tests(self):
        self.base = self.commit_files("engine/run.py")
        self.commit({"engine/run.py": None, "docs/run.py": "changed\n"})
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
        self.base = self.git("rev-parse", "HEAD")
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
        self.commit(sources)
        reference = "owner/repo/.github/workflows/web.yml@refs/pull/1/merge"
        for changed, expected in (("shared/clock.py", "true"), ("live/__init__.py", "true"),
                                  ("unused/other.py", "false"), ("unused/__init__.py", "false")):
            self.base = self.git("rev-parse", "HEAD")
            self.commit_files(changed)
            with self.subTest(changed=changed):
                self.assertEqual(self.select("", workflow=reference), (0, f"changed={expected}\n"))
        (self.repo / ".github/scripts/run-tests.py").write_text('SKIPPED_ELSEWHERE = {"tests.web.gone": "web.yml (x)"}\n')
        code, output = self.select("", workflow=reference)
        self.assertNotEqual(code, 0)
        self.assertEqual(output, "")

    def test_an_inline_comment_is_not_part_of_a_push_path(self):
        module = load_script(".github/scripts/ci-paths.py")
        source = ("on:\n  push:\n    paths:\n      - web/**  # the page\n      - '!web/README.md'  # not it\n"
                  "      - \"a b/**\"\n      - docs/**\t# a tab\n")
        self.assertEqual(module.push_paths(source), ["web/**", "!web/README.md", "a b/**", "docs/**"])

    def test_push_and_dispatch_run_without_a_pr_diff(self):
        for event in ("push", "workflow_dispatch"):
            self.assertEqual(self.select("", base="", event=event), (0, "changed=true\n"))

    def test_a_push_inside_the_left_out_trees_alone_skips_the_tests(self):
        self.commit_files("docs/plans/note.md")
        self.assertEqual(self.select(TESTED, event="push"), (0, "changed=false\n"))
        unrelated = self.git("commit-tree", "HEAD^{tree}", "-m", "no ancestor")
        for base in ("", "0" * 40, unrelated):
            with self.subTest(base=base):
                self.assertEqual(self.select(TESTED, base=base, event="push"), (0, "changed=true\n"))
        self.commit_files("engine/run.py", "docs/more.md")
        self.assertEqual(self.select(TESTED, event="push"), (0, "changed=true\n"))


class ConflictMarkerTests(RepositoryCase):
    def test_markers_are_found_and_a_lone_divider_outside_a_block_is_not(self):
        module = load_script(".github/scripts/conflict-markers.py")
        text = "a\n=======\n<<<<<<< HEAD\nb\n||||||| parent of 1\nc\n=======\nd\n>>>>>>> 2\n=======\n"
        self.assertEqual(module.markers(text), [3, 5, 7, 9])
        self.assertEqual(module.markers("<<<<<<<< not one\n=======\n"), [])

    def test_the_gate_fails_only_on_a_tracked_file_with_a_marker(self):
        self.commit({"clean.txt": "a\n=======\n"})
        (self.repo / "untracked.txt").write_text("<<<<<<< HEAD\n", encoding="utf-8")

        def gate():
            return subprocess.run([sys.executable, str(ROOT / ".github/scripts/conflict-markers.py")], cwd=self.repo,
                                  capture_output=True, text=True)

        done = gate()
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        (self.repo / "clean.txt").write_text("<<<<<<< HEAD\na\n=======\nb\n>>>>>>> 2\n", encoding="utf-8")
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
        module = load_script(".github/scripts/run-tests.py")
        names = [f"m{index}" for index in range(7)]
        for n in (1, 2, 3):
            parts = [module.part(names, k, n) for k in range(1, n + 1)]
            self.assertEqual(sorted(itertools.chain(*parts)), names, n)
        self.assertEqual(module.part(names, 1, 2), ["m0", "m3", "m4"], "the slowest pair's slower module goes to part 1 only once")

    def test_a_test_no_run_would_find_is_refused_by_name(self):
        module = load_script(".github/scripts/run-tests.py")
        tests = tempdir(self.addCleanup) / "tests"
        for name in ("__init__.py", "test_a.py", "kept/__init__.py", "kept/test_b.py", "kept/fixtures/helper.py"):
            (tests / name).parent.mkdir(parents=True, exist_ok=True)
            (tests / name).touch()
        self.assertEqual(sorted(module.modules(tests)), ["tests.kept.test_b", "tests.test_a"])
        (tests / "kept/fixtures/test_c.py").touch()
        with self.assertRaisesRegex(SystemExit, "kept/fixtures/test_c.py"):
            module.modules(tests)

    def test_each_test_quality_leaves_to_a_workflow_runs_there_when_its_imports_change(self):
        module = load_script(".github/scripts/ci-paths.py")
        skipped = module.skipped_elsewhere((ROOT / ".github/scripts/run-tests.py").read_text())
        for name, where in skipped.items():
            with self.subTest(module=name):
                self.assertIn(Path(where.split()[0]).stem, PUSH_FILTERED)
                self.assertTrue((ROOT / ".github/workflows" / where.split()[0]).is_file())
        files = module.test_imports(ROOT, ".github/workflows/runtime-image.yml")
        self.assertLessEqual({name.rsplit(".", 2)[0].replace(".", "/") + ".py" for name in test_ids(redis=True)}, set(files))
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

    def file(self, jobs, issues, workflow="quality", conclusion="failure", said="[]"):
        """The gh calls the step makes after a failed run with `jobs`, given open agent-finding `issues`; `said`: the
        annotations of each cancelled job, "" when they cannot be read."""
        script = textwrap.dedent(self.SOURCE.split("        run: |\n", 1)[1])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rules.json").write_text(json.dumps(self.REQUIRED))
            (root / "jobs.json").write_text(json.dumps({"jobs": jobs}))
            (root / "issues.json").write_text(json.dumps(issues))
            (root / "said.json").write_text(said)
            (root / "gh").write_text(textwrap.dedent(f"""\
                #!/usr/bin/env bash
                printf '%s\\037' "$@" >> {root}/calls; printf '\\036' >> {root}/calls
                case "$1 $2" in
                  "api repos/o/r/rules/branches/main") jq "${{@:4}}" {root}/rules.json ;;
                  "api --paginate") jq "${{@:5}}" {root}/jobs.json ;;
                  "issue list") cat {root}/issues.json ;;
                  api*annotations) [ -s {root}/said.json ] && jq "${{@:4}}" {root}/said.json ;;
                esac
                """))
            (root / "gh").chmod(0o755)
            result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env={
                **os.environ, "PATH": f"{root}:{os.environ['PATH']}", "GH_REPO": "o/r", "RUN_ID": "7", "ATTEMPT": "2",
                "RUN_URL": "https://example.com/run/7", "WORKFLOW": workflow, "HEAD_SHA": "a" * 40,
                "CONCLUSION": conclusion})
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = [call.split("\037")[:-1] for call in (root / "calls").read_text().split("\036")[:-1]]
        return [call for call in calls if call[:2] in (["issue", "create"], ["issue", "comment"])]

    def test_a_cancelled_run_opens_none_unless_a_job_of_it_failed_or_timed_out(self):
        """#6852: runs the owner cancelled, whose gate job fails all the same. GitHub calls a timed-out job, and
        its run, `cancelled` too: only the job's annotation says it (job 163848777520)."""
        stopped = [{"id": 5, "name": "tests (1/2)", "conclusion": "cancelled"},
                   {"id": 6, "name": "quality", "conclusion": "failure"}]
        by_hand, timeout = ([{"message": text}] for text in (
            "The run was canceled by @owner.", "The job has exceeded the maximum execution time of 25m0s"))
        for label, jobs, said, filed in (
                ("by hand", stopped, json.dumps(by_hand), 0), ("before a runner took it", stopped, "[]", 0),
                ("before its gate", stopped[:1], json.dumps(by_hand), 0),
                ("timed out", stopped, json.dumps(timeout), 1), ("annotations unread", stopped, "", 1),
                ("a job failed first", [*stopped, {"id": 7, "name": "skill-names", "conclusion": "failure"}],
                 json.dumps(by_hand), 1)):
            with self.subTest(label):
                self.assertEqual(len(self.file(jobs, [], conclusion="cancelled", said=said)), filed)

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


class ReplayScriptCase(RepositoryCase):
    """The replay image scripts read the repository they run in."""

    def setUp(self):
        super().setUp()
        self.enterContext(contextlib.chdir(self.repo))
        self.enterContext(unittest.mock.patch.dict(os.environ, GITHUB_REF_NAME="main", GITHUB_BASE_REF=""))  # this run's are not it

    def change(self, name):
        return self.commit({name: f"{name} {len(list(self.repo.rglob('*')))}\n"})


class ReplaySelectorTests(ReplayScriptCase):
    """.github/scripts/replay-changed.py: a push compares with the revision the current replay image was built from."""

    def setUp(self):
        super().setUp()
        self.selector = load_script(".github/scripts/replay-changed.py")
        self.base = self.change("README.md")
        self.built = self.change("engine/run.py")
        self.other = self.change("engine/paper.py")

    def select(self, event, base="", built=None):
        self.selector.built_from = lambda image: built
        return self.selector.changed(event, ["engine/run.py"], base, "registry.example/name:main")

    def test_a_push_builds_only_when_a_replay_input_differs_from_the_image_build(self):
        self.assertFalse(self.select("push", built=self.built))  # only engine/paper.py changed since that build
        self.change("engine/run.py")
        self.assertTrue(self.select("push", built=self.built))
        self.assertTrue(self.select("push", built=None))  # no readable image: build
        self.assertTrue(self.select("push", built="f" * 40))  # a revision this history lacks: build

    def test_a_release_or_dev_pin_selects_no_build_and_a_dependency_pin_does(self):
        def write(version, pinned="1.0", dev="1.0"):
            return self.commit({
                "pyproject.toml": f'[project]\nname = "trade-research"\nversion = "{version}"\ndependencies = ["a"]\n\n'
                                  f'[dependency-groups]\ndev = ["d=={dev}"]\n',
                "uv.lock": f'version = 1\n\n[[package]]\nname = "a"\nversion = "{pinned}"\n\n'
                           f'[[package]]\nname = "d"\nversion = "{dev}"\n\n'
                           f'[[package]]\nname = "trade-research"\nversion = "{version}"\n'
                           'source = { editable = "." }\ndependencies = [{ name = "a" }]\n\n'
                           '[package.dev-dependencies]\ndev = [{ name = "d" }]\n'})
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
            return self.commit({"pyproject.toml": (
                f'[project]\nname = "trade-research"\nversion = "0.2.0"\ndependencies = {dependencies}\n\n'
                f'[build-system]\nrequires = ["uv_build>=0.12.1,<0.14"]\nbuild-backend = "uv_build"\n\n'
                f'[tool.uv.build-backend]\nmodule-name = {modules}\n')})
        built = write('["cli", "engine"]')
        self.selector.built_from = lambda image: built
        def select():
            return self.selector.changed("push", ["pyproject.toml", "uv.lock"], "", "registry.example/name:main")
        write('["cli", "engine", "shared"]')
        self.assertFalse(select(), "the image installs with --no-install-project and never builds the package")
        write('["cli", "engine", "shared"]', dependencies='["a", "b"]')
        self.assertTrue(select(), "a declared dependency is a replay input")
        self.commit({"pyproject.toml": "[project\n"})
        self.assertTrue(select(), "a file that cannot be read is a changed one")

    def test_a_pull_request_compares_with_its_base_and_other_events_build(self):
        self.assertFalse(self.select("pull_request", base=self.built))
        self.assertTrue(self.select("pull_request", base=self.base))
        self.assertTrue(self.select("workflow_dispatch"))
        with self.assertRaises(ValueError):
            self.select("pull_request")


class ReplayPairTests(ReplayScriptCase):
    """.github/scripts/replay-pair.py: the replay runtime a main commit's service image pairs with, decided before the
    image is built, with fakes for gh (the runtime-image runs) and the registry (`main-built`, `main`, `sha-REV`)."""

    IMAGE = "ghcr.io/o/trade-runtime"

    def setUp(self):
        super().setUp()
        self.pair = load_script(".github/scripts/replay-pair.py")
        self.bin = tempdir(self.addCleanup)
        self.built = self.commit({"engine/runtime/replay.Dockerfile": "FROM scratch\nCOPY engine/run.py ./\n",
                                  "engine/run.py": "built\n"})
        self.enterContext(unittest.mock.patch.dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}"))
        self.sleeps = []
        self.now = 0.0
        self.reads = []

    def test_an_index_is_read_through_the_deploy_registry_and_a_wrong_digest_or_kind_is_refused(self):
        """#5722: the CI scripts read GHCR with deploy/registry.py's client, not their own."""
        from deploy.registry import Registry
        configs = {arch: {"architecture": arch, "os": "linux", "rootfs": {"diff_ids": [arch]},
                          "config": {"Labels": {"org.opencontainers.image.revision": self.built}}}
                   for arch in ("amd64", "arm64")}
        index = {"mediaType": self.pair.INDEX_KINDS[0], "manifests": [
            {"digest": f"sha256:{arch}", "platform": {"architecture": arch}} for arch in ("amd64", "arm64")]}

        def answer(body, announced=None):
            raw = json.dumps(body).encode()
            digest = announced or f"sha256:{hashlib.sha256(raw).hexdigest()}"
            def fetch(_registry, url, _headers):
                path = url.split("/v2/o/trade-runtime/", 1)[-1]
                found = ({"token": "t"} if "/token?" in url else body if path == "manifests/main"
                         else {"config": {"digest": f"sha256:c-{path.rsplit(':', 1)[1]}"}} if path.startswith("manifests/")
                         else configs[path.rsplit("-", 1)[1]])
                return json.dumps(found).encode() if found is not body else raw, {"Docker-Content-Digest": digest}
            return unittest.mock.patch.object(Registry, "fetch", fetch)

        with answer(index):
            digest, revision, content = self.pair.index(self.IMAGE, "main")
        self.assertEqual(revision, self.built)
        self.assertEqual(digest, f"sha256:{hashlib.sha256(json.dumps(index).encode()).hexdigest()}")
        self.assertNotIn(self.built, content, "the content leaves out the revision label")
        with answer(index, announced="sha256:" + "0" * 64), self.assertRaisesRegex(ValueError, "announced"):
            self.pair.index(self.IMAGE, "main")
        with answer({**index, "mediaType": "application/vnd.oci.image.manifest.v1+json"}), \
                self.assertRaisesRegex(ValueError, "no manifest index"):
            self.pair.index(self.IMAGE, "main")

    BUILDING = [("changes", "completed", "success"), ("replay-image (amd64, ubuntu-24.04)", "in_progress", None)]

    def runs(self, *listings):
        """The fake gh answers each listing call with the next listing (None fails the call), and each jobs call with
        that run's jobs in the last listing. A run is (head, status[, jobs[, minutes since GitHub created it]]); an
        unfinished run is by default still building its replay image."""
        for path in self.bin.glob("*"):
            if path.name != "gh":
                path.unlink()
        now = datetime.datetime.now(datetime.UTC)
        for number, listing in enumerate(listings):
            found = []
            for id_, (head, status, *rest) in enumerate(listing or []):
                jobs = rest[0] if rest else self.BUILDING
                created = (now - datetime.timedelta(minutes=rest[1] if len(rest) > 1 else 1)).isoformat()
                found.append({"id": id_, "head_sha": head, "status": status, "created_at": created})
                (self.bin / f"jobs-{number}-{id_}").write_text(json.dumps({"jobs": [
                    {"name": name, "status": state, "conclusion": conclusion} for name, state, conclusion in jobs]}))
            (self.bin / f"runs-{number}").write_text("" if listing is None else json.dumps({"workflow_runs": found}))
        (self.bin / "gh").write_text(textwrap.dedent(f"""\
            #!/usr/bin/env bash
            echo "$*" >> "{self.bin}/calls"
            n=$(cat "{self.bin}/count" 2>/dev/null || echo 0)
            case "$2" in
              */jobs*) id="${{2%/jobs*}}"; cat "{self.bin}/jobs-$((n - 1))-${{id##*/}}"; exit;;
            esac
            echo $((n + 1)) > "{self.bin}/count"
            last=$(( {len(listings)} - 1 )); [ "$n" -gt "$last" ] && n=$last
            [ -s "{self.bin}/runs-$n" ] || exit 1
            cat "{self.bin}/runs-$n"
            """))
        (self.bin / "gh").chmod(0o755)

    def registry(self, built, tags):
        """`main-built` names `built` (a list: one revision per read, the last one from then on); `tags` maps a tag to
        (digest, revision label, content), or to an error."""
        named = list(built) if isinstance(built, list) else [built]
        self.pair.selector.built_from = lambda image: named.pop(0) if len(named) > 1 else named[0]

        def index(image, tag):
            self.reads.append(tag)
            found = tags[tag]
            if isinstance(found, Exception):
                raise found
            return found
        self.pair.index = index

    def decide(self):
        def sleep(seconds):
            self.sleeps.append(seconds)
            self.now += seconds
        return self.pair.decide(self.IMAGE, "o/r", self.git("rev-parse", "HEAD"), sleep, lambda: self.now)

    def digest(self, name):
        return "sha256:" + hashlib.sha256(name.encode()).hexdigest()

    def test_it_waits_for_its_own_replay_build_then_pairs_with_the_main_it_published(self):
        before = self.built
        self.change("README.md")
        head = self.change("engine/run.py")  # pushed with the commit before it: HEAD^ changed no replay input
        self.runs([], [(head, "in_progress")], [(head, "completed")])
        self.registry([before, head], {f"sha-{head}": (self.digest("new"), head, "C"), "main": (self.digest("new"), head, "C")})
        self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('new')}")
        self.assertEqual(self.sleeps, [self.pair.POLL, self.pair.POLL],
                         "a build not listed yet and one still running are both waited for")
        self.assertIn("repos/o/r/actions/workflows/runtime-image.yml/runs?event=push&branch=main",
                      (self.bin / "calls").read_text())

    def test_an_ancestors_running_build_is_waited_for_and_a_later_commits_is_not(self):
        later = "f" * 40  # a commit this history lacks
        self.change("README.md")  # HEAD changes no replay input: no build of its own
        self.runs([(self.built, "queued"), (later, "in_progress")], [(self.built, "completed"), (later, "in_progress")])
        self.registry(self.built, {f"sha-{self.built}": (self.digest("a"), self.built, "C"),
                                   "main": (self.digest("a"), self.built, "C")})
        self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('a')}")
        self.assertEqual(self.sleeps, [self.pair.POLL])

    def test_only_an_unfinished_run_that_can_still_publish_a_replay_image_is_waited_for(self):
        old = (self.built, "queued", [], 60 * 24 * 12)  # created 12 days ago and never given a job
        execution = (self.built, "in_progress", [("changes", "completed", "success"), ("replay-image", "completed", "skipped"),
                                                 ("image (amd64, ubuntu-24.04)", "in_progress", None)])
        failed = (self.built, "in_progress", [("changes", "completed", "success"),
                                              ("replay-image (amd64, ubuntu-24.04)", "completed", "failure")])
        self.registry(self.built, {f"sha-{self.built}": (self.digest("a"), self.built, "C"),
                                   "main": (self.digest("a"), self.built, "C")})
        for case, run in {"never started": old, "builds only the execution image": execution,
                          "its replay build failed": failed}.items():
            self.runs([run])
            self.sleeps.clear()
            with self.subTest(case):
                self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('a')}")
                self.assertEqual(self.sleeps, [])
        for case, jobs in {
            "just created": [],
            "selecting its builds": [("changes", "in_progress", None)],
            "publishing": [("changes", "completed", "success"), ("replay-image (amd64, x)", "completed", "success"),
                           ("replay-image (arm64, x)", "completed", "success")],
        }.items():
            self.runs([(self.built, "in_progress", jobs)], [(self.built, "completed")])
            self.sleeps.clear()
            with self.subTest(case):
                self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('a')}")
                self.assertEqual(self.sleeps, [self.pair.POLL])

    def test_main_kept_for_the_same_content_is_the_pair_and_another_content_is_none(self):
        # #4582: a build equal to `main` in all but its revision label leaves `main` at the earlier index.
        self.runs([(self.built, "completed")])
        kept = self.digest("kept")
        self.registry(self.built, {f"sha-{self.built}": (self.digest("own"), self.built, "C"),
                                   "main": (kept, "e" * 40, "C")})
        self.assertEqual(self.decide(), f"{self.IMAGE}@{kept}")
        self.registry(self.built, {f"sha-{self.built}": (self.digest("own"), self.built, "C"),
                                   "main": (self.digest("later"), "e" * 40, "D")})
        self.assertIsNone(self.decide(), "a later build moved main to another content")
        self.assertEqual(self.sleeps[-4:], [3, 3, 3, 3], "main is read again before pairing with none")

    def test_a_main_built_with_other_replay_inputs_pairs_with_none(self):
        head = self.change("engine/run.py")  # its build failed: main-built still names the earlier one
        self.runs([(head, "completed")])
        self.registry(self.built, {})
        self.assertIsNone(self.decide())
        self.assertEqual(self.reads, [], "no image is read once main-built names other inputs")
        self.registry("f" * 40, {})
        self.assertIsNone(self.decide(), "a revision this history lacks")

    def test_a_registry_that_cannot_be_read_is_read_again_and_then_fails_the_job(self):
        """#6605: one failed read left a release without a replay runtime, and nothing withheld it."""
        self.runs([(self.built, "completed")])
        good = {f"sha-{self.built}": (self.digest("a"), self.built, "C"), "main": (self.digest("a"), self.built, "C")}
        for case, built, tags, why in (
                ("a gateway error", self.built, {f"sha-{self.built}": OSError("502 Bad Gateway")}, "502"),
                ("main-built unread", None, good, "main-built could not be read"),
                ("another revision than its tag says", self.built, {f"sha-{self.built}": (self.digest("x"), "d" * 40, "C")},
                 "was built from"),
                ("a truncated response", self.built, {f"sha-{self.built}": http.client.IncompleteRead(b"")}, "Incomplete")):
            began = self.now
            self.registry(built, tags)
            with self.subTest(case), self.assertRaisesRegex(Exception, why):
                self.decide()
            self.assertGreaterEqual(self.now - began, self.pair.FAILED_WAIT)
        self.registry([None] * 7 + [self.built], good)
        self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('a')}", "a transient failure costs nothing")

    def test_a_release_branch_keeps_its_lines_released_replay_image_until_it_builds_one(self):
        released, tags = f"{self.IMAGE}@{self.digest('released')}", {}
        self.git("tag", "v0.9.9"), self.git("tag", "v0.10.0"), self.git("tag", "v0.9.11")
        (self.bin / "docker").write_text(f'#!/bin/sh\necho "$@" >> "{self.bin}/docker-calls"\nprintf %s "{released}"\n')
        (self.bin / "docker").chmod(0o755)
        self.pair.selector.built_from = lambda image: {released: self.built, **tags}.get(image)
        self.pair.index = lambda image, tag: {f"sha-{tags.get(f'{self.IMAGE}:release-0.9-built')}": (self.digest("own"), self.git("rev-parse", "HEAD"), "C"),
                                              "release-0.9": (self.digest("own"), "", "C")}[tag]
        docker = (self.bin / "docker").read_text()
        with unittest.mock.patch.dict(os.environ, GITHUB_REF_NAME="release/0.9", GITHUB_BASE_REF=""):
            self.change("README.md")
            self.runs([])
            (self.bin / "docker").write_text(docker), (self.bin / "docker").chmod(0o755)
            self.assertEqual(self.decide(), released)
            self.assertEqual(self.pair.selector.current(self.IMAGE), released)
            self.assertIn(f"ghcr.io/o/trade-service:sha-{self.built} ", (self.bin / "docker-calls").read_text())
            self.assertIn("event=push&branch=release%2F0.9&", (self.bin / "calls").read_text())
            head = self.change("engine/run.py")
            self.runs([(head, "completed")])
            (self.bin / "docker").write_text(docker), (self.bin / "docker").chmod(0o755)
            self.assertIsNone(self.decide(), "its build failed")
            tags[f"{self.IMAGE}:release-0.9-built"] = head
            self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('own')}")
            self.assertEqual(self.pair.selector.current(self.IMAGE), f"{self.IMAGE}:release-0.9")
        self.assertEqual(self.pair.selector.current(self.IMAGE), f"{self.IMAGE}:main")

    def test_an_actions_api_that_never_answers_leaves_what_is_published(self):
        self.runs(None)  # the Actions API never answers: decide from what is published once the wait is over
        self.registry(self.built, {f"sha-{self.built}": (self.digest("a"), self.built, "C"),
                                   "main": (self.digest("a"), self.built, "C")})
        self.sleeps.clear()
        self.assertEqual(self.decide(), f"{self.IMAGE}@{self.digest('a')}")
        self.assertEqual(sum(self.sleeps), self.pair.WAIT)

    def test_main_writes_the_pair_or_an_empty_one_to_the_step_output(self):
        self.runs([(self.built, "completed")])
        self.registry("f" * 40, {})
        output = self.bin / "output"
        with unittest.mock.patch.object(self.pair.time, "sleep"), unittest.mock.patch.dict(os.environ, {"IMAGE": self.IMAGE, "GITHUB_REPOSITORY": "o/r",
                                                   "GITHUB_OUTPUT": str(output)}):
            self.pair.main()
        self.assertEqual(output.read_text(), "replay=\n")

    def test_the_service_image_is_built_after_its_pair_and_carries_it(self):
        workflow = (ROOT / ".github/workflows/ide-image.yml").read_text()
        image = section(workflow, "\n  image:\n")
        self.assertIn("    needs: [changes, pair]\n", image)
        service = section(image, "      - id: service\n", "\n      - ")
        self.assertIn("build-args: TRADE_REPLAY_RUNTIME=${{ needs.pair.outputs.replay }}\n", service)
        self.assertNotIn("build-args", section(image, "      - id: build\n", "\n      - "),
                         "the IDE image carries no pair")
        check = section(image, "      - name: Exercise the built native service and IDE without venue access\n",
                        "\n      - ")
        self.assertIn("REPLAY: ${{ needs.pair.outputs.replay }}", check)
        self.assertIn('--env "TRADE_REPLAY_RUNTIME=$REPLAY"', check)
        pair = section(workflow, "\n  pair:\n")
        self.assertIn("python3 .github/scripts/replay-pair.py", pair)
        self.assertIn("if: github.event_name == 'push'\n", pair)
        self.assertNotIn("continue-on-error", pair, "a pair that could not be decided withholds the commit")
        self.assertIn("      - CHANGELOG.md\n", workflow.split("\njobs:", 1)[0], "a release's bump builds the skills it carries")
        stage = (ROOT / "deploy/Dockerfile").read_text().split("\nFROM product AS service\n", 1)[1].split("\nFROM ")[0]
        self.assertIn('ARG TRADE_REPLAY_RUNTIME=\nRUN mkdir -p /etc/trade && printf '
                      "'%s' \"$TRADE_REPLAY_RUNTIME\" > /etc/trade/replay-runtime\n\n", stage)
        self.assertIn('Path("/etc/trade/replay-runtime")',
                      (ROOT / ".github/scripts/check-native-runtime.py").read_text())


class ReleaseHistoryTests(unittest.TestCase):
    def test_a_release_branchs_version_joins_mains_history_and_changes_no_file(self):
        """release.yml's own step (job history) over a local repository, with a gh that merges the pull request."""
        job = section((ROOT / ".github/workflows/release.yml").read_text(), "\n  history:\n")
        step = textwrap.dedent(job.split("        run: |\n", 1)[1].split("\n\n  #", 1)[0])
        root = tempdir(self.addCleanup)
        clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        def git(*args, cwd=root / "work"):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, env=clean, check=True,
                                  capture_output=True, text=True).stdout.strip()
        git("init", "-q", "--bare", "-b", "main", str(root / "origin"), cwd=root)
        git("clone", "-q", str(root / "origin"), "work", cwd=root)
        def commit(name, text):
            path = root / "work" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            git("add", "-A"), git("commit", "-qm", name)
            return git("rev-parse", "HEAD")
        git("switch", "-qc", "main")
        commit(".github/scripts/merge-pr.sh", (ROOT / ".github/scripts/merge-pr.sh").read_text())
        git("switch", "-qc", "release/0.9"), commit("version", "0.9.11")
        released = commit("version", "0.9.12")
        git("switch", "-q", "main"), commit("version", "0.10.0"), git("push", "-q", "origin", "main", "release/0.9")
        (root / "bin").mkdir()
        (root / "bin/gh").write_text(textwrap.dedent(f"""\
            #!/usr/bin/env bash
            echo "$*" >> {root}/calls
            case "$1 $2" in
              "pr create") echo url ;;
              "pr merge") [ "$*" = "pr merge url --auto --merge" ] && git push -q origin "release/v0.9.12-history:main" ;;
              "pr view") echo "MERGED $(git rev-parse HEAD)" ;;
            esac
            """))
        (root / "bin/gh").chmod(0o755)
        def run():
            git("switch", "-q", "--detach", "origin/release/0.9")
            return subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step], cwd=root / "work", capture_output=True, text=True,
                                  env={**clean, "PATH": f"{root}/bin:{os.environ['PATH']}", "VERSION": "0.9.12",
                                       "REVISION": released, "GITHUB_REF_NAME": "release/0.9"})
        before = git("rev-parse", "main^{tree}")
        done = run()
        self.assertEqual(done.returncode, 0, done.stderr)
        git("fetch", "-q", "origin")
        self.assertEqual(git("rev-parse", "origin/main^{tree}"), before)
        git("merge-base", "--is-ancestor", released, "origin/main")
        calls = (root / "calls").read_text()
        self.assertIn("pr create --base main --head release/v0.9.12-history", calls)
        self.assertIn("main contains v0.9.12", run().stdout)
        self.assertEqual((root / "calls").read_text(), calls, "a rerun opens nothing")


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
        # (image, layer built, the revision `main-built` names, main moves, main-built moves); `main` is "old" with l1.
        # A release branch's tags move alike.
        cases = {
            "same image": ("trade-runtime", "l1", "old", False, True),
            "different image": ("trade-runtime", "l2", "old", True, True),
            "a later build published first (a revert)": ("trade-runtime", "l2", "later", False, False),
            "an IDE image": ("trade-ide", "l1", None, True, False),
        }
        for case, (name, layer, last, moves, marks), tag in [
                (case, values, tag) for case, values in cases.items() for tag in ("main", "release-0.9")]:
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
                      *:{tag}) cat "{bin_}/main.json";;
                      *:{tag}-built) cat "{bin_}/main-built.json";;
                      *-amd64|*-arm64) cat "{bin_}/built.json";;
                      *) echo '{manifest}';;
                    esac
                    """))
                (bin_ / "gh").write_text('#!/usr/bin/env bash\ncase "$2" in *later...new) echo behind;; '
                                         '*) echo ahead;; esac\n')
                for program in ("docker", "gh"):
                    (bin_ / program).chmod(0o755)
                result = subprocess.run(["bash", str(ROOT / ".github/scripts/publish-platform-image.sh"),
                                         f"ghcr.io/o/{name}", "new", tag],
                                        env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}",
                                             "GITHUB_REPOSITORY": "o/r"}, capture_output=True, text=True)
                with self.subTest(case, tag=tag):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    created = (bin_ / "created").read_text().split()
                    self.assertEqual(f"ghcr.io/o/{name}:{tag}" in created, moves)
                    self.assertEqual(f"ghcr.io/o/{name}:{tag}-built" in created, marks)
