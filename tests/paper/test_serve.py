"""If this fails, the Paper panel misleads or is open to other pages: a page of another site or port can
start or delete a paper run, a run's live readings differ from what its seal computes from the same journal, a
run's stream drops lines, mixes in other contracts' bars or never ends once the run is sealed, the
Account view's stream misses a contract's closes, or the exceptions its strategy raised (while it runs
or once sealed) never reach the page."""

from __future__ import annotations

from contextlib import redirect_stderr
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import gzip
import http.client
import json
import shutil
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from types import SimpleNamespace
import unittest
from unittest import mock

from ledger import db, paper as records, strategies
from crosscheck import run_journal
from shared.errors import Refusal
from paper import journal as paper_journal, runs, serve
from crosscheck import comparison
from tests.ledger.dolt import BINARY, SKIP, Service, sha, source
from tests.ledger.test_paper import ROW, journal, kline, line, snapshot, START, MINUTE
from tests.helpers import refused


HOST = "paper.test:8767"
FAILURE = {"format": "runtime-failure", "stage": "on_bar", "exception_type": "AttributeError",
           "instrument_id": "BTCUSDT-PERP.BINANCE", "code": None, "message": "no attribute 'is_flat'",
           "traceback": "Traceback (most recent call last):\n", "count": 4}


def journal_of(lines: list[dict]) -> serve.Journal:
    found = serve.Journal()
    found.add(lines)
    return found


def read_lines(path: Path, offset: int) -> tuple[int, list[dict]]:
    """The journal after `offset` read whole: the offset reached and the lines."""
    chunks = list(paper_journal.blocks(path, offset))
    return chunks[-1][0] if chunks else offset, [item for _, data in chunks for item in run_journal.journal_lines(data)[0]]


def new_daemon(**replaced) -> serve.Daemon:
    """A Daemon from its own constructor on an isolated profile, so it holds every attribute, then what a test replaces."""
    with mock.patch.object(serve.db, "profile",
                           return_value=SimpleNamespace(service_root=Path("/isolated"), database="test", name="research")):
        daemon = serve.Daemon(None, None, Path("."))
    for name, value in replaced.items():
        setattr(daemon, name, value)
    return daemon


def server(daemon) -> tuple[serve.Server, int]:
    found = serve.Server(("127.0.0.1", 0), serve.handler(daemon, frozenset({HOST})))
    threading.Thread(target=found.serve_forever, args=(0.01,), daemon=True).start()
    return found, found.server_address[1]


def request(port: int, method: str, path: str, body: bytes | None = None, **headers) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers={"Host": HOST, **headers})
    response = conn.getresponse()
    found = json.loads(response.read() or b"null")
    conn.close()
    return response.status, found


def write(path: Path, lines: list[dict], tail: str = "") -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write("".join(json.dumps(item) + "\n" for item in lines) + tail)


class FootprintTests(unittest.TestCase):
    def test_the_controller_loads_neither_nautilus_nor_the_markets_readers(self):
        # Measured in the release image: Nautilus held ~62 MiB of the idle controller, pyarrow, numpy and pandas
        # (the market's readers) more (#4901). A clean interpreter, since this suite imports them itself; then the 15 s
        # seal pass's check for a run's new months (runs.months_due).
        heavy = repr({"nautilus_trader", "pyarrow", "numpy", "pandas"})
        for script in ("import paper.serve", "import pathlib, paper.serve; paper.runs.months_due({'root': '/'}, "
                                             "pathlib.Path('/'), '2026-11')"):
            with self.subTest(script=script):
                loaded = subprocess.run([sys.executable, "-B", "-c", f"{script}; import sys; "
                                         f"print(sorted(m for m in sys.modules if m in {heavy}))"],
                                        check=True, capture_output=True, text=True).stdout
                self.assertEqual(loaded.strip(), "[]")


