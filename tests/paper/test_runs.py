"""Paper admission by memory (paper/runs.py, docs/plans/paper-admission-by-memory.zh.md)."""

from __future__ import annotations

import contextlib
import inspect
import itertools
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

from deploy import release_host
from runtime import container
from ledger import db, strategies
from paper import memory, preparation, recovery, release as release_plane, runs
from replay import room, unrecorded
from tests.ledger.dolt import BINARY, IDENTITY, SKIP, Service, sha, source
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse
from tests.helpers import refused

# A source that declares Paper recovery as the runner checks it (engine.recovery.declares_recovery).
RECOVERING = source("recovering").split(b"from nautilus_trader")[0] + b"""from nautilus_trader.trading import Strategy


class Fixture(Strategy):
    PAPER_RECOVERY = 1

    def on_save(self):
        return {}

    def on_load(self, state):
        pass
"""
# A source published before `candidate publish` required the protocol.
PLAIN = source("plain").split(b"from nautilus_trader")[0] + (b"from nautilus_trader.trading import Strategy\n\n\n"
                                                          b"class Fixture(Strategy):\n    pass\n")
RUNNING = [{"name": "a-runner", "paper_id": 1, "running": True}, {"name": "a-egress", "paper_id": 1, "running": True},
           {"name": "b-runner", "paper_id": 2, "running": False}]


class DockerClientTests(unittest.TestCase):
    def test_no_docker_client_is_refused_as_unavailable(self):
        with mock.patch("paper.runs.subprocess.run", side_effect=FileNotFoundError("docker")):
            caught = refused(runs._docker, "ps")
        self.assertEqual(caught.code, "RUNTIME_UNAVAILABLE")


class FakeDocker:
    """A `docker` executable first on PATH: it records each argv as a JSON line and answers by its first matching
    reply (an argv prefix to an exit code and stdout), exit 0 and no output otherwise. paper.runs calls it as it calls
    the real client, so the argv it builds and its reading of the answers are what a test sees."""

    def __init__(self, test: unittest.TestCase, replies: list[tuple[list[str], int, str]]):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.log = root / "calls.jsonl"
        (root / "replies.json").write_text(json.dumps(replies))
        (root / "docker.py").write_text(f"""import json, sys
argv = sys.argv[1:]
with open({str(self.log)!r}, "a") as log:
    log.write(json.dumps(argv) + "\\n")
for prefix, code, out in json.load(open({str(root / "replies.json")!r})):
    if argv[:len(prefix)] == prefix:
        sys.stdout.write(out)
        sys.exit(code)
""")
        script = root / "docker"  # a shell shebang: an interpreter path may pass the kernel's shebang length
        script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{root / "docker.py"}" "$@"\n')
        script.chmod(0o755)
        environment = mock.patch.dict("os.environ", {"PATH": f"{root}{os.pathsep}{os.environ['PATH']}"})
        environment.start()
        test.addCleanup(environment.stop)
        # A Docker variable the host does not set: the client's environment carries only those it does.
        for name in ("DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY"):
            os.environ.pop(name, None)

    def calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


def locked_connection(test: unittest.TestCase) -> mock.Mock:
    """db.connect patched to one connection that grants the lifecycle lock, so a test calls the decorated operation."""
    conn = mock.Mock()
    conn.rows.side_effect = lambda sql, args=(): [(1,)] if sql.startswith(("SELECT GET_LOCK", "SELECT IS_USED_LOCK")) \
        else []

    @contextlib.contextmanager
    def connect(*args, **kwargs):
        yield conn

    patch = mock.patch.object(db, "connect", connect)
    patch.start()
    test.addCleanup(patch.stop)
    return conn


class DockerArgvTests(unittest.TestCase):
    """paper.runs' own Docker calls against a fake client (#4639): the argv it builds and how it reads the answers."""

    def setUp(self):
        self.profile = SimpleNamespace(database="paper", service_root=Path("/nonexistent"))
        self.named = runs.names(self.profile, 7)

    def test_a_container_reads_as_running_only_when_docker_knows_it_and_says_true(self):
        docker = FakeDocker(self, [(["inspect", "--format", "{{.State.Running}}", "up"], 0, "true\n"),
                                   (["inspect", "--format", "{{.State.Running}}", "down"], 0, "false\n"),
                                   (["inspect"], 1, "true\n")])
        self.assertEqual([runs._running(name) for name in ("up", "down", "unknown")], [True, False, False])
        self.assertEqual(docker.calls(), [["inspect", "--format", "{{.State.Running}}", name]
                                          for name in ("up", "down", "unknown")])

    def test_stop_waits_for_the_running_runner_then_answers_the_seal(self):
        docker = FakeDocker(self, [(["inspect", "--format", "{{.State.Running}}"], 0, "true\n")])
        conn = locked_connection(self)
        with tempfile.TemporaryDirectory() as name, \
                mock.patch.object(runs.records, "read_paper_run", return_value={"paper_id": 7}), \
                mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                mock.patch.object(runs, "seal", return_value={"paper_id": 7, "state": "sealed"}) as seal:
            (Path(name) / "out").mkdir()
            found = runs.stop(self.profile, 7)
            self.assertTrue((Path(name) / "out" / "STOP").exists())
        self.assertEqual(found, {"paper_id": 7, "state": "sealed"})
        seal.assert_called_once_with(self.profile, 7)
        self.assertEqual(docker.calls(), [["inspect", "--format", "{{.State.Running}}", self.named["runner"]],
                                          ["wait", self.named["runner"]]])
        self.assertIn(mock.call("SELECT GET_LOCK(%s, %s)", ("paper/paper-lifecycle", recovery.WAIT_SECONDS)),
                      conn.rows.call_args_list)

    def test_a_runner_still_up_after_the_stop_wait_is_stopped_with_a_kill_deadline(self):
        def docker(argv, **kwargs):
            if argv[1] == "wait":
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            return subprocess.CompletedProcess(argv, 0, b"true\n", b"")
        with tempfile.TemporaryDirectory() as name, mock.patch.object(runs.subprocess, "run", side_effect=docker) as run, \
                mock.patch.object(runs.records, "read_paper_run"), mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                mock.patch.object(runs, "seal", return_value={"state": "sealed"}):
            locked_connection(self)
            (Path(name) / "out").mkdir()
            self.assertEqual(runs.stop(self.profile, 7), {"state": "sealed"})
        self.assertEqual([(call.args[0][1:], call.kwargs["timeout"]) for call in run.call_args_list[1:]], [
            (["wait", self.named["runner"]], runs.STOP_SECONDS),
            (["stop", "--time", str(runs.STOP_KILL_SECONDS), self.named["runner"]],
             runs.STOP_KILL_SECONDS + runs.DOCKER_SECONDS)])

    def test_a_run_starts_its_network_egress_and_runner_with_docker_run(self):
        docker = FakeDocker(self, [(["inspect", "--format", "{{.State.Running}}"], 0, "true\n")])
        row = {"paper_id": 7, "source_sha256": "s" * 64, "symbols": ["BTCUSDT"],
               "config": {"fees": {"maker": "0.0002", "taker": "0.0005"}, "leverage": "3"}}
        with tempfile.TemporaryDirectory() as name, mock.patch.object(runs, "EGRESS_START_SECONDS", 0), \
                mock.patch.object(runs, "runner_cpus", return_value="2"):
            for child in ("egress", "inputs", "out"):
                (Path(name) / child).mkdir()
            self.assertEqual(runs._run_containers(IDENTITY, self.profile, row, "Fixture", Path(name), "576m", None,
                                                  {"ETHUSDT": "SETTLING"}), self.named)
        calls = docker.calls()
        self.assertEqual([call[:2] for call in calls], [["network", "create"], ["run", "--detach"],
                                                        ["network", "connect"], ["inspect", "--format"],
                                                        ["run", "--detach"]])
        egress, runner = calls[1], calls[4]
        self.assertEqual((egress[egress.index("--name") + 1], runner[runner.index("--name") + 1]),
                         (self.named["egress"], self.named["runner"]))
        self.assertEqual((egress[egress.index("--network") + 1], runner[runner.index("--network") + 1]),
                         (self.named["network"], self.named["network"]))
        self.assertEqual(runner[runner.index("--memory") + 1], "576m")
        self.assertIn(IDENTITY["image_ref"], runner)
        self.assertEqual(runner[runner.index("--left-out") + 1:], ["ETHUSDT=SETTLING"])
        self.assertEqual(runner[runner.index("--proxy-url") + 1], f"http://{self.named['egress']}:{runs.EGRESS_PORT}")


