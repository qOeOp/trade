"""The skill name check refuses dead product names and leaves prose and outside names alone."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github/scripts/skill-names.py"
_spec = importlib.util.spec_from_file_location("skill_names", SCRIPT)
assert _spec and _spec.loader
names = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(names)


class CommandLineCallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, cls.runners, cls.runner_options, cls.required = names.command_tree()
        cls.runner = sorted(cls.runners)[0]
        noun, verb = cls.runner.split()
        cls.plain = next(f"{n} {v}" for n, verbs in sorted(cls.tree.items()) for v in sorted(verbs)
                         if f"{n} {v}" not in cls.runners)
        cls.option = sorted(o for o in cls.tree[noun][verb] if o.startswith("--") and o != "--help")[0]

    def check(self, span):
        return names.check_call(span, self.tree, self.runners, self.runner_options)

    def test_existing_calls_resolve(self):
        for span in (self.runner, f"{self.runner} {self.option} VALUE", f"{self.runner} --help",
                     f"uv run --frozen python -m cli.main {self.runner} {self.option} <id>",
                     f"{self.runner} {self.option} X -- --start T --execution quotes --trade-ticks"):
            with self.subTest(span=span):
                self.assertIsNone(self.check(span))

    def test_dead_verbs_options_and_runner_arguments_are_refused(self):
        noun = self.runner.split()[0]
        for span, reason in ((f"{noun} no-such-verb", "no verb"),
                             (f"{self.runner} --no-such-option", "has no --no-such-option"),
                             (f"{self.runner} -- --market-root /tmp/m", "has no --market-root"),
                             (f"{self.plain} -- --start T", "takes no runner arguments"),
                             ("python -m cli.main nosuchnoun verb", "no command")):
            with self.subTest(span=span):
                self.assertIn(reason, self.check(span) or "")

    def test_a_call_with_values_must_pass_every_required_option(self):
        call, need = next((call, needs[0]) for call, needs in sorted(self.required.items()) if len(needs) == 1)
        noun, verb = call.split()
        other = sorted(o for o in self.tree[noun][verb] if o.startswith("--") and o != "--help" and o not in need)[0]
        given = sorted(need)[0]
        for span in (f"{call} {other} VALUE", f"python -m cli.main {call}"):
            with self.subTest(span=span):
                self.assertIn(f"requires {' or '.join(sorted(need))}",
                              names.check_call(span, self.tree, self.runners, self.runner_options, self.required) or "")
        for span in (f"{call} {given} VALUE {other} VALUE", f"{call} {other}", f"{call} --help", call):
            with self.subTest(span=span):
                self.assertIsNone(names.check_call(span, self.tree, self.runners, self.runner_options, self.required),
                                  "naming a command or one of its options is not a call")

    def test_prose_record_ids_and_placeholders_are_not_calls(self):
        noun = self.runner.split()[0]
        for span in (f"{noun} 31", f"{noun} stream recording is not available", "python -m cli.main <noun> <verb>",
                     f"{noun} VERB", "nosuchnoun verb --flag", "closing_order_tag"):
            with self.subTest(span=span):
                self.assertIsNone(self.check(span))


class ToolNameTests(unittest.TestCase):
    """If this fails, a skill can send an Agent to an MCP tool or argument the service does not have (#6005)."""

    @classmethod
    def setUpClass(cls):
        cls.tools, cls.unserved = names.served_tools()

    def check(self, text):
        return [reason for _, _, reason in names.check_tools(text, self.tools, self.unserved, {"research_trials"})]

    def test_served_tools_their_arguments_and_other_names_pass(self):
        for text in ("Read `research_status` with `line`.", "`research_state` with `line` and `history` again",
                     "`research_history` with `line` and `holdout: true`, with `discount`'s `trials`",
                     "`research_state(line=l, full=true)`", "`ledger_sql(line=l, query=\"select a, b=1\")`",
                     "`ledger_sql(line=l, query='select a, b=1')`",
                     "`skill_read` with\n`skill` and `path`", "the `research_trials` rows",
                     "`closing_order_tag`", "`replay_report` with `trial_id` and `hypothesis_compare` with `registration`"):
            with self.subTest(text=text):
                self.assertEqual(self.check(text), [])

    def test_a_tool_or_argument_the_service_does_not_list_is_refused(self):
        self.assertIn("ledger_init", self.unserved)
        for text, reason in (("`research_statuz`", "no tool `research_statuz`"), ("`ledger_init`", "no tool `ledger_init`"), ("`paper_start`", "no tool `paper_start`"),
                             ("`research_statuz(line=l)`", "no tool `research_statuz`"),
                             ("`research_state(line=l,ful=true)`", "the tool `research_state` takes no ful"),
                             ("`research_state` with `line` or `ful=true`", "the tool takes no ful"),
                             ("`research_state` with `line` and\n`histori`", "the tool takes no histori")):
            with self.subTest(text=text):
                self.assertEqual(self.check(text), [reason])

    def test_the_gate_reads_tool_names(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "SKILL.md"
            path.write_text("Read `research_state` with `lines`, then `research_statuz`.\n", encoding="utf-8")
            self.assertEqual(names.rule_one([path]), [
                f"{path}:1: research_statuz: no tool `research_statuz`",
                f"{path}:1: research_state: the tool takes no lines"])


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.repo / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", "change")
        return self.git("rev-parse", "HEAD")

    def run_check(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.repo, capture_output=True, text=True,
                              env={**os.environ, **env})

    def test_a_rename_that_leaves_skill_and_eval_text_behind_is_refused(self):
        skill = "Read `closing_order_tags` from `tables()`; a FRED series has `realtime_start`.\n"
        base = self.commit({"report/analysis.py": "def tables():\n    return {'closing_order_tags': []}\n",
                            ".agents/skills/x/SKILL.md": skill,
                            ".agents/evals/x/case/prompt.md": "Group by `closing_order_tags`.\n"})
        self.commit({"report/analysis.py": "def tables():\n    return {'closing_order_tag': []}\n"})
        result = self.run_check("--base", base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual([line.split(": ")[0:2] for line in lines],
                         [[".agents/evals/x/case/prompt.md:1", "closing_order_tags"],
                          [".agents/skills/x/SKILL.md:1", "closing_order_tags"]])

    def test_only_listed_external_transcript_fields_outlive_their_last_code_occurrence(self):
        external = sorted(names.EXTERNAL)[0]
        base = self.commit({"tools/reader.py": f"FIELDS = ('{external}', 'unlisted_field')\n",
                            ".agents/skills/x/SKILL.md": f"Find `{external}` and `unlisted_field` in each line.\n"})
        self.commit({"tools/reader.py": None})
        result = self.run_check("--base", base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual([line.split(": ")[1] for line in result.stdout.splitlines()], ["unlisted_field"])

    def test_a_rename_that_updates_the_skill_or_moves_the_name_passes(self):
        base = self.commit({"report/analysis.py": "TAGS = 'closing_order_tags'\n",
                            ".agents/skills/x/SKILL.md": "Read `closing_order_tags`.\n"})
        self.commit({"report/analysis.py": "TAGS = 'closing_order_tag'\n",
                     ".agents/skills/x/SKILL.md": "Read `closing_order_tag`.\n"})
        self.assertEqual(self.run_check("--base", base).returncode, 0)
        base = self.commit({"report/old.py": "X = 'plans_won'\n", ".agents/skills/x/SKILL.md": "Read `plans_won`.\n"})
        self.commit({"report/old.py": None, "report/new.py": "X = 'plans_won'\n"})
        self.assertEqual(self.run_check("--base", base).returncode, 0)

    def test_skill_text_and_design_pages_do_not_keep_a_name_alive(self):
        base = self.commit({"report/analysis.py": "FIELD = 'freeze_latest'\n",
                            "docs/plans/design.md": "`freeze_latest`\n",
                            ".agents/skills/x/SKILL.md": "Read `freeze_latest`.\n"})
        self.commit({"report/analysis.py": "FIELD = None\n"})
        self.assertEqual(self.run_check("--base", base).returncode, 1)

    def test_an_existing_grader_never_changes_with_skill_text_alone(self):
        skill, grader = ".agents/skills/x/SKILL.md", ".agents/evals/x/a/graders/criteria.md"
        before = {".agents/evals/x/skill-fired.md": "old\n", skill: "Old rule.\n", grader: "Q1. Old?\n" * 20, "report/a.py": "A = 1\n"}
        new = {skill: "New rule.\n"}
        for change, refused in (({**new, grader: "Q1. New?\n"}, True), ({**new, grader: None}, True),
                                ({**new, ".agents/evals/x/skill-fired.md": "new\n"}, True),
                                ({**new, grader: "Q1. New?\n", "report/a.py": "A = 2\n"}, False),
                                ({**new, ".agents/evals/x/b/graders/criteria.md": "Q1. New?\n"}, False),
                                ({**new, grader: None, ".agents/evals/x/c/graders/criteria.md": before[grader]}, False),
                                ({grader: "Q1. New?\n"}, False)):
            with self.subTest(change=change):
                base = self.commit({**before, "note": str(change)})
                self.commit(change)
                result = self.run_check("--base", base)
                self.assertEqual(result.returncode, int(refused), result.stdout + result.stderr)
                self.assertEqual("in its own PR" in result.stdout, refused)

    def test_a_skill_change_whose_description_reports_no_eval_is_only_warned_of(self):
        base = self.commit({".agents/skills/x/SKILL.md": "Old rule.\n"})
        self.commit({".agents/skills/x/SKILL.md": "New rule.\n"})
        for body, warned in (("Reworded.", True), ("", True), ("<!-- For eval\nresults -->", True), ("Evals: 3/3.", False)):
            with self.subTest(body=body):
                result = self.run_check("--base", base, PR_BODY=body)
                self.assertEqual((result.returncode, "::warning::" in result.stdout), (0, warned), result.stderr)

    def test_the_atelier_plugins_skill_is_read(self):
        self.commit({"deploy/atelier/plugins/atelier/skills/atelier/SKILL.md": "Read it with `skill_raed`.\n"})
        result = self.run_check()
        self.assertEqual((result.returncode, "no tool `skill_raed`" in result.stdout), (1, True), result.stdout)

    def test_missing_skill_files_and_links_are_refused(self):
        self.commit({".agents/skills/x/references/real.md": "text\n",
                     ".agents/skills/x/SKILL.md": "See [real](references/real.md), `references/real.md`, "
                                                  "[web](https://example.com) and `ip|oi`.\n"})
        self.assertEqual(self.run_check().returncode, 0)
        self.commit({".agents/skills/x/SKILL.md": "See [gone](references/gone.md) and `templates/gone.md`.\n"
                                                  "```\n[fenced](references/fenced.md)\n```\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertEqual([line.split(": ")[1] for line in result.stdout.splitlines()],
                         ["templates/gone.md", "references/gone.md"])

    def test_a_skill_file_that_points_back_to_its_entry_or_in_a_cycle_is_refused(self):
        self.commit({".agents/skills/x/SKILL.md": "Run [a](references/a.md); then `y`.\n",
                     ".agents/skills/x/references/a.md": "Then [b](b.md), y's [c](../../y/references/c.md), [y](../../y/SKILL.md).\n",
                     ".agents/skills/x/references/b.md": "Ends here; `.agents/skills/x/assets/run.py` runs.\n",
                     ".agents/skills/x/assets/run.py": "# reads references/b.md\n",
                     ".agents/skills/y/SKILL.md": "See [c](references/c.md).\n",
                     ".agents/skills/y/references/c.md": "Return to `x` when done.\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.commit({".agents/skills/x/references/b.md": "As the gate in SKILL.md says, back to a.md.\n",
                     ".agents/skills/x/assets/run.py": "# see SKILL.md\n",
                     ".agents/skills/y/references/c.md": "Return to a.md in x; `y` decides.\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sorted(line.split(": ")[0:2] for line in result.stdout.splitlines()),
                         [[".agents/skills/x/assets/run.py:1", "SKILL.md"],
                          [".agents/skills/x/references/b.md:1", "SKILL.md"],
                          [".agents/skills/x/references/b.md:1", "a.md"],
                          [".agents/skills/y/references/c.md:1", "a.md"],
                          [".agents/skills/y/references/c.md:1", "y"]])

    def test_link_fragments_must_name_a_heading(self):
        self.commit({"engine/README.md": "# Engine\n## Native `strategy` allocation\n## Notes\n## Notes\n"
                                                 "## _Read_ the closing_order_tags\n",
                     ".agents/skills/x/references/real.md": "## Readings\n```\n## Fenced\n```\n",
                     ".agents/skills/x/SKILL.md": "## Own part\nSee [r](references/real.md#readings), [o](#own-part), "
                                                  "[e](../../../engine/README.md#native-strategy-allocation).\n",
                     "README.md": "See [e](engine/README.md#notes-1), [t](engine/README.md#read-the-closing_order_tags) "
                                  "and [x](.agents/skills/x/SKILL.md#own-part).\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.commit({".agents/skills/x/SKILL.md": "See [r](references/real.md#fenced) and [o](#gone).\n",
                     "README.md": "See [e](engine/README.md#notes-2) and [g](engine/GONE.md).\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertEqual([line.split(": ")[1:] for line in result.stdout.splitlines()],
                         [["references/real.md#fenced", "no heading #fenced"], ["#gone", "no heading #gone"],
                          ["engine/README.md#notes-2", "no heading #notes-2"], ["engine/GONE.md", "no such file"]])

    def test_a_fenced_call_missing_a_required_option_is_refused(self):
        tree, _, _, required = names.command_tree()
        call, need = next((call, needs[0]) for call, needs in sorted(required.items()) if len(needs) == 1)
        block = f"```bash\nuv run --frozen python -m cli.main {call} \\\n```\n"
        self.commit({".agents/skills/x/SKILL.md": block})
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"requires {' or '.join(sorted(need))}", result.stdout)
        self.commit({".agents/skills/x/SKILL.md": block.replace("\\\n```", f"\\\n  {sorted(need)[0]} VALUE\n```")})
        self.assertEqual(self.run_check().returncode, 0, self.run_check().stdout)

    def test_package_docs_name_only_paths_and_names_the_repository_holds(self):
        live = ("Run `report/measures.py`'s `report.measures.basket_path` (`basket_path`) into `summary.json`; GET "
                "`fapi/v1/fundingRate` on `linux/arm64`.\n")
        self.commit({"report/measures.py": "def basket_path():\n    pass\n", "paper/README.md": live,
                     "docs/operator/guide.md": live, "docs/rd/page.md": "`report.measures.gone_name`\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.commit({"paper/README.md": "Run `report/gone.py`, `report.measures.gone_name` and `stale_name`.\n"})
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertEqual([line.split(": ")[1:] for line in result.stdout.splitlines()],
                         [["report/gone.py", "no such path"],
                          ["report.measures.gone_name", "report/measures.py has no gone_name"],
                          ["stale_name", "no such name"]])

    def test_governance_docs_are_checked_like_package_docs(self):
        self.commit({"report/measures.py": "def basket_path():\n    pass\n",
                     **{doc: "Run `report/measures.py`.\n" for doc in names.GOVERNANCE}})
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.commit({doc: "Run `report/gone.py`.\n" for doc in names.GOVERNANCE})
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sorted(line.split(": ")[0].rsplit(":", 1)[0] for line in result.stdout.splitlines()),
                         sorted(names.GOVERNANCE))
