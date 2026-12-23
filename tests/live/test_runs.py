"""Private Live custody survives unknown launches and never mistakes process exit for flatness."""

import copy
from contextlib import ExitStack, suppress
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
import unittest.mock
from unittest.mock import patch

from cli import live_commands, main as cli
from engine.config import RUNTIME_CONTRACT
from engine.live_errors import LiveRefusal
from shared.errors import Refusal
from ledger import db
from live import host as host_runtime
from live import authority, compare, configuration, dossier, inventory, release, runs, state
from tests.live.authority_fixture import install, launch, maintain, prepare, prepare_locked
from tests.live.durable import assert_durable_replace
from tests.helpers import refused


MARKET_TERMS = dossier.market_terms  # LiveFixture replaces it; test_market_terms_* reads it
REQUIRE_CLEAR = inventory.require_clear  # install replaces it; release_check asks it
MARKET = {"market_day": "2026-11-09", "terms": {"BTCUSDT": {"price_increment": "0.10", "size_increment": "0.001", "min_notional": "50"}}}
EVIDENCE = [{"trial_id": 7, "starting_balance_usdt": "100", "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "c" * 64}]
IDENTITY = {"image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64, "image_digest": "sha256:" + "a" * 64,
            "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}


class LiveFixture(unittest.TestCase):
    PATCH_EVIDENCE = True  # tests/live/test_replay_evidence.py reads the ledger instead

    def setUp(self):
        if self.PATCH_EVIDENCE:
            evidence = patch.object(dossier, "evidence", return_value=EVIDENCE)
            evidence.start()
            self.addCleanup(evidence.stop)
        # The closing history verdict: tests/live/test_replay_evidence.py reads it from the ledger.
        decided = patch.object(runs.admission, "unfalsified", return_value={"line": "line", "judged_on": "2026-12-01"})
        decided.start()
        self.addCleanup(decided.stop)
        patcher = patch.object(runs.key, "require_limits")  # tests/live/test_key.py covers the read.
        self.key_limits = patcher.start()
        self.addCleanup(patcher.stop)
        market = patch.object(dossier, "market_terms", return_value=MARKET)  # test_market_terms_* covers the read
        market.start()
        self.addCleanup(market.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "live-root"  # as under every release state
        self.authority = install(self, self.root)
        self.scope = authority.from_file(self.authority.file, self.authority.binding)
        self.credentials = self.root / "credentials.json"
        state.write_new(self.credentials, b'{"api_key":"example-key","api_secret":"example-secret"}')
        self.run_id = "probe-one"
        self.directory = state.directory(self.root, self.run_id)
        for part in (self.directory, self.directory / "inputs", self.directory / "out", self.directory / "egress"):
            state.private_directory(part)
        self.manifest = {
            "format": runs.MANIFEST_FORMAT, "run_id": self.run_id, "research_at": "a" * 32, "runtime": IDENTITY,
            "symbols": ["BTCUSDT"],
            "candidate": {"strategy_id": "example", "revision": 1},
            "source": {"entry_class": "Example", "source_sha256": hashlib.sha256(b"source").hexdigest()},
            "universe_sha256": hashlib.sha256(b"{}").hexdigest(),
            "config": {"environment": "live", "memory": "2g", "duration_seconds": 60}, "credential_binding": hashlib.sha256(b"example-key").hexdigest(),
            "evidence": EVIDENCE,
        }
        state.write_new(self.directory / "inputs" / "strategy.py", b"source")
        state.write_new(self.directory / "inputs" / "universe.json", b"{}")
        state.write_new(self.directory / "inputs" / "manifest.json", state.encode(self.manifest))

    def launch_record(self, mode="run"):
        state.append(self.root / "account.jsonl", "reserved", self.run_id)
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id,
                     mode=mode, container="runner", credentials_path=str(self.credentials))
        state.append(self.directory / "lifecycle.jsonl", "container_started", self.run_id,
                     mode=mode, container="runner", container_id="c" * 64)

    def damage(self, kind):
        path = self.directory / "inputs" / ("universe.json" if kind == "universe" else "strategy.py")
        if kind == "missing":
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(b"changed")

    def inspected(self, role="runner", *, running=True, mode="run"):
        names = host_runtime.resource_names(self.root, self.run_id)
        network = {"Id": "d" * 64, "Name": names["network"], "Driver": "bridge", "Internal": True,
                   "Labels": {"trade.live.run": self.run_id}}
        bridge = {"Id": "e" * 64, "Name": "bridge", "Driver": "bridge", "Internal": False, "Labels": {}}
        name = "runner" if role == "runner" else names["egress"]
        mounts = [{"Type": "bind", "Source": str(self.directory / "out"), "Destination": "/reports", "RW": True},
                  {"Type": "bind", "Source": str(self.directory / "inputs"), "Destination": "/inputs", "RW": False},
                  {"Type": "bind", "Source": str(self.credentials),
                   "Destination": "/run/secrets/binance.json", "RW": False}]
        networks = {names["network"]: {"NetworkID": network["Id"]}}
        command = ["-m", "engine.live", *host_runtime.runner_args(mode)]
        memory = 2 * 1024 ** 3
        if role == "egress":
            mounts = [{"Type": "bind", "Source": str(self.directory / "egress"),
                       "Destination": "/reports", "RW": True}]
            networks["bridge"] = {"NetworkID": bridge["Id"]}
            command = ["-m", "engine.egress", "--port", "3128", "--log", "/reports/egress.log", "--environment", "live"]
            memory = 256 * 1024 ** 2
        image = {"Id": "sha256:" + "b" * 64, "RepoDigests": [IDENTITY["image_ref"]],
                 "Os": "linux", "Architecture": "amd64", "Config": {"Env": ["PATH=/usr/bin"]}}
        actual = {"Id": "c" * 64, "Name": "/" + name, "Image": image["Id"],
                  "Config": {"Image": IDENTITY["image_ref"], "Entrypoint": ["python"], "Cmd": command,
                             "Env": ["PATH=/usr/bin", "PYTHONDONTWRITEBYTECODE=1"],
                             "Labels": {"trade.live.run": self.run_id, "trade.live.role": role},
                             "User": f"{os.geteuid()}:{os.getegid()}"},
                  "HostConfig": {"NetworkMode": names["network"], "Privileged": False, "ReadonlyRootfs": True,
                                 "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"], "Memory": memory,
                                 "MemorySwap": memory, "PidsLimit": 256,
                                 "Tmpfs": {"/tmp": "rw,nosuid,noexec,size=1073741824"}},
                  "Mounts": mounts, "NetworkSettings": {"Networks": networks},
                  "State": {"Running": running, "ExitCode": 0}}
        return {("container", name): actual, ("image", IDENTITY["image_ref"]): image,
                ("network", names["network"]): network, ("network", "bridge"): bridge}

    @staticmethod
    def docker_view(resources, calls):
        def call(*argv, **kwargs):
            calls.append(argv)
            if len(argv) == 3 and argv[1] == "inspect":
                found = resources.get((argv[0], argv[2]))
                if found is None:
                    return subprocess.CompletedProcess(argv, 1, "", "Error: No such object: " + argv[2])
                return subprocess.CompletedProcess(argv, 0, json.dumps([found]), "")
            if argv[0] == "logs":
                return subprocess.CompletedProcess(argv, 0, "retained log\n", "")
            raise AssertionError(f"unexpected Docker operation {argv}")
        return call


class LiveCustodyTests(LiveFixture):
    def setUp(self):
        super().setUp()
        for name in ("_recycle", "_recycle_others"):  # LiveRecycleTests covers these against a fake host.
            patcher = patch.object(runs, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_market_terms_are_read_at_the_latest_market_day_and_an_unreadable_market_is_refused(self):
        self.assertEqual(refused(MARKET_TERMS, self.root / "no-market", ["BTCUSDT"],
                                 error=LiveRefusal).code, "LIVE_MARKET_TERMS")
        commit = "2026-11-09"
        with patch("market.files.resolve_day", return_value=commit) as resolved, \
                patch("market.instrument.terms", side_effect=lambda market, at, symbol: {"at": at, "symbol": symbol}):
            found = MARKET_TERMS(self.root, ["BTCUSDT"])
        self.assertIsNone(resolved.call_args.args[1])
        self.assertEqual(found, {"market_day": commit, "terms": {"BTCUSDT": {"at": commit, "symbol": "BTCUSDT"}}})

    def test_the_control_takes_binances_leverage_range_from_engine_config(self):
        for leverage in ("0", "126", "03", "2.5", 3, None):
            with self.subTest(leverage=leverage):
                self.assertEqual(refused(configuration.run_config,
                                         {"environment": "live", "drawdown_brake": "0.15", "duration_seconds": 8100, "leverage": leverage},
                                         error=LiveRefusal).code, "LIVE_CONFIG")
        for leverage in ("1", "125"):
            self.assertEqual(configuration.run_config({"environment": "live", "drawdown_brake": "0.15",
                                                       "duration_seconds": 8100, "leverage": leverage})["leverage"],
                             leverage)

    def test_the_control_takes_only_a_brake_at_most_the_drawdown_target(self):
        self.assertEqual(configuration.run_config({"environment": "live", "drawdown_brake": "0.05", "duration_seconds": None,
                                                   "leverage": "3"})["drawdown_brake"], "0.05")
        for limit in ("0", "NaN", "0.1501"):
            with self.subTest(limit):
                caught = refused(configuration.run_config, {"environment": "live", "drawdown_brake": limit,
                                                            "duration_seconds": None, "leverage": "3"},
                                 error=LiveRefusal)
            self.assertEqual(caught.code, "LIVE_CONFIG")

    def test_a_key_that_is_refused_takes_no_slot_and_a_reconcile_does_not_ask(self):
        self.key_limits.side_effect = LiveRefusal("LIVE_KEY_WITHDRAWAL", "withdrawals on")
        with patch.object(runs, "_network") as network:
            caught = refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                             error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_KEY_WITHDRAWAL")
        network.assert_not_called()
        self.assertFalse((self.root / "account.jsonl").exists())
        self.key_limits.assert_called_once_with(self.credentials, "live")  # a timed run's key is checked the same way
        self.key_limits.reset_mock()
        self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "reconcile", scope=self.scope,
                                 error=LiveRefusal).code, "LIVE_RUN_MISSING")
        (self.directory / "out" / "armed.json").write_text("{}")
        with patch.object(runs, "_network", side_effect=RuntimeError("past the key check")), self.assertRaises(RuntimeError):
            launch(self.root, self.run_id, self.credentials, "reconcile", scope=self.scope)
        self.key_limits.assert_not_called()

    def test_status_says_why_the_run_began_to_stop_and_a_damaged_journal_does_not_hide_the_state(self):
        self.launch_record()
        journal = self.directory / "out" / "events.jsonl"
        with patch.object(runs, "_outcome", return_value=("unresolved", 137)):
            self.assertIsNone(runs.status(self.root, self.run_id)["stop_reason"])
            for reason, shown in (("interrupted", "interrupted"), ("rewarming", None), ("held_flat", "held_flat")):
                state.append(journal, "stopping", self.run_id, reason=reason)
                self.assertEqual(runs.status(self.root, self.run_id)["stop_reason"], shown)
                state.append(journal, "resuming", self.run_id)  # the run goes on
                self.assertIsNone(runs.status(self.root, self.run_id)["stop_reason"])
            state.append(journal, "stopping", self.run_id, reason="drawdown")
            state.append(journal, "stopping", self.run_id, reason="requested")  # A later reconcile's own stop.
            self.assertEqual(runs.status(self.root, self.run_id)["stop_reason"], "drawdown")
            with journal.open("ab") as stream:
                stream.write(b'{"event":"par')
            self.assertEqual(runs.status(self.root, self.run_id)["stop_reason"], "drawdown", "its whole lines still say why")
            with journal.open("ab") as stream:
                stream.write(b"\n")
            result = runs.status(self.root, self.run_id)
        self.assertEqual((result["state"], result["exit_code"], result["stop_reason"]), ("unresolved", 137, None))

    def test_failed_launch_retains_account_custody_and_inputs(self):
        with patch.object(runs, "_network", return_value={"network": "network"}), \
                patch.object(host_runtime, "checked", side_effect=RuntimeError("unknown launch")):
            with self.assertRaises(RuntimeError):
                launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)
        self.assertEqual(runs.active_run(self.root), self.run_id)
        self.assertEqual(runs.host_events(self.directory)[-1]["event"], "launch_unresolved")
        self.assertTrue((self.directory / "inputs" / "manifest.json").exists())

    def test_exited_container_is_unresolved_until_fresh_native_flat_receipt(self):
        self.launch_record()
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 0}}):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            self.assertEqual(runs.active_run(self.root), self.run_id)
            state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
            self.assertEqual(maintain(self.root, self.run_id)["state"], "clean_stopped")
            self.assertIsNone(runs.active_run(self.root))

    def test_damaged_inputs_release_the_slot_on_the_same_proof_alone(self):
        """#6176: the verified container ended with 0 and the journal is flat since the launch, or the run never armed."""
        damaged = {}
        self.launch_record()
        journal = self.directory / "out" / "events.jsonl"
        state.append(journal, "connecting", self.run_id)
        stopped = {"Running": False, "Status": "exited", "ExitCode": 0}

        def maintained(**fields):
            resources = self.inspected(running=False)
            resources[("container", "runner")]["State"] = {**stopped, **fields}
            with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])):
                found = maintain(self.root, self.run_id)
            return found["state"], runs.active_run(self.root)

        for kind in ("missing", "changed", "universe"):
            self.damage(kind)
            damaged[kind] = refused(runs.read_manifest, self.root, self.run_id, error=LiveRefusal).code
            self.assertEqual(maintained(Running=True, Status="running"), ("running", self.run_id))
            self.assertEqual(maintained(), ("unresolved", self.run_id))  # exited 0, not flat
        self.assertEqual(set(damaged.values()), {"LIVE_IDENTITY_CHANGED"})
        state.append(journal, "clean_stop", self.run_id)
        self.assertEqual(maintained(ExitCode=1), ("unresolved", self.run_id))
        self.assertEqual(maintained(ExitCode=137), ("unresolved", self.run_id))
        self.assertEqual(maintained(Running=True, Status="running"), ("running", self.run_id))
        self.assertEqual(maintained(), ("clean_stopped", None))
        self.assertEqual(self.released(), ["native_and_venue_flat"])

    def test_a_running_run_with_damaged_inputs_is_not_told_as_a_failed_key(self):
        from contextlib import contextmanager
        from live import control, serve
        self.launch_record()
        self.damage("missing")

        @contextmanager
        def mutation(*, maintenance):
            with state.existing(self.root, exclusive=True):
                yield self.root

        with patch.object(host_runtime, "docker", side_effect=self.docker_view(self.inspected(), [])), \
                patch.object(serve.authority, "retained", return_value=SimpleNamespace(mutation=mutation)), \
                patch.object(control, "key_check_due", return_value=True):
            serve.maintain_existing(SimpleNamespace(root=self.root, market_root=self.root, execution_only=False))
        self.assertEqual(serve.refusal(self.run_id), "LIVE_IDENTITY_CHANGED")
        self.key_limits.assert_not_called()
        self.assertFalse([row for row in runs.host_events(self.directory) if row["event"] in runs.KEY_EVENTS])

    def test_damaged_inputs_release_a_run_that_never_armed(self):
        self.launch_record()
        self.damage("missing")
        with patch.object(runs, "inspect_runner", return_value=self.EXITED):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "not_armed")
        self.assertEqual(self.released(), ["never_armed"])

    def test_old_flat_receipt_cannot_release_new_reconciliation(self):
        state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
        self.launch_record("reconcile")
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 0}}):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            self.assertEqual(runs.active_run(self.root), self.run_id)

    def test_failed_final_flush_cannot_release_even_with_visible_terminal_line(self):
        self.launch_record()
        state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 1}}):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            self.assertEqual(runs.active_run(self.root), self.run_id)

    def test_reconcile_stop_alone_does_not_release_but_native_reconciled_flat_does(self):
        self.launch_record("reconcile")
        state.append(self.directory / "out" / "events.jsonl", "reconcile_stopped", self.run_id)
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 0}}):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            self.assertEqual(runs.active_run(self.root), self.run_id)
            state.append(self.directory / "out" / "events.jsonl", "reconciled_flat", self.run_id)
            self.assertEqual(maintain(self.root, self.run_id)["state"], "reconciled_flat")
            self.assertIsNone(runs.active_run(self.root))

    def test_a_venue_flat_reconcile_releases_as_its_own_state_and_unresolved_points_to_the_steps(self):
        self.launch_record("reconcile")
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 0}}):
            found = maintain(self.root, self.run_id)
            self.assertEqual((found["state"], found["note"]), ("unresolved", runs.UNRESOLVED_NOTE))
            state.append(self.directory / "out" / "events.jsonl", "venue_flat", self.run_id)
            found = maintain(self.root, self.run_id)
        self.assertEqual((found["state"], found["exit_code"], found["account_owned"]), ("venue_flat", 0, False))
        self.assertNotIn("note", found)
        self.assertEqual(state.events(self.root / "account.jsonl")[-1]["reason"], "venue_flat")
        self.assertEqual(runs.settled_state(self.root, self.run_id, runs.latest_launch(self.directory)), "venue_flat")

    def test_venue_flat_from_a_failed_or_earlier_runner_keeps_the_slot(self):
        state.append(self.directory / "out" / "events.jsonl", "venue_flat", self.run_id)  # Before this launch.
        self.launch_record("reconcile")
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 0}}):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
        state.append(self.directory / "out" / "events.jsonl", "venue_flat", self.run_id)
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 2}}):
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
        self.assertEqual(runs.active_run(self.root), self.run_id)

    EXITED = {"State": {"Running": False, "Status": "exited", "ExitCode": 2}}

    def released(self):
        return [row["reason"] for row in state.events(self.root / "account.jsonl") if row["event"] == "released"]

    def test_runner_refused_before_arming_releases_the_slot_for_a_new_run(self):
        self.launch_record()
        with patch.object(runs, "inspect_runner", return_value=self.EXITED):
            status = maintain(self.root, self.run_id)
            self.assertEqual((status["state"], status["account_owned"]), ("not_armed", False))
            self.assertEqual(self.released(), ["never_armed"])
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_RESTART_REQUIRES_RECONCILIATION")
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "reconcile", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_RUN_MISSING")
        self.assertIsNone(runs.active_run(self.root))

    def second_run(self):
        other = state.directory(self.root, "probe-two")
        for part in (other, other / "inputs", other / "out"):
            state.private_directory(part)
        for name in ("strategy.py", "universe.json"):
            state.write_new(other / "inputs" / name, (self.directory / "inputs" / name).read_bytes())
        state.write_new(other / "inputs" / "manifest.json", state.encode({**self.manifest, "run_id": "probe-two"}))
        return other

    def test_a_new_run_releases_a_slot_left_by_an_unarmed_run(self):
        self.launch_record()
        self.second_run()
        with patch.object(runs, "inspect_runner", return_value=self.EXITED), \
                patch.object(runs, "_network", return_value={"network": "network"}), \
                patch.object(host_runtime, "container_identity", return_value={"Id": "c" * 64}), \
                patch.object(host_runtime, "checked", return_value="c" * 64):
            self.assertEqual(launch(self.root, "probe-two", self.credentials, "run", scope=self.scope)["state"], "starting")
        self.assertEqual(runs.active_run(self.root), "probe-two")

    def test_slot_reserved_without_any_launch_is_released(self):
        state.append(self.root / "account.jsonl", "reserved", self.run_id)
        self.assertEqual(maintain(self.root, self.run_id)["state"], "prepared")
        self.assertEqual(self.released(), ["never_armed"])
        self.launch_record()  # a later Start armed: that release says nothing about it (#4134)
        state.write_new(self.directory / "out" / "armed.json", b'{"observed_ns": 1}')
        for exit_code, expected in ((137, "interrupted"), (1, "unresolved")):
            with self.subTest(exit_code=exit_code), patch.object(runs, "inspect_runner", return_value={
                    "State": {"Running": False, "Status": "exited", "ExitCode": exit_code}}):
                self.assertEqual(maintain(self.root, self.run_id)["state"], expected)

    def test_a_preflight_runner_alone_does_not_hold_the_slot(self):
        state.append(self.root / "account.jsonl", "reserved", self.run_id)
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id,
                     mode="preflight", container="runner", credentials_path=str(self.credentials))
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": True, "Status": "running"}}):
            maintain(self.root, self.run_id)
        self.assertEqual(self.released(), ["never_armed"])

    def test_any_doubt_about_arming_keeps_the_slot(self):
        for status in ("running", "created", "paused", "restarting", "dead", None):
            with self.subTest(status=status), \
                    patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "Status": status}}):
                self.reset_slot()
                maintain(self.root, self.run_id)
                self.assertEqual(runs.active_run(self.root), self.run_id)
        with self.subTest("missing container"), patch.object(runs, "inspect_runner", return_value=None):
            self.reset_slot()
            maintain(self.root, self.run_id)
            self.assertEqual(runs.active_run(self.root), self.run_id)

    def reset_slot(self, mode="run"):
        (self.root / "account.jsonl").unlink(missing_ok=True)
        (self.directory / "lifecycle.jsonl").unlink(missing_ok=True)
        self.launch_record(mode)

    def test_armed_or_connecting_keeps_the_slot_after_exit(self):
        self.launch_record()
        with patch.object(runs, "inspect_runner", return_value=self.EXITED):
            state.append(self.directory / "out" / "events.jsonl", "connecting", self.run_id)
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            self.assertEqual(runs.active_run(self.root), self.run_id)
            (self.directory / "out" / "events.jsonl").unlink()
            state.write_new(self.directory / "out" / "armed.json", b"{}")
            # Armed, no ending event, but the runner ended by its own refusal: the run is over (20261114-23).
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
        for exit_code, expected in ((1, "unresolved"), (3, "interrupted"), (137, "interrupted"), (143, "interrupted")):
            with self.subTest(exit_code), patch.object(runs, "inspect_runner", return_value={
                    "State": {"Running": False, "Status": "exited", "ExitCode": exit_code}}):
                # Armed, no ending event, and the runner did not end itself in failure (killed, SIGTERM, or a start
                # it gave back): interrupted, the run starts again as itself.
                self.assertEqual(maintain(self.root, self.run_id)["state"], expected)
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 137}}):
            state.append(self.directory / "out" / "events.jsonl", "unresolved", self.run_id)
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")
            state.write_new(self.directory / "out" / "STOP", b"operator stop\n")
            (self.directory / "out" / "events.jsonl").unlink()
            self.assertEqual(maintain(self.root, self.run_id)["state"], "unresolved")  # a stop was asked for
        self.assertEqual(runs.active_run(self.root), self.run_id)

    def test_earlier_timed_out_runner_still_alive_keeps_the_slot(self):
        self.launch_record()
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id,
                     mode="reconcile", container="later", credentials_path=str(self.credentials))
        def inspected(_root, _run, _directory, _manifest, launch):
            return self.EXITED if launch["container"] == "later" else {"State": {"Running": True, "Status": "running"}}
        with patch.object(runs, "inspect_runner", side_effect=inspected):
            maintain(self.root, self.run_id)
        self.assertEqual(runs.active_run(self.root), self.run_id)

    def test_runner_arming_while_being_inspected_keeps_the_slot(self):
        self.launch_record()
        def arm_then_exit(*_):
            state.write_new(self.directory / "out" / "armed.json", b"{}")
            return self.EXITED
        with patch.object(runs, "inspect_runner", side_effect=arm_then_exit):
            self.assertFalse(runs._never_armed(self.root, self.run_id, self.directory, self.manifest))

    def test_reconcile_without_arming_is_refused_before_taking_the_slot(self):
        self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "reconcile", scope=self.scope,
                                 error=LiveRefusal).code, "LIVE_RUN_MISSING")
        self.assertIsNone(runs.active_run(self.root))

    def test_stop_only_writes_request_and_does_not_call_docker(self):
        self.launch_record()
        with patch.object(host_runtime, "docker", side_effect=AssertionError("stop must not kill")):
            runs.stop(self.root, self.run_id)
            runs.stop(self.root, self.run_id)
        self.assertTrue((self.directory / "out" / "STOP").exists())
        self.assertEqual(sum(row["event"] == "stop_requested" for row in runs.host_events(self.directory)), 1)

    def test_a_stop_that_finds_no_run_writes_nothing(self):
        parent = self.root.parent
        (parent / "empty").mkdir(mode=0o700)
        (parent / "linked").symlink_to(parent / "empty")
        (self.root / "account.lock").unlink()

        def files():
            return sorted((str(path.relative_to(parent)), path.lstat().st_mtime_ns) for path in parent.rglob("*"))
        before = files()
        for root, run_id in ((parent / "absent" / "root", self.run_id), (parent / "empty", self.run_id),
                             (parent / "linked", self.run_id), (self.root, "unknown")):
            with self.subTest(root=root.name, run_id=run_id):
                self.assertEqual(refused(runs.stop, root, run_id, error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")
                self.assertEqual(files(), before)

    def test_a_stop_through_a_linked_root_is_refused_and_writes_nothing(self):
        linked = self.root.parent / "linked"
        linked.symlink_to(self.root)
        self.assertEqual(refused(runs.stop, linked, self.run_id, error=LiveRefusal).code, "LIVE_DIRECTORY")
        self.assertFalse((self.directory / "out" / "STOP").exists())

    def test_a_run_whose_account_lock_is_gone_still_stops(self):
        self.launch_record()
        (self.root / "account.lock").unlink()
        self.assertEqual(runs.stop(self.root, self.run_id)["state"], "stop_requested")
        self.assertTrue((self.directory / "out" / "STOP").exists())
        self.assertTrue((self.root / "account.lock").exists())

    def test_a_run_with_a_missing_or_changed_input_still_stops_and_nothing_else_reads_it(self):
        self.launch_record()
        state.write_new(self.directory / "out" / "armed.json", b"{}")
        launched, actual = runs.latest_launch(self.directory), {"State": {"Running": False, "ExitCode": 137}}
        for filename in ("strategy.py", "universe.json"):
            path = self.directory / "inputs" / filename
            whole = path.read_bytes()
            for damage in (path.unlink, lambda path=path: path.write_bytes(b"changed"), lambda path=path: path.chmod(0)):
                with self.subTest(filename=filename):
                    damage()
                    self.assertTrue(runs._interrupted(self.directory, launched, actual))
                    with suppress(LiveRefusal, OSError):
                        runs.stop(self.root, self.run_id)
                    self.assertTrue((self.directory / "out" / "STOP").exists())
                    self.assertFalse(runs._interrupted(self.directory, launched, actual), "it is not started again")
                    self.assertEqual(refused(runs.read_manifest, self.root, self.run_id, error=LiveRefusal).code,
                                     "LIVE_IDENTITY_CHANGED")
                    (self.directory / "out" / "STOP").unlink()
                    path.unlink(missing_ok=True)
                    path.write_bytes(whole)

    def test_a_stop_needs_a_run_of_this_version(self):
        for changed in ({"format": "live-older"}, {"run_id": "another"}):
            (self.directory / "inputs" / "manifest.json").write_bytes(state.encode(self.manifest | changed))
            refused(runs.stop, self.root, self.run_id, error=LiveRefusal)
            self.assertFalse((self.directory / "out" / "STOP").exists())

    def test_key_change_and_source_change_are_refused_before_docker(self):
        self.credentials.write_text('{"api_key":"another-key","api_secret":"another-secret"}')
        with patch.object(host_runtime, "docker", side_effect=AssertionError("no Docker")):
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_ACCOUNT_CHANGED")
            (self.directory / "inputs" / "strategy.py").write_bytes(b"changed")
            for mode in ("preflight", "run", "reconcile"):
                self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, mode, scope=self.scope,
                                         error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")

    def test_an_attempted_run_never_cold_restarts(self):
        self.launch_record()
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 137}}):
            caught = refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                             error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_RESTART_REQUIRES_RECONCILIATION")

    def test_an_interrupted_run_starts_again_unless_it_ended_or_a_stop_was_asked(self):
        class Reached(Exception):
            """The launch got past the restart check."""

        self.launch_record()
        state.write_new(self.directory / "out" / "armed.json", b"{}")
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 137}}), \
                patch.object(runs.key, "require_limits", side_effect=Reached):
            with self.assertRaises(Reached):
                launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)
            state.write_new(self.directory / "out" / "STOP", b"operator stop\n")
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_RESTART_REQUIRES_RECONCILIATION")
            # #4213: a runner killed in a begun stop, of any reason, starts again under STOP only to finish it
            state.append(self.directory / "out" / "events.jsonl", "preflight", self.run_id, mode="run")
            state.append(self.directory / "out" / "events.jsonl", "stopping", self.run_id, reason="interrupted")
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_RESTART_REQUIRES_RECONCILIATION")
            state.append(self.directory / "out" / "events.jsonl", "stopping", self.run_id, reason="drawdown")
            with self.assertRaises(Reached):
                launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)
            # a damaged journal under STOP hides no state: it reads as no begun stop
            journal = (self.directory / "out" / "events.jsonl").read_bytes()
            (self.directory / "out" / "events.jsonl").write_bytes(journal + b'{"event": "unres')
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_RESTART_REQUIRES_RECONCILIATION")
            self.assertEqual(runs.observe(self.root, self.run_id)["state"], "unresolved")
            (self.directory / "out" / "events.jsonl").write_bytes(journal)
            state.append(self.directory / "out" / "events.jsonl", "unresolved", self.run_id)
            caught = refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                             error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_RESTART_REQUIRES_RECONCILIATION")

    def test_a_runner_that_ended_by_its_own_refusal_or_failure_is_not_started_again(self):
        """20261114-23: with no ending event written (a refusal before the journal, a failed write), the runner's
        own exit status still says it decided to end. Only a start it gave back (3) or a kill starts again."""
        class Reached(Exception):
            """The launch got past the restart check."""

        self.launch_record()
        state.write_new(self.directory / "out" / "armed.json", b"{}")
        for exit_code in (1, 2):
            with self.subTest(exit_code), patch.object(runs, "inspect_runner", return_value={
                    "State": {"Running": False, "ExitCode": exit_code}}), \
                    patch.object(runs.key, "require_limits", side_effect=Reached):
                caught = refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                 error=LiveRefusal)
                self.assertEqual(caught.code, "LIVE_RESTART_REQUIRES_RECONCILIATION")
        with patch.object(runs, "inspect_runner", return_value={"State": {"Running": False, "ExitCode": 3}}), \
                patch.object(runs.key, "require_limits", side_effect=Reached):
            with self.assertRaises(Reached):
                launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)

    def test_at_most_three_restarts_an_hour(self):
        for _ in range(4):  # the first start and three restarts
            state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="run")
        now = max(row["observed_ns"] for row in state.events(self.directory / "lifecycle.jsonl"))
        self.assertFalse(runs.restarts_due(self.directory, now))
        self.assertTrue(runs.restarts_due(self.directory, now + runs.HOUR_NS))
        # #4234: a first start more than an hour old is no restart, and three restarts in the hour are the limit
        (self.directory / "lifecycle.jsonl").unlink()
        for at in (now - 2 * runs.HOUR_NS, now - 2, now - 1, now):
            state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="run",
                         observed_ns=at)
        self.assertFalse(runs.restarts_due(self.directory, now))

    def test_a_running_runs_key_is_checked_hourly_and_each_failure_and_recovery_journalled_once(self):
        from contextlib import contextmanager
        from live import control, serve
        control._KEY_CHECKED.pop(self.run_id, None)
        refused = LiveRefusal("LIVE_KEY_IP_UNRESTRICTED", "no restriction")  # a timed run, as any other
        free, scopes, states = [], [], []

        @contextmanager
        def mutation(*, maintenance):
            scopes.append(maintenance)
            with state.existing(self.root, exclusive=True):
                yield self.root

        def observe(*_):  # the run trades unless a test step stops it during the read
            return {"state": states.pop(0) if states else "running", "mode": "run"}

        def check(now):  # serve.maintain_existing itself, on this one run
            with patch.object(serve.time, "monotonic", return_value=now):
                serve.maintain_existing(SimpleNamespace(root=self.root, market_root=self.root, execution_only=False))

        def read(*_):  # #4995: STOP can take the account lock while Binance is read
            with state.existing(self.root, exclusive=True, blocking=False):
                free.append(True)
            if refusing:
                raise refused
        with patch.object(control.credentials, "run_path_locked", return_value=self.credentials), \
                patch.object(serve.state, "listed", return_value=[self.run_id]), \
                patch.object(serve.authority, "retained", return_value=SimpleNamespace(mutation=mutation)), \
                patch.object(serve.runs, "observe_locked", side_effect=observe), \
                patch.object(serve.runs, "write_months_locked"):
            self.key_limits.side_effect, refusing = read, True
            for now in (0.0, 10.0, 3600.0):  # the second is within the hour: no read
                check(now)
            self.assertEqual(self.key_limits.call_count, 2)
            self.key_limits.assert_called_with(self.credentials, "live")
            self.assertEqual(set(scopes), {True}, "maintenance's own scope, as every other maintenance step")
            refusing = False
            states[:] = ["running", "stopped"]  # stopped while its key was read: nothing journalled, read again
            check(7200.0)
            check(7200.0)
            check(10800.0)
        self.assertEqual(free, [True] * 5)
        rows = [(row["event"], row.get("code")) for row in state.events(self.directory / "lifecycle.jsonl")
                if row["event"] in runs.KEY_EVENTS]
        self.assertEqual(rows, [("key_check_failed", "LIVE_KEY_IP_UNRESTRICTED"), ("key_check_passed", None)])

    def test_past_the_limit_the_control_tells_the_user_once_and_starts_nothing(self):
        from live import control
        self.launch_record()
        with patch.object(runs, "restarts_due", return_value=False), \
                patch.object(runs, "launch_locked") as launched:
            self.assertIsNone(control.restart_interrupted_locked(self.root, self.run_id, 0))
            self.assertIsNone(control.restart_interrupted_locked(self.root, self.run_id, 0))
        launched.assert_not_called()
        rows = state.events(self.directory / "lifecycle.jsonl")
        self.assertEqual([row["event"] for row in rows].count("restart_limited"), 1)

    def test_another_run_is_refused_in_every_mode_while_the_slot_holder_may_hold_exposure(self):
        self.launch_record()
        other = self.second_run()
        slot = (self.root / "account.jsonl").read_bytes()
        holders = (("alive", {"Running": True, "Status": "running", "ExitCode": 0}),
                   ("armed and exited", {"Running": False, "Status": "exited", "ExitCode": 137}))
        for holder, runner in holders:
            if holder == "armed and exited":
                state.write_new(self.directory / "out" / "armed.json", b"{}")
            resources = self.inspected()
            resources[("container", "runner")]["State"] = runner
            for mode in ("preflight", "run", "reconcile"):
                # The Docker view fails the test on anything but an inspection, so nothing starts.
                with self.subTest(holder=holder, mode=mode), \
                        patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])):
                    self.assertEqual(refused(launch, self.root, "probe-two", self.credentials, mode, scope=self.scope,
                                             error=LiveRefusal).code, "LIVE_ACCOUNT_OWNED")
                    self.assertEqual((self.root / "account.jsonl").read_bytes(), slot)
                    self.assertEqual(runs.host_events(other), [])

    def test_a_live_runner_refuses_every_other_mode_and_replays_its_own(self):
        for alive, others in (("run", ("preflight", "reconcile")), ("preflight", ("run", "reconcile")),
                              ("reconcile", ("run", "preflight"))):
            self.reset_slot(alive)
            view = self.docker_view(self.inspected(mode=alive), [])
            with patch.object(host_runtime, "docker", side_effect=view):
                for mode in others:
                    with self.subTest(alive=alive, mode=mode):
                        self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, mode,
                                                 scope=self.scope, error=LiveRefusal).code, "LIVE_RUNNING")
                self.assertEqual(launch(self.root, self.run_id, self.credentials, alive, scope=self.scope)["write_status"], "replayed")
            self.assertEqual(sum(row["event"] == "launch_requested" for row in runs.host_events(self.directory)), 1)
        self.key_limits.assert_not_called()  # A repeated command must not depend on the network.

    def test_partial_host_journal_never_means_no_active_account(self):
        (self.root / "account.jsonl").write_bytes(b'{"event":"reserved"')
        self.assertEqual(refused(runs.active_run, self.root, error=LiveRefusal).code, "LIVE_JOURNAL_UNAVAILABLE")

    def test_live_cli_does_not_load_active_research_or_publish(self):
        with patch.object(db, "profile", side_effect=AssertionError("active ledger")), \
                patch.object(runs, "status", wraps=runs.status) as status, \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(cli.main(["live", "status", "--root", str(self.root), "--run-id", self.run_id]), 0)
        status.assert_called_once_with(self.root, self.run_id)
        self.assertEqual(json.loads(output.getvalue())["state"], "prepared")

    def live_command(self, *arguments):
        """(exit code, stdout, stderr) of one CLI call, with a parser refusal counted as its exit code."""
        with patch("sys.stdout", new_callable=io.StringIO) as output, patch("sys.stderr", new_callable=io.StringIO) as errors:
            try:
                code = cli.main(["live", *arguments])
            except SystemExit as exc:
                code = exc.code
        return code, output.getvalue(), errors.getvalue()

    def test_start_names_the_source_that_will_place_real_orders(self):
        source = runs.read_manifest(self.root, self.run_id)[1]["source"]["source_sha256"]
        self.assertEqual(refused(runs.require_confirmed_locked, self.root, self.run_id, "0" * 64,
                                 error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")
        runs.require_confirmed_locked(self.root, self.run_id, source)

    def test_status_shows_the_hash_start_asks_for(self):
        source = runs.read_manifest(self.root, self.run_id)[1]["source"]["source_sha256"]
        self.assertEqual(maintain(self.root, self.run_id)["source"]["source_sha256"], source)

    def test_the_live_help_states_the_risk_and_offers_no_launch(self):
        code, output, _ = self.live_command("--help")
        self.assertEqual(code, 0)
        self.assertIn("real money", " ".join(output.split()))
        self.assertIn("investment advice", " ".join(output.split()))
        for action in ("preflight", "start", "reconcile"):
            with self.subTest(action=action):
                self.assertNotEqual(self.live_command(action, "--help")[0], 0)

    def review(self, source=b"original", candidate="found", read_error=None):
        """The review the control shows after preparation and before any launch (live.control)."""
        origin = hashlib.sha256(b"original").hexdigest()
        manifest = {"research_at": "a" * 32, "candidate": {"strategy_id": "original", "revision": 2},
                    "source": {"source_sha256": hashlib.sha256(source).hexdigest(), "entry_class": "Original"},
                    "runtime": IDENTITY, "evidence": EVIDENCE}
        reader = unittest.mock.MagicMock()
        reader.__enter__.return_value.one.return_value = candidate and {
            "source": b"original", "source_sha256": origin, "entry_class": "Original"}
        with patch.object(runs.db, "read_as_of", return_value=reader, side_effect=read_error) as read:
            return runs.review(object(), manifest), read, reader.__enter__.return_value

    def refused(self, **review) -> str:
        return refused(self.review, error=(LiveRefusal, Refusal), **review).code

    def test_preflight_shows_the_candidate(self):
        review, read, _ = self.review()
        self.assertEqual(review["research_at"], "a" * 32)
        self.assertEqual(review["source_sha256"], hashlib.sha256(b"original").hexdigest())
        self.assertEqual(review["candidate"], {"strategy_id": "original", "revision": 2})
        self.assertNotIn("rewritten", review)
        self.assertEqual(read.call_args.args[1], "a" * 32)

    def test_a_prepared_source_that_is_not_the_candidates_is_refused_before_any_launch(self):
        self.assertEqual(self.refused(source=b"adapted"), "LIVE_IDENTITY_CHANGED")

    def test_preflight_and_status_show_the_image_the_run_pinned(self):
        # Only the manifest's digest: a repeat that passes a tag keeps the first digest and resolves nothing.
        pinned = runs.read_manifest(self.root, self.run_id)[1]["runtime"]["image_ref"]
        self.assertEqual(self.review()[0]["image_ref"], IDENTITY["image_ref"])
        code, output, _ = self.live_command("status", "--root", str(self.root), "--run-id", self.run_id)
        self.assertEqual((code, json.loads(output)["image_ref"]), (0, pinned))

    def test_a_commit_without_the_candidate_is_refused(self):
        self.assertEqual(self.refused(candidate=None), "UNKNOWN_CANDIDATE")

    def test_a_research_read_that_fails_is_refused_before_any_launch(self):
        self.assertEqual(self.refused(read_error=LiveRefusal("LIVE_CONFIG", "unreadable")), "LIVE_CONFIG")

    def test_private_directory_and_id_guards(self):
        public = self.root / "public"
        public.mkdir(mode=0o755)
        os.chmod(public, 0o755)
        with self.assertRaises(LiveRefusal):
            state.private_directory(public)
        with self.assertRaises(LiveRefusal):
            state.directory(self.root, "../../other")

    def test_prepare_captures_the_candidates_own_source_and_never_stores_credentials(self):
        origin = {"strategy_id": "original", "revision": 2, "entry_class": "Original",
                  "source": b"class Original: pass\n", "source_sha256": hashlib.sha256(b"class Original: pass\n").hexdigest()}
        with patch.object(runs.db, "read_as_of") as read, \
                patch.object(runs.strategies, "read_candidate", return_value=origin), \
                patch("live.runs.read_universe"), \
                patch.object(runs.image, "resolve", return_value=IDENTITY), \
                patch.object(runs.image, "inspect_runtime", return_value={}), \
                patch.object(runs.image, "require_main_build"):
            manifest = prepare(self.root, "candidate-run", object(), "a" * 32, "original@2", ["BTCUSDT"], b"{}",
                               self.credentials, IDENTITY["image_ref"], scope=self.scope, environment="live", drawdown_brake="0.15",
                               duration_seconds=60, memory="2g", leverage="3", market_root=Path("unused"),
                               credential_ref="a" * 32, request_id="prepare-candidate")
        self.assertEqual(read.call_args.args[1], "a" * 32)
        self.assertEqual((manifest["format"], manifest["research_at"]), (runs.MANIFEST_FORMAT, "a" * 32))
        self.assertEqual((manifest["config"]["leverage"], manifest["market"]), ("3", MARKET))
        self.assertEqual(manifest["candidate"], {"strategy_id": "original", "revision": 2})
        self.assertEqual(manifest["source"], {"source_sha256": origin["source_sha256"], "entry_class": "Original"})
        captured = state.directory(self.root, "candidate-run") / "inputs"
        self.assertEqual((captured / "strategy.py").read_bytes(), b"class Original: pass\n")
        for path in captured.iterdir():
            content = path.read_bytes()
            self.assertNotIn(b"example-key", content)
            self.assertNotIn(b"example-secret", content)

    def test_a_candidate_whose_source_does_not_load_is_no_source_to_prepare(self):
        for source, entry_class in ((b"not python (", "Original"), (b"class Other: pass\n", "Original")):
            found = {"strategy_id": "original", "revision": 2, "entry_class": entry_class, "source": source,
                     "source_sha256": hashlib.sha256(source).hexdigest()}
            with self.subTest(source=source), patch.object(runs.db, "read_as_of"), \
                    patch.object(runs.strategies, "read_candidate", return_value=found), \
                    patch.object(runs.image, "resolve", side_effect=AssertionError("no image before the source")), \
                    self.scope.serialized(self.root) as root:
                caught = refused(prepare_locked, root, "unloadable", object(), "a" * 32, "original@2", ["BTCUSDT"],
                                 b"{}", self.credentials, IDENTITY["image_ref"], environment="live",
                                 drawdown_brake="0.15", duration_seconds=60, memory="2g", leverage="3",
                                 market_root=Path("unused"), credential_ref="a" * 32, request_id="prepare-unloadable",
                                 error=LiveRefusal)
            self.assertEqual(caught.code, "LIVE_SOURCE_MISSING")
            self.assertFalse(state.directory(self.root, "unloadable").exists())
            self.assertEqual(list((self.root / "staging").glob("*")), [])  # a refusal leaves nothing staged


    def prepare_patches(self, stack, origin):
        """Research, image and universe reads are fake; returns the research reader's mock."""
        stack.enter_context(patch.object(runs.strategies, "read_candidate", return_value=origin))
        stack.enter_context(patch("live.runs.read_universe"))
        stack.enter_context(patch.object(runs.image, "resolve", return_value=IDENTITY))
        stack.enter_context(patch.object(runs.image, "inspect_runtime", return_value={}))
        stack.enter_context(patch.object(runs.image, "require_main_build"))
        return stack.enter_context(patch.object(runs.db, "read_as_of"))

    ORIGIN = {"strategy_id": "original", "revision": 2, "entry_class": "Original", "source": b"class Original: pass\n",
              "source_sha256": hashlib.sha256(b"class Original: pass\n").hexdigest()}
    SAME = {"candidate": "original@2", "symbols": ["BTCUSDT"], "universe": b"{}", "runtime": IDENTITY["image_ref"],
            "environment": "live", "drawdown_brake": "0.15", "duration_seconds": 60, "memory": "2g", "leverage": "3",
            "market_root": Path("unused"), "credential_ref": "a" * 32, "request_id": "prepare-conflict"}

    def again(self, research_at="a" * 32, **changes):
        return prepare(self.root, "conflict", object(), research_at, credentials=self.credentials, scope=self.scope,
                       **{**self.SAME, **changes})

    def test_a_prepare_sent_again_returns_its_run_unread_and_any_other_choice_is_refused(self):
        with ExitStack() as stack:
            read = self.prepare_patches(stack, self.ORIGIN)
            manifest = self.again()
            stored = (state.directory(self.root, "conflict") / "inputs" / "manifest.json").read_bytes()
            # Sent again it is the published run, even where the research head has moved since: research_at stays.
            self.assertEqual(self.again("b" * 32), manifest)
            self.assertEqual(manifest["research_at"], "a" * 32)
            for changes in ({"candidate": "original@3"}, {"symbols": ["ETHUSDT"]}, {"drawdown_brake": "0.1"},
                            {"duration_seconds": 61}, {"memory": "3g"}, {"credential_ref": "b" * 32}):
                with self.subTest(changes=changes):
                    self.assertEqual(refused(self.again, **changes, error=LiveRefusal).code, "LIVE_REQUEST_CONFLICT")
            self.assertEqual(refused(self.again, request_id="another-request", error=LiveRefusal).code,
                             "LIVE_RUN_CONFLICT")
        self.assertEqual(read.call_count, 1)  # only the first preparation read the candidate
        self.assertEqual((state.directory(self.root, "conflict") / "inputs" / "manifest.json").read_bytes(), stored)

    def test_a_prepare_cut_short_is_published_only_whole_and_redone_by_the_same_request(self):
        original = state.write_new

        def crash(path, data):
            if path.name == "manifest.json":
                raise SystemExit("crash while staging")
            original(path, data)

        with ExitStack() as stack:
            self.prepare_patches(stack, self.ORIGIN)
            with patch.object(state, "write_new", side_effect=crash), self.assertRaises(SystemExit):
                self.again()
            directory, [staging] = state.directory(self.root, "conflict"), list((self.root / "staging").iterdir())
            self.assertFalse(os.path.lexists(directory))  # nothing a listing, release check or launch reads
            self.assertTrue((staging / "inputs" / "strategy.py").exists())
            manifest = self.again()
        self.assertFalse(os.path.lexists(staging))
        self.assertEqual(runs.read_manifest(self.root, "conflict")[1], manifest)
        self.assertEqual([(row["event"], row["request_id"]) for row in runs.host_events(directory)],
                         [("prepared", "prepare-conflict")])

    def test_a_prepare_publishes_by_rename_after_fsyncing_both_directories(self):
        seen = []
        fsync, rename = state.fsync_parent, os.rename
        with ExitStack() as stack:
            self.prepare_patches(stack, self.ORIGIN)
            stack.enter_context(patch.object(state, "fsync_parent", side_effect=lambda path: (
                seen.append(("fsync", Path(path).parent.name)), fsync(path))[1]))
            stack.enter_context(patch.object(runs.os, "rename", side_effect=lambda a, b: (
                seen.append(("rename", Path(a).parent.name, Path(b).parent.name)), rename(a, b))[1]))
            self.again()
        at = seen.index(("rename", "staging", "runs"))
        self.assertEqual(seen[at + 1:at + 3], [("fsync", "staging"), ("fsync", "runs")])

    def test_full_runner_identity_is_required_for_idempotency_and_logs(self):
        self.launch_record()
        base = self.inspected()
        for changed in ("image-id", "image-ref", "label", "mount", "network", "command", "container-id", "env"):
            resources = copy.deepcopy(base)
            found = resources[("container", "runner")]
            if changed == "image-id":
                found["Image"] = "sha256:" + "f" * 64
            elif changed == "image-ref":
                found["Config"]["Image"] = "other:latest"
            elif changed == "label":
                found["Config"]["Labels"]["trade.live.run"] = "someone-else"
            elif changed == "mount":
                found["Mounts"][2]["Source"] = "/another-account.json"
            elif changed == "network":
                found["NetworkSettings"]["Networks"]["bridge"] = {"NetworkID": "e" * 64}
            elif changed == "command":
                found["Config"]["Cmd"][-1] = "reconcile"
            elif changed == "container-id":
                found["Id"] = "f" * 64
            else:
                found["Config"]["Env"].append("BINANCE_API_KEY=foreign")
            calls = []
            with self.subTest(changed=changed), patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, calls)):
                self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                                         error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")
                with self.assertRaises(LiveRefusal):
                    runs.logs(self.root, self.run_id)
                self.assertFalse(any(call[0] in ("run", "start", "logs") for call in calls))
                self.assertEqual(runs.active_run(self.root), self.run_id)

    def test_valid_retained_runner_reuses_identity_and_logs_by_immutable_id(self):
        self.launch_record()
        calls = []
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(self.inspected(), calls)):
            self.assertEqual(launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)["write_status"], "replayed")
            self.assertEqual(runs.logs(self.root, self.run_id)["lines"], ["retained log"])
        self.assertIn(("logs", "--tail", "200", "c" * 64), calls)

    def test_logs_of_a_run_with_damaged_inputs_are_read_from_its_verified_container_alone(self):
        self.launch_record()

        def lines(resources):
            with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])):
                return runs.logs(self.root, self.run_id)["lines"]

        other = self.inspected()
        other[("container", "runner")]["Mounts"][2]["Source"] = "/another-account.json"
        for kind in ("missing", "changed", "universe"):
            self.damage(kind)
            self.assertEqual(refused(runs.read_manifest, self.root, self.run_id, error=LiveRefusal).code,
                             "LIVE_IDENTITY_CHANGED")
            self.assertEqual(lines(self.inspected()), ["retained log"], kind)
            self.assertEqual(refused(lines, other, error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")
        manifest = self.directory / "inputs" / "manifest.json"
        manifest.write_bytes(b"{")
        self.assertEqual(refused(lines, self.inspected(), error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")
        manifest.unlink()
        self.assertEqual(refused(lines, self.inspected(), error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")

    INCOMPLETE = {"no runtime": {"runtime": None}, "no config": {"config": None}, "a list for config": {"config": []},
                  "no platform": {"runtime": {"image_ref": IDENTITY["image_ref"]}}, "no memory": {"config": {"environment": "live"}},
                  "unreadable memory": {"config": {"environment": "live", "memory": "lots"}},
                  "a list for memory": {"config": {"environment": "live", "memory": []}},
                  "no candidate": {"candidate": None}, "no symbols": {"symbols": None}}

    def without(self, changed):
        """The manifest with `changed`; a None leaves its key out."""
        kept = {key: value for key, value in (self.manifest | changed).items() if value is not None}
        (self.directory / "inputs" / "manifest.json").write_bytes(state.encode(kept))

    def test_a_manifest_without_what_a_command_reads_is_refused_as_a_malformed_one_and_the_run_still_stops(self):
        """#6234: `live logs` and `live status` ended in a KeyError."""
        self.launch_record()
        state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
        ended = self.inspected(running=False)
        ended[("container", "runner")]["State"]["Status"] = "exited"
        reads = {"logs": lambda: runs.logs(self.root, self.run_id), "status": lambda: runs.status(self.root, self.run_id),
                 "maintain": lambda: maintain(self.root, self.run_id)}
        for name, changed in self.INCOMPLETE.items():
            self.without(changed)
            for resources in (self.inspected(), ended):
                with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])):
                    for command, read in reads.items():
                        if name in {"no candidate", "no symbols"} and (command == "logs" or resources is ended):
                            continue  # the log and the proof of its end read neither
                        with self.subTest(manifest=name, command=command):
                            self.assertEqual(refused(read, error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")
                    self.assertEqual(release.idle_locked(self.root), "unavailable")
            self.assertEqual(runs.active_run(self.root), self.run_id, "no slot is released on it")
            self.assertEqual(runs.stop(self.root, self.run_id)["state"], "stop_requested")
            (self.directory / "out" / "STOP").unlink()

    def test_an_incomplete_manifest_of_a_run_over_hides_no_owner_unless_its_digests_are_missing(self):
        digests = ({"universe_sha256": None}, {"source": {"entry_class": "Example"}})
        def check(why):
            for name, changed in self.INCOMPLETE.items():
                self.without(changed)
                with self.subTest(why, manifest=name):
                    self.assertTrue(runs.ownership_manifest(self.root, self.run_id))
            for changed in digests:
                self.without(changed)
                for read in (runs.read_manifest, runs.ownership_manifest):
                    self.assertEqual(refused(read, self.root, self.run_id, error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")
        check("never started")
        self.launch_record()
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="native_and_venue_flat")
        check("released")
        self.assertEqual(runs.status(self.root, self.run_id)["state"], "clean_stopped")

    def test_each_other_command_refuses_a_manifest_without_what_it_reads(self):
        whole = self.manifest
        def start(mode):
            return launch(self.root, self.run_id, self.credentials, mode, scope=self.scope)
        def months():
            return runs.write_months_locked(self.root, self.run_id, self.root / "market", 0)
        def compared():
            with patch.object(compare, "read_pack"), patch.object(compare, "segment", return_value=({"manifest": whole}, {})):
                return compare.compare(self.root, self.run_id, {}, None, self.root / "compared")
        for name, read, changed in (("start", lambda: start("run"), {"evidence": None}),
                                    ("start", lambda: start("run"), {"credential_binding": None}),
                                    ("a first start", lambda: start("run"), {"candidate": {"strategy_id": "example"}}),
                                    ("preflight", lambda: start("preflight"), {"credential_binding": None}),
                                    ("preflight", lambda: start("preflight"), {"runtime": None}),
                                    ("reconcile", lambda: start("reconcile"), {"config": None}),
                                    ("months", months, {"market": None}), ("compare", compared, {})):
            self.without(changed)
            with self.subTest(name, changed=changed):
                self.assertEqual(refused(read, error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")

    def test_an_ended_holder_with_an_incomplete_manifest_gives_its_slot_to_the_next_start(self):
        self.launch_record()
        state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
        self.second_run()
        ended = self.inspected(running=False)
        ended[("container", "runner")]["State"]["Status"] = "exited"
        for changed in ({"candidate": None}, {"symbols": None}, {"config": {"memory": "2g"}}):
            self.without(changed)
            rows = (self.root / "account.jsonl").read_bytes()
            with self.subTest(changed), patch.object(host_runtime, "docker", side_effect=self.docker_view(ended, [])):
                self.assertNotEqual(refused(launch, self.root, "probe-two", self.credentials, "reconcile", scope=self.scope,
                                            error=LiveRefusal).code, "LIVE_ACCOUNT_OWNED")
            self.assertIsNone(runs.active_run(self.root))
            (self.root / "account.jsonl").write_bytes(rows)

    def test_wrong_stopped_runner_mount_cannot_release_account(self):
        self.launch_record()
        state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
        resources = self.inspected(running=False)
        resources[("container", "runner")]["Mounts"][0]["Source"] = "/unrelated-output"
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])):
            caught = refused(maintain, self.root, self.run_id, error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_IDENTITY_CHANGED")
        self.assertEqual(runs.active_run(self.root), self.run_id)

    def test_stopped_egress_identity_verified_before_start(self):
        names = host_runtime.resource_names(self.root, self.run_id)
        base = self.inspected("egress", running=False)
        state.append(self.directory / "lifecycle.jsonl", "egress_created", self.run_id, container_id="c" * 64)
        for changed in ("label", "mount", "bridge", "image", "container-id"):
            resources = copy.deepcopy(base)
            found = resources[("container", names["egress"])]
            if changed == "label":
                found["Config"]["Labels"]["trade.live.role"] = "runner"
            elif changed == "mount":
                found["Mounts"].append({"Type": "bind", "Source": str(self.credentials),
                                         "Destination": "/run/secrets/binance.json", "RW": False})
            elif changed == "bridge":
                found["NetworkSettings"]["Networks"].pop("bridge")
            elif changed == "image":
                found["Image"] = "sha256:" + "f" * 64
            else:
                found["Id"] = "f" * 64
            with self.subTest(changed=changed), patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                    patch.object(host_runtime, "checked", side_effect=AssertionError("unrelated container must not start")):
                self.assertEqual(refused(runs._network, self.root, self.run_id, self.directory, self.manifest,
                                         error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(base, [])), patch.object(host_runtime, "checked") as action:
            runs._network(self.root, self.run_id, self.directory, self.manifest)
        action.assert_called_once_with("start", "c" * 64)

    def test_changed_network_labels_and_missing_retained_resources_are_not_recreated(self):
        names = host_runtime.resource_names(self.root, self.run_id)
        resources = self.inspected("egress", running=False)
        resources[("network", names["network"])]["Labels"]["trade.live.run"] = "foreign-run"
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                patch.object(host_runtime, "checked", side_effect=AssertionError("no replacement")):
            with self.assertRaises(LiveRefusal):
                runs._network(self.root, self.run_id, self.directory, self.manifest)
        for resource in ("network", "egress"):
            resources = self.inspected("egress")
            state.append(self.directory / "lifecycle.jsonl", "network_created", self.run_id, network_id="d" * 64)
            state.append(self.directory / "lifecycle.jsonl", "egress_created", self.run_id, container_id="c" * 64)
            resources.pop(("network", names["network"]) if resource == "network" else ("container", names["egress"]))
            with self.subTest(resource=resource), patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                    patch.object(host_runtime, "checked", side_effect=AssertionError("no replacement")):
                self.assertEqual(refused(runs._network, self.root, self.run_id, self.directory, self.manifest,
                                         error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")

    def test_fresh_egress_is_verified_and_bound_after_creation(self):
        names = host_runtime.resource_names(self.root, self.run_id)
        resources = self.inspected("egress")
        created = resources.pop(("container", names["egress"]))
        actions = []
        def action(*argv):
            actions.append(argv)
            if argv[0] == "run":
                resources[("container", names["egress"])] = copy.deepcopy(created)
                resources[("container", names["egress"])]["NetworkSettings"]["Networks"].pop("bridge")
                return "c" * 64
            self.assertEqual(argv, ("network", "connect", "bridge", names["egress"]))
            resources[("container", names["egress"])]["NetworkSettings"]["Networks"]["bridge"] = {"NetworkID": "e" * 64}
            return ""
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                patch.object(host_runtime, "checked", side_effect=action):
            runs._network(self.root, self.run_id, self.directory, self.manifest)
        self.assertEqual(len(actions), 2)
        self.assertEqual(runs.host_events(self.directory)[-1]["container_id"], "c" * 64)

    def test_an_egress_creation_interrupted_before_the_bridge_is_finished_by_the_next_start(self):
        names = host_runtime.resource_names(self.root, self.run_id)
        resources = self.inspected("egress")
        egress = resources[("container", names["egress"])]
        bridge = egress["NetworkSettings"]["Networks"].pop("bridge")
        for changed in ("label", "mount", "network"):  # anything else of it still refuses, unconnected
            broken = copy.deepcopy(resources)
            found = broken[("container", names["egress"])]
            if changed == "label":
                found["Config"]["Labels"]["trade.live.run"] = "foreign-run"
            elif changed == "mount":
                found["Mounts"][0]["Source"] = "/unrelated"
            else:
                found["NetworkSettings"]["Networks"]["another"] = {"NetworkID": "f" * 64}
            with self.subTest(changed=changed), \
                    patch.object(host_runtime, "docker", side_effect=self.docker_view(broken, [])), \
                    patch.object(host_runtime, "checked", side_effect=AssertionError("not connected")):
                self.assertEqual(refused(runs._network, self.root, self.run_id, self.directory, self.manifest,
                                         error=LiveRefusal).code, "LIVE_IDENTITY_CHANGED")
        for running in (True, False):
            found = copy.deepcopy(resources)
            egress = found[("container", names["egress"])]
            egress["State"]["Running"] = running
            actions = []

            def action(*argv, egress=egress, actions=actions):
                actions.append(argv)
                if argv[0] == "start":
                    egress["State"]["Running"] = True
                else:  # Docker leaves a stopped container's new network without its identity
                    egress["NetworkSettings"]["Networks"]["bridge"] = (
                        bridge if egress["State"]["Running"] else {"NetworkID": ""})
                return ""

            with self.subTest(running=running), \
                    patch.object(host_runtime, "docker", side_effect=self.docker_view(found, [])), \
                    patch.object(host_runtime, "checked", side_effect=action):
                runs._network(self.root, self.run_id, self.directory, self.manifest)
                self.assertEqual(actions, [*([] if running else [("start", "c" * 64)]),
                                           ("network", "connect", "bridge", "c" * 64)])

    def test_an_unbridged_egress_not_yet_recorded_is_this_runs_own_for_the_account_inventory(self):
        # #4992: what host.retained_egress finishes at the next start must not wedge the account before it.
        from live import inventory
        names = host_runtime.resource_names(self.root, self.run_id)
        resources = self.inspected("egress")
        found = resources[("container", names["egress"])]
        found["NetworkSettings"]["Networks"].pop("bridge")
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])):
            inventory._verified(self.root, self.run_id, "egress", found)
            state.append(self.directory / "lifecycle.jsonl", "egress_created", self.run_id, container_id="c" * 64)
            with self.assertRaises(LiveRefusal):  # a recorded egress off the bridge is not its declared identity
                inventory._verified(self.root, self.run_id, "egress", found)

    def test_a_network_after_a_removal_is_read_without_the_removed_ones_identity(self):
        # #4993: identities read only what the last removal left, as _network does: a network a launch cut short
        # created after it is never checked against the removed one.
        names = host_runtime.resource_names(self.root, self.run_id)
        state.append(self.directory / "lifecycle.jsonl", "network_created", self.run_id, network_id="f" * 64)
        state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="interrupted")
        state.append(self.directory / "lifecycle.jsonl", "stop_requested", self.run_id)
        resources = self.inspected("egress", running=True)
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                patch.object(host_runtime, "checked", side_effect=AssertionError("nothing is created")):
            runs._network(self.root, self.run_id, self.directory, self.manifest)
            self.assertIsNotNone(host_runtime.container_identity(
                self.root, self.run_id, self.directory, self.manifest, names["egress"], "egress"))

    def test_a_started_run_takes_no_preflight(self):
        # #4994: a preflight would become the latest launch of a run that may hold the slot and exposure.
        self.launch_record("run")
        state.write_new(self.directory / "out" / "armed.json", b"{}")
        resources = self.inspected(running=False)
        resources[("container", "runner")]["State"]["ExitCode"] = 137  # interrupted: killed, armed, no ending
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                patch.object(host_runtime, "checked", side_effect=AssertionError("nothing is started")):
            self.assertEqual(runs.observe_locked(self.root, self.run_id)["state"], "interrupted")
            self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, "preflight", scope=self.scope,
                                     error=LiveRefusal).code, "LIVE_RUN_MISSING")
        self.assertEqual(runs.latest_launch(self.directory)["mode"], "run")

    def test_fresh_runner_is_verified_and_its_actual_id_is_retained(self):
        names = host_runtime.resource_names(self.root, self.run_id)
        resources = self.inspected(mode="preflight")
        name = names["network"] + "-preflight-1"
        actual = resources.pop(("container", "runner"))
        actual["Name"] = "/" + name
        resources[("container", name)] = actual
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(resources, [])), \
                patch.object(runs, "_network", return_value=names), patch.object(host_runtime, "checked", return_value="c" * 64):
            launched = launch(self.root, self.run_id, self.credentials, "preflight", scope=self.scope)
            self.assertEqual(launched["state"], "starting")
        request, started = runs.host_events(self.directory)[-2:]
        self.assertEqual(request["credentials_path"], str(self.credentials))
        self.assertEqual(started["container_id"], "c" * 64)

    def test_unknown_inspect_failure_cannot_be_treated_as_missing(self):
        result = subprocess.CompletedProcess([], 1, "", "Cannot connect to the Docker daemon")
        with patch.object(host_runtime, "docker", return_value=result):
            caught = refused(host_runtime.inspect, "container", "runner", error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_DOCKER_UNAVAILABLE")


class FakeHost:
    """The Docker commands recycling uses, with a stock of what `run` and `network create` would make."""

    def __init__(self, containers, networks, stock=None):
        self.containers, self.networks, self.stock = containers, networks, stock or {}
        self.calls, self.fail = [], set()

    def result(self, code=0, out="", err=""):
        return subprocess.CompletedProcess([], code, out, err)

    def __call__(self, *argv, **kwargs):
        self.calls.append(argv)
        if argv[0] in self.fail:
            self.fail.discard(argv[0])
            return self.result(1, err="refused")
        if argv[:1] == ("ps",):
            wanted = argv[argv.index("--filter") + 1].removeprefix("label=trade.live.run").removeprefix("=")
            rows = [c for c in self.containers.values()
                    if not wanted or c["Config"]["Labels"]["trade.live.run"] == wanted]
            field = (lambda c: c["Id"]) if wanted or "-aq" in argv else (lambda c: c["Config"]["Labels"]["trade.live.run"])
            return self.result(out="\n".join(field(c) for c in rows))
        if argv[:2] == ("network", "ls"):
            return self.result(out="\n".join(n["Labels"]["trade.live.run"] for n in self.networks.values()
                                             if "trade.live.run" in n["Labels"]))
        if argv[:2] == ("network", "rm"):
            del self.networks[argv[2]]
            return self.result()
        if argv[:2] == ("network", "create"):
            self.networks[argv[-1]] = self.stock[argv[-1]]
            return self.result()
        if argv[:2] == ("network", "connect"):
            return self.result()
        if argv[0] == "run":
            name = argv[argv.index("--name") + 1]
            self.containers[name] = self.stock[name]
            return self.result(out=self.stock[name]["Id"])
        if argv[0] == "logs":
            return self.result(out=f"log of {argv[1]}\n")
        if argv[0] == "stop":
            return self.result()
        if argv[0] == "rm":
            self.containers = {k: c for k, c in self.containers.items() if c["Id"] != argv[1]}
            return self.result()
        if argv[1:2] == ("inspect",):
            if argv[0] == "image":
                return self.result(out=json.dumps([self.stock["image"]]))
            pool = self.networks if argv[0] == "network" else self.containers
            found = pool.get(argv[2]) or next((c for c in pool.values() if c["Id"] == argv[2]), None)
            if found is None:
                return self.result(1, err=f"Error: No such object: {argv[2]}")
            return self.result(out=json.dumps([found]))
        raise AssertionError(f"unexpected Docker operation {argv}")


class LiveRecycleTests(LiveFixture):
    def host_for(self, mode="run", exit_code=0, clean=True, armed=True):
        names = host_runtime.resource_names(self.root, self.run_id)
        self.runner = names["network"] + f"-{mode}-1"
        resources = self.inspected(mode=mode, running=False)
        runner = resources[("container", "runner")]
        runner["Name"] = "/" + self.runner
        runner["State"] = {"Running": False, "Status": "exited", "ExitCode": exit_code}
        egress = self.inspected("egress")
        proxy = egress[("container", names["egress"])]
        proxy["Id"] = "f" * 64
        proxy["State"] = {"Running": True, "Status": "running", "ExitCode": 0}
        network = resources[("network", names["network"])]
        host = FakeHost({self.runner: runner, names["egress"]: proxy}, {names["network"]: network, "bridge": egress[("network", "bridge")]},
                        {"image": resources[("image", IDENTITY["image_ref"])], names["network"]: network, names["egress"]: copy.deepcopy(proxy)})
        if mode != "preflight":
            state.append(self.root / "account.jsonl", "reserved", self.run_id)
        state.append(self.directory / "lifecycle.jsonl", "network_created", self.run_id, network_id=network["Id"])
        state.append(self.directory / "lifecycle.jsonl", "egress_created", self.run_id, container_id=proxy["Id"])
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode=mode,
                     container=self.runner, credentials_path=str(self.credentials))
        state.append(self.directory / "lifecycle.jsonl", "container_started", self.run_id, mode=mode,
                     container=self.runner, container_id=runner["Id"])
        if armed:
            state.write_new(self.directory / "out" / "armed.json", b"{}")
        if clean:
            state.append(self.directory / "out" / "events.jsonl", "clean_stop", self.run_id)
        return host

    def status(self, host):
        with patch.object(host_runtime, "docker", side_effect=host):
            return maintain(self.root, self.run_id)

    def removals(self, host):
        return [call for call in host.calls if call[0] in ("rm", "stop") or call[:2] == ("network", "rm")]

    def test_an_ended_run_gives_up_its_resources_and_keeps_its_logs(self):
        host = self.host_for()
        found = self.status(host)
        self.assertEqual((found["state"], found["exit_code"], found["account_owned"]), ("clean_stopped", 0, False))
        self.assertEqual(set(host.containers), set())
        self.assertEqual(set(host.networks), {"bridge"})
        self.assertIn(("stop", "--time", "5", "f" * 64), host.calls)
        calls = list(host.calls)
        again = self.status(host)
        self.assertEqual((again["state"], again["exit_code"], again["container"]), ("clean_stopped", 0, self.runner))
        self.assertFalse([call for call in host.calls[len(calls):] if call[0] == "logs"])
        with patch.object(host_runtime, "docker", side_effect=AssertionError("logs must not read Docker")):
            self.assertEqual(runs.logs(self.root, self.run_id)["lines"], [f"log of {'c' * 64}"])
            (self.directory / "inputs" / "strategy.py").unlink()
            self.assertEqual(runs.logs(self.root, self.run_id)["lines"], [f"log of {'c' * 64}"])  # #6226

    def release_check(self, host):
        """What a release asks (deploy.live_host.LiveHost.barrier), which writes nothing."""
        def files():
            return {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        before, calls = files(), len(host.calls)
        with patch.object(host_runtime, "docker", side_effect=host), \
                patch.object(inventory, "require_clear", REQUIRE_CLEAR):
            found = live_commands.live_release_inspect(SimpleNamespace(configuration=self.authority.file))
        self.assertEqual((files(), {call[0] for call in host.calls[calls:]} - {"ps", "container", "image", "network"}),
                         (before, set()))
        return found["state"]

    def test_a_release_waits_for_a_run_with_damaged_inputs_until_it_is_proven_over_and_keeps_its_record(self):
        """#6223: on the slot release's own proof."""
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id, credential_ref="a" * 32)
        host = self.host_for(clean=False)
        self.damage("missing")
        ended = host.containers[self.runner]["State"]
        journal = self.directory / "out" / "events.jsonl"

        def waits(**fields):
            ended.update({"Running": False, "Status": "exited", "ExitCode": 0, **fields})
            self.assertEqual(self.release_check(host), "unavailable")
            self.assertTrue(self.status(host)["account_owned"])
            self.assertEqual(self.release_check(host), "unavailable")

        waits(Running=True, Status="running")
        waits()  # not flat
        state.append(journal, "clean_stop", self.run_id)
        waits(ExitCode=1)
        waits(ExitCode=137)
        ended["ExitCode"] = 0
        self.assertEqual(self.release_check(host), "unavailable")  # its slot is not released yet
        with patch.object(runs, "_recycle"):
            self.assertEqual(self.status(host)["state"], "clean_stopped")
        for kind in ("missing", "changed", "universe"):
            self.damage(kind)
            self.assertEqual(self.release_check(host), "idle", kind)  # its containers still there
        for part in ("inputs/manifest.json", "lifecycle.jsonl", "out/events.jsonl"):
            whole = (self.directory / part).read_bytes()
            (self.directory / part).write_bytes(b"{\n" + whole)
            self.assertEqual(self.release_check(host), "unavailable", part)
            (self.directory / part).write_bytes(whole)
        ended.update(Running=True, Status="running")
        self.assertEqual(self.release_check(host), "busy")  # a runner that is up, whatever was recorded
        ended.update(Running=False, Status="exited")
        kept = {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()}
        self.status(host)  # the maintenance of the control before or after the release
        self.assertEqual(host.containers, {})
        self.assertEqual(self.release_check(host), "idle")
        self.assertEqual(runs._log_file(self.directory, self.runner).read_text(), f"log of {'c' * 64}\n")
        for path, data in kept.items():
            self.assertTrue(path.read_bytes().startswith(data), path)

    def test_a_release_goes_on_beside_a_damaged_run_that_never_armed(self):
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id, credential_ref="a" * 32)
        self.damage("missing")
        self.assertEqual(self.release_check(FakeHost({}, {})), "idle")  # only prepared
        host = self.host_for(exit_code=1, clean=False, armed=False)
        self.assertEqual(self.release_check(host), "unavailable")
        self.assertEqual(self.status(host)["state"], "not_armed")
        self.assertEqual(self.release_check(host), "idle")

    def test_an_unresolved_run_keeps_everything(self):
        host = self.host_for(exit_code=137, clean=False)
        found = self.status(host)
        self.assertEqual((found["state"], found["account_owned"]), ("interrupted", True))  # killed: it starts again
        self.assertEqual(self.removals(host), [])
        state.append(self.directory / "out" / "events.jsonl", "unresolved", self.run_id)
        found = self.status(host)
        self.assertEqual((found["state"], found["account_owned"]), ("unresolved", True))
        self.assertEqual(self.removals(host), [])
        self.assertIsNone(runs.recycled(self.directory))

    def test_a_runner_still_alive_behind_a_later_launch_keeps_everything(self):
        host = self.host_for()
        alive = copy.deepcopy(host.containers[self.runner])
        alive.update(Id="a" * 64, Name=f"/{self.runner}-older")
        alive["State"] = {"Running": True, "Status": "running", "ExitCode": 0}
        host.containers["older"] = alive
        self.assertEqual(self.status(host)["state"], "clean_stopped")
        self.assertEqual(self.removals(host), [])
        self.assertIsNone(runs.recycled(self.directory))

    def test_a_log_that_cannot_be_saved_keeps_everything(self):
        host = self.host_for()
        host.fail.add("logs")
        self.assertEqual(self.status(host)["state"], "clean_stopped")
        self.assertEqual(self.removals(host), [])
        self.assertIsNone(runs.recycled(self.directory))
        self.status(host)  # The next look finishes it.
        self.assertEqual(set(host.containers), set())

    def test_a_log_write_cut_short_is_never_taken_for_the_whole_log(self):
        host = self.host_for()
        real = state.write_new

        def partial(path, data):
            real(path, data[:3])
            raise OSError("disk full")

        with patch.object(state, "write_new", side_effect=partial):
            self.assertEqual(self.status(host)["state"], "clean_stopped")
        self.assertEqual(self.removals(host), [])
        self.assertFalse(runs._log_file(self.directory, self.runner).exists())
        self.status(host)
        self.assertEqual(set(host.containers), set())
        self.assertEqual(runs._log_file(self.directory, self.runner).read_text(), f"log of {'c' * 64}\n")

    def test_a_slot_taken_after_a_preflight_removal_is_still_released(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        self.status(host)
        state.append(self.root / "account.jsonl", "reserved", self.run_id)  # `start` failed before launching.
        self.assertFalse(self.status(host)["account_owned"])
        self.assertIsNone(runs.active_run(self.root))
        self.assertEqual(self.status(host)["state"], "preflight_complete")

    def test_resources_from_a_start_that_never_launched_do_not_block_the_next_one(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        self.status(host)
        names = host_runtime.resource_names(self.root, self.run_id)
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._network(self.root, self.run_id, self.directory, self.manifest)
        self.assertIn(names["egress"], host.containers)
        self.status(host)
        self.assertEqual(set(host.containers), set())
        self.assertEqual(state.since_removal(self.directory), [])
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._network(self.root, self.run_id, self.directory, self.manifest)
        self.assertIn(names["egress"], host.containers)

    def test_a_start_finishes_a_removal_cut_short_before_it_takes_the_slot(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        host.fail.add("rm")
        self.status(host)
        self.assertTrue(host.containers)
        host.fail.add("rm")
        with patch.object(host_runtime, "docker", side_effect=host):
            caught = refused(launch, self.root, self.run_id, self.credentials, "run", scope=self.scope,
                             error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_DOCKER_UNAVAILABLE")
        self.assertIsNone(runs.active_run(self.root))

        class Reached(Exception):
            pass

        def reached(*args):
            self.assertEqual(set(host.containers), set())
            raise Reached

        with patch.object(host_runtime, "docker", side_effect=host), patch.object(runs, "_network", side_effect=reached), \
                self.assertRaises(Reached):
            launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)

    def test_a_start_keeps_what_a_failed_start_created_after_the_removal(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        self.status(host)
        names = host_runtime.resource_names(self.root, self.run_id)
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._network(self.root, self.run_id, self.directory, self.manifest)
        kept = set(host.containers)
        self.assertIn(names["egress"], kept)

        class Reached(Exception):
            pass

        def reached(*args):
            self.assertEqual(set(host.containers), kept)
            raise Reached

        with patch.object(host_runtime, "docker", side_effect=host), patch.object(runs, "_network", side_effect=reached), \
                self.assertRaises(Reached):
            launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)

    def test_a_removed_run_is_read_again_without_docker_or_its_journal_until_a_later_row(self):
        host = self.host_for()
        self.assertEqual(self.status(host)["state"], "clean_stopped")
        calls = len(host.calls)
        with patch.object(runs.state, "events", wraps=state.events) as events:
            found = [self.status(host), runs.observe(self.root, self.run_id)]
        self.assertEqual([item["state"] for item in found], ["clean_stopped", "clean_stopped"])
        self.assertEqual(len(host.calls), calls, "no Docker call once the removal is done")
        self.assertFalse([call for call in events.call_args_list if call.args[0].name == "events.jsonl"])
        with patch.object(runs.time, "monotonic", return_value=runs.time.monotonic() + runs.REMOVED_SECONDS):
            self.status(host)
        self.assertGreater(len(host.calls), calls, "what another process made is still found later")
        calls = len(host.calls)
        self.status(host)
        self.assertEqual(len(host.calls), calls)
        state.append(self.directory / "lifecycle.jsonl", "network_created", self.run_id, network_id="later")
        self.status(host)
        self.assertGreater(len(host.calls), calls, "a later row brings Docker back")

    def test_a_failed_removal_changes_no_result_and_is_finished_later(self):
        host = self.host_for()
        host.fail.add("rm")
        self.assertEqual(self.status(host)["state"], "clean_stopped")
        self.assertTrue(host.containers)
        self.assertEqual(runs.recycled(self.directory)["state"], "clean_stopped")
        self.assertEqual(self.status(host)["state"], "clean_stopped")
        self.assertEqual(set(host.containers), set())

    def test_an_ended_run_cannot_take_the_slot_again(self):
        host = self.host_for()
        self.status(host)
        with patch.object(host_runtime, "docker", side_effect=host):
            for mode, code in (("reconcile", "LIVE_RUN_MISSING"), ("preflight", "LIVE_RUN_MISSING"),
                               ("run", "LIVE_RESTART_REQUIRES_RECONCILIATION")):
                self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, mode, scope=self.scope,
                                         error=LiveRefusal).code, code)
        self.assertIsNone(runs.active_run(self.root))
        self.assertEqual(set(host.networks), {"bridge"})

    def assert_ended_before_removal(self, host, ended):
        with patch.object(host_runtime, "docker", side_effect=host), \
                patch.object(host_runtime, "runner_command", side_effect=AssertionError("launched")):
            for mode in ("preflight", "reconcile"):
                self.assertEqual(refused(launch, self.root, self.run_id, self.credentials, mode, scope=self.scope,
                                         error=LiveRefusal).code, "LIVE_RUN_MISSING")
        self.assertEqual(self.status(host)["state"], ended)

    def test_an_ended_run_is_refused_before_its_removal(self):
        self.assert_ended_before_removal(self.host_for(), "clean_stopped")

    def test_a_released_run_is_refused_before_its_removal(self):
        host = self.host_for()
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="native_and_venue_flat")
        self.assert_ended_before_removal(host, "clean_stopped")

    def test_an_unarmed_run_is_refused_before_its_release(self):
        self.assert_ended_before_removal(self.host_for(armed=False, clean=False), "not_armed")

    def test_a_run_that_only_preflighted_gets_new_resources_when_it_starts(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        self.assertEqual(self.status(host)["state"], "preflight_complete")
        self.assertEqual(self.status(host)["state"], "preflight_complete")
        self.assertEqual(set(host.containers), set())
        names = host_runtime.resource_names(self.root, self.run_id)
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._network(self.root, self.run_id, self.directory, self.manifest)
        self.assertEqual(set(host.containers), {names["egress"]})
        self.assertIn(names["network"], host.networks)
        created = [row["event"] for row in state.since_removal(self.directory)]
        self.assertEqual(created, ["network_created", "egress_created"])

    def test_a_preflight_on_a_run_that_holds_the_slot_keeps_everything(self):
        host = self.host_for(mode="preflight", clean=False)
        state.append(self.root / "account.jsonl", "reserved", self.run_id)
        self.assertEqual(self.status(host)["account_owned"], True)
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._recycle_others(self.root, "probe-two")
        self.assertEqual(self.removals(host), [])

    def test_a_new_launch_ends_the_removal_record(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        self.status(host)
        self.assertEqual(runs.recycled(self.directory)["state"], "preflight_complete")
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="run", container="next")
        self.assertIsNone(runs.recycled(self.directory))

    def test_a_released_run_whose_network_is_already_gone_still_answers(self):
        host = self.host_for()
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="native_and_venue_flat")
        host.networks = {"bridge": host.networks["bridge"]}
        del host.containers[host_runtime.resource_names(self.root, self.run_id)["egress"]]
        self.assertEqual(self.status(host)["state"], "clean_stopped")
        self.assertEqual(set(host.containers), set())
        self.assertEqual(runs.recycled(self.directory)["exit_code"], 0)

    def test_starting_another_run_recycles_an_ended_one_and_leaves_an_unresolved_one(self):
        host = self.host_for()
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="native_and_venue_flat")
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._recycle_others(self.root, "probe-two")
        self.assertEqual(set(host.containers), set())

    def test_starting_another_run_leaves_a_run_that_holds_the_slot(self):
        host = self.host_for(exit_code=137, clean=False)
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._recycle_others(self.root, "probe-two")
        self.assertEqual(self.removals(host), [])

    def test_starting_another_run_leaves_a_run_still_in_preflight(self):
        host = self.host_for(mode="preflight", clean=False, armed=False)
        host.containers[self.runner]["State"] = {"Running": True, "Status": "running", "ExitCode": 0}
        with patch.object(host_runtime, "docker", side_effect=host):
            runs._recycle_others(self.root, "probe-two")
        self.assertEqual(self.removals(host), [])

    def test_a_host_that_cannot_answer_does_not_stop_a_start(self):
        result = subprocess.CompletedProcess([], 1, "", "Cannot connect to the Docker daemon")
        with patch.object(host_runtime, "docker", return_value=result):
            runs._recycle_others(self.root, self.run_id)


