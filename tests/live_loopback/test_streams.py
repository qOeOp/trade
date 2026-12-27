"""Live on the loopback venue when its streams misbehave (the user stream drops, a closed kline arrives twice)."""

import time
import unittest

from tests.live_loopback.clock import window
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback


class UserStreamTests(unittest.TestCase):
    def test_a_dropped_user_stream_closes_entries_and_a_stop_filled_meanwhile_is_taken_up(self):
        with Loopback() as run:
            run.start()
            run.enter()
            run.venue.drop_user_streams()
            run.wait(lambda: run.named("entries_closed"), what="entries closed")
            run.venue.bar(SYMBOL, "75000", low="74000")  # the stop triggers at the venue
            run.wait(lambda: run.named("entries_opened"), what="entries opened again")
            run.wait(lambda: run.native("PositionClosed"), what="the stop's fill in the native cache")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
            run.stop()
            self.assertEqual(run.wait_exit(), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")

    def test_a_stop_filled_unheard_on_one_contract_does_not_close_the_position_of_another(self):
        """The native position check may drop that fill, so the cache goes on holding a leg closed at Binance."""
        other = "ETHUSDT"
        with Loopback(wallet="1000", symbols=(SYMBOL, other)) as run:
            run.start()
            run.ready()
            for symbol in (SYMBOL, other):
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == 2, what="both stops")
            time.sleep(3)
            with run.venue.lock:
                run.venue.drop_user_streams()
                run.venue.trade_at(other, "74000")
            time.sleep(150)  # past two comparisons and the 90 seconds without a stop
            self.assertEqual(run.named("stopping"), [])
            self.assertEqual((run.venue.position(SYMBOL, "LONG") > 0, run.venue.position(other, "LONG")), (True, 0))

    def test_a_stop_filled_unheard_leaves_the_other_position_of_its_contract_open(self):
        """Binance then holds what the second position's stop covers, while the cache holds both."""
        with Loopback(wallet="1000") as run:
            run.start()
            run.ready()
            for count, price in enumerate(("76000", "75800"), 1):
                run.venue.bar(SYMBOL, price, volume=2)
                run.wait(lambda: len(run.venue.open_algos()) == count, what=f"stop {count}")
            time.sleep(3)
            both = run.venue.position(SYMBOL, "LONG")
            with run.venue.lock:
                run.venue.drop_user_streams()
                run.venue.trade_at(SYMBOL, "75100")  # between the two stops
            time.sleep(150)
            self.assertEqual(run.named("stopping"), [])
            self.assertEqual((run.venue.position(SYMBOL, "LONG") * 2, len(run.venue.open_algos())), (both, 1))

    def test_a_stop_canceled_while_the_user_stream_was_down_is_missed_and_the_run_closes_its_position(self):
        """#6603: the native cache kept the stop as accepted, so the position went on without one; also when Binance no
        longer knows the order, and when a part of the leg was closed outside the run meanwhile."""
        for name in ("heard when asked", "no longer known", "a part closed outside"):
            with self.subTest(name), Loopback() as run:
                run.start()
                run.enter()
                with run.venue.lock:
                    run.venue.drop_user_streams()
                    [stop] = run.venue.open_algos()
                    stop.status = "CANCELED"  # its ALGO_UPDATE goes to nobody
                    if name == "no longer known":
                        run.venue.fail("GET", "/fapi/v1/algoOrder", 400, {"code": -2013, "msg": "Order does not exist."},
                                       times=1000)
                    elif name == "a part closed outside":
                        run.venue.external_fill(SYMBOL, "SELL", "LONG", "0.001")
                run.wait_event("stopping", 240, reason="protection_missing")
                run.wait_exit(120)
                self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)


class DuplicateKlineTests(unittest.TestCase):
    def test_a_closed_kline_pushed_twice_reaches_the_source_once(self):
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.repeat_next_kline()
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.open_algos(), what="the entry's stop")
            settled = time.monotonic() + window(20)  # a second entry from the repeated kline would follow within seconds
            run.wait(lambda: run.named("entry_refused") or len(run.named("entry_verified")) > 1
                     or time.monotonic() > settled, what="a second entry or none")
            self.assertEqual(run.named("entry_refused"), [])
            self.assertEqual(len(run.named("entry_verified")), 1)


if __name__ == "__main__":
    unittest.main()
