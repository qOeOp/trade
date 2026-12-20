"""replay analyze: an Agent's script in a replay stage's isolated container, reading a copy of itself, its inputs and
the product's market and shared packages at /work, writing only /reports."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from replay import analysis, seams
from runtime import container, image, pairing
from tests.helpers import refused
from tests.replay.test_stage_command import IDENTITY


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        tmp = patch.dict(os.environ, {"TMPDIR": str(self.root)})
        tmp.start()
        self.addCleanup(tmp.stop)
        tempfile.tempdir = None
        self.addCleanup(setattr, tempfile, "tempdir", None)
        for target, value in ((image, "resolve"), (pairing, "check")):
            patcher = patch.object(target, value, (lambda ref=None: IDENTITY) if value == "resolve" else (lambda _: None))
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.root / "probe.py").write_text("print('x')")
        (self.root / "in").mkdir()
        (self.root / "in" / "bars.csv").write_text("1")

    def test_the_script_sees_copies_and_writes_only_reports(self):
        seen = {}

        def run(command, stdout, stderr, timeout):
            mounts = [value.split(",") for flag, value in zip(command, command[1:], strict=False) if flag == "--mount"]
            work = Path(next(item for item in next(m for m in mounts if "target=/work" in m)
                             if item.startswith("source=")).removeprefix("source="))
            seen.update(command=command, mounts=mounts, timeout=timeout, script=(work / "script.py").read_text(),
                        files=sorted(str(path.relative_to(work)) for path in work.rglob("*.py"))[:3],
                        inputs=(work / "inputs" / "bars.csv").read_text(), market=(work / "lib" / "market").is_dir())
            stdout.write(b"done\n")
            return 0
        with seams.use(run=run):
            found, code = analysis.analyze(self.root / "probe.py", self.root / "in", self.root / "out", None, ["--a"])
        self.assertEqual((code, found["exit_code"], found["stdout_tail"]), (0, 0, "done\n"))
        self.assertEqual((seen["script"], seen["inputs"], seen["market"]), ("print('x')", "1", True))
        command = seen["command"]
        self.assertEqual(command[-2:], ["/work/script.py", "--a"])
        self.assertTrue(command[command.index("--name") + 1].startswith("replay-analysis-"))  # docker-api-mcp's names
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertNotIn("--rm", command)  # kept, so its runner reads a memory kill and removes it
        writable = [m for m in seen["mounts"] if "readonly" not in m]
        self.assertEqual(writable, [["type=bind", f"source={(self.root / 'out').resolve()}", "target=/reports"]])
        self.assertEqual(seen["timeout"], analysis.SECONDS)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith("analysis-")], [], "work removed")

    def test_a_failed_or_stopped_script_is_exit_1_with_its_output_kept(self):
        def failing(command, stdout, stderr, timeout):
            stderr.write(b"Traceback\n")
            return 2
        with seams.use(run=failing):
            found, code = analysis.analyze(self.root / "probe.py", None, self.root / "failed", None, [])
        self.assertEqual((code, found["exit_code"], found["stderr_tail"]), (1, 2, "Traceback\n"))
        self.assertEqual((self.root / "failed" / "analysis.stderr.txt").read_text(), "Traceback\n")

        def killed(command, stdout, stderr, timeout):
            raise seams.MemoryLimit(137)
        with seams.use(run=killed):
            self.assertEqual(analysis.analyze(self.root / "probe.py", None, self.root / "oom", None, [])[0]["exit_code"],
                             137)

    def test_a_name_the_script_made_in_reports_is_never_followed(self):
        secret = self.root / "secret.txt"
        secret.write_text("SECRET")

        def linking(command, stdout, stderr, timeout):
            (self.root / "linked" / "analysis.stdout.txt").symlink_to(secret)
            stdout.write(b"real\n")
            return 0
        with seams.use(run=linking):
            found, _ = analysis.analyze(self.root / "probe.py", None, self.root / "linked", None, [])
        self.assertEqual((found["stdout_tail"], found["streams_kept"]), ("real\n", ["analysis.stderr.txt"]))
        self.assertEqual(secret.read_text(), "SECRET")

    def test_a_missing_script_or_inputs_is_refused_before_any_container(self):
        with seams.use(run=lambda *a: self.fail("ran")):
            self.assertEqual(refused(analysis.analyze, self.root / "none.py", None, self.root / "o1", None, []).code,
                             "USAGE_ERROR")
            self.assertEqual(refused(analysis.analyze, self.root / "probe.py", self.root / "probe.py",
                                     self.root / "o2", None, []).code, "USAGE_ERROR")

    def test_the_container_takes_only_reports_writable(self):
        with self.assertRaisesRegex(ValueError, "only /reports may be writable"):
            container.analysis_command(IDENTITY, [(self.root / "in", "/work", False)], [], "replay-analysis-x")


if __name__ == "__main__":
    unittest.main()
