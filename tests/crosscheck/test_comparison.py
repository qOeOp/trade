"""If this fails, a run compared with its replay (Paper or Live) is misjudged: an order filled in pieces counts
as several, an exit lands in another position's group, concurrent positions or a scale-out's exits are paired across
each other and read as differences or a look-ahead suspect, a difference is called unexplained while a known product
cause (a missing, late or differing live bar, the warm-up, the contract terms or fee rates, the window's end, Live's entry gate,
funding Paper's account did not book) applies,
the causes are not tried in their order, a difference the replay did not make alone is a look-ahead suspect, a later
difference is taken for a cause of its own, or a warm-up the archive repeats exactly reads as different."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from engine import kline_events
from engine.config import METRICS_RHYTHMS, utc_text
from crosscheck import causes, comparison, equity, fed, rerun
from deploy import notices
from shared.refusals import refuse


MINUTE = comparison.MINUTE_NS
START = 1_792_949_160 * 10**9  # 2026-10-25T17:26:00Z
BTC = "BTCUSDT-PERP.BINANCE"
LOT = {"BTCUSDT": {"size_increment": "0.001"}}


def close_of(i: int) -> int:
    return START + (i + 1) * MINUTE - 10**6


def order(name: str, tag: str, side: str, at: int, qty: str = "1", *, kind: str = "LIMIT", price: str | None = "100.0",
          trigger: str | None = None, reduce_only: bool | None = None) -> dict:
    return {"type": "OrderInitialized", "client_order_id": name, "instrument_id": BTC, "order_side": side,
            "order_type": kind, "quantity": qty, "price": price, "trigger_price": trigger, "tags": [tag],
            "reduce_only": tag != "ENTRY" if reduce_only is None else reduce_only, "ts_init": at, "ts_event": at}


def fill(name: str, at: int, px: str, qty: str, side: str, position: str, commission: str = "0.10 USDT") -> dict:
    return {"type": "OrderFilled", "client_order_id": name, "instrument_id": BTC, "order_side": side, "last_px": px,
            "last_qty": qty, "commission": commission, "position_id": position, "ts_event": at}


def bar(i: int, close: str = "100.0", wall_ns: int | None = None) -> dict:
    return {"instrument_id": BTC, "ts_event": close_of(i), "wall_ns": close_of(i) + 10**7 if wall_ns is None else wall_ns,
            "open": "100.0", "high": "101.0", "low": "99.0", "close": close, "volume": "5"}


def archived(minutes: int, closes: dict[int, str] | None = None) -> list[list]:
    return [[START // 10**6 + i * 60_000, START // 10**6 + i * 60_000 + 59_999, "100.0", "101.0", "99.0",
             (closes or {}).get(i, "100.0"), "5"] for i in range(minutes)]


def kline_row(i: int) -> dict:
    """The run's kline_events line of bar `i`'s close (sent())."""
    return {"kind": "kline_events", **kline_events.lines([(BTC, close_of(i), sent(i)["event_ns"])])[0]}


def sent(i: int, delay: int = 10**6) -> dict:
    """Binance's event time E of bar `i` as bars() reads it: sent `delay` after its close's last millisecond."""
    return {"instrument_id": BTC, "ts_event": close_of(i), "event_ns": close_of(i) + 10**6 + delay}


def compared(run_events: list[dict], replay_events: list[dict], minutes: int = 40, *, skip: tuple[int, ...] = (),
             closes: dict[int, str] | None = None, late: tuple[int, ...] = (), early: tuple[int, ...] = (),
             unknown: tuple[int, ...] = (), **context) -> dict:
    bars = [bar(i, (closes or {}).get(i, "100.0"))
            | {"ts_init": close_of(i) - 10**6 if i in early else close_of(i) + 5 * 10**9 if i in late else close_of(i) + 10**7}
            for i in range(minutes) if i not in skip]
    events = [sent(i) for i in range(minutes) if i not in unknown]
    run = {"bars": bars, "kline_events": events, "events": run_events,
           **{key: context.pop(key) for key in ("warmup", "terms", "fees", "settlements",
                                                                                   "gate", *fed.VALUES, "unbooked", "paused", "matched_on_arrival", "venue_fills") if key in context}}
    return comparison.compare(run, replay_events, {"BTCUSDT": archived(minutes)}, None, START, START + minutes * MINUTE,
                             **context)


def metered(at: int, position_ratio: str = "1.8441", wall_ns: int | None = None) -> dict:
    """A metrics row Live's source received, reaching it at `at` (ts_event 10 minutes earlier)."""
    return {"kind": "metrics", "instrument_id": BTC, "ts_event": at - 10 * MINUTE,
            "wall_ns": at + 10**9 if wall_ns is None else wall_ns, "sum_open_interest": "97897.5650000000000000",
            "count_toptrader_long_short_ratio": "3.6904000000000000", "sum_toptrader_long_short_ratio": position_ratio,
            "count_long_short_ratio": None}


def stored_metrics(*arrivals: int) -> list[list]:
    return [[at - 10 * MINUTE, "97897.565", "3.6904", "1.8441", None, {}] for at in arrivals]


def bracket(prefix: str, at: int, filled_at: int, position: str, *, qty: str = "1", px: str = "100.0",
            delay: int = 0) -> list[dict]:
    """An entry filled at `filled_at` with its stop (never filled)."""
    return [order(f"{prefix}-E", "ENTRY", "BUY", at + delay, qty, price=px),
            fill(f"{prefix}-E", filled_at + delay, px, qty, "BUY", position),
            order(f"{prefix}-S", "STOP_LOSS", "SELL", filled_at + delay, qty, kind="STOP_MARKET", price=None,
                  trigger="95.0")]


class Groups(unittest.TestCase):
    def test_an_order_filled_in_pieces_is_one_order_at_its_weighted_price(self):
        [found] = comparison.orders([order("A", "ENTRY", "BUY", START, "4"), fill("A", close_of(2), "100.0", "1", "BUY", "P"),
                                    fill("A", close_of(2), "100.4", "3", "BUY", "P")])
        self.assertEqual((found["filled"]["qty"], found["filled"]["px"], found["role"], found["position"]),
                         (4, Decimal("100.3"), "entry", "P"))
        self.assertEqual(found["filled"]["commission"], Decimal("0.20"))

    def test_an_entry_its_stop_and_its_scale_out_are_one_group_and_concurrent_positions_two(self):
        events = [*bracket("A", close_of(1), close_of(1), "PA"), *bracket("B", close_of(2), close_of(2), "PB", qty="2"),
                  order("A-T1", "TAKE_PROFIT", "SELL", close_of(1), "0.5", price="102.0"),
                  order("A-T2", "TAKE_PROFIT", "SELL", close_of(1), "0.5", price="103.0"),
                  fill("A-T1", close_of(5), "102.0", "0.5", "SELL", "PA")]
        found = comparison.groups(comparison.orders(events))
        self.assertEqual([(g["entry"]["order"], [o["order"] for o in g["exits"]]) for g in found],
                         [("A-E", ["A-S", "A-T1", "A-T2"]), ("B-E", ["B-S"])])

    def test_an_unfilled_exit_goes_to_the_latest_position_that_still_held_its_quantity(self):
        events = [*bracket("A", close_of(1), close_of(1), "PA", qty="1"), *bracket("B", close_of(3), close_of(3), "PB", qty="2"),
                  order("X", "TAKE_PROFIT", "SELL", close_of(4), "2", price="103.0")]
        found = comparison.groups(comparison.orders(events))
        self.assertEqual([o["order"] for o in found[1]["exits"]], ["B-S", "X"])

    def test_an_order_that_is_not_reduce_only_is_an_entry_whatever_its_tags(self):
        """#5511: engine.order_rules takes an entry as an order that is not reduce-only; by its tags an untagged entry was
        'other' and a stop entry a 'stop', so no unfilled-entry count or unbooked funding ever read them."""
        found = comparison.orders([order("A", "BREAKOUT", "BUY", START, reduce_only=False),
                                   order("B", "STOP_LOSS", "BUY", START, kind="STOP_MARKET", price=None, trigger="101.0",
                                         reduce_only=False)])
        self.assertEqual([item["role"] for item in found], ["entry", "entry"])

    def test_a_stop_sent_on_its_entrys_fill_holds_it_while_the_hosts_clock_is_behind_the_venues(self):
        """#5513: a stop is decided by the run's clock, after the fill reached it (its ts_init); the venue's fill time
        (ts_event) may be later still, and the stop was given no position."""
        fill_ns, behind = close_of(2), 100 * 10**6
        events = [order("E", "ENTRY", "BUY", close_of(1)),
                  fill("E", fill_ns, "100.0", "1", "BUY", "P") | {"ts_init": fill_ns - behind + 5 * 10**6},
                  order("S", "STOP_LOSS", "SELL", fill_ns - behind + 10 * 10**6, kind="STOP_MARKET", price=None,
                        trigger="95.0")]
        [group] = comparison.groups(comparison.orders(events))
        self.assertEqual([item["order"] for item in group["exits"]], ["S"])


class Pairing(unittest.TestCase):
    """The pairing by entry order (user 2026-11-12) against the earlier pairing by contract, side, role and time."""

    def concurrent(self, paper_late: int, replay_ids: tuple[str, str] = ("r9", "r1")) -> tuple[list[dict], list[dict]]:
        """Two longs X (1) and Y (2) entered on the same bar, each closed by its own target. By default the replay's
        order IDs sort Y before X, as random UUIDs may; the run's Y target fills `paper_late` minutes after the
        replay's."""
        def side(prefix: str, x: str, y: str, late: int) -> list[dict]:
            return [order(x + "-E", "ENTRY", "BUY", close_of(2), "1"), fill(x + "-E", close_of(2), "100.0", "1", "BUY", prefix + "X"),
                    order(y + "-E", "ENTRY", "BUY", close_of(2), "2", price="99.5"),
                    fill(y + "-E", close_of(2), "99.5", "2", "BUY", prefix + "Y"),
                    order(x + "-T", "TAKE_PROFIT", "SELL", close_of(2), "1", price="101.0"),
                    order(y + "-T", "TAKE_PROFIT", "SELL", close_of(2), "2", price="101.5"),
                    fill(x + "-T", close_of(10), "101.0", "1", "SELL", prefix + "X"),
                    fill(y + "-T", close_of(10 + late), "101.5", "2", "SELL", prefix + "Y")]
        return side("p", "p1", "p2", paper_late), side("r", *replay_ids, 0)

    def test_concurrent_positions_that_agree_are_the_same(self):
        """Positive control: the time pairing paired the run's X entry and target with the replay's Y ones (the
        nearest, then the first by order ID) and read these identical runs as four unexplained quantity
        differences."""
        found = compared(*self.concurrent(0))
        self.assertEqual((found["summary"]["groups"], found["summary"]["same"]), (2, 2))

    def test_a_later_exit_of_one_concurrent_position_is_that_groups_difference_alone(self):
        """The time pairing read X as differing too, and Y's late target as a replay-only and a paper-only fill."""
        found = compared(*self.concurrent(15))
        x, y = found["groups"]
        self.assertEqual((x["class"], x["run_position"], x["replay_position"]), ("same", "pX", "rX"))
        self.assertEqual((y["class"], y["stage"], y["orders"][y["first"]]["class"], y["cause"], y["look_ahead_suspect"]),
                         ("differs", "fill", "time", "unexplained", False))
        self.assertEqual(found["summary"]["look_ahead_suspects"], 0)

    def test_an_exit_later_than_pair_ns_stays_in_its_group_and_is_no_look_ahead_suspect(self):
        """Positive control: with X and Y in order, the time pairing found no run fill within PAIR_NS of the replay's
        Y target and flagged it, a replay-only fill without a live cause, as a look-ahead suspect."""
        found = compared(*self.concurrent(15, ("r1", "r2")))
        self.assertEqual([(g["class"], g["stage"], g.get("look_ahead_suspect")) for g in found["groups"]],
                         [("same", None, None), ("differs", "fill", False)])
        self.assertEqual(found["summary"]["look_ahead_suspects"], 0)

    def test_a_scale_outs_targets_sent_at_one_instant_pair_by_their_terms_not_their_ids(self):
        """Found on a real replay: a source sends both targets in one callback, at one ts_init, and the native reports
        list orders by ID, so neither gives the order they were sent in; by ID these targets cross."""
        def side(prefix: str, first: str, second: str) -> list[dict]:
            return [order(prefix + "E", "ENTRY", "BUY", close_of(1)), fill(prefix + "E", close_of(1), "100.0", "1", "BUY", prefix),
                    order(first, "TAKE_PROFIT", "SELL", close_of(1), "0.5", price="101.0"),
                    order(second, "TAKE_PROFIT", "SELL", close_of(1), "0.5", price="102.0"),
                    fill(first, close_of(6), "101.0", "0.5", "SELL", prefix), fill(second, close_of(6), "102.0", "0.5", "SELL", prefix)]
        found = compared(side("p", "p-b", "p-a"), side("r", "r-a", "r-b"))
        [group] = found["groups"]
        self.assertEqual(group["class"], "same")
        self.assertEqual([(row["run"]["price"], row["replay"]["price"]) for row in group["orders"][1:]],
                         [("101", "101"), ("102", "102")])

    def test_exits_of_one_role_pair_in_the_order_they_were_decided_before_their_terms(self):
        """Each side's first target meets the other's first: by terms alone the run's later 105 met the replay's earlier
        104, a time difference, where the first difference is the first targets' price."""
        def side(prefix: str, first: str) -> list[dict]:
            return [order(prefix + "E", "ENTRY", "BUY", close_of(1)), fill(prefix + "E", close_of(1), "100.0", "1", "BUY", prefix),
                    order(prefix + "T1", "TAKE_PROFIT", "SELL", close_of(3), "0.5", price=first),
                    order(prefix + "T2", "TAKE_PROFIT", "SELL", close_of(6), "0.5", price="105.0")]
        [group] = compared(side("p", "110.0"), side("r", "104.0"))["groups"]
        self.assertEqual((group["first"], group["orders"][group["first"]]["class"]), (1, "price"))

    def test_trailing_stops_differ_by_their_activation_price_offset_and_offset_type(self):
        """#5512: a trailing stop has no price or trigger, its terms are its activation price, offset and offset type
        (Nautilus's OrderInitialized); one whose events carry none (a Paper run without its sealed native events) is
        compared without them and says so."""
        def trailing(name: str, activation: str | None, offset: str | None, kind: str = "BASIS_POINTS") -> dict:
            event = order(name, "STOP_LOSS", "SELL", START, kind="TRAILING_STOP_MARKET", price=None)
            return event | ({"activation_price": activation, "trailing_offset": offset,
                             "trailing_offset_type": kind} if offset else {})
        [same] = comparison.orders([trailing("A", "105.00", "100")])
        for other, expected, unknown in (
                (trailing("B", "120.00", "100"), "price", False), (trailing("B", "105.00", "500"), "price", False),
                (trailing("B", "105.00", "100", "PRICE"), "price", False), (trailing("B", None, "100"), "price", False),
                (trailing("B", "105.0", "100"), "same", False), (trailing("B", None, None), "same", True)):
            with self.subTest(other=other):
                row = comparison._row(same, comparison.orders([other])[0])
                self.assertEqual((row["class"], row.get("trail_unknown", False)), (expected, unknown))
        self.assertEqual(comparison._view(comparison.orders([trailing("B", None, None)])[0])["trail"], "unknown")

    def test_entries_further_apart_than_pair_ns_are_different_trades(self):
        run = bracket("p", close_of(1), close_of(1), "P")
        replay = bracket("r", close_of(1) + comparison.PAIR_NS + MINUTE, close_of(1) + comparison.PAIR_NS + MINUTE, "R")
        found = compared(run, replay)
        self.assertEqual([g["class"] for g in found["groups"]], ["run_only", "replay_only"])


    def test_only_groups_of_one_contract_side_and_kind_pair(self):
        """A group pairs only with one on its contract and side, and one with an entry only with one with an entry."""
        def group(instrument: str, side: str, *, entry: bool = True) -> dict:
            item = {"order": instrument + side, "init_ns": close_of(1), "type": "MARKET", "qty": Decimal(1),
                    "price": None, "trigger": None}
            return {"instrument": instrument, "side": side, "entry": item if entry else None,
                    "exits": [] if entry else [item], "position": None}
        btc, eth = "BTCUSDT-PERP.BINANCE", "ETHUSDT-PERP.BINANCE"
        for mine, other in ((group(btc, "BUY"), group(eth, "BUY")), (group(btc, "BUY"), group(btc, "SELL")),
                            (group(btc, "SELL"), group(btc, "SELL", entry=False))):
            self.assertEqual(comparison.pair([mine], [other]), [(mine, None), (None, other)])
        same = group(btc, "BUY"), group(btc, "BUY")
        self.assertEqual(comparison.pair([same[0]], [same[1]]), [same])


