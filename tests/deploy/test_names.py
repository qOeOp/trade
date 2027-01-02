"""If this fails, the control code looks for a container, network or volume compose does not make (deploy/names.py), the
entry finds no services, or setup starts beside a deployment of before 0.10."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from deploy import names
from deploy.release_host import COMPOSE, SERVICES
from entry import docker_api
from tests.deploy.test_compose_hardening import DEPLOY, ENV


@unittest.skipUnless(shutil.which("docker"), "needs Docker Compose")
class ComposeNames(unittest.TestCase):
    def config(self, *files: str) -> dict:
        with tempfile.TemporaryDirectory() as root:
            env = Path(root) / "trade.env"
            env.write_text(ENV)
            result = subprocess.run(["docker", "compose", "--env-file", str(env), "--profile", "*",
                                     *(arg for name in files for arg in ("-f", str(DEPLOY / name))), "config", "--format",
                                     "json"], capture_output=True, text=True, timeout=60, check=True,
                                    env={key: value for key, value in os.environ.items() if key != "COMPOSE_PROJECT_NAME"})
        return json.loads(result.stdout)

    def test_every_service_network_and_volume_has_the_tables_name(self):
        for files in (("compose.yaml",), COMPOSE):
            found = self.config(*files)
            self.assertEqual(found["name"], names.PROJECT)
            self.assertEqual({key: item.get("container_name") for key, item in found["services"].items()},
                             {key: names.container(key) for key in found["services"]})
            self.assertEqual({key: item["name"] for key, item in found["networks"].items()},
                             {key: names.network(key) for key in found["networks"]})
            self.assertEqual({key: item["name"] for key, item in found["volumes"].items()},
                             {key: names.volume(key.removeprefix("trade-")) for key in found["volumes"]})
        self.assertLessEqual({name for _, name, _ in SERVICES}, {item["container_name"] for item in found["services"].values()})

    def test_the_entry_s_services_and_network_are_compose_s(self):
        found = self.config("compose.yaml")
        self.assertLessEqual({docker_api.MCP, docker_api.LEDGER, docker_api.IDE}, set(found["services"]))
        self.assertIn(docker_api.MCP, found["services"][docker_api.MCP]["networks"])
        self.assertEqual(docker_api.PROJECTS, (names.PROJECT, names.BEFORE_0_10))


class BeforeTheNames(unittest.TestCase):
    def test_a_deployment_of_before_0_10_is_seen_by_its_containers_or_its_ledger(self):
        for held, found in (((), False), (("ps",), True), (("volume",), True)):
            said = {"ps": "id", "volume": "trade-ide_trade-dolt-data"}
            self.assertEqual(names.before_0_10(lambda *args: said[args[0]] if args[0] in held else ""), found)


if __name__ == "__main__":
    unittest.main()
