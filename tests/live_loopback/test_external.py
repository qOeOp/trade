"""Live on the loopback venue when the leg is closed by a fill that is not the run's own (doctor 20261114-25)."""

import time
import unittest

from tests.live_loopback.clock import window
from tests.live_loopback.harness import SYMBOL, Loopback


class ExternalCloseTests(unittest.TestCase):
    def test_a_stop_after_the_leg_was_closed_outside_the_run_leaves_the_venue_clean(self):
        for client_id in ("web_manual", "autoclose-loopback"):  # a manual close; a liquidation
            with self.subTest(client_id=client_id), Loopback() as run:
                run.start()
                run.enter()
                run.venue.external_fill(SYMBOL, "SELL", "LONG", "0.002", client_id=client_id)
                time.sleep(window(5))
                run.stop()
                run.wait_exit(180)
                self.assertEqual(run.named("unresolved"), [])
                self.assertEqual((run.venue.position(SYMBOL, "LONG"), run.venue.open_algos()), (0, []))
                self.assertEqual([found for found in run.venue.requests if found[2] >= 400], [])

    def test_a_stop_after_the_exchange_stop_filled_unheard_ends_flat(self):
        with Loopback() as run:
            run.start()
            run.enter()
            run.venue.mute_user_streams()  # the stream stays open and says nothing; the cache still holds the stop
            run.venue.bar(SYMBOL, "75000", low="74000")
            run.wait(lambda: run.venue.position(SYMBOL, "LONG") == 0, what="the stop filled at the venue")
            run.stop()
            self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
            self.assertEqual((run.events()[-1]["event"], run.named("unresolved")), ("venue_flat", []))
            self.assertEqual([found for found in run.venue.requests if found[0] in ("POST", "DELETE")
                              and found[1] != "/fapi/v1/listenKey" and found[2] >= 400], [])

    def test_the_answer_of_a_stops_slow_read_still_shows_that_the_leg_is_gone(self):
        """#6580: the closes no longer wait for it, and the one Binance rejects for the missing leg settles by it."""
        with Loopback() as run:
            run.start()
            run.enter()
            run.venue.mute_user_streams()
            run.venue.bar(SYMBOL, "75000", low="74000")
            run.wait(lambda: run.venue.position(SYMBOL, "LONG") == 0, what="the stop filled at the venue")
            for path in ("/fapi/v1/accountConfig", "/fapi/v1/openAlgoOrders", "/fapi/v1/openOrders"):
                run.venue.hang("GET", path, 5, times=1000)
            run.stop()
            run.wait_exit(180)
            self.assertEqual((run.events()[-1]["event"], run.named("unresolved")), ("venue_flat", []))


if __name__ == "__main__":
    unittest.main()
