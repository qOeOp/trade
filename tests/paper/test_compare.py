"""If this fails, a paper comparison misreports a run: a trade the replay also made shows as a difference, a
live gap or a live bar that differs from the archive is not named as the cause, the journal's warm-up is not the
run's, the replay is not the run's own (interval, warm-up start, leverage, starting balance), or the replay's equity
is read at another moment than the paper snapshot it is set against. The comparison itself is crosscheck.comparison's
(tests/crosscheck)."""

from __future__ import annotations

import contextlib
import csv
from decimal import Decimal
from contextlib import nullcontext
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from engine import settlement
from paper import compare
from registration import seams as registration_seams
from crosscheck import comparison as shared, equity, fed, rerun
from crosscheck.run_journal import Reading
from tests.helpers import assert_refused, refused
from tests.replay.world import unrecorded


MINUTE = shared.MINUTE_NS
START = 1_792_949_160 * 10**9  # 2026-10-25T17:26:00Z
BTC = "BTCUSDT-PERP.BINANCE"


def initialized(order: str, tag: str, side: str = "BUY") -> dict:
    return {"type": "OrderInitialized", "client_order_id": order, "instrument_id": BTC, "order_side": side,
            "tags": [tag], "ts_event": START}


def filled(order: str, ts: int, px: str, qty: str, side: str = "BUY") -> dict:
    return {"type": "OrderFilled", "client_order_id": order, "instrument_id": BTC, "order_side": side,
            "last_px": px, "last_qty": qty, "commission": "0.10 USDT", "ts_event": ts}


def bar(close_ns: int, close: str = "100.0") -> dict:
    return {"kind": "bar", "instrument_id": BTC, "ts_event": close_ns, "wall_ns": close_ns + 10**7, "open": "100.0",
            "high": "101.0", "low": "99.0", "close": close, "volume": "5"}


def archived(minutes: int, closes: dict[int, str] | None = None) -> list[list]:
    """Archive rows [open ms, close ms, o, h, l, c, v] of `minutes` minutes from START."""
    return [[START // 10**6 + i * 60_000, START // 10**6 + i * 60_000 + 59_999, "100.0", "101.0", "99.0",
             (closes or {}).get(i, "100.0"), "5"] for i in range(minutes)]


def close_of(i: int) -> int:
    return START + (i + 1) * MINUTE - 10**6


def journal(events: list[dict], minutes: int, skip: tuple[int, ...] = (), closes: dict[int, str] | None = None) -> list[dict]:
    lines = [{"kind": "started", "input_start_ns": START, "wall_ns": START - 10**9}]
    lines += [bar(close_of(i), (closes or {}).get(i, "100.0")) for i in range(minutes) if i not in skip]
    return lines + [{"kind": "order", "wall_ns": event["ts_event"], **event} for event in events]


def record(lines: list[dict], settled: list[dict], **parts) -> dict:
    """The run record `paper compare` builds from a journal (crosscheck.comparison.run_record, paper.compare.parts)."""
    return shared.run_record(lines, **compare.parts(lines, Reading.of(lines), settled, **parts))


def compared(lines: list[dict], replay: list[dict], archive: dict, end: int, **given) -> dict:
    return shared.compare(record(lines, []), replay, archive, None, START, end, **given)


