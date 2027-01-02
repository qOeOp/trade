"""Every long-lived compose service drops all capabilities and gains none on exec (#4202)."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from deploy import setup
from deploy.release_host import COMPOSE
from deploy.update import Docker

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
ENV = ("TRADE_SERVICE_IMAGE=s\nTRADE_IDE_IMAGE=i\nTRADE_RUNTIME_IMAGE=r\nTRADE_UID=1\nTRADE_GID=1\nTRADE_DATA=/data\n"
       "TRADE_RESEARCH_ORIGIN=o/r\nTRADE_GITHUB_CLIENT_ID=c\nTRADE_GITHUB_ORG=o\nTRADE_GITHUB_TEAM=t\n"
       "TRADE_GITHUB_CLIENT_SECRET_FILE=/dev/null\nTRADE_OAUTH_COOKIE_SECRET_FILE=/dev/null\nTRADE_DOMAIN=d.test\n")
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
                         {"ledger", "docker-api", "ide-router", "paper-router", "oauth2", "edge"})
        self.assertIn("exec", self.services(*COMPOSE, profiles=("exec",)))

    def test_the_setup_container_reads_every_service_and_data_directory_of_the_workstation(self):
        """One it does not name stays on the version before (#5914), or dockerd makes its directory as root (#5678)."""
        with tempfile.TemporaryDirectory() as root:
            data = Path(root).resolve() / "cost$-data"
            data.mkdir()
            values = {**dict.fromkeys(setup.IMAGES, "i"), **setup.first_env(data / ".env", data, False)}
            services, directories = setup.defined(Docker(), data / ".env", values, DEPLOY / "compose.yaml", data)
            self.assertEqual([*data.iterdir()], [])
            with self.assertRaisesRegex(RuntimeError, "invalid hostPort: abc"):
                setup.defined(Docker(), data / ".env", {**values, "TRADE_IDE_PORT": "abc"}, DEPLOY / "compose.yaml", data)
        self.assertLessEqual({"live", "docker-api-live", "mcp", "docker-api-mcp", setup.MARKET_IMPORT}, {*services})
        self.assertLessEqual({data / name for name in ("dolt", "dolt/paper", "dolthub", "mcp-tmp", "notices")}, {*directories})
        self.assertNotIn(Path("/var/run/docker.sock"), directories)


if __name__ == "__main__":
    unittest.main()
