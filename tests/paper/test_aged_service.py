"""The real Paper control service on an aged host (docs/plans/simulated-venue-20261227.zh.md, step 3): a pool's run of
ten days with its long account history, beside many sealed runs, in a container with the release host's memory limit.
It lists them after a start and a restart, compares the run with its replay, resumes it once its runner paused and seals
it once it ended, and nothing in the container is killed for memory (#4445). The ledger is real; aged_host.py stands for
what is outside the service: the runner, Docker and Binance. No container can be started there, so a comparison ends where
its export is ready for a replay: the replay has a container and a limit of its own."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

from engine.config import RUNTIME_CONTRACT
from ledger import db, paper as records, strategies
from paper import runs
from runtime import container
from runtime.image import CONTRACT_LABEL
from tests.helpers import ROOT
from tests.ledger.dolt import BINARY, SKIP, Service, service_port, sha, source
from tests.paper import aged_host
from tests.replay.test_stage_command import IMAGE

SEALED, CONTRACTS, DAYS, ACCOUNT_STATES = 100, 200, 10, 200_000
LIMIT = re.search(r'contained\("(\d+m)"', (ROOT / "deploy/paper_host.py").read_text())[1]  # type: ignore[index]
ENVIRONMENT = {"TMPDIR": "/aged", "PYTHONPATH": "/src", "AGED": f"{DAYS} {ACCOUNT_STATES}"}
# What Paper may reserve, whatever this machine has free: a comparison of this run waits for about 9.5 GiB.
MEMINFO = f"MemTotal: {32 * 2**20} kB\nMemAvailable: {24 * 2**20} kB\n"
ASK = "import sys, urllib.request; print(urllib.request.urlopen(sys.argv[1], timeout=600).read().decode())"


@unittest.skipUnless(BINARY, SKIP)
@unittest.skipUnless(IMAGE, "needs Docker and a local ghcr.io/qoeop/trade-runtime image")
class AgedServiceTests(unittest.TestCase):
    def setUp(self):
        self.service = Service()
        self.addCleanup(self.service.close)
        research, self.profile = self.service.ledger("research"), self.service.ledger("paper", holds="paper")
        strategies.publish_candidate(research, source("start"), "start", "Fixture", "template root")
        with db.connect(research, "reader") as conn:
            records.copy_source(self.profile, strategies.read_runnable(conn, "start@1"))
        config = {"candidate": "start@1", "leverage": "3", "fees": {"maker": "0.0002", "taker": "0.0005"}}
        seal = {"status": "complete", "reasons": [], "daily_returns": [[f"d{day}", 0.0] for day in range(365)]}
        with db.connect(self.profile, "writer") as conn:
            for n in range(SEALED + 1):
                self.row = records.open_paper_run(conn, sha(source("start")), IMAGE, [f"C{n}USDT" for n in range(CONTRACTS)],
                                                  "2026-03-01", config, f"aged:{n}")
                if n < SEALED:
                    records.seal_paper_run(conn, self.row["paper_id"], {"seal.json": json.dumps(seal).encode()})
        self.name, self.port = f"aged-service-{uuid.uuid4().hex[:12]}", service_port()
        self.run_dir = runs.run_dir(self.profile, self.row["paper_id"]).resolve()
        self.runner = runs.names(self.profile, self.row["paper_id"])["runner"]

    def docker(self, *argv: str) -> str:
        done = subprocess.run(["docker", *argv], capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, f"docker {argv[:3]}: {done.stderr[-2000:]}")
        return done.stdout

    def given(self, root: Path) -> None:
        """What the container's disk holds before its first start, under `root`."""
        aged = root / "aged"
        aged.mkdir(parents=True)
        named = runs.names(self.profile, self.row["paper_id"])
        labels = {"trade.paper.ledger": runs.ledger_key(self.profile), "trade.paper.id": str(self.row["paper_id"]),
                  "trade.paper.source": self.row["source_sha256"]}
        (aged / "containers.json").write_text(json.dumps({
            named[role]: {"running": True, "image": IMAGE, "memory": memory, "labels": {**labels, "trade.paper.role": role}}
            for role, memory in (("runner", container.runner_mib(CONTRACTS, {})), ("egress", 64))}))
        (aged / "row.json").write_text(json.dumps(self.row, default=str))
        (aged / "strategy.py").write_bytes(source("start"))
        image = json.loads(self.docker("image", "inspect", str(IMAGE)))
        image[0]["Config"]["Labels"][CONTRACT_LABEL] = RUNTIME_CONTRACT  # a published image has the contract before a change of it
        (aged / "image.json").write_text(json.dumps(image))
        (aged / "docker").write_text("#!/bin/sh\nexport " + " ".join(f"{key}='{value}'" for key, value in ENVIRONMENT.items())
                                     + '\nexec python -m tests.paper.aged_host docker "$@"\n')
        (aged / "docker").chmod(0o755)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=fapi.binance.com",
                        "-addext", "subjectAltName=DNS:fapi.binance.com", "-keyout", aged / "key", "-out", aged / "certificate"],
                       check=True, capture_output=True)
        (aged / "binance.pem").write_text((aged / "key").read_text() + (aged / "certificate").read_text())
        for path in (*self.service.home.glob("*.json"), self.service.service_root / "service.json"):
            target = root / path.resolve().relative_to("/")  # a Mac's /tmp is a link, which the container has not
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(path.read_text().replace(str(self.service.root), str(self.service.root.resolve())))
        (root / self.service.home.resolve().relative_to("/") / "market.json").write_text(json.dumps(
            {"name": "market", "holds": "market", "kind": "isolated", "root": "/aged/market"}))

    def serve(self) -> None:
        linux = sys.platform == "linux"  # where the ledger on this host's loopback is the container's own
        environment = {**ENVIRONMENT, "TRADE_LEDGER_HOME": str(self.service.home.resolve()), "SSL_CERT_FILE": "/aged/certificate",
                       "TRADE_DOLT_HOST": "127.0.0.1" if linux else "host.docker.internal", "MALLOC_ARENA_MAX": "2",
                       "PATH": "/aged:/opt/trade/.venv/bin:/usr/local/bin:/usr/bin:/bin"}
        host = "python -m tests.paper.aged_host"
        meminfo = self.service.root / "meminfo"
        meminfo.write_text(MEMINFO)
        self.addCleanup(subprocess.run, ["docker", "rm", "--force", self.name], capture_output=True, check=False)
        self.docker("create", "--name", self.name, "--init", "--restart", "unless-stopped", "--memory", LIMIT, "--memory-swap",
                    LIMIT, *(["--network", "host"] if linux else []), "--add-host", "fapi.binance.com:127.0.0.1",
                    *(part for key, value in environment.items() for part in ("--env", f"{key}={value}")),
                    "--mount", f"type=bind,src={ROOT},dst=/src,readonly", "--mount",
                    f"type=bind,src={meminfo.resolve()},dst=/proc/meminfo,readonly", "--workdir", "/src", "--entrypoint", "sh",
                    str(IMAGE), "-c", f"[ -d {self.run_dir} ] || {host} write {self.run_dir}; {host} binance & "
                          "exec python -m cli.main paper serve --ledger=paper --research-ledger=research --market=market "
                          f"--host=127.0.0.1 --port={self.port}")
        with tempfile.TemporaryDirectory() as name:
            self.given(Path(name))
            self.docker("cp", "--quiet", f"{name}/.", f"{self.name}:/")
        self.docker("start", self.name)

    def host(self, action: str) -> None:
        self.docker("exec", self.name, "python", "-m", "tests.paper.aged_host", action, str(self.run_dir))

    def asked(self) -> list[list[str]]:
        """What the service asked Docker."""
        return [json.loads(line) for line in self.docker("exec", self.name, "cat", "/aged/asked.jsonl").splitlines()]

    def unharmed(self) -> None:
        self.assertEqual(self.docker("inspect", "--format", "{{.RestartCount}}", self.name).strip(), "0",
                         "the control service was killed and started again")
        self.assertIn("\noom_kill 0\n", self.docker("exec", self.name, "cat", "/sys/fs/cgroup/memory.events"))

    def until(self, what: str, wanted, seconds: float = 900) -> dict:
        """The aged run as the service lists it beside the sealed ones, once `wanted` of it."""
        deadline, said = time.monotonic() + seconds, None
        while time.monotonic() < deadline:
            done = subprocess.run(["docker", "exec", self.name, "python", "-c", ASK,
                                   f"http://127.0.0.1:{self.port}/api/paper/runs"], capture_output=True, text=True, check=False)
            self.unharmed()
            if done.returncode == 0:
                listed = {item["paper_id"]: item for item in json.loads(done.stdout)["runs"]}
                run = listed.pop(self.row["paper_id"])
                self.assertEqual([item["state"] for item in listed.values()], ["sealed"] * SEALED)
                if wanted(run):
                    return run
                said = {key: run.get(key) for key in ("state", "parity", "recovery")}
            time.sleep(1)
        raise AssertionError(f"{what}: {said}\n{self.docker('logs', '--tail', '20', self.name)}")

    def test_it_lists_compares_resumes_and_seals_an_aged_run_within_its_memory(self):
        bars = CONTRACTS * DAYS * 1440

        def compared(times: int):
            return lambda run: run["parity"]["state"] == "failed" and run["parity"]["failures"] == times

        self.serve()
        listed = self.until("a start", lambda run: run["state"] == "running")
        self.assertEqual((listed["readings"]["bars"], listed["readings"]["missing_bars"]), (bars, 0))
        for times in (1, 2):  # a restart compares again
            found = self.until(f"comparison {times}", compared(times))
            self.assertIn(aged_host.NO_CONTAINER, found["parity"]["reason"])
            self.assertEqual(sum("--describe" in argv for argv in self.asked()), times, "no export was handed to a replay")
            if times == 1:
                self.docker("restart", self.name)
        self.host("paused")
        self.until("a resume", lambda run: run["state"] == "running" and ["start", self.runner] in self.asked())
        self.host("ended")
        sealed = self.until("a seal", lambda run: run["state"] == "sealed" and not run["containers"])
        self.assertEqual((sealed["status"], sealed["reasons"], sealed["seal"]["bars"]), ("complete", [], bars))
        self.assertTrue(sealed["seal"]["audit"]["passed"])


if __name__ == "__main__":
    unittest.main()
