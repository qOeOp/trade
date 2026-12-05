"""Remote controls retain run identity, bound log access, and preserve the existing HTTP boundary."""
from contextlib import contextmanager
import threading
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
import unittest
import tempfile
from unittest import mock

from cli import paper_commands
from cli.main import build_parser
from ledger import db, paper as records
from paper import runs, serve
from tests.paper.test_serve import request, server
from shared.errors import Refusal
from shared.refusals import refuse
from tests.helpers import refused

OP = "paper-web:12345678-1234-4234-8234-123456789abc"
ROW = {"paper_id": 8, "op_id": OP, "symbols": ["BTCUSDT"], "image_ref": "original@sha256:" + "a" * 64,
       "config": {"candidate": "a@1", "leverage": "3"}, "market_day": date(2026, 11, 27),
       "created_at": datetime(2026, 11, 28, 9, 30)}


@contextmanager
def connection(*_args):
    yield mock.Mock()


class StartIdentityTests(unittest.TestCase):
    def test_retry_returns_original_even_after_market_image_and_liveness_change(self):
        profile = SimpleNamespace(service_root=Path("/isolated"), database="test")
        with mock.patch.object(db, "connect", connection), mock.patch.object(records, "paper_start_of", return_value=ROW), \
                mock.patch.object(runs.image, "resolve", side_effect=AssertionError("must not resolve new image")), \
                mock.patch.object(runs, "containers", side_effect=AssertionError("must not apply new-run limit")):
            found = runs.start.__wrapped__(profile, {}, "changed", "a@1", ["BTCUSDT"], "changed", op_id=OP,
                                           research=mock.Mock())
        self.assertEqual((found["paper_id"], found["symbols"], found["image_ref"], found["write_status"]),
                         (8, ["BTCUSDT"], ROW["image_ref"], "replayed"))

    def test_reusing_operation_for_another_target_does_not_start_anything(self):
        with mock.patch.object(db, "connect", connection), mock.patch.object(records, "paper_start_of", return_value=ROW):
            for candidate, symbols, leverage in [("b@1", ["BTCUSDT"], "3"), ("a@1", ["ETHUSDT"], "3"),
                                                 ("a@1", ["BTCUSDT"], "5")]:
                with self.subTest(candidate=candidate, symbols=symbols, leverage=leverage):
                    caught = refused(runs.start.__wrapped__, mock.Mock(), {}, None, candidate, symbols, None, op_id=OP,
                                     research=mock.Mock(), leverage=leverage)
                self.assertEqual(caught.code, "OP_ID_CONFLICT")

    def test_a_pool_retry_replays_only_a_start_that_chose_that_pool(self):
        # Nothing stored says a start took the pool; its contracts are compared with the pool its own market day held
        # at its declaration, so reusing a --symbols start's operation for the pool is a conflict (#3667). The pool is
        # chosen before the declaration is stamped, so one chosen across a month boundary still replays, and a market
        # that no longer resolves the run's market day cannot tell and replays as before.
        declared = 1795858200 * 10**9  # ROW's created_at
        gone = refuse("MARKET_DAY_UNRESOLVED", "rebuilt")

        def month(pool, before=None):
            def chose(market, day, symbols, at, until):
                self.assertEqual((market, day, symbols, until), ({}, "2026-11-27", None, at + runs.INPUT_START_WITHIN_NS))
                if at == declared:
                    return day, {}, pool
                self.assertEqual(at, declared - runs.DECLARATION_GAP_NS)
                if isinstance(before, Exception):
                    raise before
                return day, {}, before or pool
            return chose

        for name, chose, replayed in (("same pool", month(["BTCUSDT"]), True),
                                      ("another scope", month(["BTCUSDT", "ETHUSDT"]), False),
                                      ("chosen before the month turned", month(["ETHUSDT"], ["BTCUSDT"]), True),
                                      ("market day gone", mock.Mock(side_effect=gone), True)):
            with self.subTest(name), mock.patch.object(db, "connect", connection), \
                    mock.patch.object(records, "paper_start_of", return_value=ROW), \
                    mock.patch.object(runs, "selection", side_effect=chose):
                profile = SimpleNamespace(service_root=Path("/isolated"), database="test")
                start = (runs.start.__wrapped__, profile, {}, None, "a@1", None, None)
                if replayed:
                    found = start[0](*start[1:], op_id=OP, research=mock.Mock(), pool=True)
                    self.assertEqual(found["write_status"], "replayed")
                else:
                    caught = refused(*start, op_id=OP, research=mock.Mock(), pool=True)
                    self.assertEqual(caught.code, "OP_ID_CONFLICT")

    def test_a_default_retry_replays_a_start_a_research_replay_of_its_source_chose(self):
        # A start naming no contracts replays a run whose contracts a research replay of its source gave (a later
        # replay changing the default, or one the host's copy had not yet seen, does not matter); an operation first
        # used for other contracts conflicts, and a ledger holding no such replay cannot tell.
        for name, replays, replayed in (("the default then", [["BTCUSDT"], ["SOLUSDT"]], True),
                                        ("other contracts", [["ETHUSDT"]], False), ("no replay", [], True)):
            def ran(_source, source_sha256, replays=replays):
                self.assertEqual(source_sha256, "s" * 64)
                return replays
            with self.subTest(name), mock.patch.object(db, "connect", connection), \
                    mock.patch.object(db, "read_as_of", connection), \
                    mock.patch.object(records, "paper_start_of", return_value={**ROW, "source_sha256": "s" * 64}), \
                    mock.patch.object(records, "research_symbols", side_effect=ran):
                profile = SimpleNamespace(service_root=Path("/isolated"), database="test")
                start = (runs.start.__wrapped__, profile, {}, None, "a@1", None, None)
                if replayed:
                    self.assertEqual(start[0](*start[1:], op_id=OP, research=mock.Mock())["paper_id"], 8)
                else:
                    self.assertEqual(refused(*start, op_id=OP, research=mock.Mock()).code, "OP_ID_CONFLICT")

    def test_the_page_and_the_command_line_decide_a_retry_alike(self):
        """The page's start decided a retry itself and replayed a start declared at another leverage that `paper start`
        conflicts (#3936); it forwards every start, and the command line decides."""
        daemon = serve.Daemon.__new__(serve.Daemon)
        daemon.lock, daemon.starting, daemon.market, daemon.runtime, daemon.research = threading.Lock(), set(), None, None, "r"
        daemon.profile = SimpleNamespace(service_root=Path("/isolated"), database="test")

        def cli(*argv):
            args = build_parser().parse_args(["paper", *argv])
            try:
                return paper_commands.paper_start(args)
            except Refusal as exc:
                raise serve.Failure.refused(exc.as_dict()) from exc
        daemon.cli = cli
        with mock.patch.object(runs, "start", runs.start.__wrapped__), \
                mock.patch.object(db, "connect", connection), mock.patch.object(db, "profile"), \
                mock.patch.object(paper_commands.profiles, "market", return_value={}), \
                mock.patch.object(records, "paper_start_of", return_value={**ROW, "config": {**ROW["config"], "leverage": "2"}}):
            caught = refused(daemon.start, {"candidate": "a@1", "symbols": ["BTCUSDT"], "op_id": OP}, error=serve.Failure)
            self.assertEqual((caught.status, caught.body["code"]), (409, "OP_ID_CONFLICT"))

    def test_stop_intent_survives_controller_state_loss(self):
        with tempfile.TemporaryDirectory() as root:
            profile = SimpleNamespace(service_root=Path(root), database="test")
            output = runs.run_dir(profile, 8) / "out"
            # Another run's stop holds the lifecycle lock for minutes; the request does not wait for it.
            with mock.patch.object(db, "connect", connection), mock.patch.object(records, "read_paper_run"), \
                    mock.patch.object(records, "seal_of", return_value=None), \
                    mock.patch("paper.recovery.operation", side_effect=AssertionError("waited for the lifecycle lock")):
                self.assertEqual(runs.request_stop(profile, 8)["state"], "stopping")
            self.assertEqual((output / "STOP").read_bytes(), b"")
            replacement = serve.Daemon.__new__(serve.Daemon)
            replacement.profile = profile
            replacement.stopping = set()
            replacement.runs = mock.Mock(return_value={"runs": [{"paper_id": 8, "state": "running"}]})
            replacement.stop = mock.Mock()
            replacement.write_months = mock.Mock()
            replacement.release_route = replacement.release_name = None
            replacement.seal_found()
            replacement.stop.assert_called_once_with(8)


