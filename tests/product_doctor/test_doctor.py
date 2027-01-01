"""If this fails, an audit can again claim what its own commands did not show (.agents/skills/product-doctor)."""

import contextlib
from contextlib import redirect_stdout
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock
import uuid

from tests.helpers import RepositoryCase, load_script, scratch, tempdir
from tests.ledger.dolt import BINARY, SKIP

ROOT = Path(__file__).resolve().parents[2]
doctor = load_script(".agents/skills/product-doctor/assets/doctor.py")

TEST = """import unittest
from shop import price
class T(unittest.TestCase):
    def test_total(self):
        self.assertEqual(price.total(2), 4)
    def test_same(self):
        self.assertEqual(price.total(0), 0)
"""


class DoctorTests(RepositoryCase):
    def setUp(self):
        super().setUp()
        self.home = tempdir(self.addCleanup).resolve()
        self.evidence = self.home / "evidence"
        self.enterContext(contextlib.chdir(self.repo))
        self.broken = self.commit({"shop/__init__.py": "", "shop/price.py": "def total(n): return n\n"})
        self.fixed = self.commit({"shop/price.py": "def total(n): return n * 2\n", "tests/__init__.py": "",
                                  "tests/test_price.py": TEST})

    def commit(self, files, message="change") -> str:
        head = super().commit(files, message)
        self.git("update-ref", "refs/remotes/origin/main", head)  # the tree a subject is judged against
        return head

    def call(self, name: str, *args) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            doctor.main([name, str(self.evidence), *map(str, args)])
        return out.getvalue()

    def probed(self, text: str, *args) -> dict:
        path = self.home / "probe.py"
        path.write_text(text)
        self.call("probe", "f", path, *args)
        return doctor.rows(self.evidence)[-1]

    def test_a_probe_proves_a_defect_only_against_a_control_that_answers_otherwise(self):
        text = "from shop import price\ndef probe(): return price.total(2), 4\n"
        controlled = text + "def control(): return price.total(0), 0\n"
        long = ("from shop import price\npad = 'x' * 500\ndef probe(): return pad + str(price.total(2)), pad + '4'\n"
                "def control(): return pad + str(price.total(0)), pad + '0'\n")
        for source, tree, found in ((text, self.broken, "uncontrolled"), (controlled, self.broken, "shown"),
                                    (controlled, self.fixed, "indiscriminate"),
                                    (text + "def control(): return price.total(2), 4\n", self.broken, "indiscriminate"),
                                    (text + "def control(): return 2, 2\n", self.broken, "indiscriminate"),
                                    (text + "def control(): raise KeyError('x')\n", self.broken, "broken"),
                                    (long, self.broken, "shown")):  # whole readings told apart, not their shown start
            with self.subTest(found=found):
                self.assertEqual(self.probed(source, "--tree", tree)["verdict"], found)
        self.assertEqual(self.probed(text, "--tree", self.broken, "--control-tree", self.fixed)["verdict"], "shown")
        self.assertEqual(self.probed(text, "--tree", self.fixed, "--control-tree", self.broken)["verdict"], "absent")

    def test_a_refutation_is_a_probe_of_its_own_beside_the_claim(self):
        text = "from shop import price\ndef probe(): return price.total(2), 4\ndef control(): return price.total(0), 0\n"
        with self.assertRaises(SystemExit):
            self.probed(text, "--tree", self.broken, "--refutes")
        with self.assertRaises(SystemExit):
            self.probed(text, "--tree", self.broken, "--item", "nosuch")
        self.probed(text, "--tree", self.broken, "--item", "gates")
        with self.assertRaises(SystemExit):
            self.probed(text, "--tree", self.broken, "--refutes")
        self.assertIn("| none |", self.call("report", "--tree", "HEAD"))
        with self.assertRaises(SystemExit):
            self.probed(text.replace("(2), 4", "(3), 6"), "--tree", self.broken, "--refutes", "--item", "flow")
        row = self.probed(text.replace("(2), 4", "(3), 6"), "--tree", self.broken, "--refutes")
        self.assertEqual((row["kind"], row["lens"], row["verdict"]), ("refutation", "gates", "shown"))
        said = self.call("report", "--tree", "HEAD")
        self.assertIn("Shown: 1 of 1 probed;", said)
        self.assertIn("Shown by a refuter's own probe too: 1.", said)
        self.assertIn('"shown": [["gates", "f"]]', said)  # the record keeps which item showed it
        later = "from shop import price\ndef probe(): return price.total(2), 4\ndef control(): return price.total(0), 1\n"
        self.assertEqual(self.probed(later, "--tree", self.fixed, "--refutes")["verdict"], "absent")
        self.assertIn("| f | gates | shown |", self.call("report", "--tree", "HEAD"))  # fixed since, not shown false
        held = "from shop import price\ndef probe(): return price.total(2), 2\ndef control(): return price.total(0), 1\n"
        self.assertEqual(self.probed(held, "--tree", self.broken, "--refutes")["verdict"], "absent")
        said = self.call("report", "--tree", "HEAD")
        self.assertIn("| f | gates | overturned |", said)
        self.assertIn("Shown: 0 of 1 probed; overturned by a refuter's own probe: 1.", said)

    def test_a_probe_that_crashes_exits_or_hangs_proves_nothing(self):
        for body in ("raise KeyError('prediction')", "raise SystemExit(0)", "__import__('os')._exit(0)",
                     "__import__('time').sleep(60)"):
            with self.subTest(body=body):
                row = self.probed(f"def probe(): {body}\ndef control(): return 1, 1\n", "--tree", self.fixed,
                                  "--timeout", "5")
                self.assertEqual(row["verdict"], "broken")

    def test_a_probe_reads_the_named_tree_and_no_other(self):
        self.bounded()
        self.commit({"shop/price.py": "def total(n): return 7\n"})
        text = "from shop import price\ndef probe(): return price.total(2), 4\n"
        self.assertEqual(self.probed(text, "--tree", self.broken)["main"]["observed"], "2")
        head = "import subprocess\ndef probe(): return subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True), ''\n"
        self.assertIn(self.broken, self.probed(head, "--tree", self.broken)["main"]["observed"])  # a checkout, for git
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        (self.home / "wait.py").write_text("import time\ndef probe(): time.sleep(60)\n")
        hooks, adding = self.home / "hooks", self.home / "adding"
        hooks.mkdir()
        (hooks / "post-checkout").write_text(f"#!/bin/sh\ntouch '{adding}'\nsleep 3\n")  # holds the add
        (hooks / "post-checkout").chmod(0o755)
        self.git("config", "core.hooksPath", str(hooks))
        stopped = subprocess.Popen([sys.executable, doctor.__file__, "probe", str(self.evidence), "w", self.home / "wait.py",
                                    "--tree", self.broken])
        while not adding.exists() and stopped.poll() is None:
            time.sleep(0.05)
        stopped.terminate()  # during the add
        stopped.wait(timeout=30)
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)  # a stopped probe leaves no worktree
        self.git("config", "--unset", "core.hooksPath")
        # Waited on by a file its probe writes in the tree, not by `git worktree list`, which a concurrent removal of
        # the last worktree fails; the probe holds its tree until released, so the kill always finds one.
        inside, released = self.home / "inside", self.home / "released"
        (self.home / "nap.py").write_text(
            f"import time\nfrom pathlib import Path\ndef probe():\n    Path({str(inside)!r}).touch()\n"
            f"    end = time.monotonic() + 60\n"
            f"    while not Path({str(released)!r}).exists() and time.monotonic() < end: time.sleep(0.05)\n")
        killed = subprocess.Popen([sys.executable, doctor.__file__, "probe", str(self.evidence), "k", self.home / "nap.py",
                                   "--tree", self.broken])
        while not inside.exists() and killed.poll() is None:
            time.sleep(0.05)
        killed.kill()  # no stop it can answer
        killed.wait()
        released.touch()  # the probe's own child outlives its doctor
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 2)  # the tree it left
        busy = self.home / f"doctor-tree-{os.getpid()}-x" / "tree"  # a running doctor's
        self.git("worktree", "add", "-q", "--detach", str(busy), self.broken)
        self.probed(text, "--tree", self.broken)
        self.assertEqual([line.split()[0] for line in self.git("worktree", "list").splitlines()],
                         [str(self.repo), str(busy)], "a killed doctor's tree goes with the next one")
        outside = f"import sys; sys.path.insert(0, {str(self.repo)!r})\n" + text
        self.assertIn("was imported from", self.probed(outside, "--tree", self.broken)["main"]["why"])
        # One killed inside its add is locked by git; one killed after its removal leaves its empty folder.
        ended = subprocess.Popen(["true"])
        ended.wait(timeout=30)
        dead = ended.pid
        def left(path: Path) -> None:  # an entry git itself locked, its folder gone
            self.git("worktree", "add", "-q", "--detach", str(path), self.broken)
            record = next(one.parent for one in (self.repo / ".git/worktrees").glob("*/gitdir")
                          if one.read_text().strip() == f"{path}/.git")
            (record / "locked").write_text("initializing")
            shutil.rmtree(path)
        locked, other = self.home / f"doctor-tree-{dead}-k/tree", self.home / "other/tree"
        left(locked)
        left(other)  # no doctor's
        temp = self.home  # the temporary root here
        names = [f"doctor-tree-{dead}-empty", f"doctor-tree-{os.getpid()}-live", f"doctor-tree-{dead}-held", "doctor-tree-old"]
        for name in names:
            (temp / name).mkdir()
        (temp / f"doctor-tree-{dead}-held/tree").mkdir()
        (temp / f"doctor-tree-{dead}-held/tree/.git").write_text("gitdir: elsewhere\n")  # another checkout's tree
        with mock.patch.object(tempfile, "tempdir", str(temp)):
            self.probed("def probe(): return 1, 1\n", "--tree", self.broken)
        self.assertEqual([line.split()[0] for line in self.git("worktree", "list").splitlines()],
                         [str(self.repo), str(busy), str(other)])
        self.assertEqual(sorted(path.name for path in temp.glob("doctor-tree-*")), sorted([*names[1:], busy.parent.name]))

    def bounded(self, seconds: int = 120) -> None:
        def stop(*_):
            raise TimeoutError(f"over {seconds}s")
        previous = signal.signal(signal.SIGALRM, stop)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        self.addCleanup(signal.alarm, 0)
        signal.alarm(seconds)

    def test_doctors_add_and_remove_their_trees_one_at_a_time(self):
        self.bounded()
        inside = self.home / "inside"
        (self.home / "touch.py").write_text(
            f"from pathlib import Path\ndef probe():\n    Path({str(inside)!r}).touch()\n    return 1, 1\n")
        with open(self.repo / ".git/doctor-tree.lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)  # as another doctor adding its tree
            waiting = subprocess.Popen([sys.executable, doctor.__file__, "probe", str(self.evidence), "t",
                                        self.home / "touch.py", "--tree", self.broken])
            self.addCleanup(lambda: waiting.poll() is None and waiting.kill())
            time.sleep(3)
            self.assertFalse(inside.exists(), "a doctor makes its tree while another holds the worktrees")
        self.assertEqual(waiting.wait(timeout=60), 0)
        self.assertTrue(inside.exists())
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_a_repair_is_confirmed_only_by_its_own_test_failing_without_it(self):
        self.call("recheck", self.fixed, "--tree", self.fixed)
        row = doctor.rows(self.evidence)[-1]
        self.assertEqual((row["verdict"], row["tests"]), ("confirmed", ["tests.test_price.T.test_total"]))
        later = self.commit({"shop/price.py": "def total(n): return n\n"})
        self.call("recheck", self.fixed, "--tree", later)
        self.assertEqual(doctor.rows(self.evidence)[-1]["verdict"], "regressed")
        self.call("recheck", later, "--tree", later)
        self.assertEqual(doctor.rows(self.evidence)[-1]["verdict"], "no test")
        record = self.call("report", "--tree", later).split("```doctor-coverage\n")[1].split("\n```")[0]
        self.assertEqual(json.loads(record)["shown"], [["fixed", self.fixed[:9]]], "a regressed repair is a shown claim")

    def test_a_repair_whose_reverted_tree_cannot_import_or_whose_tests_skip_is_undecided(self):
        repaired = self.commit({"shop/tax.py": "def rate(): return 1\n", "tests/test_tax.py":
                                "import unittest\nfrom shop.tax import rate\nclass T(unittest.TestCase):\n"
                                "    def test_rate(self): self.assertEqual(rate(), 1)\n"})
        self.call("recheck", repaired, "--tree", repaired)
        row = doctor.rows(self.evidence)[-1]
        self.assertEqual((row["verdict"], row["outcomes"]["reverted"]["error"]), ("undecided", 1))
        skipped = {"t": "skip"}
        self.assertEqual(doctor.judge(skipped, {"t": "fail"}, skipped), ("undecided", []))
        self.assertEqual(doctor.judge({"t": "ok"}, {"t": "fail"}, {}), ("undecided", ["t"]))
        self.assertEqual(doctor.judge({"t": "ok"}, {"t": "fail"}, {"t": "error"}), ("regressed", ["t"]),
                         "a telling test that errors on the tree's own code has regressed")

    def test_coverage_counts_only_commands_that_ran_and_showed_something_of_their_own(self):
        page = self.home / "page.txt"
        draw = f"open({str(page)!r}, 'w').write('the first page')"
        shell = (sys.executable, "-c")
        for item, subject, artifact, code in (("pages", "shop:empty", page, draw + "; print(1)"),
                                              ("pages", "shop:records", page, draw + "; print(2)"),
                                              ("pages", "shop:reload", page, "print(5)"),
                                              ("gates", "shop:empty", None, ""), ("gates", "shop:failed", None, "print('skipped=3')"),
                                              ("soak", "shop:loopback", None, "print('x'); raise SystemExit(1)"),
                                              ("soak", "shop:paper", self.home / "none", "print(3)"),
                                              ("consumers", "shop:cli", None, "print(4)")):
            option = ("--artifact", artifact) if artifact else ()
            self.call("run", item, subject, *option, "--", *shell, code)
        said = {(row["item"], row["subject"]): doctor.state(row, doctor.rows(self.evidence))
                for row in doctor.rows(self.evidence)}
        self.assertEqual(said, {("pages", "shop:empty"): "same as another", ("pages", "shop:records"): "same as another",
                                ("pages", "shop:reload"): "no artifact",
                                ("gates", "shop:empty"): "empty", ("gates", "shop:failed"): "skipped tests",
                                ("soak", "shop:loopback"): "failed", ("soak", "shop:paper"): "no artifact",
                                ("consumers", "shop:cli"): "examined"})
        text = self.call("report", "--tree", "HEAD")
        self.assertTrue(text.startswith("# Partial audit"))
        for missing in ("pages/empty", "gates/partial", "cost/replay", "soak/upgrade", "governance", "tests (object)"):
            self.assertIn(missing, text.splitlines()[2])
        self.assertNotIn("soak/loopback", text.splitlines()[2])
        self.assertIn("| soak | shop:loopback | failed |", text)
        self.assertIn("Examined, by item (the `doctor-coverage` block names each, the evidence its commands): consumers 1.",
                      text)
        self.assertNotIn("| consumers | shop:cli |", text)  # counted, not listed: the report fits one issue body

    def test_the_report_names_the_files_no_function_of_which_ran_outside_tests(self):
        self.commit({"shop/tax.py": "RATE = 2\ndef rate(): return RATE\n", "shop/table.py": "ROWS = [1]\n",
                     "tests/test_tax.py": "import unittest\nfrom shop import tax\n"
                                          "class T(unittest.TestCase):\n    def test_rate(self): tax.rate()\n"})

        def idle() -> str:
            return next((line for line in self.call("report", "--tree", "HEAD").splitlines()
                         if line.startswith("Files no function")), "")

        self.call("run", "gates", "shop:empty", "--", sys.executable, "-c", "from shop import price, tax; price.total(1)")
        self.assertTrue(idle().endswith(": shop: tax.py."))  # imported is not run; a file without a function is no path
        self.call("run", "gates", "shop:failed", "--", sys.executable, "-m", "unittest", "tests.test_tax")
        self.assertEqual(doctor.rows(self.evidence)[-1]["exit"], 0)
        self.assertTrue(idle().endswith(": shop: tax.py."))  # a passing test examines nothing new
        self.probed("from shop import tax\ndef probe(): return tax.rate(), 2\ndef control(): return tax.rate(), 3\n",
                    "--tree", "HEAD")
        self.assertTrue(idle().endswith(": none."))

    def test_the_report_names_the_javascript_files_no_function_of_which_ran_in_node_outside_tests(self):
        self.commit({"shop/fmt.mjs": "export function fmt(n) { return String(n); }\n",
                     "shop/late.mjs": "export const late = () => 1;\n",
                     "shop/state.ts": "export const ready: { onReady: () => void } | null = null;\n",
                     "shop/types.d.ts": "export declare function fmt(n: number): string;\n",
                     "shop/rows.mjs": "export const ROWS = [1];  // => none\n",
                     "shop/fmt.test.mjs": "import { test } from 'node:test';\nimport { fmt } from './fmt.mjs';\n"
                                          "test('fmt', () => fmt(1));\n",
                     "shop/spawn.test.mjs": "import { test } from 'node:test';\nimport { execFileSync } from 'node:child_process';\n"
                                            "test('spawn', () => { execFileSync('node', ['-e', \"import('./shop/fmt.mjs')"
                                            ".then(m => m.fmt(1))\"]); execFileSync(" + json.dumps(sys.executable) + ", ['-c', "
                                            "'from shop import tax; tax.rate()']); });\n",
                     "shop/tax.py": "def rate(): return 2\n",
                     "tests/test_node.py": "import subprocess, unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n"
                                           "        subprocess.run(['node', '-e', \"import('./shop/fmt.mjs').then(m => m.fmt(1))\"],"
                                           " check=True)\n"})

        def idle() -> str:
            return next((line for line in self.call("report", "--tree", "HEAD").splitlines()
                         if line.startswith("Files no function")), "")

        self.call("run", "gates", "shop:empty", "--", sys.executable, "-c", "from shop import price; price.total(1)")
        self.assertIn("shop: fmt.mjs", idle())  # a declaration or a file without a function is no path
        self.assertNotIn("rows.mjs", idle())
        self.assertNotIn("types.d.ts", idle())
        strips = subprocess.run(["node", "-e", "process.exit(require('node:module').stripTypeScriptTypes ? 0 : 1)"]).returncode
        if not strips:  # a Node without it leaves the types, and the file listed
            self.assertNotIn("state.ts", idle())  # a function type is no function
        self.call("run", "gates", "shop:failed", "--", "node", "--test", "shop/fmt.test.mjs")
        self.assertEqual(doctor.rows(self.evidence)[-1]["exit"], 0)
        self.assertIn("fmt.mjs", idle())  # a passing test examines nothing new
        self.call("run", "gates", "shop:failed", "--", sys.executable, "-m", "unittest", "tests.test_node")
        self.assertIn("fmt.mjs", idle())  # nor what a Python test starts in Node
        self.call("run", "gates", "shop:failed", "--", "node", "--test", "shop/spawn.test.mjs")
        self.assertEqual(doctor.rows(self.evidence)[-1]["exit"], 0)
        self.assertIn("fmt.mjs", idle())  # nor what a Node test starts
        self.assertIn("tax.py", idle())
        self.call("run", "gates", "shop:partial", "--", "node", "-e",
                  "import('./shop/late.mjs').then(() => import('./shop/fmt.mjs')).then(m => m.fmt(1))")
        self.assertNotIn("fmt.mjs", idle())
        self.assertIn("late.mjs", idle())  # imported is not run

    def test_scan_reads_what_earlier_audits_reached_from_their_records(self):
        self.commit({"shop/tax.py": "def rate(): return 2\n"})
        self.call("scope", "find", "--items", "gates", "--objects", "shop", "--tree", "HEAD")
        self.call("run", "gates", "shop:empty", "--", sys.executable, "-c", "from shop import price; print(price.total(1))")
        record = self.home / "record.json"
        later = {"objects": ["shop"], "missing": ["gates/gone"], "reached": [], "examined": [["gates", "shop:failed"]],
                 "unexamined": [["gone", "shop:x"]], "shown": [["gates", "f"], ["gone", "g"]]}  # the same day, later; an item and a scenario lenses.md no longer list
        today = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        record.write_text(json.dumps([  # newest first, as gh lists them
            {"createdAt": today, "body": "- **Agent / model**: x\n- **Source / lens**: `user` (`journey`)\n"},
            {"createdAt": today, "body": "Source / lens: doctor (gates/empty)\n"},  # ITEM/SCENARIO counts its item
            {"createdAt": today, "body": "- Cost paid: none. Source / lens: doctor (gates)\n"},  # inside a line
            {"createdAt": today, "body": "Source / lens: doctor (releases)\n"},  # no item lenses.md lists
            {"createdAt": today, "body": "It quoted 'x. Source / lens: doctor (parity)'.\n- Source / lens: doctor (gates)\n"},
            {"createdAt": today, "body": "Source: probe on the loopback venue"},  # said otherwise: unread
            {"createdAt": today, "body": "Source / lens: user-bot\n\n### Agent and model\n"},  # the bot's, no item
            {"createdAt": today, "body": "# An audit\n```doctor-coverage\n{}\n```"},  # a record, no finding
            {"createdAt": "2026-12-01T10:00:00Z", "body": f"```doctor-coverage\n{json.dumps(later)}\n```"},
            {"createdAt": "2026-12-01T09:00:00Z", "body": self.call("report", "--tree", "HEAD")}]))
        gh = self.home / "bin" / "gh"
        gh.parent.mkdir()
        gh.write_text(f"#!/bin/sh\ncat {record}\n")
        gh.chmod(0o755)
        def scan() -> dict:
            out = io.StringIO()
            with redirect_stdout(out), mock.patch.dict(os.environ, {"PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}"}):
                doctor.main(["scan", "--tree", "HEAD"])
            return json.loads(out.getvalue())

        found = scan()
        with mock.patch.object(doctor, "ISSUES", len(json.loads(record.read_text()))):
            self.assertRegex(scan().get("records"), r"^unread: 10 issues reach the limit")
        gh.write_text("#!/bin/sh\necho 'no network' >&2\nexit 1\n")
        unread = scan()
        self.assertEqual(found.get("records"), ["2026-12-01", "2026-12-01", today[:10]])
        shop = found["objects"]["shop"]
        self.assertEqual(shop.get("audits"), {"Correctness": "2026-12-01"})
        self.assertEqual(shop.get("never_ran"), ["tax.py"])
        self.assertEqual(shop.get("unreached"), ["gates/partial", "gates/limit"])
        self.assertEqual(found["objects"]["tests"].get("audits"), {})
        self.assertEqual(found.get("lenses"), {"gates": {"audits": 2, "shown": 1, "last_shown": "2026-12-01"}})
        self.assertEqual((found["sources"]["user"], found["sources"]["user-bot"]), (1, 1))
        self.assertEqual(found["sources"]["items"], {"journey": 1, "gates": 3})
        self.assertEqual(found["sources"]["unread"], 1)
        self.assertEqual(unread.get("records"), "unread: no network")
        self.assertIn("shop", unread["objects"])

    def test_a_missed_scenario_is_reached_by_a_later_run_on_any_object_and_a_shown_claim_counts_its_audit(self):
        rev = self.git("rev-parse", "HEAD")
        tops = doctor.objects(rev)
        table = {name: {**row} for name, row in tops.items()}
        empty = {"objects": [], "missing": [], "unexamined": [], "examined": [], "reached": [], "shown": []}
        _, lenses = doctor.history(table, tops, rev, [
            ("2026-12-01", {**empty, "objects": ["shop", "tests"], "missing": ["gates/partial", "gates/limit"]}),
            ("2026-12-02", {**empty, "objects": ["shop"], "examined": [["gates", "shop:partial"]]}),
            ("2026-12-03", {**empty, "objects": ["shop"], "shown": [["parity", "f"], ["parity", "g"]]})])  # probes only
        self.assertEqual((table["shop"].get("unreached"), table["tests"].get("unreached")), (["gates/limit"], ["gates/limit"]))
        self.assertEqual(lenses["parity"], {"audits": 1, "shown": 2, "last_shown": "2026-12-03"})

    def test_the_doctor_says_whether_its_skill_is_the_one_the_tree_holds(self):
        def said() -> dict:
            out = io.StringIO()
            with redirect_stdout(out), mock.patch.object(doctor, "records", return_value=([], [])):
                doctor.main(["scan", "--tree", "HEAD"])
            return json.loads(out.getvalue()).get("doctor", {})

        self.assertIs(said().get("same_as_tree"), False)
        files = {str(Path(*doctor.SKILL.parts[-3:]) / path.relative_to(doctor.SKILL)): path.read_text()
                 for path in doctor.SKILL.rglob("*") if path.is_file() and "__pycache__" not in path.parts}
        self.commit(files)
        self.assertIs(said().get("same_as_tree"), True)
        self.commit({next(iter(files)): "an older doctor\n"})
        self.assertFalse(said()["same_as_tree"])
        self.assertIn("its skill not the one", self.call("report", "--tree", "HEAD"))

    def test_a_mutant_survives_only_where_every_passing_test_still_passes(self):
        self.commit({"shop/price.py": "def total(n):\n    return n * 2\n\n\ndef free(n):\n    return n == 0\n"})
        with self.assertRaises(SystemExit):
            self.call("mutate", "tests/test_price.py", "tests.test_price", "--tree", "HEAD")
        out = self.call("mutate", "shop/price.py", "tests.test_price", "--tree", "HEAD")
        row = doctor.rows(self.evidence)[-1]
        said = {(mutant["line"], mutant["change"]): mutant["state"] for mutant in row["mutants"]}
        self.assertEqual(said, {(2, "returns None"): "killed", (2, "2 to 3"): "killed",
                                (6, "Eq to NotEq"): "survived", (6, "0 to 1"): "survived", (6, "returns None"): "survived"})
        self.assertIn("2 of 5 mutants killed by 2 passing tests", out)
        self.assertEqual((self.repo / "shop/price.py").read_text().count("n * 2"), 1)  # the checkout is never touched
        report = self.call("report", "--tree", "HEAD")
        self.assertIn("Mutants: shop/price.py, 2 of 5 killed by 2 passing tests; survived line 6, 0 to 1", report)
        self.assertIn("| checks | shop/price.py:mutants | examined | 2 of 5 mutants killed |", report)  # a reading stays
        self.assertNotIn("checks", report.splitlines()[2])  # mutants exercise the checks perspective
        self.call("mutate", "shop/price.py", "tests.test_price", "--tree", "HEAD", "--lines", "5-6")
        self.assertEqual({mutant["line"] for mutant in doctor.rows(self.evidence)[-1]["mutants"]}, {6})
        self.call("mutate", "shop/price.py", "tests.test_price", "--tree", self.broken)  # no passing test: no mutant
        self.assertEqual((doctor.rows(self.evidence)[-1]["passing"], doctor.rows(self.evidence)[-1]["mutants"]), (0, []))
        self.call("mutate", "shop/price.py", "tests.test_price", "--tree", "HEAD", "--most", "2")
        self.assertEqual(len(doctor.rows(self.evidence)[-1]["mutants"]), 2)

    def test_a_mutant_runs_its_own_code_and_breaking_the_tests_import_kills_it(self):
        # Eight mutants of one size in a row, killed and surviving in turn: none may run the one before it from a cached
        # bytecode file.
        self.commit({"shop/price.py": "import sys\nif sys.version_info >= (3,):\n    pass\nelse:\n    import nowhere\n"
                                      + "".join(f"X{index} = {index}\n" for index in range(1, 9)),
                     "tests/test_price.py": "import unittest\nfrom shop import price\nclass T(unittest.TestCase):\n"
                                            "    def test_x(self):\n        self.assertEqual([getattr(price, f'X{i}') "
                                            "for i in range(1, 9, 2)], list(range(1, 9, 2)))\n"})
        self.call("mutate", "shop/price.py", "tests.test_price", "--tree", "HEAD", "--most", "40")
        said = {(mutant["line"], mutant["change"]): mutant["state"] for mutant in doctor.rows(self.evidence)[-1]["mutants"]}
        self.assertEqual({key: value for key, value in said.items() if key[0] >= 6},
                         {(5 + index, f"{index} to {index + 1}"): "killed" if index % 2 else "survived"
                          for index in range(1, 9)})
        self.assertEqual(said[2, "if negated"], "killed")  # the test module no longer imports

    def test_a_run_keeps_its_output_and_stops_what_it_left_running(self):
        began = time.monotonic()
        self.call("run", "gates", "shop:empty", "--", "sh", "-c", "sleep 60 & echo $!")
        row = doctor.rows(self.evidence)[-1]
        self.assertLess(time.monotonic() - began, 30)
        left = int((self.evidence / row["output"]).read_text())
        self.assertTrue(row["stopped_in_group"])
        with self.assertRaises(ProcessLookupError):
            for _ in range(50):  # until its new parent has reaped it
                os.kill(left, 0)
                time.sleep(0.1)
        self.call("run", "gates", "shop:failed", "--", "sh", "-c", "echo done")
        self.assertFalse(doctor.rows(self.evidence)[-1]["stopped_in_group"])
        self.call("run", "gates", "shop:failed", "--", "bash", "-c", "false | tail -1")
        self.assertEqual(doctor.rows(self.evidence)[-1]["exit"], 1)  # a pipe does not hide what failed in it
        pid = self.home / "pid"
        stopped = subprocess.Popen([sys.executable, doctor.__file__, "run", str(self.evidence), "gates", "shop:partial", "--",
                                    "sh", "-c", f"sleep 60 & echo $! > {pid}; wait"], start_new_session=True)
        for _ in range(300):
            if pid.exists() and pid.read_text().endswith("\n") and pid.read_text().strip():
                break
            time.sleep(0.1)
        os.killpg(stopped.pid, signal.SIGTERM)  # as a terminal or a harness stops a job
        stopped.wait(timeout=30)
        with self.assertRaises(ProcessLookupError):
            for _ in range(50):
                os.kill(int(pid.read_text()), 0)
                time.sleep(0.1)
        # #6193: a group whose processes have all ended, unreaped, is refused EPERM by macOS (the first case, as it is
        # there; the second says so on Linux too), which ended the doctor with no row recorded
        for refusal in (contextlib.nullcontext(), mock.patch.object(doctor.os, "killpg", side_effect=PermissionError)):
            try:
                with refusal, doctor._group_process(["true"]) as (ended, killed):
                    os.waitid(os.P_PID, ended.pid, os.WEXITED | os.WNOWAIT)  # ended, and left for the group's own wait
            except PermissionError:
                self.fail("a group whose processes have all ended ended the doctor")
            self.assertEqual(ended.returncode, 0)
        self.assertFalse(killed[0])
        # SIGTERM or SIGINT arriving during Popen() still kills the child session rather than orphaning it
        real_popen = subprocess.Popen
        for sig, exc_type in ((signal.SIGTERM, SystemExit), (signal.SIGINT, KeyboardInterrupt)):
            spawned: list[int] = []
            previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
            # Python's own SIGINT handler, since a job started in the background inherits SIGINT ignored
            previous_int = signal.signal(signal.SIGINT, signal.default_int_handler)
            def popen_with_signal(*args, _sig=sig, _spawned=spawned, **kwargs):
                proc = real_popen(*args, **kwargs)
                _spawned.append(proc.pid)
                os.kill(os.getpid(), _sig)
                return proc
            try:
                with mock.patch.object(doctor.subprocess, "Popen", side_effect=popen_with_signal):
                    with self.assertRaises(exc_type):
                        doctor.child(self.home, "import time; time.sleep(60)", (), timeout=30)
            finally:
                signal.signal(signal.SIGTERM, previous)
                signal.signal(signal.SIGINT, previous_int)
            self.assertEqual(len(spawned), 1)
            with self.assertRaises(ProcessLookupError):
                for _ in range(50):
                    os.kill(spawned[0], 0)
                    time.sleep(0.1)

    def test_everything_recorded_is_a_full_audit(self):
        self.assertEqual(len(doctor.items()), doctor.LENSES.read_text().count("\n- **"))  # a scenario name may hold a -
        for item, subjects in doctor.items().items():
            for subject in ["shop:x"] if subjects == ["any"] else [f"shop+tests:{scenario}" for scenario in subjects]:
                doctor.keep(self.evidence, {"kind": "run", "item": item, "subject": subject, "command": ["true"],
                                            "tree": self.fixed, "exit": 0, "output_bytes": 1,
                                            "output_sha256": subject, "skipped": 0, "artifact": None,
                                            "artifact_sha256": None})
        self.assertTrue(self.call("report", "--tree", "HEAD").startswith("# Full audit"))
        self.call("unexamined", "parity", "@redis:restart", "no server")
        self.assertIn("| parity | @redis:restart | not examined | no server |", self.call("report", "--tree", "HEAD"))
        self.assertTrue(self.call("report", "--tree", "HEAD").startswith("# Partial audit"))
        self.call("run", "parity", "@redis:restart", "--", sys.executable, "-c", "print('restarted')")
        self.assertTrue(self.call("report", "--tree", "HEAD").startswith("# Full audit"))
        kept = self.evidence / "evidence.jsonl"
        kept.write_text("".join(line for line in kept.read_text().splitlines(True) if '"governance"' not in line))
        self.assertTrue(self.call("report", "--tree", "HEAD").startswith("# Partial audit\n\nNot exercised: governance."))
        kept.write_text("".join(line for line in kept.read_text().splitlines(True) if "shop+tests" not in line))
        self.assertIn("tests (object)", self.call("report", "--tree", "HEAD").splitlines()[2])

    def test_a_subject_names_an_object_of_the_tree_or_one_outside_it(self):
        for subject in ("empty", "nowhere:x", "shop/none.py:x", "@:x", "shop:", "shop+tests+@redis:x", "shop/../tests:x"):
            with self.assertRaises(SystemExit):
                self.call("run", "parity", subject, "--", sys.executable, "-c", "print(1)")
        for subject in ("shop/price.py:x", "shop+@redis:x"):
            self.call("run", "parity", subject, "--", sys.executable, "-c", "print(1)")
            self.assertIn("shop", doctor.covers(subject, doctor.objects("HEAD")))
        with self.assertRaises(SystemExit):  # judged against the tree, not the checkout
            self.call("unexamined", "parity", "tests:x", "no server", "--tree", self.broken)
        self.call("unexamined", "parity", "tests:x", "no server", "--tree", "HEAD")

    def test_a_run_exercises_the_tree_it_is_credited_to_not_the_callers_checkout(self):
        page = Path("page.txt")  # relative: the tree's
        self.call("run", "gates", "shop:empty", "--tree", self.broken, "--artifact", page, "--", sys.executable, "-c",
                  "import pathlib, subprocess; from shop import price; pathlib.Path('page.txt').write_text(str(price.total(2))); "
                  "print(subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout)")
        row = doctor.rows(self.evidence)[-1]
        self.assertEqual((self.evidence / row["output"]).read_text().strip(), self.broken)
        self.assertEqual((row.get("tree"), row["exit"], row["reached"]), (self.broken, 0, ["shop/price.py"]))
        self.assertIsNotNone(row["artifact_sha256"])
        self.assertFalse((self.repo / page).exists())  # the caller's checkout is left alone
        (self.repo / "extra").mkdir()  # a package only the caller's checkout holds, on its import path
        (self.repo / "extra/__init__.py").write_text("")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(self.repo)}):
            self.call("run", "gates", "shop:failed", "--", sys.executable, "-c", "import extra")
        self.assertEqual(doctor.rows(self.evidence)[-1]["exit"], 1)
        self.assertEqual(doctor.rows(self.evidence)[-1]["tree"], self.broken)  # the first row's, not origin/main's
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(self.repo)}):  # unless the command goes there
            self.call("run", "gates", "shop:failed", "--", "sh", "-c", f"cd '{self.repo}' && '{sys.executable}' -c 'import extra'")
        self.assertEqual(doctor.rows(self.evidence)[-1]["exit"], 0)
        self.call("run", "gates", "shop:empty", "--tree", self.fixed, "--", sys.executable, "-c", "print(1)")
        self.assertIn(f"Trees: {self.broken[:9]} (3 rows), {self.fixed[:9]} (1 row).", self.call("report"))

    def test_a_themed_audit_is_judged_only_against_the_scope_it_declared_first(self):
        with self.assertRaises(SystemExit):
            self.call("scope", "slim", "--tree", "HEAD")
        self.call("scope", "slim", "--items", "size,pages/empty", "--objects", "shop", "--tree", "HEAD")
        shell = ("--", sys.executable, "-c")
        self.call("run", "size", "shop:lines", *shell, "print(1)")
        text = self.call("report", "--tree", "HEAD")
        self.assertTrue(text.startswith("# Partial themed audit: slim"))
        self.assertIn("Not exercised: pages/empty.", text)
        self.call("run", "pages", "tests:empty", *shell, "print('elsewhere')")
        self.assertIn("Not exercised: pages/empty.", self.call("report", "--tree", "HEAD"))
        for _ in range(2):
            self.call("run", "pages", "shop:empty", "--artifact", self.home / "none", *shell, "print(0)")
        self.call("run", "pages", "shop:empty", *shell, "print(2); raise SystemExit(1)")
        self.call("run", "pages", "shop:empty", *shell, "print(3)")
        text = self.call("report", "--tree", "HEAD")
        self.assertTrue(text.startswith("# Themed audit: slim"))
        self.assertIn("(of 4 attempts: 2 no artifact)", text)
        self.assertEqual(text.count("| pages | shop:empty | failed |"), 1)  # a later success hides no failure
        with self.assertRaises(SystemExit):
            self.call("scope", "slim", "--items", "size", "--objects", "shop", "--tree", "HEAD")

    def test_a_harm_audit_without_a_probe_is_partial(self):
        self.call("scope", "harm", "--objects", "shop", "--tree", "HEAD")
        self.probed("raise SystemExit", "--tree", "HEAD")
        self.assertTrue(self.call("report", "--tree", "HEAD").startswith("# Partial themed audit: harm"))

    def test_scan_lists_the_tree_and_the_product_files_fixed_most(self):
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}):
            self.commit({"shop/old.py": "x = 1\n" * 50})  # before the window
        self.commit({"README.md": "a\n", "notes/a.md": "a\n", "docs/x.mdx": "a\n", "shop/new.py": "x = 1\n" * 50,
                     "shop/old.md": "x\n" * 50, "shop/old.test.ts": "x;\n" * 50})
        for n in range(doctor.FIXED):
            self.commit({"shop/m.py": f"{n}\n", **({"shop/once.py": str(n)} if n else {}),
                         **{f"shop/f{k}.py": f"{n}\n" for k in range(11)}, f"changes/{n}.md": "x\n",
                         "tests/test_price.py": TEST + "#" * (n + 1), "shop/note.md": str(n)}, "fix(shop): again")
        self.git("rm", "-qr", "changes")  # a release consumes the change notes
        self.commit({})
        os.chdir(self.repo / "shop")
        out = io.StringIO()
        with redirect_stdout(out):
            doctor.main(["scan", "--tree", "HEAD"])
        read = json.loads(out.getvalue())
        self.assertEqual(set(read["objects"]), {"docs", "notes", ".", "shop", "tests"})
        self.assertEqual(read["objects"]["shop"]["commits"], doctor.FIXED + 1)  # the walk ends at the dated one
        self.assertEqual(read["objects"]["."]["fixes"], 0, "change notes a release consumed are no top-level file")
        self.assertEqual(list(read["fixed_files"]), ["shop/f0.py", "shop/f1.py", "shop/f10.py", *(f"shop/f{k}.py" for k in range(2, 9))])
        self.assertEqual(read["objects"]["shop"].get("quiet"), {"shop/old.py": "2020-01-01"}, "code the window left")

    def test_every_file_belongs_to_one_object_in_any_layout(self):
        self.git("rm", "-qr", ".")
        big, small, tiny = "x\n" * 300, "x\n" * 30, "x\n"
        rev = self.commit({"src/a/m.py": big, "src/b/deep/m.py": big, "src/c/m.py": small, "src/d/m.py": tiny,
                           "src/top.py": tiny, "rules/only.md": tiny, "empty/.keep": "", "a name.txt": tiny})
        found = doctor.objects(rev)
        self.assertLessEqual({".", "rules", "src", "src/a", "src/c"}, set(found))
        self.assertEqual((found["src"]["folded"], found["."]["folded"]), (["src/d"], ["empty"]))
        paths = self.git("ls-tree", "-r", "--name-only", rev).splitlines()
        self.assertEqual(sum(row["lines"] for row in found.values()), sum((self.repo / p).read_text().count("\n") for p in paths))
        self.assertEqual(doctor.owner("src/d/m.py", found), "src")
        self.assertNotIn("src/a", doctor.covers("src/top.py:x", found))

    def test_names_growth_and_moves_hide_no_file_and_credit_no_other(self):
        self.git("rm", "-qr", ".")
        rev = self.commit({"doc/a": "x\n", "docs": "x\n", "é/x": "x\n", "a+b/x": "x\n", "a/x": "x\n", "@x/y": "x\n",
                           "root/x": "x\n", "new\nline": "x\n", "app/x": "x\n",
                           **{f"many/p{n}/m.py": "x\n" * 20 for n in range(200)},
                           "docs2/x": "x\n", ".gitattributes": "a/** binary\n"})
        found = doctor.objects(rev)
        self.assertEqual(sum(row["lines"] for row in found.values()), sum(doctor.tracked(rev).values()))
        self.assertLessEqual({".", "doc", "é", "a%2Bb", "a", "%40x", "root", "many/p0", "many/p199"}, set(found))
        self.assertEqual(doctor.covers("a%2Bb:s", found), {"a%2Bb"})
        self.git("rm", "-qr", "doc", "docs")
        self.commit({})
        out = io.StringIO()
        with redirect_stdout(out):
            doctor.main(["scan", "--tree", "HEAD"])
        self.assertEqual(json.loads(out.getvalue())["objects"]["é"]["added"], 1)

    def test_a_cost_is_a_growth_rate_only_when_the_sizes_are_apart(self):
        quadratic = doctor.read_cost({n: [9.0, n * n, n * n * 1.01, n * n * 1.02] for n in (1, 2, 4)})
        self.assertEqual((quadratic["verdict"], round(quadratic["exponent"])), ("measured", 2))
        cold_start = doctor.read_cost({3: [0.19, 0.04, 0.05, 0.04], 6: [0.04, 0.04, 0.05, 0.04], 12: [.04, .04, .05, .04]})
        self.assertEqual((cold_start["verdict"], cold_start["exponent"]), ("noisy", None))
        later = doctor.read_cost({1: [9, 1, 1.01, 1.02], 2: [9, 4, 4.04, 4.08], 4: [9, 4.05, 4.1, 4.2]})
        self.assertEqual(later["verdict"], "noisy")  # the overlap of the last two sizes
        steep = doctor.read_cost({1: [1, .172, .190, .172], 8: [1, 1.238, 1.267, 1.237], 64: [1, 13.894, 15.133, 12.91]})
        self.assertEqual((steep["verdict"], steep["exponent"]), ("measured", 1.06))
        doctor.keep(self.evidence, {"kind": "cost", "item": "cost", "subject": "shop:replay", "tree": self.fixed, **steep})
        self.assertIn("| cost | shop:replay | examined | exponent 1.06,", self.call("report"))  # its reading stays

    def test_a_repair_of_a_skill_script_is_rechecked(self):
        path = ".agents/skills/s/assets/tool.py"
        test = ("import pathlib, unittest\nclass T(unittest.TestCase):\n"
                "    def test_it(self): self.assertIn('2', pathlib.Path('" + path + "').read_text())\n")
        self.commit({path: "x = 1\n"})
        repair = self.commit({path: "x = 2\n", "tests/test_tool.py": test})
        self.call("recheck", repair, "--tree", "HEAD")
        self.assertEqual(doctor.rows(self.evidence)[-1]["verdict"], "confirmed")

    def test_net_lines_count_the_change_alone_with_product_and_tests_apart(self):
        grown = self.commit({"shop/price.py": "def total(n):\n    return n * 2\n", "notes.md": "a\nb\n",
                             ".agents/skills/s/SKILL.md": "a\n",  # a skill's text is product code
                             "shop/price.test.mjs": "x\n", "shop/price_test.go": "x\n"})
        self.git("checkout", "-q", "-b", "later", self.fixed)
        self.commit({"shop/price.py": "", "shop/more.py": "x = 1\n"})  # the base moved on after the change left it
        self.call("net", "later", "--tree", grown)
        row = doctor.rows(self.evidence)[-1]
        self.assertEqual((row["grows"], row["product"], row["tests"]["net"], row["other"]["net"]),
                         (True, {"added": 3, "removed": 1, "net": 2}, 2, 2))
        self.call("net", self.broken, "--tree", self.fixed)
        self.assertEqual((doctor.rows(self.evidence)[-1]["grows"], doctor.rows(self.evidence)[-1]["tests"]["net"]),
                         (False, 7))

    def test_slim_lists_whole_mechanisms_nothing_names_or_written_twice(self):
        body = "".join(f"    if kind == 'k{n}':\n        total = total + {n} * value\n" for n in range(9))
        retry = "def {}(value, kind):\n    total = 0\n" + body + "    return total\n"
        typed = ("def {}(row: dict, start: int, end: int, held: int) -> str:\n"  # annotations are no `key: value` rows
                 + "".join(f"    if row['start'] >= {bound}:\n        return '{bound}'\n" for bound in ("held", "end", "start", "open"))
                 + "    return 'veto'\n")
        self.commit({"shop/a.py": retry.format("settle") + "def unused():\n    return 1\n",
                     "shop/b.py": retry.format("settled").replace("k8", "k9") + "x = ('bar', 'tick', 'volume')\n",
                     "shop/c.ts": "export const kinds = ['bar', 'tick', 'volume'];  // once beside unused\n"
                                 "export const linked = (u) => /^https?:\\/\\//.test(u) && isLink(u);\n"
                                 "export const isLink = (u) => u.length > 0;\n",
                     **{f"shop/{name}.ts": f"export const {name.upper()} = {{\n" + "".join(
                         f'  KEY_{n}: "{name} {n}",\n' for n in range(30)) + "};\n" for name in ("f", "g")},
                     "shop/h.ts": "export const H = (c) => ({\n" + "".join(f"  key{n}: c.v{n},\n" for n in range(30)) + "});\n", "shop/app/x/layout.tsx": "export const dynamicParams = false;\n",
                     "shop/k.py": retry.format("tally").replace("total", "amount").replace("value", "weight").replace("kind", "sort").replace("'k", "'q"),
                     "shop/d.py": "def kinds():\n    return ('bar', 'tick', 'volume')\n"
                                  "LISTED = run(['git', 'ls-tree', '-r'])\n",  # a command line, twice
                     "shop/j.py": "LISTING = run(['git', 'ls-tree', '-r'])\nBOUNDS = ('nan', 'inf', '-inf')\n",
                     "shop/l.py": "BOUNDS = ('nan', 'inf', '-inf')  # a dash is no option\n",
                     "shop/e.py": "def outer():\n    def inner(k):\n        return k == 'a' or k == 'b' or k == 'c'\n"
                                  "def size():\n    return 3\nAREA = (2\n        * size())  # a wrapped line, no comment\n",
                     "shop/p.py": typed.format("kind"), "shop/q.py": typed.format("segment"),
                     "tests/test_a.py": "from shop.a import settle, unused\n"})
        out = io.StringIO()
        with redirect_stdout(out):
            doctor.main(["slim", "--tree", "HEAD"])
        found = json.loads(out.getvalue())
        self.assertEqual([(row["name"], row["tests"]) for row in found["dead"]], [("F", 0), ("G", 0), ("H", 0), ("settle", 1), ("settled", 0), ("tally", 0), ("segment", 0), ("outer", 0), ("unused", 1), ("linked", 0)])
        self.assertIn("shop/b.py:1-21", found["copies"][0]["where"])
        copied = {place.split(":")[0] for row in found["copies"] for place in row["where"]}
        self.assertEqual(copied & {"shop/f.ts", "shop/g.ts", "shop/h.ts", "shop/p.py"}, {"shop/p.py"},
                         "`key: value` rows are data; a typed function is not")
        self.assertEqual([sorted(row["where"]) for row in found["similar"]], [["shop/a.py:1-21", "shop/b.py:1-21"], ["shop/p.py:1-10", "shop/q.py:1-10"]],
                         "a body shaped alike under other names is a copy, not a similar definition")
        self.assertEqual([row["where"] for row in found["enumerated"]], [["shop/b.py:22", "shop/d.py:2"], ["shop/j.py:2", "shop/l.py:1"]])
        self.assertEqual(found["branched"], [], "functions under 12 branches are not flagged")
        patchy = "def dispatch(x):\n" + "".join(f"    if x == {n}:\n        return {n}\n" for n in range(12)) + "    return -1\n"
        self.commit({"shop/patchy.py": patchy})
        out = io.StringIO()
        with redirect_stdout(out):
            doctor.main(["slim", "--tree", "HEAD"])
        branched = json.loads(out.getvalue())["branched"]
        self.assertEqual(branched, [{"where": ["shop/patchy.py:1-26 dispatch"], "lines": 26, "branches": 12}])
        ev = self.evidence.parent / "arch-ev"
        doctor.main(["scope", str(ev), "architecture", "--items", "structure,gates", "--objects", "shop", "--tree", "HEAD"])
        self.assertEqual(doctor.rows(ev)[-1]["theme"], "architecture")

    def test_a_repair_of_javascript_is_rechecked_by_its_node_tests(self):
        test = ('import assert from "node:assert/strict";\nimport { test } from "node:test";\n'
                'import { total } from "./total.mjs";\ntest("total", () => assert.equal(total(2), 4));\n')
        self.commit({"web/total.mjs": "export const total = (n) => n;\n"})
        repair = self.commit({"web/total.mjs": "export const total = (n) => n * 2;\n", "web/total.test.mjs": test})
        self.call("recheck", repair, "--tree", "HEAD")
        self.assertEqual(doctor.rows(self.evidence)[-1]["verdict"], "confirmed")
        # Without the repair the test throws instead of asserting: that says nothing.
        self.commit({"web/total.mjs": "export const total = (n) => n.x.y;\n"})
        repair = self.commit({"web/total.mjs": "export const total = (n) => n * 2;\n",
                              "web/total.test.mjs": test.replace("total(2)", "total({})").replace("4)", "NaN)")})
        self.call("recheck", repair, "--tree", "HEAD")
        self.assertEqual(doctor.rows(self.evidence)[-1]["verdict"], "undecided")
        # A package whose lock no checkout's install holds says so.
        self.commit({"web/package-lock.json": json.dumps({"packages": {"node_modules/widgets": {"version": "1.0.0"}}}),
                     "web/total.mjs": "export const total = (n) => n;\n"})
        repair = self.commit({"web/total.mjs": "export const total = (n) => n * 2;\n", "web/total.test.mjs": test})
        self.call("recheck", repair, "--tree", "HEAD")
        self.assertTrue(doctor.rows(self.evidence)[-1]["outcomes"]["fixed"]["why"].startswith("no install of web at its lock"))
        # A test that never ends: at the timeout node:test's process for its file goes too.
        mark = f"hang{os.getpid()}"
        hung = self.commit({"web/total.mjs": "export const total = (n) => n * 3;\n",
                            f"web/{mark}.test.mjs": 'import { test } from "node:test";\ntest("t", () => { for (;;); });\n'})
        self.call("recheck", hung, "--tree", "HEAD", "--timeout", "3")
        left = [line.split()[0] for line in subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True,
                                                            text=True).stdout.splitlines() if mark in line]
        for pid in left:
            os.kill(int(pid), signal.SIGKILL)
        self.assertEqual(left, [])

    def test_a_probe_reads_an_install_its_lock_names(self):
        lock = {"packages": {"": {}, "node_modules/widgets": {"version": "2.0.0"}}}
        self.commit({"web/package.json": '{"type": "module", "dependencies": {"next": "16"}}\n',
                     "web/package-lock.json": json.dumps(lock),
                     "web/view.mjs": 'import { label } from "widgets";\nexport const shown = () => label("held");\n'})
        other = self.home / "other"
        self.git("worktree", "add", "-q", "--detach", other, "HEAD")
        for home, version in ((self.repo, "1.0.0"), (other, "2.0.0")):  # installed, never committed; this one stale
            (home / "web/node_modules/widgets").mkdir(parents=True)
            (home / "web/node_modules/.package-lock.json").write_text(json.dumps(
                {"packages": {"node_modules/widgets": {"version": version}}}))
            (home / "web/node_modules/widgets/package.json").write_text('{"type": "module", "main": "index.js"}\n')
            (home / "web/node_modules/widgets/index.js").write_text(
                f"export const label = (state) => `{version}`[0] === '2' ? `[${{state}}]` : state;\n")
        node = ("import subprocess\ndef probe():\n    return subprocess.run(['node', '--input-type=module', '-e', "
                "'import { shown } from \"./view.mjs\"; console.log(shown())'], cwd='web', capture_output=True, "
                "text=True).stdout.strip(), '[held]'\n")
        self.assertEqual(self.probed(node, "--tree", "HEAD")["main"]["state"], "holds")
        # A Next package's install is a copy inside the tree, not a link out of it, which Turbopack refuses.
        inside = ("import os\ndef probe():\n    return os.path.realpath('web/node_modules/widgets/index.js')"
                  ".startswith(os.getcwd() + os.sep), True\n")
        self.assertEqual(self.probed(inside, "--tree", "HEAD")["main"]["state"], "holds")

    def test_node_reach_is_the_checkout_s_scripts_not_a_build_s(self):
        with tempfile.TemporaryDirectory() as name:
            ran = {"functions": [{"ranges": [{"count": 1}]}, {"ranges": [{"count": 1}]}]}
            (Path(name) / "coverage-1.json").write_text(json.dumps({"result": [
                {**ran, "url": "file:///repo/web/view.mjs?hash=abc"},
                {**ran, "url": "file:///repo/docs-site/.next/server/page.js"}]}))
            self.assertEqual(doctor.node_ran(Path(name)), {os.path.realpath("/repo/web/view.mjs")})

    def test_the_sandbox_runtime_is_ci_s_image_by_digest_or_nothing(self):
        # The product's --runtime takes only a registry digest, which an image built here never has: no
        # pull means no runtime, at once, not after an hour's build that cannot yield one.
        digest = f"{doctor.RUNTIME}@sha256:" + "0" * 64
        workflow = b"on:\n  push:\n    paths:\n      - engine/**\n"
        for pulled in (True, False):
            calls: list[tuple[str, ...]] = []

            def docker(*argv: str, timeout: float = 600, check: bool = True) -> str:
                calls.append(argv)
                if argv[0] == "pull":
                    return "pulled\n" if pulled else ""
                if argv[:2] == ("image", "inspect"):
                    return json.dumps([digest])
                raise AssertionError(argv)

            with mock.patch.object(doctor, "git", side_effect=[workflow, b"abc\n"]), \
                    mock.patch.object(doctor, "docker", side_effect=docker), self.subTest(pulled=pulled):
                if pulled:
                    self.assertEqual(doctor.image_of("HEAD"), digest)
                else:
                    with self.assertRaisesRegex(SystemExit, "exec-sha-abc"):
                        doctor.image_of("HEAD")
                    self.assertEqual([argv[0] for argv in calls], ["pull"])

    @unittest.skipUnless(shutil.which("docker"), "needs Docker")
    @unittest.skipUnless(BINARY, SKIP)
    def test_sandbox_down_removes_what_the_sandbox_made_and_nothing_else(self):
        """#6431: `main` read a --tree that sandbox-down does not take, so it ended before it removed anything."""
        self.enterContext(contextlib.chdir(ROOT))
        self.evidence = tempdir(self.addCleanup, dir=str(scratch()))
        box, kept = self.evidence / "sandbox", self.evidence / "evidence.jsonl"
        (box / "home").mkdir(parents=True)
        kept.write_text("")
        state = {"home": str(box / "home")}
        for name in ("research", "paper"):
            state[name] = doctor.product(ROOT, box / "home", "ledger", "init", "--name", f"doctor-{name}", "--kind",
                                         "temporary", "--holds", name, "--service-root", str(box / name), timeout=120)["profile"]
        servers = [int((box / name / "server.pid").read_text()) for name in ("research", "paper")]

        def running() -> list[int]:
            found = subprocess.run(["ps", "-ww", "-o", "pid=,args=", "-p", ",".join(map(str, servers))],
                                   capture_output=True, text=True, check=False).stdout
            return [int(line.split()[0]) for line in found.splitlines() if str(box) in line]
        self.addCleanup(lambda: [os.kill(pid, signal.SIGTERM) for pid in running()])
        self.assertEqual(sorted(running()), sorted(servers))
        mine, other = (f"doctor-test-{uuid.uuid4().hex[:12]}" for _ in range(2))
        state["label"] = f"trade.paper.ledger={mine}"
        (box / "sandbox.json").write_text(json.dumps(state))
        with tarfile.open(self.home / "empty.tar", "w"):
            pass
        doctor.docker("import", str(self.home / "empty.tar"), mine)
        self.addCleanup(doctor.docker, "image", "rm", "--force", mine, check=False)
        for name in (mine, other):
            self.addCleanup(doctor.docker, "network", "rm", name, check=False)
            self.addCleanup(doctor.docker, "rm", "--force", name, check=False)
            doctor.docker("network", "create", "--internal", "--label", f"trade.paper.ledger={name}", name)
            doctor.docker("create", "--name", name, "--label", f"trade.paper.ledger={name}", mine, "none")

        removed = json.loads(self.call("sandbox-down"))
        self.assertEqual([len(removed["containers"]), len(removed["networks"])], [1, 1])
        self.assertEqual(removed["services_stopped"], ["research", "paper"])
        self.assertEqual(running(), [])
        self.assertEqual(list(self.evidence.iterdir()), [kept])
        for kind in ("container", "network"):
            self.assertEqual([bool(doctor.docker(kind, "inspect", name, check=False)) for name in (mine, other)],
                             [False, True], kind)