class LiveMonthFileTests(LiveFixture):
    """The control writes each month after the run's market day for the runner (engine.membership), as Paper's."""

    def setUp(self):
        super().setUp()
        manifest = {**self.manifest, "market": MARKET}
        (self.directory / "inputs" / "manifest.json").write_bytes(state.encode(manifest))
        patcher = patch("market.universe.month_files", return_value={"2026-12": b'{"members":["BTCUSDT"]}'})
        self.month_files = patcher.start()
        self.addCleanup(patcher.stop)

    def at(self, day):
        return int(datetime.fromisoformat(day + "T00:00:00+00:00").timestamp()) * 10**9

    def test_a_month_is_written_once_it_has_begun_whole_and_the_market_is_read_once_a_month(self):
        folder = self.directory / "inputs" / "membership"
        self.assertEqual(runs.write_months_locked(self.root, self.run_id, self.root / "market", self.at("2026-11-30")), [])
        self.month_files.assert_not_called()  # the market day's month: the universe file holds it
        self.assertFalse(folder.exists())
        state.private_directory(folder)
        (folder / ".2026-12.json.partial").write_bytes(b"left by a write that died")
        self.assertEqual(runs.write_months_locked(self.root, self.run_id, self.root / "market", self.at("2026-12-01")),
                         ["2026-12"])
        self.month_files.assert_called_once_with({"holds": "market", "root": str(self.root / "market")}, ["BTCUSDT"],
                                                 "2026-11")
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["2026-12.json"])
        self.assertEqual((folder / "2026-12.json").read_bytes(), b'{"members":["BTCUSDT"]}')
        self.assertEqual((folder / "2026-12.json").stat().st_mode & 0o777, 0o600)
        # Written: not read again, nor rewritten, until the next month begins.
        self.assertEqual(runs.write_months_locked(self.root, self.run_id, self.root / "market", self.at("2026-12-31")), [])
        self.assertEqual(self.month_files.call_count, 1)
        self.month_files.return_value = {"2027-01": b'{"members":[]}'}
        self.assertEqual(runs.write_months_locked(self.root, self.run_id, self.root / "market", self.at("2027-01-01")),
                         ["2027-01"])
        self.assertEqual(self.month_files.call_args.args[2], "2026-12")
        self.assertEqual((folder / "2026-12.json").read_bytes(), b'{"members":["BTCUSDT"]}')

    def test_a_month_is_written_durably(self):
        state.private_directory(self.directory / "inputs" / "membership")
        assert_durable_replace(self, self.directory / "inputs" / "membership" / "2026-12.json",
                               lambda: runs.write_months_locked(self.root, self.run_id, self.root / "market",
                                                                self.at("2026-12-01")))

    def test_a_month_the_market_does_not_hold_yet_is_read_again_on_the_next_pass(self):
        self.month_files.return_value = {}
        for _ in range(2):
            self.assertEqual(runs.write_months_locked(self.root, self.run_id, self.root / "market",
                                                      self.at("2026-12-02")), [])
        self.assertEqual(self.month_files.call_count, 2)


