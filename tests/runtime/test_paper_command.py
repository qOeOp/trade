"""If this fails, a paper container could reach the host's network or environment: it must run only the
layout's paper modules, on a named Docker network with a memory limit and the replay stage's hardening, and
pass no variable of the host's."""

from pathlib import Path
import tempfile
import unittest

from engine.config import RUNTIME_CONTRACT
from runtime import container
from tests.helpers import refused


IDENTITY = {"image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64, "image_digest": "sha256:" + "a" * 64,
            "platform": "linux/arm64", "runtime_contract": RUNTIME_CONTRACT}


class PaperCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.reports = (Path(temp.name), "/reports", False)

    def command(self, module="engine.paper", network="trade-paper-x-1", memory="4g", mounts=None, cpus=None,
                name="trade-paper-x-1-runner", labels=None):
        return container.paper_command(IDENTITY, mounts or [self.reports], module, ["--output", "/reports"],
                                       name=name, network=network, memory=memory,
                                       labels=labels or {"trade.paper.id": "1"}, cpus=cpus)

    def option(self, command: list[str], name: str) -> list[str]:
        return [command[index + 1] for index, value in enumerate(command) if value == name]

    def test_a_paper_container_is_detached_on_its_network_with_the_stage_hardening(self):
        command = self.command()
        self.assertIn("--detach", command)
        self.assertNotIn("--rm", command)
        self.assertEqual(self.option(command, "--network"), ["trade-paper-x-1"])
        self.assertEqual((self.option(command, "--memory"), self.option(command, "--memory-swap")), (["4g"], ["4g"]))
        self.assertEqual(self.option(command, "--stop-timeout"), [str(container.PAPER_STOP_SECONDS)])
        for flag in ("--read-only", "--cap-drop", "--pids-limit", "--user", "--pull"):
            self.assertIn(flag, command)
        self.assertEqual(self.option(command, "--env"), ["PYTHONDONTWRITEBYTECODE=1"])
        self.assertEqual(command[-4:], ["-m", "engine.paper", "--output", "/reports"])
        self.assertEqual(self.option(command, "--cpus"), [])
        for cpus in ("0.5", "0.05", "0.10", "2"):
            self.assertEqual(self.option(self.command(cpus=cpus), "--cpus"), [cpus])

    def test_each_refusal(self):
        cases = [({"network": "host"}, "ARGV_INVALID"), ({"network": "bridge"}, "ARGV_INVALID"),
                 ({"network": "none"}, "ARGV_INVALID"), ({"network": "a b"}, "ARGV_INVALID"),
                 ({"memory": "unlimited"}, "ARGV_INVALID"), ({"memory": "0g"}, "ARGV_INVALID"),
                 ({"cpus": "0"}, "ARGV_INVALID"), ({"cpus": "0.0"}, "ARGV_INVALID"),
                 ({"cpus": "0.00"}, "ARGV_INVALID"), ({"cpus": "half"}, "ARGV_INVALID"),
                 ({"name": "a b"}, "ARGV_INVALID"), ({"labels": {1: "1"}}, "ARGV_INVALID"),
                 ({"labels": {"k": 1}}, "ARGV_INVALID"), ({"labels": {"a=b": "1"}}, "ARGV_INVALID"),
                 ({"labels": {"k": "a\nb"}}, "ARGV_INVALID"),
                 ({"module": "engine.run"}, "MODULE_NOT_IN_LAYOUT"),
                 ({"mounts": [(Path(self.reports[0]), "/inputs", True)]}, "REPORTS_MOUNT_MISSING")]
        for options, code in cases:
            with self.subTest(options=options):
                caught = refused(lambda: self.command(**options))
            self.assertEqual(caught.code, code)

    def test_a_replay_stage_cannot_run_a_paper_module(self):
        self.assertEqual(refused(container.container_command, IDENTITY, [self.reports], "engine.paper", [],
                                 "replay-x").code, "MODULE_NOT_IN_LAYOUT")
