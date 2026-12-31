"""The connection goes while the entries of one close fill and their stops are on the way, on the loopback venue (#6815)."""

from collections import Counter
import threading
import time
import unittest

from engine.live_observation import GROUP
from tests.live_loopback.harness import TERMS, Loopback

SYMBOLS = tuple(f"C{number:02}USDT" for number in range(13))
FIRST = 2  # the first entry goes out alone; the connection goes once the group after it has filled, before any of its stops arrives


def cut(run, seconds: float, symbols=SYMBOLS, first=FIRST) -> dict:
    """What Binance saw: each contract's longest time with a position and no stop, the most such contracts at once, and the orders
    it was sent; and how the run ended."""
    sent, bare, longest, most, ended = [], {}, dict.fromkeys(symbols, 0.0), [0], threading.Event()
    answer, venue = run.venue.answer, run.venue
    at: dict[str, float] = {}

    placing, gone = [], threading.Event()

    def answered(method, path, params):
        if method == "POST" and path == "/fapi/v1/algoOrder" and not gone.is_set():
            placing.append(params["symbol"])
            if len(placing) == first:
                time.sleep(0.5)  # the rest of the group fills
                at["cut"] = time.monotonic()
                venue.cut_off(seconds)
                gone.set()
            elif len(placing) > first:
                gone.wait()
            if len(placing) >= first:
                return 503, {}  # it never arrived
        found = answer(method, path, params)
        if method == "POST" and path in ("/fapi/v1/order", "/fapi/v1/algoOrder"):
            sent.append((params["symbol"], params["side"], path.rsplit("/", 1)[1]))
        return found

    def watch():
        while not ended.wait(0.05):
            now, stopped = time.monotonic(), {algo.symbol for algo in venue.open_algos()}
            for symbol in symbols:
                if venue.position(symbol, "LONG") and symbol not in stopped:
                    longest[symbol] = max(longest[symbol], now - bare.setdefault(symbol, now))
                else:
                    bare.pop(symbol, None)
            most[0] = max(most[0], len(bare))

    venue.answer = answered
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    for symbol in symbols:
        venue.bar(symbol, TERMS["price"], volume=2)
    run.wait(lambda: "cut" in at, 180, "the cut")
    time.sleep(1)
    out = {"filled_at_cut": sum(venue.position(symbol, "LONG") > 0 for symbol in symbols), "stops_at_cut": len(venue.open_algos())}
    try:
        settled = lambda: run.process.poll() is not None or time.monotonic() > at["cut"] + seconds + 150  # noqa: E731
        while not settled():
            time.sleep(0.5)
        out["before_stop"] = {"held": sum(venue.position(symbol, "LONG") > 0 for symbol in symbols), "stops": len(venue.open_algos()), "bare": sorted(bare)}
        if run.process.poll() is None and not run.named("stopping"):
            run.stop()
        out["exit"] = run.wait_exit(300)
    finally:
        ended.set()
        watcher.join()
    return out | {"bare_seconds": {symbol: round(value, 1) for symbol, value in longest.items() if value > 0.2}, "most_bare": most[0],
                  "stopping": [row["reason"] for row in run.named("stopping")],
                  "orders": dict(Counter(f"{side} {kind}" for _, side, kind in sent)),
                  "twice": sorted(str(key) for key, count in Counter(sent).items() if count > 1),
                  "alone": [row["detail"] for row in run.named("entry_denied")],
                  "left": [sum(venue.position(symbol, "LONG") > 0 for symbol in symbols), len(venue.open_algos()), len(venue.open_orders())]}


class CutBatchTests(unittest.TestCase):
    def test_a_lost_connection_leaves_no_more_than_one_group_without_a_stop_and_sends_nothing_twice(self):
        """7 seconds: the stops that never arrived are missed once Binance is heard again, and the run ends with everything closed."""
        with Loopback(wallet="5000", symbols=SYMBOLS) as run:
            run.start()
            run.ready()
            found = cut(run, 7)
        self.assertEqual((found["filled_at_cut"], found["stops_at_cut"], found["most_bare"]), (1 + GROUP, 1, GROUP), found)
        self.assertEqual((found["stopping"], found["exit"], found["left"]), (["protection_missing"], 1, [0, 0, 0]), found)
        self.assertEqual((found["twice"], found["orders"]["BUY order"]), ([], 1 + GROUP), found)

    def test_a_connection_lost_for_longer_than_the_run_waits_is_told_with_no_more_than_one_group_left_without_a_stop(self):
        """100 seconds: the run ends before Binance is heard again, so it can neither send the stops nor close. As with entries sent
        one by one, it says that its positions are unresolved; the entries behind the group are denied, never sent."""
        with Loopback(wallet="5000", symbols=SYMBOLS) as run:
            run.start()
            run.ready()
            found = cut(run, 100)
            self.assertTrue(run.named("unresolved"), found)
        self.assertEqual((found["most_bare"], found["left"][:2], found["exit"]), (GROUP, [1 + GROUP, 1], 1), found)
        self.assertEqual((found["twice"], found["orders"]["BUY order"], len(found["alone"])),
                         ([], 1 + GROUP, len(SYMBOLS) - 1 - GROUP), found)


if __name__ == "__main__":
    unittest.main()
