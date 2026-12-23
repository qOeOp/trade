"""The eval-case selector lists the cases citing a name from a changed skill paragraph, and leaves out common names;
a snake_case name matches its spaced command form, a frontmatter change selects the suite's trigger cases, and a
changed paragraph that selects no case is named."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/eval-cases.py"


class EvalCasesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("-c", "user.name=CI", "-c", "user.email=ci@example.com", "commit", "-qm", "change")
        return self.git("rev-parse", "HEAD")

    def test_cases_citing_a_changed_paragraphs_rare_names(self):
        skill = ".agents/skills/s/SKILL.md"
        base = self.commit({
            skill: "Read `dev_years` and `common_name`.\n\nUntouched `other_name` paragraph.\n",
            ".agents/evals/s/a/prompt.md": "Uses dev_years and common_name.\n",
            ".agents/evals/s/b/prompt.md": "Cites common_name and other_name.\n",
            ".agents/evals/s/c/prompt.md": "Nothing relevant: my_dev_years_x.\n",
            ".agents/evals/s/c/graders/criteria.md": "Does it cite common_name?\n"})
        self.commit({skill: "Read `dev_years`, its `mark_max_drawdown` and `common_name`.\n\n"
                            "Untouched `other_name` paragraph.\n"})
        run = subprocess.run([sys.executable, str(SCRIPT), "--base", base, "--max", "2"], cwd=self.repo,
                             capture_output=True, text=True, check=True)
        # common_name is cited by three cases (over --max), other_name's paragraph is unchanged
        self.assertEqual(run.stdout, "s/a: dev_years\n")
        self.assertEqual(run.stderr, "left out, cited by 3 cases: common_name\n")

    def run_script(self, base):
        return subprocess.run([sys.executable, str(SCRIPT), "--base", base], cwd=self.repo,
                              capture_output=True, text=True, check=True).stdout

    def test_snake_case_name_matches_its_command_form(self):
        skill = ".agents/skills/s/SKILL.md"
        base = self.commit({
            skill: "Compare first.\n",
            ".agents/evals/s/a/prompt.md": "Run hypothesis compare on both.\n",
            ".agents/evals/s/b/prompt.md": "Run hypothesis comparer.\n"})
        self.commit({skill: "Compare with `hypothesis_compare` first.\n"})
        self.assertEqual(self.run_script(base), "s/a: hypothesis_compare\n")

    def test_spaced_form_past_max_keeps_exact_citations(self):
        skill = ".agents/skills/s/SKILL.md"
        base = self.commit({
            skill: "Compare first.\n",
            ".agents/evals/s/a/prompt.md": "Run hypothesis compare on both.\n",
            ".agents/evals/s/b/prompt.md": "Call `hypothesis_compare`.\n"})
        self.commit({skill: "Compare with `hypothesis_compare` first.\n"})
        run = subprocess.run([sys.executable, str(SCRIPT), "--base", base, "--max", "1"], cwd=self.repo,
                             capture_output=True, text=True, check=True)
        self.assertEqual((run.stdout, run.stderr),
                         ("s/b: hypothesis_compare\n", "spaced form left out, cited by 2 cases; exact form kept, 1: hypothesis_compare\n"))

    def test_frontmatter_change_selects_trigger_cases(self):
        skill = ".agents/skills/s/SKILL.md"
        base = self.commit({
            skill: "---\nname: s\ndescription: Old.\n---\n\n# S\n\nBody.\n",
            ".agents/evals/s/trigger-positive/prompt.md": "Ask.\n",
            ".agents/evals/s/trigger-negative/prompt.md": "Other.\n",
            ".agents/evals/s/rule/prompt.md": "A rule.\n",
            ".agents/evals/t/trigger-positive/prompt.md": "Ask t.\n"})
        changed = self.commit({skill: "---\nname: s\ndescription: New.\n---\n\n# S\n\nBody.\n"})
        self.assertEqual(self.run_script(base), "s/trigger-negative: description\ns/trigger-positive: description\n")
        self.commit({skill: "---\nname: s\ndescription: New.\n---\n\n# S\n\nBody changed.\n"})
        self.assertEqual(self.run_script(changed), "")

    def test_a_changed_paragraph_that_selects_no_case_is_named(self):
        skill = ".agents/skills/s/SKILL.md"
        cases = {f".agents/evals/s/{name}/prompt.md": "Uses common_name.\n" for name in "abc"}
        base = self.commit({**cases, ".agents/evals/s/d/prompt.md": "Uses dev_years.\n",
                            skill: "---\nname: s\n---\n\n# S\n\nPlain rule.\n\nRead `common_name`.\n\n"
                                   "Read `dev_years`.\n\nGone rule.\n\nKept.\n"})
        self.commit({skill: "---\nname: s2\n---\n\n# S two\n\nPlain rule, new.\n\nRead `common_name` first.\n\n"
                            "Read `dev_years` first.\n\nKept.\n"})
        run = subprocess.run([sys.executable, str(SCRIPT), "--base", base, "--max", "2"], cwd=self.repo,
                             capture_output=True, text=True, check=True)
        self.assertEqual(run.stdout, "s/d: dev_years\n")
        self.assertEqual(run.stderr.splitlines(), [
            "left out, cited by 3 cases: common_name", f"{skill}:7: no case selected",
            f"{skill}:9: no case selected (too common: common_name)", f"{skill}:13 before: no case selected"])

    def test_a_paragraph_that_lost_a_line_is_named_where_it_now_stands(self):
        skill = ".agents/skills/s/SKILL.md"
        lines = ["One", "two", "three."]
        for gone in range(3):
            with self.subTest(gone=gone):
                base = self.commit({skill: "Before.\n\n" + "\n".join(lines) + "\n\nAfter.\n", "n": str(gone)})
                self.commit({skill: "Before.\n\n" + "\n".join(lines[:gone] + lines[gone + 1:]) + "\n\nAfter.\n"})
                run = subprocess.run([sys.executable, str(SCRIPT), "--base", base], cwd=self.repo, capture_output=True,
                                     text=True, check=True)
                self.assertEqual((run.stdout, run.stderr), ("", f"{skill}:3: no case selected\n"))

    def test_a_new_or_deleted_paragraph_is_told_from_a_reworded_neighbour(self):
        skill = ".agents/skills/s/SKILL.md"
        cited, plain = "Read `alpha_one` before the run.", "Never close a line on one reading."
        case = {".agents/evals/s/a/prompt.md": "Uses alpha_one.\n", ".agents/skills/s/a.py": "one = 1\n"}
        for old, new, named in ((f"{cited}\n", f"{plain}\n\n{cited[:-1]} starts.\n", f"{skill}:1: "),
                                (f"{plain}\n\n{cited}\n", f"{cited[:-1]} starts.\n", f"{skill}:1 before: ")):
            with self.subTest(named=named):
                base = self.commit({**case, skill: old})
                self.commit({skill: new, ".agents/skills/s/a.py": f"one = {len(new)}\n"})
                run = subprocess.run([sys.executable, str(SCRIPT), "--base", base], cwd=self.repo, capture_output=True,
                                     text=True, check=True)
                self.assertEqual((run.stdout, run.stderr), ("s/a: alpha_one\n", f"{named}no case selected\n"))


if __name__ == "__main__":
    unittest.main()
