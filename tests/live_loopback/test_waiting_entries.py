"""An entry that waits for its account read past the source's next bar, on the loopback venue (#6597)."""

import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
SLOW = ("/fapi/v2/account", "/fapi/v1/accountConfig", "/fapi/v1/openAlgoOrders", "/fapi/v1/openOrders", "/fapi/v3/positionRisk")
# Command 2 as a source that enters only while the native cache shows it nothing on its contract.
FLAT_ONLY = SOURCE.replace("        if code in (2, 4, 6, 7, 8):\n", '''        which = dict(instrument_id=self.iid)
        if code == 2 and (self.cache.positions_open(**which) or self.cache.orders_open(**which) or self.cache.orders_inflight(**which)):
            return
        if code in (2, 4, 6, 7, 8):
''')


class WaitingEntryTests(unittest.TestCase):
    def test_a_contract_whose_entry_still_waits_is_not_entered_again_and_another_closes(self):
        with Loopback(wallet="1000", symbols=SYMBOLS, source=FLAT_ONLY) as run:
            answer = run.venue.answer

            def late(method, path, params):
                if path in SLOW and entering:
                    time.sleep(5)  # 25 of the 30 seconds a read may take: the third entry waits past the next bar
                return answer(method, path, params)
            entering, run.venue.answer = [], late
            run.start()
            run.ready()
            entering.append(True)
            for symbol in SYMBOLS:
                run.venue.bar(symbol, TERMS["price"], volume=2)
                run.venue.bar(symbol, TERMS["price"], volume=3 if symbol == SYMBOLS[0] else 2)
            run.wait(lambda: run.venue.position(SYMBOLS[0], "LONG"), timeout=120, what="the first contract's entry")
            run.wait(lambda: not run.venue.position(SYMBOLS[0], "LONG"), timeout=90, what="the first contract's close")
            self.assertEqual(run.venue.position(SYMBOLS[-1], "LONG"), 0)  # the close did not wait for its entry
            run.wait(lambda: run.venue.position(SYMBOLS[-1], "LONG"), timeout=90, what="the entry that waited")
            time.sleep(30)  # a second one would have been sent
            self.assertEqual([str(run.venue.position(symbol, "LONG")) for symbol in SYMBOLS[1:]], ["0.002", "0.002"])
            self.assertEqual({row["detail"] for row in run.named("entry_denied")}, {"entry_while_another_waits"})
            self.assertEqual(run.named("stopping"), [])
            entering.clear()
            run.stop()
            self.assertEqual(run.wait_exit(120), 0)


if __name__ == "__main__":
    unittest.main()
