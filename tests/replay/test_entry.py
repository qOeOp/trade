"""The replay entry with a stand-in runtime: explorations and prechecks keep their directories,
sealed research replays become runs, and every failure is recorded rather than hidden."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextlib
import dataclasses
from datetime import date
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from unittest.mock import patch

import pymysql

from ledger import db, evidence, execution, metrics, problems, sealed_runs, server, strategies, trials
from shared import pools
from shared.errors import Refusal
from shared.refusals import refuse
from registration import inputs as registration_inputs, precheck, register, seams as registration_seams
from replay import entry, room, seams, unrecorded as replays, watchdog
from report import measures, runs
from runtime import container
from tests.ledger.dolt import BINARY, IDENTITY, MARKET_DAY, SKIP, source
from tests.registration.world import LINE_WINDOW, RUNNER_ARGV, RUNNER_WINDOW
from tests.replay.world import DEFAULT_FINGERPRINT, ReplayWorld, inspect, registered_grid, unrecorded
from tests.runtime.test_image import FILES, branch_build, build_inspection, lock
from tests.helpers import refused, tempdir


ONE = RUNNER_WINDOW + ["--symbols", "AAAUSDT"]
WEEK = [*ONE[:ONE.index("--end") + 1], "2026-01-08T00:00:00Z", *ONE[ONE.index("--end") + 2:]]  # a precheck window


def codes(reasons) -> list[str]:
    return [reason["code"] for reason in reasons]


class StagingTests(unittest.TestCase):
    """What stage_trial and seal hand on before any container: no left-behind directory, the whole identity."""

    def test_a_sealed_replay_works_in_the_temporary_directory(self):
        """Without --output a sealed replay's work directory is made where tempfile makes one (TMPDIR, else /tmp),
        beside its cached market exports, not always under /tmp."""
        self.assertIsNone(entry.WORK_ROOT)
        root = tempdir(self.addCleanup)
        with patch.object(tempfile, "tempdir", str(root)):
            made = Path(tempfile.mkdtemp(prefix="replay-run-", dir=entry.WORK_ROOT))
        self.assertEqual(made.parent, root)

    def test_a_refused_trial_leaves_no_working_directory(self):
        """#4967: explore, precheck and reproduce stage into a new --output; a refusal of the trial's write removes it,
        so the same --output can be given again."""
        workdir = tempdir(self.addCleanup) / "output"

        def prepare(directory, *args):
            directory.mkdir()
            (directory / "source").mkdir()
            return b"", [], []

        with patch.object(entry, "_prepare", prepare), patch.object(entry.db, "connect"), \
                patch.object(entry.trials, "open_trial", side_effect=refuse("SOURCE_NOT_PUBLISHED", "unpublished")):
            caught = refused(entry.stage_trial, None, workdir, "explore", {"source": b"", "entry_class": "S",
                                                                         "source_sha256": "e" * 64},
                             dict(IDENTITY), {}, {}, [], {})
        self.assertEqual((caught.code, workdir.exists()), ("SOURCE_NOT_PUBLISHED", False))

    def test_a_failed_json_write_keeps_the_previous_file_and_leaves_no_temporary(self):
        """#5041: _write_json delegates to shared.files.atomic_write so a failed write cleans up its temporary
        and a successful write fsyncs the parent directory."""
        workdir = tempdir(self.addCleanup)
        path = workdir / "process.json"
        with patch.object(os, "fsync", wraps=os.fsync) as fsync:
            entry._write_json(path, {"stage": "old"})
        self.assertEqual(fsync.call_count, 2)
        with patch.object(os, "fsync", side_effect=OSError("disk full")), self.assertRaises(OSError):
            entry._write_json(path, {"stage": "new"})
        self.assertEqual((json.loads(path.read_text("utf-8")), os.listdir(workdir)), ({"stage": "old"}, ["process.json"]))


class ProblemTests(unittest.TestCase):
    """Invalidity reasons come from exit codes, files and structured fields, each listed on its own."""

    def directory(self, audit=None, failures: str | None = None) -> Path:
        root = tempdir(self.addCleanup)
        (root / "audit").mkdir()
        (root / "reports").mkdir()
        if audit is not None:
            (root / "audit" / "audit.json").write_text(audit if isinstance(audit, str) else json.dumps(audit))
        if failures is not None:
            (root / "reports" / "runtime_failures.jsonl").write_text(failures)
        return root

    def test_audit_problems_list_every_failure_without_reading_logs(self):
        self.assertEqual(codes(entry.audit_problems(self.directory(), 3, None)),
                         ["NATIVE_EXIT_NONZERO", "AUDIT_NOT_RUN", "AUDIT_RESULT_MISSING"])
        self.assertEqual(codes(entry.audit_problems(self.directory("{not json"), 0, 1)),
                         ["AUDIT_EXIT_NONZERO", "AUDIT_RESULT_UNREADABLE"])
        reasons = entry.audit_problems(self.directory({"passed": False, "findings": ["fill F-1 unmatched",
                                                                                     "order O-2 naked"]}), 0, 1)
        self.assertEqual([reason["locator"] for reason in reasons if reason["code"] == "AUDIT_FINDINGS"],
                         ["fill F-1 unmatched", "order O-2 naked"])
        self.assertEqual(entry.audit_problems(self.directory({"passed": True, "findings": []}), 0, 0), [])

    def test_runtime_failure_receipts_invalidate_even_a_clean_exit(self):
        passed = {"passed": True, "findings": []}
        structured = json.dumps({"stage": "on_bar", "exception_type": "KeyError", "instrument_id": "AAAUSDT-PERP"})
        reasons = entry.audit_problems(self.directory(passed, structured + "\n"), 0, 0)
        self.assertEqual([(reason["code"], reason["locator"]) for reason in reasons],
                         [("RUNTIME_FAILURE_RECORDED", "on_bar:AAAUSDT-PERP")])
        self.assertEqual(codes(entry.audit_problems(self.directory(passed, '{"callback": "on_bar"}\n'), 0, 0)),
                         ["RUNTIME_FAILURE_MALFORMED"])
        self.assertEqual(codes(entry.audit_problems(self.directory(passed, "Traceback ...\n"), 0, 0)),
                         ["RUNTIME_FAILURE_UNREADABLE"])

    def test_the_native_summary_must_carry_the_trial_identity(self):
        identity = dict(IDENTITY)
        good = {"source_sha256": "a" * 64, "runtime_identity": identity, "effective_config_sha256": "c" * 64,
                "integrity_passed": True}
        self.assertEqual(problems.summary_problems(good, "a" * 64, identity, "c" * 64), [])
        self.assertEqual(codes(problems.summary_problems(None, "a" * 64, identity, "c" * 64)), ["SUMMARY_MISSING"])
        other = {**good, "source_sha256": "b" * 64, "runtime_identity": {**identity, "image_digest": "x"},
                 "effective_config_sha256": None, "integrity_passed": False}
        reasons = problems.summary_problems(other, "a" * 64, identity, "c" * 64)
        self.assertEqual(codes(reasons), ["SOURCE_MISMATCH", "RUNTIME_MISMATCH", "CONFIG_MISMATCH",
                                          "RUNNER_INTEGRITY_FAILED"])
        self.assertEqual(reasons[1]["locator"], "image_digest")


class ExecutionBindingTests(unittest.TestCase):
    """The execution binding every replay writes is the one the real runner reads (engine.run)."""

    def test_the_runner_accepts_the_binding_the_entry_writes_from_its_probe(self):
        from engine import config as engine_config, run as engine_run
        workdir = tempdir(self.addCleanup)
        (workdir / entry.SOURCE).mkdir()
        argv = ["--market-root", "/inputs/market", "--market-day", "c" * 32, "--symbols", "AAAUSDT",
                "--start", "2026-01-01T00:00:00Z", "--end", "2026-01-02T00:00:00Z"]
        inspection = engine_config.describe(engine_config.parse_configuration(["--describe", *argv]))
        options = entry._strategy_argv(workdir, IDENTITY, inspection, "Fixture", "a" * 64)
        binding = options[options.index("--execution-binding") + 1]
        self.assertEqual(binding, f"{entry.STRATEGY_DIR}/{entry.EXECUTION_BINDING}")
        written = workdir / entry.SOURCE / entry.EXECUTION_BINDING
        local = [*options[:options.index("--execution-binding")], "--execution-binding", str(written), "--output",
                 str(workdir / "reports")]
        config = engine_config.parse_configuration([*argv, *local])
        self.assertEqual(engine_run.execution_metadata(config)["effective_config_sha256"],
                         inspection["effective_config_sha256"])
        other = engine_config.parse_configuration([*argv[:-1], "2026-01-03T00:00:00Z", *local])
        with self.assertRaisesRegex(Exception, "EXECUTION_BINDING_MISMATCH: .* in end"):
            engine_run.execution_metadata(other)


@unittest.skipUnless(BINARY, SKIP)
class ExploreAndPrecheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = ReplayWorld("explore")
        cls.addClassCleanup(cls.world.close)

    def setUp(self):
        self.world = self.__class__.world
        self.world.scenario = {}

    def count(self, table: str) -> int:
        return self.world.service.sql(self.world.profile, f"SELECT COUNT(*) FROM {table}")[0][0]

    def explore(self, name: str, **overrides):
        arguments = {"ledger": self.world.profile, "market": self.world.market, "at": MARKET_DAY,
                     "strategy_file": self.world.strategy_file(source(name), f"{name}.py"), "strategy_class": "Fixture",
                     "output": self.world.output(name), "runtime": None, "runner_argv": ONE,
                     "line": self.world.line["line"], **overrides}
        return entry.explore(**arguments)

    def test_an_exploration_keeps_its_reports_and_the_ledger_its_trial_and_capture(self):
        with patch.object(entry, "admitted", wraps=entry.admitted) as admitted, self.world.probed() as probed:
            explored = self.explore("draft")
        self.assertEqual((explored["purpose"], explored["status"], explored["problems"]), ("explore", "passed", []))
        ((place, reserved),) = {spec["held"] for spec in self.world.commands}
        self.assertLess(reserved, container.STAGE_MEMORY_BYTES, "#6179: reserved by its size, not the whole limit")
        self.assertEqual(admitted.call_args.args[2], reserved, "and that is what it holds among the host's replays")
        self.assertEqual(probed, [reserved], "#6254: its identity probe, which reads the export, ran holding it too")
        self.assertEqual(place, room.label(self.world.profile))
        self.assertEqual(self.world.said, [(place, reserved)],
                         "#6265: and its container says that reservation, so another place on the engine counts it")
        self.assertTrue((Path(explored["path"]) / "reports" / "fills.csv").is_file())
        self.assertEqual(explored["metrics"]["activity"]["real_fills"]["count"], 2)
        capture = execution.read_capture(self.world.conn, explored["trial_id"])
        self.assertEqual((capture["status"], capture["purpose"], capture["stages"]["audit"]["exit_code"]),
                         ("captured", "explore", 0))
        self.assertNotIn("reports/fills.csv", capture["files"], "an exploration's reports stay a working copy")
        runner, auditor = (next(spec for spec in reversed(self.world.commands) if spec["module"] == kind)
                           for kind in ("runner", "audit"))
        self.assertEqual(runner["mounts"]["/reports"], str(Path(explored["path"]) / "reports"))
        self.assertNotIn("/strategy", auditor["mounts"], "the auditor never sees the source")
        self.assertEqual(self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM run WHERE trial_id = %s",
                                                (explored["trial_id"],))[0][0], 0)

    def test_an_exploration_is_refused_before_any_trial_or_process(self):
        trials_before, commands = self.count("trial"), len(self.world.commands)
        existing = self.world.output("exists")
        existing.mkdir()
        cases = [({"runner_argv": ONE + ["--output", "/x"]}, "RUNNER_OPTION_RESERVED"),
                 ({"runner_argv": ONE + ["--market-root=/x"]}, "RUNNER_OPTION_RESERVED"),
                 ({"output": Path.home() / "not-a-temporary-output"}, "NOT_TEMPORARY_PATH"),
                 ({"output": existing}, "PATH_EXISTS"),
                 ({"strategy_class": "Not A Class"}, "ENTRY_CLASS_INVALID")]
        for overrides, code in cases:
            with self.subTest(code=code):
                caught = refused(lambda: self.explore("refused", **overrides))
            self.assertEqual(caught.code, code)
        self.assertEqual((self.count("trial"), len(self.world.commands)), (trials_before, commands))

    def test_a_source_the_images_loader_refuses_is_told_before_the_export(self):
        """#6810: it took a precheck's whole export to learn it."""
        def refuses(identity, source, entry_class):
            raise refuse("SOURCE_REFUSED", "the image's loader refuses the source: SOURCE_REACH")
        published = self.world.publish("reaches out", parent=None)
        before, exports = self.count("trial"), self.world.market.exports
        with registration_seams.use(declared_warmup=refuses):
            for label, call in (("explore", lambda: self.explore("reach")), ("precheck", lambda: entry.precheck(
                    self.world.profile, self.world.market, MARKET_DAY, published["candidate"], None, WEEK,
                    self.world.output("reach-check")))):
                with self.subTest(label):
                    self.assertEqual(refused(call).code, "SOURCE_REFUSED")
        self.assertEqual((self.count("trial"), self.world.market.exports), (before, exports))

    def test_a_runner_without_reports_is_recorded_and_the_auditor_never_starts(self):
        self.world.scenario = {"skip_reports": True, "native_exit": 3}
        explored = self.explore("broken")
        self.assertEqual(explored["status"], "invalid")
        self.assertEqual(codes(explored["problems"]), ["NATIVE_EXIT_NONZERO", "AUDIT_NOT_RUN", "AUDIT_RESULT_MISSING"])
        capture = execution.read_capture(self.world.conn, explored["trial_id"])
        self.assertEqual((capture["stages"]["native"]["exit_code"], capture["stages"]["audit"],
                          capture["statuses"]["audit/audit.json"]), (3, None, "not_started"))

    def test_the_same_replay_again_after_its_output_was_deleted_is_refused_before_a_stage_runs(self):
        """#6605: it ran every container again for a trial that was sealed already."""
        covered = entry.input_coverage

        def in_a_container(workdir, inputs, inspection):  # an image's probe names its own paths, the stand-in's the host's
            config = {**inspection["effective_config"], "market_root": "/inputs/market", "universe_path": "/inputs/m.json"}
            return covered(workdir, inputs, {**inspection, "effective_config": config})
        with patch.object(entry, "input_coverage", in_a_container):
            first = self.explore("again")
            shutil.rmtree(self.world.output("again"))
            ran, trials_before = len(self.world.commands), self.count("trial")
            caught = refused(self.explore, "again")
        self.assertEqual((caught.code, caught.write_status), ("TRIAL_ALREADY_REPLAYED", "not_written"))
        self.assertIn(f"trial {first['trial_id']} ", caught.message)
        self.assertEqual((len(self.world.commands), self.count("trial"), self.world.output("again").exists()),
                         (ran, trials_before, False))

    def test_an_interrupted_replay_is_sealed_as_interrupted_and_reraised(self):
        def interrupt(command, stdout, stderr, timeout):
            raise KeyboardInterrupt
        trials_before = self.count("trial")
        with seams.use(run=interrupt), self.assertRaises(KeyboardInterrupt):
            self.explore("interrupted")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        self.assertEqual(self.count("trial"), trials_before + 1)
        capture = execution.read_capture(self.world.conn, trial_id)
        self.assertEqual((capture["outcome"]["kind"], capture["stages"]["native"]["state"]), ("interrupted", "started"))
        self.assertTrue(self.world.output("interrupted").is_dir())
        self.assertEqual(self.world.commands[-1]["name"], entry.container_name(self.world.profile, trial_id, "native"))

    def test_an_interrupt_before_the_first_container_is_sealed_and_reraised(self):
        """#6313: the trial is committed, so unsealed it could never be tried again."""
        def interrupt(*args, **kwargs):
            raise KeyboardInterrupt
        with seams.use(container_command=interrupt), self.assertRaises(KeyboardInterrupt):
            self.explore("unstarted")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "interrupted")

    def test_an_interrupt_while_a_stage_exit_is_recorded_seals_what_the_record_holds(self):
        """The record keeps the stage as started (its write is whole or not at all), and the seal follows it."""
        write = entry._write_json

        def interrupted(path, value):
            if path.name == execution.PROCESS and (value["stages"]["native"] or {}).get("state") == "exited":
                raise KeyboardInterrupt
            write(path, value)
        with patch.object(entry, "_write_json", interrupted), self.assertRaises(KeyboardInterrupt):
            self.explore("half-recorded")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        capture = execution.read_capture(self.world.conn, trial_id)
        self.assertEqual((capture["outcome"]["kind"], capture["stages"]["native"]), ("interrupted",
                                                                                     {"state": "started", "exit_code": None}))
        self.assertTrue(register.retryable(self.world.conn, trial_id))

    def test_a_terminated_replay_is_stopped_and_sealed_as_interrupted(self):
        """#4219: SIGTERM (a host restart, `kill`) stops the container and seals as SIGINT does, so retry_of resolves."""
        escaped = []
        previous = signal.signal(signal.SIGTERM, lambda *_: escaped.append(True))  # SIG_DFL would end this process
        self.addCleanup(signal.signal, signal.SIGTERM, previous)

        def terminate(command, stdout, stderr, timeout):
            signal.raise_signal(signal.SIGTERM)
            return 0
        with seams.use(run=terminate), self.assertRaises(SystemExit) as caught:
            self.explore("terminated")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        capture = execution.read_capture(self.world.conn, trial_id)
        self.assertEqual((escaped, caught.exception.code, capture["outcome"]), ([], 143, {
            "kind": "interrupted", "detail": "SystemExit: 143"}))
        self.assertTrue(register.retryable(self.world.conn, trial_id))
        signal.raise_signal(signal.SIGTERM)
        self.assertEqual(escaped, [True], "the caller's SIGTERM handler is restored")

    def test_a_replay_whose_stderr_reader_left_runs_on_and_is_sealed(self):
        """#6605: its next progress line ended it, after the trial had used its grid point."""
        read, write = os.pipe()
        os.close(read)
        stderr = os.fdopen(write, "w", encoding="utf-8")
        with patch.object(sys, "stderr", stderr):
            explored = self.explore("unread")
        with contextlib.suppress(OSError):
            stderr.close()
        self.assertEqual((explored["status"], explored["problems"]), ("passed", []))

    def test_a_seal_lost_to_a_stopped_host_service_says_what_seals_it(self):
        lost = refuse("LEDGER_UNAVAILABLE", "the ledger service is not running")
        lost.__cause__ = pymysql.err.OperationalError(2003, "Can't connect")
        told = io.StringIO()
        with patch.object(execution, "seal_capture", side_effect=lost), patch.object(server, "may_run", return_value=False), \
                seams.use(watch=lambda *_: lambda: None), contextlib.redirect_stderr(told):
            self.assertEqual(refused(self.explore, "stopped").code, "LEDGER_UNAVAILABLE")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        workdir = self.world.output("stopped").resolve()
        self.assertIn(f"trial {trial_id} is not sealed", told.getvalue())
        self.assertIn(f"`python -m replay.watchdog --left LEDGER {workdir}`", told.getvalue())
        self.assertTrue(watchdog.left(self.world.profile, [workdir]))
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "interrupted")

    def killed(self, name: str) -> tuple[int, Path, list[str]]:
        """A replay whose process ends before it seals (a SIGKILL): its trial, working directory and the stage
        containers its watch was given."""
        watched = []

        def watch(ledger, trial_id, workdir, names, table_hashes):
            watched.append(names)
            return lambda: None

        def die(command, stdout, stderr, timeout):  # killed while the runner runs: nothing after this line runs
            raise SystemExit(137)
        with seams.use(watch=watch, run=die), patch.object(entry.execution, "seal_capture", side_effect=SystemExit), \
                self.assertRaises(SystemExit):
            self.explore(name)
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["status"], "missing")
        return trial_id, self.world.output(name), watched[0]

    def test_a_ledger_restart_while_a_replay_is_stored_costs_no_result(self):
        """#6302: a connection lost at the seal's commit, and a service away at the next try, are waited out."""
        seal, connect, tries = execution.seal_capture, db.connect, []

        def lost_at_commit(*args, **kwargs):
            written = seal(*args, **kwargs)
            tries.append("sealed")
            if len(tries) == 1:
                raise db.sql_error(pymysql.OperationalError(2013, "lost"), operation_id="x") \
                    from pymysql.OperationalError(2013, "lost")
            return written

        def away_once(*args):
            if tries == ["sealed"]:
                tries.append("away")
                raise server.connection_error(pymysql.OperationalError(2003, "away")) \
                    from pymysql.OperationalError(2003, "away")
            return connect(*args)
        with patch.object(db, "BACK_PAUSE", 0), patch.object(entry.execution, "seal_capture", lost_at_commit), \
                patch.object(db, "connect", away_once):
            self.explore("restarted")
        self.assertEqual(tries, ["sealed", "away", "sealed"])
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "completed")

    def test_a_trial_left_unsealed_stays_with_its_watch(self):
        """#6302: told "sealed" for a seal that was not made, the watch would leave the trial spent for good. A stop
        does not go on asking the ledger itself: a further SIGTERM would not end that wait."""
        away = server.connection_error(pymysql.OperationalError(2003, "away"))
        away.__cause__ = pymysql.OperationalError(2003, "away")

        def stop(command, stdout, stderr, timeout):
            raise KeyboardInterrupt
        for name, run, sealing, raised, told in (
                ("stop-in-seal", None, [SystemExit(143)], SystemExit, []),
                ("hour-over", None, [away], Refusal, []),
                ("stopped-ledger-away", stop, [away], KeyboardInterrupt, []),
                ("seal-refused", None, [refuse("COVERAGE_MISMATCH", "no")], Refusal, ["sealed"])):
            heard: list[str] = []
            with self.subTest(name), seams.use(**{"watch": lambda *args, heard=heard: lambda: heard.append("sealed"),
                                                  **({"run": run} if run else {})}), \
                    patch.object(entry.execution, "seal_capture", side_effect=sealing) as seal, \
                    patch.object(db, "BACK_PATIENCE", 0 if name == "hour-over" else 3600), self.assertRaises(raised):
                self.explore(name)
            self.assertEqual((heard, seal.call_count), (told, 1))

    def test_a_stop_ends_the_wait_for_the_ledger_on_a_worker_thread(self):
        """A history test's segments run on threads, where no signal cuts a sleep short."""
        lost = server.connection_error(pymysql.OperationalError(2003, "away"))
        lost.__cause__ = pymysql.OperationalError(2003, "away")
        with patch.object(db, "connect", side_effect=lost), patch.object(db, "BACK_PAUSE", 60), \
                seams.stopping() as stop, ThreadPoolExecutor(1) as pool:
            waiting = pool.submit(entry._write, self.world.profile, lambda conn: None)
            time.sleep(0.3)
            self.assertFalse(waiting.done())
            stop.ask()
            self.assertIsInstance(waiting.exception(10), KeyboardInterrupt)

    def test_a_replay_its_service_left_unsealed_is_sealed_at_the_next_start(self):
        """#6303: the watch ended with the service. Another ledger's trial of the same number is left alone."""
        trial_id, workdir, _ = self.killed("left-unsealed")
        foreign = tempdir(self.addCleanup) / "foreign"
        shutil.copytree(workdir, foreign)
        (foreign / execution.WORKDIR_MARKER).write_text(json.dumps({"op_id": "another"}))
        away = refuse("LEDGER_UNAVAILABLE", "away")
        away.__cause__ = pymysql.OperationalError(2003, "away")
        with patch.object(db, "connect", side_effect=away), patch.object(db, "BACK_PATIENCE", 0):
            self.assertFalse(watchdog.left(self.world.profile, [workdir]))
        for bad in (refuse("LINE_ENDED", "closed"), AssertionError("differs")):  # stops no later directory's seal
            with patch.object(watchdog, "watch", side_effect=[bad, True]) as watch:
                self.assertTrue(watchdog.left(self.world.profile, [workdir, workdir]))
                self.assertEqual(watch.call_count, 2)
        self.assertTrue(watchdog.left(self.world.profile, [foreign, foreign / "gone"]))
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["status"], "missing")
        self.assertTrue(watchdog.left(self.world.profile, [workdir, workdir]))
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "interrupted")
        self.assertTrue(register.retryable(self.world.conn, trial_id))

    def test_a_replay_that_fails_before_its_first_container_is_sealed_too(self):
        """#6313: no stage was recorded yet, so the trial stayed unsealed with no restart at all."""
        failing = unittest.mock.Mock(side_effect=refuse("RUNTIME_UNAVAILABLE", "no engine"))
        with seams.use(inputs=failing), self.assertRaisesRegex(Refusal, "no engine") as caught:
            self.explore("no-container")
        self.assertEqual(caught.exception.write_status, "written", "the trial is (#6942)")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "host_failure")

    def test_a_killed_replay_is_stopped_and_sealed_as_interrupted_by_its_watch(self):
        """#4559: a host's Stop SIGKILLs the process group; the watch stops the containers and seals, so retry_of
        resolves. Told the trial is sealed, it does nothing."""
        trial_id, workdir, names = self.killed("killed")
        self.assertEqual(names, [entry.container_name(self.world.profile, trial_id, stage)
                                 for stage in ("native", "audit", "fingerprint")])
        stopped = len(self.world.stopped)
        self.assertFalse(watchdog.watch(self.world.profile, trial_id, workdir, names, False, io.BytesIO(watchdog.DONE)))
        self.assertEqual((len(self.world.stopped), execution.read_capture(self.world.conn, trial_id)["status"]),
                         (stopped, "missing"))
        self.assertTrue(watchdog.watch(self.world.profile, trial_id, workdir, names, False, io.BytesIO(b"")))
        capture = execution.read_capture(self.world.conn, trial_id)
        self.assertEqual((capture["outcome"]["kind"], capture["stages"]["native"]["state"], self.world.stopped[-3:]),
                         ("interrupted", "started", names))
        self.assertTrue(register.retryable(self.world.conn, trial_id))
        self.assertFalse(watchdog.watch(self.world.profile, trial_id, workdir, names, False, io.BytesIO(b"")),
                         "a trial already sealed is left as it is")

        def unstartable(*args):
            raise BlockingIOError("no process left")
        with seams.use(watch=unstartable), contextlib.redirect_stderr(io.StringIO()):
            explored = self.explore("unwatched")
        self.assertEqual(execution.read_capture(self.world.conn, explored["trial_id"])["outcome"]["kind"], "completed",
                         "a watch that cannot start leaves the replay and its own seal as they were")

    def test_the_watch_runs_in_a_session_of_its_own_and_seals_when_its_owner_ends(self):
        """#4559: the real watch process, outside the owner's process group, seals once the pipe closes unsaid."""
        trial_id, workdir, names = self.killed("killed-process")
        started = []
        real = subprocess.Popen

        def popen(*args, **kwargs):
            started.append(real(*args, **kwargs))
            return started[-1]
        with patch.object(seams.subprocess, "Popen", side_effect=popen):
            seams.DEFAULT.watch(self.world.profile, trial_id, workdir, [], False)
        watcher, = started
        self.assertNotEqual(os.getpgid(watcher.pid), os.getpgid(0))
        watcher.stdin.close()  # the owner's end closes as its process ends
        self.assertEqual(watcher.wait(120), 0)
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "interrupted")

    def test_a_watch_that_cannot_seal_leaves_its_reason_in_the_working_directory(self):
        """#5183: a ledger the watch cannot reach at its seal leaves the trial unsealed; its stderr says why."""
        workdir = tempdir(self.addCleanup)
        unreachable = dataclasses.replace(self.world.profile, service_root=tempdir(self.addCleanup))
        (workdir / execution.PROCESS).write_text(json.dumps({"purpose": "explore", "stages": {}}))
        started = []
        real = subprocess.Popen

        def popen(*args, **kwargs):
            started.append(real(*args, **kwargs))
            return started[-1]
        with patch.object(seams.subprocess, "Popen", side_effect=popen):
            seams.DEFAULT.watch(unreachable, 1, workdir, [], False)
        watcher, = started
        watcher.stdin.close()
        self.assertNotEqual(watcher.wait(120), 0)
        self.assertIn("Traceback", (workdir / seams.WATCH_LOG).read_text())

    def test_a_terminated_unrecorded_replay_stops_its_container(self):
        """#4219: a comparison's replay (no trial) stops its running stage on SIGTERM as on SIGINT."""
        escaped, limits = [], []
        previous = signal.signal(signal.SIGTERM, lambda *_: escaped.append(True))
        self.addCleanup(signal.signal, signal.SIGTERM, previous)

        def prepare(output, *_):
            output.mkdir(parents=True)
            return None, [], []

        def terminate(command, stdout, stderr, timeout):
            signal.raise_signal(signal.SIGTERM)
            return 0
        with patch.object(replays.Unrecorded, "export", return_value=None), \
                patch.object(entry, "_prepare", side_effect=prepare), \
                patch.object(entry.registration_seams, "current", unittest.mock.Mock()), \
                seams.use(container_command=lambda *args, **kwargs: limits.append(kwargs["memory"]) or ["stand-in"],
                          run=terminate), \
                self.assertRaises(SystemExit):
            replays.replay_unrecorded(unrecorded(memory=3 * 2**30), self.world.output("unrecorded"))
        self.assertEqual(escaped, [])
        self.assertEqual(limits, [3 * 2**30])  # the caller's stage limit (#4929)

    def test_an_unrecorded_stage_killed_below_the_whole_limit_is_replayed_again_at_it(self):
        """#4929: a comparison's stage gets a sized limit; one killed at it is replayed once at the whole limit."""
        limits, outputs, rooms = [], [], set()

        def prepare(output, *_):
            output.mkdir(parents=True)
            outputs.append(output.name)
            return None, [], []

        def killed_once(command, stdout, stderr, timeout):
            if len(limits) == 1:
                raise seams.MemoryLimit(137)
            return 0
        with patch.object(replays.Unrecorded, "export", return_value=None), \
                patch.object(entry, "_prepare", side_effect=prepare), \
                patch.object(entry, "_reports_complete", return_value=False), \
                patch.object(entry.registration_seams, "current", unittest.mock.Mock()) as probe, \
                seams.use(container_command=lambda *args, **kwargs: limits.append(kwargs["memory"]) or rooms.add(
                    kwargs["held"].room) or ["stand-in"], run=killed_once):
            with contextlib.suppress(Refusal):  # without the second try the refusal ends it after one limit
                replays.replay_unrecorded(unrecorded(memory=3 * 2**30), self.world.output("sized"))
            with seams.use(run=lambda *_: (_ for _ in ()).throw(seams.MemoryLimit(137))):
                caught = refused(replays.replay_unrecorded, unrecorded(), self.world.output("whole"))  # at the whole limit: refused, once
        self.assertEqual(limits, [3 * 2**30, None, None])
        # #6271: it holds no reservation and waits for none; its stages and its probe say the room no place has, so
        # every place counts their limits while they run
        self.assertEqual(rooms, {container.UNRECORDED})
        self.assertNotEqual(container.UNRECORDED, room.label(self.world.profile))
        self.assertEqual([call.args[3:] for call in probe.inspect_runtime.call_args_list],
                         [(None, (container.UNRECORDED, limit)) for limit in (3 * 2**30, *[container.STAGE_MEMORY_BYTES] * 2)])
        self.assertEqual(outputs[1], outputs[0] + "-full")
        self.assertEqual(caught.code, "STAGE_MEMORY_LIMIT")

    def test_a_stage_killed_at_its_memory_limit_is_sealed_and_refused_by_its_code(self):
        run = seams.current.run

        def audit_out_of_memory(command, stdout, stderr, timeout):
            if json.loads(command[3])["module"] == "audit":  # the stand-in command carries its spec
                raise seams.MemoryLimit(137)
            return run(command, stdout, stderr, timeout)
        with seams.use(run=audit_out_of_memory):
            caught = refused(self.explore, "out-of-memory")
        self.assertEqual(caught.code, "STAGE_MEMORY_LIMIT")
        (trial_id,), = self.world.service.sql(self.world.profile, "SELECT MAX(trial_id) FROM trial")[0:1]
        capture = execution.read_capture(self.world.conn, trial_id)
        self.assertEqual((capture["outcome"]["kind"], capture["stages"]["audit"], capture["stages"]["fingerprint"]),
                         ("host_failure", {"state": "exited", "exit_code": 137}, None))
        self.assertTrue(capture["outcome"]["detail"].startswith("STAGE_MEMORY_LIMIT: the audit stage exceeded"))

    def test_explore_and_precheck_take_only_a_ci_build_of_this_repository_from_any_branch(self):
        files = dict(FILES)  # the image's files; the branch commit holds FILES

        def probe(identity, runner_argv, inputs, *_):
            return {**inspect(identity, runner_argv, inputs), **build_inspection(files)}

        def prechecked(name: str) -> dict:
            published = self.world.publish(name, parent=None)
            with contextlib.redirect_stderr(io.StringIO()):
                return entry.precheck(self.world.profile, self.world.market, MARKET_DAY, published["candidate"], None,
                                      WEEK, self.world.output(name))
        other = {**IDENTITY, "image_ref": "localhost:15000/trade-runtime@" + IDENTITY["image_digest"]}
        with tempfile.TemporaryDirectory() as scratch:
            checkout, side = branch_build(Path(scratch))
            with patch("runtime.image.CHECKOUT", checkout), \
                    registration_seams.use(require_ci_build=registration_seams.DEFAULT.require_ci_build,
                                           inspect_runtime=probe,
                                           resolve_runtime=lambda ref: {**IDENTITY, "build_revision": side}):
                for purpose, call in (("explore", self.explore), ("precheck", prechecked)):
                    cases = {"another-registry": registration_seams.use(resolve_runtime=lambda ref: dict(other)),
                             "no-revision-label": registration_seams.use(resolve_runtime=lambda ref: dict(IDENTITY))}
                    for case, change in cases.items():
                        with self.subTest(purpose=purpose, case=case):
                            trials_before, commands = self.count("trial"), len(self.world.commands)
                            with change:
                                caught = refused(call, f"ci-{purpose}-{case}")
                            self.assertEqual(caught.code, "RUNTIME_NOT_CI_BUILT")
                            self.assertEqual((self.count("trial"), len(self.world.commands)),
                                             (trials_before, commands), "a refused image writes no trial")
                    with self.subTest(purpose=purpose, case="branch-build"), patch.object(
                            registration_inputs, "cleanup", wraps=registration_inputs.cleanup) as cleanup:
                        found = call(f"ci-{purpose}-branch")
                        self.assertEqual(found["status"], "passed", "a CI build of a branch commit is accepted")
                        self.assertEqual(cleanup.call_args.args[0]["fresh"], purpose == "precheck",
                                         "an exploration reads the shared export, a precheck one of its own")
                    with self.subTest(purpose=purpose, case="changed-code"), \
                            patch.dict(files, {"uv.lock": lock(pin="1.1")}):
                        # ceremony audit A1: the registry is the trust, the image's code is not hashed
                        found = call(f"ci-{purpose}-changed")
                        self.assertEqual(found["status"], "passed", "a CI image's code is not compared with its revision")

    def test_a_precheck_needs_the_candidate_contract(self):
        def precheck_call(**overrides):
            arguments = {"ledger": self.world.profile, "market": self.world.market, "at": MARKET_DAY,
                         "candidate": "rsi@1", "runtime": None, "runner_argv": WEEK,
                         "output": self.world.output("refused-precheck"), **overrides}
            return entry.precheck(**arguments)
        other = {**IDENTITY, "runtime_contract": "r0-other"}  # runtime.resolve refuses it RUNTIME_UNSUPPORTED first
        with registration_seams.use(resolve_runtime=lambda ref: dict(other)):
            caught = refused(precheck_call)
        self.assertEqual(caught.code, "RUNTIME_CONTRACT_MISMATCH", "the ledger refuses it before any trial")
        self.assertEqual(refused(precheck_call, candidate="rsi@99").code, "UNKNOWN_CANDIDATE")

    def test_a_source_whose_klines_the_market_has_not_all_imported_is_refused_before_any_trial(self):
        published = self.world.publish("importing", parent=None)
        self.addCleanup(setattr, self.world.market, "unimported", {})
        declared = {}

        def prechecked(name: str):
            with contextlib.redirect_stderr(io.StringIO()):
                return entry.precheck(self.world.profile, self.world.market, MARKET_DAY, published["candidate"], None,
                                      WEEK, self.world.output(name))
        month, before = date(2026, 1, 1), date(2025, 12, 1)  # its trading start's, and the one its history begins in
        trials = lambda: self.world.conn.one("SELECT COUNT(*) AS n FROM trial")["n"]  # noqa: E731
        with registration_seams.use(declared_warmup=lambda identity, source, entry_class: declared):
            for given, warmup in (({"4h": [month]}, {"4-HOUR": 0}), ({"1d": [before]}, {"1-DAY": 40})):  # its window's, its history's
                self.world.market.unimported, declared, seen = given, warmup, trials()
                caught = refused(prechecked, "importing")
                self.assertEqual((caught.code, caught.missing), ("KLINE_INTERVAL_NOT_HELD", (next(iter(given.values()))[0].isoformat()[:7],)))
                self.assertEqual(trials(), seen)
            self.world.market.unimported, declared = {"1d": [before], "4h": [month]}, {"1-DAY": 0, "1-HOUR": 3}
            self.assertEqual(prechecked("imported")["status"], "passed")  # neither is what it reads

    def test_a_passed_precheck_hashes_cached_reports_and_a_review_of_it_admits_the_source(self):
        published = self.world.publish("prechecked", parent=None)
        with (contextlib.redirect_stderr(io.StringIO()), patch.object(entry, "admitted", wraps=entry.admitted) as admitted,
              self.world.probed() as probed):
            checked = entry.precheck(self.world.profile, self.world.market, MARKET_DAY, published["candidate"],
                                     None, WEEK, self.world.output("precheck"))
        self.assertEqual((checked["status"], checked["problems"]), ("passed", []))
        self.assertLess(self.world.commands[-1]["held"].size, container.STAGE_MEMORY_BYTES, "#6179: by its size")
        self.assertEqual(admitted.call_args.args[2], self.world.commands[-1]["held"].size, "which it holds in the room")
        self.assertEqual(probed, [admitted.call_args.args[2]], "#6254: and its identity probe ran inside that")
        self.assertEqual(self.world.said, [(room.label(self.world.profile), probed[0])], "#6265: which it says")
        capture = execution.read_capture(self.world.conn, checked["trial_id"])
        self.assertNotIn("reports/fills.csv", capture["files"])
        self.assertEqual(capture["statuses"]["reports/fills.csv"], "hashed")
        runner = next(spec for spec in reversed(self.world.commands) if spec["module"] == "runner")
        self.assertEqual(runner["argv"][runner["argv"].index("--execution-binding") + 1],
                         f"{entry.STRATEGY_DIR}/{entry.EXECUTION_BINDING}", "a precheck loads as a sealed replay")
        review = precheck.record_review(self.world.profile, self.world.review_body(checked["trial_id"]), "reviewer-b")
        identity = {"image_ref": checked["image_ref"], "market_day": MARKET_DAY, "lifecycle_bundle": None,
                    "comparable_config_sha256": checked["comparable_config_sha256"]}
        self.assertEqual(precheck.require_precheck(self.world.conn, review["review_id"], published["source_sha256"],
                                                   identity), checked["trial_id"])

    def test_a_precheck_gives_its_author_technical_facts_and_no_economic_reading(self):
        published = self.world.publish("technical-only", parent=None)
        with contextlib.redirect_stderr(io.StringIO()):
            checked = entry.precheck(self.world.profile, self.world.market, MARKET_DAY, published["candidate"],
                                     None, WEEK, self.world.output("technical-only"))
        self.assertEqual(checked["status"], "passed")
        self.assertEqual(checked["technical"]["plans"], {"passed": True, "code": None})
        self.assertEqual(sorted(checked["technical"]), ["activity", "directory", "limitations", "order_funnel",
                                                        "plans", "populations", "product_commit"])
        self.assertTrue(all(check["passed"] for check in checked["technical"]["activity"].values()))
        names = set()

        def collect(value):
            if isinstance(value, dict):
                names.update(value)
                for item in value.values():
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)
        collect(checked)
        economic = ("metrics", "availability", "economic_evidence_available", "headline", "slices", "drawdown",
                    "capital", "cost_basis", "annual_return", "sharpe", "win_rate", "pnl", "final_equity", "commission")
        self.assertEqual([name for name in sorted(names) if any(word in name for word in economic)], [])

    def test_a_precheck_says_why_its_daily_returns_are_unusable(self):
        published = self.world.publish("technical-reason", parent=None)
        self.world.scenario = {"summary": {"final_equity_usdt": "100100.00000000"}}
        with contextlib.redirect_stderr(io.StringIO()):
            technical = entry.precheck(self.world.profile, self.world.market, MARKET_DAY, published["candidate"], None,
                                       WEEK, self.world.output("technical-reason"))["technical"]
        self.assertEqual(technical["activity"]["returns_compound_to_equity"]["code"], "RETURN_SERIES_UNUSABLE")
        self.assertTrue(any(text.startswith("RETURN_COMPOUNDING_MISMATCH") for text in technical["limitations"]))

    def test_precheck_refuses_a_window_over_the_exemption_before_anything_runs(self):
        published = self.world.publish("exposure-window", parent=None)
        for end, allowed in (("2026-01-08T00:00:00Z", True), ("2026-01-08T00:01:00Z", False)):
            with self.subTest(end=end):
                argv = WEEK.copy()
                argv[argv.index("--end") + 1] = end
                trials_before = self.count("trial")
                if allowed:
                    checked = entry.precheck(self.world.profile, self.world.market, MARKET_DAY,
                                             published["candidate"], None, argv, self.world.output("exposure-7d"))
                    self.assertEqual(checked["status"], "passed")
                    self.assertEqual(checked["exposure_exemption"]["trading_days"], precheck.PRECHECK_MAX_DAYS)
                    continue

                def executed(*args, **kwargs):
                    self.fail("a precheck over the exemption must not execute")

                with patch.object(entry, "execute", executed):
                    caught = refused(entry.precheck, self.world.profile, self.world.market, MARKET_DAY,
                                     published["candidate"], None, argv, self.world.output("exposure-long"))
                self.assertEqual(caught.code, "PRECHECK_WINDOW_TOO_LONG")
                self.assertEqual(self.count("trial"), trials_before, "no trial is opened")


