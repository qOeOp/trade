"""If this fails, a paper run's record no longer says what happened: its readings miss the funding Sandbox
does not settle, a crashed or foreign run reads as complete, the journal is not kept by UTC day with
stable bytes, a declared run cannot be sealed exactly once, a run starts from a source the research
ledger never published, Paper records reach the research ledger, or the user's deletion of a sealed run
takes more than that run."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import tracemalloc
import unittest
from unittest import mock

from engine import kline_events
from ledger import db, paper, strategies
from crosscheck import run_journal
from shared import clock
from tests.ledger.dolt import BINARY, DAY, SKIP, Service, sha, source
from tests.helpers import refused


SOURCE = "a" * 64
START = int(datetime(2026, 10, 25, 23, 58, tzinfo=UTC).timestamp()) * 10**9
MINUTE = 60 * 10**9


def line(kind: str, wall_ns: int, **fields) -> dict:
    return {"kind": kind, "wall_ns": wall_ns, **fields}


def kline(wall_ns: int, instrument_id: str, ts_event: int, event_ns: int) -> dict:
    """The kline_events line of one contract's close sent at `event_ns` (engine.kline_events.lines)."""
    return line("kline_events", wall_ns, **kline_events.lines([(instrument_id, ts_event, event_ns)])[0])


def snapshot(minute_ns: int, balance: str, unrealized: str | None) -> dict:
    return line("snapshot", minute_ns + MINUTE, minute_ns=minute_ns, balance_total=f"{balance} USDT",
                balance_free=f"{balance} USDT", unrealized_pnl=unrealized)


def summary(**overrides) -> dict:
    found = {"identity": {"source_sha256": SOURCE}, "account": {"starting_balance_usdt": "100000", "default_leverage": "3"},
             "stop_reason": "SIGTERM", "runtime_failures": 0, "started_ns": START, "stopped_ns": START + 4 * MINUTE,
             "balance_total": "99990.00000000 USDT",
             "positions_at_stop": [{"signed_qty": "0.01", "unrealized_pnl": "30.00000000 USDT"}]}
    found.update(overrides)
    return found


def journal() -> list[dict]:
    """Two minutes before 00:00 UTC, a long 0.01 opened, a settlement just after midnight at +0.0001 and
    MARK 100000."""
    return [
        line("started", START, source_sha256=SOURCE),
        line("bar", START + MINUTE, instrument_id="BTCUSDT-PERP.BINANCE", ts_event=START + MINUTE - 10**6),
        line("order", START + MINUTE, type="OrderSubmitted"),
        line("order", START + MINUTE, type="OrderFilled"),
        line("position", START + MINUTE, type="PositionOpened", instrument_id="BTCUSDT-PERP.BINANCE",
             position_id="P-1", signed_qty="0.01"),
        snapshot(START, "100000", "0"),
        snapshot(START + MINUTE, "99990", "10"),
        line("funding_settlement", START + 2 * MINUTE + 30 * 10**9, settlement_ns=START + 2 * MINUTE + 30 * 10**9,
             instrument_id="BTCUSDT-PERP.BINANCE", stream_rate="0.0001",
             mark="100000", positions=[{"signed_qty": "0.01"}]),
        snapshot(START + 2 * MINUTE, "99990", "20"),
        line("data_gap", START + 3 * MINUTE, missing_bars=2),
    ]


ROW = {"paper_id": 7, "source_sha256": SOURCE, "config": {"leverage": "3"}}


