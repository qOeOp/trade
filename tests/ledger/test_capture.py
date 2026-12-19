"""Execution captures: sealing what a working directory holds, the bounds on its logs and audit result, the
capacity refusal, and coverage at ingest read only from the original capture."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ledger import coverage, db, evidence, execution, problems, strategies, trials
from registration import reproduction
from shared.errors import Refusal
from tests.ledger import dolt
from tests.ledger.dolt import ACCOUNT, BINARY, IDENTITY, MARKET_DAY, RUNTIME, SKIP, SYMBOLS, Service, sha, source
from tests.helpers import refused


EXITED = {"native": {"state": "exited", "exit_code": 0}, "audit": None}
DONE = {"kind": "completed", "detail": None}
ARGV = ["--start", "2026-01-01"]
CONFIG = {"runtime_contract": IDENTITY["runtime_contract"], "start": "2026-01-01T00:00:00Z",
          "trade_start": "2026-01-02T00:00:00Z", "end": "2026-02-01T00:00:00Z", "symbols": SYMBOLS,
          "account": ACCOUNT}


def coverage_receipt(**identity) -> dict:
    """A coverage receipt whose export receipts cover each symbol; `identity` overrides input_identity keys."""
    symbols = identity.get("symbols", SYMBOLS)
    return json.loads(dolt.coverage(effective_config=CONFIG, receipts={
        symbol: {"pieces": [{"instrument_id": symbol}]} for symbol in symbols}, **identity))


COVERAGE = json.dumps(coverage_receipt()).encode()


def native_summary(**changes) -> dict:
    summary = {"input_start_utc": "2026-01-01T00:00:00Z", "period_end_utc": "2026-02-01T00:00:00Z",
               "market_day": MARKET_DAY,
               "per_coin": [{"instrument": symbol, "counts": {"last": 1}} for symbol in SYMBOLS]}
    summary.update(changes)
    return summary


def process(workdir: Path, trial_id: int, stages: dict) -> None:
    """The process record the replay entry writes: the stage facts and one command per started stage."""
    commands = {name: ["docker", "run", "image", "-m", name, *(ARGV if name == "native" else [])]
                for name, stage in stages.items() if stage is not None}
    (workdir / execution.PROCESS).write_text(json.dumps({"trial_id": trial_id, "stages": stages,
                                                         "commands": commands}))


class LedgerCase(unittest.TestCase):
    """A throwaway ledger with one published source, and trials opened on it."""

    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("capture")
        cls.data = source("prechecked")
        strategies.publish_candidate(cls.profile, cls.data, "pre", "Fixture", "a precheck source")

    def setUp(self):
        self.conn = db.connect(self.profile, "writer")
        self.addCleanup(self.conn.close)

    def seq(self) -> int:
        return self.service.sql(self.profile, "SELECT seq FROM ledger_head")[0][0]

    def workdir(self, files: dict[str, bytes]) -> Path:
        root = Path(tempfile.mkdtemp(prefix="capture-", dir=self.service.root))
        for name, data in {"source/strategy.py": self.data, problems.COVERAGE: COVERAGE, **files}.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(data)
        return root

    def trial(self, workdir: Path, purpose: str = "explore") -> int:
        return trials.open_trial(self.conn, purpose, sha(self.data), RUNTIME, COVERAGE, dolt.window(),
                                 {"argv": ARGV, "workdir": str(workdir), "source_bytes": self.data})["trial_id"]

    def seal(self, trial_id: int, workdir: Path, stages: dict = EXITED, outcome: dict = DONE) -> dict:
        process(workdir, trial_id, stages)
        return execution.seal_capture(self.conn, trial_id, workdir, stages, outcome)

    def refused(self, call) -> str:
        seq = self.seq()
        caught = refused(call)
        self.assertEqual(self.seq(), seq, "a refused call writes nothing")
        return caught.code


@unittest.skipUnless(BINARY, SKIP)
class CaptureTests(LedgerCase):
    def test_a_capture_seals_the_bytes_that_exist_and_reads_them_back(self):
        workdir = self.workdir({"native.stdout.txt": b"ran\n", "native.stderr.txt": b""})
        trial_id = self.trial(workdir)
        sealed = self.seal(trial_id, workdir)
        read = execution.read_capture(self.conn, trial_id)
        self.assertEqual(read["status"], "captured")
        self.assertEqual((read["statuses"]["native.stdout.txt"], read["statuses"]["native.stderr.txt"],
                          read["statuses"]["reports/summary.json"], read["statuses"]["audit/audit.json"]),
                         ("captured", "captured_empty", "missing", "not_started"))
        self.assertEqual((read["files"]["native.stdout.txt"], read["stages"], read["outcome"]),
                         (b"ran\n", {**EXITED, "fingerprint": None}, DONE))
        again = execution.seal_capture(self.conn, trial_id, workdir, EXITED, DONE)
        self.assertEqual((again["replayed"], again["files"]), (True, sealed["files"]))
        self.assertEqual(sealed["files"], {"native.stdout.txt": sha(b"ran\n")})
        (workdir / "native.stdout.txt").write_bytes(b"rewritten later\n")
        self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, trial_id, workdir, EXITED, DONE)),
                         "BUNDLE_EXISTS")

    def test_a_clean_capture_hashes_the_native_log_and_a_failed_one_keeps_it(self):
        """A replay gives a clean capture's native log back; a failed or interrupted one's may not recur (#5608)."""
        clean = {stage: {"state": "exited", "exit_code": 0} for stage in execution.STAGES}
        for stages, outcome, status in ((clean, DONE, "hashed"), ({**clean, "fingerprint": {"state": "exited",
                                                                                             "exit_code": 1}},
                                                                   DONE, "captured"),
                                        (clean, {"kind": "interrupted", "detail": "stopped"}, "captured")):
            with self.subTest(stages=stages, outcome=outcome):
                workdir = self.workdir({"native.stdout.txt": b"ran\n"})
                trial_id = self.trial(workdir)
                self.seal(trial_id, workdir, stages, outcome)
                read = execution.read_capture(self.conn, trial_id)
                self.assertEqual((read["statuses"]["native.stdout.txt"], read["listed"]["native.stdout.txt"]["sha256"],
                                  "native.stdout.txt" in read["files"]), (status, sha(b"ran\n"), status == "captured"))

    def test_a_capture_sealed_without_table_hashes_is_no_replay_of_one_with_them(self):
        workdir = self.workdir({"native.stdout.txt": b"ran\n", problems.FINGERPRINT_RESULT: b'{"fills": "a"}'})
        trial_id = self.trial(workdir)
        self.seal(trial_id, workdir)
        self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, trial_id, workdir, EXITED, DONE,
                                                                     table_hashes=True)), "BUNDLE_EXISTS")

    def test_a_batched_read_refuses_only_the_trial_whose_stored_bytes_fail_their_hash(self):
        kept, broken = (self.workdir({"native.stdout.txt": text}) for text in (b"kept\n", b"broken\n"))
        kept_id, broken_id = self.trial(kept), self.trial(broken)
        self.seal(kept_id, kept)
        self.seal(broken_id, broken)
        admin = self.service.admin(self.profile)
        try:
            with admin.cursor() as cursor:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
                cursor.execute("UPDATE evidence_content SET content = %s WHERE sha256 = %s",
                               (b"rewritten\n", sha(b"broken\n")))
                cursor.execute("CALL DOLT_COMMIT('-a', '-m', 'tamper: stored bytes')")
        finally:
            admin.close()
        read = execution.read_captures(self.conn, [kept_id, broken_id])
        self.assertEqual(read[kept_id], execution.read_capture(self.conn, kept_id))
        self.assertIsInstance(read[broken_id], Refusal)
        self.assertEqual((read[broken_id].code, self.refused(lambda: execution.read_capture(self.conn, broken_id))),
                         ("LEDGER_CORRUPT", "LEDGER_CORRUPT"))

    def test_a_listing_read_reads_only_the_bytes_an_availability_reading_needs(self):
        """E3: the start receipt, the runtime failures and the audit result; every other captured file by its
        stored hash. The bytes it reads are still hash checked."""
        failures = json.dumps({"stage": "load", "code": "X"}).encode() + b"\n"
        kept, broken = (self.workdir({"native.stdout.txt": b"ran\n", problems.RUNTIME_ERRORS: failures + extra})
                        for extra in (b"", b"\n"))
        kept_id, broken_id = self.trial(kept), self.trial(broken)
        self.seal(kept_id, kept)
        self.seal(broken_id, broken)
        admin = self.service.admin(self.profile)
        try:
            with admin.cursor() as cursor:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
                cursor.execute("UPDATE evidence_content SET content = %s WHERE sha256 = %s",
                               (b"tampered after the seal\n", sha(failures + b"\n")))
                cursor.execute("CALL DOLT_COMMIT('-a', '-m', 'tamper: stored bytes')")
        finally:
            admin.close()
        read = execution.read_captures(self.conn, [kept_id, broken_id], listing=True)
        self.assertEqual((read[broken_id].code), "LEDGER_CORRUPT", "a file a listing reads is read with its bytes or refused")
        full, listed = execution.read_capture(self.conn, kept_id), read[kept_id]
        self.assertEqual(set(listed["files"]), {problems.RUNTIME_ERRORS})
        self.assertEqual(listed["listed"]["native.stdout.txt"], {"status": "captured", "sha256": sha(b"ran\n")})
        for key in ("status", "stages", "outcome", "statuses", "runtime_failures", "start", "input_coverage",
                    "input_coverage_bytes", "table_hashes"):
            self.assertEqual(listed[key], full[key], key)

    def test_a_reproduction_check_reads_only_the_listed_bytes_and_a_content_read_still_refuses(self):
        exited = {stage: {"state": "exited", "exit_code": 0} for stage in execution.STAGES}
        sealed = []
        for purpose, output in (("precheck", b"anchor warned\n"), ("explore", b"explore warned\n")):
            workdir = self.workdir({problems.AUDIT_RESULT: b'{"passed": true}',
                                    problems.FINGERPRINT_RESULT: b'{"fills": 1}', "native.stderr.txt": output})
            sealed.append(self.trial(workdir, purpose))
            self.seal(sealed[-1], workdir, exited)
        anchor, explore = sealed
        self.assertTrue(reproduction.matcher(self.conn)(explore, anchor))
        admin = self.service.admin(self.profile)
        try:
            with admin.cursor() as cursor:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
                cursor.execute("UPDATE evidence_content SET content = %s WHERE sha256 = %s",
                               (b"rewritten anchor\n", sha(b"anchor warned\n")))
                cursor.execute("CALL DOLT_COMMIT('-a', '-m', 'tamper: stored bytes')")
        finally:
            admin.close()
        self.assertTrue(reproduction.matcher(self.conn)(explore, anchor), "a file matches does not use is not read")
        self.assertEqual(self.refused(lambda: execution.read_capture(self.conn, anchor)), "LEDGER_CORRUPT")
        admin = self.service.admin(self.profile)
        try:
            with admin.cursor() as cursor:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
                cursor.execute("UPDATE evidence_content SET content = %s WHERE sha256 = %s",
                               (b'{"passed": false}', sha(b'{"passed": true}')))
                cursor.execute("CALL DOLT_COMMIT('-a', '-m', 'tamper: audit bytes')")
        finally:
            admin.close()
        self.assertEqual(self.refused(lambda: reproduction.matcher(self.conn)(explore, anchor)), "LEDGER_CORRUPT")

    def test_the_source_and_the_coverage_receipt_are_stored_once_and_the_capture_hashes_them(self):
        workdir = self.workdir({"native.stdout.txt": b"ran\n"})
        trial_id = self.trial(workdir)
        self.seal(trial_id, workdir)
        read = execution.read_capture(self.conn, trial_id)
        self.assertEqual({path: (read["statuses"][path], read["listed"][path]["sha256"])
                          for path in (execution.CAPTURED_SOURCE, problems.COVERAGE)},
                         {execution.CAPTURED_SOURCE: ("hashed", sha(self.data)),
                          problems.COVERAGE: ("hashed", sha(COVERAGE))})
        self.assertEqual((problems.COVERAGE in read["files"], read["input_coverage_bytes"]), (False, COVERAGE))
        self.assertNotIn(execution.SOURCE, evidence.load_bundle(self.conn, f"trial-{trial_id}-start")["files"],
                         "a published source is the candidate's")
        self.assertEqual(self.service.sql(self.profile, "SELECT path, status, sha256, length FROM trial_file WHERE "
                                                        "trial_id = %s AND path = %s", (trial_id, problems.COVERAGE)),
                         [(problems.COVERAGE, "hashed", sha(COVERAGE), len(COVERAGE))])
        draft = source("unpublished draft")
        drafted = self.workdir({execution.CAPTURED_SOURCE: draft})
        draft_id = trials.open_trial(self.conn, "explore", sha(draft), RUNTIME, COVERAGE, dolt.window(),
                                     {"argv": ARGV, "workdir": str(drafted), "source_bytes": draft})["trial_id"]
        start = evidence.load_bundle(self.conn, f"trial-{draft_id}-start")["files"]
        self.assertEqual(start[execution.SOURCE], draft, "an unpublished source is kept by its start receipt")
        (drafted / execution.CAPTURED_SOURCE).write_bytes(self.data)  # the container read another source
        self.seal(draft_id, drafted)
        self.assertEqual(self.refused(lambda: execution.read_capture(self.conn, draft_id)), "EXECUTION_IDENTITY")

    def test_a_capture_needs_a_start_receipt_and_asserts_well_formed_stages(self):
        workdir = self.workdir({})
        self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, 9999, workdir, EXITED, DONE)),
                         "EXECUTION_START_MISSING")
        trial_id = self.trial(workdir)
        for stages, outcome in (({"native": {"state": "started", "exit_code": 0}, "audit": None}, DONE),
                                ({"native": {"state": "exited", "exit_code": None}, "audit": None}, DONE),
                                ({**EXITED, "fingerprint": {"state": "not_available", "exit_code": None}}, DONE),
                                (EXITED, {"kind": "crashed"})):
            with self.subTest(stages=stages, outcome=outcome), self.assertRaises(AssertionError):
                execution.seal_capture(self.conn, trial_id, workdir, stages, outcome)  # a defect (ceremony audit C4)

    def test_a_capture_is_sealed_only_from_the_directory_its_trial_started_in(self):
        started = self.workdir({"native.stdout.txt": b"ran\n"})
        trial_id = self.trial(started)
        other = self.workdir({"native.stdout.txt": b"ran\n"})
        process(other, trial_id, EXITED)
        self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, trial_id, other, EXITED, DONE)),
                         "EXECUTION_IDENTITY")
        marker = json.loads((started / execution.WORKDIR_MARKER).read_bytes())
        (other / execution.WORKDIR_MARKER).write_text(json.dumps({**marker, "op_id": "trial:another-start"}))
        self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, trial_id, other, EXITED, DONE)),
                         "EXECUTION_IDENTITY")
        self.assertEqual(execution.read_capture(self.conn, trial_id)["status"], "missing")
        self.seal(trial_id, started)
        self.assertEqual(execution.read_capture(self.conn, trial_id)["status"], "captured")

    def test_the_stages_are_asserted_to_be_the_process_record_and_its_command_the_start_argv(self):
        workdir = self.workdir({"native.stdout.txt": b"failed\n"})
        trial_id = self.trial(workdir)
        failed = {"native": {"state": "exited", "exit_code": 1}, "audit": None}
        process(workdir, trial_id, failed)
        chosen = {"native": {"state": "exited", "exit_code": 0}, "audit": None}
        with self.assertRaises(AssertionError):
            execution.seal_capture(self.conn, trial_id, workdir, chosen, DONE)
        record = json.loads((workdir / execution.PROCESS).read_text())
        record["commands"]["native"] = ["docker", "run", "image", "-m", "native", "--start", "2025-01-01"]
        (workdir / execution.PROCESS).write_text(json.dumps(record))
        with self.assertRaises(AssertionError):
            execution.seal_capture(self.conn, trial_id, workdir, failed, DONE)
        self.assertEqual(execution.read_capture(self.conn, trial_id)["status"], "missing")

    def test_the_sealed_coverage_receipt_is_the_start_receipts(self):
        for receipt in (json.dumps(coverage_receipt(), indent=1).encode(),
                        json.dumps(coverage_receipt(export_content_sha256="0" * 64)).encode()):
            workdir = self.workdir({})
            trial_id = self.trial(workdir)
            (workdir / problems.COVERAGE).write_bytes(receipt)
            process(workdir, trial_id, EXITED)
            with self.subTest(receipt=receipt[:40]):
                self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, trial_id, workdir, EXITED,
                                                                             DONE)), "COVERAGE_MISMATCH")

    def test_an_interrupted_replay_is_sealed_as_interrupted_with_what_it_left(self):
        workdir = self.workdir({"native.stdout.txt": b"half\n"})
        trial_id = self.trial(workdir)
        started = {"native": {"state": "started", "exit_code": None}, "audit": None}
        self.seal(trial_id, workdir, started, {"kind": "interrupted", "detail": "SIGINT"})
        read = execution.read_capture(self.conn, trial_id)
        self.assertEqual((read["outcome"]["kind"], read["stages"]["native"]["state"]), ("interrupted", "started"))

    def test_a_precheck_keeps_every_report_a_run_hashes_them_and_an_oversized_capture_writes_nothing(self):
        reports = {"reports/orders.csv": b"client_order_id\nO-1\n", "reports/summary.json": b"{}"}
        explored = self.workdir(reports)
        explore_id = self.trial(explored)
        self.seal(explore_id, explored)
        read = execution.read_capture(self.conn, explore_id)
        self.assertNotIn("reports/orders.csv", read["files"])
        self.assertEqual((read["statuses"]["reports/orders.csv"], read["listed"]["reports/orders.csv"]["sha256"],
                          read["statuses"]["reports/fills.csv"]),
                         ("hashed", sha(reports["reports/orders.csv"]), "missing"))
        prechecked = self.workdir(reports)
        precheck_id = self.trial(prechecked, "precheck")
        self.seal(precheck_id, prechecked)
        self.assertEqual(execution.read_capture(self.conn, precheck_id)["files"]["reports/orders.csv"],
                         reports["reports/orders.csv"])
        oversized = self.workdir({"native.stdout.txt": b"x" * 400})
        oversized_id = self.trial(oversized)
        process(oversized, oversized_id, EXITED)
        with patch.object(execution, "CAPTURE_LIMIT", 32), patch.object(execution, "LOG_LIMIT", 300):
            self.assertEqual(self.refused(lambda: execution.seal_capture(self.conn, oversized_id, oversized, EXITED,
                                                                         DONE)), "EXECUTION_CAPTURE_LIMIT")
        self.assertEqual(execution.read_capture(self.conn, oversized_id)["status"], "missing")
        self.assertEqual((oversized / "native.stdout.txt").read_bytes(), b"x" * 400)  # a refusal cuts nothing


    def test_a_sealed_capture_stores_an_oversized_log_and_audit_bounded_as_its_directory_then_holds_them(self):
        log = b"x" * 1000
        audit = json.dumps({"passed": False, "findings": ["one", "two", "three"]}).encode()
        workdir = self.workdir({"native.stdout.txt": log, problems.AUDIT_RESULT: audit})
        trial_id = self.trial(workdir)
        with patch.object(execution, "LOG_LIMIT", 300), patch.object(execution, "FINDINGS_KEPT", 2):
            audited = {**EXITED, "audit": {"state": "exited", "exit_code": 0}}
            self.seal(trial_id, workdir, audited)
            self.seal(trial_id, workdir, audited)  # the same capture again: its directory now holds the bounded bytes
        read = execution.read_capture(self.conn, trial_id)
        for name in ("native.stdout.txt", problems.AUDIT_RESULT):
            self.assertEqual(read["files"][name], (workdir / name).read_bytes())
        self.assertIn(f"sha256 {sha(log)}".encode(), read["files"]["native.stdout.txt"])
        self.assertEqual(json.loads(read["files"][problems.AUDIT_RESULT])["findings_total"], 3)
        verified = trials._verified_files(read, trial_id, workdir)  # ingest takes the directory as it was sealed
        self.assertEqual({name: verified[name] for name in read["files"]}, read["files"])
        self.assertEqual((workdir / "native.stdout.txt.full").read_bytes(), log)  # the original stays beside it

