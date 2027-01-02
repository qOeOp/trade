"""If this fails, a Paper run settles a contract Binance delisted at a price nobody checked, twice or half, or leaves its
position open without saying why (#6390). The fill itself, by Nautilus, is tests/live_loopback/test_paper_settlement.py's."""
from __future__ import annotations

from concurrent.futures import Future
from http.client import IncompleteRead
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.model import CryptoPerpetual

from engine import paper_terms, settlement
from tests.engine.test_fill_model import INSTRUMENT
from tests.helpers import tempdir

IID, SYMBOL = "BTCUSDT-PERP.BINANCE", "BTCUSDT"
CONTRACT = CryptoPerpetual.from_dict(INSTRUMENT.to_dict() | {"id": IID, "raw_symbol": SYMBOL, "price_precision": 2,
                                                             "size_precision": 3, "price_increment": "0.10"})
AT = 1_798_190_000_000  # ms
NS = 10**6


def trade(n: int, price: str = "75321.13", after: int | None = None, size: str = "1") -> dict:
    return {"a": n, "p": price, "q": size, "T": AT + (100 * n if after is None else after), "m": n % 2 == 0}


def index(low: str = "75250", high: str = "75400", minutes: int = 30) -> list[list]:
    return [[AT - (minutes - n) * 60_000, "1", high, low, "1"] for n in range(minutes)]


PRINTED = [trade(0, "75999.90"), *(trade(n, size=str(n)) for n in range(1, 41))]
LATER = AT + 100 * 40 + settlement.QUIET_MS


class PriceTests(unittest.TestCase):
    def test_the_price_the_trades_after_the_delisting_end_at_is_taken_once_they_ended_and_the_index_agrees(self):
        found = settlement.infer(AT, PRINTED, index(), LATER)
        self.assertEqual({key: found[key] for key in ("price", "trades", "first_trade_ms", "last_trade_ms", "print")},
                         {"price": "75321.13", "trades": 40, "first_trade_ms": AT + 100, "last_trade_ms": AT + 4000,
                          "print": {"id": "40", "price": "75321.13", "size": "40", "seller": True}})

    def test_no_price_is_taken_otherwise_and_the_reason_is_said(self):
        for name, trades, rows, now, reason in (
                ("no trade after it", [trade(n, after=-n) for n in range(1, 41)], index(), LATER, "no trade"),
                ("still printing", PRINTED, index(), LATER - 1, "not ended"),
                ("no run at one price", [trade(n, str(75300 + n)) for n in range(40)], index(), LATER, "fewer than"),
                ("above the index", PRINTED, index("75200", "75321.12"), LATER, "outside"),
                ("below the index", PRINTED, index("75321.14", "75400"), LATER, "outside"),
                ("an index minute missing", PRINTED, index()[1:], LATER, "29 of the 30"),
                ("no index", PRINTED, [], LATER, "0 of the 30")):
            with self.subTest(name):
                found = settlement.infer(AT, trades, rows, now)
                self.assertIsInstance(found, str)
                self.assertIn(reason, found)

    def test_an_undocumented_answer_or_no_read_budget_is_no_price(self):
        with mock.patch.object(settlement.rest_pace, "reserve", return_value=True), \
                mock.patch.object(settlement.klines, "get_json", return_value=[{"unexpected": 1}]):
            self.assertRaisesRegex(ValueError, "not as documented", settlement.read, SYMBOL, SYMBOL, AT, None)
        with mock.patch.object(settlement.rest_pace, "reserve", return_value=False), \
                mock.patch.object(settlement.klines, "get_json", side_effect=AssertionError("a read past the budget")):
            self.assertIsNone(settlement.read(SYMBOL, SYMBOL, AT, None))

    def test_a_resumed_run_settles_again_only_what_its_journal_does_not_say_was_settled(self):
        output = tempdir(self.addCleanup)
        Path(output, "events.jsonl").write_text("".join(json.dumps(line) + "\n" for line in (
            {"kind": "settlement", "instrument_id": "A", "price": "1"},
            {"kind": "settlement", "instrument_id": "B", "price": None, "reason": "none"}, {"kind": "bar", "instrument_id": "C"})))
        self.assertEqual(settlement.settled(Path(output)), {"A"})