class RemoteHttpTests(unittest.TestCase):
    def setUp(self):
        self.daemon = mock.Mock(profile=SimpleNamespace(database="test"))
        self.http, self.port = server(self.daemon)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def test_resume_is_a_business_operation(self):
        self.daemon.resume_run.return_value = {"paper_id": 8, "state": "resuming"}
        headers = {"Content-Type": "application/json"}
        self.assertEqual(request(self.port, "POST", "/api/paper/runs/8/resume", b"{}", **headers),
                         (200, {"paper_id": 8, "state": "resuming"}))
        self.daemon.resume_run.assert_called_once_with(8)

    def test_receipt_and_logs_are_scoped_business_reads(self):
        self.daemon.start_result.return_value = {"run": None}
        self.assertEqual(request(self.port, "GET", f"/api/paper/starts?op_id={OP}"), (200, {"run": None}))
        self.daemon.logs.return_value = {"text": "native output"}
        self.assertEqual(request(self.port, "GET", "/api/paper/runs/8/logs?source=egress&tail=50"),
                         (200, {"text": "native output"}))
        self.daemon.logs.assert_called_once_with(8, "egress", 50)
        self.assertEqual(request(self.port, "GET", "/api/paper/runs/8/logs?tail=x")[0], 400)


class LogBoundaryTests(unittest.TestCase):
    def daemon(self):
        daemon = serve.Daemon.__new__(serve.Daemon)
        daemon.profile = SimpleNamespace(service_root=Path("/isolated"), database="test")
        return daemon

    def test_no_path_or_container_name_is_accepted_from_the_page(self):
        with mock.patch.object(runs, "_docker") as docker:
            for source, tail in [("../../secret", 200), ("another-container", 1), ("runner", 0), ("runner", 2001)]:
                with self.subTest(source=source, tail=tail), self.assertRaises(serve.Failure):
                    self.daemon().logs(8, source, tail)
            docker.assert_not_called()

    def test_live_output_has_a_byte_bound_and_sealed_logs_use_retained_originals(self):
        daemon = self.daemon()
        with mock.patch.object(db, "connect", connection), mock.patch.object(records, "read_paper_run"), \
                mock.patch.object(records, "seal_of", return_value=None) as sealed, \
                mock.patch.object(runs, "_docker", return_value=SimpleNamespace(returncode=0, stdout=b"x" * 400000, stderr=b"")) as docker:
            found = daemon.logs(8, "runner", 10)
            self.assertEqual(len(found["text"]), 262144)
            self.assertFalse(found["sealed"])
            self.assertEqual(docker.call_args.args, ("logs", "--tail", "10", runs.names(daemon.profile, 8)["runner"]))
            docker.reset_mock()
            sealed.return_value = {"status": "complete"}
            daemon.files = mock.Mock(return_value={"runner.log": b"first\nlast\n"})
            self.assertEqual(daemon.logs(8, "runner", 1)["text"], "last")
            docker.assert_not_called()
