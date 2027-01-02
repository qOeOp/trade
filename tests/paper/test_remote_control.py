"""Remote controls retain run identity, bound log access, and preserve the existing HTTP boundary."""
from contextlib import contextmanager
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
from tests.paper.test_serve import new_daemon, request, server
from shared.errors import Refusal
from tests.helpers import refused

OP = "paper-web:12345678-1234-4234-8234-123456789abc"
ROW = {"paper_id": 8, "op_id": OP, "symbols": ["BTCUSDT"], "image_ref": "original@sha256:" + "a" * 64,
       "config": {"candidate": "a@1", "leverage": "3", "scope": "symbols"}, "market_day": date(2026, 11, 27),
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
            found = runs.start(profile, {}, "changed", "a@1", ["BTCUSDT"], "changed", op_id=OP, research=mock.Mock())
        self.assertEqual((found["paper_id"], found["symbols"], found["image_ref"], found["write_status"]),
                         (8, ["BTCUSDT"], ROW["image_ref"], "replayed"))

    def test_reusing_operation_for_another_target_does_not_start_anything(self):
        with mock.patch.object(db, "connect", connection), mock.patch.object(records, "paper_start_of", return_value=ROW):
            for candidate, symbols, leverage, duration in [("b@1", ["BTCUSDT"], "3", None), ("a@1", ["ETHUSDT"], "3", None),
                                                           ("a@1", ["BTCUSDT"], "5", None),
                                                           ("a@1", ["BTCUSDT"], "3", 60)]:  # #4841
                with self.subTest(candidate=candidate, symbols=symbols, leverage=leverage, duration=duration):
                    caught = refused(runs.start, mock.Mock(), {}, None, candidate, symbols, None, duration,
                                     op_id=OP, research=mock.Mock(), leverage=leverage)
                self.assertEqual(caught.code, "OP_ID_CONFLICT")

    def test_a_lookup_names_what_another_computers_retry_is_checked_by(self):  # paper.remote_start.start (#7051)
        daemon = new_daemon()
        with mock.patch.object(db, "connect", connection), mock.patch.object(records, "paper_start_of", return_value=ROW):
            found = daemon.start_result(OP)["run"]
        self.assertEqual({key: found[key] for key in ("candidate", "leverage", "scope", "symbols")},
                         {"candidate": "a@1", "leverage": "3", "scope": "symbols", "symbols": ["BTCUSDT"]})

    def test_a_retry_replays_only_a_start_that_chose_its_contracts_the_same_way(self):
        # The start stores how it chose its contracts (#4637): a retry naming them, taking the pool or taking the last
        # research replay's replays only a start declared the same way, even when the contracts would be equal; a
        # start declared before the scope was stored conflicts.
        for stored, symbols, pool, replayed in (("symbols", ["BTCUSDT"], False, True),
                                                ("pool", None, True, True), ("last", None, False, True),
                                                ("symbols", None, True, False), ("symbols", None, False, False),
                                                ("pool", ["BTCUSDT"], False, False), ("pool", None, False, False),
                                                ("last", None, True, False), (None, None, True, False)):
            config = {"candidate": "a@1", "leverage": "3", **({} if stored is None else {"scope": stored})}
            with self.subTest(stored=stored, symbols=symbols, pool=pool), mock.patch.object(db, "connect", connection), \
                    mock.patch.object(records, "paper_start_of", return_value={**ROW, "config": config}):
                profile = SimpleNamespace(service_root=Path("/isolated"), database="test")
                start = (runs.start, profile, {}, None, "a@1", symbols, None)
                if replayed:
                    found = start[0](*start[1:], op_id=OP, research=mock.Mock(), pool=pool)
                    self.assertEqual(found["write_status"], "replayed")
                else:
                    caught = refused(*start, op_id=OP, research=mock.Mock(), pool=pool)
                    self.assertEqual(caught.code, "OP_ID_CONFLICT")

    def test_the_page_and_the_command_line_decide_a_retry_alike(self):
        """The page's start decided a retry itself and replayed a start declared at another leverage that `paper start`
        conflicts (#3936); it forwards every start, and the command line decides."""
        def cli(*argv, **_):
            args = build_parser().parse_args(["paper", *argv])
            try:
                return paper_commands.paper_start(args)
            except Refusal as exc:
                raise serve.Failure.refused(exc.as_dict()) from exc
        daemon = new_daemon(research="r", cli=cli)
        with mock.patch.object(db, "connect", connection), mock.patch.object(db, "profile"), \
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
            replacement = new_daemon(profile=profile, stop=mock.Mock(),
                                     runs=mock.Mock(return_value={"runs": [{"paper_id": 8, "state": "running"}]}))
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
        return new_daemon(profile=SimpleNamespace(service_root=Path("/isolated"), database="test"))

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
