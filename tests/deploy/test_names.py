"""If this fails, the control code looks for a container, network or volume compose does not make (deploy/names.py), the
entry finds no services, or the move from 0.9 removes the ledger's volume or a volume of someone else's."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from deploy import names
from deploy.release_host import COMPOSE, SERVICES
from deploy.update import Cutover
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
        self.assertEqual(docker_api.PROJECTS, (names.PROJECT, names.EARLIER))


class Engine:
    """An engine holding containers, networks and volumes by name; `used` volumes and networks refuse removal."""

    def __init__(self, containers=(), networks=(), volumes=(), used=()):
        self.containers, self.networks, self.volumes, self.used = set(containers), set(networks), set(volumes), set(used)
        self.calls: list[tuple] = []

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[:2] == ("ps", "-aq"):
            return "\n".join(name for name in self.containers if args[-1].endswith(f"={name.split('-ledger')[0]}"))
        if args[1:2] == ("ls",):
            return "\n".join(sorted(self.networks if args[0] == "network" else self.volumes))
        if args[:2] == ("network", "inspect"):
            return "entry1 entry2 "
        if args[0] == "rm":
            self.containers -= set(args[2:])
        if args[1:2] == ("rm",) and args[2] not in self.used:
            (self.networks if args[0] == "network" else self.volumes).discard(args[2])
        return ""


class MoveFromTheEarlierNames(unittest.TestCase):
    def test_the_deployment_in_place_is_the_earlier_project_while_it_holds_a_container_or_the_ledger(self):
        self.assertEqual(names.in_place(Engine()), names.PROJECT)
        self.assertEqual(names.in_place(Engine(["atelier-ledger"], volumes=["atelier-dolt-data"])), names.PROJECT)
        self.assertEqual(names.in_place(Engine(["trade-ide-ledger-1"])), names.EARLIER)
        # `docker compose down` removed its containers: its ledger is still the one in use, not an empty new one.
        self.assertEqual(names.in_place(Engine(volumes=["trade-ide_trade-dolt-data"])), names.EARLIER)

    def test_only_the_earlier_project_s_own_go_never_its_ledger_and_what_is_used_stays(self):
        kept = {"trade-ide_trade-dolt-data", "trade-ide_other", "atelier-ledger-readers"}
        gone = {names.volume(key, names.EARLIER) for key in names.EARLIER_VOLUMES}
        self.assertIn("trade-ide_trade-ide-agent", gone)
        used = "trade-ide_trade-ledger-readers"
        docker = Engine(["trade-ide-ledger-1", "atelier-ledger"], ["trade-ide_default", "trade-ide_mcp", "atelier-mcp"],
                        kept | gone, [used, "trade-ide_default"])
        cutover = Cutover(docker, Path("/e"), Path("/d"), "a" * 40, "s")
        cutover.retire()
        self.assertEqual(docker.containers, {"atelier-ledger"})
        self.assertEqual(docker.volumes, kept | {used})
        self.assertEqual(docker.networks, {"trade-ide_default", "atelier-mcp"})
        self.assertEqual([call[-1] for call in docker.calls if call[:2] == ("network", "disconnect")],
                         ["entry1", "entry2"], "open sessions' entries, of the mcp network alone")
        cutover.retire()  # again, after an interruption


if __name__ == "__main__":
    unittest.main()
