"""replay analyze: an Agent's script in a replay stage's isolated container, reading a copy of itself, its inputs and
the product's market and shared packages at /work, writing only /reports."""

import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from replay import analysis, room, seams, source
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
        self.ledger = SimpleNamespace(service_root=self.root / "service")  # its lock directory holds the reservations
        self.enterContext(seams.use(memory=lambda _: (0, 0, 0, 0)))  # never Docker's own answer (replay.room)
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
            found, code = analysis.analyze(self.ledger, self.root / "probe.py", self.root / "in", self.root / "out", None, ["--a"])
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
            found, code = analysis.analyze(self.ledger, self.root / "probe.py", None, self.root / "failed", None, [])
        self.assertEqual((code, found["exit_code"], found["stderr_tail"]), (1, 2, "Traceback\n"))
        self.assertEqual((self.root / "failed" / "analysis.stderr.txt").read_text(), "Traceback\n")

        def killed(command, stdout, stderr, timeout):
            raise seams.MemoryLimit(137)
        with seams.use(run=killed):
            self.assertEqual(analysis.analyze(self.ledger, self.root / "probe.py", None, self.root / "oom", None, [])[0]["exit_code"],
                             137)

    def test_it_holds_room_among_the_hosts_replays_and_waits_while_there_is_none(self):
        """#6187: the analysis started a container at the stage limit with no reservation. If this fails, an analysis
        beside a full room puts the limits past the engine's memory, and the kernel kills a replay's stage."""
        reservations, limit = room.Reservations(self.ledger, lambda _: (0, 0, 0, 0)), container.STAGE_MEMORY_BYTES
        (other, _), held, waits = reservations.take(reservations.fits(limit)), [], threading.Event()

        def run(command, stdout, stderr, timeout):
            held.append((reservations.held(), command[command.index("--memory") + 1]))
            self.assertIn(f"{container.ROOM}={reservations.label}", command, "#6188: labelled as this place's")
            return 0

        class Progress(io.StringIO):
            def write(self, text):
                if "waits for room" in text:
                    waits.set()
                return super().write(text)
        done = []
        with (patch.object(room, "POLL", 0.05), contextlib.redirect_stderr(Progress()),
              seams.use(run=run, memory=lambda _: (limit + room.MARGIN, 0, 0, 0))):  # an engine with room for one replay
            analysing = threading.Thread(target=lambda: done.append(analysis.analyze(
                self.ledger, self.root / "probe.py", None, self.root / "waited", None, [])))
            analysing.start()
            self.assertTrue(waits.wait(30), "the analysis waits for the running replay's room")
            self.assertEqual(held, [], "no container started while it waited")
            reservations.release(other)
            analysing.join(30)
        self.assertEqual((done[0][1], held), (0, [(limit, container.STAGE_MEMORY)]), "it ran holding its own limit")
        self.assertEqual(reservations.held(), 0, "its reservation went with it")

    def test_a_killed_analysis_leaves_no_container_running(self):
        """#6352: its time limit ended with it, so its container ran on, holding memory no reservation counted."""
        log, docker = self.root / "docker.log", self.root / "bin" / "docker"
        docker.parent.mkdir()
        docker.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
        docker.chmod(0o755)
        script = ("import json, pathlib, sys, time; from replay import analysis, seams; from runtime import container\n"
                  "root, ends = pathlib.Path(sys.argv[2]), sys.argv[3] == 'ends'\n"
                  "def run(command, *_):\n"
                  "    print(command[command.index('--name') + 1], flush=True)\n"
                  "    return 0 if ends else time.sleep(600)\n"
                  "with seams.use(run=run):\n"
                  "    analysis.run(json.loads(sys.argv[1]), root / 'probe.py', None, root / sys.argv[3], [],\n"
                  "                 held=container.Held('1' * 16, 2**30))\n")
        for how, calls in (("ends", ""), ("killed", "rm --force {}\n")):
            with self.subTest(how):
                child = subprocess.Popen([sys.executable, "-c", script, json.dumps(IDENTITY), str(self.root), how],
                                         cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE, text=True,
                                         env={**os.environ, "PATH": f"{docker.parent}:{os.environ['PATH']}"}, start_new_session=True)
                self.addCleanup(lambda child=child: child.poll() is None and child.kill())
                name = child.stdout.readline().strip()
                child.stdout.close()
                if how == "killed":
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait(60)
                until = time.monotonic() + 30
                while calls and not (log.exists() and log.read_text()) and time.monotonic() < until:
                    time.sleep(0.05)
                self.assertEqual(log.read_text() if log.exists() else "", calls.format(name))

    def test_the_source_reader_runs_at_a_limit_that_needs_no_room(self):
        seen = []

        def run(command, stdout, stderr, timeout):
            seen.append(command[command.index("--memory") + 1])
            return 1
        with seams.use(run=run), patch.object(source, "allowed", lambda *_: None):
            self.assertEqual(refused(source.source, self.ledger, "image", "engine/run.py").code, "TOOL_FAILED")
        self.assertEqual(seen, ["256m"])

    def test_a_name_the_script_made_in_reports_is_never_followed(self):
        secret = self.root / "secret.txt"
        secret.write_text("SECRET")

        def linking(command, stdout, stderr, timeout):
            (self.root / "linked" / "analysis.stdout.txt").symlink_to(secret)
            stdout.write(b"real\n")
            return 0
        with seams.use(run=linking):
            found, _ = analysis.analyze(self.ledger, self.root / "probe.py", None, self.root / "linked", None, [])
        self.assertEqual((found["stdout_tail"], found["streams_kept"]), ("real\n", ["analysis.stderr.txt"]))
        self.assertEqual(secret.read_text(), "SECRET")

    def test_a_missing_script_or_inputs_is_refused_before_any_container(self):
        with seams.use(run=lambda *a: self.fail("ran")):
            self.assertEqual(refused(analysis.analyze, self.ledger, self.root / "none.py", None, self.root / "o1", None, []).code,
                             "USAGE_ERROR")
            self.assertEqual(refused(analysis.analyze, self.ledger, self.root / "probe.py", self.root / "probe.py",
                                     self.root / "o2", None, []).code, "USAGE_ERROR")

    def test_the_container_takes_only_reports_writable(self):
        with self.assertRaisesRegex(ValueError, "only /reports may be writable"):
            container.analysis_command(IDENTITY, [(self.root / "in", "/work", False)], [], "replay-analysis-x")


if __name__ == "__main__":
    unittest.main()
