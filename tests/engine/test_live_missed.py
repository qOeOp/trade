"""The native events a start journals for the processes that did not (engine.live_lifecycle.record_missed, #6578)."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.core import UUID4
from nautilus_trader.model import (AccountId, ClientOrderId, Currency, LiquiditySide, OrderFilled, OrderSide, OrderType,
                                   Position, PositionId, Price, Quantity, TradeId, TraderId, VenueOrderId)
from nautilus_trader.testkit.providers import TestInstrumentProvider

from engine import live, paper, paper_journal, paper_source
from engine.live_lifecycle import record_missed
from engine.live_records import strategy_ids
from engine.live_source import native_event
from tests.engine.test_live_gate import SYMBOL, manifest


class Fills(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "events.jsonl"
        self.session = live.Session(manifest("binding"), Path(temp.name), "held")
        self.instrument = TestInstrumentProvider.btcusdt_perp_binance()
        self.session.event("resuming")

    def fill(self, number: int, side: OrderSide, quantity: str) -> OrderFilled:
        return OrderFilled(
            TraderId("LIVE-001"), strategy_ids(self.session.manifest)[SYMBOL], self.instrument.id,
            ClientOrderId(f"O-{side.name}"), VenueOrderId(side.name), AccountId("BINANCE-1"), TradeId(str(number)), side,
            OrderType.LIMIT, Quantity.from_str(quantity), Price.from_str("100.0"), Currency.from_str("USDT"),
            LiquiditySide.TAKER, UUID4(), number, number, True, PositionId("P-1"))


class MissedEventTests(Fills):
    def record(self, *fills: OrderFilled) -> list[tuple]:
        """What a start whose native cache holds these fills adds to the journal."""
        position = Position(self.instrument, fills[0])
        for fill in fills[1:]:
            position.apply(fill)
        before = len(self.path.read_text().splitlines())
        record_missed(self.session, SimpleNamespace(
            orders=lambda strategy_id: [SimpleNamespace(events=lambda: list(fills))],
            positions=lambda strategy_id: [position]))
        rows = [json.loads(line)["native"] for line in self.path.read_text().splitlines()[before:]]
        return [(row["type"], row.get("trade_id") or row["quantity"]) for row in rows]

    def test_each_fill_is_journaled_once_with_the_positions_state(self):
        opened, reduced, closed = (self.fill(1, OrderSide.BUY, "0.003"), self.fill(2, OrderSide.SELL, "0.001"),
                                   self.fill(3, OrderSide.SELL, "0.002"))
        self.assertEqual(self.record(opened), [("OrderFilled", "1"), ("PositionOpened", "0.003")])
        self.assertEqual(self.record(opened), [])
        self.assertEqual(self.record(opened, reduced), [("OrderFilled", "2"), ("PositionChanged", "0.002")])
        self.assertEqual(self.record(opened, reduced, closed), [("OrderFilled", "3"), ("PositionClosed", "0.000")])

    def test_a_fill_booked_again_after_a_kill_is_not_journaled_twice(self):
        self.session.event("order", native=native_event(self.fill(1, OrderSide.BUY, "0.003")))
        self.assertEqual(self.record(self.fill(1, OrderSide.BUY, "0.003")), [])

    def test_an_older_event_with_a_new_id_does_not_follow_the_fill_that_ended_its_order(self):
        accepted = self.fill(9, OrderSide.BUY, "0.003").to_dict() | {"type": "OrderAccepted", "event_id": "booked again"}
        filled = self.fill(1, OrderSide.BUY, "0.003")
        self.session.event("order", native=native_event(filled))
        events = [SimpleNamespace(to_dict=lambda: accepted), filled]
        before = self.path.read_text()
        record_missed(self.session, SimpleNamespace(orders=lambda strategy_id: [SimpleNamespace(events=lambda: events)],
                                                    positions=lambda strategy_id: []))
        self.assertEqual(self.path.read_text(), before)

    def test_nothing_is_written_behind_a_damaged_journal(self):
        self.path.write_text('{"event": "res')
        record_missed(self.session, None)
        self.assertEqual(self.path.read_text(), '{"event": "res')


class PaperMissedEventTests(Fills):
    """The same of a Paper runner's end (engine.paper.record_missed, #6636), whose sources stop before its node does."""

    def setUp(self):
        super().setUp()
        self.path.write_text("")
        journal = paper_journal.Journal(self.path.parent)
        self.addCleanup(journal.close)
        self.paper = SimpleNamespace(pause_error=None, supported=True)
        for name, value in (("JOURNAL", journal), ("SESSION", self.paper)):
            self.enterContext(mock.patch.object(paper_journal, name, value))

    def record(self, *fills: OrderFilled) -> list[tuple]:
        position = Position(self.instrument, fills[0])
        for fill in fills[1:]:
            position.apply(fill)
        before = len(self.path.read_text().splitlines())
        paper.record_missed(self.path.parent, SimpleNamespace(
            orders=lambda: [SimpleNamespace(events=lambda: list(fills))], positions=lambda: [position]))
        rows = [json.loads(line) for line in self.path.read_text().splitlines()[before:]]
        return [(row["type"], row.get("trade_id") or row["signed_qty"]) for row in rows]

    def test_each_fill_is_journaled_once_with_the_positions_state(self):
        opened, closed = self.fill(1, OrderSide.BUY, "0.003"), self.fill(2, OrderSide.SELL, "0.003")
        paper_journal.journal("order", **paper_source._event_fields(opened))  # as the source's callback does
        self.assertEqual((self.record(opened), self.paper.pause_error), ([], None))
        self.assertEqual(self.record(opened, closed), [("OrderFilled", "2"), ("PositionClosed", "0.0")])
        self.assertIn("after the sources had stopped", self.paper.pause_error)
        self.assertEqual(self.record(opened, closed), [])

    def test_a_held_runs_pause_keeps_its_checkpoint(self):
        self.paper.supported = False  # its resume restores no source
        self.assertEqual(self.record(self.fill(1, OrderSide.BUY, "0.003"))[0], ("OrderFilled", "1"))
        self.assertIsNone(self.paper.pause_error)


if __name__ == "__main__":
    unittest.main()