# BTCUSDT a member at any time
MEMBER = {"universe_rule": "fixed", "membership": {"BTCUSDT": [[0, 2 ** 63 - 1]]}}


# This ledger's run 1 (runner 2304, egress 64) and paused run 2 (runner 704); another ledger's Paper run and a Live run.
LIMITS = {"a-runner": 2304, "a-egress": 64, "b-runner": 704, "other-runner": 704, "live-runner": 2048,
          "live-egress": 256}
HOST_RUNS = [{"name": "a-runner", "kind": "paper", "role": "runner"},
             {"name": "a-egress", "kind": "paper", "role": "egress"}]
LIVE_RUNS = [{"name": "live-runner", "kind": "live", "role": "runner"},
             {"name": "live-egress", "kind": "live", "role": "egress"}]


class AdmissionTests(unittest.TestCase):
    def state(self, available: int | None, used: dict | None = None, host_runs=HOST_RUNS, budget: str = "",
              total: int = 7418, paused=()) -> dict:
        meminfo = None if available is None else {"MemTotal": total, "MemAvailable": available}
        used = {"a-runner": 1047, "a-egress": 25} if used is None else used
        with mock.patch.object(runs, "_meminfo", return_value=meminfo), \
                mock.patch.object(runs, "host_runs", return_value=host_runs), \
                mock.patch.object(runs, "_limits", side_effect=lambda names: {name: LIMITS[name] for name in names}), \
                mock.patch.object(runs, "_usage", side_effect=lambda names, fresh: {name: used.get(name, 0)
                                                                                     for name in names}), \
                mock.patch.dict("os.environ", {memory.BUDGET_ENV: budget}):
            return runs.memory_state(RUNNING, paused)

    def refused(self, need: int, *args, **kwargs) -> str:
        state = self.state(*args, **kwargs)
        with mock.patch.object(runs, "memory_state", return_value=state):
            caught = refused(runs.admit, need, RUNNING)
        self.assertEqual(caught.code, "PAPER_MEMORY_FULL")
        self.assertTrue(caught.message.endswith(memory.shortfall(need, state)))
        return caught.message

    def test_a_runner_reserves_by_its_contracts_in_steps(self):
        one, many = container.runner_mib(1, {}), container.runner_mib(21, {})
        self.assertEqual((one % container.RUNNER_STEP_MIB, many % container.RUNNER_STEP_MIB), (0, 0))
        self.assertGreater(many, one)
        self.assertGreaterEqual(one, container.RUNNER_BASE_MIB + container.RUNNER_PER_CONTRACT_MIB)

    def test_a_long_warm_up_raises_a_runners_limit_and_a_short_one_changes_nothing(self):
        """#6712: 200 contracts of the long one peaked at 2 497 MiB and were killed at the 2 112 their count gave."""
        long = {"1-MINUTE": 1440, "1-HOUR": 720, "1-DAY": 365}
        for contracts, peak in ((25, 665), (50, 923), (100, 1435), (200, 2437)):
            self.assertGreaterEqual(container.runner_mib(contracts, long), 1.4 * peak)
        for short in ({"1-MINUTE": 1, "1-DAY": 60}, {"1-HOUR": 682}, {"1-DAY": 60, "FUNDING": 5000}):
            self.assertEqual(container.runner_mib(513, short), container.runner_mib(513, {}))

    def test_free_memory_is_available_less_the_handoff_the_live_comparison_and_what_running_runs_may_grow(self):
        headroom = release_host.RELEASE_MEMORY_MIB
        found = self.state(5118)
        self.assertEqual(found["growth"], (2304 - 1047) + (64 - 25))
        self.assertEqual((found["live"], found["reserved"]), (0, 2368))
        self.assertEqual(found["free"], 5118 - headroom - found["growth"])
        # a Live run adds what its daily comparison takes and what its containers may still grow
        live = self.state(5118, {"a-runner": 1047, "a-egress": 25, "live-runner": 900, "live-egress": 30},
                          HOST_RUNS + LIVE_RUNS)
        self.assertEqual(live["live"], memory.live_reserve([(2048, {})], 0)[0])
        self.assertEqual(live["growth"], found["growth"] + (2048 - 900) + (256 - 30))
        self.assertEqual(live["free"], 0)
        # stopping this ledger's runs gives back their use and growth: what they reserve
        self.assertEqual(found["room"], found["free"] + found["reserved"])

    def test_a_paused_runs_containers_stay_reserved_for_its_resume(self):
        """#4132: a paused run (runner stopped, the daemon will resume it) keeps its memory, so a start of another
        source cannot take what the resume needs."""
        running, paused = self.state(5118), self.state(5118, paused={2})
        self.assertEqual(paused["reserved"] - running["reserved"], 704)
        self.assertEqual(running["free"] - paused["free"], 704, "it uses nothing now and may take its limit back")

    def test_the_manual_budget_only_caps_the_derived_room(self):
        self.assertEqual(self.state(5118, budget="3g")["free"], 3072 - 2368)
        self.assertEqual(self.state(16000, budget="64g")["free"], self.state(16000)["free"])
        # without a host reading only the budget applies, BUDGET_DEFAULT when none is set
        self.assertEqual(self.state(None)["free"], memory.mib(memory.BUDGET_DEFAULT) - 2368)
        self.assertEqual(self.state(None, budget="4g")["free"], 4096 - 2368)

    def test_the_live_reserve_is_the_comparison_the_live_control_sizes_for_its_longest_replay(self):
        day = 86_400 * 10**9  # a day in ns, not memory.DAY_NS: the test would scale with it (#5539)
        now = 400 * day

        def runner(limit, since, created):
            return limit, {key: value for key, value in (("trade.live.since", since), ("trade.live.created", created))
                           if value is not None}

        def reserve(runners):
            return memory.live_reserve([runner(*item) for item in runners], now)[0]
        created = str(now - day)
        young, old = (2048, str(now - 7 * day), created), (2048, str(now - 119 * day), created)  # 8 and 120 days
        self.assertEqual(memory.live_reserve([], now), (0, False))
        contracts = (2048 - container.RUNNER_BASE_MIB) // container.RUNNER_PER_CONTRACT_MIB
        stage = container.stage_peak(contracts, 0) / 2**20
        self.assertGreaterEqual(reserve([(1024, *young[1:]), old]),
                                container.compare_child_mib(120) + memory.SAFETY * stage)
        self.assertGreater(reserve([old]), reserve([young]))
        self.assertEqual(reserve([young]) % container.RUNNER_STEP_MIB, 0)
        self.assertFalse(memory.live_reserve([runner(*young)], now)[1])
        # COMPARE_CARRY_DAYS after a runner was created only its own trading starts are replayed
        carried = str(now - container.COMPARE_CARRY_DAYS * day)
        self.assertEqual(reserve([(2048, old[1], carried)]), reserve([(2048, carried, carried)]))
        self.assertLess(reserve([(2048, old[1], carried)]), reserve([old]))
        # a runner without readable labels counts a year, and says so
        year = reserve([(2048, str(now - (memory.LIVE_UNKNOWN_DAYS - 1) * day), created)])
        for since, made in ((None, None), ("", created), ("x", created), (young[1], None)):
            self.assertEqual(reserve([(2048, since, made)]), year)
            self.assertEqual(memory.live_reserve([runner(*young), runner(2048, since, made)], now), (year, True))

    def test_a_run_beyond_the_hosts_room_or_the_budget_is_refused_with_its_numbers(self):
        headroom = release_host.RELEASE_MEMORY_MIB
        message = self.refused(2304 + 64, 4000)
        self.assertIn(f"the host has 4000 of 7418 MiB available; a release handoff keeps {headroom} MiB and running "
                      f"Paper and Live containers may still grow 1296 MiB, which leaves {4000 - headroom - 1296} MiB",
                      message)
        self.assertTrue(message.endswith("stop a run first"), message)
        with_live = self.refused(768, 5118, {}, HOST_RUNS + LIVE_RUNS)
        self.assertIn(f", a Live daily comparison {memory.live_reserve([(2048, {})], 0)[0]} MiB (a Live runner without "
                      f"a readable start counts {memory.LIVE_UNKNOWN_DAYS} days old)", with_live)
        self.assertIn("reserve 2368 of the 3072 MiB paper budget", self.refused(768, 16000, budget="3g"))
        # what stopping every run cannot admit asks for fewer contracts, a larger budget or more host memory: each
        # limit it exceeds, not just one (#4687)
        self.assertTrue(self.refused(4096, 3000, budget="3g").endswith(
            f"stopping runs cannot free that much: name fewer contracts or raise {memory.BUDGET_ENV} and free host memory"))
        self.assertTrue(self.refused(4096, None).endswith(
            f"stopping runs cannot free that much: name fewer contracts or raise {memory.BUDGET_ENV}"))
        self.assertTrue(self.refused(4096, 5118).endswith("stop a run first"), "stopping run 1 gives back 2368 MiB")
        self.assertTrue(self.refused(4096, 4000).endswith(
            "stopping runs cannot free that much: name fewer contracts or free host memory"))
        # the smallest run cannot be named smaller: only more host memory helps
        smallest = container.runner_mib(1, {}) + memory.mib(memory.EGRESS_MEMORY)
        lacking = self.refused(smallest, headroom + smallest - 1, {}, [])
        self.assertTrue(lacking.endswith("stopping runs cannot free that much: free host memory"), lacking)
        self.assertNotIn("fewer contracts", lacking)
        # the listing names the cause admit refuses the smallest run with
        self.assertIsNone(self.state(5118)["full"])
        self.assertTrue(self.refused(smallest, 2000).endswith(self.state(2000)["full"]))

    def test_an_admitted_run_leaves_the_host_what_a_release_needs(self):
        headroom = release_host.RELEASE_MEMORY_MIB
        # this ledger's run 1 uses nothing yet: it may still grow its whole 2368 MiB
        self.assertEqual(self.state(headroom + 2368 + 768, {})["free"], 768)
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text(f"MemAvailable:    {headroom * 1024} kB\n")
            with mock.patch.object(release_host, "MEMINFO", meminfo):
                self.assertTrue(object.__new__(release_host.DockerHost).memory_available())
            meminfo.write_text(f"MemAvailable:    {(headroom - 1) * 1024} kB\n")
            with mock.patch.object(release_host, "MEMINFO", meminfo):
                self.assertFalse(object.__new__(release_host.DockerHost).memory_available())

    def test_the_host_reading_is_meminfo_total_and_available_or_none(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text("MemTotal:        7596168 kB\nMemFree:  1 kB\nMemAvailable:    4231492 kB\n")
            with mock.patch.object(container, "MEMINFO", meminfo):
                self.assertEqual(container.host_memory(), {"MemTotal": 7418, "MemAvailable": 4132})
            meminfo.write_text("MemTotal:        7596168 kB\n")
            with mock.patch.object(container, "MEMINFO", meminfo):
                self.assertIsNone(container.host_memory())
            with mock.patch.object(container, "MEMINFO", Path(root) / "absent"):
                self.assertIsNone(container.host_memory())

    def test_host_runs_usage_and_limits_read_docker(self):
        answers = {"ps": "\n".join(json.dumps(item) for item in (
                       {"Names": "trade-paper-x-1-runner", "Labels": "trade.paper.role=runner,trade.paper.id=1"},
                       {"Names": "trade-live-r-runner",
                        "Labels": "trade.live.run=r,trade.live.role=runner,trade.live.since=5,trade.live.created=6"},
                       {"Names": "atelier-ledger", "Labels": "com.docker.compose.service=ledger"})) + "\n",
                   "stats": "trade-paper-x-1-runner 851.3MiB / 2.188GiB\ntrade-live-r-runner 1.5GiB / 2GiB\n",
                   "container": "/trade-paper-x-1-runner 2415919104\n/trade-live-r-runner 2147483648\n"}

        def answer(*argv, timeout=None):  # as docker: containers removed since they were listed fail the whole command
            if argv[0] == "stats" and (ending or exited.intersection(argv)):
                return subprocess.CompletedProcess(argv, 1, b"", b"EOF\n")
            gone = [name for name in argv if name in removed]
            hidden = removed | (set() if "--all" in argv else exited)
            if argv[0] == "ps" and ending and (last := ending.pop(0)) not in ending:  # still in this listing, gone from the next
                removed.add(last)
            if argv[0] == "stats" and (ended := unnamed.intersection(argv)):  # removed while it was read, or Docker failed
                removed.update(unnamed - {"trade-live-r-runner"})
                return subprocess.CompletedProcess(argv, 1, b"", b"EOF\n" * len(ended))
            return subprocess.CompletedProcess(argv, int(bool(gone)), b"" if gone and argv[0] == "stats" else "".join(
                line for line in answers[argv[0]].splitlines(True) if (
                    json.loads(line)["Names"] not in hidden if argv[0] == "ps"
                    else line.split()[0].lstrip("/") in {*argv} - removed)).encode(),
                "".join(f"Error response from daemon: No such container: {name}\n" for name in gone).encode())
        removed: set[str] = set()
        unnamed: set[str] = set()
        ending: list[str] = []
        exited: set[str] = set()
        with mock.patch.object(runs, "_docker", side_effect=answer) as checked:
            self.assertEqual(runs.host_runs(), [
                {"name": "trade-paper-x-1-runner", "kind": "paper", "role": "runner",
                 "labels": {"trade.paper.role": "runner", "trade.paper.id": "1"}},
                {"name": "trade-live-r-runner", "kind": "live", "role": "runner",
                 "labels": {"trade.live.run": "r", "trade.live.role": "runner", "trade.live.since": "5",
                            "trade.live.created": "6"}}])
            asked = checked.call_args.args[-1]  # the whole container (`json .`) has Docker measure its files (#6648)
            self.assertEqual(re.findall(r"json (\.\w*)", asked), [".Names", ".State", ".Labels"])
            names = ["trade-paper-x-1-runner", "trade-live-r-runner"]
            self.assertEqual(runs._usage(names, True), {"trade-paper-x-1-runner": 851, "trade-live-r-runner": 1536})
            runs._usage(names, False)
            self.assertEqual(sum(call.args[0] == "stats" for call in checked.call_args_list), 1, "a listing reuses it")
            runs._usage(names, True)
            self.assertEqual(sum(call.args[0] == "stats" for call in checked.call_args_list), 2, "a start does not")
            self.assertEqual(runs._limits(names), {"trade-paper-x-1-runner": 2304, "trade-live-r-runner": 2048})
            unnamed.add("trade-paper-x-1-runner")
            self.assertEqual(runs._usage(names, True), {"trade-live-r-runner": 1536}, "#6426: the others are read again")
            unnamed.add("trade-live-r-runner")  # it still runs, so the failure is Docker's
            self.assertEqual(refused(runs._usage, names, True).code, "RUNTIME_UNAVAILABLE")
            unnamed.clear()
            removed.clear()
            exited.add("trade-paper-x-1-runner")  # its removal has begun, and it is still listed (#6694)
            self.assertEqual(runs._usage(names, True), {"trade-live-r-runner": 1536})
            exited.clear()
            ending.extend([*names, names[1]])  # still running in the listing, one removed after the other, as a run's end does
            self.assertEqual((runs._usage(names, True), ending), ({}, []))
            removed.remove("trade-live-r-runner")
            self.assertEqual(runs._limits(names), {"trade-paper-x-1-runner": 0, "trade-live-r-runner": 2048})
            self.assertEqual(runs._usage(names, True), {"trade-live-r-runner": 1536})
            removed.update(names)
            self.assertEqual((runs._limits(names), runs._usage(names, True)), (dict.fromkeys(names, 0), {}))
        with mock.patch.object(runs, "_docker", return_value=subprocess.CompletedProcess([], 1, b"", b"no daemon")):
            self.assertEqual(refused(runs._limits, names).code, "RUNTIME_UNAVAILABLE")
        # a listing never takes a reading another listing made of other containers meanwhile
        stats = {"value": "trade-paper-x-1-runner 1MiB / 2GiB\n"}
        with mock.patch.object(runs, "_docker", side_effect=lambda *argv, timeout: subprocess.CompletedProcess(
                argv, 0, stats["value"].encode(), b"")):
            mine = runs._usage(["trade-paper-x-1-runner"], True)
            clock, beside = runs.time.monotonic, []

            def monotonic():  # another thread's fresh reading of other containers lands mid-read
                if not beside:
                    beside.append(True)
                    stats["value"] = "trade-paper-y-2-runner 9MiB / 2GiB\n"
                    runs._usage(["trade-paper-y-2-runner"], True)
                return clock()

            with mock.patch.object(runs.time, "monotonic", side_effect=monotonic):
                self.assertEqual(runs._usage(["trade-paper-x-1-runner"], False), mine)

    def test_a_runner_gets_its_share_of_the_hosts_cores_never_less_than_two(self):
        cores = {"_meminfo": {"MemTotal": 1, "MemAvailable": 1}}
        for count, running, expected in ((4, 0, "3"), (4, 1, "2"), (6, 0, "5"), (6, 1, "2.5"), (6, 3, "2"),
                                         (16, 2, "5"), (2, 0, "2")):
            with mock.patch.object(runs.os, "cpu_count", return_value=count), \
                    mock.patch.object(runs, "_meminfo", return_value=cores["_meminfo"]), \
                    mock.patch.object(runs, "host_runs", return_value=[{"role": "runner"}] * running + [
                        {"role": "egress"}]):
                self.assertEqual(runs.runner_cpus(), expected, (count, running))
        with mock.patch.object(runs, "_meminfo", return_value=None):
            self.assertEqual(runs.runner_cpus(), runs.RUNNER_CPUS)


def docker(calls, network=False):
    """A _docker that records its calls and succeeds, but for a `network` Docker will not remove."""
    def run(*args, **_):
        calls.append(args)
        return subprocess.CompletedProcess(args, int(network and args[:2] == ("network", "rm")), b"",
                                           b"network has active endpoints")
    return run


class SealCollectTests(unittest.TestCase):
    """A sealed run's working copy and containers go: its sealed files are what it is read from."""

    def run_with(self, root, stored, present, network=False):
        profile = SimpleNamespace(database="paper", service_root=root.parent)
        calls = []
        with mock.patch.object(runs.db, "connect"), \
                mock.patch.object(runs.records, "read_paper_run", return_value={"paper_id": 7}), \
                mock.patch.object(runs.records, "seal_of", return_value=stored), \
                mock.patch.object(runs.run_journal, "capture", return_value={}), \
                mock.patch.object(runs.records, "seal_paper_run", return_value={"paper_id": 7}), \
                mock.patch.object(runs, "run_dir", return_value=root), \
                mock.patch.object(runs, "_running", return_value=False), \
                mock.patch.object(runs, "_logs", return_value=b""), mock.patch.object(runs, "_state", return_value=None), \
                mock.patch.object(runs, "containers", side_effect=lambda _: list(present)), \
                mock.patch.object(runs, "_docker", side_effect=docker(calls, network)), \
                mock.patch.object(runs, "require_held"):
            runs._seal.__wrapped__(profile, 7, None, None)  # without the cross-process lock
        return calls

    def test_sealing_removes_the_directory_and_sealing_again_collects_what_is_left(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "7"
            (root / "out").mkdir(parents=True)
            calls = self.run_with(root, None, [])
            self.assertFalse(root.exists())
            self.assertIn(("network", "rm", runs.names(SimpleNamespace(database="paper", service_root=Path(name)), 7)["network"]), calls)

            (root / "out").mkdir(parents=True)  # left by an earlier controller
            self.run_with(root, {"status": "complete"}, [])
            self.assertFalse(root.exists())

    def test_a_seal_captures_what_docker_reports_and_writes_it(self):
        """#5618: the capture gets the runner's log, its OOM kill (#5107) and the settlements read before the lock
        (#4787), as a run that started; the seal writes it and answers what it wrote."""
        def fake(*args, **_):
            out = b""
            if args[:3] == ("inspect", "--format", "{{.State.Running}}"):
                out = b"false\n"
            elif args[:3] == ("inspect", "--format", "{{json .State}}"):
                out = json.dumps({"Running": False, "OOMKilled": True, "ExitCode": 137}).encode()
            elif args[0] == "logs":
                return subprocess.CompletedProcess(args, 0, b"runner said\n", b"runner warned\n")
            return subprocess.CompletedProcess(args, 0, out, b"")

        asked = {("published",): []}
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "7"
            (root / "out").mkdir(parents=True)
            profile = SimpleNamespace(database="paper", service_root=Path(name))
            with mock.patch.object(runs.db, "connect"), \
                    mock.patch.object(runs.records, "read_paper_run", return_value={"paper_id": 7}), \
                    mock.patch.object(runs.records, "seal_of", return_value=None), \
                    mock.patch.object(runs.run_journal, "capture", return_value={"seal.json": b"{}"}) as capture, \
                    mock.patch.object(runs.records, "seal_paper_run",
                                      return_value={"write_status": "written", "seal": {"status": "complete"}}) as wrote, \
                    mock.patch.object(runs, "run_dir", return_value=root), \
                    mock.patch.object(runs, "containers", return_value=[]), \
                    mock.patch.object(runs, "_docker", side_effect=fake), \
                    mock.patch.object(runs, "operation", side_effect=lambda *_: contextlib.nullcontext()), \
                    mock.patch.object(recovery, "operation", side_effect=lambda *_: contextlib.nullcontext()), \
                    mock.patch.object(runs, "_published", return_value=asked) as published, \
                    mock.patch.object(runs, "require_held"):
                answer = runs.seal(profile, 7)
        published.assert_called_once_with(profile, 7)
        (row, out, egress, log, exit_code), kwargs = capture.call_args
        self.assertEqual((row, out, log, exit_code), ({"paper_id": 7}, root / "out", b"runner said\nrunner warned\n", 137))
        self.assertEqual(kwargs, {"start_failed": False, "oom_killed": True, "asked": asked})
        wrote.assert_called_once_with(mock.ANY, 7, {"seal.json": b"{}"})
        self.assertEqual(answer, {"paper_id": 7, "write_status": "written", "seal": {"status": "complete"}})

    def test_a_stop_request_for_a_sealed_run_answers_it_sealed(self):
        """The IDE's stop reads the answer's state (paper.serve stop): a sealed run's is `sealed`, and no STOP file."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "7"
            with mock.patch.object(runs.db, "connect"), \
                    mock.patch.object(runs.records, "read_paper_run", return_value={"paper_id": 7}), \
                    mock.patch.object(runs.records, "seal_of", return_value={"status": "complete"}), \
                    mock.patch.object(runs, "run_dir", return_value=root):
                answer = runs.request_stop(SimpleNamespace(database="paper", service_root=Path(name)), 7)
            self.assertEqual(answer, {"paper_id": 7, "state": "sealed", "write_status": "replayed"})
            self.assertFalse(root.exists())

    def test_a_directory_stays_while_the_containers_or_network_cannot_be_removed(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "7"
            (root / "out").mkdir(parents=True)
            with self.assertRaisesRegex(RuntimeError, "could not be removed"):
                self.run_with(root, {"status": "complete"}, [{"paper_id": 7, "role": "runner", "running": False}])
            self.assertTrue(root.exists())
            # #4788: a network Docker would not remove was left for good once its run's directory went.
            with self.assertRaisesRegex(RuntimeError, "network could not be removed: network has active endpoints"):
                self.run_with(root, {"status": "complete"}, [], network=True)
            self.assertTrue(root.exists())

    def delete_with(self, root, stored, present, network=False):
        profile = SimpleNamespace(database="paper", service_root=root.parent)
        calls = []
        with mock.patch.object(runs.db, "connect"), \
                mock.patch.object(runs.records, "seal_of", return_value=stored), \
                mock.patch.object(runs.records, "delete_paper_run", return_value={"paper_id": 7}) as deleted, \
                mock.patch.object(runs, "run_dir", return_value=root), \
                mock.patch.object(runs, "containers", side_effect=lambda _: list(present)), \
                mock.patch.object(runs, "_docker", side_effect=docker(calls, network)):
            with contextlib.suppress(RuntimeError):  # containers that could not be removed
                runs.delete.__wrapped__(profile, 7)
            return calls, deleted.called

    def test_deleting_a_sealed_run_removes_what_it_left_first(self):
        """#4231: the daemon collects only runs it lists; a deleted run's containers and network were left for good."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "7"
            (root / "out").mkdir(parents=True)
            calls, deleted = self.delete_with(root, {"status": "complete"}, [])
            self.assertEqual(([call[:2] for call in calls], deleted, root.exists()),
                             ([("rm", "--force"), ("rm", "--force"), ("network", "rm")], True, False))
            (root / "out").mkdir(parents=True)
            calls, deleted = self.delete_with(root, {"status": "complete"},
                                              [{"paper_id": 7, "role": "runner", "running": False}])
            self.assertEqual((deleted, root.exists()), (False, True), "a failed removal keeps the run to retry")
            calls, deleted = self.delete_with(root, None, [])
            self.assertEqual((calls, deleted), ([], True), "an unsealed run is refused by the delete, untouched")


LONG = {"1-MINUTE": 50_000}  # a WARMUP that takes a runner past its limit by contracts, one contract alone


class StartFailureTests(unittest.TestCase):
    """A declared run whose inputs cannot be written is sealed with START_FAILED, not left for the orphan sweep."""

    def setUp(self):
        self.enterContext(mock.patch.object(runs, "require_held"))  # without the cross-process lock
        self.enterContext(mock.patch.object(recovery, "operation", lambda *_: contextlib.nullcontext()))
        self.enterContext(mock.patch.object(runs, "operation", lambda *_: contextlib.nullcontext()))

    def start(self, root, failing, sealing=None):
        profile = SimpleNamespace(database="paper", service_root=root.parent)
        row = {"paper_id": 7, "write_status": "written", "source_sha256": "s" * 64, "ledger_commit": "l"}
        found = {"source_sha256": "s" * 64, "source": RECOVERING, "entry_class": "Fixture"}
        with mock.patch.object(runs.db, "connect"), mock.patch.object(runs.db, "read_as_of"), \
                mock.patch.object(preparation.strategies, "read_runnable", return_value=found), \
                mock.patch.object(runs.records, "copy_source", return_value=found), \
                mock.patch.object(runs.image, "resolve", return_value={"image_ref": "image@sha256:" + "a" * 64}), \
                mock.patch.object(runs, "containers", return_value=[]), \
                mock.patch.object(preparation, "selection", return_value=("c" * 32, MEMBER, ["BTCUSDT"])), \
                mock.patch.object(preparation, "terms_of", return_value={}), mock.patch.object(runs, "admit") as admit, \
                mock.patch("engine.klines.contracts", return_value=[]), \
                mock.patch.object(preparation, "recovery_diverges"), \
                mock.patch.object(preparation, "declared_warmup", return_value=LONG), \
                mock.patch.object(runs.records, "open_paper_run", return_value=row) as opened, \
                mock.patch.object(runs, "run_dir", return_value=root), \
                mock.patch.object(runs, "bind", side_effect=failing), \
                mock.patch.object(runs, "_run_containers", side_effect=AssertionError("no containers after a failure")), \
                mock.patch.object(runs, "seal", return_value={"paper_id": 7}, side_effect=sealing) as seal:
            caught = refused(runs.start, profile, {}, None, "example@1", None, None, research=profile,
                             pool=True)
        limit = container.runner_mib(1, LONG)
        self.assertGreater(limit, container.runner_mib(1, {}))
        self.assertEqual((admit.call_args.args[0], opened.call_args.args[5]["memory"]), (limit + 64, f"{limit}m"),
                         "admitted and declared with its WARMUP (#6712)")
        return caught, seal

    def test_an_input_write_failure_after_the_declaration_seals_start_failed(self):
        with tempfile.TemporaryDirectory() as name:
            refusal, seal = self.start(Path(name) / "7", OSError("No space left on device"))
        self.assertEqual(refusal.code, "PAPER_START_FAILED")
        self.assertEqual(seal.call_args.args[1], 7)
        self.assertIn("No space left on device", seal.call_args.kwargs["start_error"])

    def test_docker_lost_while_sealing_still_answers_written(self):
        """The declaration is written before the seal: a seal whose container sweep loses Docker (#4133) must not turn
        the answer into RUNTIME_UNAVAILABLE / not_written."""
        lost = runs.refuse("RUNTIME_UNAVAILABLE", "Cannot connect to the Docker daemon")
        with tempfile.TemporaryDirectory() as name:
            refusal, _ = self.start(Path(name) / "7", OSError("docker run failed"), sealing=lost)
        self.assertEqual((refusal.code, refusal.write_status, refusal.missing), ("PAPER_START_FAILED", "written", ("7",)))
        self.assertIn("Cannot connect to the Docker daemon", str(refusal))

    def test_a_directory_left_from_before_seals_start_failed(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "7"
            (root / "inputs").mkdir(parents=True)
            refusal, seal = self.start(root, AssertionError("no binding after a failed mkdir"))
        self.assertEqual(refusal.code, "PAPER_START_FAILED")
        self.assertIn("FileExistsError", seal.call_args.kwargs["start_error"])

    def test_a_duration_below_one_second_is_a_usage_error_before_the_ledger_or_docker(self):
        """#4178: it was checked after the runtime image and Docker's containers, so Docker down answered first."""
        profile = SimpleNamespace(database="paper", service_root=Path("/nonexistent"))
        with mock.patch.object(runs.db, "connect", side_effect=AssertionError("ledger reached")), \
                mock.patch.object(runs.image, "resolve", side_effect=AssertionError("image reached")), \
                mock.patch.object(runs, "containers", side_effect=AssertionError("docker reached")):
            caught = refused(runs.start, profile, {}, None, "example@1", ["BTCUSDT"], None, 0,
                             research=profile)
            self.assertEqual(caught.code, "USAGE_ERROR")
            with self.assertRaisesRegex(AssertionError, "ledger reached"):  # one second is a duration
                runs.start(profile, {}, None, "example@1", ["BTCUSDT"], None, 1, research=profile)


class RecoveryCheckTests(unittest.TestCase):
    def test_the_check_replays_the_days_before_the_market_day_and_refuses_what_it_does_not_pass(self):
        """`paper start`'s recovery check (engine.recovery): a day and an hour to the market day's first hour, the
        runner's --recovery-check; a recovered replay that differs, or no verdict, refuses the start. #5358: it exports
        the one-minute bars and funding settlements (at most 8 h apart) the WARMUP declares before its trading start."""
        minutes = {"1-MINUTE": 60}
        for warmup, first in (({"1-MINUTE": 1440}, "2026-12-08T00:00:00Z"), ({"1-MINUTE": 60, "FUNDING": 6},
                              "2026-12-07T00:00:00Z"), ({"1-DAY": 30, "FUNDING": 1}, "2026-12-08T16:00:00Z")):
            with self.subTest(warmup=warmup), \
                    mock.patch.object(unrecorded, "replay_unrecorded", return_value={"status": "passed", "problems": []}) as replay:
                preparation.recovery_diverges({}, "2026-12-10", b"source", "S", {"image_ref": "image"}, ["BTCUSDT"], "3", warmup)
                argv = replay.call_args.args[0].argv
                self.assertEqual(argv[argv.index("--start") + 1], first)
                self.assertEqual(replay.call_args.args[0].memory, room.reservation(1, 0, "1-DAY" in warmup))
        diverged = {"code": "RUNTIME_FAILURE_RECORDED", "locator": "recovery_check:unconstructed",
                    "message": "Refusal RECOVERY_DIVERGES in recovery_check: RECOVERY_DIVERGES: orders differ"}
        unsupported = {**diverged, "message": "Refusal RECOVERY_UNSUPPORTED in recovery_check: RECOVERY_UNSUPPORTED: a timer"}
        unchecked = {"code": "RUNNER_REFUSED", "locator": "replay:WARMUP_INSUFFICIENT", "message": "no warm-up"}
        for found, code in (({"status": "passed", "problems": []}, None),
                            ({"status": "invalid", "problems": [diverged]}, "PAPER_RECOVERY_DIVERGES"),
                            ({"status": "invalid", "problems": [unsupported]}, "PAPER_RECOVERY_UNSUPPORTED"),
                            ({"status": "invalid", "problems": [unchecked]}, "PAPER_RECOVERY_UNCHECKED")):
            with self.subTest(code=code), \
                    mock.patch.object(unrecorded, "replay_unrecorded", return_value=found) as replay:
                check = (preparation.recovery_diverges, {}, "2026-12-10", b"source", "S", {"image_ref": "image"}, ["BTCUSDT"],
                         "3", minutes)
                if code is None:
                    check[0](*check[1:])
                else:
                    self.assertEqual(refused(*check).code, code)
                argv = replay.call_args.args[0].argv
                self.assertEqual(argv[argv.index("--start") + 1], "2026-12-08T23:00:00Z")
                self.assertEqual(argv[argv.index("--trade-start") + 1], "2026-12-09T00:00:00Z")
                self.assertEqual(argv[argv.index("--end") + 1], "2026-12-10T01:00:00Z")
                self.assertIn("--recovery-check", argv)
                # #6271: its stages limited as a replay of its size, not to the whole 16 GiB stage limit
                self.assertEqual(replay.call_args.args[0].memory, room.reservation(1, 0))
                self.assertLess(replay.call_args.args[0].memory, container.STAGE_MEMORY_BYTES // 7)
        from crosscheck import rerun
        # each input a source may read, alone and after the others
        for codes in (*((code,) for code in rerun.UNSERVED), tuple(rerun.UNSERVED), tuple(reversed(rerun.UNSERVED))):
            with self.subTest(codes=codes), mock.patch.object(unrecorded, "replay_unrecorded", side_effect=[
                    *({"status": "invalid", "problems": [{"code": "RUNNER_REFUSED", "locator": f"replay:{code}", "message": code}]} for code in codes),
                    {"status": "passed", "problems": []}]) as replay:
                preparation.recovery_diverges({}, "2026-12-10", b"source", "S", {"image_ref": "image"}, ["BTCUSDT"], "3", minutes)
            self.assertEqual(replay.call_args.args[0].argv[-len(codes):], [rerun.UNSERVED[code] for code in codes])
            self.assertEqual(replay.call_args.args[0].memory, room.reservation(1, 0))
        for call in replay.call_args_list:  # the docker-api proxy refuses any container paper does not name trade-paper-*
            self.assertRegex(call.args[0].name, r"^trade-paper-[a-zA-Z0-9_.-]+$")

        def exits(given, output):  # #5400: its stderr goes with it
            output.mkdir(parents=True)
            (output / "native.stderr.txt").write_text("".join(f"early {index}\n" for index in range(400))
                                                      + "unable to upgrade to tcp, received 403\n")
            return {"status": "invalid", "path": str(output), "problems": [
                {"code": "NATIVE_EXIT_NONZERO", "message": "the native runner exited 1"},
                {"code": "AUDIT_FINDINGS", "message": "the independent audit found a problem", "locator": finding}]}
        finding = "ENTRY_ORDER_OUTSIDE_MEMBERSHIP: order-1 (R1-BTC, BTCUSDT-PERP.BINANCE)"
        with mock.patch.object(unrecorded, "replay_unrecorded", side_effect=exits) as replay:
            caught = refused(preparation.recovery_diverges, {}, "2026-12-10", b"source", "S", {"image_ref": "image"},
                             ["BTCUSDT"], "3", minutes)
        self.assertEqual(caught.code, "PAPER_RECOVERY_UNCHECKED")
        self.assertIn(finding, caught.message)  # audit.json goes with the scratch, so the refusal names what it found
        tail = caught.message.split("\n\nThe native stage's stderr ended:\n")[1]
        self.assertTrue(tail.endswith("early 399\nunable to upgrade to tcp, received 403"))
        self.assertTrue(tail.startswith("early ") and len(tail) <= 1500 and "early 0\n" not in tail)
        self.assertFalse(replay.call_args.args[1].parent.exists())  # the audit wrote nothing; the scratch is gone


@unittest.skipUnless(BINARY, SKIP)
class RefusedStartWritesNothingTests(unittest.TestCase):
    """A refused `paper start` says write_status not_written, so it leaves the Paper database as it was: the
    source copy comes after every refusal that needs no write (memory admission, a running run of the source)."""

    def setUp(self):
        service = Service()
        self.addCleanup(service.close)
        self.research = service.ledger("research")
        self.profile = service.ledger("paper", holds="paper")
        strategies.publish_candidate(self.research, RECOVERING, "start", "Fixture", "template root")
        with mock.patch.object(strategies, "unnamed_recovery", return_value=[]):
            strategies.publish_candidate(self.research, PLAIN, "plain", "Fixture", "no recovery")
        self.sha = sha(RECOVERING)

    def copies(self) -> int:
        with db.connect(self.profile, "reader") as conn:
            return conn.rows("SELECT COUNT(*) FROM paper_source")[0][0]

    def start(self, *, present=(), admit=None, declared=None, candidate="start@1", membership=None, universe=None,
              symbols=None, checked=None, rows=(), warmup=None):
        """`universe`: the market's whole membership, chosen from by the real selection (`symbols`, None the pool).
        `checked`: what the recovery check raises (preparation.recovery_diverges), nothing by default.
        `rows`: Binance's contract rows, or what reading them raises."""
        membership = membership or MEMBER
        chosen = mock.patch.object(preparation, "selection", return_value=("c" * 32, membership, ["BTCUSDT"])) \
            if universe is None else mock.patch("market.universe.membership_path", **{"side_effect" if callable(universe) else "return_value": universe})
        with mock.patch.object(runs.image, "resolve", return_value={"image_ref": "image@sha256:" + "a" * 64}), \
                mock.patch.object(runs, "containers", return_value=list(present)), chosen, \
                mock.patch("market.files.open_market"), mock.patch("market.files.resolve_day", return_value="c" * 32), \
                mock.patch.object(preparation, "terms_of", return_value={}), \
                mock.patch.object(preparation, "recovery_diverges", side_effect=checked), \
                mock.patch.object(preparation, "declared_warmup", return_value=warmup or {}), \
                mock.patch("engine.klines.contracts", side_effect=[rows]), \
                mock.patch.object(runs, "memory_state", return_value={
                    "budget": 8192, "reserved": 8192 if admit == "full" else 0, "host_available": None,
                    "free": 0 if admit == "full" else 8192, "room": 8192, "smallest": 640}), \
                mock.patch.object(runs.records, "open_paper_run", side_effect=declared or AssertionError("declared")):
            runs.start(self.profile, {}, None, candidate, symbols, None, research=self.research,
                                   pool=symbols is None)

    def test_a_source_whose_recovery_diverges_is_refused_before_its_copy(self):
        caught = refused(self.start, checked=refuse("PAPER_RECOVERY_DIVERGES", "differ"))
        self.assertEqual((caught.code, caught.write_status), ("PAPER_RECOVERY_DIVERGES", "not_written"))
        self.assertEqual(self.copies(), 0)

    def test_the_recovery_check_holds_back_a_release_alone_and_what_changed_meanwhile_is_asked_again(self):
        """#6902: a check of a quarter of an hour kept every other run from being stopped, sealed and resumed."""
        present, free, held = [], [], []

        def checked(*_):
            def other():  # another command: a thread has the locks it took
                with recovery.operation(self.profile):
                    free.append(True)
                held.append(refused(release_plane.barrier, self.profile).code)  # it stops the controller the start runs in
            with mock.patch.object(recovery, "WAIT_SECONDS", 0):
                thread = threading.Thread(target=other)
                thread.start()
                thread.join()
            present.append({"paper_id": 1, "role": "runner", "running": True, "source_sha256": self.sha})
        with mock.patch.object(runs, "_source_running", lambda found, _: bool(present)), \
                mock.patch.object(runs, "paused_runs", return_value=set()):
            caught = refused(self.start, checked=checked)
        self.assertEqual((free, held, caught.code, self.copies()), ([True], ["PAPER_LIFECYCLE_BUSY"], "PAPER_RUN_ACTIVE", 0))

    def test_a_start_refused_for_memory_copies_no_source(self):
        caught = refused(self.start, admit="full")
        self.assertEqual((caught.code, caught.write_status), ("PAPER_MEMORY_FULL", "not_written"))
        self.assertEqual(self.copies(), 0)

    def test_a_start_refused_for_a_running_run_of_the_source_copies_no_source(self):
        running = [{"name": "r", "paper_id": 1, "role": "runner", "source_sha256": self.sha, "running": True}]
        caught = refused(self.start, present=running)
        self.assertEqual((caught.code, caught.write_status), ("PAPER_RUN_ACTIVE", "not_written"))
        self.assertEqual(self.copies(), 0)

    def test_a_start_refused_for_a_paused_run_of_the_source_copies_no_source(self):
        """A paused run (its runner exited, unsealed, awaiting the daemon's resume) holds its source like a running one
        (#4132); the same run once stopped by the user (STOP: the daemon seals it) does not."""
        paused = [{"name": "r", "paper_id": 1, "role": "runner", "source_sha256": self.sha, "running": False}]
        out = runs.run_dir(self.profile, 1) / "out"
        (out / "recovery").mkdir(parents=True)
        (out / "recovery" / "current.json").write_text("{}")  # the clean checkpoint a resume continues from
        with mock.patch.object(runs, "oom_killed", return_value=False):
            caught = refused(self.start, present=paused)
            self.assertEqual((caught.code, caught.write_status), ("PAPER_RUN_ACTIVE", "not_written"))
            self.assertEqual(self.copies(), 0)
            (out / "STOP").touch()
            with self.assertRaises(RuntimeError):
                self.start(present=paused, declared=RuntimeError("declared"))
        self.assertEqual(self.copies(), 1)

    def test_a_source_without_paper_recovery_or_a_contract_outside_the_universe_is_refused_before_its_copy(self):
        caught = refused(self.start, candidate="plain@1")
        self.assertEqual((caught.code, caught.write_status, caught.missing),
                         ("PAPER_RECOVERY_UNDECLARED", "not_written", ("PAPER_RECOVERY", "on_save", "on_load")))
        caught = refused(self.start, membership={"universe_rule": "fixed", "membership": {"BTCUSDT": [[0, 1]]}})
        self.assertEqual((caught.code, caught.write_status, caught.missing),
                         ("PAPER_NOT_IN_UNIVERSE", "not_written", ("BTCUSDT",)))
        self.assertEqual(self.copies(), 0)

    def test_a_start_in_a_months_last_minutes_is_judged_at_the_runners_input_start(self):
        """#4115: the runner takes its input start up to INPUT_START_WITHIN_NS after the start's clock reading. In a
        month's last minutes a named contract the universe holds only until the month's end is refused before the copy;
        the pool is the members held through that bound, whether next month's pool grows or shrinks, and
        the declaration stores which of the two the start chose (#4637)."""
        nov, dec, jan = (clock.moment_ns(datetime(year, month, 1, tzinfo=UTC)) for year, month in
                         ((2026, 11), (2026, 12), (2027, 1)))
        last, noon = dec - 40 * 10**9, dec - 12 * 3600 * 10**9  # 2026-11-30 23:59:20 and 12:00
        universe = {"universe_rule": "fixed", "membership": {
            "BTCUSDT": [[nov, jan]], "ETHUSDT": [[dec, jan]], "SOLUSDT": [[nov, dec]]}}
        cases = ((last, ["SOLUSDT"], "PAPER_NOT_IN_UNIVERSE"), (noon, ["SOLUSDT"], ["SOLUSDT"]),
                 (last, None, ["BTCUSDT"]), (noon, None, ["BTCUSDT", "SOLUSDT"]))
        for at, symbols, expected in cases:
            declare = mock.Mock(side_effect=RuntimeError("declared"))
            with self.subTest(at=at, symbols=symbols), mock.patch.object(runs.time, "time_ns", return_value=at):
                try:
                    self.start(universe=universe, symbols=symbols, declared=declare)
                except Refusal as exc:
                    found = exc.code
                except RuntimeError:
                    found = None
                self.assertEqual(found if found else declare.call_args.args[3], expected)
                if not found:
                    self.assertEqual(declare.call_args.args[5]["scope"], "symbols" if symbols else "pool")

    def test_a_start_whose_recovery_check_ends_in_the_next_month_takes_that_months_universe(self):
        """#6947"""
        minute, dec, jan = 60 * 10**9, *(clock.moment_ns(datetime(year, month, 1, tzinfo=UTC)) for year, month in ((2026, 12), (2027, 1)))
        now = [dec - 30 * minute]

        def computed(_market, _day, until, *_):  # membership_path: to the end of the month `until` is in
            return {"universe_rule": "fixed", "membership": {"BTCUSDT": [[0, dec if until < dec else jan]]}}

        def check(*_):
            now[0] = dec + minute
        with mock.patch.object(preparation.time, "time_ns", side_effect=lambda: now[0]), \
                mock.patch.object(runs, "_launch") as launch:
            self.start(universe=computed, symbols=["BTCUSDT"], checked=check)
        self.assertEqual(launch.call_args.args[2]["membership"]["membership"], {"BTCUSDT": [[0, jan]]})

    def test_a_start_is_judged_at_the_input_start_its_warmup_and_its_recovery_check_leave(self):
        """#6605 item 6: the bound was taken before the recovery check and left out the warm-up's paced read, so a start
        some minutes before a month's end was declared and refused by its runner."""
        minute, dec = 60 * 10**9, clock.moment_ns(datetime(2026, 12, 1, tzinfo=UTC))
        names = [f"C{index}USDT" for index in range(50)]
        members = {name: [[0, dec]] for name in names}

        def unimported(_market, _day, until, *_):  # membership_path without the next month
            if until > dec:
                raise refuse("UNIVERSE_NOT_COVERING_WINDOW", "the universe ends with 2026-11")
            return {"universe_rule": "fixed", "membership": members}
        days = {"1-MINUTE": 20_160}  # 50 contracts' 41 pages of weight 2: 3 minutes of the budget more
        self.assertEqual(preparation.input_start_within(50, days), preparation.INPUT_START_WITHIN_NS + 3 * minute)
        short = {"1-HOUR": 48, "4-HOUR": 48, "1-DAY": 48, "FUNDING": 14}  # 500 contracts' three pages of weight 1
        self.assertEqual(preparation.input_start_within(500, short), preparation.INPUT_START_WITHIN_NS + minute)
        for contracts, count, waited in ((500, 15, 5), (1, 150, 0), (199, 90, 0), (200, 90, 5), (500, 90, 10)):  # the last three read for each (#7029)
            self.assertEqual(preparation.input_start_within(contracts, {"FUNDING": count}),
                             preparation.INPUT_START_WITHIN_NS + waited * minute, (contracts, count))
        for (before, checking, warmup, refuses), (universe, code) in itertools.product(
                ((6, 0, {}, False), (6, 0, days, True), (6, 4, {}, True), (12, 4, days, False)),
                (({"universe_rule": "fixed", "membership": members}, "PAPER_NOT_IN_UNIVERSE"),
                 (unimported, "UNIVERSE_NOT_COVERING_WINDOW"))):
            now = [dec - before * minute]
            with self.subTest(before=before, checking=checking, warmup=warmup, code=code), \
                    mock.patch.object(preparation.time, "time_ns", side_effect=lambda now=now: now[0]):
                def check(*_, now=now, checking=checking):
                    now[0] += checking * minute
                caught = None
                try:
                    self.start(universe=universe, symbols=names, checked=check, warmup=warmup,
                               declared=RuntimeError("declared"))
                except Refusal as exc:
                    caught = exc
                except RuntimeError:
                    pass
                self.assertEqual(caught and (caught.code, caught.write_status),
                                 (code, "not_written") if refuses else None)

    def test_a_contract_binance_no_longer_trades_is_left_out_of_the_pool_and_refused_when_named(self):
        """#6322: a pool run with one ended TERMS_CHANGED at once. Only Binance's own status leaves one out: one it
        does not list, or gives no status of, or a read that failed, is left to the runner's TERMS_CHANGED."""
        universe = {"universe_rule": "fixed", "membership": {
            symbol: [[0, 2 ** 63 - 1]] for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")}}
        rows = [{"symbol": "BTCUSDT", "status": "TRADING"}, {"symbol": "ETHUSDT", "status": "SETTLING"},
                {"symbol": "XRPUSDT"}]
        for found, symbols, expected in ((rows, None, ["BTCUSDT", "SOLUSDT", "XRPUSDT"]),
                                         (OSError("no network"), None, ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"]),
                                         (rows, ["BTCUSDT", "SOLUSDT"], ["BTCUSDT", "SOLUSDT"])):
            declare = mock.Mock(side_effect=RuntimeError("declared"))
            with self.subTest(found=found, symbols=symbols), self.assertRaisesRegex(RuntimeError, "declared"):
                self.start(universe=universe, symbols=symbols, rows=found, declared=declare)
            self.assertEqual(declare.call_args.args[3], expected)
        for symbols, given in ((["BTCUSDT", "ETHUSDT"], universe),  # named, or the pool holds no other
                               (None, {**universe, "membership": {"ETHUSDT": [[0, 2 ** 63 - 1]]}})):
            caught = refused(self.start, universe=given, symbols=symbols, rows=rows,
                             checked=AssertionError("the recovery check ran"))
            self.assertEqual((caught.code, caught.write_status, caught.missing),
                             ("PAPER_INSTRUMENT", "not_written", ("ETHUSDT",)))

    def test_an_admitted_start_copies_the_source_once(self):
        """The control: the same start, admitted, reaches the copy (and stops at the declaration the test stubs)."""
        with self.assertRaises(RuntimeError):
            self.start(declared=RuntimeError("declared"))
        self.assertEqual(self.copies(), 1)


class RecoveryNamesTests(unittest.TestCase):
    """paper start's check never refuses a source the runner would find declaring recovery."""

    def test_the_page_knows_a_refusal_that_passes_by_words_a_resume_says(self):
        """ide/web/src/model/recovery.ts: reworded here alone, a passing refusal would take the page's Resume away."""
        page = (Path(__file__).parents[2] / "ide/web/src/model/recovery.ts").read_text()
        phrases = re.findall(r'"([^"]+)"', re.search(r"const PASSING = \[(.*)\];", page)[1])
        said = inspect.getsource(runs.resume)
        self.assertEqual([phrase for phrase in phrases if phrase not in said], [])
        self.assertEqual(len(phrases), 2)

    def test_a_source_the_runner_finds_declaring_recovery_names_all_three(self):
        from engine.paper_session import declares_recovery
        shapes = {
            "own": RECOVERING,
            "base of the file, hooks bound by assignment": b"""from nautilus_trader.trading import Strategy


def keep(self):
    return {}


class Base(Strategy):
    on_save = keep
    on_load = lambda self, state: None


class Fixture(Base):
    PAPER_RECOVERY = 2 - 1
""",
            "flag set after the class": RECOVERING.replace(b"    PAPER_RECOVERY = 1\n", b"") + b"Fixture.PAPER_RECOVERY = 1\n",
        }
        for shape, text in shapes.items():
            with self.subTest(shape):
                namespace: dict = {}
                exec(compile(text, "<strategy>", "exec"), namespace)
                self.assertTrue(declares_recovery(namespace["Fixture"]))
                self.assertEqual(strategies.unnamed_recovery(text), [])

    def test_a_missing_name_is_reported(self):
        self.assertEqual(strategies.unnamed_recovery(RECOVERING.replace(b"on_load", b"on_restore")), ["on_load"])
        self.assertEqual(strategies.unnamed_recovery(PLAIN), ["PAPER_RECOVERY", "on_save", "on_load"])


class MonthFileTests(unittest.TestCase):
    def test_a_month_is_written_once_when_due(self):
        profile, row = mock.Mock(), {"symbols": ["AAAUSDT"], "created_at": datetime(2026, 1, 3)}
        with tempfile.TemporaryDirectory() as name, mock.patch.object(runs.db, "connect"), \
                mock.patch.object(runs.records, "read_paper_run", return_value=row), \
                mock.patch.object(runs, "run_dir", return_value=Path(name)), mock.patch.object(runs.time, "time_ns") as clock, \
                mock.patch("market.universe.month_file", return_value=None) as computed:
            (Path(name) / "inputs").mkdir()

            def at(day):
                clock.return_value = int(datetime.fromisoformat(day + "+00:00").timestamp()) * 10**9
                return runs.months(profile, 4)["written"]
            self.assertEqual(at("2026-01-31T11:59:59"), [])
            computed.assert_not_called()
            self.assertEqual(at("2026-01-31T12:00:00"), [])  # not certain yet
            self.assertEqual(list((Path(name) / "inputs").iterdir()), [])
            computed.return_value = b"{}"
            self.assertEqual(at("2026-03-02T00:00:00"), ["2026-02"])  # a host that was off: each month in turn
            self.assertEqual(at("2026-03-02T00:00:00"), ["2026-03"])
            self.assertEqual(at("2026-03-02T00:00:00"), [])
            self.assertEqual([call.args[:2] for call in computed.call_args_list],
                             [(["AAAUSDT"], month) for month in ("2026-02", "2026-02", "2026-03")])
