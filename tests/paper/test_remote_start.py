"""A Paper start prepared on one computer and run on another (paper.remote_start): what is sent, once, and what the
machine checks of it before it declares a run."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from paper import preparation, recovery, remote_start, runs, serve
from shared.exec_ssh import RemoteRefusal
from tests.helpers import refused
from tests.paper.test_runs import RECOVERING
from tests.paper.test_serve import new_daemon

IMAGE = "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64
OP = "paper-web:12345678-1234-4234-8234-123456789abc"
FOREVER = [[0, 2 ** 63 - 1]]
GIVEN = {"candidate": "a@1", "source": RECOVERING, "source_sha256": hashlib.sha256(RECOVERING).hexdigest(),
         "entry_class": "Fixture", "symbols": ["BTCUSDT"], "not_trading": {}, "market_day": "2026-12-25",
         "membership": {"universe_rule": "fixed", "membership": {"BTCUSDT": FOREVER}},
         "terms": {"BTCUSDT": {"price_increment": "0.1"}}, "leverage": "3", "scope": "symbols"}
MONTHS = {"2027-01": b'{"market_day": "2026-12-25", "members": ["BTCUSDT"]}'}
LISTED = {"start": {"format": remote_start.FORMAT, "runtime": IMAGE, "version": "0.9.7"}, "runs": [],
          "memory": {"free": 4096}}


class Machine:
    """A machine's Paper controller, from the answers (or refusals raised) it gives each request."""

    def __init__(self, listed=LISTED, prior=None, post=(200, {"paper_id": 4, "write_status": "written"})):
        self.answers = {("GET", "/api/paper/runs"): (200, listed),
                        ("GET", f"/api/paper/starts?op_id={OP}"): (200, {"run": prior, "starting": False}),
                        ("POST", "/api/paper/runs"): post}
        self.asked: list[tuple] = []

    def send(self, method, path, body):
        self.asked.append((method, path, body))
        found = self.answers[method, path]
        if isinstance(found, Exception):
            raise found
        return found

    def posts(self) -> list:
        return [body for method, _, body in self.asked if method == "POST"]