class BoundedTests(unittest.TestCase):
    """Ceremony audit C2: an oversized log keeps its head and tail, an oversized audit result its first findings."""

    def test_a_log_over_its_limit_keeps_its_head_and_tail_and_names_what_it_left_out(self):
        data = b"h" * 300 + b"m" * 1000 + b"t" * 300
        with patch.object(execution, "LOG_LIMIT", 400):
            kept = execution._bounded("native.stderr.txt", data)
            self.assertEqual(execution._bounded("native.stderr.txt", kept), kept)  # bounding again keeps it
            self.assertEqual(execution._bounded("native.stderr.txt", data[:400]), data[:400])
            self.assertEqual(execution._bounded(problems.SUMMARY, data), data)  # only logs are cut
        self.assertLessEqual(len(kept), 400)
        head, marker, tail = kept.partition(b"\n[... ")
        self.assertTrue(head and set(head) == {ord("h")} and tail.endswith(b"t" * 100))
        left = len(data) - len(head) - len(tail.partition(b" ...]\n")[2])
        self.assertIn(f"{left} bytes left out of {len(data)} bytes, sha256 {sha(data)} ...]".encode(), tail)

    def test_an_audit_result_over_its_findings_keeps_the_first_and_their_total(self):
        audit = {"passed": False, "findings": [f"finding {n}" for n in range(5)]}
        data = json.dumps(audit).encode()
        with patch.object(execution, "FINDINGS_KEPT", 2):
            bounded = execution._bounded(problems.AUDIT_RESULT, data)
            self.assertEqual(execution._bounded(problems.AUDIT_RESULT, bounded), bounded)
            kept = json.loads(bounded)
            self.assertEqual(execution._bounded(problems.AUDIT_RESULT, b"not json"), b"not json")
        self.assertEqual(kept, {"passed": False, "findings": ["finding 0", "finding 1"], "findings_total": 5,
                                "truncated_from": f"{len(data)} bytes, sha256 {sha(data)}"})
        with patch.object(execution, "FINDINGS_KEPT", 5):
            self.assertEqual(execution._bounded(problems.AUDIT_RESULT, data), data)


