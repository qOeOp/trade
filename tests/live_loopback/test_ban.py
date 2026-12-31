"""Live on the loopback venue when Binance bans the IP: a 418, or a 429 whose Retry-After is over the retry limit
(#3995). Binance lengthens a ban for an IP that keeps sending, so no product read goes out before the ban's end."""

import unittest

from tests.live_loopback.harness import SYMBOL, Loopback


class BanTests(unittest.TestCase):
    def test_no_product_read_is_sent_until_the_ban_ends_and_the_unread_brake_still_stops_the_run(self):
        for status in (418, 429):
            with self.subTest(status=status), Loopback() as run:
                run.start()
                run.enter()
                # Every signed read of the product takes the venue's time first; Nautilus does not read it.
                run.venue.fail("GET", "/fapi/v1/time", status, {"code": -1003, "msg": "Way too many requests."},
                               times=10_000, headers={"Retry-After": "3600"})
                run.wait(lambda: run.named("stopping"), timeout=150, what="the run stopping")
                self.assertEqual(run.named("stopping")[0]["reason"], "drawdown_unverified")
                # The STOP path's read is held and the run closes from the native cache (engine.live_lifecycle
                # venue_held); the read after the closes that releases a run is held too, so it is refused, not clean.
                self.assertEqual(run.wait_exit(), 2)
                self.assertIn("LIVE_ACCOUNT_UNAVAILABLE", run.log())
                self.assertEqual(run.named("clean_stop"), [])
                # The first read that met the ban, and none after it.
                banned = [found for found in run.venue.requests if found[2] == status]
                self.assertEqual(len(banned), 1, run.venue.requests[-20:])
                self.assertEqual((run.venue.position(SYMBOL, "LONG"), run.venue.open_algos()), (0, []))

    def test_a_run_holding_nothing_hands_its_start_back_instead_of_reconciling_through_the_ban(self):
        """#4039: rc7 reconciles open orders through a ban (every 10 s: 41 requests in 180 s on a flat run)."""
        with Loopback() as run:
            run.start()
            run.ready()
            # A ban refuses the whole IP, so also the deletion of the listen key on Nautilus's way out (#6769).
            for method, path in (("GET", "/fapi/v1/time"), ("GET", "/fapi/v1/openOrders"),
                                 ("GET", "/fapi/v1/openAlgoOrders"), ("GET", "/fapi/v2/positionRisk"),
                                 ("GET", "/fapi/v2/account"), ("DELETE", "/fapi/v1/listenKey")):
                run.venue.fail(method, path, 418, {"code": -1003, "msg": "Way too many requests."}, times=10_000,
                               headers={"Retry-After": "3600"})
            start = len(run.venue.requests)
            self.assertEqual(run.wait_exit(60), 3)  # INTERRUPTED: the run is not over, the control starts it again
            self.assertEqual(run.events()[-1]["event"], "interrupted")
            self.assertEqual(run.named("unresolved"), [])
            self.assertLessEqual(sum(found[2] == 418 for found in run.venue.requests[start:]), 8)


if __name__ == "__main__":
    unittest.main()