class RunnerSinceLabel(unittest.TestCase):
    """Paper's admission sizes the Live daily comparison by a runner's trade.live.since and created labels (#5028)."""

    def test_a_runner_carries_the_earliest_warm_up_a_comparison_may_still_replay(self):
        directory = Path(tempfile.mkdtemp())
        (directory / "out").mkdir()
        labels: list[dict] = []
        manifest = {"runtime": {}, "config": {"memory": "2g"}}

        def command(*args, **kwargs):
            labels.append(kwargs["labels"])
            return []
        with patch.object(host_runtime.container, "live_command", side_effect=command):
            host_runtime.runner_command(manifest, directory, "run-a", Path("/c"), "run", "r", {"network": "n"})
            (directory / "out" / "events.jsonl").write_text(
                '{"event": "connecting", "observed_ns": 1}\n{"event": "warmup", "at_ns": 7}\n')
            for _ in range(2):
                host_runtime.runner_command(manifest, directory, "run-a", Path("/c"), "run", "r", {"network": "n"})
        first = labels[0]
        self.assertIsNotNone(first.get("trade.live.created"))
        self.assertEqual(first.get("trade.live.since"), first.get("trade.live.created"), "before its journal: its creation")
        self.assertEqual([item.get("trade.live.since") for item in labels[1:]], ["7", "7"])
        self.assertTrue(all(int(item["trade.live.created"]) > 7 for item in labels))
