"""Entries on eight contracts that fill in parts while the next entries' account reads run, on the loopback venue (#6599)."""

from decimal import Decimal
import math
import threading
import time
import unittest

from engine import rest_pace
from engine.live_commands import ENTRY_READS
from engine.live_venue import BinanceReadOnly, Credentials
from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

SYMBOLS = tuple(f"C{number:02d}USDT" for number in range(8))
# The longest the entries take: up to a minute to the bar's close, then a minute for every minute's room of account reads
# (engine.rest_pace; an entry's reads the clock too, and Nautilus's account is refreshed beside it), each entry all of its
# reads. Most take two or three, so a run that works needs about half (#6673).
READ_WEIGHT = BinanceReadOnly(Credentials("", "")).weight(list(SYMBOLS)) + 3 + rest_pace.weight("/fapi/v2/account", False)
WHOLE_SECONDS = 60 + 60 * math.ceil(len(SYMBOLS) * ENTRY_READS / (rest_pace.ACCOUNT_WEIGHT_PER_MINUTE // READ_WEIGHT))
# An account read's reads after its positions: their time is when a fill leaves the read behind the native cache. Together they
# take longer than one part of a fill is from the next, so a read of a contract still filling always meets one.
AFTER_POSITIONS = ("/fapi/v1/exchangeInfo", "/fapi/v1/symbolConfig", "/fapi/v1/premiumIndex")
# Command 2 with its stop sent once the entry has filled whole: an exit fits what its position holds.
PARTS = SOURCE.replace('Quantity.from_str("0.002")', 'Quantity.from_str("0.005")').replace(
    "    def on_position_opened(self, event):\n        position = self.cache.position(event.position_id)\n", '''    def on_position_changed(self, event):
        position = self.cache.position(event.position_id)
        if position.quantity != Quantity.from_str("0.005") or self.cache.orders_open(instrument_id=self.iid, side=OrderSide.SELL):
            return
''')


class FillingEntryTests(unittest.TestCase):
    def enter(self, run, apart: float, extra=lambda rows: None) -> None:
        """Every contract enters on one bar; each entry fills in five parts, `apart` seconds from each other."""
        answer = run.venue.answer

        def answered(method, path, params):
            time.sleep(0.4 * apart if path in AFTER_POSITIONS else 0.05)
            status, body = answer(method, path, params)
            if path == "/fapi/v3/positionRisk":
                extra(body)
            return status, body

        def part(order_id, price):
            with run.venue.lock:
                order = run.venue.orders[order_id]
                if order.status in ("NEW", "PARTIALLY_FILLED"):
                    run.venue._fill(order, min(price, order.price), maker=False, part=Decimal("0.001"))
                    if order.status == "PARTIALLY_FILLED":
                        threading.Timer(apart, part, (order_id, price)).start()
        run.start()
        run.ready()
        run.venue.answer, whole = answered, run.venue._fill_later
        run.venue._fill_later = lambda order_id, price: (whole if run.venue.orders[order_id].reduce_only else part)(order_id, price)
        for symbol in SYMBOLS:
            run.venue.bar(symbol, TERMS["price"], volume=2)

    def test_contracts_still_filling_do_not_end_the_run(self):
        with Loopback(wallet="5000", symbols=SYMBOLS, source=PARTS) as run:
            self.enter(run, 1.5)
            run.wait(lambda: run.named("stopping") or all(run.venue.position(symbol, "LONG") == Decimal("0.005")
                                                          for symbol in SYMBOLS), timeout=WHOLE_SECONDS, what="every entry, whole")
            self.assertEqual(run.named("stopping"), [])
            self.assertTrue(run.named("entry_reread"))  # reads met entries still filling
            run.stop()
            self.assertEqual(run.wait_exit(200), 0)

    def test_a_difference_that_lasts_ends_the_run_while_others_fill(self):
        """Binance shows a position on the last contract the run does not have, from the first fill on."""
        with Loopback(wallet="5000", symbols=SYMBOLS, source=PARTS) as run:
            def held(rows):
                if run.venue.position(SYMBOLS[0], "LONG"):
                    for row in rows:
                        if (row["symbol"], row["positionSide"]) == (SYMBOLS[-1], "LONG"):
                            row["positionAmt"] = "0.001"
            self.enter(run, 1.5, held)
            run.wait_event("stopping", 120, reason="entry_admission_failed")
            [refused, *_] = run.named("entry_refused")
            self.assertEqual(refused["code"], "LIVE_CONNECTION_UNVERIFIED")
            self.assertLessEqual(len(run.named("entry_reread")), 3)
            self.assertEqual(run.venue.position(SYMBOLS[-1], "LONG"), 0)  # its entry was not sent


if __name__ == "__main__":
    unittest.main()
