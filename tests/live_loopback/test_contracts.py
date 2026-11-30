"""Live on the loopback venue with six contracts at once, as production runs them (issue #3786): each contract's
instance trades and protects its own leg, a user stream drop and a stop filled meanwhile touch only their own
contract, a stop ends every contract flat, and a start again holds all six legs until their own stops have
filled."""

from decimal import Decimal
import unittest

from tests.live_loopback.harness import TERMS, Loopback, needs_redis

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT")


class ContractsTests(unittest.TestCase):
    def entered(self, run) -> None:
        """Warm up, then one entry on every contract in the same minute; returns once each has its stop."""
        run.start()
        run.ready()
        for symbol in SYMBOLS:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(SYMBOLS), what="a stop on every contract")
        self.assertEqual(self.legs(run), {symbol: Decimal("0.002") for symbol in SYMBOLS})
        self.assertEqual(sorted(algo.symbol for algo in run.venue.open_algos()), sorted(SYMBOLS))

    def legs(self, run) -> dict[str, Decimal]:
        return {symbol: run.venue.position(symbol, "LONG") for symbol in SYMBOLS}

    def stopped_flat(self, run) -> None:
        run.stop()
        self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "clean_stop")
        self.assertEqual((self.legs(run), run.venue.open_algos(), run.venue.open_orders()),
                         ({symbol: Decimal(0) for symbol in SYMBOLS}, [], []))
        self.assertEqual((run.named("unresolved"), run.named("entry_refused"), run.venue.errors), ([], [], []))

    def test_a_stream_drop_and_a_stop_filled_meanwhile_touch_only_their_own_contract(self):
        with Loopback(wallet="1000", symbols=SYMBOLS) as run:
            self.entered(run)
            run.venue.drop_user_streams()
            run.wait(lambda: run.named("entries_closed"), what="entries closed")
            run.venue.bar("ETHUSDT", "75000", low="74000")  # ETH's stop triggers at the venue, unheard
            for symbol in SYMBOLS:
                if symbol != "ETHUSDT":
                    run.venue.bar(symbol, TERMS["price"])
            run.wait(lambda: run.named("entries_opened"), what="entries opened again")
            run.wait(lambda: run.native("PositionClosed"), what="ETH's stop fill in the native cache")
            self.assertEqual(self.legs(run), {symbol: Decimal(0 if symbol == "ETHUSDT" else "0.002")
                                              for symbol in SYMBOLS})
            self.assertEqual(sorted(algo.symbol for algo in run.venue.open_algos()),
                             sorted(symbol for symbol in SYMBOLS if symbol != "ETHUSDT"))
            self.stopped_flat(run)

    @needs_redis
    def test_a_start_again_holds_every_contract_until_the_last_stop_has_filled(self):
        with Loopback(wallet="1000", symbols=SYMBOLS) as run:
            self.entered(run)
            stops = sorted(algo.algo_id for algo in run.venue.open_algos())
            warmed = len(run.named("warmup"))  # one per contract
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3)  # interrupted
            posted = (run.venue.requested("POST", "/fapi/v1/order"), run.venue.requested("POST", "/fapi/v1/algoOrder"))
            run.start()  # six open legs: the start holds, with no source
            run.wait_event("held_covered", holding=len(SYMBOLS))
            self.assertEqual(sorted(algo.algo_id for algo in run.venue.open_algos()), stops)
            last = SYMBOLS[-1]
            for symbol in SYMBOLS[:-1]:
                run.venue.trade_at(symbol, "74000")  # five stops fill at the venue
            run.wait_event("held_covered", holding=1)
            self.assertEqual(self.legs(run), {symbol: Decimal("0.002" if symbol == last else 0) for symbol in SYMBOLS})
            self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [last])
            run.venue.trade_at(last, "74000")
            self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
            self.assertEqual((len(run.named("venue_flat_while_held")), run.events()[-1]["event"]), (1, "held_flat"))
            self.assertEqual((run.venue.requested("POST", "/fapi/v1/order"),
                              run.venue.requested("POST", "/fapi/v1/algoOrder")), posted)  # the hold sent nothing
            self.assertEqual((len(run.named("warmup")), run.named("unresolved"), run.venue.errors), (warmed, [], []))


if __name__ == "__main__":
    unittest.main()