@unittest.skipUnless(BINARY, SKIP)
class SealedReplayTests(unittest.TestCase):
    """Root grid points, each consumed by one sealed research replay."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("sealed")
        cls.addClassCleanup(world.close)
        cls.refs, cls.registration_of = [], {}
        for tags in (range(1, 6), range(6, 11), range(11, 14), range(14, 15), range(15, 16), range(16, 18),
                     range(18, 19), range(19, 20), range(20, 21), range(21, 22), range(22, 23),
                     range(23, 26)):
            registration_id, refs = registered_grid(world, [f"g{index}" for index in tags])
            cls.refs += refs
            cls.registration_of.update(dict.fromkeys(refs, registration_id))

    def setUp(self):
        self.world = self.__class__.world
        self.world.scenario = {}

    def run_ref(self, ref: str, **overrides):
        arguments = {"ledger": self.world.profile, "market": self.world.market, "at": MARKET_DAY, "strategy": ref,
                     "runtime": None, "runner_argv": RUNNER_ARGV, "registration": self.registration_of[ref], **overrides}
        return entry.run(**arguments)

    def rows(self, statement: str, params=()) -> list[tuple]:
        return self.world.service.sql(self.world.profile, statement, params)

    def kept(self) -> list[Path]:
        return sorted(self.world.tmp.glob("replay-run-*"))

    def workdir(self, trial_id: int) -> Path:
        """The kept directory holding the trial's start marker."""
        (op_id,), = self.rows("SELECT op_id FROM trial WHERE trial_id = %s", (trial_id,))
        found = [path for path in self.kept() if (path / execution.WORKDIR_MARKER).is_file()
                 and json.loads((path / execution.WORKDIR_MARKER).read_text())["op_id"] == op_id]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_a_research_replay_is_stored_as_a_run_and_its_directory_removed(self):
        before = self.kept()
        stored = self.run_ref(self.refs[0])
        self.assertEqual((stored["purpose"], stored["status"], stored["failure_reasons"]), ("research", "passed", []))
        self.world.publish("after-the-seal", parent=None)  # a later commit does not become the run's (#4968)
        with db.read_as_of(self.world.profile) as conn:
            self.assertNotEqual(db.head_commit(conn), stored["ledger_commit"])
        with db.read_as_of(self.world.profile, stored["ledger_commit"]) as conn:
            self.assertEqual(conn.rows("SELECT status FROM run WHERE trial_id = %s", (stored["trial_id"],)),
                             [("passed",)], "the commit that sealed the run")
        (status, fingerprints), = self.rows("SELECT status, fingerprints FROM run WHERE trial_id = %s",
                                            (stored["trial_id"],))
        self.assertEqual((status, json.loads(fingerprints)), ("passed", {"fills": {"rows": 2, "sha256": "0" * 64}}),
                         "the run row keeps no per-UTC-day hashes")
        capture = execution.read_capture(self.world.conn, stored["trial_id"])
        self.assertEqual(capture["stages"]["fingerprint"], {"state": "exited", "exit_code": 0})
        self.assertEqual(runs.audit_record(capture), {"ran": True, "findings": []})
        # Each fact once: the source is the candidate's, the coverage receipt the start receipt's, the
        # fingerprint the run row's and the reports a working copy; the capture keeps their hashes.
        hashed = ("source/strategy.py", "input-coverage.json", "fingerprint/fingerprint.json", "reports/fills.csv")
        self.assertEqual({path: capture["statuses"][path] for path in hashed}, dict.fromkeys(hashed, "hashed"))
        self.assertEqual(self.rows("SELECT path FROM evidence WHERE bundle = %s ORDER BY path",
                                   (f"trial-{stored['trial_id']}-start",)), [("input-coverage.json",)],
                         "a published candidate's source is not stored again")
        receipt = json.loads(evidence.load_bundle(self.world.conn, f"trial-{stored['trial_id']}-start")["files"][
            "input-coverage.json"])
        self.assertEqual(set(receipt), {"format", "input_identity", "effective_config", "membership", "export_receipts"},
                         "the coverage receipt holds the inputs only; the window is the configuration's")
        self.assertNotIn("exporter_source_sha256", capture["start"]["input_identity"],
                         "the export content hash already names the inputs")
        (revision, report), = self.rows("SELECT product_commit, report FROM run WHERE trial_id = %s",
                                        (stored["trial_id"],))
        self.assertEqual(("product_commit" in json.loads(report), json.loads(report)["activity"]["real_fills"]["count"]),
                         (False, 2))
        self.assertEqual(sealed_runs.load_run(self.world.conn, stored["trial_id"])["sealed"]["product_commit"], revision)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM run_return WHERE trial_id = %s", (stored["trial_id"],)),
                         [(31,)])
        self.assertEqual(self.rows(f"SELECT instrument_id, realized_pnl, {sealed_runs.PRICE_PNL} FROM run_cycle "
                                   "WHERE trial_id = %s", (stored["trial_id"],)),
                         [("AAAUSDT-PERP.BINANCE", metrics.Decimal("9.8"), metrics.Decimal("10"))])
        self.assertEqual(self.rows("SELECT line_id, research_registration_id FROM trial WHERE trial_id = %s",
                                   (stored["trial_id"],)),
                         [(self.world.line["line_id"], self.registration_of[self.refs[0]])])
        self.assertEqual(self.kept(), before)
        self.assertEqual(refused(trials.ingest_run, self.world.conn, stored["trial_id"], self.world.output("removed"),
                                 capture["start"]["input_identity"],
                                 checkout=self.world.checkout).code, "RUN_ALREADY_INGESTED")

    def test_a_sealed_run_keeps_its_daily_exposure_for_the_capital_reading(self):
        """#5612: a run held over bar closes stores each day's mean gross notional, and capital use reads it back."""
        held = ["100.00000000", "104.00000000", "96.50000000"]
        self.world.scenario = {"held_notional": held}
        stored = self.run_ref(self.refs[21])
        self.assertEqual(stored["status"], "passed")
        series = self.rows("SELECT mean_gross_notional FROM run_return WHERE trial_id = %s ORDER BY ts_event_ns",
                           (stored["trial_id"],))
        self.assertEqual([str(mean) for mean, in series[:len(held)]], held, "the runner's gross notional per day")
        self.assertTrue(all(mean == 0 for mean, in series[len(held):]), "flat after the position closed")
        with db.read_as_of(self.world.profile) as conn:
            facts = measures.run_facts(conn, stored["trial_id"])
        derived = measures.derive_measures(facts, wanted=["mean_notional"])["mean_notional"]
        self.assertIsNone(derived["null_reason"])
        self.assertAlmostEqual(derived["value"], sum(map(float, held)) / len(series))

    def ingest(self, trial_id: int, workdir: Path | None = None) -> dict:
        capture = execution.read_capture(self.world.conn, trial_id)
        return trials.ingest_run(self.world.conn, trial_id, workdir or self.workdir(trial_id),
                                 capture["start"]["input_identity"], checkout=self.world.checkout)

    @contextlib.contextmanager
    def keeps_directory(self, note: str = "replay directory kept for diagnosis: "):
        """The replay entry says on stderr which directory it keeps; held back here and checked."""
        with contextlib.redirect_stderr(io.StringIO()) as said:
            yield
        self.assertIn(note, said.getvalue())

    def interrupted_before_ingest(self, ref: str) -> tuple[int, Path]:
        """A research replay whose capture is sealed and whose ingest is interrupted: no run, directory kept."""
        with self.keeps_directory(), patch.object(entry.trials, "ingest_run", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.run_ref(ref)
        (trial_id,), = self.rows("SELECT MAX(trial_id) FROM trial")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM run WHERE trial_id = %s", (trial_id,)), [(0,)])
        return trial_id, self.workdir(trial_id)

    def test_a_research_replay_without_a_market_day_replays_the_registered_one(self):
        stored = self.run_ref(self.refs[12], at=None)
        self.assertEqual(stored["status"], "passed")
        self.assertEqual(self.rows("SELECT CAST(market_day AS CHAR) FROM trial WHERE trial_id = %s",
                                   (stored["trial_id"],)), [(MARKET_DAY,)])

    def test_a_research_replay_without_a_runtime_runs_the_registered_image(self):
        image_ref = self.rows("SELECT image_ref FROM research_registration WHERE registration_id = %s",
                              (self.registration_of[self.refs[18]],))[0][0]
        resolved, resolve = [], registration_seams.current.resolve_runtime

        def recorded(reference):
            resolved.append(reference)
            return resolve(reference)

        with registration_seams.use(resolve_runtime=recorded):
            stored = self.run_ref(self.refs[18], runtime=None)
        self.assertEqual(stored["status"], "passed")
        self.assertEqual(resolved, [image_ref], "a tag that moved since registration is not resolved instead")

    def test_a_kept_directory_must_be_new_and_temporary_before_any_trial(self):
        (trials_before,), = self.rows("SELECT COUNT(*) FROM trial")
        existing = self.world.output("already-there")
        existing.mkdir()
        for output, code in ((existing, "PATH_EXISTS"), (Path.home() / "replay-run-kept", "NOT_TEMPORARY_PATH")):
            with self.subTest(code=code):
                caught = refused(self.run_ref, self.refs[1], output=output)
            self.assertEqual(caught.code, code)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM trial"), [(trials_before,)])
        self.assertFalse((Path.home() / "replay-run-kept").exists())

    def test_a_sealed_replay_names_exactly_one_of_a_registration_and_a_history_line(self):
        revision = {"source": b"", "entry_class": "S", "source_sha256": "e" * 64}
        for registration, history in ((None, None), (1, 1)):
            with self.subTest(registration=registration, history=history):
                caught = refused(entry.seal, self.world.profile, revision, None, {}, list(RUNNER_ARGV), registration,
                                 history=history)
            self.assertEqual(caught.code, "REGISTRATION_REQUIRED")

    def test_a_research_replay_in_an_image_without_a_pair_is_refused_before_any_export(self):
        from tests.runtime.test_pairing import in_image
        before, exports = self.rows("SELECT COUNT(*) FROM trial"), self.world.market.exports
        with in_image(None):
            caught = refused(self.run_ref, self.refs[4])
        self.assertEqual((caught.code, self.rows("SELECT COUNT(*) FROM trial"), self.world.market.exports),
                         ("RUNTIME_UNPAIRED", before, exports))

    def test_a_replay_whose_fingerprint_stage_fails_is_stored_invalid(self):
        self.world.fingerprint = None
        try:
            stored = self.run_ref(self.refs[13])
        finally:
            self.world.fingerprint = DEFAULT_FINGERPRINT
        self.assertEqual((stored["status"], codes(stored["failure_reasons"])), ("invalid", ["FINGERPRINT_FAILED"]))

    def test_a_failed_replay_is_stored_invalid_with_every_reason_and_consumes_its_point(self):
        self.world.scenario = {"native_exit": 2, "summary": {"source_sha256": "0" * 64}}
        stored = self.run_ref(self.refs[1])
        self.assertEqual(stored["status"], "invalid")
        self.assertEqual(sorted(codes(stored["failure_reasons"])), ["NATIVE_EXIT_NONZERO", "SOURCE_MISMATCH"])
        self.assertEqual(self.rows("SELECT report FROM run WHERE trial_id = %s", (stored["trial_id"],)), [(None,)])
        before, exports = self.kept(), self.world.market.exports
        self.assertEqual(refused(self.run_ref, self.refs[1]).code, "GRID_ALREADY_ATTEMPTED")
        outside = self.registration_of[self.refs[5]]
        self.assertEqual(refused(self.run_ref, self.refs[1], registration=outside).code, "SOURCE_MISMATCH")
        with patch.object(entry.lines, "open_line", side_effect=refuse("LINE_ENDED", "closed")):
            self.assertEqual(refused(self.run_ref, self.refs[3]).code, "LINE_ENDED")
        self.assertEqual(self.world.market.exports, exports, "refused before the export")
        self.assertEqual(self.kept(), before, "a refusal before any container leaves no directory")
        # a point consumed while this replay exports is still refused in the write
        taken, real = self.registration_of[self.refs[1]], register.require_grid_point

        def in_write_only(conn, *args, binding):
            return real(conn, *args, binding=binding) if binding else (register.load_registration(conn, taken), None)

        with patch.object(register, "require_grid_point", in_write_only):
            self.assertEqual(refused(self.run_ref, self.refs[1]).code, "GRID_ALREADY_ATTEMPTED")
        self.assertEqual(self.kept(), before)

    def test_the_same_replay_again_takes_up_its_trial_that_never_started(self):
        def in_container(identity, runner_argv, inputs, *_):  # the real probe sees the container's path of the export
            return inspect(identity, runner_argv, {**inputs, "root": "/inputs/market"})

        self.enterContext(registration_seams.use(inspect_runtime=in_container))
        output = self.world.output("lost-answer")
        with patch.object(entry, "execute", side_effect=RuntimeError("the commit's answer was lost")), \
                self.assertRaises(RuntimeError):
            self.run_ref(self.refs[4], output=output)
        shutil.rmtree(output)  # kept: its trial was written
        opened = self.rows("SELECT t.trial_id FROM trial t JOIN candidate c ON c.source_sha256 = t.source_sha256 WHERE "
                           "t.research_registration_id = %s AND CONCAT(c.strategy_id, '@', c.revision) = %s",
                           (self.registration_of[self.refs[4]], self.refs[4]))
        stored = self.run_ref(self.refs[4], output=output)
        self.assertEqual([(stored["trial_id"],)], opened)

    def test_a_research_trial_stopped_before_its_first_stage_record_is_sealed_at_the_next_start(self):
        """#6313: the stop falls inside the trial's commit, or between it and the first stage's record; else the trial
        keeps its grid point for good. A directory whose trial never committed seals nothing."""
        commit, write_json = entry.trials.open_trial, entry._write_json

        def landed(*args, **kwargs):
            commit(*args, **kwargs)
            raise SystemExit(137)

        def unrecorded(path, value):
            if path.name == execution.PROCESS:
                raise SystemExit(137)
            write_json(path, value)
        for name, ref, stop, sealed in (
                ("never-committed", 22, patch.object(db, "write", side_effect=SystemExit(137)), 0),
                ("in-commit", 22, patch.object(entry.trials, "open_trial", landed), 1),
                ("before-record", 23, patch.object(entry, "_write_json", unrecorded), 1)):
            with self.subTest(name):
                kept, (captures,) = self.kept(), self.rows("SELECT COUNT(*) FROM trial_capture")[0]
                with stop, self.assertRaises(SystemExit):
                    self.run_ref(self.refs[ref])
                workdir, = set(self.kept()) - set(kept)
                self.assertFalse((workdir / execution.PROCESS).exists())
                self.assertTrue(watchdog.left(self.world.profile, [workdir]))
                self.assertEqual(self.rows("SELECT COUNT(*) FROM trial_capture"), [(captures + sealed,)])
                if sealed:
                    (trial_id,), = self.rows("SELECT MAX(trial_id) FROM trial")
                    self.assertEqual(execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"], "interrupted")
                    self.assertTrue(register.retryable(self.world.conn, trial_id))

    def test_a_stop_while_a_research_trial_is_committed_is_sealed_before_the_process_ends(self):
        """#6313: an MCP call's --output goes with the call, so no later start could seal the trial from it."""
        commit = entry.trials.open_trial

        def stopped(*args, **kwargs):
            opened = commit(*args, **kwargs)
            signal.raise_signal(signal.SIGTERM)
            return opened
        ran = len(self.world.commands)
        with patch.object(entry.trials, "open_trial", stopped), self.assertRaises(SystemExit) as ended:
            self.run_ref(self.refs[24], output=self.world.output("stopped-in-commit"))
        (trial_id,), = self.rows("SELECT MAX(trial_id) FROM trial")
        self.assertEqual((ended.exception.code, execution.read_capture(self.world.conn, trial_id)["outcome"]["kind"]),
                         (143, "interrupted"))
        self.assertTrue(register.retryable(self.world.conn, trial_id))
        self.assertLessEqual(len(self.world.commands), ran + 1, "no stage ran after the stop")

    def test_inputs_changed_during_the_replay_make_it_invalid(self):
        self.world.scenario = {"tamper_export": True}
        stored = self.run_ref(self.refs[2])
        self.assertEqual(codes(stored["failure_reasons"]), ["INPUTS_CHANGED"])

    def test_inputs_changed_after_their_export_make_the_seal_invalid(self):
        """Ceremony audit A5: a seal does not hash its export again before it runs; one held a while (a history
        test's shared export) is still compared with the bytes as exported."""
        exported = registration_inputs.market_inputs(self.world.market, MARKET_DAY, LINE_WINDOW, {"universe": True},
                                                     None, True, klines=tuple)
        with Path(exported["membership_file"]).open("ab") as file:
            file.write(b"\n")
        try:
            with db.connect(self.world.profile, "reader") as conn:
                revision = strategies.read_candidate(conn, self.refs[20])
            stored = entry.seal(self.world.profile, revision, None, exported, RUNNER_ARGV,
                                self.registration_of[self.refs[20]])
        finally:
            registration_inputs.cleanup(exported)
        self.assertEqual(codes(stored["failure_reasons"]), ["INPUTS_CHANGED"])

    def test_a_kept_directory_is_stored_only_as_it_was_sealed(self):
        with self.keeps_directory(), \
                patch.object(entry.trials, "ingest_run", side_effect=RuntimeError("host lost the ledger")), \
                self.assertRaises(RuntimeError):
            self.run_ref(self.refs[3])
        (trial_id,), = self.rows("SELECT MAX(trial_id) FROM trial")
        workdir = self.workdir(trial_id)
        audit, fills = workdir / "audit" / "audit.json", workdir / "reports" / "fills.csv"
        saved = audit.read_bytes()
        audit.unlink()
        self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "EXECUTION_IDENTITY")
        audit.write_bytes(saved)
        fills.rename(workdir / "fills.csv")
        self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "EXECUTION_IDENTITY")
        (workdir / "fills.csv").rename(workdir / "fills-target.csv")
        fills.symlink_to(workdir / "fills-target.csv")
        self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "EXECUTION_IDENTITY", "a link is no report")
        fills.unlink()
        (workdir / "fills-target.csv").rename(fills)
        self.assertEqual(refused(lambda: self.ingest(trial_id, self.world.tmp)).code, "EXECUTION_IDENTITY",
                         "only the directory marked at the trial's start")
        # The account report is read as a stream, never whole (#6270): each read of it is hashed again.
        account, whole = workdir / "reports" / "account.csv", []
        read, digest, saved = trials.paths.read_regular, trials.paths.digest_regular, account.read_bytes()
        account.write_bytes(saved + saved.splitlines(keepends=True)[-1])
        with patch.object(trials.paths, "digest_regular", lambda path: digest(path) if path != account else (
                hashlib.sha256(saved).hexdigest(), len(saved))):
            self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "EXECUTION_IDENTITY", "changed after its check")
        account.write_bytes(saved)
        with patch.object(trials.paths, "read_regular", lambda path: whole.append(path) or read(path)):
            self.assertEqual(self.ingest(trial_id)["status"], "passed")
        self.assertNotIn(account, whole)
        account.write_bytes(saved + saved.splitlines(keepends=True)[-1])
        with patch.object(trials.paths, "digest_regular", lambda path: digest(path) if path != account else (
                hashlib.sha256(saved).hexdigest(), len(saved))):
            self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "RUN_ALREADY_INGESTED", "as any other change")
        account.write_bytes(saved)
        held = []

        @contextlib.contextmanager
        def room(each, most, label):
            held.append((each, most, label))
            yield 1

        with patch.object(pools, "room", room):
            stored = self.ingest(trial_id)
        self.assertEqual([(most, label) for _, most, label in held], [(1, "the run's ingest")],
                         "replays that end together share their container's memory")
        self.assertGreater(held[0][0], 2**28)
        self.assertEqual((stored["status"], stored["failure_reasons"]), ("passed", []))
        again = self.ingest(trial_id)
        self.assertEqual((again["trial_id"], again["replayed"]), (stored["trial_id"], True))
        precheck_trial = self.rows("SELECT MIN(trial_id) FROM trial WHERE purpose = 'precheck'")[0][0]
        self.assertEqual(refused(lambda: trials.ingest_run(self.world.conn, precheck_trial, workdir, {})).code,
                         "TRIAL_PURPOSE_INVALID")

    def test_ingest_takes_its_verdict_from_the_sealed_capture_only(self):
        # A failed audit, then the kept directory rewritten to look passed: the rewrite is refused.
        self.world.scenario = {"audit_passed": False, "findings": ["order O-2 naked: no stop"]}
        trial_id, workdir = self.interrupted_before_ingest(self.refs[5])
        (workdir / "audit" / "audit.json").write_text(json.dumps({"passed": True, "findings": []}))
        self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "EXECUTION_IDENTITY")
        # Runtime failures and a failed integrity flag the caller never mentions still make the run invalid.
        self.world.scenario = {"summary": {"integrity_passed": False}, "runtime_failures": json.dumps(
            {"stage": "on_bar", "exception_type": "KeyError", "instrument_id": "AAAUSDT"}) + "\n"}
        trial_id, _ = self.interrupted_before_ingest(self.refs[6])
        stored = self.ingest(trial_id)
        self.assertEqual((stored["status"], sorted(codes(stored["failure_reasons"]))),
                         ("invalid", ["RUNNER_INTEGRITY_FAILED", "RUNTIME_FAILURE_RECORDED"]))

    def test_a_capture_refused_for_size_spends_the_point_as_an_invalid_run(self):
        """Ceremony audit C2: a capture still over its limit once bounded is an invalid run with no evidence of it."""
        self.world.scenario = {"audit_passed": False, "findings": ["lookahead"]}
        sealing = trials.ingest_capture_refusal

        def then_another_write(*args, **kwargs):
            found = sealing(*args, **kwargs)
            self.world.publish("after-the-refusal", parent=None)  # a later commit does not become the run's (#4968)
            return found

        with self.keeps_directory("replay directory kept for diagnosis (capture refused for size): "), \
                patch.object(execution, "CAPTURE_LIMIT", 64), \
                patch.object(trials, "ingest_capture_refusal", then_another_write):
            stored = self.run_ref(self.refs[7])
        self.assertEqual((stored["status"], codes(stored["failure_reasons"])), ("invalid", ["EXECUTION_CAPTURE_LIMIT"]))
        with db.read_as_of(self.world.profile) as conn:
            self.assertNotEqual(db.head_commit(conn), stored["ledger_commit"])
        with db.read_as_of(self.world.profile, stored["ledger_commit"]) as conn:
            self.assertEqual(conn.rows("SELECT status FROM run WHERE trial_id = %s", (stored["trial_id"],)),
                             [("invalid",)])
        trial_id = stored["trial_id"]
        self.assertEqual(execution.read_capture(self.world.conn, trial_id)["status"], "missing")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM evidence WHERE bundle LIKE %s", (f"trial-{trial_id}-%",)),
                         self.rows("SELECT COUNT(*) FROM evidence WHERE bundle = %s", (f"trial-{trial_id}-start",)))
        workdir = self.workdir(trial_id)
        recorded = json.loads((workdir / execution.PROCESS).read_text())
        with db.connect(self.world.profile, "writer") as conn:
            self.assertEqual(refused(lambda: execution.seal_capture(
                conn, trial_id, workdir, recorded["stages"], {"kind": "completed", "detail": None})).code,
                "RUN_ALREADY_INGESTED")
        self.assertEqual(refused(lambda: self.ingest(trial_id)).code, "RUN_ALREADY_INGESTED")
        self.assertEqual(refused(lambda: self.run_ref(self.refs[7])).code, "GRID_ALREADY_ATTEMPTED")
        shutil.rmtree(workdir)

    def test_a_killed_replay_whose_capture_is_refused_for_size_is_spent_by_its_watch(self):
        """#5183: the watch stores a capture refused for size as an invalid run, as the replay's own seal does."""
        def watch(*args):
            return lambda: None

        def die(command, stdout, stderr, timeout):
            raise SystemExit(137)
        with self.keeps_directory(), seams.use(watch=watch, run=die), \
                patch.object(entry.execution, "seal_capture", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.run_ref(self.refs[19])
        (trial_id,), = self.rows("SELECT MAX(trial_id) FROM trial")
        workdir = self.workdir(trial_id)
        (workdir / "native.stderr.txt").write_bytes(b"logged before the kill\n" * 8)
        with patch.object(execution, "seal_capture", side_effect=refuse("EXECUTION_IDENTITY", "another refusal")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(watchdog.watch(self.world.profile, trial_id, workdir, [], False, io.BytesIO(b"")))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM run WHERE trial_id = %s", (trial_id,)), [(0,)],
                         "only a capture over its limit spends the trial")
        with patch.object(execution, "CAPTURE_LIMIT", 64), contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertFalse(watchdog.watch(self.world.profile, trial_id, workdir, [], False, io.BytesIO(b"")))
        self.assertIn("EXECUTION_CAPTURE_LIMIT", said.getvalue())
        (status, reasons), = self.rows("SELECT status, failure_reasons FROM run WHERE trial_id = %s", (trial_id,))
        self.assertEqual((status, codes(db.json_column(reasons))), ("invalid", ["EXECUTION_CAPTURE_LIMIT"]))

    def test_what_the_runner_wrote_but_the_report_cannot_read_makes_the_run_invalid(self):
        cases = [({"summary": {"market_day": "z" * 32}}, "COVERAGE_MISMATCH"),
                 ({"corrupt_exposures": True}, "REPORT_UNREADABLE"),
                 ({"summary": {"final_equity_usdt": None}}, "SUMMARY_INCOMPLETE"),
                 ({"summary": {"period_start_utc": "the first of January"}}, "METRICS_UNREADABLE"),
                 # the summary's bars are not the effective configuration's execution bars
                 ({"summary": {"data_interval_minutes": 5}}, "CONFIG_MISMATCH"),
                 # the summary's hash is not the hash of the start receipt's configuration
                 ({"summary": {"effective_config_sha256": "0" * 64}}, "CONFIG_MISMATCH")]
        for (scenario, code), ref in zip(cases, [*self.refs[8:12], self.refs[14], self.refs[15]], strict=True):
            self.world.scenario = scenario
            with self.subTest(code=code):
                stored = self.run_ref(ref)
                self.assertEqual((stored["status"], codes(stored["failure_reasons"])), ("invalid", [code]))
                self.assertEqual(refused(lambda: self.run_ref(ref)).code, "GRID_ALREADY_ATTEMPTED")

    def test_ingest_takes_the_configuration_hash_from_the_sealed_receipt_not_from_the_probe(self):
        def misreporting(identity, runner_argv, inputs, *_):
            found = inspect(identity, runner_argv, inputs)
            # the runner hashes the configuration itself and writes that into its summary
            self.world.scenario = {"summary": {"effective_config_sha256": found["effective_config_sha256"]}}
            return {**found, "effective_config_sha256": "0" * 64}
        with registration_seams.use(inspect_runtime=misreporting):
            stored = self.run_ref(self.refs[16])
        self.assertEqual((stored["status"], stored["failure_reasons"]), ("passed", []))

    def test_a_timeout_stops_the_container_of_its_stage_and_is_refused(self):
        def slow(command, stdout, stderr, timeout):
            raise subprocess.TimeoutExpired(command, timeout)
        with tempfile.TemporaryDirectory() as workdir, seams.use(run=slow):
            caught = refused(entry._stage, ["run"], "reconcile-native", Path(workdir), "native", 60.0, 60.0)
        self.assertEqual((caught.code, caught.write_status), ("REPLAY_TIMEOUT", "not_written"))

    def test_a_ledger_restart_while_the_containers_run_still_seals_and_stores_the_run(self):
        run, root = seams.current.run, self.world.service.service_root

        def restarted(command, stdout, stderr, timeout):
            if len(self.world.commands) == 1:  # the native stage
                server.stop_service(root)
                server.start_service(root)
            return run(command, stdout, stderr, timeout)

        def reconnect():
            self.world.conn.close()
            self.world.conn = db.connect(self.world.profile, "writer")
        self.addCleanup(reconnect)
        self.world.commands.clear()
        with seams.use(run=restarted):
            stored = self.run_ref(self.refs[17])
        self.assertEqual((stored["status"], stored["failure_reasons"]), ("passed", []))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM evidence_bundle WHERE bundle = %s",
                                   (f"trial-{stored['trial_id']}-capture",)), [(1,)])