class ReadingTests(unittest.TestCase):
    def test_a_settlement_stamped_at_a_minutes_end_counts_from_the_next_minute(self):
        # Binance stamps 00:00 settlements on the whole second; the replay's account row then lands in the next minute
        # (crosscheck.equity), so counting it in the minute before made an unexplained equity minute after each midnight.
        path, _ = run_journal.with_funding([(0, Decimal(100)), (MINUTE, Decimal(100))],
                                           [{"settlement_ns": MINUTE, "funding": Decimal(1)}])
        self.assertEqual(path, [(0, Decimal(100)), (MINUTE, Decimal(101))])

    def test_a_summary_with_another_leverage_than_declared_is_invalid(self):
        account = {"starting_balance_usdt": "100000", "default_leverage": "5"}
        found = run_journal.readings(ROW, journal(), 0, summary(account=account), 0, b"")
        self.assertEqual((found["status"], found["reasons"]), ("invalid", ["LEVERAGE_MISMATCH"]))

    def test_a_clean_run_adds_the_funding_sandbox_does_not_settle(self):
        found = run_journal.readings(ROW, journal(), 0, summary(), 0, b"1 ALLOW 10.0.0.2 'CONNECT fapi.binance.com:443 HTTP/1.1'\n")
        self.assertEqual((found["status"], found["reasons"]), ("complete", []))
        self.assertEqual(Decimal(found["funding_usdt"]), Decimal("-0.1"))  # a long pays 0.01 x 100000 x 0.0001
        self.assertEqual(Decimal(found["final_equity_usdt"]), Decimal("100019.9"))
        self.assertAlmostEqual(found["max_drawdown"], 0.0)
        self.assertEqual([day for day, _ in found["daily_returns"]], ["2026-10-25", "2026-10-26"])
        self.assertAlmostEqual(found["daily_returns"][0][1], 0.0)  # the minute before midnight is flat
        self.assertAlmostEqual(found["total_return"], 0.000199)
        self.assertEqual((found["fills"], found["orders_submitted"], found["bars"]), (1, 1, 1))

    def test_a_run_whose_equity_reached_zero_still_has_its_daily_returns(self):
        """#4983: the day after the account reached 0 returned 0, not a division by zero that left it unsealable."""
        path = [(START, Decimal(100000)), (START + MINUTE, Decimal(0)), (START + 3 * MINUTE, Decimal(0))]
        found = run_journal.readings(ROW, journal(), 0, summary(balance_total="0 USDT", positions_at_stop=[]), 0, b"",
                                     path_and_funding=(path, []))
        self.assertEqual(found["daily_returns"], [["2026-10-25", -1.0], ["2026-10-26", 0.0]])

    def test_missing_bars_counts_each_contract_from_its_input_start_to_its_stop(self):
        """Every close in (T, stop] Binance sent before the stop: a feed late to come up or down before the stop, and
        a contract that never got a bar, are missing too, not only gaps between two received bars (#4216)."""
        def sealed(minutes, symbols=("BTCUSDT",)):
            lines = [line("started", START, source_sha256=SOURCE, symbols=list(symbols), input_start_ns=START)]
            lines += [line("bar", START + m * MINUTE, instrument_id="BTCUSDT-PERP.BINANCE",
                           ts_event=START + m * MINUTE - 10**6) for m in minutes]
            found = run_journal.readings(ROW, lines, 0, summary(stopped_ns=START + 10 * MINUTE + 3 * 10**9,
                                                                positions_at_stop=[]), 0, b"")
            return found["missing_bars"]
        self.assertEqual(sealed([5, 6, 7]), 7)  # minutes 1-4 and 8-10 never came
        self.assertEqual(sealed([1, 2, 3, 5, 6, 7, 8, 9, 10, 10]), 1)  # one gap between received bars; a repeat is one
        self.assertEqual(sealed(range(1, 11), symbols=("BTCUSDT", "ETHUSDT")), 10)  # ETHUSDT never got a bar
        self.assertEqual(sealed(range(1, 11)), 0)
        self.assertEqual(sealed([1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12]), 1, "a bar closing after the last due one fills no gap")
        off_grid = [line("bar", START + m * MINUTE + 30 * 10**9, instrument_id="BTCUSDT-PERP.BINANCE",
                         ts_event=START + m * MINUTE + 30 * 10**9) for m in (1, 2)]
        lines = [line("started", START, source_sha256=SOURCE, symbols=["BTCUSDT", "ETHUSDT"], input_start_ns=START)]
        lines += [line("bar", START + m * MINUTE, instrument_id=f"{symbol}-PERP.BINANCE",
                       ts_event=START + m * MINUTE - 10**6) for symbol, last in (("BTCUSDT", 11), ("ETHUSDT", 10))
                  for m in range(1, last)] + off_grid
        found = run_journal.readings(ROW, lines, 0, summary(stopped_ns=START + 10 * MINUTE + 3 * 10**9,
                                                            positions_at_stop=[]), 0, b"")
        self.assertEqual(found["missing_bars"], 1, "a contract's off-grid bars never offset another's missing one")

    def test_a_delisted_contract_owes_no_bar_after_it_and_the_seal_names_its_settlement(self):
        """#6390: inferred, at another price than the one checked, or not made and why."""
        btc, at = "BTCUSDT-PERP.BINANCE", START + 4 * MINUTE
        lines = [line("started", START, source_sha256=SOURCE, symbols=["BTCUSDT"], input_start_ns=START)]
        lines += [line("bar", START + m * MINUTE, instrument_id=btc, ts_event=START + m * MINUTE - 10**6) for m in (1, 2, 4)]
        ended = line("delisted", at + 10**9, instrument_id=btc, termination_ns=at)
        settled = {"instrument_id": btc, "termination_ns": at, "price": "75321.13", "inferred": True}

        def sealed(*more):
            found = run_journal.readings(ROW, [*lines, *more], 0, summary(stopped_ns=START + 10 * MINUTE + 3 * 10**9,
                                                                         positions_at_stop=[]), 0, b"")
            return found["missing_bars"], [text for text in found["limitations"] if "delisted" in text]
        self.assertEqual(sealed(), (7, []))
        self.assertEqual(sealed(ended), (1, []), "nothing held")
        held = line("position", START, instrument_id=btc, position_id="P-1", type="PositionOpened", signed_qty="0.002")
        self.assertIn("not settled: the run ended before it had a price", sealed(held, ended)[1][0])
        missing, (said,) = sealed(ended, line("settlement", at + MINUTE, **settled))
        self.assertEqual(missing, 1)
        for text in ("BTCUSDT", "75321.13", "inferred"):
            self.assertIn(text, said)
        self.assertNotIn("instead", said)
        self.assertIn("filled it at 75300.00 instead", sealed(ended, line("settlement", at, **settled, filled_at=["75300.00"]))[1][0])
        self.assertIn("not settled: no trade", sealed(held, ended, line("settlement", at, **settled | {
            "price": None, "reason": "no trade"}))[1][0])

    def test_a_late_bar_is_judged_by_its_receipt_and_its_send_time_alone(self):
        """A bar line may come before its close's kline_events or after it, hours apart, more than once, and with either
        time before the close: the host's clock or Binance's may be off. Each repeat of a bar counts."""
        iid, close, second = "BTCUSDT-PERP.BINANCE", START + MINUTE - 10**6, 10**9
        bar = lambda at: line("bar", 0, instrument_id=iid, ts_event=close, ts_init=close + at)  # noqa: E731
        sent = lambda at: kline(0, iid, close, close + at)  # noqa: E731
        for name, lines, late in (
                ("sent before the close", [sent(-second), bar(second), bar(second + 1)], 1),
                ("the same, the bar first", [bar(second), bar(second + 1), sent(-second)], 1),
                ("received before the close", [bar(-180 * second), sent(-182 * second), bar(-180 * second + 1)], 1),
                ("a repeat on each side", [bar(0), bar(3 * second), bar(4 * second), sent(0), bar(5 * second)], 3),
                ("the first send time stands", [bar(3 * second), sent(second), sent(0), bar(3 * second)], 0),
                ("never sent", [bar(3 * second), bar(9 * second)], 0),
                ("no receipt", [line("bar", 0, instrument_id=iid, ts_event=close), sent(0), bar(3 * second)], 1),
                ("25 days late", [bar(25 * 86400 * second), sent(0)], 1)):
            with self.subTest(name):
                self.assertEqual(run_journal.Reading.of(lines).closes.late, late)

    def test_bars_that_never_get_a_send_time_are_kept_in_a_few_bytes_each(self):
        """With the side connection down no bar of a pool gets its E: a month of 209 contracts is 9M of them."""
        closes, count = run_journal.Closes(), 10 * 1440
        tracemalloc.start()
        try:
            for minute in range(count):
                close = START + minute * MINUTE
                closes.bar("BTCUSDT-PERP.BINANCE", close, close + 10**8)
            held = tracemalloc.get_traced_memory()[0]
        finally:
            tracemalloc.stop()
        self.assertLess(held, 8 * count)
        self.assertEqual(closes.came("BTCUSDT-PERP.BINANCE", START, START + count * MINUTE), count - 1)
        self.assertEqual(closes.came("BTCUSDT-PERP.BINANCE", START - 1, START), 1, "none of a later day's")

    def test_a_settlement_held_without_a_mark_is_unknown_not_free(self):
        lines = [item if item["kind"] != "funding_settlement" else {**item, "mark": None} for item in journal()]
        found = run_journal.readings(ROW, lines, 0, summary(), 0, b"")
        self.assertEqual(Decimal(found["funding_usdt"]), Decimal(0))
        self.assertEqual(found["funding_settlements"], 1)
        self.assertIn("1 funding settlement with a position open has no published rate or MARK: its funding is "
                      "unknown and left out of the equity", found["limitations"])
        flat = run_journal.readings(ROW, journal(), 0, summary(), 0, b"")
        self.assertFalse(any("unknown" in text for text in flat["limitations"]))

    def test_a_settlement_takes_the_positions_held_before_the_bar_closing_after_it(self):
        """A replay settles after the bars stamped before the settlement and the fills they caused, before the bar
        stamped after it; the journal's order of bars and position events says the same."""
        iid, other, at = "BTCUSDT-PERP.BINANCE", "ETHUSDT-PERP.BINANCE", START + 2 * MINUTE
        lines = [line("bar", at, instrument_id=iid, ts_event=at - 10**6),
                 line("position", at, type="PositionOpened", instrument_id=iid, position_id="P-1", signed_qty="2"),
                 line("bar", at + MINUTE, instrument_id=other, ts_event=at + MINUTE - 10**6),
                 line("position", at + MINUTE, type="PositionOpened", instrument_id=iid, position_id="P-2",
                      signed_qty="-1"),
                 line("bar", at + MINUTE, instrument_id=iid, ts_event=at + MINUTE - 10**6),
                 line("position", at + MINUTE, type="PositionChanged", instrument_id=iid, position_id="P-1",
                      signed_qty="4.9999999998", quantity="5", side="LONG"),
                 line("position", at + MINUTE, type="PositionClosed", instrument_id=iid, position_id="P-2",
                      signed_qty="0")]
        held = run_journal.Reading.of(lines).positions.held_at({iid: [at, at + 2 * MINUTE]})
        self.assertEqual(held[(iid, at)], {"P-1": Decimal(2), "P-2": Decimal(-1)})
        self.assertEqual(held[(iid, at + 2 * MINUTE)], {"P-1": Decimal(5)})
        found = run_journal.settlements(lines, {iid: [(at, Decimal("0.0001"), Decimal("100.123456789")),
                                                (at + 2 * MINUTE, Decimal("-0.0001"), None)]})
        # Nautilus: each position's notional rounded to 0.00000001, times the rate, rounded half even; a long pays.
        # A position held at a settlement without a MARK has an unknown funding, not none.
        self.assertEqual([item["funding"] for item in found], [Decimal("-0.02002469") + Decimal("0.01001235"), None])

    def test_a_seal_settles_what_binance_published_at_the_mark_a_replay_uses(self):
        at_ms = (START + 2 * MINUTE) // 10**6  # 00:00 UTC
        lines = [line("started", START, source_sha256=SOURCE, input_start_ns=START), *journal()[1:]]
        marks = [[at_ms - 120_000 + 60_000 * i, "0", "0", "0", str(99_000 + i), "0", at_ms - 60_001 + 60_000 * i, "0"]
                 for i in range(3)]
        with mock.patch("market.sources.rest_funding", return_value=[(at_ms, "0.0002")]) as funding, \
                mock.patch("market.sources.rest_klines", return_value=marks) as klines:
            published = run_journal.published_settlements(lines, START + 4 * MINUTE)
        self.assertEqual(funding.call_args.args, ("BTCUSDT", START // 10**6, (START + 4 * MINUTE) // 10**6 + 1))
        self.assertEqual(klines.call_args.args[:3], ("MARK", "BTCUSDT", "1m"))
        # The minute closing 1 ms before the settlement, not the one closing after it.
        self.assertEqual(published, {"BTCUSDT-PERP.BINANCE": [(at_ms * 10**6, Decimal("0.0002"), Decimal(99_001))]})
        settled = run_journal.settlements(lines, published)
        self.assertEqual([item["funding"] for item in settled], [Decimal("-0.198002")])
        with mock.patch("market.sources.rest_funding") as funding:
            self.assertEqual(run_journal.published_settlements(lines[:4], START + 4 * MINUTE), {})
        funding.assert_not_called()  # a run that held nothing asks the exchange nothing

    def test_a_seal_reads_the_marks_of_settlements_a_page_apart_in_one_request(self):
        """Held across nine 8-hour settlements, a seal asks for the MARK minutes of two settlements a request (#4787)
        and reads each settlement's MARK only within its own window: a minute published before the window is never
        its MARK."""
        hour_ms, start_ms = 3_600_000, START // 10**6
        times = [start_ms + 2 * 60_000 + k * 8 * hour_ms for k in range(9)]
        missing = {times[3] - 60_000 * i for i in range(1, 12)}  # the whole window of the fourth settlement
        missing.add(times[5] - 60_000)  # the fifth's own minute: the one before it is its MARK
        requests = []

        def klines(kind, symbol, interval, low, high):
            requests.append((low, high))
            self.assertLessEqual(high - low, run_journal.MARK_PAGE_MS)
            return [[minute, "0", "0", "0", str(minute // 60_000), "0", minute + 59_999, "0"]
                    for minute in range(low, high, 60_000) if minute not in missing]
        lines = [line("started", START, source_sha256=SOURCE, input_start_ns=START), *journal()[1:]]
        with mock.patch("market.sources.rest_funding", return_value=[(at, "0.0001") for at in times]), \
                mock.patch("market.sources.rest_klines", side_effect=klines):
            published = run_journal.published_settlements(lines, (times[-1] + hour_ms) * 10**6)
        marks = [mark for _, _, mark in published["BTCUSDT-PERP.BINANCE"]]
        expected = [Decimal((at - 60_000) // 60_000) for at in times]
        expected[3], expected[5] = None, Decimal((times[5] - 120_000) // 60_000)
        self.assertEqual(marks, expected)
        self.assertEqual(len(requests), 5)

    def test_settlements_read_before_the_capture_seal_the_same_files_with_no_request_under_the_lock(self):
        """#4787: Paper reads Binance's published settlements before it takes the lifecycle lock; the capture under the
        lock asks Binance nothing more and seals the bytes it seals reading them itself."""
        at_ms = (START + 2 * MINUTE) // 10**6
        marks = [[at_ms - 120_000 + 60_000 * i, "0", "0", "0", str(99_000 + i), "0", at_ms - 60_001 + 60_000 * i, "0"]
                 for i in range(3)]
        lines = [line("started", START, source_sha256=SOURCE, input_start_ns=START), *journal()[1:]]
        with tempfile.TemporaryDirectory() as root:
            out = Path(root, "out")
            out.mkdir()
            (out / "events.jsonl").write_text("".join(json.dumps(item) + "\n" for item in lines), encoding="utf-8")
            (out / "summary.json").write_text(json.dumps(summary(stopped_ns=START + 4 * MINUTE)), encoding="utf-8")
            with mock.patch("market.sources.rest_funding", return_value=[(at_ms, "0.0002")]), \
                    mock.patch("market.sources.rest_klines", return_value=marks):
                asked: dict = {}
                run_journal.published_settlements(lines, START + 4 * MINUTE, asked)
                read_itself = run_journal.capture(ROW, out, Path(root, "missing"), None, 0)
            with mock.patch("market.sources.rest_funding") as funding, mock.patch("market.sources.rest_klines") as klines:
                given = run_journal.capture(ROW, out, Path(root, "missing"), None, 0, asked=asked)
        self.assertEqual((funding.called, klines.called), (False, False))
        self.assertEqual(given, read_itself)
        self.assertEqual(json.loads(given["seal.json"])["funding_usdt"], "-0.19800200")

    def test_integrity_fails_on_refused_orders_or_on_an_instance_finding_alone(self):
        """Either a denied or rejected order or one instance's integrity finding fails the audit's integrity (#4801)."""
        row = {**ROW, "symbols": ["BTCUSDT"], "market_day": "2026-10-24"}
        lines = [line("started", START, source_sha256=SOURCE, input_start_ns=START), *journal()[1:]]
        cases = {"clean": ({}, [], True), "refused orders alone": ({"orders_denied_or_rejected": True}, [], False),
                 "a finding alone": ({}, ["ORDER_UNKNOWN"], False)}
        with tempfile.TemporaryDirectory() as name:
            Path(name, "universe.json").write_text(json.dumps({"membership": {}}))
            for label, (extra, findings, passed) in cases.items():
                with self.subTest(label):
                    found = summary(instances={"BTCUSDT-PERP.BINANCE": {"strategy_id": "R1-BTC", "input_start_ns": START,
                                                                         "integrity_findings": findings}}, **extra)
                    audited, _ = run_journal.audit_inputs(row, Path(name), lines, found)
                    self.assertIs(audited["integrity_passed"], passed)

    def test_a_drop_below_the_peak_is_the_drawdown(self):
        lines = journal()[:5] + [snapshot(START + MINUTE, "100000", "1000"), snapshot(START + 2 * MINUTE, "100000", "-100")]
        found = run_journal.readings(ROW, lines, 0, summary(balance_total="100000 USDT", positions_at_stop=[]), 0, None)
        self.assertAlmostEqual(found["max_drawdown"], 1100 / 101000)

    def test_a_run_that_did_not_end_cleanly_keeps_its_reasons_and_is_invalid_only_for_untrusted_evidence(self):
        cases = {
            "no summary, container gone": (journal(), None, None, None, {"SUMMARY_MISSING", "RUNNER_EXIT_UNKNOWN"}, "complete"),
            "crashed": (journal(), None, 1, None, {"SUMMARY_MISSING", "RUNNER_EXIT_NONZERO"}, "complete"),
            "runtime failure": (journal(), summary(runtime_failures=2), 0, None, {"RUNTIME_FAILURES"}, "complete"),
            "node stopped itself": (journal(), summary(stop_reason="node_stopped"), 0, None, {"STOPPED:node_stopped"},
                                    "complete"),
            # A held run (engine.paper) ends once its positions are closed: an ordinary end, not a crash.
            "held until flat": (journal(), summary(stop_reason="HELD_FLAT"), 0, None, set(), "complete"),
            "refused": (journal() + [line("refusal", START + 4 * MINUTE, code="PAPER_EXEC_CLIENT_NOT_SANDBOX")],
                        summary(), 0, None, {"REFUSED:PAPER_EXEC_CLIENT_NOT_SANDBOX"}, "complete"),
            "another source": (journal(), summary(identity={"source_sha256": "b" * 64}), 0, None, {"SOURCE_MISMATCH"},
                               "invalid"),
            "egress denied": (journal(), summary(), 0, b"1 DENY 10.0.0.2 'CONNECT example.com:443 HTTP/1.1'\n",
                              {"EGRESS_DENIED"}, "invalid"),
            "nothing at all": ([], None, None, None, {"JOURNAL_MISSING", "SUMMARY_MISSING", "RUNNER_EXIT_UNKNOWN"},
                               "invalid"),
            "journal could not be written, no summary": (journal(), None, run_journal.JOURNAL_FAILED_EXIT, None,
                                                         {"PAPER_JOURNAL_WRITE_FAILED", "SUMMARY_MISSING",
                                                          "RUNNER_EXIT_NONZERO"}, "complete"),
            "journal could not be written, summary kept": (
                journal(), summary(stop_reason="PAPER_JOURNAL_WRITE_FAILED"), run_journal.JOURNAL_FAILED_EXIT, None,
                {"PAPER_JOURNAL_WRITE_FAILED", "STOPPED:PAPER_JOURNAL_WRITE_FAILED", "RUNNER_EXIT_NONZERO"},
                "complete"),
        }
        for name, (lines, found_summary, exit_code, egress, reasons, status) in cases.items():
            with self.subTest(name):
                found = run_journal.readings(ROW, lines, 0, found_summary, exit_code, egress)
                self.assertEqual((found["status"], set(found["reasons"])), (status, reasons))
        never = run_journal.readings(ROW, [], 0, None, None, None, start_failed=True)
        self.assertEqual((never["status"], set(never["reasons"])),
                         ("complete", {"START_FAILED", "JOURNAL_MISSING", "SUMMARY_MISSING", "RUNNER_EXIT_UNKNOWN"}))

    def test_the_runner_and_the_seal_agree_on_the_exit_status_of_a_failed_journal(self):
        from engine import paper as runner
        self.assertEqual(runner.JOURNAL_FAILED_EXIT, run_journal.JOURNAL_FAILED_EXIT)

    def test_a_runner_killed_from_outside_ends_as_a_stop_with_what_it_journaled(self):
        found = run_journal.readings(ROW, journal(), 0, None, 137, None)
        self.assertEqual((found["status"], found["reasons"], found["stop_reason"]), ("complete", [], "KILLED"))
        self.assertEqual(Decimal(found["final_equity_usdt"]), Decimal("100009.9"))  # 99990 + 20 open, less 0.1 funding
        self.assertEqual(found["stopped_ns"], START + 3 * MINUTE)
        self.assertIn("Killed from outside", found["limitations"][-1])
        # It once counted the summary's open positions, which a run killed before writing one always read as 0.
        self.assertNotIn("positions_open_at_stop", found)
        self.assertNotIn("positions_open_at_stop", run_journal.readings(ROW, journal(), 0, summary(), 0, None))
        asked = journal() + [line("stop_requested", START + 4 * MINUTE, reason="STOP_FILE")]
        waiting = [line("started", START, source_sha256=SOURCE), line("waiting", START, until_ns=START + DAY)]
        cases = {
            "at its memory limit": (journal(), True, 0, {"SUMMARY_MISSING", "RUNNER_EXIT_NONZERO", "OUT_OF_MEMORY"}),
            "after the STOP file asked it to stop": (asked, False, 0, {"SUMMARY_MISSING", "RUNNER_EXIT_NONZERO"}),
            "with runtime failures written": (journal(), False, 2, {"RUNTIME_FAILURES"}),
            "before its first bar": (waiting, False, 0, {"STOPPED_BEFORE_START"}),
        }
        for name, (lines, oom, failures, reasons) in cases.items():
            with self.subTest(name):
                found = run_journal.readings(ROW, lines, 0, None, 137, None, oom_killed=oom, failures=failures)
                self.assertEqual((found["status"], set(found["reasons"])), ("complete", reasons))

    def test_the_seal_audits_the_native_reports_against_the_declaration_and_the_journal(self):
        """engine.audit runs on the reports the runner left, with the window to the minute after the last stop was
        asked, membership as the runner read it (a month file it never read counts for nothing), the declared fees,
        and counts from the journal, not the reports."""
        month = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp()) * 10**9
        row = {**ROW, "symbols": ["BTCUSDT", "ETHUSDT"], "market_day": "2026-10-24",
               "config": {"leverage": "3", "fees": {"maker": "0.0002", "taker": "0.0005"}}}
        lines = [line("started", START, source_sha256=SOURCE, input_start_ns=START),
                 *journal()[1:],
                 line("position", START + 3 * MINUTE, type="PositionClosed", instrument_id="BTCUSDT-PERP.BINANCE",
                      position_id="P-1", realized_pnl="2.5 USDT"),
                 line("order", START + 3 * MINUTE, type="OrderDenied", client_order_id="O-9"),
                 line("membership", START + 3 * MINUTE, symbol="ETHUSDT", month="2026-11", member=True, sha256="0"),
                 line("membership", START + 3 * MINUTE, symbol="BTCUSDT", month="2026-11", member=False, sha256="0"),
                 line("stop_requested", START + 2 * MINUTE, reason="SIGTERM"),
                 line("stop_requested", START + 3 * MINUTE + 10**9, reason="STOP_FILE")]
        found = summary(instances={"BTCUSDT-PERP.BINANCE": {"strategy_id": "R1-BTC", "input_start_ns": START,
                                                             "integrity_findings": []}})
        with tempfile.TemporaryDirectory() as name:
            inputs = Path(name, "inputs")
            (inputs / "membership").mkdir(parents=True)
            (inputs / "universe.json").write_text(json.dumps({"membership": {"BTCUSDT": [[START - DAY, START + 9 * DAY]]}}))
            (inputs / "membership" / "2026-11.json").write_text(json.dumps({"market_day": "x", "members": ["BTCUSDT"]}))
            audited, coverage = run_journal.audit_inputs(row, inputs, lines, found)
            self.assertEqual(run_journal.audit(row, Path(name, "out"), lines, found)["passed"], None)
        self.assertEqual((audited["input_start_utc"], audited["period_end_utc"]),
                         ("2026-10-25T23:58:00Z", "2026-10-26T00:02:00Z"))  # asked at 00:01:01
        self.assertEqual(coverage["membership"]["membership"],
                         {"BTCUSDT": [[START, month]], "ETHUSDT": [[month, clock.month_end(month // clock.MS_NS) * clock.MS_NS]]})
        self.assertEqual((audited["closed_trades"], audited["winning_trades"], audited["denied_orders"],
                          audited["integrity_passed"], audited["final_equity_usdt"]), (1, 1, 1, True, "99990.00000000"))
        self.assertEqual(coverage["export_receipts"]["ETHUSDT"]["assumed"], {"maker_fee": "0.0002", "taker_fee": "0.0005"})
        self.assertEqual([coverage["export_receipts"][symbol]["pieces"][0]["last_bar_ns"] for symbol in ("BTCUSDT", "ETHUSDT")],
                         [START + MINUTE - 10**6, None], "the data ends at the last bar the journal took")
        self.assertEqual(audited["trade_start_by_strategy"], {"R1-BTC": START})
        for result, reason in (({"passed": False}, "AUDIT_FINDINGS"), ({"passed": None}, "AUDIT_NOT_RUN")):
            with self.subTest(reason):
                read = run_journal.readings(ROW, journal(), 0, summary(), 0, b"", audited=result)
                self.assertEqual((read["status"], read["reasons"], read["audit"]), ("complete", [reason], result))

    def test_a_run_stopped_before_any_bar_was_due_is_sealed_not_audited(self):
        """A stop while the runner still waits for T (#4533), or after T before its first bar was due (#4544), leaves
        no data to audit: the seal says AUDIT_NOT_RUN, not the findings of a window that holds no bar. A run with a
        bar due, or one that took a bar not yet due, keeps its audit."""
        waiting = [line("started", START - 5 * MINUTE, source_sha256=SOURCE, input_start_ns=START),
                   line("waiting", START - 5 * MINUTE, until_ns=START)]
        findings = {"passed": False, "findings": [{"code": "DATA_ENDS_WITHOUT_TERMINATION"}], "scope": "x"}
        row = {**ROW, "symbols": ["BTCUSDT"], "market_day": "2026-10-24"}
        bar = [line("bar", START + MINUTE + 2 * 10**8, ts_event=START + MINUTE - 10**6, instrument_id="BTCUSDT-PERP.BINANCE")]
        cases = {"stopped before T": (START - 2 * MINUTE, [], None),
                 "stopped at T+30s, no bar due": (START + 30 * 10**9, [], None),
                 "stopped with one bar due": (START + MINUTE + 30 * 10**9, [], False),
                 "a bar taken, not yet due": (START + MINUTE + 15 * 10**8, bar, False)}
        for name, (stopped, taken, passed) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as root, \
                    mock.patch("engine.audit.audit", return_value=findings) as native:
                (Path(root, "out", "reports")).mkdir(parents=True)
                Path(root, "out", "reports", "orders.csv").write_text("")
                inputs = Path(root, "inputs")
                inputs.mkdir()
                (inputs / "universe.json").write_text(json.dumps({"membership": {"BTCUSDT": [[START - DAY, START + DAY]]}}))
                lines = [*waiting, *taken, line("stop_requested", stopped, reason="STOP_FILE")]
                result = run_journal.audit(row, Path(root, "out"), lines, summary(stopped_ns=stopped))
                self.assertEqual((result["passed"], native.called), (passed, passed is not None))
                read = run_journal.readings(ROW, lines, 0, summary(stopped_ns=stopped), 0, b"", audited=result)
                self.assertEqual(read["reasons"], ["AUDIT_NOT_RUN" if passed is None else "AUDIT_FINDINGS"])
        # An audit that raises anything still seals, not passed (engine.audit records no finding for its own defect).
        for target, error in (("engine.audit.audit", KeyError("audit")), ("engine.audit.audit", AttributeError("audit")),
                              ("crosscheck.run_journal.audit_inputs", KeyError("strategy_id"))):
            with self.subTest(target=target, error=error), tempfile.TemporaryDirectory() as root, \
                    mock.patch(target, side_effect=error):
                (Path(root, "out", "reports")).mkdir(parents=True)
                Path(root, "out", "reports", "orders.csv").write_text("")
                (Path(root, "inputs")).mkdir()
                Path(root, "inputs", "universe.json").write_text(
                    json.dumps({"membership": {"BTCUSDT": [[START - DAY, START + DAY]]}}))
                lines = [*waiting, line("stop_requested", START + MINUTE + 30 * 10**9, reason="STOP_FILE")]
                found = summary(stopped_ns=START + MINUTE + 30 * 10**9)
                result = run_journal.audit(row, Path(root, "out"), lines, found)
                self.assertEqual((result["passed"], result["scope"]),
                                 (None, f"the audit failed: {type(error).__name__}: {error}"))
                self.assertEqual(run_journal.readings(ROW, lines, 0, found, 0, b"", audited=result)["reasons"],
                                 ["AUDIT_NOT_RUN"])

    def test_native_capture_keeps_the_exact_cut_and_interrupted_tail_without_a_second_copy(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "recovery").mkdir()
            raw = b'{ "kind": "bar", "wall_ns": 1793000000000000000 }\n{"partial":'
            (root / "events.jsonl").write_bytes(raw)
            (root / "recovery/current.json").write_bytes(b'{}')
            (root / "recovery/cache.rdb").write_bytes(b'native original')
            with mock.patch.object(run_journal, "_Gzip", wraps=run_journal._Gzip) as compress:
                files = run_journal.capture(ROW, root, root / "missing", None, 1)
            journals = {key: value for key, value in files.items() if key.startswith("events/")}
            self.assertEqual(list(journals), ["events/native-000001.jsonl.gz"])
            self.assertEqual(compress.call_count, 1, "CF-24: no per-day journal is encoded only to be dropped")
            self.assertEqual(journals["events/native-000001.jsonl.gz"], gzip.compress(raw, mtime=0))
            self.assertEqual(json.loads(files["seal.json"])["unreadable_journal_lines"], 1)
            # #6588: a long journal goes on in further files, cut between lines, the same bytes in path order.
            raw = b"".join(b'{"kind": "bar", "wall_ns": %d, "x": "%s"}\n' % (
                START + index, hashlib.sha256(b"%d" % index).hexdigest().encode()) for index in range(3000)) + b'{"partial":'
            (root / "events.jsonl").write_bytes(raw)
            with mock.patch.multiple(run_journal, JOURNAL_BLOCK_BYTES=4096, JOURNAL_FILE_BYTES=1024):
                files = run_journal.capture(ROW, root, root / "missing", None, 1)
            parts = [gzip.decompress(files[name]) for name in sorted(files) if name.startswith("events/")]
            self.assertGreater(len(parts), 2)
            self.assertEqual((b"".join(parts), [part[-1:] for part in parts[:-1]]), (raw, [b"\n"] * (len(parts) - 1)))
            self.assertEqual([item["wall_ns"] - START for item in run_journal.JournalFile(files)], list(range(3000)))

    def test_the_capture_keeps_the_journal_by_utc_day_with_the_same_bytes_each_time(self):
        with tempfile.TemporaryDirectory() as root:
            out, egress = Path(root, "out"), Path(root, "egress.log")
            out.mkdir()
            lines = journal()
            (out / "events.jsonl").write_text("".join(json.dumps(item) + "\n" for item in lines) + '{"kind": "bar", "wa',
                                              encoding="utf-8")
            (out / "summary.json").write_text(json.dumps(summary()), encoding="utf-8")
            (out / "reports").mkdir()
            (out / "reports/order_events.jsonl.gz").write_bytes(b"the order events paper compare reads")
            (out / "reports/fills.csv").write_text("client_order_id\n", encoding="utf-8")
            with mock.patch.object(run_journal, "journal_blocks", wraps=run_journal.journal_blocks) as read:
                first = run_journal.capture(ROW, out, egress, b"log", 0)
            again = run_journal.capture(ROW, out, egress, b"log", 0)
        self.assertEqual(first, again)
        self.assertEqual(read.call_count, 1, "#4734: one pass over the journal takes every reading of the seal")
        # #5806: what a reader asks for, and nothing that only serves the run on disk (summary.json, the csv reports)
        self.assertEqual(sorted(first), ["events/2026-10-25.jsonl.gz", "events/2026-10-26.jsonl.gz",
                                         "reports/order_events.jsonl.gz", "runner.log", "seal.json"])
        kept = [json.loads(raw) for name in sorted(first) if name.startswith("events/")
                for raw in gzip.decompress(first[name]).splitlines()]
        self.assertEqual(kept, lines)
        self.assertEqual(list(run_journal.JournalFile(first)), lines, "CF-24: the one decoder gives the captured journal back")
        self.assertEqual(json.loads(first["seal.json"])["unreadable_journal_lines"], 1)
        with mock.patch.object(run_journal, "JOURNAL_BLOCK_BYTES", 64):  # the sealed stream's blocks (#4614)
            self.assertEqual([item for block in run_journal.sealed_blocks(first)
                              for item in run_journal.journal_lines(block)[0]], lines)
        import paper.compare as comparison
        with mock.patch.object(run_journal, "sealed_blocks", wraps=run_journal.sealed_blocks) as decoded, \
                mock.patch.object(paper, "paper_files", return_value=first) as read:
            compared = comparison._journal(mock.Mock(), 1)
            self.assertEqual((list(compared), list(compared), decoded.call_count), (lines, lines, 2),
                             "the comparison reads the journal through the one decoder, again on each pass (#4783)")
        self.assertEqual(read.call_args.args[1:], (1, "events/"))

    def test_a_seal_reads_the_journal_in_blocks_without_holding_it(self):
        """#4451: `paper seal` runs inside the Paper controller's memory limit, and a long pool run's journal (183 MB,
        875k lines) parsed whole takes more than that limit."""
        from engine.kline_events import received
        lines = [line("started", START, source_sha256=SOURCE)]
        for minute in range(4 * 1440):
            close = START + minute * MINUTE + MINUTE - 10**6
            for index in range(3):
                iid, at = f"C{index}USDT-PERP.BINANCE", close + (30 * 10**9 if minute % 7 == index else 2 * 10**6)
                bar = line("bar", at, instrument_id=iid, ts_event=close, ts_init=at, open="101.5", high="102.25",
                           low="100.75", close="101.125", volume="12345.678")
                sent = kline(close + 10**6, iid, close, close + 10**6)
                # a close's event journaled before its bar, after it, or not at all; the metrics no reading reads
                lines += [[sent, bar], [bar, sent], [bar]][(minute + index) % 3] + [
                    line("metrics", close + 3 * 10**6, instrument_id=iid, ts_event=close, open_interest="123456.789",
                         long_short_ratio="1.2345", taker_buy_sell_ratio="0.9876", top_trader_ratio="1.1111")]
        late = sum(len(item["late"]) for item in received([item for item in lines if item["kind"] == "bar"],
                                                          [dict(zip(("instrument_id", "ts_event", "event_ns"), sent, strict=True))
                                                           for item in lines if item["kind"] == "kline_events"
                                                           for sent in kline_events.sent_times(item)]).values())
        data = "".join(json.dumps(item) + "\n" for item in lines).encode()
        with tempfile.TemporaryDirectory() as root:
            out = Path(root, "out")
            out.mkdir()
            (out / "events.jsonl").write_bytes(data[:256 * 1024])
            run_journal.capture(ROW, out, Path(root, "egress.log"), None, 0)  # the modules a seal imports, untraced
            (out / "events.jsonl").write_bytes(data)
            tracemalloc.start()
            try:
                with mock.patch.object(run_journal, "JOURNAL_BLOCK_BYTES", 64 * 1024):
                    files = run_journal.capture(ROW, out, Path(root, "egress.log"), None, 0)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
        self.assertLess(peak, len(data) // 2, "a seal never holds the journal it reads")
        days: dict[str, list[bytes]] = {}
        for item in lines:
            days.setdefault(run_journal.native_reports.utc_day(item["wall_ns"]), []).append(json.dumps(item, sort_keys=True).encode())
        self.assertEqual({name: value for name, value in files.items() if name.startswith("events/")},
                         {f"events/{day}.jsonl.gz": gzip.compress(b"\n".join(found) + b"\n", mtime=0)
                          for day, found in days.items()}, "the journal by UTC day, the bytes gzip gives it whole")
        self.assertEqual((json.loads(files["seal.json"])["late_bars"], late > 0), (late, True))


@unittest.skipUnless(BINARY, SKIP)
class RecordTests(unittest.TestCase):
    def setUp(self):
        self.service = Service()
        self.addCleanup(self.service.close)
        self.research = self.service.ledger("research")
        self.profile = self.service.ledger("paper", holds="paper")
        strategies.publish_candidate(self.research, source("start"), "start", "Fixture", "template root")
        with db.connect(self.research, "reader") as research:
            self.copied = strategies.read_runnable(research, "start@1")
        paper.copy_source(self.profile, self.copied)
        self.conn = db.connect(self.profile, "writer")
        self.addCleanup(self.conn.close)

    def open(self, op_id: str = "paper-start:1", source_sha256: str | None = None) -> dict:
        return paper.open_paper_run(self.conn, source_sha256 or sha(source("start")), "ghcr.io/x/y@sha256:" + "0" * 64,
                                    ["BTCUSDT"], "2026-03-01", {"execution": "paper-bars"}, op_id)

    def test_the_paper_database_is_its_own_and_profiles_name_what_they_hold(self):
        self.assertEqual(self.copied["source_sha256"], sha(source("start")))
        self.assertEqual(paper.read_source(self.conn, self.copied["source_sha256"])["source"], source("start"))
        with db.connect(self.research, "reader") as research:
            paper.copy_source(self.profile, self.copied)  # a second copy of the same source writes nothing
            self.assertEqual(self.conn.rows("SELECT COUNT(*) FROM paper_source"), [(1,)])
            tables = {name for (name,) in research.rows("SHOW TABLES")}
        self.assertFalse({"paper_run", "paper_seal", "paper_file", "paper_source"} & tables)
        stored = {(table, column) for table, column in self.conn.rows(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = DATABASE()")}
        self.assertFalse({("paper_file", "sha256"), ("paper_seal", "created_at"), ("paper_source", "created_at")}
                         & stored, "#4201: no stored column without a reader")
        self.assertIn(("paper_run", "created_at"), stored)
        self.assertEqual(db.profile(None, holds="paper"), self.profile)
        for name, holds in (("paper", "research"), ("research", "paper")):
            with self.subTest(name):
                caught = refused(db.profile, name, holds=holds)
            self.assertEqual(caught.code, "LEDGER_KIND")
        grants = " ".join(row[0] for row in self.service.sql(self.research, "SHOW GRANTS FOR "
                                                              f"'{db.account_name(self.research.database, 'writer')}'@'%'"))
        self.assertNotIn("DELETE", grants, "the research writer never deletes")
        for table in ("ledger_schema", "ledger_head", "paper_source"):
            with self.subTest(table):
                self.assertEqual(refused(lambda: self.conn.rows(f"DELETE FROM {table} WHERE 1 = 1")).code, "LEDGER_PERMISSION",
                                 "the Paper writer deletes only what `paper delete` removes")

    def test_a_declared_run_is_sealed_once_and_listed_with_its_readings(self):
        opened = self.open()
        self.assertEqual(self.open()["paper_id"], opened["paper_id"], "a retried start is the same run")
        files = {"seal.json": json.dumps({"status": "complete"}).encode(), "summary.json": b"{}"}
        sealed = paper.seal_paper_run(self.conn, opened["paper_id"], files)
        self.assertEqual(paper.paper_files(self.conn, opened["paper_id"]), files)
        self.assertEqual(sealed["write_status"], "written")
        self.assertEqual(paper.seal_paper_run(self.conn, opened["paper_id"], files)["write_status"], "replayed")
        self.assertEqual(refused(paper.seal_paper_run, self.conn, opened["paper_id"],
                                 {**files, "summary.json": b'{"other": 1}'}).code, "OP_ID_CONFLICT")
        second = self.open("paper-start:2")
        listed = paper.paper_runs(self.conn)
        self.assertEqual([(run["paper_id"], run["symbols"], run["seal"]) for run in listed],
                         [(opened["paper_id"], ["BTCUSDT"], {"status": "complete"}), (second["paper_id"], ["BTCUSDT"], None)])
        with mock.patch.object(self.conn.raw, "cursor", wraps=self.conn.raw.cursor) as ran:
            paper.paper_runs(self.conn)
        self.assertEqual(ran.call_count, 1, "one statement whatever the number of runs")

    def test_a_reader_takes_only_the_sealed_files_it_names(self):
        """CF-24: a log or the journal is read without the rest of the capture (its recovery dump above all)."""
        opened = self.open("paper-start:files")
        files = {"seal.json": b'{"status": "complete"}', "events/2026-01-01.jsonl.gz": b"one",
                 "events/2026-01-02.jsonl.gz": b"two", "runner.log": b"log", "runtime_failures.jsonl": b"",
                 "recovery/dump.rdb": b"\x1f\x8b\x08\x00", "eventsless.txt": b"not under events/"}
        paper.seal_paper_run(self.conn, opened["paper_id"], files)
        self.assertEqual(paper.paper_files(self.conn, opened["paper_id"]), files, "no name reads every file")
        self.assertEqual(paper.paper_files(self.conn, opened["paper_id"], "events/", "runner.log"),
                         {name: files[name] for name in ("events/2026-01-01.jsonl.gz", "events/2026-01-02.jsonl.gz",
                                                         "runner.log")})
        self.assertEqual(paper.paper_files(self.conn, opened["paper_id"], "egress.log"), {})
        self.assertEqual(paper.paper_paths(self.conn, opened["paper_id"], "events/", "runner.log"),
                         ["events/2026-01-01.jsonl.gz", "events/2026-01-02.jsonl.gz", "runner.log"])
        # a part of one file, for a remote comparison's read back (paper.remote.chunk)
        self.assertEqual(paper.paper_file_part(self.conn, opened["paper_id"], "recovery/dump.rdb", 1, 2),
                         (b"\x8b\x08", 4), "bytes that are not text")
        self.assertEqual(paper.paper_file_part(self.conn, opened["paper_id"], "runtime_failures.jsonl", 0, 2), (b"", 0))
        self.assertEqual(paper.paper_file_part(self.conn, opened["paper_id"], "runner.log", 9, 2), (b"", 3))
        with self.assertRaises(KeyError):
            paper.paper_file_part(self.conn, opened["paper_id"], "egress.log", 0, 2)
        # #6588: each file is a statement of its own, so a run deleted between two is refused, never read in part.
        rows, read = self.conn.rows, []

        def deleted_after_one(statement, params=None):
            read.append(params)
            return rows(statement, params) if len(read) == 1 else []
        with mock.patch.object(self.conn, "rows", deleted_after_one):
            self.assertEqual(refused(paper.paper_files, self.conn, opened["paper_id"], "events/").code, "PAPER_RUN_UNKNOWN")
        self.assertEqual(read, [(opened["paper_id"], f"events/2026-01-0{day}.jsonl.gz") for day in (1, 2)])

    def test_only_copied_sources_run_and_only_declared_runs_seal(self):
        self.assertEqual(refused(self.open, source_sha256="f" * 64).code, "UNKNOWN_CANDIDATE")
        self.assertEqual(refused(paper.seal_paper_run, self.conn, 99, {"seal.json": b"{}"}).code, "PAPER_RUN_UNKNOWN")

    def test_a_deleted_run_leaves_only_its_own_rows(self):
        first, second, open_run = self.open(), self.open("paper-start:2"), self.open("paper-start:3")
        shared = b'{"limitations": []}'
        paper.seal_paper_run(self.conn, first["paper_id"], {"seal.json": b'{"status": "invalid"}', "summary.json": shared})
        paper.seal_paper_run(self.conn, second["paper_id"], {"seal.json": b'{"status": "complete"}', "summary.json": shared})
        self.conn.close()
        deleted = paper.delete_paper_run(self.profile, first["paper_id"])
        self.assertEqual(deleted["files_deleted"], 2)
        with db.connect(self.profile, "reader") as reader:
            self.assertEqual([(run["paper_id"], run["seal"]) for run in paper.paper_runs(reader)],
                             [(2, {"status": "complete"}), (3, None)])
            self.assertEqual(paper.paper_files(reader, second["paper_id"])["summary.json"], shared)
            self.assertEqual(paper.read_source(reader, self.copied["source_sha256"])["source"], source("start"))
        for paper_id, code in ((first["paper_id"], "PAPER_RUN_UNKNOWN"), (open_run["paper_id"], "PAPER_RUN_ACTIVE")):
            with self.subTest(code):
                caught = refused(paper.delete_paper_run, self.profile, paper_id)
            self.assertEqual(caught.code, code)
