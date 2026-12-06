"""An entry on each of twelve contracts in the minute a warm-up spent its half of Binance's minute (#4682, #4713):
the entries' account reads pass 2 400 a minute, so the later ones wait for room. Their 30 s count from their first
read, so every entry is checked and sent, and the run goes on."""

import unittest

from tests.live_loopback.harness import TERMS, Loopback

SYMBOLS = tuple(f"{name}USDT" for name in ("BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "DOT",
                                          "LTC", "TRX"))


class PacedBurstTests(unittest.TestCase):
    def test_twelve_entries_beside_a_spent_warm_up_wait_for_room_and_are_all_sent(self):
        with Loopback(wallet="2000", symbols=SYMBOLS) as run:
            run.start()
            run.ready()
            run.spend_warm_up()
            for symbol in SYMBOLS:
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == len(SYMBOLS) or run.named("entry_refused"), timeout=240,
                     what="a stop on every contract")
            self.assertEqual([row["code"] for row in run.named("entry_refused")], [])  # was LIVE_OBSERVATION_STALE
            self.assertEqual(len(run.named("entry_verified")), len(SYMBOLS))
            self.assertEqual((run.named("unresolved"), run.venue.errors), ([], []))
            run.stop()
            self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
            self.assertEqual(run.events()[-1]["event"], "clean_stop")


if __name__ == "__main__":
    unittest.main()