class SendTests(unittest.TestCase):
    def start(self, machine: Machine, prepare=None) -> dict:
        def prepared(market, at, candidate, symbols, runtime, room, **_):
            self.assertEqual(runtime, IMAGE, "prepared on the machine's runtime")
            room.source(GIVEN["source_sha256"])
            room.memory(preparation.reservation(1))
            return {"image_ref": runtime}, copy.deepcopy(GIVEN)
        with mock.patch.object(preparation, "prepare", side_effect=prepare or prepared), \
                mock.patch.object(runs, "later_months", return_value=MONTHS):
            return remote_start.start(machine.send, "box", {}, None, "a@1", ["BTCUSDT"], OP, research=mock.Mock(),
                                      research_at=None, leverage="3", pool=False)

    def test_what_is_sent_is_what_the_machine_reads(self):
        machine = Machine()
        self.assertEqual(self.start(machine), {"paper_id": 4, "write_status": "written", "machine": "box"})
        body, = machine.posts()
        self.assertEqual(body["op_id"], OP)
        given, image_ref, months = remote_start.read(json.loads(json.dumps(body["prepared"])))
        self.assertEqual((given, image_ref), (GIVEN, IMAGE))
        self.assertEqual({month: json.loads(data) for month, data in months.items()},
                         {month: json.loads(data) for month, data in MONTHS.items()})

    def test_a_lost_answer_is_unknown_and_the_same_operation_is_never_sent_twice(self):
        lost = Machine(post=RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN", "box may have run it"))
        caught = refused(self.start, lost)
        self.assertEqual((caught.code, caught.write_status, caught.operation_id), ("EXEC_RESPONSE_UNKNOWN", "unknown", OP))
        again = Machine(prior={"paper_id": 4, "candidate": "a@1"})
        found = self.start(again, prepare=AssertionError("prepared again"))
        self.assertEqual((found["paper_id"], found["write_status"], again.posts()), (4, "replayed", []))
        other = Machine(prior={"paper_id": 4, "candidate": "b@1"})
        self.assertEqual(refused(self.start, other).code, "OP_ID_CONFLICT")

    def test_a_start_still_under_way_there_is_not_prepared_again(self):
        machine = Machine()
        machine.answers["GET", f"/api/paper/starts?op_id={OP}"] = (200, {"run": None, "starting": True})
        caught = refused(self.start, machine, prepare=AssertionError("prepared again"))
        self.assertEqual((caught.code, caught.write_status, caught.operation_id, machine.posts()),
                         ("PAPER_RUN_ACTIVE", "unknown", OP, []))

    def test_a_request_that_never_left_wrote_nothing(self):
        caught = refused(self.start, Machine(post=RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "nothing was sent")))
        self.assertEqual((caught.code, caught.write_status), ("EXEC_REMOTE_UNAVAILABLE", "not_written"))

    def test_a_machine_refusal_keeps_its_code_and_what_it_wrote(self):
        caught = refused(self.start, Machine(post=(409, {"code": "PAPER_START_FAILED", "message": "no", "write_status": "written"})))
        self.assertEqual((caught.code, caught.write_status), ("PAPER_START_FAILED", "written"))
        self.assertIn("box", caught.message)

    def test_what_the_machine_cannot_take_is_refused_before_anything_is_sent(self):
        unsealed = {"paper_id": 1, "source_sha256": GIVEN["source_sha256"], "state": "running"}
        for listed, code in (({"runs": []}, "EXEC_MACHINE_VERSION"),
                             ({**LISTED, "start": {**LISTED["start"], "format": "paper-start-v0"}}, "EXEC_MACHINE_VERSION"),
                             ({**LISTED, "start": {**LISTED["start"], "runtime": "ghcr.io/x/y@sha256:" + "a" * 64}},
                              "RUNTIME_MISMATCH"),
                             ({**LISTED, "runs": [unsealed]}, "PAPER_RUN_ACTIVE"),
                             ({**LISTED, "memory": {"free": 1}}, "PAPER_MEMORY_FULL")):
            machine = Machine(listed)
            with self.subTest(code=code, listed=listed):
                self.assertEqual(refused(self.start, machine).code, code)
                self.assertEqual(machine.posts(), [])
        sealed = Machine({**LISTED, "runs": [{**unsealed, "state": "sealed"}]})
        self.assertEqual(self.start(sealed)["paper_id"], 4)

    def test_only_a_running_run_prepared_elsewhere_gets_the_months_it_lacks(self):
        run = {"state": "running", "symbols": ["BTCUSDT"], "created_at": "2026-12-03 00:00:00"}
        machine = Machine({**LISTED, "runs": [{**run, "paper_id": 1, "months": None}, {**run, "paper_id": 2, "months": []},
                                              {**run, "paper_id": 3, "months": ["2027-01"]},
                                              {**run, "paper_id": 5, "months": [], "state": "sealed"}]})
        machine.answers["POST", "/api/paper/runs/2/months"] = (200, {"paper_id": 2, "written": ["2027-01"]})
        with mock.patch("market.universe.month_files", return_value=MONTHS) as read:
            found = remote_start.months(machine.send, "box", {})
        self.assertEqual(found, {"machine": "box", "written": {2: ["2027-01"]}})
        self.assertEqual({call.args[2] for call in read.call_args_list}, {"2026-12"})
        self.assertEqual(machine.posts(), [{"months": {"2027-01": json.loads(MONTHS["2027-01"])}}])


