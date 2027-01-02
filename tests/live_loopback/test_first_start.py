"""Live on the loopback venue: a run's first start that cannot connect to Binance's market streams (#7165)."""
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.test_settlement import ends_clean


class FirstStartTests(unittest.TestCase):
    def refused(self) -> Loopback:
        """A run whose first start ended so, with the market's connections accepted from here on."""
        run = self.enterContext(Loopback(wallet="1000"))
        whole = run.venue._upgrade

        def refuse(handler, parts):
            if "listenKey" in parts.query:  # the user stream's
                return whole(handler, parts)
            handler.close_connection = True
        run.venue._upgrade = refuse
        run.start()
        self.assertEqual(run.wait_exit(150), 3, run.log()[-3000:])
        run.venue._upgrade = whole
        return run

    def test_it_sends_nothing_and_is_given_back(self):
        run = self.refused()
        self.assertEqual((run.events()[-1]["event"], run.named("unresolved"), run.named("warmup")), ("interrupted", [], []))
        for method, path in (("POST", "/fapi/v1/order"), ("POST", "/fapi/v1/algoOrder"), ("DELETE", "/fapi/v1/allOpenOrders")):
            self.assertEqual(run.venue.requested(method, path), 0)
        self.assertEqual(run.venue.errors, [])

    @needs_redis
    def test_the_next_start_trades(self):
        run = self.refused()
        run.start()
        run.ready()
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), 150, "an entry's stop")
        [resumed] = run.named("resuming")
        self.assertFalse(resumed["held"])
        ends_clean(self, run)


if __name__ == "__main__":
    unittest.main()