class StageLogTests(unittest.TestCase):
    def written(self, name: str, chunks) -> bytes:
        root = tempdir(self.addCleanup)
        log = entry.StageLog(root / name)
        for chunk in chunks:
            log.write(chunk)
        log.close()
        return (root / name).read_bytes()

    def test_a_long_stage_log_keeps_its_first_and_last_lines_and_says_what_it_left_out(self):
        lines = [b"first failure\n", *(f"[ERROR] Python on_bar failed: bar {index}\n".encode() for index in range(60_000)),
                 b"verdict line\n"]
        whole = b"".join(lines)
        with patch.object(entry, "LOG_HEAD", 4096), patch.object(entry, "LOG_TAIL", 1024):
            kept = self.written("native.stderr.txt", (whole[start:start + 777] for start in range(0, len(whole), 777)))
        found = kept.splitlines(keepends=True)
        note = next(line for line in found if line.startswith(b"[replay entry: "))
        head, tail = found[:found.index(note)], found[found.index(note) + 1:]
        self.assertEqual(head, lines[:len(head)])
        self.assertEqual(tail, lines[len(lines) - len(tail):])
        self.assertLessEqual(len(b"".join(head)), 4096)
        self.assertLessEqual(len(b"".join(tail)), 1024)
        self.assertGreater(len(b"".join(head)), 4096 - 64)  # whole lines up to the bound, not fewer
        self.assertGreater(len(b"".join(tail)), 1024 - 64)
        omitted = lines[len(head):len(lines) - len(tail)]
        self.assertEqual(note, f"[replay entry: {len(b''.join(omitted))} bytes in {len(omitted)} lines left out of "
                               "this log]\n".encode())

    def test_a_log_within_the_bound_is_kept_whole(self):
        with patch.object(entry, "LOG_HEAD", 4096), patch.object(entry, "LOG_TAIL", 1024):
            whole = b"x" * 3000 + b"\n" + b"y" * 2000 + b"\n"
            self.assertEqual(self.written("audit.stdout.txt", [whole[:10], whole[10:]]), whole)
        self.assertEqual(self.written("audit.stdout.txt", [b"short\n"]), b"short\n")

    def test_a_container_output_reaches_the_log_bounded_as_it_is_written(self):
        root = tempdir(self.addCleanup)
        out, err = entry.StageLog(root / "out.txt"), entry.StageLog(root / "err.txt")
        script = "import sys\nfor i in range(200_000): print(f'[WARN] skipped fill {i}')\nprint('to stderr', file=sys.stderr)"
        with patch.object(entry, "LOG_HEAD", 4096), patch.object(entry, "LOG_TAIL", 1024):
            code = seams.DEFAULT.run([sys.executable, "-c", script], out, err, 60)
            self.assertLess(out.stream.tell(), 4096 + 1024 + 256)  # nothing beyond the bound was written
            out.close()
            err.close()
        kept = (root / "out.txt").read_bytes().splitlines()
        self.assertEqual((code, kept[0], kept[-1]), (0, b"[WARN] skipped fill 0", b"[WARN] skipped fill 199999"))
        self.assertTrue(any(line.startswith(b"[replay entry: ") for line in kept))
        self.assertEqual((root / "err.txt").read_bytes(), b"to stderr\n")

    def test_a_stage_relays_its_start_end_and_engine_progress_to_stderr(self):
        """MCP's task_status tails `replay run`'s stderr: it answered no progress for a whole replay."""
        root = tempdir(self.addCleanup)
        script = ("import sys\nprint('[WARN] noise', file=sys.stderr)\nsys.stderr.write('{\"progress\": {\"sim_')\n"
                  "sys.stderr.flush()\nprint('time\": \"2024-03-01\"}}', file=sys.stderr)")
        with patch("sys.stderr", new=io.StringIO()) as relayed:
            self.assertEqual(entry._stage([sys.executable, "-c", script], "replay-t-native", root, "native", 20, None), 0)
        self.assertEqual(relayed.getvalue().splitlines(), ["replay-t-native: started",
                                                           'replay-t-native: {"progress": {"sim_time": "2024-03-01"}}',
                                                           "replay-t-native: exited 0"])
        self.assertIn("[WARN] noise", (root / "native.stderr.txt").read_text())

    def test_a_failed_log_write_is_raised_after_the_container_ended(self):
        """#3545: the copy ended with its write, the pipe filled and the container never did."""
        class Full:
            def write(self, data):
                raise OSError(28, "No space left on device")

        script = "import sys\nsys.stdout.write('x' * 4_000_000)"
        for sinks in ((Full(), io.BytesIO()), (Full(), Full())):
            with self.assertRaisesRegex(OSError, "No space left"):  # 20 s: a failed write must not reach the timeout
                seams.DEFAULT.run([sys.executable, "-c", script], *sinks, 20)

    def test_a_stage_ends_127_only_when_its_client_cannot_start(self):
        """#3656: a log that could not be written was sealed as the container's exit code 127."""
        root = tempdir(self.addCleanup)
        self.assertEqual(entry._stage([str(root / "no-docker")], "c", root, "native", None, None), 127)
        self.assertIn("no-docker", (root / "native.stderr.txt").read_text())
        write = entry.StageLog.write

        def full(log, data):
            if log.stream.name.endswith("stdout.txt"):
                raise OSError(28, "No space left on device")
            write(log, data)
        with patch.object(entry.StageLog, "write", full), self.assertRaisesRegex(OSError, "No space left"):
            entry._stage([sys.executable, "-c", "print('x')"], "c", root, "native", 20, None)