class Compare(unittest.TestCase):
    def test_the_same_trade_a_bar_later_on_live_data_is_the_same(self):
        paper = [initialized("P1", "ENTRY"), filled("P1", close_of(2) + 25 * 10**6, "100.0", "1")]
        replay = [initialized("R1", "ENTRY"), filled("R1", close_of(2), "100.0", "1")]
        found = compared(journal(paper, 5), replay, {"BTCUSDT": archived(5)}, START + 5 * MINUTE)
        self.assertEqual(found["summary"]["same"], 1)
        self.assertEqual(found["groups"][0]["orders"][0]["delay_ms"], 25)
        self.assertNotIn("cause", found["groups"][0])

    def test_a_journal_decision_is_stamped_by_its_ts_event_as_engine_paper_writes_it(self):
        # engine.paper journals an event's ts_event, never its ts_init; the replay's native events carry both.
        decided = close_of(2) + 25 * 10**6
        paper = [{**initialized("P1", "ENTRY"), "ts_event": decided}, filled("P1", decided, "100.0", "1")]
        replay = [{**initialized("R1", "ENTRY"), "ts_event": close_of(2), "ts_init": close_of(2)},
                  filled("R1", close_of(2), "100.0", "1")]
        found = compared(journal(paper, 5), replay, {"BTCUSDT": archived(5)}, START + 5 * MINUTE)
        self.assertEqual(found["summary"]["same"], 1)
        self.assertEqual(found["groups"][0]["orders"][0]["run"]["init_ns"], decided)

    def test_a_missing_live_bar_before_a_difference_is_its_cause(self):
        replay = [initialized("R1", "ENTRY"), filled("R1", close_of(3), "100.0", "1")]
        found = compared(journal([], 5, skip=(2,)), replay, {"BTCUSDT": archived(5)}, START + 5 * MINUTE,
                         on=lambda bars: ([], None))
        group = found["groups"][0]
        self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("missing_bar", False))
        self.assertEqual(found["summary"]["missing_bars"], 1)

    def test_the_replay_gets_the_pre_close_when_the_source_first_did(self):
        """Each process hands it again; a line without its instant is of an image whose engine takes no PRE_CLOSE without a
        lifecycle bundle, and a CLOSE is the settlement's."""
        line = {"kind": "instrument_status", "instrument_id": "BTCUSDT-PERP.BINANCE", "source": "delisting"}
        lines = [{**line, "status": "InstrumentStatus(PRE_CLOSE)"}, {**line, "action": "PRE_CLOSE", "ts_event": 7},
                 {**line, "action": "PRE_CLOSE", "ts_event": 9}, {**line, "action": "CLOSE", "ts_event": 11}]
        self.assertEqual([compare.parts(given, Reading.of(given), [])["noticed"] for given in (lines, lines[:1])],
                         [{"BTCUSDT": 7}, {}])
        # A source that follows no status is not told: the contract left the pool at the read. A withdrawal is no notice.
        left = {"kind": "delisting_scheduled", "symbol": "BTCUSDT", "ts_event": 5, "scheduled_ms": 9}
        unsent = {"kind": "entry_not_sent", "code": "PAPER_NOT_A_MEMBER", "instrument_id": "BTCUSDT-PERP.BINANCE", "ts_ns": 6,
                  "client_order_id": "P1"}
        for given, at in (([left, unsent], 5), ([left, *lines], 7), ([left, unsent, {**left, "scheduled_ms": None}], None)):
            found = compare.parts(given, Reading.of(given), [])
            self.assertEqual((found["noticed"], found["gate"]), ({"BTCUSDT": at} if at else {}, {
                "unsent": [("BTCUSDT-PERP.BINANCE", 6)] if unsent in given else [],
                "withheld": ["P1"] if unsent in given else [], "withdrawn": [], "missing": [], "klines": []}))

    def test_an_entry_not_sent_for_its_unread_terms_is_the_gates_difference(self):
        """#6748: Paper ends it CANCELED natively where the replay's fills, also when its source then submits it again."""
        canceled = {"type": "OrderCanceled", "client_order_id": "P1", "ts_event": close_of(2) + 25 * 10**6}
        unread = {"kind": "entry_not_sent", "code": "PAPER_TERMS_UNREAD", "client_order_id": "P1",
                  "instrument_id": "BTCUSDT-PERP.BINANCE"}
        replay = [initialized("R1", "ENTRY"), filled("R1", close_of(2), "100.0", "1")]
        ended = [initialized("P1", "ENTRY"), canceled]
        again = [*ended, initialized("P1", "ENTRY"),
                 {"type": "OrderSubmitted", "client_order_id": "P1", "ts_event": close_of(3)}, filled("P1", close_of(3), "107.0", "1")]
        paused = {**{key: value for key, value in unread.items() if key != "code"}, "reason": "the run is stopping"}  # #6839
        halted = {**unread, "code": "PAPER_INSTRUMENT"}  # #6814: the contract's own state, also when Paper alone decided
        finer = {**unread, "code": "TERMS_CHANGED"}  # #6933: as the contract's own state
        for noted, events, theirs, cause in (([unread], ended, replay, "entry_gate"), ([finer], ended, replay, "entry_gate"), ([finer], ended, [], "entry_gate"), ([unread], again, replay, "entry_gate"),
                                             ([halted], ended, replay, "entry_gate"), ([halted], ended, [], "entry_gate"),
                                             ([paused], ended, replay, "entry_gate"), ([paused], ended, [], "unexplained"),
                                             ([unread], ended, [], "unexplained"), ([], ended, replay, "unexplained")):
            with self.subTest(noted=noted, events=len(events), replayed=bool(theirs)):
                lines = [*noted, *journal(events, 5)]  # the runner's order (engine.paper_terms.release)
                [group] = compared(lines, theirs, {"BTCUSDT": archived(5)}, START + 5 * MINUTE)["groups"]
                self.assertEqual(group["cause"], cause)

    def test_the_unread_terms_of_an_order_submitted_again_explain_nothing_of_its_first_submission(self):
        """The order was sent or denied before; the failed read is of its second submission, so how it ended is the run's own."""
        unread = {"kind": "entry_not_sent", "code": "PAPER_TERMS_UNREAD", "client_order_id": "P1",
                  "instrument_id": "BTCUSDT-PERP.BINANCE"}
        sent = [initialized("P1", "ENTRY"), {"type": "OrderSubmitted", "client_order_id": "P1", "ts_event": close_of(2)}]
        replay = [initialized("R1", "ENTRY"), filled("R1", close_of(2), "100.0", "1")]
        for *first, then in ([*sent, filled("P1", close_of(2), "107.0", "1")],
                             [*sent, {"type": "OrderCanceled", "client_order_id": "P1", "ts_event": close_of(3)}],
                             [sent[0], {"type": "OrderDenied", "client_order_id": "P1", "ts_event": close_of(2)}]):
            with self.subTest(then=then["type"]):
                [group] = compared([*journal([*first, then], 5), unread], replay, {"BTCUSDT": archived(5)},
                                   START + 5 * MINUTE)["groups"]
                self.assertEqual((group["stage"], group["cause"]), ("fill", "unexplained"))

    def test_what_a_missing_longer_kline_explains_and_what_it_does_not(self):
        """#6704: Paper decides 60.2 s after the close and ends its entry unsent; the replay, which has the kline, enters."""
        def entered(order: str, at: int, **terms) -> dict:
            return {**initialized(order, "ENTRY"), "ts_event": at, "quantity": "1", "price": "100.0", **terms}
        decided, other = close_of(5) + 2 * 10**8 + 10**6, "ETHUSDT-PERP.BINANCE"
        lost = {"kind": "kline_missing", "bar_type": f"{other}-5-MINUTE-LAST-EXTERNAL", "missing_ns": close_of(4), "wall_ns": decided}
        own = {**lost, "bar_type": f"{BTC}-5-MINUTE-LAST-EXTERNAL"}
        unsent = {"kind": "entry_not_sent", "code": "PAPER_KLINE_MISSING", "client_order_id": "P1", "instrument_id": BTC}
        ended = {"type": "OrderCanceled", "client_order_id": "P1", "ts_event": decided}
        late, prompt = [entered("P1", decided), ended], [entered("P1", close_of(4)), ended]
        replay = [entered("R1", close_of(4)), filled("R1", close_of(5), "100.0", "1")]
        named = f"after a longer kline that had not come in time (before the first of them {lost['bar_type']} closing at "
        early = [{**lost, "missing_ns": close_of(0)}, unsent]  # the kline of the first close
        def sent(at: int) -> list[dict]:
            return [entered("R1", at), filled("R1", at + MINUTE, "100.0", "1")]
        for name, rows, run, theirs, cause in (
                ("the kline's own contract", [own, unsent], late, replay, "late_aggregate"),
                ("the same decision, not sent", [lost, unsent], prompt, replay, "entry_gate"),
                ("the same decision, late", [lost, unsent], late, replay, "entry_gate"),
                ("decided by Paper alone", [lost, unsent], late, [], "entry_gate"),
                ("late, and of another size", [lost, unsent], [{**late[0], "quantity": "2"}, ended], replay, "unexplained"),
                ("late, and at another price", [lost, unsent], [{**late[0], "price": "99.0"}, ended], replay, "unexplained"),
                ("another size", [lost, unsent], [{**prompt[0], "quantity": "2"}, ended], replay, "unexplained"),
                ("Paper decided nothing", [lost], [], replay, "unexplained"),
                ("minutes after the wait", early, late, sent(close_of(2)), "unexplained"),
                ("before the replay", early, [entered("P1", close_of(2)), ended], sent(close_of(4)), "unexplained"),
                ("the replay decided before that kline", [lost, unsent], late, sent(close_of(4) - 10**9), "unexplained"),
                ("at a later close, whose kline came", [{**lost, "missing_ns": close_of(3)}, unsent], late, replay, "unexplained"),
                ("another kline missing at the next close", [lost, {**lost, "missing_ns": close_of(5)}, unsent], late, replay, "entry_gate"),
                ("late for no kline", [], late, replay, "unexplained")):
            with self.subTest(name):
                found = compared([*rows, *journal(run, 9)], theirs, {"BTCUSDT": archived(9), "ETHUSDT": archived(9)}, START + 9 * MINUTE)
                [group] = found["groups"]
                self.assertEqual(group["cause"], cause)
                said = rerun.divergence(found)
                if cause == "unexplained":
                    self.assertEqual(named in said, bool(rows) and name != "the replay decided before that kline", said)
        lines = [*journal(late, 7), unsent]  # submitted again: explains no first end
        [group] = compared(lines, replay, {"BTCUSDT": archived(7)}, START + 7 * MINUTE)["groups"]
        self.assertEqual(group["cause"], "unexplained")

    def test_after_a_held_resume_a_difference_is_the_holds_not_unexplained(self):
        """A source without the recovery protocol is held after an interruption (engine.paper_session): it sends no
        entry, so an entry only the replay made after the first `resumed` is the hold's, not a look-ahead suspect;
        one before it, or a run whose source declares recovery, stays unexplained (user 2026-11-17)."""
        held = START + 2 * MINUTE
        undeclared = {"kind": "started", "recovery_declared": False}  # the runner's verdict
        declared = {"kind": "started", "recovery_declared": True}
        rest = [*journal([], 5), {"kind": "resumed", "wall_ns": held}]
        self.assertEqual(Reading.of([undeclared, *rest]).held_since, held)
        self.assertIsNone(Reading.of([declared, *rest]).held_since)
        self.assertIsNone(Reading.of([undeclared, *journal([], 5)]).held_since, "never resumed")
        self.assertIsNone(Reading.of(rest).held_since, "no `started` line, nothing taken as held")
        self.assertIsNone(Reading.of([{"kind": "started"}, *rest]).held_since, "no verdict, nothing taken as held")
        # A source with the protocol is held from a recovery that crossed a funding settlement: the runner follows
        # `resumed` with a refusal at once and goes on; a refused recovery stops without another bar.
        fell = [declared, {"kind": "resumed", "wall_ns": held},
                {"kind": "refusal", "code": "PAPER_RECOVERY_UNAVAILABLE", "reason": "funding"}]
        bar = {"kind": "bar", "instrument_id": "BTCUSDT-PERP.BINANCE", "ts_event": close_of(4)}
        self.assertEqual(Reading.of(fell + [bar]).held_since, held)
        self.assertIsNone(Reading.of(fell).held_since, "refused and stopped")
        self.assertIsNone(Reading.of([*fell[:2], fell[2] | {"code": "TERMS_CHANGED"}, bar]).held_since, "another refusal")
        self.assertIsNone(Reading.of(fell + [{"kind": "resumed", "wall_ns": held + 1}, bar]).held_since)
        self.assertIsNone(Reading.of([declared, fell[1], bar, fell[2], bar]).held_since, "a refusal that came later")
        for at, since, cause in ((close_of(3), held, "held"), (close_of(1), held, "unexplained"),
                                 (close_of(3), None, "unexplained")):
            with self.subTest(at=at, since=since):
                replay = [initialized("R1", "ENTRY"), {**filled("R1", at, "100.0", "1")}]
                replay[0]["ts_event"] = at
                found = shared.compare(record([undeclared if since else declared, *rest], []), replay, {"BTCUSDT": archived(5)},
                                       None, START, START + 5 * MINUTE)
                group = found["groups"][0]
                self.assertEqual((group["cause"], group["look_ahead_suspect"]), (cause, cause == "unexplained"))

    def test_a_held_runs_own_interruption_is_not_a_missing_bar(self):
        """Every resume misses at least the bar closing at its warm-up boundary (paper run 4, 2026-11-18). The bars missing
        from the pause to the held recovery's first live bar are the hold's; a live gap before the pause or after that bar
        is evidence beside `held`, which needs no replay to be the cause (#6813)."""
        held = close_of(2) + 10**10

        def run(skip: tuple[int, ...]) -> list[dict]:
            # Paused 20 s after bar 1 closed, resumed held after bar 2 closed: bar 2 is the interruption's.
            bars = journal([], 7, skip=(2, *skip))
            bars[0]["recovery_declared"] = False
            cut = 3 - (0 in skip)
            return [*bars[:cut], {"kind": "stop_requested", "wall_ns": close_of(1) + 2 * 10**10},
                    {"kind": "summary_written", "wall_ns": close_of(1) + 3 * 10**10},
                    {"kind": "resumed", "wall_ns": held}, *bars[cut:]]

        for skip, at in (((), close_of(4)), ((4,), close_of(5)), ((0,), close_of(4))):
            with self.subTest(skip=skip):
                replay = [{**initialized("R1", "ENTRY"), "ts_event": at}, filled("R1", at, "100.0", "1")]
                found = shared.compare(record(run(skip), []), replay,
                                       {"BTCUSDT": archived(7)}, None, START, START + 7 * MINUTE)
                group = found["groups"][0]
                self.assertEqual((group["class"], group["cause"]), ("replay_only", "held"))
                self.assertEqual(group["evidence"]["missing_bars"], len(skip))
                self.assertEqual(found["summary"]["missing_bars"], 1 + len(skip), "the inputs still list every gap")

    def test_a_live_bar_unlike_the_archive_explains_a_price_difference(self):
        paper = [initialized("P1", "ENTRY"), filled("P1", close_of(2), "100.5", "1")]
        replay = [initialized("R1", "ENTRY"), filled("R1", close_of(2), "100.0", "1")]
        found = compared(journal(paper, 5, closes={2: "100.5"}), replay, {"BTCUSDT": archived(5)}, START + 5 * MINUTE,
                         on=lambda bars: (paper, None))
        group = found["groups"][0]
        self.assertEqual((group["stage"], group["orders"][0]["class"], group["cause"]), ("fill", "price", "bar_mismatch"))
        self.assertEqual(found["inputs"]["BTCUSDT"]["bars"]["differing"][0]["fields"], {"close": ["100.5", "100.0"]})

    def test_the_side_connections_states_and_each_process_start_are_the_runs(self):
        """A process begins with its side connection down until its first `up` (engine.kline_events): the journal's
        `started` and each `resumed` mark where."""
        side = {"kind": "kline_socket", "state": "up", "at_ns": START + 10**9, "wall_ns": START + 2 * 10**9}
        lines = [{"kind": "started", "wall_ns": START - 10**9}, side, {"kind": "resumed", "wall_ns": START + MINUTE}]
        run = record(lines, [])
        self.assertEqual((run["kline_sockets"], run["side_starts"]), ([side], [START - 10**9, START + MINUTE]))

    def test_the_metrics_the_journal_holds_are_checked_as_live_compare_checks_them(self):
        """engine.paper journals each metrics row the Feed hands the source and each unsubscribe (`metrics`,
        `metrics_unsubscribed`); the comparison expects rows from the first received until the unsubscribe."""
        fives = [START + i * 5 * MINUTE for i in range(1, 5)]  # instants the rows reach the source

        def received(at: int, position_ratio: str) -> dict:
            return {"kind": "metrics", "instrument_id": BTC, "ts_event": at - 10 * MINUTE,
                    "wall_ns": at + 10**9, "sum_open_interest": "97897.5650000000000000",
                    "count_toptrader_long_short_ratio": "3.6904000000000000",
                    "sum_toptrader_long_short_ratio": position_ratio, "count_long_short_ratio": None}

        lines = journal([], 20) + [received(fives[0], "1.8441000000000000"), received(fives[1], "1.8442000000000000"),
                                   {"kind": "metrics_unsubscribed", "instrument_id": BTC, "wall_ns": fives[2] - MINUTE}]
        stored = {"BTCUSDT": [[at - 10 * MINUTE, "97897.565", "3.6904", "1.8441", None, {}]
                              for at in fives]}
        run = record(lines, [])
        self.assertEqual([line["kind"] for line in run["metrics"]], ["metrics", "metrics", "metrics_unsubscribed"])
        found = shared.compare(run, [], {"BTCUSDT": archived(20)}, None, START, START + 20 * MINUTE,
                               archived_rows={"metrics": fed.Archived(10 * MINUTE, stored.get)})
        metrics = found["inputs"]["BTCUSDT"]["metrics"]
        # fives[2] and fives[3] are due after the unsubscribe: not expected.
        self.assertEqual((metrics["archive"], metrics["live"], metrics["missing"], metrics["differing"]),
                         (2, 2, [], [{"at": shared.utc_text(fives[1]), "fields": {
                             "sum_toptrader_long_short_ratio": ["1.8442000000000000", "1.8441"]}}]))
        self.assertEqual(found["summary"]["differing_metrics"], 1)

    def test_trailing_stops_take_their_terms_from_the_sealed_native_events(self):
        """#5512: Paper's journal records no trailing terms; its sealed native events (Nautilus to_dict) hold them, so
        two Paper trailing stops that differ only in their terms compare as different, and without those events
        the terms are unknown, not equal."""
        def stop(name: str) -> dict:
            return initialized(name, "STOP_LOSS", "SELL") | {"order_type": "TRAILING_STOP_MARKET", "reduce_only": True}

        def native(offset: str) -> bytes:
            return gzip.compress(json.dumps({"type": "OrderInitialized", "client_order_id": "P1",
                                             "activation_price": "105.00", "trailing_offset": offset,
                                             "trailing_offset_type": "BASIS_POINTS"}).encode() + b"\n")
        lines = journal([stop("P1")], 3)
        tight, wide, unseen = ({"trailing": compare.trails(found)} for found in (native("100"), native("500"), None))
        [mine], [theirs], [blind] = (shared.orders(record(lines, [], **parts)["events"]) for parts in (tight, wide, unseen))
        self.assertEqual(mine["trail"], (Decimal("105.00"), Decimal("100"), "BASIS_POINTS"))
        self.assertEqual(shared._row(mine, theirs)["class"], "price")
        self.assertEqual((shared._row(blind, theirs)["class"], shared._row(blind, theirs)["trail_unknown"]),
                         ("same", True))

    def test_the_interval_runs_from_the_input_start_to_the_minute_the_run_stopped(self):
        lines = journal([], 0)
        self.assertEqual(compare.window(lines[0], {"stopped_ns": START + 3 * MINUTE + 17 * 10**9}),
                         (START, START + 3 * MINUTE))
        self.assertEqual(refused(compare.window, lines[0],
                                 {"stopped_ns": START + 30 * 10**9}).code, "PAPER_COMPARE_EMPTY")

    def test_an_equity_difference_names_a_fill_the_run_took_after_its_snapshot(self):
        """Audit runs 52 to 54: the replay fills at its bar's close, inside the minute; Paper fills once the bar reached
        it, after it took the minute's snapshot, so the fill counts a minute later there."""
        replayed = [initialized("R-1", "ENTRY"), filled("R-1", close_of(1), "100.0", "1")]
        lines = journal([initialized("P-1", "ENTRY"), filled("P-1", START + 2 * MINUTE + 900 * 10**6, "100.0", "1")], 3)
        lines += [{"kind": "snapshot", "minute_ns": START + i * MINUTE, "wall_ns": START + (i + 1) * MINUTE - 10**8,
                   "balance_total": "100", "unrealized_pnl": "0"} for i in range(3)]
        found = shared.compare(record(lines, []), replayed, {"BTCUSDT": archived(3)}, None, START, START + 3 * MINUTE)
        groups = found["groups"]
        self.assertEqual(groups[0]["class"], "same")
        cuts = {START + i * MINUTE: START + (i + 1) * MINUTE - 10**8 for i in range(3)}
        replay_equity = {START: Decimal(100), START + MINUTE: Decimal("99.9"),
                         START + 2 * MINUTE: Decimal("99.85")}
        run_equity = [(START, Decimal(100)), (START + MINUTE, Decimal(100)),
                      (START + 2 * MINUTE, Decimal("99.9"))]
        explained = equity.equity_differences(run_equity, replay_equity, groups, cuts)
        self.assertEqual([(item["minute_ns"], item["cause"], item["orders"]) for item in explained],
                         [(START + MINUTE, "fill_timing", ["P-1"]), (START + 2 * MINUTE, "unexplained", [])])
        self.assertEqual(found["summary"]["equity_unexplained_minutes"], 0)  # no replay reports: no replay equity

    def test_an_equity_difference_is_mark_rounding_only_when_it_is_exactly_the_marks_rounding(self):
        """Issue #3617, a real Paper run: short 21413.2 XRP from 0.934, its marks on the 0.0001 grid, the archive's MARK
        closes finer. Any other amount, also one within a tick of the position, stays unexplained."""
        xrp = "XRPUSDT-PERP.BINANCE"

        def trade(name: str, scaled: bool = False) -> list[dict]:
            events = [initialized(name, "ENTRY", "SELL"), filled(name, START, "0.9340", "21413.2", "SELL")]
            if scaled:  # half of it closed in the second minute
                events += [initialized(name + "X", "TAKE_PROFIT") | {"reduce_only": True},
                           filled(name + "X", START + 2 * MINUTE - 10**9, "0.9330", "10706.6")]
            return [event | {"instrument_id": xrp, "position_id": "S"} for event in events]

        closes = {START: "0.93241752", START + MINUTE: "0.93314173", START + 2 * MINUTE: "0.93302071",
                  START + 3 * MINUTE: "0.93305"}  # the last a midpoint, which goes to the even 0.9330
        real = [Decimal("0.37515926"), Decimal("0.89357284"), Decimal("0.44346737"), Decimal("1.07066000")]
        marks = {"XRPUSDT": {minute: Decimal(close) for minute, close in closes.items()}}
        taken = {minute: minute + MINUTE + 10**8 for minute in closes}
        replayed = {minute: Decimal(100000) for minute in closes}

        def causes(gaps, scaled=False, **changed) -> list[str]:
            run, replay = (shared.groups(shared.orders(trade(name, scaled))) for name in ("P", "R"))
            compared = [shared.compare_group(a, b, {}, {}) for a, b in shared.pair(run, replay)]
            self.assertEqual([group["class"] for group in compared], ["same"])
            given = {"taken": taken, "marks": marks.get, "places": {"XRPUSDT": [(0, 4)]}} | changed
            return [item["cause"] for item in equity.equity_differences(
                [(minute, replayed[minute] + gap) for minute, gap in zip(closes, gaps, strict=True)], replayed, compared,
                **given)]

        self.assertEqual(causes(real), ["mark_rounding"] * 4)
        self.assertEqual(causes([real[0], *(gap / 2 for gap in real[1:])], scaled=True), ["mark_rounding"] * 4)
        for wrong in (Decimal("0.00000002"), Decimal("-0.00000002"), Decimal("0.01"), Decimal(-1)):
            with self.subTest(wrong=wrong):
                self.assertEqual(causes([gap + wrong for gap in real]), ["unexplained"] * 4)
        self.assertEqual(causes([-gap for gap in real]), ["unexplained"] * 4)
        for name, changed in (("no archived MARK", {"marks": {}.get}), ("no bar of the run", {"places": {}}),
                              ("a finer grid", {"places": {"XRPUSDT": [(0, 5)]}})):
            with self.subTest(name):
                self.assertEqual(causes(real, **changed), ["unexplained"] * 4)
        # #6933: a resume may load a finer tick; each minute's mark is rounded on the one its start had.
        finer = [(close_of(0), 4), (close_of(1), 5)]
        self.assertEqual(causes([real[0], *(Decimal(0) for _ in real[1:])], places={"XRPUSDT": finer})[0], "mark_rounding")
        self.assertEqual(causes(real, places={"XRPUSDT": finer}), ["mark_rounding", *["unexplained"] * 3])
        for name, paused, places in (("no pause", (), []), ("a pause between them", [(close_of(0) + 1, close_of(0) + 2)], [(close_of(0), 2), (close_of(1), 3)]),
                                     ("a pause before both", [(START, START + 1)], [])):
            with self.subTest(name):
                self.assertEqual(shared.bars([bar(close_of(i), close) for i, close in enumerate(("0.93", "0.932"))],
                                             {"BTCUSDT": []}, START, START + 2 * MINUTE, paused=paused)["BTCUSDT"]["places"], places)

    def test_a_minute_beside_a_silence_differs_by_no_more_than_its_marks_can_make(self):
        """#6865: a run valued 44 minutes beside minutes without any mark, its computer asleep, at marks it had from before."""
        bars = {START: ("99", "104", "100"), START + MINUTE: ("100", "101", "100"), START + 3 * MINUTE: ("50", "200", "100"),
                START + 5 * MINUTE: ("108", "110", "109"), START + 6 * MINUTE: ("109", "111", "110")}

        def cause(minute: int, gap: str, silent: bool = True, hedged: bool = False, last: int = 6, lasts: bool = False, **changed) -> str:
            at = START + minute * MINUTE
            sides = [shared.groups(shared.orders([event | {"position_id": f"{name}-{side}"} for side in ("BUY", "SELL")[:1 + hedged]
                                                  for event in (initialized(name + side, "ENTRY", side), filled(name + side, START, "100", "2", side))]))
                     for name in "PR"]
            if lasts:  # and a fill between the two cuts of the last minute, its bar's close and the run's snapshot
                cut = START + 7 * MINUTE - 500_000
                for side, name in zip(sides, "PR", strict=True):
                    side += shared.groups(shared.orders([event | {"position_id": f"{name}-2"} for event in (
                        initialized(f"{name}2", "ENTRY"), filled(f"{name}2", cut, "100", "2"))]))
            groups = [shared.compare_group(a, b, {}, {}) for a, b in shared.pair(*sides)]
            self.assertEqual({group["class"] for group in groups}, {"same"})
            minutes = [START + i * MINUTE for i in ((0, 1, 5, 6) if silent else range(7)) if i <= last]
            given = {"taken": {m: m + MINUTE for m in minutes}, "places": {"BTCUSDT": [(0, 2)]},
                     "marks": {"BTCUSDT": {m: Decimal(bar[2]) for m, bar in bars.items()}}.get,
                     "ranges": lambda symbol, asked: {m: (Decimal(bars[m][0]), Decimal(bars[m][1])) for m in asked}} | changed
            replayed = dict.fromkeys(minutes, Decimal(1000))
            found = equity.equity_differences([(m, value + (Decimal(gap) if m == at or lasts and m > at else 0)) for m, value in replayed.items()],
                                              replayed, groups, **given)
            return next(item["cause"] for item in found if item["minute_ns"] == at)

        for name, minute, gap, expected in (
                ("before it, at the minute's high", 1, "2", "stale_marks"), ("above that high", 1, "2.02", "unexplained"),
                ("below its low", 1, "-0.02", "unexplained"),
                ("after it, at a mark from before", 5, "-18", "stale_marks"), ("at one of the silence itself", 5, "-90", "unexplained"),
                ("a minute later", 6, "-1", "unexplained"), ("two minutes before", 0, "-1", "unexplained")):
            with self.subTest(name):
                self.assertEqual(cause(minute, gap), expected)
        self.assertEqual(cause(5, "-1", lasts=True), "unexplained")  # only a minute of its own cause, `fill_timing`, comes after
        for name, changed in (("no silence", {"silent": False}), ("a Live run, which leaves out a minute without a result", {"taken": {}}),
                              ("held both ways", {"hedged": True}), ("no plain minute after it to show a lasting one", {"last": 5}),
                              ("only a paused one after it", {"paused": [(START + 6 * MINUTE + 1, START + 6 * MINUTE + 2)]}),
                              ("marks unknown", {"marks": lambda symbol: None}), ("ranges unknown", {"ranges": lambda symbol, asked: {}}),
                              ("precision unknown", {"places": {}})):
            with self.subTest(name):
                self.assertEqual(cause(1, "2", **changed), "unexplained")

    def test_a_minute_whose_one_market_connection_was_down_at_its_end_is_beside_a_silence(self):
        """#6605, item 7: an outage of seconds over a minute's last mark, with a position open."""
        def cause(drop: int, back: int, gap: str, second: str = "", name: str = compare.MARKET_SOCKET, minute: int = 1) -> str | None:
            def socket(state: str, at: int, suffix: str = "") -> dict:
                return {"kind": "socket", "endpoint": name + suffix, "state": f"SocketState.{state}", "ts_event": START + at, "wall_ns": START + at}
            lines = [*journal([initialized("P", "ENTRY"), filled("P", START, "100", "2")], 4), socket("CONNECTED", 1), *[socket("CONNECTED", 2, second)] * bool(second),
                     socket("DISCONNECTED", drop), socket("CONNECTED", back)]
            lines += [{"kind": "snapshot", "minute_ns": START + i * MINUTE, "wall_ns": START + (i + 1) * MINUTE + 10**8,
                       "balance_total": str(1000 + (Decimal(gap) if i == minute else 0)), "unrealized_pnl": "0"} for i in range(4)]
            run = record(lines, [])
            groups = [shared.compare_group(a, a, {}, {}) for a in shared.groups(shared.orders(run["events"]))]
            found = equity.equity_differences(
                run["equity"], {START + i * MINUTE: Decimal(1000) for i in range(4)}, groups, run["taken"], (),
                lambda symbol: {START + i * MINUTE: Decimal(100) for i in range(4)}, {"BTCUSDT": [(0, 2)]},
                lambda symbol, asked: {at: (Decimal(90 if at == START else 99), Decimal(101)) for at in asked}, run["outages"])
            return found[0]["cause"]

        second = 10**9
        over = (2 * MINUTE - second, 2 * MINUTE + second)
        for name, given, expected in (
                ("over the minute's end", (*over, "-2"), "stale_marks"), ("more than its marks make", (*over, "-2.02"), "unexplained"),
                ("back before the end", (MINUTE + 20 * second, MINUTE + 25 * second, "-2"), "unexplained"),
                ("down since the minute's first second", (MINUTE + second, 2 * MINUTE + second, "-20"), "stale_marks"),
                ("down since later in it", (MINUTE + 3 * second, 2 * MINUTE + second, "-20"), "unexplained"),
                ("several market connections", (*over, "-2", "-1"), "unexplained"),
                ("the connection that brings no marks", (*over, "-2", "", "binance-futures-public-streams"), "unexplained"),
                ("another minute", (*over, "-2", "", compare.MARKET_SOCKET, 2), "unexplained")):
            with self.subTest(name):
                self.assertEqual(cause(*given), expected)

    def test_an_outage_ends_with_the_process_it_began_in(self):
        def line(kind: str, at: int, state: str = "") -> dict:
            return {"kind": kind, "endpoint": compare.MARKET_SOCKET, "state": f"SocketState.{state}", "ts_event": at}
        up, down = "CONNECTED", "DISCONNECTED"
        self.assertEqual(compare.outages([line("started", 0), line("socket", 1, up), line("socket", 5, down), line("resumed", 7),
                                          line("socket", 8, up), line("socket", 9, down)]), [(9, 2**63)])

    def test_a_resumed_runs_value_of_a_minute_it_was_down_in_is_the_pauses(self):
        """Paper runs 3 and 4 (2026-11-18, held) and the clean-room run 2 (2026-12-21, recovered, #5886): the minute a
        resumed run paused in is valued at a mark from before its recovery went live, not at the minute's last mark
        (run 4's 02:18 at 64199.16, the archive's MARK close 64257.75), held or not. A minute it ran through, before
        the pause or after the resume, stays unexplained and the comparison diverges by it."""
        pause, resumed = START + 2 * MINUTE + 2 * 10**9, START + 2 * MINUTE + 28 * 10**9
        lines = [*journal([], 2), {"kind": "stop_requested", "wall_ns": pause},
                 {"kind": "summary_written", "wall_ns": pause + 10**10}, {"kind": "resumed", "wall_ns": resumed},
                 *journal([], 5)[4:]]
        lines += [{"kind": "snapshot", "minute_ns": START + i * MINUTE, "wall_ns": START + (i + 1) * MINUTE + 10**8,
                   "balance_total": "100", "unrealized_pnl": "0"} for i in range(5)]
        replayed = {START + i * MINUTE: Decimal(100) for i in range(5)}
        run_equity = [(minute, Decimal("100.5") if minute in (START + MINUTE, START + 2 * MINUTE, START + 4 * MINUTE)
                       else value) for minute, value in replayed.items()]
        for declared in (False, True):
            with self.subTest(declared=declared):
                run = record([lines[0] | {"recovery_declared": declared}, *lines[1:]], [])
                self.assertEqual(run["held"], None if declared else resumed)
                explained = equity.equity_differences(run_equity, replayed, [], run["taken"], run["paused"])
                self.assertEqual([(item["minute_ns"], item["cause"]) for item in explained],
                                 list(zip((START + MINUTE, START + 2 * MINUTE, START + 4 * MINUTE),
                                          ["unexplained", "paused", "unexplained"], strict=True)))
                only_pause = [(minute, replayed[minute] if minute != START + 2 * MINUTE else value)
                              for minute, value in run_equity]
                for path, unexplained in ((only_pause, 0), (run_equity, 2)):
                    found = equity.equity_differences(path, replayed, [], run["taken"], run["paused"])
                    summary = {"equity_unexplained_minutes": sum(item["cause"] == "unexplained" for item in found)}
                    self.assertEqual(summary["equity_unexplained_minutes"], unexplained)
                    self.assertEqual(rerun.divergence({"groups": [], "summary": summary}) is None, not unexplained)

    def test_the_replay_equity_is_read_at_each_snapshot_minutes_close(self):
        with tempfile.TemporaryDirectory() as root:
            reports = Path(root)
            with (reports / "account.csv").open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ts_event", "total"])
                writer.writerow(["2026-10-25 17:26:00+00:00", "100000.00"])
                # Nautilus writes a balance per account event: a fill's, at its bar's close, follows the one before it.
                writer.writerow(["2026-10-25 17:27:59.999000+00:00", "100010.00"])
                writer.writerow(["2026-10-25 17:27:59.999000+00:00", "99999.50"])
            with gzip.open(reports / "exposures.csv.gz", "wt", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ts_event_ns", "position_id", "notional_value", "unrealized_pnl", "realized_pnl"])
                writer.writerow([close_of(1), "P", "1000 USDT", "2.25 USDT", "0 USDT"])
                writer.writerow([close_of(1), "Q", "1000 USDT", "-0.25 USDT", "0 USDT"])
            found = equity.replay_equity(reports, [START, START + MINUTE])
        self.assertEqual(found, [[START, "100000.00"], [START + MINUTE, "100001.50"]])


class InputTests(unittest.TestCase):
    """The replay is the run's own: its leverage; and what the replay did not write is not read as none."""

    def compared_run(self, events_written: bool, preliminary: bool = False,
                     until: int | None = None, stage=None, remote: bool = False, source: bytes = b"") -> tuple[list[str], dict]:
        import json
        from unittest import mock
        from market import export, sources
        from replay import entry, unrecorded as replays
        from runtime import container
        unrecorded = replays.replay_unrecorded

        row = {"config": {"candidate": "example@1", "leverage": "5", "fees": {}}, "symbols": ["BTCUSDT"], "market_day": "2026-10-25",
               "source_sha256": "s" * 64, "image_ref": "image"}
        lines = journal([initialized("P-1", "ENTRY"), filled("P-1", START + 30 * 10**9, "100.0", "1")], 3)
        lines += [{"kind": "warmup", "instrument_id": BTC, "period": period, "bars": count, "sha256": "h"}
                  for period, count in (("1-MINUTE", 5), ("1-HOUR", 2), ("1-DAY", 3))]
        argv: list[str] = []

        def replayed(given, output):
            self.assertEqual(given.terms_day, row["market_day"])  # the run's own terms (#5082)
            argv.extend(given.argv)
            reports = Path(output) / entry.REPORTS
            reports.mkdir(parents=True)
            if events_written:
                with gzip.open(reports / "order_events.jsonl.gz", "wt") as stream:
                    for event in (initialized("R-1", "ENTRY"), filled("R-1", START + 30 * 10**9, "100.0", "1")):
                        stream.write(json.dumps(event) + "\n")
            return {"path": str(output), "status": "passed", "problems": []}

        overlay = mock.Mock(return_value=({}, {"data_source": "rest"}))
        with tempfile.TemporaryDirectory() as name, \
                mock.patch("crosscheck.preliminary.overlay", overlay), \
                registration_seams.use(resolve_runtime=lambda ref: {"image_ref": ref},
                                       declared_warmup=lambda identity, source, entry_class: {
                                           "1-MINUTE": 0, "4-HOUR": 1, "1-HOUR": 1, "1-DAY": 1}), \
                mock.patch.object(compare.db, "connect"), \
                mock.patch.object(compare.records, "read_paper_run", return_value=row), \
                mock.patch.object(compare.records, "seal_of", return_value=None if until else {}), \
                mock.patch.object(compare.records, "read_source", return_value={"source": source, "entry_class": "E"}), \
                mock.patch.object(compare, "_journal", return_value=lines), \
                mock.patch.object(compare.records, "paper_files", return_value={}) as sealed_files, \
                contextlib.ExitStack() as cut, \
                mock.patch.object(compare, "window", return_value=(START, START + 3 * MINUTE)), \
                mock.patch.object(rerun, "archive", return_value=("c" * 32, {"BTCUSDT": archived(3)})), \
                mock.patch("market.files.open_market"), mock.patch("market.instrument.terms", return_value={}), \
                mock.patch.object(rerun, "archive_warmup", return_value={}), \
                mock.patch.object(compare.run_journal, "published_settlements", return_value={}) as published, \
                mock.patch.object(replays, "replay_unrecorded", side_effect=unrecorded if stage else replayed), \
                mock.patch("paper.runs.ledger_key", return_value="k"), \
                mock.patch("paper.recovery.operation", return_value=nullcontext()) as locked, \
                mock.patch("replay.seams.current") as docker:
            # An in-run comparison's cut, and the process limits it sets, restored after it.
            for patch in (mock.patch.object(compare, "Cut", return_value=lines), mock.patch("paper.runs.run_dir"),
                          mock.patch.object(compare.os, "nice"),
                          mock.patch.dict(container.__dict__), mock.patch.dict(sources.__dict__),
                          mock.patch.dict(export.__dict__)):
                cut.enter_context(patch)
            if stage:  # the stages themselves (replay.unrecorded), not the whole unrecorded replay
                cut.enter_context(mock.patch.object(replays, "_unrecorded", side_effect=stage))
            profile = object()
            fetched = None
            if remote:  # a remote run's records come read back (paper.remote), never from this Paper database
                from paper.remote import Fetched
                fetched = Fetched("box", "0123456789ab", 7, row, {}, {"source": b"", "entry_class": "E"},
                                  {"reports/order_events.jsonl.gz": b"", "events/0.jsonl.gz": b""})
                self.journal_file = cut.enter_context(
                    mock.patch.object(compare.run_journal, "JournalFile", return_value=lines))
                compare.db.connect.side_effect = AssertionError("a remote run reads no Paper database")
            self.found = found = compare.compare(profile, {}, None, 7, Path(name) / "out", preliminary=preliminary,
                                                 until=until, remote=fetched)
            self.assertEqual(published.call_args.args[1], START + 3 * MINUTE - 10**6, "the replay books none at its end (#6945)")
            self.overlaid = overlay.call_args
            self.sealed_read = [call.args[2:] for call in sealed_files.call_args_list]
            # One comparison of a run at a time, which first removes the stages a killed one left (#5081).
            key = "remote-0123456789ab" if remote else "k"
            locked.assert_called_once_with(profile, f"paper-compare-{key}-7" if remote else "paper-compare-7")
            self.assertEqual([call.args for call in docker.stop.call_args_list],
                             [(f"trade-paper-compare-{key}-7-{stage}",) for stage in ("native", "audit", "received-native", "received-audit", "late-native", "late-audit")])
            result = json.loads(Path(found["path"]).read_text(encoding="utf-8"))
        return argv, result

    def test_a_preliminary_comparison_reads_the_kinds_its_source_names(self):
        """#6605 item 8: it read every kind for every contract, whatever the source follows."""
        for source, kinds in ((b"", []), (b"DataType(PremiumIndex)", ["premium_index"])):
            self.compared_run(True, preliminary=True, source=source)
            self.assertEqual(self.overlaid.args[4], kinds)

    def test_an_archive_that_does_not_cover_the_run_refuses_before_any_binance_read(self):
        """#5890: a rate-limited Binance kept COMPARE_UNCOVERED waiting 22 minutes on the published settlements."""
        from unittest import mock
        from shared.refusals import refuse
        row = {"config": {"candidate": "example@1", "leverage": "5"}, "symbols": ["BTCUSDT"], "market_day": "2026-10-25",
               "source_sha256": "s" * 64, "image_ref": "image"}
        uncovered = refuse("COMPARE_UNCOVERED", "the market holds the run's minutes only to nothing")
        with mock.patch.object(compare.db, "connect"), \
                mock.patch.object(compare.records, "read_paper_run", return_value=row), \
                mock.patch.object(compare.records, "seal_of", return_value={"stopped_ns": START + 3 * MINUTE}), \
                mock.patch.object(compare.records, "read_source", return_value={"source": b"", "entry_class": "E"}), \
                mock.patch.object(compare.records, "paper_files", return_value={}), \
                mock.patch.object(compare, "_journal", return_value=journal([], 3) + [
                    {"kind": "position", "wall_ns": START + MINUTE, "ts_event": START + MINUTE, "type": "PositionOpened",
                     "instrument_id": BTC, "position_id": "P-1", "signed_qty": "1"}]), \
                mock.patch.object(compare, "window", return_value=(START, START + 3 * MINUTE)), \
                mock.patch.object(rerun, "archive", side_effect=uncovered) as checked, \
                mock.patch("market.files.open_market"), mock.patch("market.instrument.terms", return_value={}), \
                mock.patch("market.sources._get", side_effect=AssertionError("a Binance read")), \
                mock.patch("paper.runs.ledger_key", return_value="k"), \
                mock.patch("paper.recovery.operation", return_value=nullcontext()), \
                mock.patch("replay.seams.current"):
            assert_refused(self, "COMPARE_UNCOVERED", compare.compare, object(), {}, None, 7, Path("/nonexistent"))
        self.assertEqual(checked.call_args.args[1:], (None, ["BTCUSDT"], START, START + 3 * MINUTE, {}))

    def test_a_sealed_run_reads_its_native_order_events_and_a_running_one_has_none(self):
        """#5512: the trailing terms come from the seal's native events; an in-run comparison has none to read."""
        self.compared_run(events_written=True)
        self.assertEqual(self.sealed_read, [("reports/order_events.jsonl.gz",)])
        self.compared_run(events_written=True, preliminary=True, until=START + 3 * MINUTE)
        self.assertEqual(self.sealed_read, [])

    def test_a_remote_run_is_compared_from_its_records_read_back(self):
        """docs/plans/remote-execution-ssh-20261220.zh.md §5: the same comparison, of records the host sent."""
        _, result = self.compared_run(events_written=True, remote=True)
        self.assertEqual(self.sealed_read, [])
        self.journal_file.assert_called_once_with({"events/0.jsonl.gz": b""})  # the fetched journal, not the database's
        self.assertEqual((result["remote"], result["paper_id"], result["source_sha256"]), ("box", 7, "s" * 64))
        from paper.remote import Fetched
        from shared.errors import Refusal
        fetched = Fetched("box", "0123456789ab", 8, {}, {}, {}, {})
        for paper_id, until in ((7, None), (8, 1)):
            with self.subTest(paper_id=paper_id, until=until), self.assertRaises(Refusal) as refused:
                compare.compare(object(), {}, None, paper_id, Path("/nowhere"), until=until, remote=fetched)
            self.assertEqual(refused.exception.code, "USAGE_ERROR")

    def test_a_cut_is_refused_on_a_sealed_run_in_the_future_and_a_running_run_needs_one(self):
        """Gate B's `--until` (docs/plans/paper-parity-gates-20261207.zh.md)."""
        from unittest import mock
        from shared.errors import Refusal
        row = {"source_sha256": "s" * 64}
        for sealed, until, preliminary, code in (({}, 1, True, "USAGE_ERROR"), (None, None, True, "PAPER_RUN_ACTIVE"),
                                                 (None, 1, False, "PAPER_RUN_ACTIVE"),
                                                 (None, 4 * 10**18, True, "USAGE_ERROR")):
            with self.subTest(sealed=sealed, until=until, preliminary=preliminary), \
                    mock.patch.object(compare.db, "connect"), \
                    mock.patch.object(compare.records, "read_paper_run", return_value=row), \
                    mock.patch.object(compare.records, "seal_of", return_value=sealed), \
                    mock.patch.object(compare.records, "read_source", return_value={}), \
                    mock.patch("paper.runs.run_dir", return_value=Path("/nowhere")), \
                    mock.patch("paper.runs.ledger_key", return_value="k"), \
                    mock.patch("paper.recovery.operation", return_value=nullcontext()), \
                    mock.patch("replay.seams.current"), \
                    self.assertRaises(Refusal) as raised:
                compare.compare(object(), {}, None, 7, Path("/nowhere/out"), preliminary=preliminary, until=until)
            self.assertEqual(raised.exception.code, code)

    def test_the_replay_runs_at_the_runs_leverage_balance_and_start_on_the_history_it_received(self):
        argv, result = self.compared_run(True)
        self.assertEqual(argv[argv.index("--leverage") + 1], "5")
        self.assertEqual(argv[argv.index("--starting-balance") + 1], compare.ACCOUNT_CONTRACT["starting_balance_usdt"])
        self.assertEqual(argv[argv.index("--trade-start") + 1], "2026-10-25T17:26:00Z")
        # Only a one-minute history comes from the window's minutes, the five before 17:26; the hours and days are
        # Binance's klines, which the export holds from the contract's start.
        self.assertEqual(argv[argv.index("--start") + 1], "2026-10-25T17:21:00Z")
        self.assertEqual((result["summary"]["same"], len(result["groups"])), (1, 1))
        # #5128: a preliminary market holds the klines of every period the source declares, 4-HOUR with no history too
        self.compared_run(True, preliminary=True)
        self.assertEqual(self.overlaid.args[-1], ("1d", "1h", "4h"))

    def test_the_command_says_where_a_run_was_cut_and_puts_comparison_json_in_place_whole(self):
        from unittest import mock
        import os
        for until, said in ((None, None), (START + 2 * MINUTE, "2026-10-25T17:28:00Z")):
            with self.subTest(until=until), mock.patch("os.replace", wraps=os.replace) as renamed:
                self.compared_run(True, preliminary=until is not None, until=until)
                renamed_onto = [Path(call.args[1]).name for call in renamed.call_args_list]
                self.assertEqual((self.found.get("until", "absent"), "comparison.json" in renamed_onto), (said, True))

    def test_an_in_run_comparison_never_replays_a_killed_stage_at_a_smaller_limit(self):
        """#5236: a pool run's stages were killed at its replay's size and replayed again at 1536 MiB, which could
        never fit; at most as much again, at the limit paper.parity waited for, and then refused."""
        from unittest import mock
        from market import export
        from runtime import container
        from shared.errors import Refusal
        from shared.refusals import refuse
        sizes, workers = [], []

        def killed(given, output):
            sizes.append(container.memory_size(given.memory))
            workers.append(export.__dict__.get("MOST_WORKERS"))
            raise refuse("STAGE_MEMORY_LIMIT", "killed")
        with mock.patch.object(rerun, "stage_memory", return_value=4109 * 2**20) as sized, \
                self.assertRaises(Refusal) as caught:
            self.compared_run(True, preliminary=True, until=START + 4 * MINUTE, stage=killed)
        self.assertEqual(caught.exception.code, "STAGE_MEMORY_LIMIT")
        self.assertEqual({call.args[2] for call in sized.call_args_list}, {3}, "the kline periods its source declares")
        self.assertEqual(sizes, ["4109m"], "one attempt at the one limit, no smaller retry")
        self.assertEqual(workers, [1], "its export reads with one worker")

    def test_the_comparison_reads_the_archives_marks_for_the_papers_equity(self):
        from unittest import mock
        with mock.patch("market.read.stored_bars",
                        return_value={"bars": {"rows": archived(1, {0: "0.93241752"})}}) as stored:
            self.assertEqual(rerun.archive_marks({}, "2026-10-25", "BTCUSDT", START, START + MINUTE),
                             {START: Decimal("0.93241752")})
        self.assertEqual(stored.call_args.args[3], "MARK")

    def test_a_replay_without_order_events_has_no_order_comparison(self):
        _, result = self.compared_run(False)
        self.assertIsNone(result["groups"])
        self.assertEqual({key: result["summary"][key] for key in ("run_fills", "replay_fills", "same", "run_only")},
                         {"run_fills": 1, "replay_fills": None, "same": None, "run_only": None})

    def test_each_contract_counts_every_bar_its_list_leaves_out(self):
        minutes = shared.LISTED + 10
        found = compared(journal([], minutes, skip=tuple(range(minutes))), [],
                         {"BTCUSDT": archived(minutes, {0: "99.0"})}, START + minutes * MINUTE)
        listed = found["inputs"]["BTCUSDT"]["bars"]
        self.assertEqual((len(listed["missing"]), listed["missing_bars"]), (shared.LISTED, minutes))
        self.assertEqual(listed["differing_bars"], 0)

    def test_the_archive_reads_the_bars_alone(self):
        """CF-24: the comparison compares bars; it does not read the funding settlements beside them."""
        from unittest import mock
        from market import read
        rows = archived(3)
        with mock.patch.object(read, "stored_bars", return_value={"market_day": "c" * 32, "bars": {"rows": rows}}) as stored:
            commit, found = rerun.archive({}, None, ["BTCUSDT"], START, START + 3 * MINUTE)
            self.assertEqual(stored.call_args_list[0].args[5], shared.utc_text(START + 2 * MINUTE),
                             "the coverage check reads the last minute alone (#4966)")
            self.assertEqual((commit, dict(found)), ("c" * 32, {"BTCUSDT": rows}))
            self.assertEqual(stored.call_count, 2, "then the comparison reads the contract's minutes once")
        self.assertIs(stored.call_args.kwargs.get("funding"), False)

    def test_a_contract_delisted_in_the_run_is_held_to_its_minutes_before_that(self):
        """#6390: Binance has no bar of it later, so the archive covers the run and none is missing after."""
        from unittest import mock
        from market import read
        at = START + 2 * MINUTE
        with mock.patch.object(read, "stored_bars", return_value={"market_day": "c" * 32, "bars": {"rows": archived(2)}}) as stored:
            assert_refused(self, "COMPARE_UNCOVERED", rerun.archive, {}, None, ["BTCUSDT"], START, START + 5 * MINUTE)
            _, found = rerun.archive({}, None, ["BTCUSDT"], START, START + 5 * MINUTE, {"BTCUSDT": [at, "100.05"]})
            self.assertEqual(found["BTCUSDT"], archived(2))
            self.assertEqual(stored.call_args.args[5:7], (shared.utc_text(START), shared.utc_text(at)))
        lines = [*journal([], 4), {"kind": "delisted", "instrument_id": BTC, "termination_ns": at, "wall_ns": at},
                 {"kind": "settlement", "instrument_id": BTC, "termination_ns": at, "price": "100.05", "wall_ns": at + MINUTE}]
        self.assertEqual(record(lines, [])["ended"], {"BTCUSDT": [at, "100.05"]})
        inputs = compared(lines, [], {"BTCUSDT": archived(2)}, START + 5 * MINUTE)["inputs"]["BTCUSDT"]["bars"]
        self.assertEqual((inputs["live"], inputs["archive"]), (2, 2), "what the feed still sent after it is not compared")


    def test_a_settlement_pairs_with_the_replays_at_the_same_price_and_names_what_differs(self):
        """#6390: the run closes a delisted contract by its own order, minutes after the replay's engine does."""
        at, sent = START + 3 * MINUTE, START + 5 * MINUTE
        opened = [initialized("P1", "ENTRY"), filled("P1", close_of(1), "100.0", "1")]
        closing = "EXPIRATION-PAPER-P-1"
        tag = settlement.TAG
        paper = [*opened, {**initialized(closing, tag, "SELL"), "ts_event": sent, "order_type": "LIMIT", "price": "100.05",
                           "reduce_only": True, "quantity": "1"}, filled(closing, sent, "100.05", "1", "SELL")]
        replay = [initialized("R1", "ENTRY"), filled("R1", close_of(1), "100.0", "1"),
                  {**initialized("EXPIRATION-BINANCE-1", tag, "SELL"), "ts_event": at, "order_type": "MARKET",
                   "reduce_only": True, "quantity": "1"}, filled("EXPIRATION-BINANCE-1", at, "100.05", "1", "SELL")]
        for events in (paper, replay):
            for event in events:
                event["position_id"] = "P-1"
        said = {"kind": "settlement", "instrument_id": BTC, "termination_ns": at, "price": "100.05", "orders": [closing],
                "wall_ns": sent + 10**9}
        delisted = {"kind": "delisted", "instrument_id": BTC, "termination_ns": at, "wall_ns": at + 10**9}
        found = compared([*journal(paper, 3), delisted, said], replay, {"BTCUSDT": archived(3)}, START + 6 * MINUTE)
        (group,) = found["groups"]
        self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("settlement", False))
        row = group["orders"][group["first"]]
        self.assertEqual([row[side]["fill"]["px"] for side in ("run", "replay")], ["100.05", "100.05"])
        # Without the run's own record of a settlement it stays unexplained.
        unsaid = compared(journal(paper, 3), replay, {"BTCUSDT": archived(3)}, START + 6 * MINUTE)["groups"][0]
        self.assertEqual(unsaid["cause"], "unexplained")


class ExportTests(unittest.TestCase):
    def test_a_comparisons_market_export_is_fresh_so_it_goes_with_the_replay(self):
        # On the Paper host the temporary directory is a host directory: a reused export there is never evicted.
        from unittest import mock
        from replay import entry, unrecorded as replays

        exported = {"root": "/tmp/export", "fresh": True}
        with tempfile.TemporaryDirectory() as name, \
                mock.patch.object(entry.registration_inputs, "market_inputs", return_value=exported) as export, \
                mock.patch.object(entry.registration_seams, "current",
                                  mock.Mock(resolve_runtime=mock.Mock(return_value={"runtime_contract": "c"}),
                                            inspect_runtime=mock.Mock(side_effect=RuntimeError("stop")))), \
                mock.patch.object(entry.registration_inputs, "cleanup") as cleanup:
            with self.assertRaises(RuntimeError):
                replays.replay_unrecorded(unrecorded(at="c" * 40, argv=["--start", "2025-01-01T00:00:00Z", "--end", "2025-01-02T00:00:00Z", "--symbols", "BTCUSDT"]), Path(name) / "out")
        self.assertIs(export.call_args.args[5], True)
        cleanup.assert_called_once_with(exported)