class Attribution(unittest.TestCase):
    def replay_only(self, **kwargs) -> dict:
        return compared([], bracket("r", close_of(5), close_of(5), "R"), **kwargs)["groups"][0]

    def test_a_replay_only_group_without_a_known_cause_is_a_look_ahead_suspect(self):
        group = self.replay_only()
        self.assertEqual((group["class"], group["cause"], group["look_ahead_suspect"]), ("replay_only", "unexplained", True))

    def test_a_run_only_group_without_a_known_cause_is_unexplained_and_no_suspect(self):
        group = compared(bracket("p", close_of(5), close_of(5), "P"), [])["groups"][0]
        self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("unexplained", False))

    def test_the_known_causes_are_tried_in_order(self):
        cases = [({"skip": (3,), "late": (5,), "closes": {4: "100.5"}}, "late_bar"),  # on its way when the replay decided
                 ({"skip": (3,), "late": (2,), "closes": {4: "100.5"}}, "missing_bar"),
                 ({"closes": {4: "100.5"}}, "bar_mismatch")]
        for given, cause in cases:
            with self.subTest(cause):  # the replay on the bars the run received trades as little as the run
                group = self.replay_only(**given, on=lambda bars: ([], None))
                self.assertEqual((group["cause"], group["look_ahead_suspect"]), (cause, False))

    def test_metrics_unlike_the_archives_come_after_a_late_bar_and_before_the_warm_up(self):
        given = {"metrics": [metered(START + MINUTE, "1.8442")],
                 "archived_rows": {"metrics": fed.Archived(10 * MINUTE, {"BTCUSDT": stored_metrics(START + MINUTE)}.get)}}
        for extra, cause in (({}, "metrics"), ({"late": (5,)}, "late_bar")):
            with self.subTest(cause):
                group = self.replay_only(**given, **extra)
                self.assertEqual(group["cause"], cause)
                self.assertEqual(group["evidence"]["differing_metrics"], 1)

    def test_a_fast_host_clock_makes_no_metrics_row_late(self):
        """#7056: with the clock ahead every row that came on time read as late, and that hid a look-ahead suspect."""
        second, at = 10**9, START + MINUTE
        stored = {"metrics": fed.Archived(10 * MINUTE, {"BTCUSDT": stored_metrics(at)}.get)}
        for lead, delay, late in ((5, 0, 0), (0, 5, 1), (5, 5, 1)):
            with self.subTest(lead=lead, delay=delay):
                rows = [{"kind": "bar", **bar(i), "ts_init": close_of(i) + lead * second} for i in range(40)]
                rows += [{"kind": "kline_events", "wall_ns": close_of(i) + (lead + 1) * second,
                          **kline_events.lines([(BTC, close_of(i), sent(i, 0)["event_ns"])])[0]} for i in range(40)]
                run = comparison.run_record([*rows, metered(at, wall_ns=at + (lead + delay) * second)], events=[])
                found = comparison.compare(run, bracket("r", close_of(5), close_of(5), "R"), {"BTCUSDT": archived(40)}, None, START,
                                           START + 40 * MINUTE, archived_rows=stored)
                self.assertEqual(found["summary"]["late_metrics"], late)
                group = found["groups"][0]
                self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("metrics", False) if late else ("unexplained", True))

    def test_a_concurrent_position_that_agreed_after_a_missing_bar_does_not_hide_it(self):
        """Found on a real replay: a position opened earlier and closed (agreeing) after the bar the run missed; the
        inputs since that position closed hold no missing bar, those since it was decided do."""
        def held(prefix: str, position: str) -> list[dict]:
            return [*bracket(prefix + "1", close_of(1), close_of(1), position),
                    order(prefix + "1-T", "TAKE_PROFIT", "SELL", close_of(1), price="101.0"),
                    fill(prefix + "1-T", close_of(20), "101.0", "1", "SELL", position)]
        group = compared(held("p", "P"), [*held("r", "R"), *bracket("r2", close_of(5), close_of(5), "R2")],
                         skip=(5,), on=lambda bars: (held("r", "R"), None))["groups"][1]
        self.assertEqual((group["class"], group["cause"], group["look_ahead_suspect"]), ("replay_only", "missing_bar", False))

    def test_a_late_bar_reached_the_run_more_than_two_seconds_after_binance_sent_it(self):
        """User 2026-11-18 (「按 Binance 发出时间算」): only the run's own delay makes a bar late. Binance sending a bar
        late is shown, never a cause; a bar with no kline_event is unknown."""
        late = comparison.LATE_NS
        bars = [bar(0) | {"ts_init": close_of(0) + 10**6 + 3 * 10**9 + late},  # Binance 3 s late, the run then 2 s
                bar(1) | {"ts_init": close_of(1) + 10**6 + 3 * 10**9 + 50 * 10**6},  # Binance 3 s late, the run on time
                bar(2) | {"ts_init": close_of(2) + 10**6 + late + 1},  # Binance on time, the run 2 s late
                bar(3) | {"ts_init": close_of(3) + 10**7}]  # no kline_event
        events = [sent(0, 3 * 10**9), sent(1, 3 * 10**9), sent(2, 0), sent(2, 5 * 10**9)]  # the first of a close stands
        found = comparison.bars(bars, {"BTCUSDT": archived(4)}, START, START + 4 * MINUTE, events)["BTCUSDT"]
        self.assertEqual((found["late"], found["unknown"]), ({close_of(2): (bars[2]["ts_init"],) * 2}, [close_of(3)]))
        self.assertEqual(found["sent"], {close_of(0): 3 * 10**9, close_of(1): 3 * 10**9, close_of(2): 0})
        result = compared([], bracket("r", close_of(5), close_of(5), "R"), unknown=(2,), late=(5,))
        self.assertEqual({key: result["summary"][key] for key in ("late_bars", "unknown_bars", "published_late_bars")},
                         {"late_bars": 1, "unknown_bars": 1, "published_late_bars": 0})
        self.assertEqual(result["inputs"]["BTCUSDT"]["bars"]["unknown"], [utc_text(close_of(2))])
        group = result["groups"][0]
        self.assertEqual((group["cause"], group["evidence"]["unknown_bars"]), ("late_bar", 1))

    def test_a_fast_host_clock_hides_no_look_ahead_suspect(self):
        """#5460: read as late bars, a clock 2.1 s ahead explained an entry only the replay had. The side connection's
        rows tell the clock's lead from a source whose bars come late, which stays a cause."""
        second = 10**9

        def judged(lead, delay, count=40, written=True):
            """The suspect and the late bars when the clock is `lead`(bar) ahead and the source's bars come `delay` late."""
            rows = [{"kind": "bar", **bar(at), "ts_init": close_of(at) + 10**6 + lead(at) + delay} for at in range(count)]
            rows += [{"kind": "kline_events", "wall_ns": close_of(at) + 10**6 + lead(at) + second if written else None,
                      **kline_events.lines([(BTC, close_of(at), sent(at, 0)["event_ns"])])[0]} for at in range(count)]
            run = comparison.run_record(rows)
            item = comparison.bars(run["bars"], {"BTCUSDT": archived(count)}, START, START + count * MINUTE,
                                   run["kline_events"], clock=run["clock"])["BTCUSDT"]
            entry = {"instrument": BTC, "class": "replay_only", "stage": "decision", "at_ns": close_of(0),
                     "orders": [{"class": "replay_only", "stage": "decision", "run": None,
                                 "replay": {"init_ns": close_of(0), "fill": None}}]}
            (group,) = causes.attribute([entry], {"BTCUSDT": item | {"late_aggregate": []}}, {}, {}, START,
                                            START + count * MINUTE)
            return group["cause"], group["look_ahead_suspect"], len(item["late"])

        transit = 50 * 10**6
        for lead in (21 * second // 10, 5 * second, 3600 * second):
            for count in (3, 10, 40):
                with self.subTest(lead=lead, count=count):
                    self.assertEqual(judged(lambda at, lead=lead: lead, transit, count), ("unexplained", True, 0))
        self.assertEqual(judged(lambda at: 0, 5 * second), ("late_bar", False, 40), "a slow source, its clock right")
        self.assertEqual(judged(lambda at: 0, 2 * second + 1), ("late_bar", False, 40), "a right clock moves no threshold")
        self.assertEqual(judged(lambda at: 5 * second, 5 * second), ("late_bar", False, 40), "both")
        self.assertEqual(judged(lambda at: 0, 5 * second, written=False), ("late_bar", False, 40))
        self.assertEqual(judged(lambda at: 3 * second if at < 60 else 0, transit, 120)[2], 30,
                         "a clock set right: only the half hour before it is still read as late")

    def test_a_kline_the_source_received_late_explains_a_difference(self):
        """Re-judge C-142 (doctor 20261114-30): a kline longer than a minute can reach the source late while the
        one-minute bars arrive on time. The run records a late_aggregate row (engine.realtime); the comparison derives
        its bucket's end and attributes the difference to it (user 2026-11-21, 「批准」)."""
        five = f"{BTC}-5-MINUTE-LAST-EXTERNAL"
        end = START + 4 * MINUTE  # 17:30, the 5-minute bucket's end before the group's decision
        late = {"kind": "late_aggregate", "bar_type": five, "ts_event": end - 10**6, "wall_ns": end + 90 * 10**9}
        market = [{"kind": "bar", **bar(i), "ts_init": close_of(i) + 10**7} for i in range(40)]
        market += [kline_row(i) for i in range(40)]
        archive = {"BTCUSDT": archived(40)}
        for rows, cause in (([], "unexplained"), ([late], "late_aggregate"),
                            ([late | {key: late[key] + 10 * MINUTE for key in ("ts_event", "wall_ns")}], "unexplained")):  # after the decision
            with self.subTest(cause=cause, rows=len(rows)):
                run = comparison.run_record(market + rows, events=[])
                result = comparison.compare(run, bracket("r", close_of(5), close_of(5), "R"), archive, None,
                                            START, START + 40 * MINUTE)
                group = result["groups"][0]
                self.assertEqual((group["cause"], group["look_ahead_suspect"]), (cause, cause == "unexplained"))
                self.assertEqual(group["evidence"]["late_aggregate_bars"], int(cause == "late_aggregate"))
                self.assertEqual(group["evidence"]["first"], utc_text(end) if cause == "late_aggregate" else None,
                                 "the late bucket is the group's first input defect (#4964)")
        self.assertEqual(result["inputs"]["BTCUSDT"]["bars"]["late_aggregate"],
                         [{"bar_type": five, "bucket_end": utc_text(end + 10 * MINUTE), "late_ms": "90000"}])

    def test_a_bar_with_no_event_time_while_the_side_connection_was_down_is_counted_apart(self):
        """User 2026-11-18 (「第二个限制我授权加字段」): a bar with no kline_event inside a recorded gap of the side
        connection (its kline_socket lines, from the process's start to its first up) is shown with the gap's reason,
        apart from the unknown ones. Neither is a cause."""
        events = [sent(i) for i in range(40) if i not in (0, 2, 3)]
        bars = [bar(i) | {"ts_init": close_of(i) + 10**7} for i in range(40)]
        sockets = [{"kind": "kline_socket", "state": "up", "at_ns": close_of(0) + 10**9},
                   {"kind": "kline_socket", "state": "down", "at_ns": close_of(2) - 10**9, "reason": "silent"},
                   {"kind": "kline_socket", "state": "up", "at_ns": close_of(2) + 10**9}]
        run = {"bars": bars, "kline_events": events, "kline_sockets": sockets, "side_starts": [START], "events": []}
        result = comparison.compare(run, bracket("r", close_of(5), close_of(5), "R"), {"BTCUSDT": archived(40)}, None,
                                    START, START + 40 * MINUTE)
        self.assertEqual({key: result["summary"][key] for key in ("unknown_bars", "side_down_bars")},
                         {"unknown_bars": 1, "side_down_bars": 2})
        self.assertEqual((result["inputs"]["BTCUSDT"]["bars"]["unknown"],
                          result["inputs"]["BTCUSDT"]["bars"]["side_down"]),
                         ([utc_text(close_of(3))], [{"close": utc_text(close_of(0)), "reason": "starting"},
                                                    {"close": utc_text(close_of(2)), "reason": "silent"}]))
        group = result["groups"][0]
        self.assertEqual((group["cause"], group["evidence"]["unknown_bars"], group["evidence"]["side_down_bars"],
                          group["evidence"]["side_down_reasons"]), ("unexplained", 1, 2, ["silent", "starting"]))

    def test_binance_sending_a_bar_late_is_shown_beside_a_difference_and_is_no_cause(self):
        events = [sent(i, 3 * 10**9 if i == 2 else 10**6) for i in range(40)]
        bars = [bar(i) | {"ts_init": close_of(i) + 10**6 + (3 * 10**9 if i == 2 else 10**6) + 10**7} for i in range(40)]
        run = {"bars": bars, "kline_events": events, "events": []}
        result = comparison.compare(run, bracket("r", close_of(5), close_of(5), "R"), {"BTCUSDT": archived(40)}, None,
                                    START, START + 40 * MINUTE)
        group = result["groups"][0]
        self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("unexplained", True))
        self.assertEqual((group["evidence"]["published_late_bars"], group["evidence"]["publication_delay_ms"],
                          result["summary"]["published_late_bars"], result["summary"]["late_bars"]), (1, "3000", 1, 0))
        self.assertEqual(result["inputs"]["BTCUSDT"]["bars"]["published_late"],
                         [{"close": utc_text(close_of(2)), "delay_ms": "3000"}])

    def test_a_revised_repeat_of_a_closed_bar_leaves_the_first_one_compared(self):
        """#4223: Live and Paper hand the source only the first bar of a minute and journal a revised repeat
        (docs/plans/repeated-bar-20261121.zh.md); the comparison keeps the bar the source decided on, so its
        difference from the archive stays, and so does its receipt time."""
        first = bar(0, "100.5") | {"ts_init": close_of(0) + 10**7}
        repeat = bar(0, "100.0") | {"ts_init": close_of(0) + 5 * 10**9}
        found = comparison.bars([first, repeat], {"BTCUSDT": archived(1)}, START, START + MINUTE,
                                [sent(0)])["BTCUSDT"]
        self.assertEqual((found["live"], found["differing"], found["late"]),
                         (1, {close_of(0): {"close": ["100.5", "100.0"]}}, {}))

    def test_a_run_record_written_out_in_pieces_compares_as_one_read_whole(self):
        """#4783: a run's bars and kline events are kept a contract at a time in pieces on disk; a repeat in a later
        piece still loses to the first bar of its minute, and the result is the one of rows held whole."""
        eth = "ETHUSDT-PERP.BINANCE"
        market = [row for i in range(6) for row in (
            {"kind": "bar", **bar(i, "100.5" if i == 2 else "100.0"), "ts_init": close_of(i) + 10**7},
            {"kind": "bar", **bar(i), "instrument_id": eth, "ts_init": close_of(i) + 5 * 10**9},
            kline_row(i))]
        market.append({"kind": "bar", **bar(2), "ts_init": close_of(2) + 5 * 10**9})  # a revised repeat, last
        archive = {"BTCUSDT": archived(6), "ETHUSDT": archived(6)}
        found = []
        for flush in (comparison.Contracts.FLUSH, 2):
            with self.subTest(flush=flush), mock.patch.object(comparison.Contracts, "FLUSH", flush):
                found.append(comparison.compare(comparison.run_record(iter(market), events=[]), None, archive, None,
                                                START, START + 6 * MINUTE))
        self.assertEqual(found[0], found[1])
        self.assertEqual((found[1]["summary"]["differing_bars"], found[1]["summary"]["late_bars"],
                          found[1]["inputs"]["ETHUSDT"]["bars"]["unknown_bars"]), (1, 0, 6))

    def test_an_early_bar_is_shown_beside_a_difference_and_is_no_cause(self):
        """Found on a two-contract Paper run (2026-11-13): the clock behind the venue's stamped bars before their
        close, and the Sandbox, matching at that stamp, expired a GTD order due at such a close a bar late. The
        early bars are shown; the difference stays unexplained and a look-ahead suspect (user 2026-11-14)."""
        found = comparison.bars([bar(0) | {"ts_init": close_of(0) - 1}, bar(1) | {"ts_init": close_of(1)}, bar(2)],
                                {"BTCUSDT": archived(3)}, START, START + 3 * MINUTE)["BTCUSDT"]
        self.assertEqual(found["early"], {close_of(0): 1})
        result = compared([], bracket("r", close_of(5), close_of(5), "R"), early=(2, 4))
        self.assertEqual((result["summary"]["early_bars"], result["inputs"]["BTCUSDT"]["bars"]["early"]),
                         (2, [{"close": utc_text(close_of(i)), "lead_ms": "1"} for i in (2, 4)]))
        group = result["groups"][0]
        self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("unexplained", True))
        self.assertEqual((group["evidence"]["early_bars"], group["evidence"]["early_lead_ms"], group["evidence"]["first"]),
                         (2, "1", None))
        # Control: with every bar stamped after its close, nothing is shown.
        self.assertEqual((self.replay_only()["evidence"]["early_bars"], self.replay_only()["evidence"]["early_lead_ms"]),
                         (0, None))
        # An early bar after the group's last order shows nothing about it; a known cause keeps its early bars.
        self.assertEqual(self.replay_only(early=(9,))["evidence"]["early_bars"], 0)
        late = self.replay_only(late=(5,), early=(3,))
        self.assertEqual((late["cause"], late["evidence"]["early_bars"]), ("late_bar", 1))

    def test_a_warm_up_unlike_the_archives_explains_a_difference_within_its_reach(self):
        got = {"bars": 3, "first_ts_event": START - 2 * MINUTE - 10**6, "last_ts_event": START - 10**6, "sha256": "a"}
        warm = {"warmup": {BTC: {"1-MINUTE": got}},
                "archived_warmup": {"BTCUSDT": {"1-MINUTE": {**got, "sha256s": ["b"]}}}}
        near = compared([], bracket("r", close_of(1), close_of(1), "R"), **warm)["groups"][0]
        far = compared([], bracket("r", close_of(5), close_of(5), "R"), **warm)["groups"][0]
        self.assertEqual((near["cause"], near["look_ahead_suspect"]), ("warmup", False))
        self.assertEqual((far["cause"], far["look_ahead_suspect"]), ("unexplained", True))
        # #6581: a resume warms the source again, at its own time; the replay is held to the start's history all the same.
        rows = [{"kind": "warmup", "instrument_id": BTC, "period": "1-MINUTE", **got, "sha256": sha} for sha in ("a", "resumed")]
        self.assertEqual(comparison.run_record(rows)["warmup"], comparison.run_record(rows[:1])["warmup"])
        same = {**warm, "archived_warmup": {"BTCUSDT": {"1-MINUTE": {**got, "sha256s": ["b", "a"]}}}}
        self.assertEqual(compared([], bracket("r", close_of(1), close_of(1), "R"), **same)["groups"][0]["cause"],
                         "unexplained")

    def test_contract_terms_unlike_the_replays_explain_a_difference(self):
        group = self.replay_only(terms={"BTCUSDT": {"price_increment": "0.10", "size_increment": "0.001"}},
                                 replay_terms={"BTCUSDT": {"price_increment": "0.01", "size_increment": "0.001"}})
        self.assertEqual((group["cause"], group["evidence"]["terms"]), ("contract_terms", ["price_increment: market 0.01, exchange 0.10"]))

    def test_a_tick_the_replays_export_widened_explains_a_price_difference(self):
        # The market's terms agree (0.10 both days), but the replay traded on the 0.01 grid its history needs.
        with tempfile.TemporaryDirectory() as name:
            reports = Path(name) / "reports"
            reports.mkdir()
            (reports / "account.csv").write_text("ts_event,total\n")
            (Path(name) / "input-coverage.json").write_text(json.dumps({"export_receipts": {"BTCUSDT": {"pieces": [
                {"price_precision": 2, "price_precision_widened": True}]}}}))
            tick = {"price_increment": "0.10", "size_increment": "0.001"}
            run = bracket("p", close_of(1), close_of(1), "P", px="100.1")
            replay = bracket("r", close_of(1), close_of(1), "R", px="100.13")
            bars = [bar(i, "100.0") for i in range(40)]
            group = comparison.compare({"bars": bars, "events": run, "terms": {"BTCUSDT": tick}}, replay,
                                      {"BTCUSDT": archived(40)}, reports, START, START + 40 * MINUTE,
                                      replay_terms={"BTCUSDT": tick})["groups"][0]
        self.assertEqual((group["stage"], group["cause"], group["evidence"]["terms"]),
                         ("decision", "contract_terms", ["price_increment: market 0.01, exchange 0.10"]))

    def test_fee_rates_unlike_the_replays_explain_only_a_fee_difference(self):
        run = bracket("p", close_of(1), close_of(1), "P")
        run[1] = {**run[1], "commission": "0.09 USDT"}
        fees = {"fees": {"BTCUSDT": {"maker": "0.00018", "taker": "0.00045"}}, "replay_fees": {"maker": "0.0002", "taker": "0.0005"}}
        group = compared(run, bracket("r", close_of(1), close_of(1), "R"), **fees)["groups"][0]
        self.assertEqual((group["stage"], group["cause"]), ("fee", "contract_terms"))
        group = compared(bracket("p", close_of(1), close_of(1), "P", px="100.5"), bracket("r", close_of(1), close_of(1), "R"),
                         **fees)["groups"][0]
        self.assertEqual((group["stage"], group["orders"][0]["class"], group["cause"]), ("decision", "price", "unexplained"))

    def test_a_lone_group_in_the_windows_last_minute_is_at_its_end(self):
        group = compared([], bracket("r", close_of(39), close_of(39), "R"))["groups"][0]
        self.assertEqual((group["cause"], group["look_ahead_suspect"]), ("window_end", False))

    def test_the_last_bars_row_a_kill_took_changes_no_verdict(self):
        """#6874: a bar that came and is not in the record can only be of the last closes, whose first
        row did not wait and ends the window: one side's difference there is the window's end with its own row or without."""
        entry = bracket("x", close_of(10), close_of(10), "X")
        stopped = [*entry, fill("x-S", close_of(39), "95.0", "1", "SELL", "X")]
        for case, run, replay, cause in (
                ("an entry on it only the replay made", [], bracket("r", close_of(39), close_of(39), "R"), "window_end"),
                ("a stop on it only the replay filled", entry, stopped, "window_end"),
                ("an earlier trade only the replay made", [], stopped, "unexplained"),
                ("an earlier entry at another price", bracket("p", close_of(10), close_of(10), "P", px="100.5"), entry, "unexplained")):
            for skip in ((), (39,)):
                with self.subTest(case, skip=skip):
                    self.assertEqual(compared(run, replay, skip=skip)["groups"][0]["cause"], cause)

    def test_a_difference_is_at_the_windows_end_only_when_it_arises_there(self):
        """#6708: an early trade of one side counted as the window's end when its last fill was in the last minute."""
        entry = bracket("x", close_of(10), close_of(10), "X")
        stopped = [*entry, fill("x-S", close_of(39), "95.0", "1", "SELL", "X")]
        target = order("x-T", "TAKE_PROFIT", "SELL", close_of(20), price="102.0")
        late_stop = [*entry[:2], {**entry[2], "ts_init": close_of(39), "ts_event": close_of(39)}]
        for case, run, replay, judged in (
                ("a trade only the replay made", [], stopped, ("unexplained", True)),
                ("a trade only the run made", stopped, [], ("unexplained", False)),
                ("a target only the replay sent", stopped, [*stopped[:3], target, stopped[3]], ("unexplained", True)),
                ("an entry only the replay filled, its stop sent at the end", entry[:1], late_stop, ("unexplained", True)),
                ("a stop only the replay filled at the end", entry, stopped, ("window_end", False)),
                ("the same after an entry at another fee rate", [entry[0], {**entry[1], "commission": "0.09 USDT"}, entry[2]], stopped,
                 ("window_end", False))):
            with self.subTest(case):
                group = compared(run, replay)["groups"][0]
                self.assertEqual((group["cause"], group["look_ahead_suspect"]), judged)

    def test_live_entry_gate_explains_a_held_or_withdrawn_fill(self):
        # Sent after a hold: decided on time, filled later than the replay's.
        late = bracket("p", close_of(1), close_of(3), "P")
        replay = bracket("r", close_of(1), close_of(1), "R")
        group = compared(late, replay, gate={"released": ["p-E"]})["groups"][0]
        self.assertEqual((group["orders"][0]["stage"], group["cause"]), ("fill", "entry_gate"))
        self.assertEqual(compared(late, replay)["groups"][0]["cause"], "unexplained")
        withdrawn = bracket("p", close_of(1), close_of(1), "P")[:1] + [
            {"type": "OrderCanceled", "client_order_id": "p-E", "instrument_id": BTC, "ts_event": close_of(2)}]
        group = compared(withdrawn, replay, gate={"withdrawn": ["p-E"]})["groups"][0]
        self.assertEqual((group["orders"][0]["class"], group["cause"]), ("replay_only", "entry_gate"))
        # Denied natively while a missing bar held entries closed (the user, 2026-11-13).
        denied = bracket("p", close_of(1), close_of(1), "P")[:1] + [
            {"type": "OrderDenied", "client_order_id": "p-E", "instrument_id": BTC, "ts_event": close_of(1)}]
        group = compared(denied, replay, gate={"denied": ["p-E"]})["groups"][0]
        self.assertEqual((group["orders"][0]["class"], group["cause"]), ("replay_only", "entry_gate"))
        self.assertEqual(compared(denied, replay)["groups"][0]["cause"], "unexplained")
        # Sent and refused by Binance for its margin, its passed trigger or post-only, so denied alone as well (#6845, #6873).
        denied[-1]["type"] = "OrderRejected"
        group = compared(denied, replay, gate={"denied": ["p-E"]})["groups"][0]
        self.assertEqual((group["orders"][0]["class"], group["cause"]), ("replay_only", "entry_gate"))
        # A denial explains the entry it denied, and a trade after it only as following from the positions that then differ. Where the
        # replay's rested unfilled the two agree, and nothing shows that the denial made the run's next trade (#6873).
        again = [*denied, *bracket("q", close_of(5), close_of(5), "Q")]
        for other, named in ((replay, ["entry_gate", "consequence"]), (replay[:1], [None, "unexplained"])):
            self.assertEqual([group.get("cause") for group in compared(again, other, gate={"denied": ["p-E"]})["groups"]], named)
        # Decided by Paper alone and never sent: the gate's, and no later difference follows from it (#6814).
        later = bracket("q", close_of(5), close_of(5), "Q")
        for name in ("withheld", "missing"):
            groups = compared([*withdrawn, *later], [], gate={name: ["p-E"], "klines": []})["groups"]
            self.assertEqual([group["cause"] for group in groups], ["entry_gate", "unexplained"])
        # The decision itself differs: the gate does not explain it.
        early = bracket("p", close_of(1) - 2 * MINUTE, close_of(1) - 2 * MINUTE, "P")
        self.assertNotEqual(compared(early, replay, gate={"released": ["p-E"]})["groups"][0]["cause"], "entry_gate")
        # Paper names the contract: another's entry it did not send at that moment explains nothing here.
        for contract, cause in ((BTC, "entry_gate"), ("ETHUSDT-PERP.BINANCE", "unexplained")):
            self.assertEqual(self.replay_only(gate={"unsent": [(contract, close_of(5))]})["cause"], cause)

    def test_an_unfilled_order_refused_on_one_side_alone_is_a_divergence_and_explains_nothing(self):
        """#6909: a stop refused in Paper and open in the replay read as the same, and the check before a Live start took it."""
        def ended(name, kind, minute=1):
            return [*bracket(name, close_of(minute), close_of(minute), name),
                    *([{"type": kind, "client_order_id": f"{name}-S", "instrument_id": BTC, "ts_event": close_of(minute)}] if kind else [])]
        for run, replay, refused in (("OrderRejected", None, True), ("OrderDenied", "OrderCanceled", True), (None, "OrderRejected", True),
                                     ("OrderCanceled", None, False), ("OrderExpired", "OrderCanceled", False), ("OrderRejected", "OrderDenied", False)):
            with self.subTest(run=run, replay=replay):
                found = compared(ended("p", run), ended("r", replay))
                self.assertEqual((found["groups"][0]["class"], rerun.divergence(found) is not None), ("same", refused))
        # A later trade the run alone made has no cause still, and a refused stop after an explained difference is still one.
        found = compared([*ended("p", "OrderRejected"), *bracket("q", close_of(5), close_of(5), "q")], ended("r", None))
        self.assertEqual([group.get("cause") for group in found["groups"]], [None, "unexplained"])
        late = [*bracket("o", close_of(1), close_of(4), "o"), *ended("p", "OrderRejected", 6)]
        found = compared(late, [*bracket("s", close_of(1), close_of(1), "s"), *ended("r", None, 6)], gate={"released": ["o-E"]})
        self.assertEqual(found["groups"][0]["cause"], "entry_gate")
        self.assertIn("refused", rerun.divergence(found))
        # An entry its gate denied is none.
        entry = bracket("p", close_of(1), close_of(1), "P")[:1]
        denied = [*entry, {"type": "OrderDenied", "client_order_id": "p-E", "instrument_id": BTC, "ts_event": close_of(1)}]
        for gate, refused in (*(({kind: ["p-E"]}, False) for kind in ("denied", "withdrawn", "withheld")), ({"missing": ["p-E"], "klines": []}, False), ({}, True)):
            found = compared(denied, [{**entry[0], "client_order_id": "r-E"}], gate=gate)
            self.assertEqual(rerun.divergence(found) is not None, refused)

    def test_an_entry_withdrawn_after_it_was_sent_hides_no_refusal_of_the_replays(self):
        """#7055: Binance had taken the entry the gate then withdrew, and the replay's was refused."""
        entry = bracket("p", close_of(1), close_of(1), "P")[:1]
        run = [*entry, {"type": "OrderCanceled", "client_order_id": "p-E", "instrument_id": BTC, "ts_event": close_of(2)}]
        replay = [{**entry[0], "client_order_id": "r-E"}, {"type": "OrderRejected", "client_order_id": "r-E", "instrument_id": BTC, "ts_event": close_of(1)}]
        # Ended unsent, held or given up, no venue was asked: the replay's refusal says nothing about the run.
        for gate, refused in (({"withdrawn": ["p-E"], "sent": ["p-E"]}, True), ({"withdrawn": ["p-E"]}, False), ({"withheld": ["p-E"]}, False), ({}, True)):
            with self.subTest(gate=gate):
                self.assertEqual(rerun.divergence(compared(run, replay, gate=gate)) is not None, refused)

    def test_a_live_stop_exchanged_while_its_entry_fills_in_parts_is_the_replays_one_stop(self):
        t, ms = close_of(1), 10**6

        def stop(name, at, qty, ended=None, kind="OrderCanceled", trigger="95.0", accepted=0):
            return [order(name, "STOP_LOSS", "SELL", t + at * ms, qty, kind="STOP_MARKET", price=None, trigger=trigger),
                    *([] if kind == "OrderDenied" else [{"type": "OrderAccepted", "client_order_id": name, "instrument_id": BTC, "ts_event": t + (at + accepted) * ms}]),
                    *([] if ended is None else [{"type": kind, "client_order_id": name, "instrument_id": BTC, "ts_event": t + ended * ms}])]

        def entry(*parts):
            return [order("E", "ENTRY", "BUY", t, "4"), *(fill("E", t + at * ms, "100.0", qty, "BUY", "P", f"{25 * int(qty)}e-3 USDT") for at, qty in parts)]
        two, four = ((1, "1"), (3, "3")), ((1, "1"), (3, "1"), (5, "1"), (7, "1"))
        replay = [*bracket("r", t, t, "R", qty="4")]
        for name, run, same in (
                ("small, then full", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4")], True),
                ("small, denied, full", [*entry(*two), *stop("a", 2, "1", 20), *stop("x", 4, "4", 4, "OrderDenied"), *stop("b", 21, "4")], True),
                ("several exchanges", [*entry(*four), *stop("a", 2, "1", 20), *stop("b", 21, "3", 40), *stop("c", 41, "4")], True),
                ("a part long after the others", [*entry((1, "1"), (3, "1"), (30_000, "2")), *stop("a", 2, "1", 20), *stop("b", 21, "2", 30_020), *stop("c", 30_021, "4")], True),
                ("too small to the end", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "3")], False),
                ("the full one accepted a minute later", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4", accepted=60_000)], False),
                ("missing", [*entry(*two), *stop("a", 2, "1", 20), *stop("x", 4, "4", 4, "OrderDenied")], False),
                ("never exchanged", [*entry(*two), *stop("a", 2, "1")], False),
                ("the full one cancelled at once", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4", 50)], False),
                ("too late", [*entry(*two), *stop("a", 2, "1", 11_000), *stop("b", 11_001, "4")], False),
                ("more than the position meanwhile", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 15, "4")], False),
                ("none for an hour between two parts", [*entry((1, "2"), (3_600_000, "2")), *stop("a", 2, "2", 11_000), *stop("b", 3_600_001, "4")], False),
                ("too small for long while parts go on", [*entry((1, "1"), (9_000, "1"), (18_000, "2")), *stop("a", 2, "1", 19_000), *stop("b", 19_001, "4")], False),
                ("a part short for 18 s, which a run's clock behind Binance's shows as less", [
                    order("E", "ENTRY", "BUY", t, "4"), *({**fill("E", t + (1 + 9_000 * i) * ms, "100.0", "1", "BUY", "P", "25e-3 USDT"), "ts_init": t + (9_000 * i - 15) * ms} for i in range(4)),
                    *({**event, **({"ts_init": event["ts_event"] - 61 * ms} if event["type"] == "OrderCanceled" else {})}
                      for event in (*stop("a", 2, "1", 18_050), *stop("b", 17_990, "2", 27_050), *stop("c", 26_990, "4")))], False),
                ("after a part the run heard of late", [*entry(two[0]), {**fill("E", t + 3 * ms, "100.0", "3", "BUY", "P", "75e-3 USDT"), "ts_init": t + 300_000 * ms},
                                                        *stop("a", 2, "1", 300_001), *stop("b", 300_002, "4")], False),
                ("the full one refused by Binance later", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4", 11_000, "OrderRejected")], False),
                ("another trigger", [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4", trigger="94.0")], False),
                ("the small one filled", [*entry(*two), *stop("a", 2, "1"), fill("a", t + 10 * ms, "95.0", "1", "SELL", "P"), *stop("b", 21, "3")], False),
                ("an entry in one part", [*entry((1, "4")), *stop("a", 2, "1", 20), *stop("b", 21, "4")], False)):
            with self.subTest(name):
                self.assertEqual(compared(run, replay, venue_fills=True)["groups"][0]["class"] == "same", same)
                self.assertEqual(compared(run, replay)["groups"][0]["class"], "differs")  # Paper's are not read so
                if same:
                    row = next(row for row in compared(run, replay, venue_fills=True)["groups"][0]["orders"] if row["role"] == "stop")
                    self.assertEqual(len(row["run"]["exchanged"]), sum(item["type"] == "OrderInitialized" for item in run) - 2)
        # A stop both sides move later ends nothing of it.
        moved = [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4", 300_000), *stop("c", 300_001, "4", trigger="96.0")]
        theirs = [*replay, {"type": "OrderCanceled", "client_order_id": "r-S", "instrument_id": BTC, "ts_event": t + 300_000 * ms},
                  *stop("s", 300_001, "4", trigger="96.0")]
        self.assertEqual(compared(moved, theirs, venue_fills=True)["groups"][0]["class"], "same")
        # A replay that exchanged its stops as well is compared stop by stop.
        both = [*entry(*two), *stop("a", 2, "1", 20), *stop("b", 21, "4")]
        self.assertEqual(compared(both, both, venue_fills=True)["groups"][0]["class"], "same")

    def test_a_fill_at_another_price_hides_no_decision_of_another_contract_sized_from_the_same_account(self):
        """#6908: the other contract's entry differs in size, by what that price left in the account, before it differs in a decision."""
        def other(events):
            return [{**event, "instrument_id": "ETHUSDT-PERP.BINANCE"} for event in events]
        first = [bracket(name, close_of(1), close_of(1), name, px=px) for name, px in (("p", "100.5"), ("r", "100.0"))]
        first[0][0]["price"] = "100.0"
        more = other(bracket("x", close_of(20), close_of(20), "x"))
        terms = {symbol: {"size_increment": "0.001"} for symbol in ("BTCUSDT", "ETHUSDT")}
        for qty, causes_, by_hand in (("1.01", ["unexplained"] * 3, 0), ("1.05", ["unexplained"] * 3, 1), ("2", ["unexplained", "unexplained", "consequence"], 0)):
            run = [*first[0], *other(bracket("q", close_of(5), close_of(5), "q", qty=qty)), *more]
            replay = [*first[1], *other(bracket("s", close_of(5), close_of(5), "s"))]
            result = compared(run, replay, terms=terms)
            self.assertEqual(([group["cause"] for group in result["groups"]], result["summary"]["by_hand"]), (causes_, by_hand))
        # Without the size increment no size is explained: the difference has its own cause.
        later = bracket("B", close_of(25), close_of(26), "P2", qty="1.001"), bracket("b", close_of(25), close_of(26), "p2")
        for given, cause in ((terms, "consequence"), ({}, "unexplained")):
            groups = compared([*first[0], *later[0]], [*first[1], *later[1]], terms=given)["groups"]
            self.assertEqual([group["cause"] for group in groups], ["unexplained", cause])

    def test_an_exit_set_from_its_entrys_fill_follows_it_and_hides_no_later_decision(self):
        """#6944: an entry filled at another price moves the stop a source sets from it, in price or in proportion."""
        def trade(name, i, fill, stop, hit=True, at=None):
            entry, filled, *_ = bracket(name, close_of(i), close_of(i), name, px="100.0")
            sent = {**entry, "client_order_id": name + "-S", "order_side": "SELL", "order_type": "STOP_MARKET", "price": None,
                    "trigger_price": stop, "reduce_only": True, "tags": ["STOP_LOSS"]}
            done = {**filled, "client_order_id": name + "-S", "order_side": "SELL", "last_px": stop, "ts_event": close_of(at or i + 2)}
            return [entry, {**filled, "last_px": fill}, sent, *([done] if hit else [])]
        alone = trade("z", 20, "100.0", "95.0")
        given = trade("r", 5, "100.0", "95.0")
        for name, mine, stage, causes_, by_hand in (
                ("as far from the fill", trade("p", 5, "100.4", "95.4"), "fill", ["unexplained", "unexplained"], 0),
                ("the same share of it", trade("p", 5, "100.4", "95.38"), "fill", ["unexplained", "unexplained"], 0),
                ("three times as far", trade("p", 5, "100.4", "96.2"), "fill", ["unexplained", "unexplained"], 1),
                ("further than any target", trade("p", 5, "100.4", "98.0"), "decision", ["unexplained", "consequence"], 0),
                ("another stop, the same fill", trade("p", 5, "100.0", "95.4"), "decision", ["unexplained", "consequence"], 0),
                ("hit on one side alone", trade("p", 5, "100.4", "95.4", hit=False), "fill", ["unexplained", "consequence"], 1),
                ("the same stop hit on one side alone", trade("p", 5, "100.4", "95.0", hit=False), "fill", ["unexplained", "consequence"], 0)):
            with self.subTest(name):
                result = compared([*mine, *alone], given, terms={"BTCUSDT": {"size_increment": "0.001", "price_increment": "0.01"}})
                self.assertEqual((result["groups"][0]["stage"], [group["cause"] for group in result["groups"]], result["summary"]["by_hand"]),
                                 (stage, causes_, by_hand))
        # Its stop untouched on both sides: an exit the run alone decided is told.
        closed = [*trade("p", 5, "100.4", "95.4", hit=False), order("p-X", "EXIT", "SELL", close_of(9), price="99.0")]
        result = compared(closed, trade("r", 5, "100.0", "95.0", hit=False), terms={"BTCUSDT": {"price_increment": "0.01"}})
        self.assertEqual((result["groups"][0]["stage"], result["summary"]["by_hand"]), ("decision", 0))
        # One the run closed as it ended, in the window's last minute, is not.
        for minute, trigger, stage, by_hand in ((39, "95.4", "fill", 1), (39, "95.0", "fill", 1), (37, "95.4", "decision", 0), (37, "95.0", "decision", 0)):
            closed = [*trade("p", 5, "100.4", trigger, hit=False), order("p-X", "EXIT", "SELL", close_of(minute), price="99.0")]
            result = compared(closed, trade("r", 5, "100.0", "95.0", hit=False), terms={"BTCUSDT": {"price_increment": "0.01"}})
            self.assertEqual((result["groups"][0]["stage"], result["summary"]["by_hand"]), (stage, by_hand))
        closed = [*trade("p", 5, "100.0", "95.0", hit=False), order("p-X", "EXIT", "SELL", close_of(39), price="99.0")]
        for fee in ("0.10 USDT", "0.11 USDT"):
            paid = [event | ({"commission": fee} if event["type"] == "OrderFilled" else {}) for event in closed]
            self.assertEqual(compared(paid, trade("r", 5, "100.0", "95.0", hit=False))["groups"][0]["cause"], "window_end")
        # Beside a target alone that filled at another price, that fill is where the group first differs.
        paid = [[*trade(name, 5, "100.0", "95.0", hit=False), order(name + "-T", "TAKE_PROFIT", "SELL", close_of(5), price="103.0"),
                 fill(name + "-T", close_of(9), price, "1", "SELL", name)] for name, price in (("p", "103.1"), ("r", "103.0"))]
        group = compared([*paid[0], order("p-X", "EXIT", "SELL", close_of(39), price="99.0")], paid[1])["groups"][0]
        self.assertEqual((group["stage"], group["orders"][group["first"]]["role"]), ("fill", "target"))
        # One that lies in that minute as a whole keeps the window's end as its cause.
        closed = [*trade("p", 39, "100.4", "95.0", hit=False), order("p-X", "EXIT", "SELL", close_of(39), price="99.0")]
        self.assertEqual(compared(closed, trade("r", 39, "100.0", "95.0", hit=False))["groups"][0]["cause"], "window_end")
        # An exit that one side alone had refused is told, beside a stop that moved as well.
        run, replay = trade("p", 5, "100.4", "95.4", hit=False), trade("r", 5, "100.0", "95.0", hit=False)
        targets = [order(name + "-T", "TAKE_PROFIT", "SELL", close_of(5), price="110.0") for name in ("p", "r")]
        for name, mine, theirs in (("S", run, replay), ("T", [*run, targets[0]], [*replay, targets[1]])):
            refused = [*mine, {"type": "OrderRejected", "client_order_id": "p-" + name, "instrument_id": BTC, "ts_event": close_of(5)}]
            self.assertIsNotNone(rerun.divergence(compared(refused, theirs, terms={"BTCUSDT": {"price_increment": "0.01"}})))

    def test_what_follows_a_fill_at_another_price_by_its_part_its_trail_or_its_funding(self):
        """#6944: after it, an entry filled in part takes its exits with it, a trail its offset, unbooked funding a size; nothing else."""
        terms = {"BTCUSDT": {"size_increment": "0.001", "price_increment": "0.01"}}
        first, given = ([{**event, "price": "100.0"} if event["type"] == "OrderInitialized" else event for event in bracket(name, close_of(1), close_of(1), name, px=px)]
                        for name, px in (("a", "100.5"), ("b", "100.0")))

        def trade(name, filled="1", stop="95.0", qty=None, px="100.0", offset=None, size="1"):
            sent = order(name + "-S", "STOP_LOSS", "SELL", close_of(20), qty or filled, kind="TRAILING_STOP_MARKET" if offset else "STOP_MARKET", price=None, trigger=stop)
            return [order(name + "-E", "ENTRY", "BUY", close_of(20), size), fill(name + "-E", close_of(20), px, filled, "BUY", name),
                    sent | ({"activation_price": "95.0", "trailing_offset": offset, "trailing_offset_type": "PRICE"} if offset else {})]
        cost = [{"settlement_ns": close_of(10), "funding": Decimal("-20")}]
        for name, run, replay, unbooked, cause, by_hand in (
                ("filled in part, its stop for that", trade("p", "0.9"), trade("r"), (), "consequence", 1),
                ("filled in part and a step larger", trade("p", "0.6", size="1.001"), trade("r"), (), "consequence", 1),
                ("a twentieth larger, its stop by twice that", trade("p", "1.05", size="1.05"), trade("r", qty="0.95"), (), "unexplained", 0),
                ("filled in part and twice as large", trade("p", "0.6", size="2"), trade("r"), (), "unexplained", 0),
                ("filled in part, its stop for less", trade("p", "0.9", qty="0.5"), trade("r"), (), "unexplained", 0),
                ("filled in part, another stop", trade("p", "0.9", stop="80.0"), trade("r"), (), "unexplained", 0),
                ("filled in part, closed by the run alone", [*trade("p", "0.9"), order("p-X", "EXIT", "SELL", close_of(25), "0.9")], trade("r"), (), "unexplained", 0),
                ("a trail of 2% of its fill", trade("p", px="100.5", offset="2.01"), trade("r", offset="2.00"), (), "consequence", 0),
                ("another trail", trade("p", px="100.5", offset="2.50"), trade("r", offset="2.00"), (), "unexplained", 0),
                ("a size unbooked funding moves", trade("p", "1.5", size="1.5"), trade("r"), cost, "consequence", 0),
                ("the same without it", trade("p", "1.5", size="1.5"), trade("r"), (), "unexplained", 0)):
            with self.subTest(name):
                group = compared([*first, *run], [*given, *replay], terms=terms, unbooked=unbooked)["groups"][1]
                self.assertEqual((group["cause"], int(group.get("by_hand", False))), (cause, by_hand))
        # A first group filled in part whose stop is smaller for it still differs in a decision.
        self.assertEqual(compared(trade("p", "0.9"), trade("r"), terms=terms)["groups"][0]["stage"], "decision")

    def test_what_follows_a_bars_other_price_is_still_asked_of_the_bars(self):
        """#6944: the trades between that only fill at another price do not end a differing bar's reach."""
        def priced(name, i, px):
            return [{**event, "price": "100.0"} if event["type"] == "OrderInitialized" else event for event in bracket(name, close_of(i), close_of(i), name, px=px)]
        later = bracket("z", close_of(30), close_of(30), "z")
        run = [*priced("a", 5, "100.5"), *priced("b", 12, "100.5"), *later]
        given = [*priced("r", 5, "100.0"), *priced("s", 12, "100.0")]
        groups = compared(run, given, closes={2: "150.0"}, on=lambda bars: (run, None))["groups"]
        self.assertEqual([group["cause"] for group in groups], ["bar_mismatch", "consequence", "bar_mismatch"])
        with mock.patch.object(comparison, "late_aggregates", lambda *given: {"BTCUSDT": [(close_of(8), "5m", 10**11)]}):  # a longer kline
            self.assertEqual([group["cause"] for group in compared(run, given)["groups"]], ["unexplained", "consequence", "late_aggregate"])

    def test_funding_papers_account_did_not_book_explains_a_later_entrys_size_in_its_direction(self):
        """#3717: the Sandbox books no settlement, a replay books each, so an equity-sized entry after a cost is larger
        on Paper's side (a 1 bps settlement of a 100 ETH long at 2500: 4 steps of 0.001 at 0.4 x equity)."""
        cost = [{"settlement_ns": close_of(3), "funding": Decimal("-25")}]
        replay = bracket("r", close_of(10), close_of(10), "R", qty="15.976")
        group = compared(bracket("p", close_of(10), close_of(10), "P", qty="16.727"), replay, unbooked=cost, terms=LOT)["groups"][0]
        self.assertEqual((group["orders"][0]["class"], group["cause"], group["evidence"]["unbooked_funding"],
                          group["look_ahead_suspect"]), ("quantity", "unbooked_funding", "-25", False))
        # What follows is its consequence, also a stop and a target of one moment, each over the part its entry filled, which close
        # nothing and so stand alone: each pairs with its like, though the run sent both a little later.
        def part(name, qty, late):
            at = close_of(20)
            entry = [order(name + "-E", "ENTRY", "BUY", at, qty=qty, price="100.0"), fill(name + "-E", at, "100.0", "1", "BUY", name.upper())]
            return [*entry, order(name + "-S", "STOP_LOSS", "SELL", at + late + 2000, qty=qty, kind="STOP_MARKET", price=None, trigger="95.0"),
                    order(name + "-T", "TAKE_PROFIT", "SELL", at + late + 3000, qty=qty, price="110.0")]
        for size, judged in (("16.8", "consequence"), ("30.0", "unexplained")):
            later = compared([*bracket("p", close_of(10), close_of(10), "P", qty="16.727"), *part("q", size, 10**7)], [*replay, *part("s", "16.727", 0)], unbooked=cost, terms=LOT)
            self.assertEqual([(len(group["orders"]), group["cause"]) for group in later["groups"][1:]],
                             [(1, judged), *([(1, "consequence")] * 2)], size)
        # Two stops of one moment pair by price, and where they agree, having closed nothing, the next size still follows.
        def stopped(name, qty, prices, late):
            return [order(f"{name}-{trigger}", "STOP_LOSS", "SELL", close_of(20) + late + i, qty="50", kind="STOP_MARKET", price=None, trigger=trigger)
                    for i, trigger in enumerate(prices)] + bracket(name, close_of(30), close_of(30), name.upper(), qty=qty)
        for qty, judged in (("16.8", "consequence"), ("30.0", "unexplained")):
            later = compared([*bracket("p", close_of(10), close_of(10), "P", qty="16.727"), *stopped("q", qty, ("95.0", "95.1"), 1)],
                             [*replay, *stopped("s", "16.727", ("95.0", "95.1"), 0)], unbooked=cost, terms=LOT)
            self.assertEqual([(group["class"], group.get("cause")) for group in later["groups"][1:]], [("same", None)] * 2 + [("differs", judged)], qty)
        # So is one whose stop came in two parts on the run's side, which no money brings about.
        parts = [*bracket("p", close_of(10), close_of(10), "P", qty="16.727"), order("p-S2", "STOP_LOSS", "SELL", close_of(11), qty="0.027", kind="STOP_MARKET", price=None, trigger="95.0")]
        self.assertEqual(compared(parts, replay, unbooked=cost, terms=LOT)["groups"][0]["cause"], "unbooked_funding")
        # Controls: Live (its account books funding), the other direction, a settlement after the decision, another class.
        for run, unbooked in ((bracket("p", close_of(10), close_of(10), "P", qty="15.980"), ()),
                              (bracket("p", close_of(10), close_of(10), "P", qty="15.970"), cost),
                              (bracket("p", close_of(10), close_of(10), "P", qty="15.980"),
                               [{"settlement_ns": close_of(11), "funding": Decimal("-25")}]),
                              (bracket("p", close_of(10), close_of(10), "P", qty="15.976", px="100.5"), cost),
                              # More than an entry of at most 3 x equity moves with 25 USDT at 100 (0.75 + a step).
                              (bracket("p", close_of(10), close_of(10), "P", qty="16.728"), cost)):
            with self.subTest(unbooked=unbooked, qty=run[0]["quantity"], px=run[0]["price"]):
                self.assertEqual(compared(run, replay, unbooked=unbooked, terms=LOT)["groups"][0]["cause"], "unexplained")
        income = [{"settlement_ns": close_of(3), "funding": Decimal("25")}]
        self.assertEqual(compared(bracket("p", close_of(10), close_of(10), "P", qty="15.970"), replay,
                                  unbooked=income, terms=LOT)["groups"][0]["cause"], "unbooked_funding")
        # Without the contract's size increment the bound is unknown: no attribution.
        self.assertEqual(compared(bracket("p", close_of(10), close_of(10), "P", qty="16.727"), replay,
                                  unbooked=cost)["groups"][0]["cause"], "unexplained")

    def test_what_follows_a_fee_alone_is_judged_but_for_an_entrys_quantity(self):
        """#6944: a fee moves the account a little, so an entry sized from equity; it parts no other decision."""
        paid = [{**event, "commission": "0.09 USDT"} if event.get("commission") else event
                for event in bracket("A", close_of(1), close_of(2), "P1")]
        given = bracket("a", close_of(1), close_of(2), "p1")
        for run, replay, cause, suspect in (
                ([], bracket("b", close_of(25), close_of(26), "p2"), "unexplained", True),
                (bracket("B", close_of(25), close_of(26), "P2", px="100.5"), bracket("b", close_of(25), close_of(26), "p2"),
                 "unexplained", False),
                (bracket("B", close_of(25), close_of(26), "P2", qty="1.001"), bracket("b", close_of(25), close_of(26), "p2"),
                 "consequence", False),
                (bracket("B", close_of(25), close_of(26), "P2", qty="1.1"), bracket("b", close_of(25), close_of(26), "p2"),
                 "unexplained", False)):
            with self.subTest(run=len(run), cause=cause):
                fee, later = compared(paid + run, given + replay, terms={"BTCUSDT": {"size_increment": "0.001"}})["groups"]
                self.assertEqual((fee["stage"], later["cause"], later["look_ahead_suspect"]), ("fee", cause, suspect))
        # What was traded agrees there again: a difference before it, and the bars before it, explain nothing after it.
        early = (bracket("E", close_of(1), close_of(1), "P0", px="100.5"), bracket("e", close_of(1), close_of(1), "p0"))
        paid = [{**event, "commission": "0.09 USDT"} if event.get("commission") else event
                for event in bracket("A", close_of(8), close_of(9), "P1")]
        given = bracket("a", close_of(8), close_of(9), "p1")
        groups = compared(early[0] + paid, early[1] + given + bracket("b", close_of(25), close_of(26), "p2"))["groups"]
        self.assertEqual([(group["stage"], group["cause"]) for group in groups],
                         [("decision", "unexplained"), ("fee", "consequence"), ("decision", "unexplained")])

    def test_an_entrys_quantity_after_another_contracts_explained_difference_is_named_and_still_refused(self):
        """#6587: contracts share one account, so a stop only one side hit moves the next equity-sized entry elsewhere."""
        def eth(name, at, **given):
            return [{**event, "instrument_id": "ETHUSDT-PERP.BINANCE"} for event in bracket(name, at, at, name.upper(), **given)]
        stopped = [*bracket("p", close_of(5), close_of(5), "P"), fill("p-S", close_of(8), "95.0", "1", "SELL", "P")]
        held = bracket("r", close_of(5), close_of(5), "R")
        verdict = "1 order group(s) differ for no known cause"
        named = verdict + ("; 1 of them in the quantity of an entry alone, after an explained difference of another contract "
                           f"(missing_bar, its group of {utc_text(close_of(5))})")
        self.assertRegex(named, notices.HEALTH_TEXT)  # else the notice leaves the reason out
        for run, skip, count, said in (
                (eth("e", close_of(10), qty="107.596"), (4,), 1, named),
                (eth("e", close_of(10), qty="107.596", px="100.5"), (4,), 1, verdict),  # its price differs
                (eth("e", close_of(2), qty="107.596"), (4,), 1, verdict),  # it came before
                (eth("e", close_of(6), qty="107.596"), (4,), 1, verdict),  # before the stop filled, which is the difference
                (eth("e", close_of(10), qty="107.596"), (), 2, verdict.replace("1", "2"))):  # the other has no known cause
            with self.subTest(at=run[0]["ts_event"], price=run[0]["price"], skip=skip):
                replay = eth("f", run[0]["ts_event"], qty="108.968")
                found = compared(stopped + run, held + replay, skip=skip, on=lambda bars, replay=replay: ([*stopped, *replay], None))
                self.assertEqual([group["cause"] for group in found["groups"]].count("unexplained"), count)
                self.assertEqual(rerun.divergence(found), said)
        # The replay, still holding, sends an exit later: the difference showed at the stop's fill all the same.
        later = order("r-X", "TAKE_PROFIT", "SELL", close_of(20), price="103.0")
        found = compared(stopped + eth("e", close_of(10), qty="107.596"),
                         [*held, later, *eth("f", close_of(10), qty="108.968")], skip=(4,),
                         on=lambda bars: ([*stopped, *eth("f", close_of(10), qty="108.968")], None))
        self.assertEqual(rerun.divergence(found), named)
        # A bar missing only after the entry: it explains nothing before it.
        found = compared(stopped + eth("e", close_of(10), qty="107.596"),
                         [*held, later, *eth("f", close_of(10), qty="108.968")], skip=(19,),
                         on=lambda bars: ([*stopped, *eth("f", close_of(10), qty="108.968")], None))
        self.assertEqual(([group["cause"] for group in found["groups"]], rerun.divergence(found)), (["missing_bar", "unexplained"], verdict))

    def test_a_fill_only_the_replay_made_is_a_suspect_and_what_follows_is_its_consequence(self):
        run = bracket("p", close_of(1), close_of(1), "P") + bracket("p2", close_of(20), close_of(20), "P2")
        replay = bracket("r", close_of(1), close_of(1), "R") + bracket("r2", close_of(25), close_of(25), "R2")
        replay += [fill("r-S", close_of(4), "95.0", "1", "SELL", "R")]
        found = compared(run, replay)
        first, later = found["groups"]
        self.assertEqual((first["stage"], first["orders"][first["first"]]["class"], first["look_ahead_suspect"]),
                         ("fill", "replay_only", True))
        self.assertEqual((later["cause"], later["follows"]), ("consequence", utc_text(close_of(1))))

    def test_a_difference_after_an_agreeing_group_names_the_minutes_lost_before_it_and_is_refused(self):
        """#6622: a longer indicator may still hold the loss, but the group between shows no harm of it."""
        agreed = bracket("A", close_of(20), close_of(20), "PA")
        bought = bracket("B", close_of(30), close_of(30), "PB")
        dearer = [{**event, "commission": "0.90 USDT"} if event["type"] == "OrderFilled" else event for event in bought]
        for skip, theirs, named in (((10, 11), None, True), ((), None, False), ((35,), None, False),  # none before the group
                                    ((10, 11), dearer, False)):  # it decided alike: no indicator held anything
            found = compared([*agreed, *bought], [*agreed, *(theirs or bracket("B", close_of(30), close_of(30), "PB", qty="2"))], skip=skip)
            self.assertEqual(found["groups"][-1]["cause"], "unexplained")
            verdict = rerun.divergence(found)
            self.assertTrue(verdict.startswith("1 order group(s) differ for no known cause"))
            self.assertTrue(notices.HEALTH_TEXT.fullmatch(verdict))  # the release host's notice takes it whole
            self.assertEqual(f"(the first at {utc_text(close_of(10))})" in verdict, named)
        at = utc_text(close_of(10))
        with mock.patch.object(rerun, "lost_before", return_value=at), mock.patch.object(
                rerun, "after_another", return_value={"cause": max(causes.CAUSES, key=len), "at": at}):
            self.assertRegex(rerun.divergence({"groups": [{"cause": "unexplained"}] * 999}), notices.HEALTH_TEXT)  # beside #6587's

    def test_minutes_lost_before_an_agreeing_group_are_the_cause_only_when_a_replay_without_them_decides_as_the_run(self):
        """#6622: the run bought twice as much at minute 30 as its replay, with minutes 10 and 11 lost and minute 20 agreed."""
        def buy(i, qty="1", name="B", **given):
            return bracket(name, close_of(i), close_of(i), "P" + name, qty=qty, **given)
        agreed, late = buy(20, name="A"), buy(38, name="C")
        run, replay = [*agreed, *buy(30, "2"), *late], [*agreed, *buy(30), *late]
        other = [{**event, "instrument_id": "ETHUSDT-PERP.BINANCE"} for event in buy(25, name="O")]
        moved = [*agreed, *buy(31), *late]  # a bar later, on time: its fill alone differs, at another price
        moved = [{**event, "last_px": "99.5"} if event.get("ts_event") == close_of(31) and "last_px" in event else event for event in moved]
        before = buy(5, name="H")  # open over the loss; the run closes it at minute 15
        closed, later = ([order("H-X", "TAKE_PROFIT", "SELL", close_of(i), price="103.0"), fill("H-X", close_of(i), "103.0", "1", "SELL", "PH")]
                         for i in (15, 17))
        dearer = [{**event, "last_px": "99.0"} if event.get("ts_event") == close_of(31) and "last_px" in event else event for event in moved]
        lost, refused_ = (10, 11), "unexplained"
        for name, mine, first, again, skip, cause in (
                ("it decides as the run", run, replay, run, lost, "missing_bar"),
                ("the replay's own trade goes", [*agreed, *late], replay, [*agreed, *late], lost, "missing_bar"),
                ("its fill alone lies elsewhere", run, replay, [
                    {**event, "last_px": "99.5"} if "last_px" in event else event for event in run], lost, "missing_bar"),
                ("it differs after the sides agreed again", run, replay, [*run, *buy(39, name="D")], lost, "missing_bar"),
                ("another contract differs", run, replay, [*run, *other], lost, "missing_bar"),
                ("the run decided a bar later", moved, replay, moved, lost, "missing_bar"),
                ("it decides a bar later and fills elsewhere", moved, replay, dearer, lost, refused_),
                ("a stop sent within its bar", run, replay, [{**event, "ts_init": event["ts_init"] + 40 * 10**9}
                 if event["client_order_id"] == "B-S" else event for event in run], lost, "missing_bar"),
                ("it does not decide a bar later", moved, replay, replay, lost, refused_),
                ("it closes a position of before the loss as the run", [*before, *closed, *run], [*before, *closed, *replay],
                 [*before, *closed, *run], lost, "missing_bar"),
                ("it closes that position later", [*before, *closed, *run], [*before, *closed, *replay],
                 [*before, *later, *run], lost, refused_),
                ("it decides a bar apart", run, replay, moved, lost, refused_),
                ("it decides as the whole replay", run, replay, replay, lost, refused_),
                ("it decides a third way", run, replay, [*agreed, *buy(30, "3"), *late], lost, refused_),
                ("it parts from the run before", run, replay, [*buy(30, "2"), *late], lost, refused_),
                ("it makes a trade of its own", run, replay, [*run, *buy(33, name="D")], lost, refused_),
                ("it gave no orders", run, replay, None, lost, refused_),
                ("no minute was lost", run, replay, run, (), refused_),
                ("the minutes were lost after it", run, replay, run, (35,), refused_)):
            asked = []

            def on(given, again=again, asked=asked):
                asked.append(given)
                return again, None
            with self.subTest(name):
                found = compared(mine, first, skip=skip, on=on)
                group = next(group for group in found["groups"] if group["class"] != "same")
                self.assertEqual((group["cause"], group["look_ahead_suspect"]),
                                 (cause, cause == refused_ and group["class"] == "replay_only"))
                self.assertEqual(rerun.divergence(found) is None, cause == "missing_bar")
                self.assertEqual(asked, [{"BTCUSDT": {close_of(i): None for i in lost}}] if skip == lost else [])
        self.assertIsNone(rerun.divergence(compared(replay, replay, skip=lost, on=self.fail)))  # an agreeing run asks for none

    def test_a_bar_explains_a_later_trade_only_when_it_can_have_produced_it(self):
        """#6813: one bar a tick off, late or missing six hours before excused a trade the run alone made."""
        agreed, alone = bracket("a", close_of(5), close_of(5), "A"), bracket("b", close_of(425), close_of(425), "B")
        run = [*agreed, *alone]
        for given in ({"closes": {65: "100.1"}}, {"skip": (65,)}, {"late": (65,)}, {"skip": (65,), "closes": {70: "99.9"}, "late": (80,)}):
            for name, made in (("the replay on its bars makes no such trade", agreed), ("that replay gave none", None)):
                with self.subTest(name, **given):
                    found = compared(run, agreed, 540, **given, on=lambda bars, made=made: (made, None))
                    self.assertEqual(found["groups"][1]["cause"], "unexplained")
                    self.assertIsNotNone(rerun.divergence(found))
        for given, cause, bars in (({"closes": {65: "100.1"}}, "bar_mismatch", {close_of(65): {"close": "100.1"}}),
                                   ({"skip": (65,)}, "missing_bar", {close_of(65): None})):
            with self.subTest(cause):  # it does: the bar was enough to flip the decision
                asked: list = []
                found = compared(run, agreed, 540, **given, on=lambda bars, asked=asked: asked.append(bars) or (run, None))
                self.assertEqual((found["groups"][1]["cause"], asked), (cause, [{"BTCUSDT": bars}]))
                self.assertIsNone(rerun.divergence(found))

    def test_what_a_late_bar_did_not_bring_about_is_no_consequence_of_it(self):
        """#6875: the run bought five seconds late for a late bar at another price; every later difference passed as its consequence."""
        def trade(name: str, minute: int, seconds: int = 0, px: str = "100.0") -> list[dict]:
            at = close_of(minute) + seconds * 10**9
            return bracket(name, at, at, name, px=px)
        mine, theirs = trade("A", 5, 5, "100.5"), trade("R", 5)
        lone, next_ = trade("L", 20), trade("N", 25)
        stands = ["late_bar", "consequence", "consequence"]
        for name, run, again, causes_ in (
                ("the run alone makes it", [*mine, *lone, *next_], mine, ["late_bar", "unexplained", "consequence"]),
                ("only the second comes of the bar", [*mine, *lone, *next_], [*mine, *lone], ["late_bar", "consequence", "unexplained"]),
                ("both come of it", [*mine, *lone, *next_], [*mine, *lone, *next_], stands),
                ("the bar's own difference stays", [*mine, *lone, *next_], theirs, stands),
                ("the bar's own difference is another", [*mine, *lone, *next_], trade("B", 5, 5, "100.7"), stands),
                ("that replay gave none", [*mine, *lone, *next_], None, stands)):
            asked: list = []

            def on(bars, *late, again=again, asked=asked):
                asked.append((bars, late))
                return again, None
            for paper in (True, False):  # Binance fills a Live run's orders on time: no such replay stands for it
                with self.subTest(name, paper=paper):
                    found = compared(run, theirs, late=(5,), matched_on_arrival=paper, on=on)
                    self.assertEqual([group["cause"] for group in found["groups"]], causes_ if paper else stands)
                    self.assertEqual(rerun.divergence(found) is None, not paper or causes_ == stands)
            self.assertEqual(asked, [({"BTCUSDT": {close_of(5): {"came": close_of(5) + 5 * 10**9}}}, ("late",))])

    def test_the_replay_with_late_bars_says_nothing_where_the_sources_state_is_not_the_runs(self):
        """It still differs on the late bar's own trade or before it, however the times lie, or another contract moved the account."""
        def trade(name: str, minute: int, after_ns: int = 0, px: str = "100.0", **given) -> list[dict]:
            at = close_of(minute) + after_ns
            return bracket(name, at, at, name, px=px, **given)
        second = 10**9
        before, mine, lone, next_ = trade("P", 3), trade("A", 5, 5 * second + 10**7, "100.5"), trade("L", 20), trade("N", 25)
        for name, run, replay, again in (
                ("its own trade, sooner than the run's and at another price", [*mine, *lone, *next_], [],
                 [*trade("B", 5, 5 * second, "100.7"), *lone]),
                ("a trade that had agreed", [*before, *mine, *next_], [*before, *trade("R", 5)], [*trade("Q", 3, 0, "99.0"), *mine])):
            with self.subTest(name):
                found = compared(run, replay, late=(5,), matched_on_arrival=True, on=lambda bars, *late, again=again: (again, None))
                self.assertIsNone(rerun.divergence(found))

        def other(events: list[dict]) -> list[dict]:
            return [{**event, "instrument_id": "ETHUSDT-PERP.BINANCE"} for event in events]
        feed = [bar(i) | {"ts_init": close_of(i) + (5 * second if i == 5 else 10**7)} for i in range(40)]
        run = {"bars": feed + other(feed), "kline_events": (heard := [sent(i) for i in range(40)]) + other(heard),
               "events": [*mine, *other(trade("E", 5, 5 * second, "100.5")), *trade("S", 20)], "matched_on_arrival": True}
        for px, plain, passes in (("100.9", trade("F", 5), True), ("100.9", trade("E", 5, 5 * second, "100.5"), True),
                                  ("100.5", trade("F", 5), False)):  # ETH's difference stays in that replay, or is its alone, or goes
            with self.subTest("another contract's", px=px, plain=plain[0]["client_order_id"]):
                again = [*mine, *other(trade("E", 5, 5 * second, px)), *trade("S", 20, qty="1.01")]
                found = comparison.compare(run, [*trade("R", 5), *other(plain), *trade("S", 20, qty="1.02")],
                                           {"BTCUSDT": archived(40), "ETHUSDT": archived(40)}, None, START, START + 40 * MINUTE,
                                           on=lambda bars, *late, again=again: (again, None))
                self.assertEqual(rerun.divergence(found) is None, passes)

    def test_an_undone_agreement_elsewhere_silences_no_later_chain(self):
        """One before the group that agreed last, or after the trade left over, shows nothing of the source's state at it."""
        def trade(name: str, minute: int, after_ns: int = 0, px: str = "100.0") -> list[dict]:
            return bracket(name, close_of(minute) + after_ns, close_of(minute) + after_ns, name, px=px)
        old, last, end = trade("P", 2), trade("K", 6), trade("G", 35)
        mine, lone = trade("A", 10, 5 * 10**9, "100.5"), trade("L", 20)
        for name, again in (("before", [*trade("Q", 2, px="99.0"), *last, *mine, *end]), ("after", [*old, *last, *mine, *trade("H", 35, px="99.0")])):
            with self.subTest(name):
                found = compared([*old, *last, *mine, *lone, *end], [*old, *last, *trade("R", 10), *end], late=(10,),
                                 matched_on_arrival=True, on=lambda bars, *late, again=again: (again, None))
                self.assertEqual([group.get("cause") for group in found["groups"]], [None, None, "late_bar", "unexplained", None])

    def test_that_replay_has_every_bar_when_the_run_did(self):
        """Also one that came without Binance's event time, or that Binance itself sent late."""
        asked = []
        compared([*bracket("A", close_of(5) + 5 * 10**9, close_of(5) + 5 * 10**9, "A", px="100.5"), *bracket("L", close_of(20), close_of(20), "L")],
                 bracket("R", close_of(5), close_of(5), "R"), late=(5, 15), unknown=(15,), matched_on_arrival=True,
                 on=lambda bars, *late: asked.append(bars) or (None, None))
        self.assertEqual(asked, [{"BTCUSDT": {close_of(i): {"came": close_of(i) + 5 * 10**9} for i in (5, 15)}}])

    def test_a_trade_of_that_replay_alone_makes_no_suspect_of_the_runs_own(self):
        at = close_of(5) + 5 * 10**9
        mine, lone, extra = bracket("A", at, at, "A", px="100.5"), *(bracket(n, close_of(i), close_of(i), n) for n, i in (("L", 20), ("Z", 35)))
        found = compared([*mine, *lone], bracket("R", close_of(5), close_of(5), "R"), late=(5,), matched_on_arrival=True,
                         on=lambda bars, *late: ([*mine, *lone, *extra], None))
        self.assertEqual((found["groups"][1]["cause"], found["groups"][1]["look_ahead_suspect"], rerun.divergence(found)),
                         ("unexplained", False, "1 order group(s) differ for no known cause"))

    def test_a_trade_the_replay_alone_makes_after_a_late_bar_is_a_look_ahead_suspect(self):
        """At another time than in the first replay: the sides' paths had parted there."""
        at = close_of(5) + 5 * 10**9
        mine = bracket("A", at, at, "A", px="100.5")
        later = {minute: bracket("M", close_of(minute), close_of(minute), "M") for minute in (18, 20)}
        found = compared(mine, [*bracket("R", close_of(5), close_of(5), "R"), *later[20]], late=(5,), matched_on_arrival=True,
                         on=lambda bars, *late: ([*mine, *later[18]], None))
        group = found["groups"][1]
        self.assertEqual((group["cause"], group["look_ahead_suspect"], "follows" in group), ("unexplained", True, False))

    def test_the_replay_with_late_bars_says_nothing_beyond_what_followed_the_bar(self):
        at = close_of(5) + 5 * 10**9
        mine, theirs = bracket("A", at, at, "A", px="100.5"), bracket("R", close_of(5), close_of(5), "R")
        lone, agreed = (bracket(name, close_of(i), close_of(i), name) for name, i in (("L", 20), ("G", 30)))
        self.assertEqual(compared([*mine, *agreed], [*theirs, *agreed], late=(5,), matched_on_arrival=True,
                                  on=self.fail)["groups"][0]["cause"], "late_bar")  # nothing followed it: not asked
        for name, again in (("it differs once they agree again", [*mine, *lone, *agreed, *bracket("Z", close_of(35), close_of(35), "Z")]),
                            ("it undoes an agreement", [*mine, *lone])):
            with self.subTest(name):
                found = compared([*mine, *lone, *agreed], [*theirs, *agreed], late=(5,), matched_on_arrival=True,
                                 on=lambda bars, *late, again=again: (again, None))
                self.assertEqual([group.get("cause") for group in found["groups"]], ["late_bar", "consequence", None])

    def test_a_different_bar_before_the_last_agreeing_group_still_explains_nothing(self):
        """The owner allowed bars before it for lost minutes alone (#6622)."""
        agreed, alone = bracket("a", close_of(5), close_of(5), "A"), bracket("b", close_of(30), close_of(30), "B")
        found = compared([*agreed, *alone], agreed, closes={2: "100.1"}, on=self.fail)
        self.assertEqual(found["groups"][1]["cause"], "unexplained")

    def test_a_late_bar_explains_what_happened_while_it_was_missing(self):
        """The run's bar of minute 5 came five seconds late."""
        def at(seconds, **given):
            when = close_of(5) + seconds * 10**9
            return bracket("b", when, when, "B", **given)
        for name, run, cause in (("decided once it came, filled elsewhere", at(5, px="100.5"), "late_bar"), ("never decided", [], "late_bar"),
                                 ("decided alone a minute after", bracket("b", close_of(7), close_of(7), "B"), "unexplained")):
            with self.subTest(name):
                replay = at(0) if name != "decided alone a minute after" else []
                self.assertEqual(compared(run, replay, late=(5,))["groups"][0]["cause"], cause)

    def test_a_clock_ahead_does_not_widen_the_time_a_late_bar_was_on_its_way(self):
        """An hour ahead (#5460): the bar came five seconds late; the replay alone decided half an hour after."""
        group = {"instrument": BTC, "orders": [{"stage": "decision", "run": None, "replay": {"init_ns": close_of(35), "fill": None}}]}
        came = close_of(5) + 5 * 10**9
        self.assertFalse(causes._waited(group, {close_of(5): (came + 60 * MINUTE, came)}))
        group["orders"][0] |= {"run": group["orders"][0]["replay"], "replay": None}
        self.assertTrue(causes._waited(group, {close_of(5): (came + 60 * MINUTE, came)}))

    def test_the_minutes_a_resumed_run_was_down_in_explain_only_what_happened_then(self):
        """Its warm-up at the resume reads them from Binance: no replay without them can stand for it."""
        paused = [(close_of(4) + 10**9, close_of(7) + 10**9)]
        for at, cause in ((6, "missing_bar"), (30, "unexplained")):
            with self.subTest(at=at):
                found = compared([], bracket("b", close_of(at), close_of(at), "B"), skip=(5, 6, 7), paused=paused, on=self.fail)
                self.assertEqual(found["groups"][0]["cause"], cause)
        asked: list = []
        compared([], bracket("b", close_of(30), close_of(30), "B"), skip=(5, 6, 7, 20), paused=paused,
                 on=lambda bars: asked.append(bars) or ([], None))
        self.assertEqual(asked, [{"BTCUSDT": {close_of(20): None}}])

    def test_what_follows_from_a_difference_counts_against_its_cause(self):
        """The replay on the run's bars agrees with the first group and still differs in the next, which followed it."""
        run, replay = (bracket(name, close_of(20), close_of(20), name) for name in ("P", "R"))
        later = bracket("L", close_of(30), close_of(30), "L")
        found = compared([*run, *later], [], skip=(5,), on=lambda bars: (replay, None))
        self.assertEqual([group["cause"] for group in found["groups"]], ["unexplained", "consequence"])

    def test_a_late_bar_or_a_pause_explains_no_group_that_had_parted_before(self):
        """The run alone bought at minute 5 and sold at 30, when a bar was late or the run was down."""
        run = [*bracket("b", close_of(5), close_of(5), "B"), order("b-T", "TAKE_PROFIT", "SELL", close_of(5), price="101.0"),
               fill("b-T", close_of(30), "101.0", "1", "SELL", "B")]
        larger = [*bracket("r", close_of(5), close_of(5), "R", qty="2"), fill("r-S", close_of(30), "95.0", "2", "SELL", "R")]
        for replay in ([], larger):
            for given in ({"late": (30,)}, {"skip": (29, 30), "paused": [(close_of(28) + 10**9, close_of(30) + 10**9)], "on": self.fail}):
                with self.subTest(replay=len(replay), **given):
                    self.assertEqual(compared(run, replay, **given)["groups"][0]["cause"], "unexplained")

    def test_an_order_a_late_bar_delayed_can_miss_the_next_bars_fill(self):
        sent_, at = close_of(5) + 5 * 10**9, close_of(5)
        run = [order("b", "ENTRY", "BUY", sent_)]
        for minute, cause in ((6, "late_bar"), (30, "unexplained")):  # by then both rest alike
            with self.subTest(minute=minute):
                replay = [order("r", "ENTRY", "BUY", at), fill("r", close_of(minute), "100.0", "1", "BUY", "R")]
                self.assertEqual(compared(run, replay, late=(5,))["groups"][0]["cause"], cause)

    def test_a_later_difference_of_its_own_cause_does_not_spoil_the_judgement(self):
        """A lost minute doubles the trade at 20, as the second replay's; the next one has a late bar of its own."""
        def trade(name: str, qty: str) -> list[dict]:
            return bracket(name, close_of(20), close_of(20), name, qty=qty)
        late = bracket("L", close_of(30) + 5 * 10**9, close_of(30) + 5 * 10**9, "L", px="100.5")
        other = bracket("M", close_of(30), close_of(30), "M")
        for given, cause in (({"late": (30,)}, "missing_bar"), ({}, "unexplained")):  # without its cause, it counts
            with self.subTest(cause):
                found = compared([*trade("A", "2"), *late], [*trade("R", "1"), *other], skip=(10,), **given,
                                 on=lambda bars: ([*trade("R", "2"), *other], None))
                self.assertEqual([group["cause"] for group in found["groups"]], [cause, "consequence"])

    def test_a_late_bar_may_explain_the_fill_the_second_replay_still_differs_in(self):
        """The lost minute doubled the trade; its exit, sent late for a late bar, missed the next bar's fill."""
        def trade(name: str, qty: str, sent: int) -> list[dict]:
            return [*bracket(name, close_of(20), close_of(20), name, qty=qty), order(f"{name}-T", "TAKE_PROFIT", "SELL", sent, qty, price="101.0")]
        def filled(name: str, qty: str) -> list[dict]:
            return [*trade(name, qty, close_of(30)), fill(f"{name}-T", close_of(31), "101.0", qty, "SELL", name)]
        for late, cause in (((30,), "missing_bar"), ((), "unexplained")):
            with self.subTest(cause):
                found = compared(trade("A", "2", close_of(30) + 5 * 10**9), filled("R", "1"), skip=(10,), late=late,
                                 on=lambda bars: (filled("R", "2"), None))
                self.assertEqual(found["groups"][0]["cause"], cause)

    def test_the_second_replays_own_differences_are_not_excused_by_what_lies_near_them(self):
        agreed, own = bracket("a", close_of(15), close_of(15), "A"), bracket("b", close_of(30), close_of(30), "B")
        found = compared([*agreed, *own], agreed, skip=(3,), late=(15,), on=lambda bars: ([], None))
        self.assertEqual(found["groups"][1]["cause"], "unexplained", "the bars undid a trade that had agreed")
        other = bracket("c", close_of(25), close_of(25), "C")
        found = compared(own, [], skip=(3,), late=(25,), on=lambda bars: (other, None))
        self.assertEqual(found["groups"][0]["cause"], "unexplained", "the second replay does not trade as the run")
        found = compared([], own, skip=(3,), late=(15,), on=lambda bars: ([*agreed, *own], None))
        self.assertEqual(found["groups"][0]["cause"], "unexplained", "both replays make a trade the run did not")

    def test_a_stream_that_never_returns_after_a_resume_explains_nothing_later(self):
        found = compared(bracket("b", close_of(30), close_of(30), "B"), [], skip=tuple(range(5, 40)),
                         paused=[(close_of(4) + 10**9, close_of(7) + 10**9)], on=lambda bars: ([], None))
        self.assertEqual(found["groups"][0]["cause"], "unexplained")

    def test_the_second_replay_is_judged_on_the_group_itself_and_on_every_order(self):
        def held(name: str, until: int | None, px: str = "100.0") -> list[dict]:
            made = [*bracket(name, close_of(5), close_of(5), name, px=px), order(f"{name}-T", "TAKE_PROFIT", "SELL", close_of(5), price="101.0")]
            return made if until is None else [*made, fill(f"{name}-T", close_of(until), "101.0", "1", "SELL", name)]
        for name, run, replay, again in (
                ("it never sells, and ends before the lost minute", held("P", 10), held("R", 30), held("R", None)),
                ("its entry fills elsewhere and its exit never", held("P", 30), held("R", 32), [
                    {**event, "last_px": "100.1"} if event.get("last_px") else event for event in held("R", None)])):
            with self.subTest(name):
                found = compared(run, replay, skip=(20,), on=lambda bars, again=again: (again, None))
                self.assertEqual(found["groups"][0]["cause"], "unexplained")

    def test_a_different_bar_beside_a_lost_minute_before_the_last_agreeing_group_explains_nothing(self):
        """One replay carries both, so it cannot show that the lost minute did it, which is all the owner allowed."""
        agreed, own = bracket("a", close_of(20), close_of(20), "A"), bracket("b", close_of(30), close_of(30), "B")
        found = compared([*agreed, *own], agreed, skip=(3,), closes={10: "100.1"}, on=self.fail)
        self.assertEqual(found["groups"][1]["cause"], "unexplained")

    def test_a_difference_of_another_cause_does_not_spoil_the_judgement_of_a_missing_bar(self):
        """A late bar parts the sides at minute 3 and they agree again; a bar missing at minute 1 made the run trade at 20."""
        first, again, own = (bracket(name, close_of(i), close_of(i), "P" + name) for name, i in (("f", 3), ("g", 10), ("o", 20)))
        found = compared([*again, *own], [*first, *again], late=(3,), skip=(1,), on=lambda bars: ([*first, *again, *own], None))
        self.assertEqual([group.get("cause") for group in found["groups"]], ["late_bar", None, "missing_bar"])

    def test_a_group_that_differs_in_a_fee_alone_bounds_a_missing_bar_as_an_equal_one_does(self):
        """#6944: with the account's own fee rates, a later trade of the replay alone took the missing bar's cause away."""
        own, again, late = (bracket(name, close_of(i), close_of(i), "P" + name) for name, i in (("o", 3), ("g", 10), ("z", 20)))
        for commission in (None, "0.09 USDT"):
            paid = [{**event, "commission": commission} if commission and event.get("commission") else event for event in again]
            found = compared([*own, *paid], [*again, *late], skip=(1,), on=lambda bars: ([*own, *again, *late], None))
            with self.subTest(commission=commission):
                self.assertEqual([group.get("cause") for group in found["groups"]],
                                 ["missing_bar", "consequence" if commission else None, "unexplained"])

    def test_differences_follow_the_first_until_a_group_agrees_again(self):
        run = bracket("a", close_of(1), close_of(1), "A") + bracket("b", close_of(10), close_of(10), "B")
        run += bracket("c", close_of(20), close_of(20), "C")
        replay = bracket("a", close_of(1), close_of(1), "A", px="100.5") + bracket("b", close_of(10), close_of(10), "B")
        replay += bracket("c", close_of(20), close_of(20), "C", px="100.5")
        found = compared(run, replay)
        self.assertEqual([(g["class"], g.get("cause")) for g in found["groups"]],
                         [("differs", "unexplained"), ("same", None), ("differs", "unexplained")])

    def test_funding_unlike_the_replays_is_the_groups_last_stage(self):
        settlements = [{"instrument_id": BTC, "settlement_ns": close_of(5), "rate": Decimal("0.0001"),
                        "mark": Decimal("100"), "positions": {"P": Decimal(1)}}]
        with mock.patch.object(comparison, "replay_funding", return_value={"R": Decimal("-0.02")}):
            group = compared(bracket("p", close_of(1), close_of(1), "P"), bracket("r", close_of(1), close_of(1), "R"),
                             settlements=settlements)["groups"][0]
        self.assertEqual((group["stage"], group["funding"]), ("funding", {"run": "-0.01", "replay": "-0.02"}))


class ReplayFunding(unittest.TestCase):
    """The replay's side of the funding stage: what its positions.csv rows list as FUNDING adjustments."""

    def funding(self, rows: dict[str, list[dict] | str]) -> dict[str, Decimal]:
        with tempfile.TemporaryDirectory() as tmp:
            lines = ["position_id,adjustments"] + [
                f'{position},"{adjustments if isinstance(adjustments, str) else repr(adjustments)}"'
                for position, adjustments in rows.items()]
            (Path(tmp) / "positions.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
            return equity.replay_funding(Path(tmp))

    def test_a_positions_funding_adjustments_sum_with_their_signs_and_nothing_else_counts(self):
        # Paid while long, received after the flip to short; the commission is not funding.
        flipped = [{"adjustment_type": "FUNDING", "pnl_change": "-0.0125 USDT"},
                   {"adjustment_type": "COMMISSION", "pnl_change": "-0.50 USDT"},
                   {"adjustment_type": "FUNDING", "pnl_change": "0.0300 USDT"}]
        self.assertEqual(self.funding({"P1": flipped, "P2": [{"adjustment_type": "FUNDING", "pnl_change": "0.01"}]}),
                         {"P1": Decimal("0.0175"), "P2": Decimal("0.01")})

    def test_a_funding_adjustment_without_an_amount_counts_as_zero(self):
        missing = [{"adjustment_type": "FUNDING", "pnl_change": None},
                   {"adjustment_type": "FUNDING", "pnl_change": "-0.02 USDT"}]
        self.assertEqual(self.funding({"P1": missing, "P2": [{"adjustment_type": "FUNDING"}]}),
                         {"P1": Decimal("-0.02"), "P2": Decimal(0)})

    def test_no_position_or_no_funding_has_no_entry(self):
        self.assertEqual(self.funding({"P1": [], "P2": "", "P3": [{"adjustment_type": "COMMISSION",
                                                                   "pnl_change": "-0.5 USDT"}]}), {})
        self.assertEqual(equity.replay_funding(None), {})
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(equity.replay_funding(Path(tmp)), {})


class EquityOrdersDiffer(unittest.TestCase):
    """An equity difference follows a differing group only by a fill either side counted in the minute by then."""

    def cause(self, run_fill: int | None, replay_fill: int | None) -> str:
        sides = {side: {"order": f"{side}-E", "fill": None if at is None else {"ts_ns": at}}
                 for side, at in (("run", run_fill), ("replay", replay_fill))}
        compared = [{"class": "differs", "instrument": BTC, "side": "BUY", "orders": [{"side": "BUY", **sides}]}]
        return equity.equity_differences([(START, Decimal(101))], {START: Decimal(100)}, compared, {})[0]["cause"]

    def test_a_fill_by_either_sides_cut_and_none_after_it(self):
        run_cut, replay_cut = START + MINUTE, START + MINUTE - 10**6  # the minute's end; its bar's close
        self.assertEqual(self.cause(run_cut, None), "orders_differ")
        self.assertEqual(self.cause(None, replay_cut), "orders_differ")
        self.assertEqual(self.cause(run_cut + 1, replay_cut + 1), "unexplained")
        self.assertEqual(self.cause(None, replay_cut + 1), "unexplained")
        self.assertEqual(self.cause(None, None), "unexplained")

    def test_a_minute_with_no_known_cause_is_listed_before_any_number_of_explained_ones(self):
        """Paper run 4 listed 50 rounded marks and none of its 22 unexplained minutes; the page names the first of these."""
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "account.csv").write_text(f"ts_event,total\n{utc_text(START)},100\n")
            found = comparison.compare({"equity": [(START + i * MINUTE, Decimal(101)) for i in range(60)],
                                        "paused": [(START, START + 57 * MINUTE)]}, [], {"BTCUSDT": archived(60)},
                                       Path(directory), START, START + 60 * MINUTE)
        listed = [(item["minute_ns"] - START) // MINUTE for item in found["equity"]["differences"]]
        self.assertEqual((found["summary"]["equity_unexplained_minutes"], listed), (2, [58, 59, *range(48)]))


class Warmup(unittest.TestCase):
    def test_the_markets_klines_are_the_warm_up_the_run_received(self):
        hour = 60 * MINUTE
        at = START // hour * hour + hour  # a T on the hour
        opened = [(at - 2 * hour) // 10**6, (at - hour) // 10**6]
        klines = [[ms, ms + hour // 10**6 - 1, "100.1", high, "99.9", "100.2", "30"]
                  for ms, high in zip(opened, ("100.59", "101.19"), strict=True)]
        rows = [(at - hour - 10**6, "100.10", "100.59", "99.90", "100.20", "30.000"),
                (at - 10**6, "100.10", "101.19", "99.90", "100.20", "30.000")]
        received = {"1-HOUR": rerun.digest(rows)}
        with mock.patch("market.read.stored_bars", return_value={"bars": {"rows": klines}}) as read:
            found = rerun.archive_warmup({}, "2026-11-11", "BTCUSDT", at + 7, received,
                                             {"price_increment": "0.10", "size_increment": "0.001"})
        self.assertEqual(read.call_args.args[4], "1h")  # Binance's own hourly klines, as Paper and Live received them
        compared_ = comparison.warmup({BTC: received}, {"BTCUSDT": found})["BTCUSDT"]
        self.assertTrue(compared_["same"])
        self.assertEqual(compared_["reach_ns"], 2 * hour)
        received = {"1-HOUR": rerun.digest([rows[0], (*rows[1][:5], "30.001")])}
        self.assertFalse(comparison.warmup({BTC: received}, {"BTCUSDT": found})["BTCUSDT"]["same"])

    def test_a_recorded_warm_up_is_digested_as_the_archives_bars_are(self):
        """Paper and Live record a history as engine.realtime.warmup_digest; the archive's side is digest."""
        from nautilus_trader.model import Bar, BarType, Price, Quantity
        from engine.realtime import warmup_digest
        recorded = warmup_digest([Bar(BarType.from_str(f"{BTC}-1-MINUTE-LAST-EXTERNAL"), Price.from_str("1.0"),
                                      Price.from_str("2.0"), Price.from_str("0.5"), Price.from_str("1.5"),
                                      Quantity.from_str("3.000"), close_of(i), close_of(i)) for i in (0, 1)])
        self.assertEqual(recorded, rerun.digest((close_of(i), "1.0", "2.0", "0.5", "1.5", "3.000") for i in (0, 1)))

    def test_a_funding_history_is_digested_alike_in_a_run_and_the_archive_and_reaches_back(self):
        from engine.realtime import warmup_digest
        from engine.warmup import FUNDING, funding_update
        hour = 3_600_000
        at = START // (hour * 10**6) * hour * 10**6
        stored = [((at // 10**6) - k * 8 * hour + (13 if k == 2 else 0), Decimal(rate))
                  for k, rate in ((3, "0.0000100000"), (2, "-0.0000250000"), (1, "0E-10"), (0, "0.0001000000"))]
        journaled = warmup_digest([funding_update(BTC, ms * 10**6, rate) for ms, rate in stored])
        with mock.patch("market.files.open_market"), mock.patch("market.coverage.read_funding",
                                                                return_value=stored) as read:
            archived = rerun.archive_funding({}, "2026-11-11", "BTCUSDT", at, 3)
            whole = rerun.archive_funding({}, "2026-11-11", "BTCUSDT", at, 4)
        self.assertLessEqual(read.call_args_list[0].args[3], stored[1][0])
        self.assertEqual((archived["bars"], archived["first_ts_event"]), (3, stored[1][0] * 10**6))
        self.assertTrue(comparison.warmup({BTC: {FUNDING: journaled}}, {"BTCUSDT": {FUNDING: whole}})["BTCUSDT"]["same"])
        self.assertFalse(comparison.warmup({BTC: {FUNDING: journaled}}, {"BTCUSDT": {FUNDING: archived}})["BTCUSDT"]["same"])
        self.assertEqual(rerun.history_start(at, {BTC: {FUNDING: journaled}}),
                         stored[0][0] * 10**6 // MINUTE * MINUTE)
        # Without a one-minute or funding history the replay starts at T: a longer period's klines are Binance's own.
        self.assertEqual(rerun.history_start(at + 7 * MINUTE, {}), at + 7 * MINUTE)


class Replay(unittest.TestCase):
    def test_a_replay_on_the_runs_terms_day_shows_no_terms_difference(self):
        """#5082: a Live run trades its life on its manifest day's terms; its comparison at a later market day whose
        terms changed replays on the run's (terms_day), so the comparison holds no terms difference to explain."""
        days = {"2026-12-09": {"price_increment": "0.0001", "max_quantity": "5"},
                "2026-12-19": {"price_increment": "0.00001", "max_quantity": "7"}}
        run = {"terms": {"BTCUSDT": days["2026-12-09"]}, "noticed": {"BTCUSDT": START + 5}}
        passed = {}

        def compared(run, events, archived, reports, start, end, **given):
            passed.update(given)
            return {}

        def replayed(*args, held=None, settlements=None, notices=None, flags=None):
            passed["terms_day"], passed["notices"] = args[-1], notices
            flags.append("--metrics")
            return {"status": "passed"}, [], None

        for terms_day, differs in (("2026-12-19", True), ("2026-12-09", False)):
            passed.clear()
            with tempfile.TemporaryDirectory() as name, mock.patch("market.files.open_market"), \
                    mock.patch("market.instrument.terms", side_effect=lambda market, day, symbol: days[day]), \
                    mock.patch.object(rerun, "archive_warmup", return_value={}), \
                    mock.patch.object(rerun, "replay", side_effect=replayed), \
                    mock.patch.object(rerun, "compare", side_effect=compared):
                rerun.replay_and_compare(run, {}, "2026-12-19", {}, b"", "S", "image", ["BTCUSDT"], START,
                                         START + MINUTE, "3", "1000", Path(name) / "out", "n", None, terms_day)
            self.assertEqual((passed["terms_day"], passed["notices"]), (terms_day, run["noticed"]))
            for given, answer in ((refuse("REPLAY_TIMEOUT", "too long"), None), (({"status": "invalid"}, [1], None), None),
                                  (({"status": "passed"}, [1], None), [1])):  # #6622: the replay without the lost minutes
                with mock.patch.object(rerun, "replay", side_effect=[given]) as again:
                    self.assertEqual(passed["on"]({"BTCUSDT": {START: None}})[0], answer)
                self.assertEqual((again.call_args.args[-1], *(again.call_args.kwargs[key] for key in ("bars", "notices", "flags"))),
                                 (terms_day, {"BTCUSDT": {START: None}}, run["noticed"], ["--metrics"]))
            with mock.patch.object(rerun, "archive_marks", return_value={START: Decimal(1)}) as read:
                self.assertEqual([passed["archived_marks"]("BTCUSDT") for _ in range(2)], [{START: Decimal(1)}] * 2)
            read.assert_called_once()  # only when a minute asks, once per contract (#4966)
            found = comparison.terms(["BTCUSDT"], run["terms"], passed["replay_terms"], None, None)
            self.assertEqual(bool(found["BTCUSDT"]["differs"]), differs, found)

    def test_a_source_that_reads_metrics_is_replayed_again_with_them(self):
        """Paper and Live serve metrics and record nothing of them: a replay refused for them is run with --metrics."""
        from replay import unrecorded
        calls = []

        def replayed(given, output):
            argv = given.argv
            calls.append((argv, output))
            failures = Path(output) / "reports" / "runtime_failures.jsonl"
            failures.parent.mkdir(parents=True)
            if "--metrics" not in argv:
                failures.write_text("not json\n" + json.dumps({"code": "METRICS_NOT_SERVED", "stage": "replay"}) + "\n")
            return {"path": str(output), "status": "passed" if "--metrics" in argv else "invalid", "problems": []}

        with tempfile.TemporaryDirectory() as name, mock.patch.object(unrecorded, "replay_unrecorded", side_effect=replayed):
            status, events, reports = rerun.replay({}, "c" * 32, b"", "S", "image", ["BTCUSDT"], START,
                                                        START + MINUTE, "3", "1000", Path(name) / "replay", "n", None, {})
            self.assertEqual([("--metrics" in argv, output.name) for argv, output in calls],
                             [(False, "replay"), (True, "replay-metrics")])
            self.assertEqual((status["status"], events, reports), ("passed", None, None))
            calls.clear()
            flags: list[str] = []
            for stage in ("first", "received"):  # a comparison's second replay starts with what its first needed (#6967)
                rerun.replay({}, "c" * 32, b"", "S", "image", ["BTCUSDT"], START, START + MINUTE, "3", "1000",
                             Path(name) / stage, "n", None, {}, flags=flags)
            self.assertEqual([output.name for _, output in calls], ["first", "first-metrics", "received"])

    def test_a_source_that_reads_metrics_and_klines_taker_buys_is_replayed_with_both(self):
        """Each refused replay names one: the last has both, and one that still fails is not run a fourth time."""
        from replay import unrecorded
        calls = []

        def replayed(given, output):
            calls.append((given.argv[-2:], output.name))
            failures = Path(output) / "reports" / "runtime_failures.jsonl"
            failures.parent.mkdir(parents=True)
            failures.write_text(json.dumps({"code": ["KLINE_FLOW_NOT_SERVED", "METRICS_NOT_SERVED"][min(len(calls), 2) - 1]}) + "\n")
            return {"path": str(output), "status": "invalid", "problems": []}

        with tempfile.TemporaryDirectory() as name, mock.patch.object(unrecorded, "replay_unrecorded", side_effect=replayed):
            rerun.replay({}, "c" * 32, b"", "S", "image", ["BTCUSDT"], START, START + MINUTE, "3", "1000",
                         Path(name) / "replay", "n", None, {})
        self.assertEqual([output for _, output in calls], ["replay", "replay-kline-flow", "replay-kline-flow-metrics"])
        self.assertEqual(calls[-1][0], ["--kline-flow", "--metrics"])

    def test_an_entry_in_the_windows_last_order_lifetime_is_inside_the_replays_membership(self):
        """20261115-04: Paper and Live hold a contract's membership to its month's end (engine.membership); the
        comparison's replay holds the same, so a source checking an entry's GTD expiry against it sends an entry
        decided 5 minutes before the window's end with an 11-minute lifetime, as the run did."""
        from engine.membership import month_end_ns
        from registration import seams as registration_seams
        from tests.registration.world import FakeMarket, months_rows
        end = 1_768_466_760 * 10**9  # 2026-01-15T08:46:00Z
        decided, lifetime = end - 5 * MINUTE, 660 * 10**9
        read = {}

        def inspected(identity, argv, exported, *_):
            read.update(json.loads(Path(exported["membership_file"]).read_text())["membership"])
            raise RuntimeError("stop before the runtime")

        with tempfile.TemporaryDirectory() as name, \
                registration_seams.use(market=lambda profile: profile, inspect_runtime=inspected,
                                       resolve_runtime=lambda runtime: {"runtime_contract": "c"}):
            with self.assertRaises(RuntimeError):
                rerun.replay(FakeMarket({"c" * 32: months_rows()}), "c" * 32, b"", "S", "image", ["AAAUSDT"],
                                  end - 46 * MINUTE, end, "3", "1000", Path(name) / "replay", "n", None, {})
        self.assertTrue(any(low <= decided and decided + lifetime <= high for low, high in read["AAAUSDT"]),
                        read["AAAUSDT"])
        self.assertEqual(max(high for _, high in read["AAAUSDT"]), month_end_ns(end - 1))


class Metrics(unittest.TestCase):
    def test_the_rows_live_received_are_checked_against_the_replays_from_the_first_received(self):
        """Live's evidence pack holds each metrics row its source received (engine.realtime.MarketRows.metrics)."""
        at = [START + i * 5 * MINUTE for i in range(6)]
        received = [metered(at[1]), metered(at[2], "1.8442"), metered(at[4], wall_ns=at[4] + comparison.LATE_NS + 1),
                    metered(at[5])]
        archive = fed.Archived(10 * MINUTE, {"BTCUSDT": stored_metrics(at[0], at[1], at[2], at[3], at[5])}.get)
        found = fed.compare("metrics", received, archive, at[5])["BTCUSDT"]
        # From the first row received (at[1]) to the end, which a row reaching the source at it is not before.
        self.assertEqual({key: found[key] for key in ("archive", "live", "missing", "live_only", "late")},
                         {"archive": 3, "live": 3, "missing": [at[3]], "live_only": [at[4]], "late": [at[4]]})
        # Values compare as numbers: 16 places from the Feed against the archive's text.
        self.assertEqual(found["differing"], {at[2]: {"sum_toptrader_long_short_ratio": ["1.8442", "1.8441"]}})
        listed = comparison.compare({"metrics": received}, None, {"BTCUSDT": archived(1)}, None, START, at[5],
                                    archived_rows={"metrics": archive})
        self.assertEqual({key: listed["summary"][key] for key in ("missing_metrics", "late_metrics", "differing_metrics")},
                         {"missing_metrics": 1, "late_metrics": 1, "differing_metrics": 1})
        self.assertEqual(listed["inputs"]["BTCUSDT"]["metrics"]["live_only"], [utc_text(at[4])])

    def test_no_row_is_expected_after_an_unsubscribe_until_one_is_received_again(self):
        """Live records the unsubscribe (engine.realtime.MarketRows.metrics_unsubscribed); a resubscription shows as the
        first row received after it."""
        at = [START + i * 5 * MINUTE for i in range(7)]
        quit_at = at[2] + MINUTE
        received = [metered(at[1]), {"kind": "metrics_unsubscribed", "instrument_id": BTC, "wall_ns": quit_at},
                    metered(at[5])]
        archive = fed.Archived(10 * MINUTE, {"BTCUSDT": stored_metrics(*at)}.get)
        found = fed.compare("metrics", received, archive, at[6])["BTCUSDT"]
        # at[2] was due before the unsubscribe and never received; at[3] and at[4] were not followed.
        self.assertEqual({key: found[key] for key in ("archive", "live", "missing", "live_only")},
                         {"archive": 3, "live": 2, "missing": [at[2]], "live_only": []})
        listed = comparison.compare({"metrics": received}, None, {"BTCUSDT": archived(1)}, None, START, at[6],
                                    archived_rows={"metrics": archive})
        self.assertEqual(listed["summary"]["missing_metrics"], 1)

    def test_the_archive_gives_the_values_a_replay_streams(self):
        from market import export, schema
        create = START // 10**6
        row = (create, Decimal("97897.56500000"), Decimal("3.60563315"), Decimal("1.790050"), None)
        with mock.patch.object(export, "metrics_rows", return_value=[row]) as read:
            found = fed.metrics(object(), "d", "BTCUSDT", START, START + MINUTE * 20)
        self.assertEqual(read.call_args.args[3:], (create, None, create + 20 * 60_000))
        # 1.790050 lies at the midpoint of the 4th decimal: REST may show it rounded either way.
        self.assertEqual(found, [[START, "97897.565", "3.6062", "1.7901", None,
                                  {"sum_toptrader_long_short_ratio": "1.79"}]])
        self.assertEqual(schema.METRICS_VALUES, fed.METRICS_VALUES)

    def test_index_closes_are_compared_as_a_replay_streams_them(self):
        """A close the run missed, one unlike the archive's and one after an unsubscribe, against the stored scaled closes."""
        import numpy as np
        from market import export
        first = START - START % (5 * MINUTE)
        opens = np.arange(6, dtype=np.int64) * 300_000 + first // 10**6

        def line(n: int, close: str) -> dict:
            closed = first + (n + 1) * 5 * MINUTE
            return {"kind": "premium_index", "instrument_id": BTC, "ts_event": closed, "wall_ns": closed + 5 * MINUTE + 10**9, "close": close}
        run = {"premium_index": [line(0, "-0.00012345"), line(2, "0.00000002"),
                                 {"kind": "premium_index_unsubscribed", "instrument_id": BTC, "wall_ns": first + 21 * MINUTE}]}
        end = first + 60 * MINUTE
        with mock.patch.object(export, "index_rows", return_value=(opens, np.array([-12345, 0, 1, 2, 3, 4]))) as read:
            archive = fed.archived(run, object(), "d", end, None)
            read.assert_not_called()  # a contract's rows are read when it is compared, never a pool's at once
            self.assertEqual((archive["premium_index"].visible_ns, archive["premium_index"].rows("BTCUSDT")[0]),
                             (5 * MINUTE, [first + 5 * MINUTE, "-0.00012345", {}]))
            found = comparison.compare(run, None, {"BTCUSDT": archived(1)}, None, START, end, archived_rows=archive)
            group = self.replay_only_after(run, archive)
        self.assertEqual(read.call_args.args[2:], ("premium_index", "BTCUSDT", first // 10**6, end // 10**6))
        self.assertEqual([found["summary"][f"{kind}_premium_index"] for kind in fed.KINDS], [1, 0, 1])
        self.assertIsNone(found["inputs"]["BTCUSDT"]["metrics"])
        self.assertEqual(found["inputs"]["BTCUSDT"]["premium_index"]["differing"],
                         [{"at": utc_text(first + 20 * MINUTE), "fields": {"close": ["0.00000002", "0.00000001"]}}])
        self.assertEqual((group["cause"], group["evidence"]["missing_premium_index"], group["look_ahead_suspect"]),
                         ("premium_index", 1, False))

    @staticmethod
    def replay_only_after(run: dict, archive: dict) -> dict:
        """The one group a replay alone opened after `run`'s rows."""
        at = close_of(40)
        return compared([], bracket("r", at, at, "R"), minutes=60, archived_rows=archive, **run)["groups"][0]

    def test_an_hourly_sources_rows_are_minute_35s_expected_20_minutes_later(self):
        from market import export
        hour = START - START % (60 * MINUTE)
        rows = [((hour + n * 5 * MINUTE) // 10**6, Decimal(n), None, None, None) for n in range(24)]
        end = hour + 2 * 60 * MINUTE - 5 * MINUTE  # 01:35's row is due at 01:55, the end
        with mock.patch.object(export, "metrics_rows", return_value=rows):
            archive = {"BTCUSDT": fed.metrics(object(), "d", "BTCUSDT", hour, end, METRICS_RHYTHMS["1-HOUR"])}
            later = {"BTCUSDT": fed.metrics(object(), "d", "BTCUSDT", hour, end + 1, METRICS_RHYTHMS["1-HOUR"])}
        self.assertEqual([row[:2] for row in archive["BTCUSDT"]], [[hour + 35 * MINUTE, "7"]])
        received = [{"kind": "metrics", "instrument_id": BTC, "ts_event": hour + 35 * MINUTE, "wall_ns": hour + 55 * MINUTE + 10**9,
                     "sum_open_interest": "7"}]
        found = fed.compare("metrics", received, fed.Archived(20 * MINUTE, later.get), end + 1)["BTCUSDT"]
        self.assertEqual((found["late"], found["missing"], found["live_only"], found["differing"]), ([], [end], [], {}))

    def test_only_a_position_ratio_stored_at_a_midpoint_may_show_its_other_rounding(self):
        """REST rounds a position ratio the archive holds at the midpoint of the 4th decimal either way (650 such
        rows of 64,000 on 2026-10-17..11-14, 350 up and 300 down); no other difference is accepted."""
        from market import export
        create = START // 10**6
        rows = [(create, Decimal("97897.565"), Decimal("1.79005"), Decimal("1.790050"), Decimal("2.00015")),
                (create + 300_000, Decimal("97897.565"), Decimal("3.6904"), Decimal("1.790049"), None)]
        with mock.patch.object(export, "metrics_rows", return_value=rows):
            archive = {"BTCUSDT": fed.metrics(object(), "d", "BTCUSDT", START, START + MINUTE * 20)}
        # An account ratio at a midpoint gives no alternative: its shown value is a quotient of rounded shares.
        self.assertEqual([row[-1] for row in archive["BTCUSDT"]], [{"sum_toptrader_long_short_ratio": "1.79"}, {}])
        at = [row[0] + 10 * MINUTE for row in archive["BTCUSDT"]]

        def differing(first: str, second: str) -> dict:
            received = [{**metered(at[0], first), "count_toptrader_long_short_ratio": archive["BTCUSDT"][0][2],
                         "count_long_short_ratio": archive["BTCUSDT"][0][4]}, metered(at[1], second)]
            return fed.compare("metrics", received, fed.Archived(10 * MINUTE, archive.get), at[1] + MINUTE)["BTCUSDT"]["differing"]

        self.assertEqual(differing("1.7901", "1.79"), {})
        self.assertEqual(differing("1.7900000000000000", "1.79"), {})  # the midpoint's other rounding
        self.assertEqual(differing("1.7902", "1.79"),  # one unit off, but not the midpoint's other rounding
                         {at[0]: {"sum_toptrader_long_short_ratio": ["1.7902", "1.7901"]}})
        self.assertEqual(differing("1.7901", "1.7901"),  # one unit off a value not at a midpoint
                         {at[1]: {"sum_toptrader_long_short_ratio": ["1.7901", "1.79"]}})
