"""Live on the loopback venue when its streams misbehave (the user stream drops, a closed kline arrives twice) and when
the price runs past a stop's limit."""

import time
import unittest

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


class PassedStopTests(unittest.TestCase):
    def test_a_triggered_stop_the_price_ran_past_leaves_the_position_uncovered_and_ends_the_run_flat(self):
        """#5482: rc7's adapter keeps the order ACCEPTED; only its venue ID changes."""
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.bar(SYMBOL, TERMS["price"], volume=8)
            run.wait(lambda: run.venue.open_algos(), what="the entry's limited stop")
            run.venue.bar(SYMBOL, "70000", high="70000", low="70000", open="70000", volume=1)
            run.wait(lambda: run.named("stopping"), timeout=240, what="the run stopping")
            self.assertEqual(run.named("stopping")[0]["reason"], "protection_missing")
            self.assertEqual(run.native("OrderTriggered"), [])
            run.wait_exit()
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
            self.assertEqual(run.venue.errors, [])


class DuplicateKlineTests(unittest.TestCase):
    def test_a_closed_kline_pushed_twice_reaches_the_source_once(self):
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.repeat_next_kline()
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.open_algos(), what="the entry's stop")
            settled = time.monotonic() + 20  # a second entry from the repeated kline would follow within seconds
            run.wait(lambda: run.named("entry_refused") or len(run.named("entry_verified")) > 1
                     or time.monotonic() > settled, what="a second entry or none")
            self.assertEqual(run.named("entry_refused"), [])
            self.assertEqual(len(run.named("entry_verified")), 1)


if __name__ == "__main__":
    unittest.main()
