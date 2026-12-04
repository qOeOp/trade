"""A Live run end to end through the rc7 Binance adapter on the loopback venue: entry, its exchange stop, exit, stop."""

from decimal import Decimal
import json
import unittest

from tests.live_loopback.harness import SYMBOL, Loopback


class RoundTripTests(unittest.TestCase):
    def test_an_entry_gets_its_algo_stop_on_the_hedge_leg_and_a_stop_ends_flat_and_clean(self):
        with Loopback() as run:
            run.start()
            run.enter()
            [stop] = run.venue.open_algos()
            # Hedge mode: the adapter names the leg and sends no reduceOnly; the stop is an Algo Service order.
            self.assertEqual((stop.type, stop.side, stop.position_side, stop.reduce_only),
                             ("STOP_MARKET", "SELL", "LONG", False))
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), Decimal("0.002"))
            run.venue.bar(SYMBOL, "76100", volume=3)  # the probe closes and cancels its stop
            run.wait(lambda: run.venue.position(SYMBOL, "LONG") == 0 and not run.venue.open_algos(),
                     what="flat with no stop left")
            run.stop()
            self.assertEqual(run.wait_exit(), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")
            self.assertEqual([found for found in run.venue.requests if found[2] >= 400], [])  # every signature held
            self.assertEqual(run.venue.errors, [])

    def test_a_stop_before_the_start_is_verified_ends_a_flat_run_clean(self):
        # The duration lapses at the Observer's first tick, before its connected read is verified; a STOP right after
        # arming lands before the node is built or while that read is pending. Neither sent anything (#4136).
        for stop in ("duration", "requested"):
            with self.subTest(stop=stop), Loopback() as run:
                if stop == "duration":
                    run.manifest["config"]["duration_seconds"] = 1
                    (run.root / "manifest.json").write_text(json.dumps(run.manifest))
                run.start()
                if stop == "requested":
                    run.wait(lambda: (run.output / "armed.json").exists(), what="the arming")
                    run.stop()
                self.assertEqual(run.wait_exit(), 0, run.log()[-3000:])
                self.assertEqual([row["event"] for row in run.events() if row["event"] in (
                    "stopping", "started", "clean_stop", "unresolved")], ["stopping", "started", "clean_stop"])
                self.assertEqual(run.named("stopping")[0]["reason"], stop)
                self.assertEqual([found for found in run.venue.requests if found[1] == "/fapi/v1/order"], [])


if __name__ == "__main__":
    unittest.main()