class GateTests(unittest.TestCase):
    def setUp(self):
        self.daemon = mock.Mock(profile=SimpleNamespace(database="paper"))
        self.daemon.start.return_value = {"paper_id": 1}
        self.daemon.runs.return_value = {"runs": [], "running": 0, "memory": {"room": 3584, "full": None}}
        self.server, self.port = server(self.daemon)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_only_the_ides_own_page_reaches_it(self):
        self.assertEqual(request(self.port, "GET", "/api/paper/health")[0], 200)
        refused = [request(self.port, "GET", "/api/paper/health", Host="evil.test:8767"),
                   request(self.port, "POST", "/api/paper/runs", b'{"candidate": "a@1"}',
                           **{"Content-Type": "application/json", "Sec-Fetch-Site": "same-site"}),
                   request(self.port, "POST", "/api/paper/runs", b'{"candidate": "a@1"}',
                           **{"Content-Type": "application/json", "Sec-Fetch-Site": "cross-site"}),
                   request(self.port, "POST", "/api/paper/runs", b'{"candidate": "a@1"}',
                           **{"Content-Type": "text/plain"})]
        self.assertEqual([status for status, _ in refused], [403, 403, 403, 415])
        self.daemon.start.assert_not_called()
        status, found = request(self.port, "POST", "/api/paper/runs", b'{"candidate": "a@1"}',
                                **{"Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual((status, found), (200, {"paper_id": 1}))

    def test_a_start_whose_body_is_not_an_object_is_a_usage_error(self):
        self.daemon.start.side_effect = new_daemon(research="r", cli=mock.Mock()).start
        status, found = request(self.port, "POST", "/api/paper/runs", b"[]", **{"Content-Type": "application/json"})
        self.assertEqual((status, found["code"]), (400, "USAGE_ERROR"))

    def test_a_stop_of_a_run_already_sealed_is_answered_200_and_a_stop_202(self):
        for state, status in (("sealed", 200), ("stopping", 202)):
            self.daemon.stop.return_value = {"paper_id": 4, "state": state}
            self.assertEqual(request(self.port, "POST", "/api/paper/runs/4/stop", b"{}", **{"Content-Type": "application/json"}),
                             (status, {"paper_id": 4, "state": state}))

    def test_a_page_start_defaults_to_the_last_replays_current_members_and_names_the_rest(self):
        members = {"BTCUSDT": [[0, 2 ** 63 - 1]], "GONEUSDT": [[0, 1]]}
        with mock.patch.object(runs.db, "read_as_of"), mock.patch.object(runs.strategies, "read_candidate"), \
                mock.patch.object(runs.records, "last_research_symbols",
                                  side_effect=[{"trial_id": 3, "symbols": ["BTCUSDT", "GONEUSDT"]}, None]), \
                mock.patch.object(runs, "selection", return_value=("d", {"membership": members}, [])):
            self.assertEqual(runs.defaults(None, None, "a@1"),
                             {"last": {"trial_id": 3, "symbols": ["BTCUSDT"], "outside": ["GONEUSDT"]}})
            self.assertEqual(runs.defaults(None, None, "a@1"), {"last": None})
        # The controller reads them in a `paper defaults` child: the market's readers stay out of it (#4901).
        daemon = new_daemon(cli=mock.Mock(return_value={"last": None}), market="m", research="r")
        self.assertIsNone(daemon.last_config("a@1"))
        self.assertEqual(daemon.cli.call_args.args, ("defaults", "--candidate", "a@1", "--research-ledger", "r",
                                                     "--market", "m"))
        self.assertIs(daemon.cli.call_args.kwargs["paper"], False, "defaults reads no Paper database (#4971)")

    def test_a_running_runs_months_are_written_by_a_child_only_once_the_market_has_one_it_lacks(self):
        with tempfile.TemporaryDirectory() as root:
            market, directory = Path(root) / "market", Path(root) / "run"
            (market / "universe_month").mkdir(parents=True)
            (directory / "inputs" / "membership").mkdir(parents=True)
            (market / "universe_month" / "2026-11.parquet").touch()
            daemon = new_daemon(cli=mock.Mock(return_value={}))
            run = {"paper_id": 4, "created_at": datetime(2026, 11, 3)}
            clock = [1000.0]
            with mock.patch.object(serve.profiles, "market", return_value={"root": str(market)}), \
                    mock.patch.object(runs, "run_dir", return_value=directory), \
                    mock.patch.object(serve.time, "monotonic", side_effect=lambda: clock[0]):
                daemon.write_months(run)  # no month after the run's start month
                (market / "universe_month" / "2026-12.parquet").touch()
                daemon.write_months(run)
                daemon.write_months(run)  # the market day does not hold it yet: asked again only MONTHS_SECONDS later
                clock[0] += serve.MONTHS_SECONDS
                daemon.write_months(run)
                (directory / "inputs" / "membership" / "2026-12.json").touch()
                clock[0] += serve.MONTHS_SECONDS
                daemon.write_months(run)
            self.assertEqual([call.args for call in daemon.cli.call_args_list], [("months", "--paper-id", "4")] * 2)
            # A market directory that is not there is said once, as the in-process read did (MARKET_UNREACHABLE).
            with mock.patch.object(serve.profiles, "market", return_value={"root": str(Path(root) / "gone")}), \
                    mock.patch.object(runs, "run_dir", return_value=directory), redirect_stderr(io.StringIO()) as said:
                daemon.write_months(run)
                daemon.write_months(run)
            self.assertEqual(said.getvalue().count("MARKET_UNREACHABLE"), 1)

    def test_a_length_that_is_not_plain_digits_is_refused_before_the_daemon(self):
        oversized = b'{"x": "' + b"a" * serve.BODY_LIMIT + b'"}'  # -1 would read it all, past BODY_LIMIT
        for length, body in (("-1", oversized), ("abc", b"{}"), ("+2", b"{}"), ("9" * 5000, b"{}")):
            with self.subTest(length), socket.create_connection(("127.0.0.1", self.port), timeout=5) as raw:
                raw.sendall(f"POST /api/paper/runs HTTP/1.1\r\nHost: {HOST}\r\nContent-Type: application/json\r\n"
                            f"Connection: close\r\nContent-Length: {length}\r\n\r\n".encode() + body)
                raw.shutdown(socket.SHUT_WR)
                self.assertTrue(raw.makefile("rb").read().startswith(b"HTTP/1.1 400 "))
        # #5048: a GET carrying a body on a kept-alive connection is refused (400) and closed, never parsed as two.
        smuggled = f"GET /api/paper/health HTTP/1.1\r\nHost: {HOST}\r\nConnection: close\r\n\r\n".encode()
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as raw:
            raw.sendall(f"GET /api/paper/starts HTTP/1.1\r\nHost: {HOST}\r\n"
                        f"Content-Length: {len(smuggled)}\r\n\r\n".encode() + smuggled)
            raw.shutdown(socket.SHUT_WR)
            answered = raw.makefile("rb").read()
        self.assertTrue(answered.startswith(b"HTTP/1.1 400 "))
        self.assertEqual(answered.count(b"HTTP/1.1 "), 1)
        self.daemon.start.assert_not_called()

    def test_a_refused_start_answers_by_kind_and_logs_its_code(self):
        json_body = {"Content-Type": "application/json"}
        for code, status in (("PAPER_MEMORY_FULL", 409), ("USAGE_ERROR", 400),
                             ("RUNTIME_UNAVAILABLE", 503), ("LEDGER_UNAVAILABLE", 503), ("PAPER_FAILED", 500),
                             ("PAPER_RECOVERY_UNAVAILABLE", 409)):
            with self.subTest(code):
                self.daemon.start.side_effect = Refusal(code, "4 paper runs are running; stop one first",
                                                       write_status="not_written",
                                                       next_actions=("Stop one with `paper stop --paper-id N`.",))
                with mock.patch("sys.stderr", new_callable=io.StringIO) as logged:
                    answer = request(self.port, "POST", "/api/paper/runs", b'{"candidate": "a@1"}', **json_body)
                self.assertEqual(answer, (status, {"code": code, "message": "4 paper runs are running; stop one first",
                                                   "missing": [], "write_status": "not_written",
                                                   "next_actions": ["Stop one with `paper stop --paper-id N`."]}))
                self.assertIn(f"{status} {code}: 4 paper runs are running", logged.getvalue())

    def test_a_start_that_failed_after_its_declaration_says_what_it_wrote(self):
        """The command line's refusal reaches the page whole, past a line a launcher printed before it: PAPER_START_FAILED
        was written, names its capture and says what to do next."""
        daemon = new_daemon()
        printed = Refusal("PAPER_START_FAILED", "paper run 7 did not start and was sealed with START_FAILED",
                          missing=("paper-7-capture",), write_status="written").as_dict() \
            | {"next_actions": ["Read the error, repair the runtime or Docker, then start a new run."]}
        warning = "warning: `VIRTUAL_ENV=/opt/venv` does not match the project environment path `.venv`\n"
        child = f"import sys; sys.stderr.write({warning + json.dumps(printed, indent=2) + chr(10)!r}); sys.exit(1)"
        run = subprocess.run  # a real child, run as cli runs it (its check= included): it exits 1 with the refusal
        with mock.patch.object(serve.subprocess, "run", side_effect=lambda _, **kw: run([sys.executable, "-c", child], **kw)):
            caught = refused(daemon.cli, "start", "--candidate", "a@1", error=serve.Failure)
        self.assertEqual((caught.status, caught.body), (409, {
            "code": "PAPER_START_FAILED", "message": "paper run 7 did not start and was sealed with START_FAILED",
            "missing": ["paper-7-capture"], "write_status": "written",
            "next_actions": ["Read the error, repair the runtime or Docker, then start a new run."]}))

    def test_a_resumed_stream_names_all_three_parameters_as_integers(self):
        for query in ("lines=3", "lines=3&last=1&bars=x", "lines=-1&last=1&bars=0"):
            self.assertEqual(request(self.port, "GET", f"/api/paper/runs/1/stream?{query}"), (400, mock.ANY))

    def test_a_comparison_starts_and_is_read_through_the_daemon(self):
        self.daemon.requested.compare.return_value = {"paper_id": 3, "state": "comparing"}
        self.daemon.requested.compared.return_value = {"paper_id": 3, "state": "none"}
        json_body = {"Content-Type": "application/json"}
        self.assertEqual(request(self.port, "POST", "/api/paper/runs/3/compare", b"{}", **json_body),
                         (202, {"paper_id": 3, "state": "comparing"}))
        self.daemon.requested.compare.assert_called_once_with(3, False)
        self.assertEqual(request(self.port, "POST", "/api/paper/runs/3/compare", b'{"preliminary": true}', **json_body),
                         (202, {"paper_id": 3, "state": "comparing"}))
        self.daemon.requested.compare.assert_called_with(3, True)
        self.assertEqual(request(self.port, "POST", "/api/paper/runs/3/compare", b'{"preliminary": 1}', **json_body),
                         (400, mock.ANY))
        self.assertEqual(request(self.port, "GET", "/api/paper/runs/3/compare"), (200, {"paper_id": 3, "state": "none"}))

    def test_a_sealed_runs_records_are_served_for_a_workstations_comparison(self):
        from paper import remote
        with mock.patch.object(remote, "listing", return_value={"files": []}) as listing, \
                mock.patch.object(remote, "chunk", return_value={"data": ""}) as chunk:
            self.assertEqual(request(self.port, "GET", "/api/paper/runs/3/records"), (200, {"files": []}))
            self.assertEqual(request(self.port, "GET", "/api/paper/runs/3/records/1/2"), (200, {"data": ""}))
            self.assertEqual(request(self.port, "GET", "/api/paper/runs/3/records/1"), (404, mock.ANY))
        listing.assert_called_once_with(self.daemon.profile, 3)
        chunk.assert_called_once_with(self.daemon.profile, 3, 1, 2)

    def test_a_remote_runs_comparison_starts_and_is_read_through_the_daemon(self):
        self.daemon.requested.compare.return_value = {"paper_id": 3, "state": "comparing"}
        self.daemon.requested.compared.return_value = {"paper_id": 3, "state": "none"}
        json_body = {"Content-Type": "application/json"}
        self.assertEqual(request(self.port, "POST", "/api/paper/remote/runs/3/compare", b"{}", **json_body),
                         (202, {"paper_id": 3, "state": "comparing"}))
        self.daemon.requested.compare.assert_called_once_with(3, remote=True)
        self.assertEqual(request(self.port, "POST", "/api/paper/remote/runs/3/compare", b'{"preliminary": true}',
                                 **json_body), (400, mock.ANY))
        self.assertEqual(request(self.port, "GET", "/api/paper/remote/runs/3/compare"),
                         (200, {"paper_id": 3, "state": "none"}))
        self.daemon.requested.compared.assert_called_with(3, remote=True)

    def test_a_delete_reaches_the_daemon(self):
        self.daemon.delete.return_value = {"paper_id": 3, "write_status": "written"}
        json_body = {"Content-Type": "application/json"}
        self.assertEqual(request(self.port, "POST", "/api/paper/runs/3/delete", b"{}", **json_body),
                         (200, {"paper_id": 3, "write_status": "written"}))
        self.daemon.delete.assert_called_once_with(3)

    def test_a_start_names_a_candidate_and_binance_symbols(self):
        daemon = new_daemon(research="r", cli=mock.Mock())
        for body in ({}, {"candidate": "a@1", "op_id": "paper-web:not-a-uuid"},
                     {"candidate": "a@1", "symbols": ["btc usdt"]}, {"candidate": "a@1", "symbols": []},
                     {"candidate": "a@1", "universe": "all"},
                     {"candidate": "a@1", "symbols": ["BTCUSDT"], "universe": "pool"}):
            with self.subTest(body):
                caught = refused(daemon.start, body, error=serve.Failure)
            self.assertEqual((caught.status, caught.body["code"]), (400, "USAGE_ERROR"))
        # A non-ASCII coin is a contract as replay takes it (engine.config.SYMBOL): it reaches `paper start`.
        daemon.start({"candidate": "a@1", "symbols": ["币安人生USDT"]})
        daemon.cli.assert_called_once_with("start", "--candidate", "a@1", "--symbols", "币安人生USDT", "--research-ledger", "r")


class ListenTests(unittest.TestCase):
    """Loopback only on a host; inside a container (compose) on its own address, with TMPDIR a host
    directory mounted at its own path, since the containers it starts are mounted by host path."""

    def test_a_host_daemon_listens_on_loopback_only(self):
        with mock.patch.object(serve, "CONTAINER_MARK", Path("/nonexistent/.dockerenv")):
            self.assertEqual(refused(lambda: serve.serve(None, None, "0.0.0.0", 0, [], Path("."))).code, "USAGE_ERROR")

    def test_in_a_container_it_needs_a_usable_tmpdir(self):
        with tempfile.TemporaryDirectory() as root:
            mark = Path(root, ".dockerenv")
            mark.touch()
            shared = Path(root, "tmp")
            shared.mkdir()
            with mock.patch.object(serve, "CONTAINER_MARK", mark), mock.patch.object(serve.tempfile, "tempdir", None):
                for given in ({}, {"TMPDIR": str(Path(root, "missing"))}):
                    with self.subTest(given), mock.patch.dict("os.environ", given, clear=False):
                        if "TMPDIR" not in given:
                            os.environ.pop("TMPDIR", None)
                        self.assertEqual(refused(lambda: serve.serve(None, None, "0.0.0.0", 0, [], Path("."))).code,
                                         "USAGE_ERROR")
                with mock.patch.dict("os.environ", {"TMPDIR": str(shared)}):
                    serve.shared_tmpdir()


class JournalTests(unittest.TestCase):
    def test_readings_are_what_the_seal_computes_from_the_same_journal(self):
        # Started at T for BTCUSDT: the bar closing at 23:59 never came, the one at 23:58 did.
        lines = [line("started", START, source_sha256="s", symbols=["BTCUSDT"], input_start_ns=START), *journal()[1:]]
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "events.jsonl")
            write(path, lines, '{"kind": "snapshot", "wall')
            found = serve.Journal()
            found.read(path)
        with mock.patch.object(run_journal, "equity_path", wraps=run_journal.equity_path) as computed, \
                mock.patch.object(run_journal.Reading, "see", autospec=True, side_effect=run_journal.Reading.see) as seen:
            live = serve.readings(ROW, found)
        self.assertEqual(computed.call_count, 1, "CF-24: the readings and the drawn path share one equity path")
        self.assertEqual(seen.call_count, 0, "#4786: each line is read once, as it arrives")
        self.assertEqual((live["bars"], live["last_bar_ns"]), (1, START + MINUTE - 10**6))
        sealed = run_journal.readings(ROW, lines, 0, None, None, None)
        self.assertEqual((live["total_return"], live["max_drawdown"], live["fills"], live["missing_bars"]),
                         (sealed["total_return"], sealed["max_drawdown"], sealed["fills"], sealed["missing_bars"]))
        self.assertEqual(live["missing_bars"], 1)
        self.assertEqual([minute for minute, _ in live["equity"]], [START, START + MINUTE, START + 2 * MINUTE])
        self.assertAlmostEqual(live["equity"][-1][1], 100009.9)  # 99990 + 20 open, less 0.1 funding

    def test_funding_is_settled_on_the_positions_held_then_not_those_held_at_the_end(self):
        """#4192: with every bar dropped, each settlement took the journal's last positions: P-1, held across it and
        closed after, paid nothing, and P-2, opened after it, was charged."""
        iid = "BTCUSDT-PERP.BINANCE"
        bar = lambda close: line("bar", close, instrument_id=iid, ts_event=close - 10**6)  # noqa: E731
        lines = [*journal(), bar(START + 3 * MINUTE), bar(START + 4 * MINUTE),
                 line("position", START + 4 * MINUTE, type="PositionClosed", instrument_id=iid, position_id="P-1",
                      signed_qty="0"),
                 bar(START + 5 * MINUTE),
                 line("position", START + 5 * MINUTE, type="PositionOpened", instrument_id=iid, position_id="P-2",
                      side="SHORT", quantity="0.02"),
                 snapshot(START + 5 * MINUTE, "99990", "0")]
        sealed = run_journal.readings(ROW, lines, 0, None, None, None)
        self.assertEqual(Decimal(sealed["funding_usdt"]), Decimal("-0.1"))  # a long 0.01 at 100000 x 0.0001
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "events.jsonl")
            write(path, lines)
            running = serve.Journal()
            running.read(path)
        captured = serve.Journal()
        captured.add(lines)  # how a sealed run's stream reads its capture
        keys = ("funding_usdt", "final_equity_usdt", "total_return", "max_drawdown")
        for found in (running, captured):
            self.assertEqual({key: serve.readings(ROW, found)[key] for key in keys}, {key: sealed[key] for key in keys})

    def test_late_bars_count_the_runs_own_delay_after_binance_sent_each_bar_as_the_seal_does(self):
        """User 2026-11-18: a bar is late when received (ts_init) more than 2 s after Binance sent it (its kline_events,
        engine.kline_events), Binance's own delay aside; neither line kind is listed for the page."""
        iid, late = "BTCUSDT-PERP.BINANCE", 2 * 10**9
        closes = [START + i * MINUTE - 10**6 for i in (1, 2, 3, 4)]
        sent = [close + 10**6 + 3 * 10**9 for close in closes]  # Binance sent every bar 3 s after its close
        lines = [line("started", START, source_sha256="s"),
                 line("bar", 0, instrument_id=iid, ts_event=closes[0], ts_init=sent[0] + late),  # on time
                 kline(0, iid, closes[0], sent[0]),
                 kline(0, iid, closes[1], sent[1]),  # before its bar
                 line("bar", 0, instrument_id=iid, ts_event=closes[1], ts_init=sent[1] + late + 1),  # late
                 line("bar", 0, instrument_id=iid, ts_event=closes[2], ts_init=sent[2] + late + 1),  # unknown
                 line("bar", 0, instrument_id=iid, ts_event=closes[3], ts_init=sent[3] + late + 1),
                 kline(0, iid, closes[3], sent[3])]  # late
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "events.jsonl")
            write(path, lines)
            found = serve.Journal()
            found.read(path)
        self.assertEqual((serve.readings(ROW, found)["late_bars"], run_journal.readings(ROW, lines, 0, None, None, None)["late_bars"]),
                         (2, 2))
        self.assertEqual([item["kind"] for item in lines if paper_journal._wanted(item, iid)], ["started", "bar", "bar", "bar", "bar"])
        # A page holding the one listed line and the bars resumes with nothing new.
        self.assertEqual([item for item in resumed(lines, serve.Resume(1, START, closes[3]))
                          if paper_journal._wanted(item, iid)], [])

    def test_the_page_counts_late_and_missing_bars_as_the_seal_does_whatever_the_clocks_and_order(self):
        """The page counted a bar an hour late as missing, no late repeat, and no gap once the host's clock had stepped
        back, while the seal of the same journal did."""
        iid = "BTCUSDT-PERP.BINANCE"
        close = lambda minute: START + minute * MINUTE - 10**6  # noqa: E731
        bar = lambda minute, at: line("bar", at, instrument_id=iid, ts_event=close(minute), ts_init=at)  # noqa: E731
        started = line("started", START, source_sha256="s", symbols=["BTCUSDT"], input_start_ns=START)
        sent = [kline(close(minute), iid, close(minute), close(minute)) for minute in range(1, 91)]
        taken = [bar(minute, close(minute) + 10**8) for minute in range(1, 91) if minute != 3]
        for name, more, stopped, late, missing in (
                ("a gap", [], None, 0, 1),
                ("an hour late", [bar(3, close(90) + 10**9)], None, 1, 0),
                ("a late repeat", [bar(90, close(90) + 3 * 10**9)], None, 1, 1),
                ("the clock stepped back", [line("metrics", close(80))], None, 0, 1),
                ("stopped before the last bars", [], close(60) + 3 * 10**9, 0, 1)):
            with self.subTest(name):
                lines = [started, *sent, *taken, line("snapshot", close(90) + 10**8 + 3), *more]
                stop = stopped or lines[-1]["wall_ns"]
                live = serve.readings(ROW, journal_of(lines), stopped)
                sealed = run_journal.readings(ROW, lines, 0, {"stopped_ns": stop}, 0, None)
                self.assertEqual((live["late_bars"], live["missing_bars"], live["last_bar_ns"]), (late, missing, close(90)))
                self.assertEqual((sealed["late_bars"], sealed["missing_bars"]), (late, missing))

    def test_bars_the_runner_took_late_count_apart_from_the_late_bars(self):
        """#4214: a pool run that received every bar on time but took each two minutes later read healthy."""
        def taken(after_ns: int) -> list[dict]:
            lines = [line("started", START, source_sha256="s")]
            for minute in range(1, 6):
                for contract in range(3):
                    iid, close = f"C{contract}USDT-PERP.BINANCE", START + minute * MINUTE - 10**6
                    sent = close + 2 * 10**8
                    lines += [kline(sent, iid, close, sent),
                              line("bar", sent + 5 * 10**8 + after_ns, instrument_id=iid, ts_event=close,
                                   ts_init=sent + 5 * 10**8)]
            return lines
        for after_ns, late in ((120 * 10**9, 15), (10**8, 0)):
            found = serve.Journal()
            found.add(taken(after_ns))
            self.assertEqual((serve.readings(ROW, found)["late_bars"], serve.readings(ROW, found)["handled_late_bars"]),
                             (0, late))

    def test_a_long_journal_keeps_no_metrics_or_unmatched_closes_and_is_derived_once_per_new_line(self):
        """#4268: the listing reads every run's journal each LIST_SECONDS; what it holds and derives must not grow with
        the metrics it never reads, the closes whose other half never comes, or the polls between new lines."""
        iid, hours = "BTCUSDT-PERP.BINANCE", 3
        metrics = [line("metrics", START + i * MINUTE, instrument_id=iid, ts_event=START + i * MINUTE,
                        sum_open_interest="1000") for i in range(10)]
        down = [line("bar", 0, instrument_id=iid, ts_event=START + i * MINUTE, ts_init=START + i * MINUTE + 10**8)
                for i in range(hours * 60)]  # the side connection was down: no kline_event
        missed = [kline(0, "ETHUSDT-PERP.BINANCE", START + i * MINUTE, START + i * MINUTE + 10**6) for i in range(hours * 60)]  # its bars never came
        with tempfile.TemporaryDirectory() as root:
            path, plain = Path(root, "events.jsonl"), Path(root, "plain.jsonl")
            write(path, [*journal(), *metrics, *down, *missed])
            write(plain, journal())
            found, without = serve.Journal(), serve.Journal()
            found.read(path)
            without.read(plain)
            self.assertEqual((serve.readings(ROW, found)["metrics"], serve.readings(ROW, without)["metrics"]),
                             (True, False), "it says the run streams metrics, which paper.parity reserves for")
            kept = ("bars", "last_bar_ns", "missing_bars", "metrics")  # read from the bars and metrics, kept as counts
            self.assertEqual({key: value for key, value in serve.readings(ROW, found).items() if key not in kept},
                             {key: value for key, value in serve.readings(ROW, without).items() if key not in kept})
            with mock.patch.object(run_journal, "readings", wraps=run_journal.readings) as computed:
                for _ in range(3):
                    found.read(path)
                    serve.readings(ROW, found)
                self.assertEqual(computed.call_count, 0, "the readings were derived above")
                write(path, [snapshot(START + 3 * MINUTE, "99995", "0")])
                found.read(path)
                self.assertEqual(serve.readings(ROW, found)["equity"][-1][0], START + 3 * MINUTE)
                self.assertEqual(computed.call_count, 1, "a new line derives the readings again")

    def test_a_long_journal_read_from_its_start_holds_one_chunk_of_parsed_lines_not_the_whole_journal(self):
        """#4445: a controller that (re)starts reads each running journal from offset 0; parsed whole, a pool run's
        bars and kline events passed its memory limit at every start, so it was killed in a loop."""
        contracts, minutes = 20, 8 * 60
        bars = [entry for i in range(minutes) for c in range(contracts) for entry in (
            line("bar", 0, instrument_id=f"C{c}USDT-PERP.BINANCE", ts_event=START + i * MINUTE, ts_init=START + i * MINUTE + 10**8,
                 open="1.0", high="1.0", low="1.0", close="1.0", volume="10.0"),
            kline(0, f"C{c}USDT-PERP.BINANCE", START + i * MINUTE, START + i * MINUTE + 10**6))]
        with tempfile.TemporaryDirectory() as root:
            path, plain = Path(root, "events.jsonl"), Path(root, "plain.jsonl")
            write(path, [*journal(), *bars], '{"kind": "snapshot", "wall')
            write(plain, [*journal(), *bars])
            whole = serve.Journal()
            whole.read(plain)
            size = path.stat().st_size
            with mock.patch.object(paper_journal, "CHUNK_BYTES", 64 * 2**10):
                found = serve.Journal()
                tracemalloc.start()
                try:
                    found.read(path)
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
            self.assertLess(peak, size // 2, f"peak {peak} bytes reading a {size}-byte journal")
            self.assertEqual((found.offset, found.unreadable, serve.readings(ROW, found)),
                             (size - len('{"kind": "snapshot", "wall'), 0, serve.readings(ROW, whole)))
            self.assertEqual(found.reading.kinds["bar"], contracts * minutes + 1)

    def test_waiting_input_boundary_is_derived_from_the_existing_journal(self):
        found = journal_of([line("started", START, input_start_ns=START + 1440 * MINUTE),
                            line("waiting", START, until_ns=START + 1440 * MINUTE)])
        live = serve.readings(ROW, found)
        self.assertEqual(live["input_start_ns"], START + 1440 * MINUTE)
        self.assertEqual((live["bars"], live["last_bar_ns"], live["equity"]), (0, None, []))
        self.assertIsNone(live["final_equity_usdt"])
        self.assertIsNone(serve.readings(ROW, serve.Journal())["input_start_ns"])
        normal = journal_of([line("started", START, input_start_ns=START + MINUTE)])
        self.assertIsNone(serve.readings(ROW, normal)["input_start_ns"], "a minute-boundary start is not a daily warm-up")
        before = {**live, "input_start_ns": None, "exceptions": 0}
        self.assertNotEqual(serve._changed(before), serve._changed({**before, "input_start_ns": START}),
                            "the stream announces warm-up even before any bars arrive")


class OrphanTests(unittest.TestCase):
    def test_a_runs_age_reads_its_naive_created_at_as_utc_whatever_the_hosts_zone(self):
        created = datetime(2026, 11, 8, 14, 0)  # the ledger's UTC_TIMESTAMP, read back naive
        start = created.replace(tzinfo=UTC).timestamp()
        zone = os.environ.get("TZ")
        try:
            for name in ("Asia/Tokyo", "America/New_York", "UTC"):
                os.environ["TZ"] = name
                time.tzset()
                for age, orphan in ((599, False), (601, True)):
                    with self.subTest(zone=name, age=age):
                        self.assertIs(serve.orphaned({"state": "unsealed", "created_at": created}, start + age), orphan)
                self.assertFalse(serve.orphaned({"state": "running", "created_at": created}, start + 601))
        finally:
            if zone is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = zone
            time.tzset()



class RestartTests(unittest.TestCase):
    def setUp(self):
        killed = mock.patch.object(runs, "oom_killed", return_value=False)  # Docker: no runner was killed at its limit
        self.killed = killed.start()
        self.addCleanup(killed.stop)

    def daemon(self, root):
        return new_daemon(profile=SimpleNamespace(database="paper"), stopping={5}, runs=mock.Mock(return_value={"runs": [
            {"paper_id": i, "state": "sealed" if i == 4 else "running" if i == 6 else "ended"}
            for i in range(1, 7)]}), cli=mock.Mock(), start=mock.Mock(), write_months=mock.Mock())

    def test_only_a_clean_checkpoint_resumes_every_other_end_seals(self):
        """A pause is SIGTERM/SIGINT, or an interruption before the summary, that left a clean checkpoint, unless the
        runner was killed at its memory limit. Without one `resume` refuses forever (finding 20261117-04, #5621): a
        source without PAPER_RECOVERY cancels its orders on SIGTERM and cuts none; a runner refusal or a node that
        stopped on its own leaves a dirty checkpoint. Those, STOP and DURATION seal; the run being stopped is
        left alone, and only a running run gets its months."""
        ends = {  # paper_id: (stop_reason, what the runner left in out/, the daemon's action)
            1: ("SIGTERM", "paused", "resume"), 2: ("SIGINT", "paused", "resume"), 3: (None, "", "seal"),
            4: (None, "STOP", "seal"), 5: ("DURATION", "", "seal"), 6: ("TERMS_CHANGED", "", "seal"),
            7: ("node_stopped", "", "seal"), 8: ("SIGTERM", "", "seal"),
            9: ("SIGTERM", "dirty", "seal"),  # no recovery protocol: the marker and no cut
            10: ("SIGTERM", "paused dirty", "seal"),  # an earlier cut, then a callback the stop did not checkpoint
            14: (None, "paused OOM", "seal"),  # killed at its memory limit (#4215): no summary, a clean cut
            15: ("SIGTERM", "paused OOM", "seal"),
            16: (None, "refused", "seal"),  # refused before its node ran: the journal ends in it (#4163)
            17: (None, "refused paused", "resume"),  # a clean cut after a held recovery's refusal, then a kill
            18: (None, "refused bar", "seal"),  # a refusal the run went on after, then a kill without a cut
            19: (None, "orphan", "seal"),  # no runner container, which `resume` needs (#4163)
            20: ("SIGTERM", "paused orphan", "seal"),  # a pause whose containers were removed
        }
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            daemon = self.daemon(root)
            daemon.market, daemon.stopping = "/market", {11}
            old = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1)
            daemon.runs.return_value = {"runs": [
                {"paper_id": i, "state": "unsealed", "created_at": old} if "orphan" in ends[i][1] else
                {"paper_id": i, "state": "ended"} for i in ends] + [{"paper_id": 11, "state": "ended"}] + [
                {"paper_id": 12, "state": "running"}, {"paper_id": 13, "state": "sealed"}]}
            for i, (reason, left, _) in ends.items():
                output = root / str(i) / "out"
                output.mkdir(parents=True)
                if reason:
                    (output / "summary.json").write_text(json.dumps({"stop_reason": reason}))
                if "paused" in left:
                    paused(output)
                if "dirty" in left:
                    (output / "recovery").mkdir(exist_ok=True)
                    (output / "recovery/dirty").touch()
                if "STOP" in left:
                    (output / "STOP").touch()
                if "refused" in left:
                    lines = [{"kind": "started"}, {"kind": "refusal", "code": "PAPER_NOT_IN_UNIVERSE"}]
                    lines += [{"kind": "bar"}] if "bar" in left else []
                    (output / "events.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
            self.killed.side_effect = lambda _, i: "OOM" in ends.get(i, ("", ""))[1]
            with mock.patch.object(runs, "run_dir", side_effect=lambda _, i: root / str(i)):
                daemon.seal_found()
            self.assertEqual([call.args for call in daemon.cli.call_args_list], [
                (action, "--paper-id", str(i), *(("--market", "/market") if action == "resume" else ()))
                for i, (_, _, action) in ends.items()])
            daemon.start.assert_not_called()
            self.assertEqual([call.args[0]["paper_id"] for call in daemon.write_months.call_args_list], [12])

    def test_the_automatic_resume_names_the_market_the_daemon_was_configured_with(self):
        """`paper resume` reads the market's contract terms: without --market it fails LEDGER_UNKNOWN and the run
        stays ended until someone resumes it by hand (the manual path passes it)."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            daemon = self.daemon(root)
            daemon.market = "/data/market"
            daemon.runs.return_value = {"runs": [{"paper_id": 1, "state": "ended"}]}
            paused(root / "1" / "out")
            with mock.patch.object(runs, "run_dir", side_effect=lambda _, i: root / str(i)):
                daemon.seal_found()
                daemon.resume_run(1)
            self.assertEqual([call.args for call in daemon.cli.call_args_list],
                             [("resume", "--paper-id", "1", "--market", "/data/market")] * 2)

    def test_a_sealed_run_that_left_containers_or_its_directory_is_sealed_again_to_collect_them(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            daemon = self.daemon(root)
            daemon.runs.return_value = {"runs": [{"paper_id": i, "state": "sealed", "containers": ["runner"] if i == 2 else []}
                                                 for i in (1, 2, 3)]}  # run 2 left its stopped runner
            (root / "1" / "out").mkdir(parents=True)  # run 1 its directory
            with mock.patch.object(runs, "run_dir", side_effect=lambda _, i: root / str(i)):
                daemon.seal_found()
                self.assertEqual([call.args for call in daemon.cli.call_args_list],
                                 [("seal", "--paper-id", "1"), ("seal", "--paper-id", "2")])
                daemon.cli.reset_mock()
                daemon.cli.side_effect = serve.Failure(500, "PAPER_FAILED", "docker-api unavailable")
                with redirect_stderr(io.StringIO()) as err:
                    daemon.seal_found()
                    daemon.seal_found()
            self.assertEqual(daemon.cli.call_count, 4, "a failed removal is tried again")
            self.assertEqual(err.getvalue().count("docker-api unavailable"), 2, "and reported once per run")

    def test_a_refused_resume_retains_the_run_and_exposes_failure(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            daemon = self.daemon(root)
            daemon.runs.return_value = {"runs": [{"paper_id": 1, "state": "ended"}]}
            paused(root / "out")  # a cut `resume` then finds the journal does not match
            daemon.cli.side_effect = serve.Failure(409, "PAPER_RECOVERY_UNAVAILABLE", "journal has a tail")
            with mock.patch.object(runs, "run_dir", return_value=root), redirect_stderr(io.StringIO()):
                daemon.seal_found()
            daemon.cli.assert_called_once_with("resume", "--paper-id", "1")  # no market configured: none passed
            daemon.start.assert_not_called()
            self.assertEqual(daemon.recovery_failures[1]["code"], "PAPER_RECOVERY_UNAVAILABLE")

    def test_a_stop_of_a_run_sealed_meanwhile_says_sealed_and_starts_no_stop(self):
        daemon = self.daemon(None)
        daemon.lock, daemon.stopping = threading.Lock(), set()
        daemon.cli.return_value = {"paper_id": 4, "state": "sealed", "write_status": "replayed"}
        with mock.patch.object(serve.threading, "Thread") as thread:
            self.assertEqual(daemon.stop(4), daemon.cli.return_value)
        self.assertEqual(daemon.stopping, set())
        thread.assert_not_called()

    def test_a_slow_stop_request_holds_no_other_run(self):
        """The request-only stop waits on the ledger: the daemon's lock stays free meanwhile (#5012), and a duplicate
        stop of the same run waits for the first's answer."""
        daemon = new_daemon()
        asked, answer = threading.Event(), threading.Event()

        def cli(*args):
            asked.set()
            answer.wait(5)
            return {"paper_id": 4, "state": "stopping"}
        daemon.cli = mock.Mock(side_effect=cli)
        thread = threading.Thread  # the stop's own thread is replaced below, not these
        with mock.patch.object(serve.threading, "Thread"):
            first = thread(target=daemon.stop, args=(4,))
            first.start()
            self.assertTrue(asked.wait(5))
            self.assertTrue(daemon.lock.acquire(blocking=False))
            daemon.lock.release()
            duplicate = thread(target=daemon.stop, args=(4,))
            duplicate.start()
            duplicate.join(0.1)
            self.assertTrue(duplicate.is_alive())
            answer.set()
            first.join(5)
            duplicate.join(5)
        self.assertEqual(daemon.cli.call_count, 1)
        self.assertEqual(daemon.stopping, {4})

    def test_a_command_that_times_out_or_cannot_run_is_that_run_s_failure(self):
        with tempfile.TemporaryDirectory() as name:
            daemon = self.daemon(Path(name))
            del daemon.cli  # the real one
            daemon.ledger, daemon.product = "isolated", Path(name)
            daemon.runs.return_value = {"runs": [{"paper_id": i, "state": "ended"} for i in (1, 2)]}
            paused(Path(name) / "out")
            for error in (subprocess.TimeoutExpired(["paper", "--secret"], 1), OSError("no process")):
                with self.subTest(error=error), redirect_stderr(io.StringIO()), \
                        mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                        mock.patch.object(serve.subprocess, "run", side_effect=error) as command:
                    daemon.seal_found()
                    self.assertEqual(command.call_count, 2, "the second run is tried too")
                    self.assertEqual(daemon.recovery_failures[1], {
                        "code": "PAPER_FAILED", "message": f"paper resume failed: {type(error).__name__}"})

    def test_a_failed_pass_does_not_end_the_sealing_thread(self):
        with tempfile.TemporaryDirectory() as name:
            daemon = self.daemon(Path(name))
            daemon.runs.side_effect = OSError("no connection")
            with redirect_stderr(io.StringIO()) as err, \
                    mock.patch.object(serve.time, "sleep", side_effect=[None, None, KeyboardInterrupt]), \
                    self.assertRaises(KeyboardInterrupt):
                daemon.seal_ended()
            self.assertEqual(err.getvalue().count("paper sealing: OSError"), 2)

    def test_the_runs_listing_carries_a_failed_recovery_on_ended_and_unsealed_runs_only(self):
        """The release tick's probe reads `recovery: {code, message}` from /api/paper/runs (#2628)."""
        failure = {"code": "PAPER_RECOVERY_UNAVAILABLE", "message": "journal has a tail"}
        daemon = self.daemon(Path("/nonexistent"))
        daemon.stopping, daemon.starting, daemon.journals, daemon.listed = set(), set(), {}, None
        daemon.recovery_failures = {paper_id: failure for paper_id in (1, 2, 3, 4)}
        daemon.journal = mock.Mock(return_value=serve.Journal())
        listed = {"runs": [{"paper_id": 1, "state": "ended"}, {"paper_id": 2, "state": "unsealed"},
                           {"paper_id": 3, "state": "running"}, {"paper_id": 4, "state": "sealed"}]}
        with tempfile.TemporaryDirectory() as name, \
                mock.patch.object(runs, "listing", return_value=listed), \
                mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                mock.patch.object(serve, "readings", side_effect=lambda row, journal: {}):
            found = {run["paper_id"]: run for run in serve.Daemon._runs(daemon)["runs"]}
        self.assertEqual(found[1]["recovery"], failure)
        self.assertEqual(found[2]["recovery"], failure)
        self.assertNotIn("recovery", found[3], "a running run has recovered")
        self.assertNotIn("recovery", found[4], "a sealed run is done")
        self.assertIsNone(found[3]["recovery_declared"], "no `started` line yet")

    def test_the_listing_says_whether_the_source_declares_recovery_as_its_runner_journalled_it(self):
        """The Paper page marks a running run that an interruption ends: the runner's verdict on the `started` line
        (engine.paper_session.declares_recovery); nothing before that line, nor for a line without the key."""
        for lines, expected in (([{"kind": "waiting"}], None),
                                ([{"kind": "started"}], None),
                                ([{"kind": "started", "recovery_declared": False}], False),
                                ([{"kind": "started", "recovery_declared": True}], True)):
            daemon = self.daemon(Path("/nonexistent"))
            daemon.stopping, daemon.starting, daemon.journals, daemon.listed = set(), set(), {}, None
            daemon.recovery_failures = {}
            daemon.journal = mock.Mock(return_value=journal_of(lines))
            with self.subTest(lines=lines), tempfile.TemporaryDirectory() as name, \
                    mock.patch.object(runs, "listing", return_value={"runs": [{"paper_id": 1, "state": "running"}]}), \
                    mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                    mock.patch.object(serve, "readings", side_effect=lambda row, journal: {}):
                self.assertIs(serve.Daemon._runs(daemon)["runs"][0]["recovery_declared"], expected)

    def test_the_listing_names_a_held_runs_positions_without_a_working_stop_until_they_close(self):
        """User 2026-11-17 (keep it held, notify at once): a position whose `protection_gap` was journalled after the
        held start and which has not closed since is unprotected; a gap before it, a closed position and a source
        that declares recovery are not."""
        gap = lambda key, at: {"kind": "protection_gap", "wall_ns": at, "position_id": key,  # noqa: E731
                               "instrument_id": "BTCUSDT-PERP.BINANCE", "since_ns": at - 5}
        lines = [gap("P-0", 10), {"kind": "resumed", "wall_ns": 20},
                 gap("P-1", 30), gap("P-2", 31), gap("P-4", 15),  # the host's clock stepped back
                 {"kind": "position", "wall_ns": 40, "position_id": "P-2", "type": "PositionClosed"},
                 {"kind": "position", "wall_ns": 41, "position_id": "P-1", "type": "PositionChanged",
                  "side": "LONG", "quantity": "0.5"},
                 gap("P-3", 42), {"kind": "position", "wall_ns": 43, "position_id": "P-3", "type": "PositionChanged",
                                  "side": "FLAT", "quantity": "0"}]
        for declared, since, named in ((False, 20, ["P-1", "P-4"]), (True, None, [])):
            daemon = self.daemon(Path("/nonexistent"))
            daemon.stopping, daemon.starting, daemon.journals, daemon.listed = set(), set(), {}, None
            daemon.recovery_failures = {}
            journalled = [{"kind": "started", "recovery_declared": declared}, *lines]
            daemon.journal = mock.Mock(return_value=journal_of(journalled))
            with tempfile.TemporaryDirectory() as name, \
                    mock.patch.object(runs, "listing", return_value={"runs": [{"paper_id": 1, "state": "running"}]}), \
                    mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                    mock.patch.object(serve, "readings", side_effect=lambda row, journal: {}):
                run = serve.Daemon._runs(daemon)["runs"][0]
            self.assertEqual(run["held_since"], since)
            self.assertEqual([item["position_id"] for item in run["unprotected"]], named)
            if named:
                self.assertEqual(run["unprotected"][0], {"position_id": "P-1", "instrument_id": "BTCUSDT-PERP.BINANCE",
                                                         "since_ns": 25})
        # A source declaring recovery is held once its recovery crossed a funding settlement: `resumed`, at once the
        # PAPER_RECOVERY_UNAVAILABLE refusal, then a bar (#4131). The daemon's journal keeps no bars, yet reads the
        # hold from the bar after the refusal on, as `paper compare` does; a bar before the refusal is a recovery
        # refused and stopped, not held.
        bar = lambda at: {"kind": "bar", "instrument_id": "BTCUSDT-PERP.BINANCE", "ts_event": at, "wall_ns": at}  # noqa: E731
        started, resumed = {"kind": "started", "recovery_declared": True, "wall_ns": 1}, {"kind": "resumed", "wall_ns": 20}
        refusal = {"kind": "refusal", "code": "PAPER_RECOVERY_UNAVAILABLE", "reason": "held", "wall_ns": 21}
        for steps, expected in (([[started, bar(2), resumed, refusal], [bar(22)], [gap("P-1", 30)]],
                                 [(None, []), (20, []), (20, ["P-1"])]),
                                ([[started, resumed, bar(22), refusal], [gap("P-1", 30)]], [(None, []), (None, [])])):
            daemon = self.daemon(Path("/nonexistent"))
            daemon.stopping, daemon.starting, daemon.journals, daemon.listed = set(), set(), {}, None
            daemon.recovery_failures = {}
            seen = []
            with self.subTest(steps=steps), tempfile.TemporaryDirectory() as name, \
                    mock.patch.object(runs, "listing", return_value={"runs": [{"paper_id": 1, "state": "running"}]}), \
                    mock.patch.object(runs, "run_dir", return_value=Path(name)), \
                    mock.patch.object(serve, "readings", side_effect=lambda row, journal: {}):
                (Path(name) / "out").mkdir()
                for step in steps:
                    with (Path(name) / "out" / "events.jsonl").open("a") as file:
                        file.writelines(json.dumps(line) + "\n" for line in step)
                    daemon.listed = None
                    run = serve.Daemon._runs(daemon)["runs"][0]
                    seen.append((run["held_since"], [item["position_id"] for item in run["unprotected"]]))
                self.assertEqual(seen, expected)
                self.assertEqual(run_journal.Reading.of(read_lines(Path(name) / "out" / "events.jsonl", 0)[1]).held_since,
                                 expected[-1][0], "paper compare reads the same hold from the whole journal")


def paused(output: Path) -> None:
    """What the runner leaves when it pauses: a published checkpoint and no dirty marker (paper_checkpoint)."""
    (output / "recovery").mkdir(parents=True, exist_ok=True)
    (output / "recovery/current.json").write_text("{}")


def long_journal(minutes: int) -> list[dict]:
    """`journal()` and then a snapshot and a BTCUSDT bar a minute."""
    return [*journal(), *(item for at in range(3, minutes) for item in (
        snapshot(START + at * MINUTE, "99990", "25"),
        line("bar", START + at * MINUTE + 1, instrument_id="BTCUSDT-PERP.BINANCE", ts_event=START + at * MINUTE - 10**6)))]


def settled(read: list) -> None:
    """Wait until `read` stops growing: a stream's reads have ended."""
    seen = -1
    for _ in range(50):
        time.sleep(0.2)
        if len(read) == seen:
            return
        seen = len(read)


def pool_journal(minutes: int) -> list[dict]:
    """`long_journal()` and an ETHUSDT kline event and bar a minute, the bars no stream of BTCUSDT sends."""
    eth = "ETHUSDT-PERP.BINANCE"
    return [*long_journal(minutes), *(item for at in range(3, minutes) for item in (
        kline(START + at * MINUTE + 2, eth, START + at * MINUTE, 1),
        line("bar", START + at * MINUTE + 3, instrument_id=eth, ts_event=START + at * MINUTE, close="3900.5")))]


def events(response) -> tuple[str, object]:
    kind = data = None
    while True:
        raw = response.fp.readline().decode().rstrip("\n")
        if raw.startswith("event: "):
            kind = raw[7:]
        elif raw.startswith("data: "):
            data = json.loads(raw[6:])
        elif raw == "" and kind:
            return kind, data


class CompareOutputTests(unittest.TestCase):
    """The temporary directory is a host directory that outlives the daemon: only the output read is kept."""

    def daemon(self, root):
        daemon = new_daemon(profile=SimpleNamespace(database="paper"))
        daemon.requested.root, daemon.parity.root = root, root / "in-run"
        return daemon

    def compare(self, daemon, stamp, fails=None, during=None, preliminary=False):
        def cli(*args, **kwargs):
            if args[0] == "delete":
                return {"paper_id": 3}
            output = Path(args[args.index("--output") + 1])
            output.mkdir()
            (output / "replay").mkdir()
            if during:  # what the replay writes after it lands in its output again
                during()
                output.mkdir(exist_ok=True)
            if fails:
                raise fails
            (output / "comparison.json").write_text(json.dumps({"format": comparison.FORMAT, "output": output.name}))
        daemon.cli = mock.Mock(side_effect=cli)
        thread = mock.Mock(side_effect=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
        with mock.patch.object(db, "connect"), mock.patch.object(records, "read_paper_run"), \
                mock.patch.object(records, "seal_of", return_value={"status": "valid"}), \
                mock.patch.object(serve.threading, "Thread", thread), \
                mock.patch.object(serve.time, "strftime", return_value=stamp):
            daemon.requested.compare(3, preliminary)

    def test_a_remote_runs_comparison_is_kept_apart_and_needs_a_registration(self):
        """A remote run's ID is the host's: its comparison never takes the place of a local run's of the same ID."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            daemon = self.daemon(root)
            with self.assertRaises(serve.Failure) as refused:
                daemon.requested.compare(3, remote=True)
            self.assertEqual(refused.exception.body["code"], "EXEC_REMOTE_UNCONFIGURED")
            def register(host):
                registration = root.parent / f"{root.name}-registration"
                registration.mkdir(exist_ok=True)
                (registration / "host.json").write_text(json.dumps({"host": host, "port": 22, "user": "trade-exec"}))
                for name in ("known_hosts", "id_ed25519"):
                    (registration / name).write_text("")
                return registration
            daemon.remote = register("exec.example")
            self.addCleanup(shutil.rmtree, daemon.remote, True)
            self.compare(daemon, "20261109T000001Z")
            asked = []

            def remote_cli(*args, **kwargs):
                asked.append(args)
                output = Path(args[args.index("--output") + 1])
                output.mkdir()
                (output / "comparison.json").write_text(json.dumps({"format": comparison.FORMAT, "remote": True}))
            daemon.cli = mock.Mock(side_effect=remote_cli)
            thread = mock.Mock(side_effect=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
            with mock.patch.object(db, "connect", side_effect=AssertionError("no local record is read")), \
                    mock.patch.object(serve.threading, "Thread", thread), \
                    mock.patch.object(serve.time, "strftime", return_value="20261109T000002Z"):
                daemon.requested.compare(3, remote=True)
            self.assertEqual(asked[0][asked[0].index("--remote") + 1], str(daemon.remote))
            self.assertEqual(daemon.requested.compared(3, remote=True)["result"]["remote"], True)
            self.assertNotIn("remote", daemon.requested.compared(3)["result"])
            self.assertTrue((root / "3-20261109T000001Z").exists())
            register("other.example")  # another host's run 3 is another run
            self.assertEqual(daemon.requested.compared(3, remote=True)["state"], "none")

    def test_a_comparison_keeps_only_the_latest_output_and_a_delete_removes_it(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            daemon = self.daemon(root)
            (root / "3-20261108T000000Z").mkdir()  # left by an interrupted daemon
            (root / "3-20261107T000000Z").mkdir()
            for stamp in ("20261107T000000Z", "20261108T000000Z"):
                (root / f"3-{stamp}" / "comparison.json").write_text(json.dumps({"format": comparison.FORMAT, "at": stamp}))
            self.assertEqual(daemon.requested.compared(3)["result"]["at"], "20261108T000000Z")
            (root / "31-20261108T000000Z").mkdir()  # another run's
            during = []

            def asked_again():
                during.extend((daemon.requested.compare(3, preliminary=True), daemon.requested.compared(3)))
            self.compare(daemon, "20261109T000001Z", during=asked_again)
            self.assertEqual(during, [{"paper_id": 3, "state": "comparing"},
                                      {"paper_id": 3, "state": "comparing", "started": mock.ANY}])
            daemon.cli.assert_called_once()
            self.assertNotIn("--preliminary", daemon.cli.call_args.args)
            self.assertEqual(sorted(path.name for path in root.iterdir()), ["3-20261109T000001Z", "31-20261108T000000Z"])
            self.assertEqual(daemon.requested.compared(3)["result"], {"format": comparison.FORMAT, "output": "3-20261109T000001Z"})
            (root / "3-20261109T000001Z" / "comparison.json").write_text(json.dumps({"format": "run-reconcile@2026-11-12"}))
            self.assertEqual(daemon.requested.compared(3)["state"], "none", "an older format is replayed again")
            for unread in ('{"format": "', "[]"):  # truncated, or not an object
                (root / "3-20261109T000001Z" / "comparison.json").write_text(unread)
                try:
                    state = daemon.requested.compared(3)["state"]
                except (ValueError, AttributeError) as exc:  # the view refused it, for good
                    state = type(exc).__name__
                self.assertEqual(state, "none", "one unread is replayed again")
            (root / "3-20261109T000001Z" / "comparison.json").write_text(json.dumps({"format": comparison.FORMAT}))

            self.compare(daemon, "20261109T000002Z", fails=serve.Failure(500, "PAPER_FAILED", "TimeoutExpired"),
                         preliminary=True)
            self.assertIn("--preliminary", daemon.cli.call_args.args)
            self.assertEqual(sorted(path.name for path in root.iterdir()), ["3-20261109T000001Z", "31-20261108T000000Z"])
            self.assertEqual(daemon.requested.compared(3)["error"]["message"], "TimeoutExpired")
            self.assertEqual(self.daemon(root).requested.compared(3)["state"], "done", "the earlier result, after a restart")

            blocked = root / "blocked"
            blocked.write_text("")  # a root that cannot be made, as on a full disk
            daemon.requested.root = blocked
            self.compare(daemon, "20261109T000003Z")
            self.assertEqual(daemon.requested.compared(3)["error"],
                             {"code": "PAPER_FAILED", "message": "FileExistsError"}, "it can be asked again")
            blocked.unlink()
            daemon.requested.root = root

            # Gate B's, from the run's days running
            (daemon.parity.root / "3-86400000000000").mkdir(parents=True)
            (daemon.parity.root / "31-86400000000000").mkdir()
            (daemon.parity.root / "3-unjudged.json").write_text("{}")
            daemon.comparisons.hold(daemon.parity.place(3), {"state": "agrees", "boundary_ns": 86400000000000})
            daemon.cli = mock.Mock(return_value={"paper_id": 3})
            daemon.delete(3)
            self.assertEqual(sorted(path.name for path in root.iterdir()), ["31-20261108T000000Z", "in-run"])
            self.assertEqual([path.name for path in daemon.parity.root.iterdir()], ["31-86400000000000"])
            self.assertEqual(daemon.parity.of(3), {"state": "none"})

            daemon = self.daemon(root)
            self.compare(daemon, "20261109T000004Z", during=lambda: daemon.delete(3))  # it ends after the delete
            daemon.cli.assert_any_call("delete", "--paper-id", "3")
            self.assertEqual(sorted(path.name for path in root.iterdir()), ["31-20261108T000000Z", "in-run"])
            self.assertEqual(daemon.requested.compared(3), {"paper_id": 3, "state": "none"})


def resumed(lines: list[dict], resume: serve.Resume, listed: int = 0) -> list[dict]:
    """serve.resumed of `lines` as one chunk, flattened."""
    return [item for chunk in serve.resumed([lines], resume, listed) for item in chunk]


class ResumeTests(unittest.TestCase):
    def test_a_resume_leaves_out_the_lines_and_bars_the_page_holds(self):
        whole = journal()
        held = [item for item in whole if item["kind"] != "bar"][:3]
        resume = serve.Resume(3, held[-1]["wall_ns"], START + MINUTE - 10**6)
        rest = list(resumed(whole, resume))
        after = whole.index(held[-1])
        self.assertEqual(rest, [item for at, item in enumerate(whole)
                                if (item["ts_event"] > resume.bars if item["kind"] == "bar" else at > after)])
        self.assertLess(len(rest), len(whole))
        self.assertEqual([item["kind"] for item in resumed(whole, serve.Resume(0, 0, 0))], [item["kind"] for item in whole])

    def test_a_page_whose_journal_differs_is_not_resumed(self):
        whole, last = journal(), [item for item in journal() if item["kind"] != "bar"][2]["wall_ns"]
        for resume in (serve.Resume(99, last, 0), serve.Resume(3, last + 5_000, 0)):
            with self.subTest(resume=resume), self.assertRaises(serve.NotThePage):
                self.assertFalse(paper_journal.holds(whole, resume))
                list(resumed(whole, resume))
        # The page's times are doubles: 256 ns off is still its journal.
        self.assertTrue(paper_journal.holds(whole, serve.Resume(3, last - 256, 0)))
        self.assertTrue(resumed(whole, serve.Resume(3, last - 256, 0)))

    def test_a_resume_from_a_mark_of_the_followed_journal_is_the_resume_from_its_start(self):
        """#4194: a resumed stream reads the journal from the followed journal's last mark the page holds, not whole."""
        with tempfile.TemporaryDirectory() as root, mock.patch.object(paper_journal, "CHUNK_BYTES", 512):
            path = Path(root, "events.jsonl")
            write(path, long_journal(40))
            whole, followed = read_lines(path, 0)[1], serve.Journal()
            followed.read(path)
            self.assertGreater(len(followed.marks), 10)
            listed = [item for item in whole if item["kind"] not in paper_journal.NOT_LISTED]
            for held, bars in ((len(listed) - 1, START + 38 * MINUTE), (len(listed) // 2, START + 10 * MINUTE), (5, 0),
                               (len(listed) - 1, 0)):
                resume = serve.Resume(held, listed[held - 1]["wall_ns"], bars)
                offset, count, before, _ = paper_journal.resume_point(path, followed.marks, resume) or (-1,) * 4
                self.assertEqual(list(resumed(whole[count:], resume, before)), list(resumed(whole, resume)))
                # #4662: a contract's bars before the page's last mark read by their offsets, the rest from that mark on
                iid = "BTCUSDT-PERP.BINANCE"
                at, lines, held_lines, indexed = paper_journal.resume_point(path, followed.marks, resume, followed.bars_at[iid])
                self.assertLessEqual(offset, at)
                found = [item for chunk in serve.resumed(paper_journal.bars_from(path, indexed, iid, [whole[lines:]]), resume,
                                                         held_lines) for item in chunk]
                self.assertEqual(sorted(found, key=whole.index), list(resumed(whole, resume)))
                self.assertIsNone(paper_journal.resume_point(path, followed.marks, serve.Resume(held, resume.last + 5_000, bars)))
                for offset, count, before, newest in followed.marks:
                    if before < resume.lines and newest <= resume.bars + paper_journal.PRECISION:
                        with self.subTest(held=held, offset=offset):
                            self.assertEqual(whole[count:], read_lines(path, offset)[1])
                            self.assertEqual(list(resumed(whole[count:], resume, before)),
                                             list(resumed(whole, resume)))
            # A page holding nothing resumes before the run wrote its journal: nothing to read yet, no error.
            missing, empty = Path(root, "none.jsonl"), serve.Resume(0, 0, 0)
            start = paper_journal.resume_point(missing, [], empty, [])
            self.assertEqual(list(paper_journal.bars_from(missing, start[3], iid, [])), [])


    def test_lines_dropped_unparsed_are_those_the_batch_drops(self):
        """#4609: sent_chunks drops kline events and other contracts' bars on their bytes; the batch is the same."""
        eth = "ETHUSDT-PERP.BINANCE"
        odd = [line("order", START + 5, detail={"kind": "bar", "instrument_id": eth}),  # nested: not a bar
               line("log", START + 6, message='"kind": "bar" {'),  # the text inside a string
               {"kind": "bar", "wall_ns": "late", "instrument_id": eth, "ts_event": 1, "close": "1"},  # unreadable
               {"kind": "kline_events", "wall_ns": 1.5, "ts_event": 1, "sent_ms": []}]  # unreadable
        lines = [*long_journal(6), *odd, *(item for at in range(3, 6) for item in (
            kline(START + at * MINUTE + 2, eth, START + at * MINUTE, 1),
            line("bar", START + at * MINUTE + 3, instrument_id=eth, ts_event=START + at * MINUTE, close="3900.5")))]
        with tempfile.TemporaryDirectory() as root, mock.patch.object(paper_journal, "CHUNK_BYTES", 512):
            path = Path(root, "events.jsonl")
            write(path, lines, '{"kind": "bar", "wall_ns": 9')
            whole = read_lines(path, 0)[1]
            for instrument in ("BTCUSDT-PERP.BINANCE", eth, "SOLUSDT-PERP.BINANCE", None):
                chunks = list(paper_journal.sent_chunks(path, 0, instrument))
                with self.subTest(instrument=instrument):
                    self.assertEqual(serve.batch([item for _, chunk, _ in chunks for item in chunk], instrument),
                                     serve.batch(whole, instrument))
                    self.assertEqual(sum(count for _, _, count in chunks), len(whole))
                    self.assertEqual(chunks[-1][0], read_lines(path, 0)[0])


@unittest.skipUnless(BINARY, SKIP)
class EquityTailTests(unittest.TestCase):
    def test_a_streams_readings_carry_only_the_equity_points_it_has_not_sent(self):
        minute = [[START + index * MINUTE, 100_000.0 + index] for index in range(4320)]  # three days
        first = serve.equity_tail(None, {"fills": 0, "equity": minute[:-1]})
        self.assertEqual((first["equity_from"], first["equity"]), (0, minute[:-1]))
        later = serve.equity_tail(minute[:-1], {"fills": 0, "equity": minute})
        self.assertEqual((later["equity_from"], later["equity"], later["fills"]), (4319, minute[-1:], 0))
        self.assertLess(len(json.dumps(later)), 100, "a minute sends its point, not the whole path")
        settled = [*minute[:-2], [minute[-2][0], 99_000.0], minute[-1]]  # funding journalled after its snapshot
        self.assertEqual(serve.equity_tail(minute[:-1], {"equity": settled})["equity_from"], 4318)


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.service = Service()
        self.addCleanup(self.service.close)
        research = self.service.ledger("research")
        self.profile = self.service.ledger("paper", holds="paper")
        strategies.publish_candidate(research, source("start"), "start", "Fixture", "template root")
        with db.connect(research, "reader") as published:
            records.copy_source(self.profile, published, "start@1")
        with db.connect(self.profile, "writer") as conn:
            self.row = records.open_paper_run(conn, sha(source("start")), "ghcr.io/x/y@sha256:" + "0" * 64,
                                              ["BTCUSDT", "ETHUSDT"], "2026-03-01", {"candidate": "start@1"}, "p:1")
        self.out = runs.run_dir(self.profile, self.row["paper_id"]) / "out"
        self.out.mkdir(parents=True)
        # no host reading: the listing's memory needs no Docker (paper.memory.BUDGET_DEFAULT)
        for patcher in (mock.patch.object(runs, "containers", return_value=[]),
                        mock.patch.object(runs, "_meminfo", return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.daemon = serve.Daemon("paper", None, Path("."), research="research")
        self.server, self.port = server(self.daemon)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_a_stream_follows_the_journal_for_one_contract_and_ends_at_the_seal(self):
        eth = line("bar", START + MINUTE, instrument_id="ETHUSDT-PERP.BINANCE", ts_event=START + MINUTE - 10**6)
        write(self.out / "events.jsonl", [*journal(), eth])
        (self.out / "state.json").write_text(json.dumps({"positions": [], "orders": []}), encoding="utf-8")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", f"/api/paper/runs/{self.row['paper_id']}/stream?symbol=BTCUSDT", headers={"Host": HOST})
        response = conn.getresponse()
        self.addCleanup(conn.close)
        kind, first = events(response)
        self.assertEqual((kind, first), ("lines", journal()))
        self.assertEqual(events(response), ("loaded", {}))
        self.assertEqual(events(response), ("state", {"positions": [], "orders": []}))
        kind, live = events(response)
        self.assertEqual((kind, live["fills"], len(live["equity"]), live["equity_from"]), ("readings", 1, 3, 0))
        later = [snapshot(START + 3 * MINUTE, "99990", "25"), eth]
        write(self.out / "events.jsonl", later)
        self.assertEqual(events(response), ("lines", later[:1]))
        capture = "".join(json.dumps(item) + "\n" for item in [*journal(), eth, *later]).encode()
        with db.connect(self.profile, "writer") as writer:
            records.seal_paper_run(writer, self.row["paper_id"], {
                "seal.json": b'{"status": "complete"}', "events/2026-10-25.jsonl.gz": gzip.compress(capture, mtime=0)})
        self.daemon.listed = None
        self.assertEqual(events(response), ("lines", []), "nothing the stream had not sent")
        self.assertEqual(events(response), ("failures", []))
        self.assertEqual(events(response)[0], "readings")
        self.assertEqual(events(response), ("end", {"status": "complete"}))

    def test_a_stream_sealed_after_its_directory_went_sends_the_sealed_tail_before_the_end(self):
        write(self.out / "events.jsonl", journal())
        response = self.stream()
        self.assertEqual(events(response), ("lines", [item for item in journal() if item["kind"] != "bar"]))
        self.assertEqual(events(response)[0], "closes")
        self.assertEqual(events(response), ("loaded", {}))
        self.assertEqual(events(response)[0], "readings")
        later = [snapshot(START + 3 * MINUTE, "99990", "25"),
                 line("bar", START + 3 * MINUTE, instrument_id="BTCUSDT-PERP.BINANCE", ts_event=START + 3 * MINUTE,
                      close="99990")]
        capture = "".join(json.dumps(item) + "\n" for item in [*journal(), *later]).encode()
        with db.connect(self.profile, "writer") as writer:  # the run's last lines reached only its capture
            records.seal_paper_run(writer, self.row["paper_id"], {
                "seal.json": b'{"status": "complete"}', "events/2026-10-25.jsonl.gz": gzip.compress(capture, mtime=0)})
        (self.out / "events.jsonl").unlink()
        self.daemon.listed = None
        self.assertEqual(events(response), ("lines", later[:1]))
        self.assertEqual(events(response), ("closes", {"BTCUSDT": [[START + 3 * MINUTE, 99990.0]]}))
        self.assertEqual(events(response), ("failures", []))
        kind, readings = events(response)
        self.assertEqual((kind, readings["last_bar_ns"]), ("readings", START + 3 * MINUTE))
        self.assertEqual(events(response), ("end", {"status": "complete"}))

    def test_a_run_deleted_while_the_daemon_lists_is_read_once(self):
        with db.connect(self.profile, "writer") as writer:
            records.seal_paper_run(writer, self.row["paper_id"], {"seal.json": b'{"status": "complete"}'})
        listing = runs.listing

        def held_linesthen_deleted(profile):
            found = listing(profile)
            records.delete_paper_run(profile, self.row["paper_id"])
            return found

        with mock.patch.object(runs, "listing", side_effect=held_linesthen_deleted):
            found = self.daemon.runs()
        self.assertEqual([(run["paper_id"], run["seal"]) for run in found["runs"]],
                         [(self.row["paper_id"], {"status": "complete"})])

    def test_the_account_streams_every_contracts_closes_then_the_new_ones(self):
        bar = lambda symbol, minute, close: line("bar", START + minute * MINUTE, instrument_id=f"{symbol}-PERP.BINANCE",
                                                 ts_event=START + minute * MINUTE - 10**6, close=close)
        write(self.out / "events.jsonl", [*journal(), bar("BTCUSDT", 1, "100000.5"), bar("ETHUSDT", 1, "3900")])
        response = self.stream()
        kind, first = events(response)
        self.assertEqual((kind, [item["kind"] for item in first].count("bar")), ("lines", 0))
        self.assertEqual(events(response), ("closes", {"BTCUSDT": [[START + MINUTE - 10**6, 100000.5]],
                                                      "ETHUSDT": [[START + MINUTE - 10**6, 3900.0]]}))
        write(self.out / "events.jsonl", [bar("ETHUSDT", 2, "3901.25")])
        kind, found = events(response)
        while kind != "closes":
            kind, found = events(response)
        self.assertEqual(found, {"ETHUSDT": [[START + 2 * MINUTE - 10**6, 3901.25]]})

    def test_a_refusal_once_the_stream_has_begun_ends_it_without_a_second_response(self):
        write(self.out / "events.jsonl", journal())
        response = self.stream()
        self.assertEqual(events(response)[0], "lines")
        with mock.patch.object(self.daemon, "runs", side_effect=Refusal("LEDGER_UNKNOWN", "no accounts", write_status="not_written")):
            rest = response.read()
        self.assertNotIn(b"HTTP/1.1", rest)

    def test_a_resumed_stream_sends_only_what_follows_what_the_page_holds(self):
        write(self.out / "events.jsonl", journal())
        held = [item for item in journal() if item["kind"] != "bar"]
        later = [snapshot(START + 3 * MINUTE, "99990", "25"), line("bar", START + 3 * MINUTE, instrument_id="BTCUSDT-PERP.BINANCE", ts_event=START + 3 * MINUTE)]
        write(self.out / "events.jsonl", later)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        bars = START + MINUTE - 10**6
        conn.request("GET", f"/api/paper/runs/{self.row['paper_id']}/stream?symbol=BTCUSDT&lines={len(held)}&last={held[-1]['wall_ns']}&bars={bars}",
                     headers={"Host": HOST})
        self.addCleanup(conn.close)
        response = conn.getresponse()
        self.assertEqual(events(response), ("resumed", {"lines": len(held), "bars": bars}))
        self.assertEqual(events(response), ("lines", later))

    def test_a_reconnect_reads_the_journal_from_the_last_point_the_page_holds(self):
        """#4194: a reconnect read the whole journal again, every line parsed, to send what came since."""
        whole = long_journal(40)
        write(self.out / "events.jsonl", whole)
        listed = [item for item in whole if item["kind"] not in paper_journal.NOT_LISTED]
        bars = START + 38 * MINUTE
        read, blocks = [], paper_journal.blocks

        def recorded(path, offset):
            read.append(offset)
            return blocks(path, offset)
        with mock.patch.object(paper_journal, "CHUNK_BYTES", 512):
            self.daemon.runs()  # the daemon follows the running journal
            marks = self.daemon.journals[self.row["paper_id"]].marks
            with mock.patch.object(paper_journal, "blocks", recorded):
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
                conn.request("GET", f"/api/paper/runs/{self.row['paper_id']}/stream?symbol=BTCUSDT&lines={len(listed) - 1}"
                                    f"&last={listed[-2]['wall_ns']}&bars={bars}", headers={"Host": HOST})
                self.addCleanup(conn.close)
                response = conn.getresponse()
                self.assertEqual(events(response), ("resumed", {"lines": len(listed) - 1, "bars": bars}))
                self.assertEqual(events(response), ("lines", [item for item in whole[whole.index(listed[-2]) + 1:]
                                                              if item["kind"] != "bar" or item["ts_event"] > bars]))
        self.assertTrue(read)
        self.assertGreaterEqual(min(read), marks[-3][0], "no read went back further than the marks before the page's point")

    def test_a_long_journals_first_batch_comes_in_parts_parsing_only_what_it_sends(self):
        """#4609: the first batch parsed every journal line, the ~200-contract pool's bars and kline events included, and
        sent nothing before it had read the whole journal: a two-day pool run's stream sent no event for a minute.
        #4659: so did a contract switch, resumed from the journal's start (the page holds no bar of the contract): 12 s
        on a 209-contract pool run. #4662: it reads that contract's bars by their offsets, not the whole journal."""
        whole = pool_journal(60)
        write(self.out / "events.jsonl", whole)
        sent = [item for item in whole if paper_journal._wanted(item, "BTCUSDT-PERP.BINANCE")]
        listed = [item for item in whole if item["kind"] not in paper_journal.NOT_LISTED]
        switch = f"?symbol=BTCUSDT&lines={len(listed)}&last={listed[-1]['wall_ns']}&bars=0"
        parse = run_journal.journal_lines
        # A page holding another journal (one more line, or its last written at another time) gets this one whole.
        for query, expected in (("?symbol=BTCUSDT", sent), (switch, [item for item in sent if item["kind"] == "bar"]),
                                (switch.replace(f"lines={len(listed)}", f"lines={len(listed) + 1}"), sent),
                                (switch.replace("&last=", "&last=9"), sent)):
            parsed: list[dict] = []

            def counted(data):
                found = parse(data)
                parsed.extend(found[0])
                return found
            read, blocks = [], paper_journal.blocks

            def recorded(path, offset):
                for block in blocks(path, offset):
                    read.append(block[0])
                    yield block
            with self.subTest(query=query), mock.patch.object(paper_journal, "CHUNK_BYTES", 1024), \
                    mock.patch.object(serve, "STREAM_SECONDS", 0):
                self.daemon.runs()  # the daemon follows the running journal, every line parsed
                with mock.patch.object(run_journal, "journal_lines", counted), mock.patch.object(paper_journal, "blocks", recorded):
                    response, parts = self.stream(query), []
                    if query == switch:
                        self.assertEqual(events(response), ("resumed", {"lines": len(listed), "bars": 0}))
                    while (found := events(response))[0] == "lines":
                        parts.append(found[1])
                self.assertEqual(found, ("loaded", {}), "the page counts the run loaded once every part is sent")
                self.assertEqual([item for part in parts for item in part], expected)
                self.assertGreater(len(parts), 4, "the first batch is sent as it is read")
                self.assertLess(max(map(len, parts)), len(sent) / 4)
                if query == "?symbol=BTCUSDT":
                    self.assertEqual(parsed, sent, "no other contract's bar, no kline event is parsed")
                if query == switch:
                    mark = max(at for at, _, held, _ in self.daemon.journals[self.row["paper_id"]].marks if held < len(listed))
                    self.assertGreaterEqual(min(read), mark, "the switch reads the journal only from the page's last mark")

    def test_a_contract_switch_stops_reading_once_the_page_has_gone(self):
        """#4659: a resumed stream's read went on to the journal's end after the page had closed it; a page switching
        through contracts piled such reads up."""
        whole = pool_journal(60)
        write(self.out / "events.jsonl", whole)
        listed = [item for item in whole if item["kind"] not in paper_journal.NOT_LISTED]
        query = f"?symbol=ETHUSDT&lines={len(listed)}&last={listed[-1]['wall_ns']}&bars=0"
        read, blocks = [], paper_journal.blocks

        def slow(path, offset):
            for block in blocks(path, offset):
                read.append(block[0])
                time.sleep(0.02)
                yield block
        with mock.patch.object(paper_journal, "CHUNK_BYTES", 1024), mock.patch.object(serve, "STREAM_SECONDS", 0):
            self.daemon.runs()
            total = len(list(blocks(self.out / "events.jsonl", 0)))
            with mock.patch.object(paper_journal, "blocks", slow):
                response = self.stream(query)
                self.assertEqual(events(response)[0], "resumed")
                self.assertEqual(events(response)[0], "lines")
                response.close()
                settled(read)
        self.assertLess(len(read), total / 2, f"{len(read)} of {total} blocks read after the page had gone")
        # A sealed run's switch is resumed once its whole capture is read: a comment each block meanwhile.
        plain = "".join(json.dumps(item) + "\n" for item in whole).encode()
        files = {"seal.json": b'{"status": "complete"}', "events/2026-10-25.jsonl.gz": gzip.compress(plain, mtime=0)}
        with db.connect(self.profile, "writer") as writer:
            records.seal_paper_run(writer, self.row["paper_id"], files)
        read.clear()
        sealed_blocks = run_journal.sealed_blocks

        def slow_sealed(found):
            for block in sealed_blocks(found):
                read.append(len(block))
                time.sleep(0.02)
                yield block
        with mock.patch.object(run_journal, "JOURNAL_BLOCK_BYTES", 1024), \
                mock.patch.object(run_journal, "sealed_blocks", slow_sealed):
            total = len(list(sealed_blocks(files)))
            response = self.stream(query)
            self.assertEqual(response.fp.readline(), b": reading\n")
            response.close()
            settled(read)
        self.assertLess(len(read), total / 2, f"{len(read)} of {total} sealed blocks read after the page had gone")

    def test_a_long_sealed_runs_stream_holds_one_block_of_its_capture_not_the_whole_journal(self):
        """#4614: a sealed run's stream parsed its whole capture into one list; a two-day pool run's (1.2M lines) took
        1.9 GiB, past the controller's 1 GiB limit. #4910: each later stream parsed the whole capture again, every
        contract's bars included, for readings that never change (97 s a page load on the release host)."""
        contracts, minutes = 20, 16 * 60
        bars = [entry for i in range(minutes) for c in range(contracts) for entry in (
            line("bar", START + i * MINUTE + 2, instrument_id=f"C{c}USDT-PERP.BINANCE", ts_event=START + i * MINUTE,
                 ts_init=START + i * MINUTE + 1, close="1.0", volume="10.0"),
            kline(START + i * MINUTE + 1, f"C{c}USDT-PERP.BINANCE", START + i * MINUTE, START + i * MINUTE))]
        plain = "".join(json.dumps(item) + "\n" for item in [*journal(), *bars]).encode()
        with db.connect(self.profile, "writer") as writer:
            records.seal_paper_run(writer, self.row["paper_id"], {
                "seal.json": b'{"status": "complete"}', "events/2026-10-25.jsonl.gz": gzip.compress(plain, mtime=0)})
        listed = [item for item in journal() if item["kind"] not in paper_journal.NOT_LISTED]
        wanted = [item for item in [*journal(), *bars] if paper_journal._wanted(item, "C3USDT-PERP.BINANCE")]
        # #4659: a contract switch (a page holding every line, no bar of the contract) is resumed once the whole capture
        # is read (it has no marks to check the page's journal from but its end), a comment each block meanwhile, so a
        # page that has gone ends the read.
        switch = f"?symbol=C3USDT&lines={len(listed)}&last={listed[-1]['wall_ns']}&bars=0"
        first = ""
        for query in ("?symbol=C3USDT", switch):
            with self.subTest(query=query), mock.patch.object(run_journal, "JOURNAL_BLOCK_BYTES", 64 * 2**10), \
                    mock.patch.object(serve, "STREAM_SECONDS", 0):
                tracemalloc.start()
                try:
                    body = self.stream(query).read().decode()  # the stream ends after `end`
                    first = first if query == switch else body
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                found = [(kind[len("event: "):], json.loads(data[len("data: "):])) for kind, data in
                         (part.split("\n")[:2] for part in body.split("\n\n") if part.startswith("event: "))]
                self.assertLess(peak, len(plain) // 2, f"peak {peak} bytes streaming a {len(plain)}-byte journal")
                kinds = [kind for kind, _ in found]
                self.assertEqual([item for kind, value in found if kind == "lines" for item in value],
                                 [item for item in wanted if item["kind"] == "bar"] if query == switch else wanted)
                if query == switch:
                    self.assertEqual(found[0], ("resumed", {"lines": len(listed), "bars": 0}))
                    self.assertGreater(body.count(": reading\n\n"), 4, "a comment each block of the capture read")
                else:
                    self.assertGreater(kinds.count("lines"), 4, "the first batch is sent as it is read")
                self.assertEqual(kinds[-4:], ["loaded", "failures", "readings", "end"])
                self.assertEqual(found[-2][1]["bars"], contracts * minutes + 1)
        parsed, parse = [], run_journal.journal_lines

        def counted(data):
            found = parse(data)
            parsed.append(len(found[0]))
            return found
        with mock.patch.object(run_journal, "journal_lines", counted), mock.patch.object(serve, "STREAM_SECONDS", 0), \
                mock.patch.object(run_journal, "JOURNAL_BLOCK_BYTES", 64 * 2**10):
            self.assertEqual(self.stream("?symbol=C3USDT").read().decode(), first, "a later stream sends what the first did")
        self.assertLess(sum(parsed), len(bars) // contracts, "only the lines it sends are parsed")

    def stream(self, query: str = "") -> http.client.HTTPResponse:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", f"/api/paper/runs/{self.row['paper_id']}/stream{query}", headers={"Host": HOST})
        self.addCleanup(conn.close)
        return conn.getresponse()

    def test_sealed_stream_preserves_its_observed_bar_count_cutoff_and_late_bars(self):
        """#4193: the sealed stream counted no late bar, whatever its journal held. #4614: read a block at a time,
        its journal pairs a kline event with a bar more than an hour of other contracts' bars later. A capture sealed
        before #5332 has its send times in `kline_event` rows no reader takes: its seal's count stands."""
        iid, close = "BTCUSDT-PERP.BINANCE", START + 2 * MINUTE - 10**6
        others = [line("bar", 0, instrument_id="ETHUSDT-PERP.BINANCE", ts_event=START + minute * MINUTE,
                       ts_init=START + minute * MINUTE + 10**8) for minute in range(3, 70)]
        lines = [line("started", START, source_sha256="s", symbols=["BTCUSDT"], input_start_ns=START), *journal()[1:],
                 kline(0, iid, close, close + 10**9), *others,
                 line("bar", 0, instrument_id=iid, ts_event=close, ts_init=close + 4 * 10**9)]
        self.assertEqual(serve.readings(ROW, journal_of(lines))["late_bars"], 1)
        capture = "".join(json.dumps(item) + "\n" for item in lines).encode()
        stop = START + 5 * MINUTE
        with db.connect(self.profile, "writer") as writer:
            records.seal_paper_run(writer, self.row["paper_id"], {
                "seal.json": json.dumps({"status": "complete", "late_bars": 2, "stopped_ns": stop}).encode(),
                "events/2026-10-25.jsonl.gz": gzip.compress(capture, mtime=0)})
        with mock.patch.object(run_journal, "JOURNAL_BLOCK_BYTES", 512):
            response = self.stream()
            self.assertEqual(events(response)[0], "lines")
            self.assertEqual(events(response)[0], "closes")
            self.assertEqual(events(response), ("loaded", {}))
            self.assertEqual(events(response), ("failures", []))
            kind, readings = events(response)
        self.assertEqual((kind, readings["bars"], readings["last_bar_ns"], readings["late_bars"]),
                         ("readings", 2 + len(others), START + 69 * MINUTE, 2))
        # Due by the seal's stop, not by the last bar the capture holds.
        self.assertEqual(readings["missing_bars"], 2)
        self.assertEqual(events(response), ("end", {"status": "complete", "late_bars": 2, "stopped_ns": stop}))

    def test_the_listing_leaves_the_equity_path_to_the_stream(self):
        write(self.out / "events.jsonl", journal())
        status, listed = request(self.port, "GET", "/api/paper/runs")
        self.assertEqual(status, 200)
        live = listed["runs"][0]["readings"]
        self.assertNotIn("equity", live)
        self.assertEqual(live["fills"], 1)
        self.assertEqual(len(live["outline"]), 3)
        self.assertIsNone(live["held"], "no state.json yet")
        self.assertEqual(len(self.daemon.runs()["runs"][0]["readings"]["equity"]), 3, "the stream still reads it")

    def test_the_listing_carries_the_runners_open_positions(self):
        write(self.out / "events.jsonl", journal())
        position = {"position_id": "P-1", "instrument_id": "BTCUSDT-PERP.BINANCE", "signed_qty": "0.002",
                    "avg_px_open": "100000", "mark": "100100", "unrealized_pnl": "0.2", "realized_pnl": "-0.04"}
        stop = {"client_order_id": "O-1", "instrument_id": "BTCUSDT-PERP.BINANCE", "side": "SELL", "type": "STOP_MARKET",
                "quantity": "0.002", "price": "None", "trigger_price": "99000", "reduce_only": True}  # the held run's protective stop
        held = {"minute_ns": START, "positions": [position], "orders": [stop]}
        (self.out / "state.json").write_text(json.dumps(held), encoding="utf-8")
        _, listed = request(self.port, "GET", "/api/paper/runs")
        self.assertEqual(listed["runs"][0]["readings"]["held"], held)

    def test_an_outline_keeps_the_ends_and_at_most_its_points(self):
        path = [[minute, float(minute)] for minute in range(1000)]
        found = serve.outline(path)
        self.assertEqual((len(found), found[0], found[-1]), (serve.OUTLINE, path[0], path[-1]))
        self.assertEqual(serve.outline(path[:5]), path[:5])

    def test_the_strategys_exceptions_stream_while_it_runs_and_from_the_seal(self):
        write(self.out / "events.jsonl", journal())
        (self.out / serve.FAILURES).write_text(json.dumps(FAILURE) + "\n", encoding="utf-8")
        self.assertEqual(self.daemon.runs()["runs"][0]["readings"]["exceptions"], 4)
        response = self.stream()
        self.assertEqual(events(response)[0], "lines")
        self.assertEqual(events(response), ("closes", {}))
        self.assertEqual(events(response), ("loaded", {}))
        self.assertEqual(events(response), ("failures", [FAILURE]))
        self.assertEqual(events(response)[1]["exceptions"], 4)
        with db.connect(self.profile, "writer") as writer:
            records.seal_paper_run(writer, self.row["paper_id"], {
                "seal.json": b'{"status": "invalid"}',  # a capture keeps the file's tail: its first line is cut
                serve.FAILURES: (json.dumps(FAILURE)[40:] + "\n" + json.dumps(FAILURE) + "\n").encode(),
                "recovery/dump.rdb": b"the recovery dump", "runner.log": b"the runner's log"})
        read: list[str] = []

        def reading(*arguments):
            found = paper_files(*arguments)
            read.extend(found)
            return found
        paper_files = records.paper_files
        with mock.patch.object(records, "paper_files", side_effect=reading):
            response = self.stream()
            self.assertEqual(events(response)[0], "lines")
        self.assertEqual(read, [serve.FAILURES], "CF-24: the sealed stream reads the journal and failures alone")
        response = self.stream()
        self.assertEqual(events(response)[0], "lines")
        self.assertEqual(events(response), ("closes", {}))
        self.assertEqual(events(response), ("loaded", {}))
        self.assertEqual(events(response), ("failures", [FAILURE]))
        kind, readings = events(response)
        self.assertEqual((kind, readings["exceptions"]), ("readings", 4))
        self.assertEqual(events(response), ("end", {"status": "invalid"}))
