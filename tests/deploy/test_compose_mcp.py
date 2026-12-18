"""The mcp service in deploy/compose.yaml: off by default, alone with ledger on its networks, and alone with the
research writer's service file. If this fails, the unauthenticated MCP service either starts on every deployment, is
reachable from ide, paper or market-import, or another container holds the research writer."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
ENV = "TRADE_SERVICE_IMAGE=s\nTRADE_IDE_IMAGE=i\nTRADE_RUNTIME_IMAGE=r\nTRADE_UID=1\nTRADE_GID=1\nTRADE_DATA=/data\n"


@unittest.skipUnless(shutil.which("docker"), "needs Docker Compose")
class McpServiceTests(unittest.TestCase):
    def config(self, *profiles: str) -> dict:
        with tempfile.TemporaryDirectory() as root:
            env = Path(root) / "trade.env"
            env.write_text(ENV)
            command = ["docker", "compose", "--env-file", str(env), "-f", str(DEPLOY / "compose.yaml")]
            for profile in profiles:
                command += ["--profile", profile]
            result = subprocess.run([*command, "config", "--format", "json"], capture_output=True, text=True,
                                    timeout=60, check=True)
        return json.loads(result.stdout)

    def test_it_is_off_unless_its_profile_is_named(self) -> None:
        self.assertNotIn("mcp", self.config()["services"])
        self.assertIn("mcp", self.config("mcp")["services"])

    def test_its_networks_hold_only_it_and_ledger(self) -> None:
        config = self.config("mcp")
        members = {name: sorted(service.get("networks") or {"default": None})
                   for name, service in config["services"].items()}
        self.assertEqual(members["mcp"], ["mcp", "research"])
        self.assertEqual(sorted(name for name, networks in members.items() if "mcp" in networks), ["mcp"])
        self.assertEqual(sorted(name for name, networks in members.items() if "research" in networks),
                         ["ledger", "mcp"])
        for network in ("mcp", "research"):
            self.assertTrue(config["networks"][network].get("internal"), network)
        self.assertEqual(config["services"]["mcp"].get("ports", []), [])

    def test_its_memory_and_processes_are_capped(self) -> None:
        service = self.config("mcp")["services"]["mcp"]
        self.assertTrue(service.get("mem_limit"))
        self.assertEqual(service.get("memswap_limit"), service.get("mem_limit"))
        self.assertTrue(service.get("pids_limit"))

    def test_only_it_mounts_the_research_writers_service_file(self) -> None:
        config = self.config("mcp")
        profile = json.loads(config["configs"]["mcp-research"]["content"])
        self.assertEqual(profile["service"], "/run/trade/ledger-researchers")
        self.assertIsNone(profile["kind"])  # it never publishes; ledger does
        mounts = {volume["target"]: volume for volume in config["services"]["mcp"]["volumes"]}
        self.assertTrue(mounts["/run/trade/ledger-researchers"].get("read_only"))
        self.assertEqual(mounts["/run/trade/ledger-researchers"]["source"], "trade-ledger-researchers")
        self.assertNotIn("/run/trade/ledger-readers", mounts)
        mounting = sorted(name for name, service in config["services"].items()
                          if any(volume.get("source") == "trade-ledger-researchers" for volume in service.get("volumes", [])))
        self.assertEqual(mounting, ["ledger", "mcp"])
        ledger = config["services"]["ledger"]
        self.assertIn("--researchers=/var/lib/trade-researchers", ledger["command"])
        self.assertIn({"type": "volume", "source": "trade-ledger-researchers", "target": "/var/lib/trade-researchers",
                       "volume": {}}, ledger["volumes"])

if __name__ == "__main__":
    unittest.main()