class VerifyCoverageTests(unittest.TestCase):
    def test_the_receipt_and_summary_must_agree(self):
        unreceipted = coverage_receipt()
        del unreceipted["export_receipts"][SYMBOLS[1]]
        cases = [({**coverage_receipt(), "format": "v0"}, native_summary(), "COVERAGE_RECEIPT_INVALID"),
                 (unreceipted, native_summary(), "COVERAGE_RECEIPT_INVALID"),
                 (coverage_receipt(), native_summary(per_coin=native_summary()["per_coin"][:1]),
                  "COVERAGE_MISMATCH"),
                 (coverage_receipt(), native_summary(market_day="n" * 32), "COVERAGE_MISMATCH"),
                 (coverage_receipt(), native_summary(input_start_utc="2026-01-02T00:00:00Z"),
                  "COVERAGE_MISMATCH")]
        for receipt, summary, code in cases:
            with self.subTest(code=code):
                caught = refused(coverage.verify_coverage, receipt, summary)
            self.assertEqual(caught.code, code)

    def test_ingest_reads_the_settlement_closes_the_auditor_rebuilt(self):
        """Ceremony audit C3: the closes in the window, as the receipt holds them and as engine.lifecycle_events
        rebuilds them natively in the auditor (which also checks them); outside the window or a status, none."""
        def at(text):
            return int(datetime.fromisoformat(text).timestamp() * 1_000_000_000)

        def close(instrument, when):
            return {"type": "InstrumentClose", "instrument_id": instrument, "close_price": "105",
                    "close_type": "CONTRACT_EXPIRED", "ts_event": at(when), "ts_init": at(when)}
        status = {"type": "InstrumentStatus", "instrument_id": SYMBOLS[0], "action": "CLOSE",
                  "ts_event": at("2026-01-20T00:00:00+00:00"), "ts_init": at("2026-01-20T00:00:00+00:00"),
                  "reason": None, "trading_event": None, "is_trading": None, "is_quoting": None,
                  "is_short_sell_restricted": None}
        episodes = {SYMBOLS[0]: [status, close(SYMBOLS[0], "2026-01-20T00:00:00+00:00")],
                    SYMBOLS[1]: [close(SYMBOLS[1], "2026-01-10T00:00:00+00:00"),
                                 close(SYMBOLS[1], "2026-02-01T00:00:00+00:00")]}  # the window's end: outside
        counts = {symbol: {"instrument_status": sum(event["type"] == "InstrumentStatus" for event in events),
                           "instrument_close": sum(event["type"] == "InstrumentClose"
                                                   and event["ts_event"] < at("2026-02-01T00:00:00+00:00")
                                                   for event in events)} for symbol, events in episodes.items()}
        receipt = json.loads(dolt.coverage(effective_config=CONFIG, lifecycle_bundle="lifecycle-x", receipts={
            symbol: {"pieces": [{"instrument_id": symbol, "counts": counts[symbol], "episode": {
                "instrument_id": symbol, "events": events, "sources": ["notice.txt"]}}]}
            for symbol, events in episodes.items()}))
        summary = native_summary(per_coin=[{"instrument": symbol, "counts": counts[symbol]} for symbol in SYMBOLS])
        read = coverage.verify_coverage(receipt, summary)
        self.assertEqual([(event["instrument_id"], event["ts_event"]) for event in read],
                         [(SYMBOLS[1], at("2026-01-10T00:00:00+00:00")), (SYMBOLS[0], at("2026-01-20T00:00:00+00:00"))])
        from engine.load import lifecycle_events
        rebuilt = [{key: event[key] for key in ("type", "instrument_id", "ts_event", "close_price")}
                   for event in lifecycle_events(receipt, summary) if event["type"] == "InstrumentClose"]
        self.assertEqual(list(read), rebuilt)

    def test_without_a_lifecycle_bundle_ingest_reads_no_listed_episode(self):
        """As engine.lifecycle_events: with no lifecycle bundle, a listed (not derived) piece's episode is not read,
        so even a malformed one neither yields closes nor fails ingest (ceremony audit C3)."""
        counts = {"instrument_status": 0, "instrument_close": 0}
        receipt = json.loads(dolt.coverage(effective_config=CONFIG, receipts={
            symbol: {"pieces": [{"instrument_id": symbol, "counts": counts, "episode": {
                "instrument_id": symbol, "events": [{"type": "InstrumentClose"}, "not an event"],
                "sources": []}}]} for symbol in SYMBOLS}))
        summary = native_summary(per_coin=[{"instrument": symbol, "counts": counts} for symbol in SYMBOLS])
        self.assertEqual(coverage.verify_coverage(receipt, summary), ())
        from engine.load import lifecycle_events
        self.assertEqual(lifecycle_events(receipt, summary), ())


@unittest.skipUnless(BINARY, SKIP)
class OriginalCoverageTests(LedgerCase):
    """Ingest trusts only the coverage receipt and summary of the trial's original capture."""

    def sealed(self) -> int:
        workdir = self.workdir({"reports/summary.json": json.dumps(native_summary()).encode()})
        trial_id = self.trial(workdir)
        self.seal(trial_id, workdir, {"native": {"state": "exited", "exit_code": 0},
                                      "audit": {"state": "exited", "exit_code": 0}})
        return trial_id

    def test_coverage_is_rebuilt_from_the_original_capture_only(self):
        sealed = self.sealed()
        self.assertEqual(coverage.original_coverage(execution.read_capture(self.conn, sealed), sealed), ())
        unsealed = self.trial(self.workdir({}))
        self.assertEqual(self.refused(lambda: coverage.original_coverage(
            execution.read_capture(self.conn, unsealed), unsealed)), "CAPTURE_INCOMPLETE")

