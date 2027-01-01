"""engine.live_absent: what proves that Binance does not hold an order it never answered (#6771)."""
from concurrent.futures import Future
from types import SimpleNamespace
import time
import unittest
from unittest import mock

from nautilus_trader.model import OrderType

from engine import live_absent, live_records
from engine.live_errors import LiveRefusal
from engine.live_venue import BinanceReadOnly, Credentials

OBSERVE = live_absent.observe
CID = "01a2cecd-2a2a-7257-9a50-fad7e281024c"


def order(cid=CID, **values):
    now = time.time_ns()
    return SimpleNamespace(**{"client_order_id": cid, "venue_order_id": None, "is_closed": False, "is_reduce_only": False,
                              "instrument_id": "BTCUSDT-PERP.BINANCE", "order_type": OrderType.LIMIT, "ts_init": now, "ts_submitted": now} | values)


class AbsentTests(unittest.TestCase):
    def setUp(self):
        self.order, self.rounds, self.differ = order(), [], []
        self.cache = mock.Mock(order=lambda cid: self.order)
        self.cache.positions_open.return_value = []
        self.session = SimpleNamespace(absent=live_absent.Absent(), submitted={CID: [0.0, 0.0]}, mode="run", stopping=False, interrupting=False, rewarming=False, group=[CID],
                                       persistence_late=False, account_reader=None, manifest={"symbols": ["BTCUSDT"], "run_id": "r"})
        self.snapshot = {"orders": [], "algo_orders": [], "positions": []}
        self.clock = self.enterContext(mock.patch.object(live_absent, "require_clock"))
        self.enterContext(mock.patch.object(live_absent, "observe", self.observe))
        self.enterContext(mock.patch.object(live_absent.live_comparison, "position_differences", lambda *_: self.differ))
        self.denied = self.enterContext(mock.patch.object(live_absent.live_connection, "record_denial"))
        self.closed = self.enterContext(mock.patch.object(live_absent.live_connection, "close_entries"))

    def observe(self, _reader, _symbols, orders):
        self.rounds.append((Future(), orders))
        return self.rounds[-1][0]

    def round(self, at: float, *answers, error=None):
        """A round asked at `at` and answered at once."""
        before = len(self.rounds)
        live_absent.tick(self.session, self.cache, at)
        self.assertEqual(len(self.rounds), before + 1, f"no round at {at}")
        read = self.rounds[-1][0]
        read.set_exception(error) if error else read.set_result((at, self.snapshot, list(answers)))
        live_absent.tick(self.session, self.cache, at + 1)

    def proven(self) -> bool:
        return CID in self.session.absent.proven

    def test_two_good_rounds_a_minute_apart_prove_it_and_nothing_sooner(self):
        live_absent.tick(self.session, self.cache, 29.0)
        self.assertEqual(self.rounds, [])
        self.round(30.0, True)
        live_absent.tick(self.session, self.cache, 89.0)
        self.assertEqual((len(self.rounds), self.proven()), (1, False))
        self.round(90.0, True)
        self.assertTrue(self.proven())
        self.assertTrue(live_absent.lost_alone(self.session, self.order))
        self.assertEqual((self.session.absent.orders, self.session.group), ({CID}, []))
        self.assertEqual(self.denied.call_args.args[2], live_records.NEVER_ARRIVED)

    def test_a_failed_round_does_not_count_and_a_contrary_one_begins_anew(self):
        self.round(30.0, error=LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "x"))
        self.round(40.0, True)
        self.round(100.0, error=LiveRefusal("LIVE_ACCOUNT_RESPONSE", "x"))
        self.assertFalse(self.proven())
        self.round(110.0, True)
        self.assertTrue(self.proven())
        self.session.absent, self.clock.side_effect = live_absent.Absent(), LiveRefusal("LIVE_CLOCK", "x")
        self.round(30.0, True)
        self.assertEqual(self.session.absent.first, {})
        self.clock.side_effect = None
        for contrary in ("answer", "listed", "position"):
            with self.subTest(contrary):
                self.session.absent, self.differ = live_absent.Absent(), []
                self.round(30.0, True)
                self.snapshot["orders"] = [{"symbol": "BTCUSDT", "orderId": 1, "clientOrderId": live_absent.at_binance(CID)}] * (contrary == "listed")
                self.differ = [{"symbol": "BTCUSDT"}] * (contrary == "position")
                self.round(90.0, contrary != "answer")
                self.assertEqual((self.proven(), self.session.absent.first), (False, {}))
                self.snapshot["orders"] = []

    def test_a_stop_is_never_lost_alone_while_the_run_trades_and_an_answer_ends_the_question(self):
        self.order = order(is_reduce_only=True)
        self.round(30.0, True)
        self.round(90.0, True)
        self.assertEqual((self.proven(), live_absent.lost_alone(self.session, self.order)), (True, False))
        self.session.absent, self.order = live_absent.Absent(), order()
        self.round(30.0, True)
        self.order.venue_order_id = 7
        live_absent.tick(self.session, self.cache, 90.0)
        self.assertEqual(len(self.rounds), 3)
        self.session.submitted = {}  # answered
        live_absent.tick(self.session, self.cache, 91.0)
        self.assertEqual(self.session.absent.first, {})

    def test_an_order_older_than_what_binance_keeps_or_of_an_unknown_id_is_not_asked_for(self):
        for other in (order(ts_submitted=time.time_ns() - live_absent.OLDEST_NS - 1),):
            self.order = other
            live_absent.tick(self.session, self.cache, 30.0)
        self.assertEqual(self.rounds, [])
        self.assertIsNone(live_absent.at_binance("O-1"))

    def test_a_stop_waits_for_the_proof_on_a_flat_account_alone_and_not_past_its_time(self):
        self.session.stopping, self.order = True, order(is_reduce_only=True)
        self.assertFalse(live_absent.awaited(self.session, self.cache, [self.order]), "Binance's account was not read yet")
        self.round(5.0)  # the flat account is read at once
        self.assertTrue(live_absent.awaited(self.session, self.cache, [self.order]))
        for pending, held in (([], []), ([order(venue_order_id=1)], []), ([order(ts_submitted=time.time_ns() - live_absent.STOP_NS - 1)], []),
                              ([self.order], [object()])):
            self.cache.positions_open.return_value = held
            self.assertFalse(live_absent.awaited(self.session, self.cache, pending))
        self.cache.positions_open.return_value = []
        self.round(30.0, True)
        self.round(90.0, True)
        self.assertEqual((self.session.absent.orders, self.denied.called), ({CID}, False))  # a stop's proof is not journalled

    def test_a_read_for_the_flat_account_does_not_delay_the_round_that_is_due_soon(self):
        self.session.stopping = True
        live_absent.tick(self.session, self.cache, 27.0)
        self.assertEqual(self.rounds, [])
        self.round(30.0, True)
        self.assertTrue(self.session.absent.flat)
        self.snapshot["positions"] = [{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "1"}]
        self.round(90.0, True)
        self.assertFalse(self.session.absent.flat)

    def test_no_round_is_judged_while_the_cache_answers_late(self):
        self.round(30.0, True)
        self.session.persistence_late = True
        live_absent.tick(self.session, self.cache, 90.0)
        self.assertEqual(len(self.rounds), 1)

    def test_a_round_that_took_long_proves_nothing(self):
        reader, seconds = mock.Mock(), iter((0.0, live_absent.ROUND_SECONDS + 0.1))
        reader.snapshot.return_value = {}
        with mock.patch.object(live_absent.time, "monotonic", side_effect=lambda: next(seconds)):
            self.assertRaises(LiveRefusal, OBSERVE(reader, ["BTCUSDT"], [("BTCUSDT", "x", False, 1)]).result, 5)

    def test_one_that_arrives_after_all_closes_entries_and_is_lost_no_more(self):
        self.session.absent.load({CID}, "run")
        live_absent.tick(self.session, self.cache, 1.0)
        self.assertEqual((self.session.absent.orders, self.closed.called), ({CID}, False))
        self.order.venue_order_id = 7
        live_absent.tick(self.session, self.cache, 2.0)
        self.assertEqual((self.session.absent.orders, self.closed.call_args.args[1]), (set(), "unverified"))

    def closing(self, **values):
        """A closing stop at 1.0 with this order lost before."""
        self.session.absent, self.session.stopping, self.order = live_absent.Absent(), True, order(**values)
        self.rounds.clear()
        self.session.absent.load({CID}, "run")
        live_absent.take_back(self.session, 1.0)
        live_absent.take_back(self.session, 1.1)  # every second of the stop
        self.assertEqual((self.session.absent.orders, self.session.absent.recheck), (set(), {CID}))
        self.session.submitted = {CID: [1.0, 1.0]}

    def test_a_closing_stop_proves_a_lost_entry_once_more(self):
        """It may have filled with nobody listening: what the stop does not wait for, it does not close."""
        self.closing()
        self.differ = [{"symbol": "BTCUSDT"}]  # the stop closes the contract's own position during the round
        self.round(2.0, True)
        self.assertEqual((self.session.absent.orders, self.denied.called), ({CID}, False))  # told once
        self.closing()
        self.round(2.0, False)
        live_absent.tick(self.session, self.cache, 1.0 + live_absent.RECHECK_SECONDS + 1)
        self.assertEqual(self.session.absent.orders, set())  # there after all: the stop waits for the native answer

    def test_without_that_round_the_earlier_proof_holds(self):
        for name, values in (("the reads fail", {}), ("Binance no longer keeps it", {"ts_submitted": time.time_ns() - live_absent.OLDEST_NS - 1})):
            with self.subTest(name):
                self.closing(**values)
                if not values:
                    self.round(2.0, error=LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "x"))
                live_absent.tick(self.session, self.cache, 1.0 + live_absent.RECHECK_SECONDS)
                self.assertEqual(self.session.absent.orders, set())
                live_absent.tick(self.session, self.cache, 1.1 + live_absent.RECHECK_SECONDS)
                self.assertEqual(self.session.absent.orders, {CID})

    def test_every_start_but_a_held_one_leaves_it_out(self):
        for mode, orders in (("run", {CID}), ("finish", {CID}), ("held", set())):
            (state := live_absent.Absent()).load({CID}, mode)
            self.assertEqual((state.orders, state.lost), (orders, {CID}))

    def test_many_are_asked_for_in_turn(self):
        ids = [f"{number:08x}-2a2a-7257-9a50-fad7e281024c" for number in range(7)]
        self.session.submitted = {cid: [0.0, 0.0] for cid in ids}
        self.cache.order = order
        self.round(30.0, *[True] * live_absent.PER_ROUND)
        self.round(40.0, True, True)
        self.assertEqual([len(asked) for _, asked in self.rounds], [live_absent.PER_ROUND, 2])
        self.assertEqual(set(self.session.absent.first), set(ids))

    def test_binance_must_say_it_twice_and_a_partial_list_says_nothing(self):
        reader, name = BinanceReadOnly(Credentials("k", "s")), live_absent.at_binance(CID)
        other = {"clientOrderId": "web_1"}
        for known, rows, expected in ((None, [other], True), ({"orderId": 1}, [], False), (None, [{"clientOrderId": name}], False),
                                      (None, [other] * 1000, None), (None, {"code": 1}, None), (None, [{}], None)):
            with self.subTest(rows=str(rows)[:40], known=known), mock.patch.object(
                    reader, "_read", side_effect=lambda path, *_: known if path == "/fapi/v1/order" else rows):
                if expected is None:
                    self.assertRaises(LiveRefusal, reader.holds_none, "BTCUSDT", name, False, 10**12)
                else:
                    self.assertEqual(reader.holds_none("BTCUSDT", name, False, 10**12), expected)

    def test_a_later_start_knows_the_order_from_the_journal(self):
        rows = [{"event": "order", "native": {"type": "OrderSubmitted", "client_order_id": CID}},
                {"event": "entry_denied", "detail": "entry_hold_bar", "client_order_id": "x"}]
        self.assertTrue(live_records.unanswered(rows))
        rows.append({"event": "entry_denied", "detail": live_records.NEVER_ARRIVED, "client_order_id": CID})
        self.assertEqual((live_records.never_arrived(rows), live_records.unanswered(rows)), ({CID}, False))
        rows += [{"event": "order", "native": {"type": name, "client_order_id": CID}} for name in ("OrderPendingCancel", "OrderCancelRejected")]
        self.assertEqual(live_records.never_arrived(rows), {CID})
        rows.append({"event": "order", "native": {"type": "OrderFilled", "client_order_id": CID}})
        self.assertEqual(live_records.never_arrived(rows), set())


if __name__ == "__main__":
    unittest.main()
