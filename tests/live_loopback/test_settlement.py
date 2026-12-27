"""Live on the loopback venue when Binance settles a delisted contract (#6394): the contract's position ends with the
settlement's own fill and the run goes on. Its other cases are in test_settlement_*.py, each a few minutes long, which
the runner spreads."""

import json
import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback

OTHER = "ETHUSDT"
LEAD_SECONDS = 45  # notice to delisting time: the run reads it within a poll (30 s) and sends no entry from then on


def settlement(run: Loopback) -> dict:
    """The one settlement order of the account read the run journalled."""
    [row] = run.named("contract_settled")
    [order] = json.loads((run.output / row["observation"]).read_text())["settlements"][row["symbol"]]
    return order


CHECK = "/fapi/v2/positionRisk"  # the engine's position check; the run's own account reads use v3


def checked(run: Loopback) -> float:
    """Wait for a position check of the engine to begin; the seconds since the one before."""
    begun = []
    for _ in range(3):  # the first may be under way
        seen = run.venue.requested("GET", CHECK)
        run.wait(lambda: run.venue.requested("GET", CHECK) > seen, 60, "a position check")
        begun.append(time.monotonic())
    return begun[2] - begun[1]


def held(case, *symbols: str) -> Loopback:
    """A run holding a protected position in each of `symbols`, SYMBOL's delisting time just come."""
    run = case.enterContext(Loopback(wallet="1000", symbols=symbols))
    run.start()
    run.ready()
    for symbol in symbols:
        run.venue.bar(symbol, TERMS["price"], volume=2)
    run.wait(lambda: len(run.venue.open_algos()) == len(symbols), what="each position's stop at the venue")
    at = time.time() + LEAD_SECONDS
    run.venue.set_symbol(SYMBOL, delivery=int(at * 1000))
    run.wait_event("delisting_scheduled", timeout=LEAD_SECONDS)
    run.wait(lambda: time.time() >= at, what="the delisting time")
    return run


def settled(case, run: Loopback, price: str) -> None:
    run.wait(lambda: run.named("contract_settled"), 60, "the settlement confirmed")
    run.wait(lambda: run.native("PositionClosed"), 60, "the settlement booked")
    order = settlement(run)
    case.assertEqual((order["symbol"], order["clientOrderId"], order["side"], order["avgPrice"]),
                     (SYMBOL, "settlement_autoclose-1", "SELL", price))
    fills = [event for event in run.native("OrderFilled") if event["client_order_id"] == str(order["orderId"])]
    case.assertEqual([(float(event["last_qty"]), event["commission"]) for event in fills], [(0.002, "0.07590012 USDT")],
                     json.dumps([run.native(kind) for kind in ("OrderFilled", "PositionOpened", "PositionClosed")], indent=1)
                     + run.log()[-4000:])
    case.assertEqual({event["instrument_id"] for event in run.native("PositionClosed")}, {f"{SYMBOL}-PERP.BINANCE"})
    case.assertEqual((len(run.named("contract_settled")), run.named("stopping")), (1, []))


def ends_clean(case, run: Loopback) -> None:
    run.stop()
    case.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
    case.assertEqual(run.events()[-1]["event"], "clean_stop")
    case.assertEqual(run.venue.errors, [])


class SettlementTests(unittest.TestCase):
    def test_the_other_contracts_go_on(self):
        run = held(self, SYMBOL, OTHER)
        run.venue.settle(SYMBOL, "75900.123")
        settled(self, run, "75900.123")
        time.sleep(100)  # past the 90 seconds a position may be without its stop
        self.assertEqual(run.named("stopping"), [])
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER])
        for symbol in (SYMBOL, OTHER):  # a decision on each: denied on the settled one, sent on the other
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == 2, what="the other contract's next entry")
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER, OTHER])
        self.assertEqual(len(run.named("entry_denied")), 1)
        ends_clean(self, run)


if __name__ == "__main__":
    unittest.main()
