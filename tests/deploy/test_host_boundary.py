"""How the release host's code reads what Docker answers, over a stand-in for the `docker` process (which answers whatever
`--format` asks): if this fails, every release or service move could fail on the first real host, or never happen,
while tests of fake hosts pass (#6018)."""

import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from deploy import services
from deploy.paper_host import CONTROLLER_PROBE, PaperHost, lifecycle_barrier, runtime_default
from deploy.release_host import Config, DockerHost
from deploy.exec_host import ReaderFailure

RUNTIME = "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64


class DockerProcess:
    """`subprocess.run` of `docker`, as the process behaves: bytes unless `text`, an exit code, never an exception."""

    def __init__(self, answers: dict):
        self.answers = answers  # by the arguments' first words, or a function of the arguments

    def __call__(self, command, *, text=False, check=False, **kwargs):
        args = command[command.index("unix:///var/run/docker.sock") + 1:]
        for words, answer in self.answers.items():
            if args[:len(words)] == list(words):
                out = answer(args) if callable(answer) else answer
                out = out if isinstance(out, bytes) else out.encode()
                return subprocess.CompletedProcess(command, 0, out.decode() if text else out, "" if text else b"")
        error = f"no such: {args}"
        return subprocess.CompletedProcess(command, 1, "" if text else b"", error if text else error.encode())


class HostBoundaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)

    def docker(self, answers: dict) -> None:
        patcher = patch("deploy.release_host.subprocess.run", DockerProcess(answers))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_inline_config_is_read_from_docker_cp_s_archive(self):
        held, archive = b"bars: 2020-01\n", io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as out:
            info = tarfile.TarInfo("market")
            info.size = len(held)
            out.addfile(info, io.BytesIO(held))
        self.docker({("cp",): archive.getvalue()})
        self.assertEqual(services.content(DockerHost(Config(state=self.state)), "x", "/market"), "bars: 2020-01\n")

    def test_a_paper_controller_is_healthy_only_with_its_runs_and_its_route(self):
        def host(runs=True, active=True):
            def answer(args):
                self.assertEqual(args[2:5], ["python", "-c", CONTROLLER_PROBE])
                return json.dumps({"status": 200, "runs": runs} if args[5] == "/api/paper/runs"
                                  else {"status": 200, "runtime": RUNTIME, "active": active})

            self.docker({("exec",): answer, ("inspect",): json.dumps(["paper", "serve", f"--runtime={RUNTIME}"])})
            return PaperHost(Config(state=self.state))

        with patch.object(PaperHost, "disk_route", return_value="controller"):
            host().controller_health("controller")
            host(active=False).controller_health("a candidate not routed yet")
            for wrong in ({"runs": False}, {"active": False}):
                with self.subTest(wrong), self.assertRaises(ReaderFailure):
                    host(**wrong).controller_health("controller")

    def test_new_runs_need_a_runtime_image_by_digest(self):
        self.assertEqual(runtime_default(["paper", "serve", "--runtime", RUNTIME]), RUNTIME)
        for command in ([], ["--runtime=ghcr.io/qoeop/trade-runtime:main"]):
            with self.subTest(command), self.assertRaisesRegex(RuntimeError, "no fixed runtime"):
                runtime_default(command)


class LifecycleBarrierTests(unittest.TestCase):
    """The lock holder is a real process speaking paper/release.py's protocol."""

    HOLDER = """import sys
print("locked", flush=True)
for number, line in enumerate(sys.stdin):
    if number >= LASTS: sys.exit(0)  # the process ends well: only the ping tells
    print("held", flush=True)
"""

    def command(self, lasts: int = 99, code: str | None = None) -> list[str]:
        return [sys.executable, "-c", code or self.HOLDER.replace("LASTS", str(lasts))]

    def test_it_is_held_until_the_block_ends_and_its_holder_then_exits(self):
        with lifecycle_barrier(self.command()) as held:
            held()
        with self.assertRaisesRegex(RuntimeError, "did not release cleanly"), \
                lifecycle_barrier(self.command(code=self.HOLDER.replace("LASTS", "99") + "sys.exit(1)")) as held:
            held()

    def test_a_lock_never_taken_or_lost_is_never_passed_over(self):
        with self.assertRaisesRegex(RuntimeError, "barrier"), \
                lifecycle_barrier(self.command(code="raise SystemExit(1)")):
            self.fail("entered without the lock")
        with self.assertRaisesRegex(RuntimeError, "barrier"), lifecycle_barrier(self.command(lasts=1)) as held:
            held()
            self.fail("the lock was lost")


if __name__ == "__main__":
    unittest.main()
