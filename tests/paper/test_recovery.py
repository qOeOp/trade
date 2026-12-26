"""Same-run recovery refuses changed originals and never creates a replacement account."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from engine import paper_checkpoint as checkpoint
from ledger import db, paper as records
from paper import memory, preparation, recovery, runs
from shared.errors import Refusal
from tests.ledger.dolt import BINARY, SKIP, Service
from tests.helpers import refused


class ResumePolicyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for child in ("inputs", "out"):
            (self.root / child).mkdir()
        source = b"# original strategy\n"
        self.row = {"paper_id": 8, "op_id": "start:8", "source_sha256": hashlib.sha256(source).hexdigest(),
                    "image_ref": "ghcr.io/example/runtime@sha256:" + "b" * 64,
                    "symbols": ["BTCUSDT"], "market_day": "c" * 32, "config": {"execution": "paper-bars"}}
        (self.root / "inputs/strategy.py").write_bytes(source)
        (self.root / "inputs/universe.json").write_bytes(b'{"membership":{}}')
        self.terms = {"BTCUSDT": {"price_increment": "0.10", "size_increment": "0.001"}}
        (self.root / "inputs/terms.json").write_text(json.dumps(self.terms, sort_keys=True))
        (self.root / "out/events.jsonl").write_bytes(b'{}\n')
        (self.root / "out/account.spool").write_bytes(b"")
        rdb = self.root / "cache.rdb"
        rdb.write_bytes(b"isolated policy fixture; native decoding is verified by the runtime")
        checkpoint.dirty(self.root / "out")
        checkpoint.publish(self.root / "out", recovery.identity(self.row, b'{"membership":{}}'), rdb)
        self.profile = SimpleNamespace(service_root=self.root, database="test")
        self.conn = mock.Mock()
        self.kept = [(1,)]
        self.conn.rows.side_effect = lambda sql, args=(): [(1,)] if sql.startswith("SELECT GET_LOCK") else \
            self.kept if sql.startswith("SELECT IS_USED_LOCK") else []
        @contextmanager
        def connection(*args, **kwargs):
            yield self.conn  # one that grants the lifecycle lock: resume is called as the CLI calls it
        patches = [mock.patch.object(db, "connect", connection),
                   mock.patch.object(records, "read_paper_run", return_value=self.row),
                   mock.patch.object(records, "seal_of", return_value=None),
                   mock.patch.object(records, "paper_runs", return_value=[{**self.row, "seal": None}]),
                   mock.patch.object(runs, "run_dir", return_value=self.root),
                   mock.patch.object(runs, "_running", return_value=False),
                   mock.patch.object(runs, "containers", return_value=[]),
                   mock.patch.object(runs, "limits", return_value=768),
                   mock.patch.object(runs, "_meminfo", return_value=None),
                   mock.patch.object(preparation, "terms_of", side_effect=lambda market, commit, symbols: self.terms),
                   mock.patch.object(runs, "_docker", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(
                       {"Image": self.row["image_ref"]}).encode())), mock.patch.object(runs, "_checked")]
        self.started = []
        for patch in patches:
            self.started.append(patch.start())
            self.addCleanup(patch.stop)
        self.docker = self.started[-1]

    def resume(self):
        return runs.resume(self.profile, {"name": "market"}, 8)

    def refused(self):
        caught = refused(self.resume)
        self.assertEqual(caught.code, "PAPER_RECOVERY_UNAVAILABLE")
        self.assertFalse(caught.message.startswith(caught.code), caught.message)  # the code is said once (#4169)
        self.docker.assert_not_called()

    def test_a_lock_the_ledger_service_released_refuses_before_any_attempt(self):
        """A ledger service restart releases the lifecycle lock with its session: resume starts nothing (#5183)."""
        self.kept = [(0,)]
        caught = refused(self.resume)
        self.assertEqual((caught.code, caught.write_status), ("PAPER_LIFECYCLE_BUSY", "not_written"))
        self.assertEqual(runs.launches(self.root / "out/launches.jsonl"), [])
        self.docker.assert_not_called()

    def test_valid_resume_starts_original_container_and_keeps_same_id(self):
        found = self.resume()
        self.assertEqual(found, {"paper_id": 8, "state": "resuming", "write_status": "written"})
        self.assertEqual([call.args for call in self.docker.call_args_list],
                         [("start", runs.names(self.profile, 8)["egress"]),
                          ("start", runs.names(self.profile, 8)["runner"])])
        self.assertEqual([item["action"] for item in runs.launches(self.root / "out/launches.jsonl")], ["resume"])
        self.assertEqual([call.args[0].split("(")[0] for call in self.conn.rows.call_args_list],
                         ["SELECT GET_LOCK", "SELECT IS_USED_LOCK", "SELECT RELEASE_LOCK"])

    def test_a_checkpoint_bound_to_another_declaration_refuses(self):
        """bind and resume read one identity of the declaration: a checkpoint another run bound is not this run's."""
        rdb = self.root / "cache.rdb"
        rdb.write_bytes(b"isolated policy fixture; native decoding is verified by the runtime")
        checkpoint.publish(self.root / "out", recovery.identity({**self.row, "op_id": "start:9"},
                                                                b'{"membership":{}}'), rdb)
        self.refused()
        recovery.bind(self.row, self.root)
        bound = json.loads((self.root / "inputs/recovery.json").read_bytes())["identity"]
        checkpoint.publish(self.root / "out", bound, rdb)
        self.assertEqual(self.resume()["state"], "resuming")

    def test_already_running_is_idempotent(self):
        self.started[5].return_value = True
        self.assertEqual(self.resume()["write_status"], "replayed")
        self.docker.assert_not_called()
        self.assertFalse((self.root / "out/launches.jsonl").exists())

    def test_sealed_and_user_stopped_runs_refuse(self):
        self.started[2].return_value = {"status": "complete"}
        self.refused()
        self.started[2].return_value = None
        (self.root / "out/STOP").touch()
        self.refused()

    def test_a_runner_killed_at_its_memory_limit_refuses(self):
        """A restart would run into the limit that killed it (#4215): the run is sealed OUT_OF_MEMORY instead."""
        with mock.patch.object(runs, "_state", return_value={"OOMKilled": True, "ExitCode": 137}):
            self.refused()
        # #5107: Docker may leave the flag false; the runner's parent then said it in the exit status.
        with mock.patch.object(runs, "_state", return_value={"OOMKilled": False, "ExitCode": 4}):
            self.refused()

    def test_changed_source_or_pinned_container_refuses(self):
        original = (self.root / "inputs/strategy.py").read_bytes()
        (self.root / "inputs/strategy.py").write_bytes(original + b"# changed\n")
        self.refused()
        (self.root / "inputs/strategy.py").write_bytes(original)
        self.started[-2].return_value = SimpleNamespace(returncode=0, stdout=b'{"Image":"another-image"}')
        self.refused()

    def test_a_missing_egress_container_refuses(self):
        """The runner cannot start without its egress proxy: a removed one is no recovery, not Docker being down."""
        egress, found = runs.names(self.profile, 8)["egress"], self.started[-2].return_value
        self.started[-2].side_effect = lambda *argv, **kwargs: (
            SimpleNamespace(returncode=1, stdout=b"") if argv[-1] == egress else found)
        self.refused()

    def test_terms_that_no_longer_match_the_market_day_refuse(self):
        """CF-18 (user 2026-11-11, "授权"): the runner reads inputs/terms.json on every start, so a resume first
        re-exports the terms at the run's market day."""
        original = (self.root / "inputs/terms.json").read_bytes()
        (self.root / "inputs/terms.json").write_text(json.dumps({"BTCUSDT": {"price_increment": "0.01",
                                                                             "size_increment": "0.001"}}))
        self.refused()
        (self.root / "inputs/terms.json").unlink()
        self.refused()
        (self.root / "inputs/terms.json").write_bytes(original)
        self.assertEqual(self.resume()["state"], "resuming")

    def test_a_run_another_computer_prepared_is_held_to_the_terms_bound_at_its_start(self):
        """This host has no market to export them again (paper.remote_start), so the hash bound then stands for it."""
        self.terms = {}  # this host's market, were it read, has other terms
        self.refused()
        terms = self.root / "inputs/terms.json"
        recovery.bind(self.row, self.root, True)
        original = terms.read_bytes()
        terms.write_text(json.dumps({"BTCUSDT": {}}))
        self.refused()
        terms.write_bytes(original)
        self.assertEqual(self.resume()["state"], "resuming")

    def test_missing_universe_or_strategy_input_refuses(self):
        for name in ("universe.json", "strategy.py"):
            original = (self.root / "inputs" / name).read_bytes()
            (self.root / "inputs" / name).unlink()
            self.refused()
            (self.root / "inputs" / name).write_bytes(original)
        self.assertEqual(self.resume()["state"], "resuming")

    def test_dirty_and_partial_tail_are_retained_and_refuse(self):
        checkpoint.dirty(self.root / "out")
        self.refused()
        (self.root / "out/recovery/dirty").unlink()
        with (self.root / "out/events.jsonl").open("ab") as stream:
            stream.write(b'{"interrupted":')
        before = (self.root / "out/events.jsonl").read_bytes()
        self.refused()
        self.assertEqual((self.root / "out/events.jsonl").read_bytes(), before)

    def test_failed_docker_starts_consume_attempts_before_any_runner_journal(self):
        self.docker.side_effect = RuntimeError("fixture Docker failure")
        for _ in range(runs.CRASH_RESTARTS):
            with self.assertRaisesRegex(RuntimeError, "fixture Docker"):
                self.resume()
        self.docker.reset_mock()
        self.refused()
        self.assertEqual(len(runs.launches(self.root / "out/launches.jsonl")), runs.CRASH_RESTARTS)
        # Sealed, the run's directory is removed (runs._collect): the source's next run counts its stored attempts.
        stored = (self.root / "out/launches.jsonl").read_bytes()
        (self.root / "out/launches.jsonl").unlink()
        sealed = {**self.row, "paper_id": 7, "seal": {"status": "ended"}}
        with mock.patch.object(records, "paper_runs", return_value=[sealed, {**self.row, "seal": None}]), \
                mock.patch.object(records, "paper_files", return_value={"launches.jsonl": stored}):
            self.refused()

    def test_a_resume_takes_back_its_memory_or_is_refused_before_docker(self):
        with mock.patch.dict("os.environ", {memory.BUDGET_ENV: "512m"}):
            caught = refused(self.resume)
        self.assertEqual(caught.code, "PAPER_MEMORY_FULL")
        self.docker.assert_not_called()
        self.assertFalse((self.root / "out/launches.jsonl").exists())

    def test_partial_administrative_attempt_is_preserved(self):
        path = self.root / "out/launches.jsonl"
        path.write_bytes(b'{"action":"res')
        self.resume()
        self.assertTrue(path.read_bytes().startswith(b'{"action":"res\n'))
        self.assertEqual(len(runs.launches(path)), 1)


@unittest.skipUnless(BINARY, SKIP)
class LifecycleLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.profile = cls.service.ledger("paper_lock")

    @classmethod
    def tearDownClass(cls):
        cls.service.close()

    def test_a_lock_held_past_the_wait_is_a_busy_refusal_not_a_recovery_one(self):
        with db.connect(self.profile, "reader") as holder, mock.patch.object(recovery, "WAIT_SECONDS", 0, create=True):
            self.assertEqual(holder.rows("SELECT GET_LOCK(%s, 0)", (recovery.lock_name(self.profile),)), [(1,)])
            try:
                with self.assertRaises(Refusal) as caught, recovery.operation(self.profile):
                    pass
            finally:
                holder.rows("SELECT RELEASE_LOCK(%s)", (recovery.lock_name(self.profile),))
        self.assertEqual(caught.exception.code, "PAPER_LIFECYCLE_BUSY")
        # A connection the server dropped while the operation ran released the lock with it: the operation still ends.
        with recovery.operation(self.profile, "paper-compare-1") as conn:
            self.service.sql(self.profile, f"KILL {int(conn.rows('SELECT CONNECTION_ID()')[0][0])}")

    def test_lifecycle_lock_is_server_wide_and_nested_operations_do_not_deadlock(self):
        entered, release, second = threading.Event(), threading.Event(), threading.Event()
        errors = []
        def first():
            try:
                with recovery.operation(self.profile), recovery.operation(self.profile):
                    entered.set()
                    if not release.wait(5):
                        raise AssertionError("fixture release timed out")
            except BaseException as exc:
                errors.append(exc)
        def other():
            try:
                with recovery.operation(self.profile):
                    second.set()
            except BaseException as exc:
                errors.append(exc)
        one = threading.Thread(target=first)
        two = threading.Thread(target=other)
        one.start()
        try:
            self.assertTrue(entered.wait(5))
            two.start()
            time.sleep(.1)
            self.assertFalse(second.is_set())
        finally:
            release.set()
            one.join(5)
            if two.ident is not None:
                two.join(5)
        self.assertFalse(errors, errors)
        self.assertTrue(second.is_set())