class ReceiveTests(unittest.TestCase):
    """The machine's side: what it refuses of a prepared start, and what it starts."""

    def setUp(self):
        self.enterContext(mock.patch.object(runs, "require_held"))  # start_prepared without the cross-process lock
        self.enterContext(mock.patch.object(runs, "start_prepared", runs.start_prepared.__wrapped__))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "4"
        self.sent = remote_start.written(copy.deepcopy(GIVEN), IMAGE, MONTHS)

    def receive(self, value, *, runtime=IMAGE, present=()):
        row = {"paper_id": 4, "op_id": OP, "write_status": "written", "source_sha256": GIVEN["source_sha256"],
               "ledger_commit": "l", "image_ref": IMAGE, "symbols": ["BTCUSDT"], "market_day": "2026-12-25", "config": {}}
        unread = AssertionError("the machine read its own market or research ledger")
        with mock.patch.object(runs.db, "connect"), mock.patch.object(runs.db, "read_as_of", side_effect=unread), \
                mock.patch.object(preparation, "selection", side_effect=unread), mock.patch.object(preparation, "terms_of", side_effect=unread), \
                mock.patch.object(runs.records, "paper_start_of", return_value=None), \
                mock.patch.object(runs.records, "copy_source") as self.copied, \
                mock.patch.object(runs.records, "open_paper_run", return_value=row) as self.opened, \
                mock.patch.object(runs.image, "resolve", side_effect=lambda name, execution: {"image_ref": name}), \
                mock.patch.object(runs, "containers", return_value=list(present)), \
                mock.patch.object(runs, "paused_runs", return_value=set()), \
                mock.patch.object(runs, "admit"), mock.patch.object(runs, "run_dir", return_value=self.root), \
                mock.patch.object(runs, "_run_containers", return_value=["c"]):
            return remote_start.receive(SimpleNamespace(database="paper"), value, runtime, OP)

    def test_it_starts_on_what_it_was_sent_and_binds_its_terms(self):
        found = self.receive(self.sent)
        self.assertEqual((found["paper_id"], found["write_status"], found["symbols"]), (4, "written", ["BTCUSDT"]))
        self.assertEqual((self.root / "inputs/strategy.py").read_bytes(), RECOVERING)
        self.assertEqual(json.loads((self.root / "inputs/terms.json").read_bytes()), GIVEN["terms"])
        self.assertEqual(runs.prepared_months(self.root), ["2027-01"])
        self.assertEqual(recovery.bound_terms(self.root),
                         hashlib.sha256((self.root / "inputs/terms.json").read_bytes()).hexdigest())
        self.assertEqual(self.opened.call_args.args[5]["scope"], "symbols")

    def test_a_month_is_written_once(self):
        self.receive(self.sent)
        changed = {"2027-01": b"{}", "2027-02": b"{}"}
        self.assertEqual(runs.put_months(self.root, changed), ["2027-02"])
        self.assertEqual(json.loads((self.root / "inputs/membership/2027-01.json").read_bytes()), json.loads(MONTHS["2027-01"]))

    def test_nothing_is_declared_for_a_start_it_does_not_take(self):
        def but(**changed):
            return {**self.sent, **changed}
        ended = {"universe_rule": "fixed", "membership": {"BTCUSDT": [[0, 1]]}}
        plain = b"class Fixture: pass\n"
        running = [{"name": "r", "paper_id": 1, "role": "runner", "source_sha256": GIVEN["source_sha256"], "running": True}]
        for value, options, code in (
                (None, {}, "EXEC_MACHINE_VERSION"), (but(format="paper-start-v2"), {}, "EXEC_MACHINE_VERSION"),
                (self.sent, {"runtime": IMAGE[:-1] + "b"}, "EXEC_MACHINE_VERSION"),
                (but(extra=1), {}, "USAGE_ERROR"), (but(source="?"), {}, "USAGE_ERROR"),
                (but(source=base64.b64encode(plain).decode()), {}, "USAGE_ERROR"),
                (but(symbols=["../x"]), {}, "USAGE_ERROR"), (but(symbols=["BTCUSDT", "BTCUSDT"]), {}, "USAGE_ERROR"),
                (but(symbols=[]), {}, "USAGE_ERROR"), (but(terms={}), {}, "USAGE_ERROR"),
                (but(market_day="soon"), {}, "USAGE_ERROR"), (but(scope="all"), {}, "USAGE_ERROR"),
                (but(leverage="0"), {}, "USAGE_ERROR"), (but(membership={}), {}, "USAGE_ERROR"),
                (but(months={"../../x": {}}), {}, "USAGE_ERROR"),
                (but(months={"2027-01": {"market_day": "2026-12-25", "members": ["ETHUSDT"]}}), {}, "USAGE_ERROR"),
                (but(membership=ended), {}, "PAPER_NOT_IN_UNIVERSE"),
                (but(source=base64.b64encode(plain).decode(), source_sha256=hashlib.sha256(plain).hexdigest()), {},
                 "PAPER_RECOVERY_UNDECLARED"),
                (self.sent, {"present": running}, "PAPER_RUN_ACTIVE")):
            with self.subTest(code=code, options=options, value=value):
                caught = refused(self.receive, value, **options)
                self.assertEqual((caught.code, caught.write_status), (code, "not_written"))
                self.copied.assert_not_called()
                self.opened.assert_not_called()
                self.assertFalse(self.root.exists())


