"""Live on the loopback venue when Binance settles a delisted contract (#6394): the contract's position ends with
the settlement's own fill and the run goes on; any other close outside the run still ends it."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis

OTHER = "ETHUSDT"
LEAD_SECONDS = 200  # start to delisting time: the warm-up and the entry take up to three minutes


class SettlementTests(unittest.TestCase):
    def held(self, *symbols: str) -> Loopback:
        """A run holding a protected position in each of `symbols`, SYMBOL's delisting time just come."""
        run = self.enterContext(Loopback(wallet="1000", symbols=symbols))
        at = time.time() + LEAD_SECONDS
        run.venue.set_symbol(SYMBOL, delivery=int(at * 1000))
        run.start()
        run.ready()
        for symbol in symbols:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(symbols), what="each position's stop at the venue")
        self.assertLess(time.time(), at, "the run held its positions before the delisting time")
        run.wait(lambda: time.time() >= at, what="the delisting time")
        return run

    def settled(self, run: Loopback, price: str) -> None:
        [row] = run.wait(lambda: run.named("contract_settled"), 60, "the settlement confirmed")
        run.wait(lambda: run.native("PositionClosed"), 60, "the settlement booked")
        self.assertEqual((row["symbol"], row["cause"], row["side"], row["quantity"], row["price"]),
                         (SYMBOL, "settlement_autoclose-1", "SELL", "0.002", price))
        fills = [event for event in run.native("OrderFilled") if event["client_order_id"] == row["client_order_id"]]
        self.assertEqual(sum(float(event["last_qty"]) for event in fills), 0.002)
        self.assertEqual(row["commission"], ["0.07590012 USDT"])
        self.assertEqual({event["instrument_id"] for event in run.native("PositionClosed")}, {f"{SYMBOL}-PERP.BINANCE"})
        self.assertEqual((len(run.named("contract_settled")), run.named("stopping")), (1, []))

    def ends_clean(self, run: Loopback) -> None:
        run.stop()
        self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "clean_stop")
        self.assertEqual(run.venue.errors, [])

    def test_the_other_contracts_go_on(self):
        run = self.held(SYMBOL, OTHER)
        run.venue.settle(SYMBOL, "75900.123")
        self.settled(run, "75900.123")
        time.sleep(100)  # past the 90 seconds a position may be without its stop
        self.assertEqual(run.named("stopping"), [])
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER])
        for symbol in (SYMBOL, OTHER):  # a decision on each: denied on the settled one, sent on the other
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == 2, what="the other contract's next entry")
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER, OTHER])
        self.assertEqual(len(run.named("entry_denied")), 1)
        self.ends_clean(run)

    def test_a_stop_binance_leaves_in_place(self):
        run = self.held(SYMBOL)
        run.venue.settle(SYMBOL, "75900.123", cancel_stops=False)
        self.settled(run, "75900.123")
        run.wait(lambda: not run.venue.open_algos(), what="the source's cancel of the closed position's stop")
        self.ends_clean(run)

    def test_a_settlement_the_user_stream_lost(self):
        run = self.held(SYMBOL)
        run.venue.mute_user_streams()
        run.venue.settle(SYMBOL, "75900.123", cancel_stops=False)
        run.wait_event("contract_settled", timeout=60)
        run.venue.mute_user_streams(False)
        self.settled(run, "75900.123")
        run.wait(lambda: not run.venue.open_algos(), what="the source's cancel of the closed position's stop")
        self.ends_clean(run)

    def test_an_order_in_flight_at_the_settlement(self):
        """Binance refuses it. The refused order ends the run, as any does, before the settlement is booked."""
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER)))
        at = (time.time() + LEAD_SECONDS) // 60 * 60 + 72  # 12 seconds after a bar's close: its order is sent before
        run.venue.set_symbol(SYMBOL, delivery=int(at * 1000))
        run.start()
        run.ready()
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), what="the position's stop at the venue")
        self.assertLess(time.time(), at - 40, "the run held its position before the delisting time")
        run.wait(lambda: time.time() >= at - 40, what="the last bar before the delisting time")
        run.venue.hang("POST", "/fapi/v1/order", 20)
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: time.time() >= at, what="the delisting time")
        run.venue.settle(SYMBOL, "75900.123")
        self.assertEqual(run.wait_event("stopping", timeout=60)["reason"], "native_order_failure")
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
        self.assertEqual([(row["native"], row["venue"]) for row in run.named("venue_closed")], [("0.002", "0")])

    def refused(self, recorded: int = 0, **settlement) -> None:
        """A close not proven to be a settlement rc7 books whole ends the run as before: its position stays without its stop."""
        run = self.held(SYMBOL, OTHER)
        run.venue.settle(SYMBOL, "75900.123", **settlement)
        run.wait_event("protection_missing", timeout=130)
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(len(run.named("contract_settled")), recorded)
        self.assertEqual({event["instrument_id"] for event in run.native("PositionClosed")}, {f"{OTHER}-PERP.BINANCE"})
        self.assertEqual(run.venue.position(OTHER, "LONG"), 0)

    def test_a_liquidation_ends_the_run(self):
        self.refused(client_id="autoclose-1")

    def test_a_deleveraging_ends_the_run(self):
        self.refused(client_id="adl_autoclose-1")

    def test_a_close_by_hand_ends_the_run(self):
        self.refused(client_id="web_manual")

    def test_a_settlement_of_several_trades_ends_the_run(self):
        self.refused(recorded=1, trades=2)  # rc7 would book the first alone

    def test_a_settlement_of_a_contract_that_trades_ends_the_run(self):
        self.refused(status="TRADING")


@needs_redis
class SettledWhileDownTests(unittest.TestCase):
    """The settlement happens while no process of the run hears it. rc7 cannot book it at the next start, which loads
    no contract that is not TRADING: it is recorded, and nothing is closed at market."""

    def restarted(self, *held: str) -> Loopback:
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER)))
        run.start()
        run.ready()
        for symbol in held:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(held), what="each position's stop at the venue")
        run.interrupt()
        self.assertEqual(run.wait_exit(), 3)
        run.venue.set_symbol(SYMBOL, delivery=time.time_ns() // 1_000_000)
        run.venue.settle(SYMBOL, "75900.123")
        time.sleep(6)  # its order counts once it is five seconds old
        run.start()
        [row] = run.wait(lambda: run.named("contract_settled"), 120, "the settlement recorded")
        self.assertEqual((row["symbol"], row["cause"], row["price"], row["commission"]),
                         (SYMBOL, "settlement_autoclose-1", "75900.123", ["0.07590012 USDT"]))
        return run

    def ends_flat(self, run: Loopback) -> None:
        self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
        self.assertEqual((len(run.named("venue_flat")), run.named("unresolved"), run.venue.errors), (1, [], []))

    def test_the_only_position(self):
        self.ends_flat(self.restarted(SYMBOL))

    def test_beside_a_position_that_is_held(self):
        run = self.restarted(SYMBOL, OTHER)
        time.sleep(100)  # past the 90 seconds a position may be without its stop
        self.assertEqual([row["reason"] for row in run.named("stopping")], ["interrupted"])
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER])
        run.venue.trade_at(OTHER, "74000")
        self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "held_flat")
        run.start()
        self.ends_flat(run)


if __name__ == "__main__":
    unittest.main()