class Cache:
    """What the runner reads of Nautilus's cache: open positions, open orders and every order."""

    def __init__(self, held: str = "0.002", resting: int = 1):
        self.positions = [SimpleNamespace(id="P-1", is_long=True, quantity=SimpleNamespace(as_decimal=lambda: Decimal(held)))]
        self.resting, self.sent = [object()] * resting, {}

    def positions_open(self, instrument_id=None):
        return list(self.positions)

    def orders_open(self, instrument_id=None):
        return list(self.resting)

    def orders_inflight(self, instrument_id=None):
        return []

    def instrument(self, _):
        return CONTRACT

    def order(self, name):
        return self.sent.get(str(name))


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.cache, self.lines, self.published, self.canceled, self.closed = Cache(), [], [], [], []
        self.handed = 0
        self.clock, self.answers = LATER * NS, [settlement.infer(AT, PRINTED, index(), LATER)]
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(settlement, "close", side_effect=self.close).start()
        mock.patch.dict(settlement.strategy_runtime.STRATEGIES, {IID: object()}).start()
        mock.patch.object(settlement.warmup_venue, "POOL", SimpleNamespace(submit=self.submit)).start()
        self.of = self.started()

    def started(self, done=frozenset()):
        return settlement.Settlements([IID], done, lambda kind, **line: self.lines.append((kind, line)), self.read,
                                      self.publish, lambda: self.clock)

    def publish(self, made, trade, now):
        self.published.append((made, trade))
        self.handed = now

    def read(self, symbol, pair, when):
        self.assertEqual((symbol, pair, when), (SYMBOL, SYMBOL, AT))
        found = self.answers.pop(0)
        if isinstance(found, Exception):
            raise found
        return found

    def submit(self, call):
        future = Future()
        try:
            future.set_result(call())
        except Exception as exc:
            future.set_exception(exc)
        return future

    def close(self, source, position, cache, price, now):
        self.closed.append((position.id, price))
        return "EXPIRATION-PAPER-P-1"

    def fill(self, price="75321.13"):
        OrderFilled = type("OrderFilled", (), {"last_px": price})
        self.cache.positions = []
        self.cache.sent["EXPIRATION-PAPER-P-1"] = SimpleNamespace(events=lambda: [OrderFilled()], status=SimpleNamespace(name="FILLED"))

    def tick(self, times=1, seconds=1):
        for _ in range(times):
            self.of.tick(SimpleNamespace(cache=self.cache), self.canceled.append)
            self.clock += seconds * 10**9

    def hear(self, early=0):
        self.of.heard(IID, self.handed - early, self.cache)

    def delist(self, **row):
        found = self.of.observe([{"symbol": SYMBOL, "pair": SYMBOL, "status": "SETTLING", "contractType": "PERPETUAL",
                                  "deliveryDate": AT, **row}])
        return found

    def test_a_trade_goes_before_the_finer_contract_and_after_it(self):
        """The Sandbox drops a contract it has no matching engine for, as in a run resumed without its orders."""
        found = settlement.infer(AT, PRINTED, index(), LATER)
        with mock.patch.object(settlement.redis_child, "command") as command:
            settlement.publish(1, CONTRACT, found["print"], 100)
        sent = [(call.args[call.args.index("type") + 1], json.loads(call.args[-1]).get("ts_event")) for call in command.call_args_list]
        self.assertEqual(sent, [("TradeTick", 99), ("InstrumentAny", None), ("TradeTick", 100)])

    def test_a_write_redis_answers_late_stops_none_of_the_others(self):
        with mock.patch.object(settlement.redis_child, "command", side_effect=TimeoutError("timed out")) as command:
            settlement.publish(1, CONTRACT, settlement.infer(AT, PRINTED, index(), LATER)["print"], 100)
        self.assertEqual(command.call_count, 3)

    def test_the_orders_end_first_then_the_trade_then_the_closing_order_and_one_settlement_is_journalled(self):
        self.assertEqual(self.delist(), {IID: AT * NS})
        self.assertEqual(self.delist(), {}, "handed once")
        self.tick(3)
        self.assertTrue(self.of.busy)
        self.assertEqual((self.canceled, self.published, self.closed), ([IID], [], []))
        self.cache.resting = []
        self.hear()
        self.assertEqual(self.closed, [], "no trade was handed over yet")
        self.tick()
        self.assertEqual([(str(made.id), str(made.price_increment), item["price"], item["size"]) for made, item in self.published],
                         [(IID, "0.01", "75321.13", "40.000")])
        self.tick(2)
        self.assertEqual((len(self.published), self.closed), (1, []), "the trade was not heard yet")
        self.hear(early=1)
        self.assertEqual(self.closed, [], "the first of the two trades comes before the finer tick")
        self.hear()
        self.hear()
        self.assertEqual(self.closed, [("P-1", Decimal("75321.13"))])
        self.fill()
        self.tick(5)
        (kind, line), = self.lines
        self.assertEqual((kind, line["price"], line["inferred"], line["termination_ns"], line["orders"], "filled_at" in line),
                         ("settlement", "75321.13", True, AT * NS, ["EXPIRATION-PAPER-P-1"], False))
        self.assertFalse(self.of.busy)
        self.assertEqual(self.delist(), {}, "settled once")

    def test_a_fill_at_another_price_than_the_checked_one_is_named(self):
        self.cache.resting = []
        self.delist()
        self.tick(3)
        self.hear()
        self.fill("75321.10")
        self.tick()
        self.assertEqual(self.lines[0][1]["filled_at"], ["75321.10"])

    def test_without_a_price_the_run_asks_again_for_an_hour_and_then_says_why(self):
        self.answers = ["no trade yet", OSError("down"), None] + ["no trade yet"] * 40
        self.delist()
        self.tick(3000)
        self.assertEqual(self.lines, [], "still asking after 50 minutes")
        self.tick(1200)
        self.assertEqual([(line["price"], line["reason"]) for _, line in self.lines], [(None, "no trade yet")])
        self.assertEqual((self.canceled, self.published, self.closed), ([], [], []))
        self.assertEqual(len(self.answers), 43 - 31, "one read each two minutes")
        self.answers = [settlement.infer(AT, PRINTED, index(), LATER)]
        self.of = self.started()  # a resumed run tries again
        self.assertEqual(self.delist(), {IID: AT * NS})

    def test_a_price_that_cannot_be_read_for_an_hour_is_given_up_with_the_reason(self):
        for name, answer, reason in (("a truncated answer", IncompleteRead(b""), "IncompleteRead"), ("an error", OSError("HTTP 400"), "HTTP 400"),
                                     ("no budget", None, "budget")):
            with self.subTest(name):
                self.lines, self.answers = [], [answer] * 100
                self.of = self.started()
                self.clock = LATER * NS + 86_400 * 10**9  # a run resumed a day later still asks for an hour
                self.delist()
                self.tick(3000)
                self.assertEqual(self.lines, [])
                self.tick(1000)
                (_, line), = self.lines
                self.assertIsNone(line["price"])
                self.assertIn(reason, line["reason"])

    def test_a_contract_missing_from_the_list_is_named_only_when_held_and_missing_for_an_hour(self):
        self.of.observe([])
        self.tick(3000)
        self.of.observe([{"symbol": SYMBOL, "status": "TRADING"}])  # one answer without it
        self.tick(2000)
        self.of.observe([])
        self.tick(4000)
        self.assertEqual(self.lines, [], "one answer, then an hour without another")
        self.of.observe([])
        positions, self.cache.positions, resting, self.cache.resting = self.cache.positions, [], self.cache.resting, []
        self.tick(1000)
        self.assertEqual(self.lines, [], "nothing held")
        self.cache.positions, self.cache.resting = positions, resting
        self.tick(5)
        (_, line), = self.lines
        self.assertIn("does not name it", line["reason"])

    def test_what_nautilus_cannot_close_stays_open_with_the_reason(self):
        for name, held, resting, price, reason in (("larger than any trade", "41", 0, None, "as large as the 41"),
                                                   ("finer than the contract", "0.002", 0, "75321.135", "more decimals"),
                                                   ("an order that never ends", "0.002", 1, None, "its orders did not end"),
                                                   ("a trade that never comes", "0.002", 0, None, "did not arrive")):
            with self.subTest(name):
                self.cache, self.lines, self.closed = Cache(held, resting), [], []
                self.answers = [settlement.infer(AT, PRINTED if price is None else
                                                 [{**item, "p": price} for item in PRINTED], index(), LATER)]
                self.of = self.started()
                self.delist()
                self.tick(40)
                (_, line), = self.lines
                self.assertIsNone(line["price"])
                self.assertIn(reason, line["reason"])
                self.assertEqual((self.closed, self.of.busy), ([], False))

    def test_a_contract_that_trades_holds_nothing_or_was_settled_already_is_left_alone(self):
        self.assertEqual(self.delist(status="TRADING", deliveryDate=4133404800000), {})
        self.cache.positions, self.cache.resting = [], []
        self.delist()
        self.tick(3)
        self.assertEqual((self.lines, self.published), ([], []))
        self.of = self.started(frozenset({IID}))
        self.assertEqual(self.delist(), {})


class FinerTickTests(unittest.TestCase):
    def test_the_sandbox_gets_a_finer_tick_at_the_decimals_it_was_loaded_with(self):
        """#6933: it drops a bar with other decimals, and the run's bars keep those of its start."""
        def rows(tick: str, **changed) -> list:
            return [{"symbol": SYMBOL, "status": "TRADING", "filters": [
                {"filterType": "PRICE_FILTER", "tickSize": tick}, {"filterType": "LOT_SIZE", "stepSize": "0.001"}], **changed}]
        for read, given in ((rows("0.10"), None), (rows("0.01"), "0.01"), (rows("0.0500"), "0.05"), (rows("0.001"), "0.01"), (rows("1.00"), None),
                            (rows("0.03"), None), (rows("0.01", status="SETTLING"), None), (rows("0.01", filters=[]), None), ([], None)):
            with self.subTest(read):
                found = paper_terms.finer([None, CONTRACT], read)
                self.assertEqual([(str(one.price_increment), one.price_precision) for one in found], [(given, 2)] if given else [])


if __name__ == "__main__":
    unittest.main()