class DaemonTests(unittest.TestCase):
    def daemon(self, cli) -> serve.Daemon:
        found = new_daemon(research="r", cli=cli, market_args=list, runtime=IMAGE)
        found.registered = mock.Mock(return_value=SimpleNamespace(name="box", key=Path("/machines/box/id_ed25519")))
        return found

    def test_a_start_on_a_machine_is_shown_and_looked_up_while_it_is_under_way(self):
        def cli(*argv, **options):
            self.assertEqual((argv[argv.index("--remote") + 1], argv[argv.index("--op-id") + 1], options),
                             ("/machines/box", OP, {"paper": False, "timeout": serve.REMOTE_START_SECONDS}))
            self.assertNotIn("--runtime", argv)
            self.assertEqual(list(daemon.sending.values()), [{"machine": "box", "candidate": "a@1", "op_id": OP}])
            self.assertEqual(daemon.remote_start_result("box", OP), {"run": None, "starting": True})
            self.assertEqual(refused(daemon.start, {"candidate": "a@1"}, "box", error=serve.Failure).body["code"],
                             "PAPER_RUN_ACTIVE")
            return {"paper_id": 4}
        daemon = self.daemon(cli)
        self.assertEqual(daemon.start({"candidate": "a@1", "op_id": OP}, "box"), {"paper_id": 4})
        self.assertEqual(daemon.sending, {})
        with mock.patch.object(serve, "send_over_ssh", return_value=(200, {"run": {"paper_id": 4}, "starting": False})):
            self.assertEqual(daemon.remote_start_result("box", OP)["run"], {"paper_id": 4})

    def test_a_failed_start_on_a_machine_names_the_operation_it_is_looked_up_by(self):
        for raised, said in ((serve.Failure(500, "PAPER_FAILED", "TimeoutExpired"), "unknown"),
                             (serve.Failure.refused({"code": "PAPER_MEMORY_FULL", "write_status": "not_written"}), "not_written")):
            daemon = self.daemon(mock.Mock(side_effect=raised))
            body = refused(daemon.start, {"candidate": "a@1"}, "box", error=serve.Failure).body
            self.assertRegex(body["operation_id"], serve.START_ID)
            self.assertEqual(body["write_status"], said)

    def test_one_machines_bad_answer_does_not_keep_another_from_its_months(self):
        running = {"state": "running", "created_at": "2026-12-03 00:00:00"}
        answers = {"bad": {}, "worse": {"runs": [{**running, "months": [1]}]}, "current": {"runs": [{**running, "months": ["2027-01"]}]},
                   "good": {"runs": [{**running, "months": []}]}}
        daemon = self.daemon(mock.Mock())
        daemon.active = lambda: True
        said: dict[str, str] = {}
        with mock.patch.object(serve, "machine_names", return_value=list(answers)), \
                mock.patch.object(serve.Remote, "load",
                                  side_effect=lambda _, name: SimpleNamespace(name=name, key=Path(f"/machines/{name}/id_ed25519"))), \
                mock.patch.object(serve, "send_over_ssh", side_effect=lambda machine, *_, **__: (200, answers[machine.name])), \
                mock.patch.object(serve.profiles, "market"), mock.patch.object(serve.runs, "held_months", return_value=["2027-01"]), \
                mock.patch.object(serve, "print", create=True):
            daemon.send_months_once(said)
        self.assertEqual([call.args for call in daemon.cli.call_args_list], [("months", "--remote", "/machines/good")])
        self.assertEqual(set(said), {"bad", "worse"})

    def test_a_prepared_start_is_given_to_the_child_with_this_machines_runtime(self):
        sent = {"candidate": "a@1", "format": remote_start.FORMAT}

        def cli(*argv):
            self.assertEqual(json.loads(Path(argv[argv.index("--prepared") + 1]).read_bytes()), sent)
            self.assertEqual(argv[argv.index("--runtime") + 1], IMAGE)
            self.assertIn(OP, daemon.accepting)
            return {"paper_id": 4}
        daemon = self.daemon(cli)
        self.assertEqual(daemon.start({"op_id": OP, "prepared": sent}), {"paper_id": 4})
        daemon.remote = Path("/machines")  # a computer that registers machines prepares its own starts
        for take in (lambda: daemon.start({"op_id": OP, "prepared": sent}), lambda: daemon.take_months(4, {"months": {}})):
            self.assertEqual(refused(take, error=serve.Failure).status, 400)
        daemon.remote = None
        for body in ({"prepared": sent}, {"op_id": "x", "prepared": sent}, {"op_id": OP, "prepared": []},
                     {"op_id": OP, "prepared": sent, "candidate": "a@1"}):
            with self.subTest(body=body):
                self.assertEqual(refused(daemon.start, body, error=serve.Failure).status, 400)


if __name__ == "__main__":
    unittest.main()
