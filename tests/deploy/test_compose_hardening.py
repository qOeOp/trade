"""Every long-lived compose service drops all capabilities and gains none on exec (#4202)."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from deploy import setup
from deploy.release_host import COMPOSE

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
ENV = ("TRADE_SERVICE_IMAGE=s\nTRADE_IDE_IMAGE=i\nTRADE_RUNTIME_IMAGE=r\nTRADE_UID=1\nTRADE_GID=1\nTRADE_DATA=/data\n"
       "TRADE_RESEARCH_ORIGIN=o/r\n")
# The one capability a service keeps; deploy/compose.yaml says why.
KEPT = {"ide": ["DAC_READ_SEARCH"], "docker-api": ["DAC_READ_SEARCH"], "docker-api-mcp": ["DAC_READ_SEARCH"],
        "docker-api-live": ["DAC_READ_SEARCH"]}


@unittest.skipUnless(shutil.which("docker"), "needs Docker Compose")
class Hardening(unittest.TestCase):
    def services(self, *files: str, profiles: tuple = ("*",)) -> dict:
        with tempfile.TemporaryDirectory() as root:
            env = Path(root) / "trade.env"
            env.write_text(ENV)
            command = ["docker", "compose", "--env-file", str(env), *(arg for name in profiles for arg in ("--profile", name))]
            for name in files:
                command += ["-f", str(DEPLOY / name)]
            result = subprocess.run([*command, "config", "--format", "json"], capture_output=True, text=True,
                                    timeout=60, check=True)
        return json.loads(result.stdout)["services"]

    def test_workstation_and_remote_services_drop_every_capability(self):
        for files in (("compose.yaml",), COMPOSE):  # the workstation's, then the release host's
            for name, service in self.services(*files).items():
                with self.subTest(files=files, service=name):
                    self.assertEqual(service.get("cap_drop"), ["ALL"])
                    self.assertEqual(service.get("cap_add", []), KEPT.get(name, []))
                    self.assertIn("no-new-privileges:true", service.get("security_opt", []))

    def test_the_release_hosts_whole_project_up_starts_only_its_own_services(self):
        """README.md step 5 runs `up` before install-exec.sh: neither the execution interface (its own profile, whose
        socket directory install-exec.sh makes) nor the workstation's Live control and its Docker API start there."""
        self.assertEqual(set(self.services(*COMPOSE, profiles=())),
                         {"ledger", "docker-api", "paper-router"})
        self.assertIn("exec", self.services(*COMPOSE, profiles=("exec",)))

    def test_the_release_host_publishes_no_port(self):
        self.assertEqual([name for name, service in self.services(*COMPOSE, profiles=("exec", "local-research-import")).items()
                          if service.get("ports")], [])

    def test_the_setup_container_starts_every_service_the_workstation_runs_by_default(self):
        """A service it never names stays on the version before (#5914: live and docker-api-live)."""
        self.assertLessEqual(set(self.services("compose.yaml", profiles=("mcp",))), {*setup.FIRST, setup.MARKET_IMPORT})


if __name__ == "__main__":
    unittest.main()
