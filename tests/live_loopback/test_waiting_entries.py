"""An entry that waits for its account read past the source's next bar, on the loopback venue (#6597)."""

import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE, one_by_one

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
SLOW = ("/fapi/v2/account", "/fapi/v1/accountConfig", "/fapi/v1/openAlgoOrders", "/fapi/v1/openOrders", "/fapi/v3/positionRisk")
# Command 2 as a source that enters only while the native cache shows it nothing on its contract.
FLAT_ONLY = SOURCE.replace("        if code in (2, 4, 6, 7, 8):\n", '''        which = dict(instrument_id=self.iid)
        if code == 2 and (self.cache.positions_open(**which) or self.cache.orders_open(**which) or self.cache.orders_inflight(**which)):
            return
        if code in (2, 4, 6, 7, 8):
''')


def slow(run, seconds) -> list:
    """Each of an account read's reads takes `seconds` once the list this returns holds something."""
    answer, on = run.venue.answer, []

    def late(method, path, params):
        if path in SLOW and on:
            time.sleep(seconds)
        return answer(method, path, params)
    run.venue.answer = late
    return on


class WaitingEntryTests(unittest.TestCase):
    def test_a_contract_whose_entry_still_waits_is_not_entered_again_and_another_closes(self):
        # The first contract's entry goes first; which of the other two follows is the timers' choice.
        source = one_by_one(FLAT_ONLY).replace("+ 10**6,", "+ (1 if str(self.iid).startswith('BTC') else 2) * 10**8,")
        self.assertIn("10**8", source)
        with Loopback(wallet="1000", symbols=SYMBOLS, source=source) as run:
            entering = slow(run, 5)  # 25 of the 30 seconds a read may take: the third entry waits past the next bar
            run.start()
            run.opens()
            entering.append(True)
            for symbol in SYMBOLS:
                run.venue.bar(symbol, TERMS["price"], volume=2)
                run.venue.bar(symbol, TERMS["price"], volume=3 if symbol == SYMBOLS[0] else 2)
            run.wait(lambda: run.venue.position(SYMBOLS[0], "LONG"), timeout=120, what="the first contract's entry")
            run.wait(lambda: not run.venue.position(SYMBOLS[0], "LONG"), timeout=90, what="the first contract's close")
            held = lambda: [symbol for symbol in SYMBOLS[1:] if run.venue.position(symbol, "LONG")]  # noqa: E731
            self.assertEqual(len(held()), 1)  # the close did not wait for the other's entry
            run.wait(lambda: len(held()) == 2, timeout=90, what="the entry that waited")
            time.sleep(30)  # a second one would have been sent
            self.assertEqual([str(run.venue.position(symbol, "LONG")) for symbol in SYMBOLS[1:]], ["0.002", "0.002"])
            self.assertEqual({row["detail"] for row in run.named("entry_denied")}, {"entry_while_another_waits"})
            self.assertEqual(run.named("stopping"), [])
            entering.clear()
            run.stop()
            self.assertEqual(run.wait_exit(120), 0)

    def test_gtd_entries_that_lapse_behind_others_are_denied_alone_and_the_position_stays(self):
        """#6750: each asks for Binance's shortest life, about 605 seconds, and the reads before it spend that."""
        symbols = (*SYMBOLS, "BNBUSDT", "XRPUSDT")
        with Loopback(wallet="1000", symbols=symbols) as run:
            entering = slow(run, 0.4)
            run.start()
            run.ready()
            run.venue.bar(symbols[0], TERMS["price"], volume=2)
            run.wait(lambda: run.venue.position(symbols[0], "LONG") and run.venue.open_algos(), what="a position and its stop")
            entering.append(True)
            for symbol in symbols[1:]:
                run.venue.bar(symbol, TERMS["price"], volume=7)
            run.wait(lambda: len(run.named("entry_denied")) + len(run.venue.open_orders()) == 4 or run.named("stopping"), 120,
                     "every entry's end")
            self.assertEqual({row["detail"] for row in run.named("entry_denied")}, {"entry_hold_expired"})
            self.assertEqual((run.named("stopping"), run.named("entry_refused")), ([], []))
            self.assertEqual((str(run.venue.position(symbols[0], "LONG")), len(run.venue.open_algos())), ("0.002", 1))
            entering.clear()
            run.stop()
            self.assertEqual(run.wait_exit(120), 0)

    def test_two_bars_handed_at_once_enter_once(self):
        """The 5-minute kline comes just before the next minute does: the minute it closes with waits for it."""
        both = FLAT_ONLY.replace("class Probe(Strategy):\n", 'class Probe(Strategy):\n    WARMUP = {"5-MINUTE": 3}\n').replace(
            "        self.subscribe_bars(self.bar_type)\n", '''        self.subscribe_bars(self.bar_type)
        self.subscribe_bars(type(self.bar_type).from_str(str(self.bar_type).replace("1-MINUTE", "5-MINUTE")))
''')
        with Loopback(wallet="1000", source=both) as run:
            entering = slow(run, 1)  # else the first entry may be sent before the second bar
            run.start()
            run.ready()
            entering.append(True)
            run.venue.withhold(SYMBOLS[0], "5m", 59)
            run.venue.fail("GET", "/fapi/v1/klines", 503, times=9)  # else it is read 15 s after its close (engine.live_refetch)
            minute = int(time.time()) // 60 + 1  # the first planned bar's close; the five minutes' is a multiple of 5
            for _ in range(-minute % 5):
                run.venue.bar(SYMBOLS[0], TERMS["price"])
            for _ in range(2):
                run.venue.bar(SYMBOLS[0], TERMS["price"], volume=2)
            run.wait(lambda: run.venue.position(SYMBOLS[0], "LONG"), timeout=420, what="the entry")
            time.sleep(10)
            self.assertEqual(str(run.venue.position(SYMBOLS[0], "LONG")), "0.002")
            self.assertEqual([row["detail"] for row in run.named("entry_denied")], ["entry_while_another_waits"])
            self.assertEqual(run.named("stopping"), [])


if __name__ == "__main__":
    unittest.main()
