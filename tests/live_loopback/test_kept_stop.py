"""Live on the loopback venue: research-round's kept_stop.py while an entry fills in parts faster than a stop's round trip (#6915)."""

from decimal import Decimal
from pathlib import Path
import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

TEMPLATES = Path(__file__).resolve().parents[2] / ".agents/skills/research-round/templates"
PARTS = {"C00USDT": 1, "C01USDT": 2, "C02USDT": 3, "C03USDT": 5, "C04USDT": 10, "C05USDT": 2}
REFUSED = "C05USDT"  # the first cancel of its stop
PART = Decimal("0.001")
HANDLERS = '''    def keep(self, event):
        self.keep_stop(self.cache.position_id(event.client_order_id))

    on_order_accepted = keep

    def on_order_canceled(self, event):
        if event.client_order_id in self.stop_cancels:
            self.stop_cancels.discard(event.client_order_id)
            self.keep(event)

    def on_order_cancel_rejected(self, event):
        self.stop_cancels.discard(event.client_order_id)

    def on_position_opened(self, event):
        self.keep_stop(event.position_id)

    on_position_changed = on_position_opened

    def submit_stop(self, position):
'''


def keeping_source() -> str:
    """The probe with both templates in it, as a strategy source copies them."""
    source = "\n\n".join((TEMPLATES / name).read_text(encoding="utf-8") for name in ("passed_stop.py", "kept_stop.py")) + "\n\n" + SOURCE
    for old, new in (("class Probe(Strategy):", "class Probe(KeptStop, PassedStop, Strategy):"),
                     ("        self.iid = instrument_id\n", "        self.iid = self.instrument_id = instrument_id\n        self.stop_cancels, self.stop_replaced = set(), {}\n"),
                     ("    def on_position_opened(self, event):\n        position = self.cache.position(event.position_id)\n", HANDLERS),
                     ('OrderSide.BUY, Quantity.from_str("0.002"),\n                                             Price',
                      'OrderSide.BUY, Quantity.from_str(SIZES[str(self.iid)[:7]]),\n                                             Price'),
                     ("    def on_bar(self, bar):\n", "    def on_bar(self, bar):\n"
                      "        for position in self.cache.positions_open(instrument_id=self.iid):\n            self.keep_stop(position.id)\n")):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    return source + f"\n\nSIZES = {({symbol: str(PART * parts) for symbol, parts in PARTS.items()})!r}\n"


class KeptStopTests(unittest.TestCase):
    def test_each_position_ends_with_one_stop_of_its_size_however_many_parts_its_entry_fills_in(self):
        with Loopback(wallet="5000", symbols=tuple(PARTS), source=keeping_source()) as run:
            answer, whole, owners, refused = run.venue.answer, run.venue._fill_later, {}, []

            def answered(method, path, params):
                if path == "/fapi/v1/algoOrder" and method in ("POST", "DELETE"):
                    time.sleep(0.05)  # every part has filled by then
                    owner = owners.setdefault(params.get("clientAlgoId"), params.get("symbol"))
                    if method == "DELETE" and owner == REFUSED and not refused:
                        refused.append(owner)
                        return 400, {"code": -2011, "msg": "Unknown order sent."}
                return answer(method, path, params)

            def parts(order_id, price):
                order = run.venue.orders[order_id]
                if order.reduce_only:
                    return whole(order_id, price)
                for _ in range(PARTS[order.symbol]):
                    with run.venue.lock:
                        run.venue._fill(order, min(price, order.price), maker=False, part=PART)

            def stops():
                return sorted((algo.symbol, algo.quantity) for algo in run.venue.open_algos())

            run.venue.answer, run.venue._fill_later = answered, parts
            run.start()
            run.ready()
            for volume in (2, 1, 1):
                for symbol in PARTS:
                    run.venue.bar(symbol, TERMS["price"], volume=volume)
            size = sorted((symbol, PART * count) for symbol, count in PARTS.items())
            run.wait(lambda: run.named("stopping") or refused and stops() == size, timeout=300, what="a whole stop on every position")
            self.assertEqual((run.named("stopping"), stops()), ([], size))
            self.assertEqual([run.native(kind) for kind in ("OrderDenied", "OrderRejected")], [[], []])
            self.assertEqual(len(run.native("OrderCancelRejected")), 1)
            run.stop()
            self.assertEqual(run.wait_exit(200), 0)
            self.assertEqual(run.venue.errors, [])


if __name__ == "__main__":
    unittest.main()
