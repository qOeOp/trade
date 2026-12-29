"""What the loopback tests of a stop beside an entry of unknown outcome share (#6707)."""

from collections import Counter
from decimal import Decimal
import unittest

from tests.live_loopback.harness import TERMS, Loopback

HELD = ("BTCUSDT", "ETHUSDT")
OTHER = "SOLUSDT"
ORDER = ("POST", "/fapi/v1/order")
BAD_GATEWAY = {"code": -1000, "msg": "Bad gateway"}
SOLD = dict.fromkeys(HELD, Decimal("0.002"))  # one close of each held position


def three() -> Loopback:
    return Loopback(wallet="1000", symbols=(*HELD, OTHER))


class StopCase(unittest.TestCase):
    """Three contracts: two hold a protected position, then an entry meets a fault."""

    def enter(self, run, target, fault) -> str:
        """Two protected positions, then an entry on `target` whose submission meets `fault`; its client order ID."""
        run.start()
        run.ready()
        for symbol in HELD:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(HELD), what="both stops at the venue")
        known = {row["client_order_id"] for row in run.native("OrderSubmitted")}
        self.posted = run.venue.requested(*ORDER)
        fault(run.venue)
        run.venue.bar(target, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.requested(*ORDER) > self.posted, what="the entry's submission")
        [entry] = run.wait(lambda: [row["client_order_id"] for row in run.native("OrderSubmitted")
                                    if row["client_order_id"] not in known], what="the entry submitted")
        return entry

    def sells(self, run) -> dict:
        """What each contract's closes sold at the venue."""
        sold: Counter = Counter()
        for order in run.venue.orders.values():
            if order.side == "SELL" and order.type == "MARKET":
                sold[order.symbol] += order.quantity
        return dict(sold)

    def flat(self, run) -> bool:
        return not any(run.venue.position(symbol, "LONG") for symbol in (*HELD, OTHER))
