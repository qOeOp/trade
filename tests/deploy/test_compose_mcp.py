"""The mcp service in deploy/compose.yaml: off by default, alone with ledger on its networks, and alone with the
research writer's service file. If this fails, the unauthenticated MCP service either starts on every deployment, is
reachable from ide, paper or market-import, or another container holds the research writer."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
ENV = "TRADE_SERVICE_IMAGE=s\nTRADE_IDE_IMAGE=i\nTRADE_RUNTIME_IMAGE=r\nTRADE_UID=1\nTRADE_GID=1\nTRADE_DATA=/data\n"


@unittest.skipUnless(shutil.which("docker"), "needs Docker Compose")
class McpServiceTests(unittest.TestCase):
    def config(self, *profiles: str, named: str = "") -> dict:
        with tempfile.TemporaryDirectory() as root:
            env = Path(root) / "trade.env"
            env.write_text(ENV + named)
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
        self.assertEqual(members["mcp"], ["docker-api-mcp", "mcp", "research"])
        self.assertEqual(sorted(name for name, networks in members.items() if "mcp" in networks), ["mcp"])
        self.assertEqual(sorted(name for name, networks in members.items() if "research" in networks),
                         ["ledger", "mcp"])
        self.assertEqual(sorted(name for name, networks in members.items() if "docker-api-mcp" in networks),
                         ["docker-api-mcp", "mcp"])
        for network in ("mcp", "research", "docker-api-mcp"):
            self.assertTrue(config["networks"][network].get("internal"), network)
        self.assertEqual(config["services"]["mcp"].get("ports", []), [])

    def test_a_memory_limit_is_the_users_own_else_the_one_setup_sized_else_a_16_gib_engines(self) -> None:
        sized = "TRADE_SIZED_LEDGER_MEMORY=8192m\nTRADE_SIZED_MCP_MEMORY=8192m\nTRADE_SIZED_MARKET_IMPORT_MEMORY=4096m\n"
        for named, expected in (("", [4, 4, 3]), (sized, [8, 8, 4]),
                                (sized + "TRADE_MCP_MEMORY=16g\nTRADE_LEDGER_MEMORY=\n", [8, 16, 4]),
                                ("TRADE_LEDGER_MEMORY=40g\n", [40, 4, 3])):
            services = self.config("mcp", named=named)["services"]
            self.assertEqual([int(services[name]["mem_limit"]) / 2**30 for name in ("ledger", "mcp", "market-import")],
                             expected, named)
            for name in ("ledger", "mcp", "market-import"):
                self.assertEqual(services[name]["memswap_limit"], services[name]["mem_limit"], name)
            self.assertTrue(services["mcp"].get("pids_limit"))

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

    def test_market_import_takes_each_path_whole_and_splits_the_users_range(self) -> None:
        """A data directory with a space in its name: its paths once reached `market follow` in pieces."""
        service = self.config(named="TRADE_DATA=/data/my disk\nTRADE_MARKET_ARGS=\"--bars-from 2020-01\"\n")["services"]["market-import"]
        with tempfile.TemporaryDirectory() as root:
            python = Path(root) / "python"
            python.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
            python.chmod(0o755)
            shell, *rest = (part.replace("$$", "$") for part in service["command"])
            printed = subprocess.run([shell, *rest], capture_output=True, text=True, check=True, env={
                "PATH": f"{root}:/usr/bin:/bin", "TRADE_MARKET_ARGS": service["environment"]["TRADE_MARKET_ARGS"]}).stdout
        self.assertEqual(printed.splitlines(), [
            "-m", "cli.main", "market", "follow", "--market", "/run/trade/market-import.json",
            "--scope-file", "/data/my disk/market-scope/scope.json",
            "--notice-requests", "/data/my disk/notice-requests/requests.json", "--notice-cache", "/data/my disk/notices",
            "--bars-from", "2020-01"])

    def test_only_it_writes_market_imports_range_and_market_import_reads_it(self) -> None:
        services = self.config("mcp")["services"]
        mounting = {name: [volume.get("read_only", False) for volume in service.get("volumes", [])
                           if volume.get("source") == "/data/market-scope"] for name, service in services.items()}
        self.assertEqual({name: modes for name, modes in mounting.items() if modes},
                         {"mcp": [False], "market-import": [True]})
        self.assertIn("--market-scope=/data/market-scope/scope.json", services["mcp"]["command"])
        command = services["market-import"]["command"]
        given = dict(zip(command[4::2], command[5::2], strict=True))
        self.assertEqual(given["--scope-file"], "/data/market-scope/scope.json")
        for directory, writer in (("/data/notice-requests", "mcp"), ("/data/notices", "market-import")):
            modes = {name: [volume.get("read_only", False) for volume in service.get("volumes", [])
                            if volume.get("source") == directory] for name, service in services.items()}
            self.assertEqual({name: found for name, found in modes.items() if found},
                             {"mcp": [writer != "mcp"], "market-import": [writer != "market-import"]})
        self.assertEqual(services["mcp"]["environment"]["TRADE_NOTICE_CACHE"], "/data/notices")
        self.assertEqual((given["--notice-requests"], given["--notice-cache"]),
                         ("/data/notice-requests/requests.json", "/data/notices"))
        status = {volume["target"]: volume for volume in services["mcp"]["volumes"]}["/run/trade/market-import"]
        self.assertEqual((status["source"], status.get("read_only")), ("trade-market-import", True))

    def test_each_service_taking_a_lock_keeps_it_off_bind_mounts(self) -> None:
        """#5882, #5884: an flock on a Docker Desktop bind mount does not exclude another process, so the history
        tests' locks (mcp), the import lock (market-import, and of the market copies of mcp's and paper's preliminary
        compares) and the backup sync lock (ledger) lie in TRADE_LOCKS, in the container's own file system or on a
        named volume; mcp's ledger service directory is read-only besides."""
        services = self.config("mcp")["services"]
        for name, variable in (("mcp", "TRADE_LOCKS"), ("market-import", "TRADE_LOCKS"), ("ledger", "TRADE_LOCKS"),
                               ("paper", "TRADE_LOCKS"), ("live", "TRADE_LOCKS"), ("live", "TRADE_EXPORTS"),
                               ("paper", "TRADE_EXPORTS"), ("mcp", "TRADE_EXPORTS")):
            place = Path(services[name]["environment"][variable])
            self.assertEqual([volume["type"] for volume in services[name]["volumes"]
                              if place.is_relative_to(volume["target"]) and volume["type"] != "volume"], [], (name, variable))
        # live's exports reach its stages through inputs volumes alone, so its docker-api admits those of each of its
        # replays' temporary roots (live.daily.working), by the root's name (#6550).
        from live import reconcile, wallet_replay
        root = json.loads(self.config("mcp")["configs"]["live-configuration"]["content"])["root"]
        for name in (wallet_replay.TMP, reconcile.TMP):
            self.assertIn(f"--mount-root={root}/{name}", services["docker-api-live"]["command"])
        for name, api in (("paper", "docker-api"), ("mcp", "docker-api-mcp")):
            self.assertIn(f"--mount-root={services[name]['environment']['TMPDIR']}", services[api]["command"])

    def test_what_a_service_is_given_reaches_the_commands_it_runs(self) -> None:
        """#6427: `paper serve` handed its commands the variables of a list that lacked TRADE_LOCKS, so every comparison
        it started was refused LOCK_UNSAFE. Each service that answers by a command line child, with the variables compose
        sets for it, started here as the service starts it; the child prints what it got."""
        from live import daily, serve as live
        from mcp_service import tools
        from paper import comparisons, serve as paper
        run, popen, told = subprocess.run, subprocess.Popen, []
        says = [sys.executable, "-c", "import json, os; print(json.dumps(dict(os.environ)))"]

        def ran(_, **options):
            told.append(run(says, **options))
            return told[-1]

        def watched(command, **options):
            with mock.patch.object(subprocess, "Popen", lambda _, **given: popen(says, **given)):
                told.append(comparisons.watched(command, **options))
            return told[-1]
        controller = paper.Daemon.__new__(paper.Daemon)
        controller.ledger, controller.product = None, DEPLOY.parent
        starts = {"paper": (lambda: controller.cli("start", run=ran),
                            lambda: controller.cli("compare", run=watched, timeout=60)),
                  "live": (lambda: live.command(Path("x"), "overview", None, {}), lambda: daily.local_child(["live"])),
                  "mcp": (lambda: told.append(tools._run(says, None, None)),)}
        services = self.config("mcp")["services"]
        for name, calls in starts.items():
            given = services[name]["environment"]
            for call in calls:
                told.clear()
                with self.subTest(name), mock.patch.dict(os.environ, given), \
                        mock.patch.object(live.subprocess, "run", ran):
                    call()
                    got = json.loads(told[0].stdout)
                    self.assertEqual({key: got.get(key) for key in given}, given)

    def test_its_replays_reach_docker_through_its_own_narrow_instance(self) -> None:
        services = self.config("mcp")["services"]
        mcp, own, paper = services["mcp"], services["docker-api-mcp"], services["docker-api"]
        self.assertEqual(mcp["environment"]["DOCKER_HOST"], "tcp://docker-api-mcp:2375")
        self.assertEqual(mcp["environment"]["TMPDIR"], "/data/mcp-tmp")
        self.assertIn("--sweep-temporary", mcp["command"])  # that directory is mcp's alone (sweep.py)
        self.assertEqual(own["image"], paper["image"])  # one pin moves both
        self.assertIn("--research", own["command"])
        self.assertEqual([item for item in own["command"] if item.startswith("--mount-root")],
                         ["--mount-root=/data/mcp-tmp"])
        self.assertEqual(sorted(volume["target"] for volume in own["volumes"]), ["/data/mcp-tmp", "/var/run/docker.sock"])
        self.assertTrue(all(volume.get("read_only") for volume in own["volumes"] if volume["target"] == "/data/mcp-tmp"))
        for key in ("read_only", "cap_drop", "mem_limit", "pids_limit", "security_opt", "user"):
            self.assertEqual(own.get(key), paper.get(key), key)
        self.assertNotIn("--research", paper["command"])
        self.assertNotIn("docker-api-mcp", self.config()["services"])  # off with mcp

    def test_ledger_can_fill_every_service_file_volume(self) -> None:
        """A named volume takes its first owner and mode from the image's directory: ledger runs as the host user,
        so each volume it writes a service file into is a directory the service image makes world-writable."""
        ledger = self.config("mcp")["services"]["ledger"]
        targets = sorted(volume["target"] for volume in ledger["volumes"]
                         if volume["type"] == "volume" and volume["target"].startswith("/var/lib/"))
        self.assertIn("/var/lib/trade-researchers", targets)
        dockerfile = (DEPLOY / "Dockerfile").read_text(encoding="utf-8")
        service = dockerfile[dockerfile.index(" AS service\n"):dockerfile.index(" AS ide\n")]
        chmod = next(line for line in service.replace("\\\n", " ").splitlines() if "chmod 1777" in line)
        for target in targets:
            self.assertIn(target, chmod.split("chmod 1777", 1)[1].split(), target)

if __name__ == "__main__":
    unittest.main()
