"""The Paper runner on the loopback venue: a kline longer than a minute that Binance never pushes, while its minutes come (#6704)."""
from __future__ import annotations

import time
import unittest

from tests.live_loopback.harness import TERMS, needs_redis
from tests.live_loopback.test_paper_settlement import HELD, IID, OTHER, OTHER_IID, RECOVERABLE, PaperRun

STEP = 180
KLINE = f"{IID}-3-MINUTE-LAST-EXTERNAL"
# Each instance follows its own contract's kline, as a checkpoint waits for every declared one; none follows the other's.
FOLLOWING = RECOVERABLE.replace("class Probe(Strategy):\n", "class Probe(Strategy):\n    WARMUP = {'1-MINUTE': 3, '3-MINUTE': 3}\n\n", 1).replace(
    "        self.subscribe_bars(self.bar_type)\n", """        self.subscribe_bars(self.bar_type)
        from nautilus_trader.model import BarType
        self.subscribe_bars(BarType.from_str(f"{self.iid}-3-MINUTE-LAST-EXTERNAL"))
""", 1).replace("    def on_bar(self, bar):\n", """    def on_bar(self, bar):
        if bar.bar_type != self.bar_type:
            print("probe kline", self.iid, bar.ts_event // 10**9 + 1, flush=True)
            return
""", 1)


@needs_redis
class PaperLostKlineTests(unittest.TestCase):
    def test_no_entry_goes_out_without_it_exits_do_and_the_next_one_opens_entries_again(self):
        with PaperRun(FOLLOWING) as run:
            def had() -> list[int]:
                return [int(line.split()[3]) for line in run.said().splitlines() if line.startswith(f"probe kline {IID} ")]

            def at(close: int, **volumes: int) -> None:
                """The minute closing at `close` brings each contract's bar by which the probe acts."""
                run.wait(lambda: time.time() > close - 50, "the last minute before the close", STEP + 60)
                for symbol, volume in volumes.items():
                    run.venue.bar(symbol, TERMS["price"], volume=volume)

            def opened(iid: str) -> int:
                return len(run.lines("position", type="PositionOpened", instrument_id=iid))

            def unsent(iid: str) -> list[dict]:
                return run.lines("entry_not_sent", code="PAPER_KLINE_MISSING", instrument_id=iid)
            run.start()
            start = run.wait(lambda: run.lines("waiting"), "input start")[0]["until_ns"]
            run.wait(lambda: time.time_ns() > start + 10**9, "warm-up")
            close = (int(time.time() + 75) // STEP + 1) * STEP
            at(close - 60, **{OTHER: 2})
            run.wait(lambda: opened(OTHER_IID) == 1, "a position to exit", 90)

            run.venue.withhold(HELD, "3m")
            at(close, **{HELD: 2})
            at(close + 60, **{OTHER: 3})  # the exit of the instance that does not follow the kline
            run.wait(lambda: unsent(IID), "the follower's entry not sent", 90)
            run.wait(lambda: run.lines("position", type="PositionClosed", instrument_id=OTHER_IID), "the exit", 30)
            at(close + 120, **{OTHER: 2})
            run.wait(lambda: unsent(OTHER_IID), "the other's entry not sent", 90)
            self.assertEqual([(line["bar_type"], line["missing_ns"]) for line in run.lines("kline_missing")], [(KLINE, close * 10**9 - 10**6)])
            self.assertLess(run.lines("kline_missing")[0]["wall_ns"], unsent(IID)[0]["wall_ns"])
            self.assertEqual((opened(IID), opened(OTHER_IID)), (0, 1))
            for line in (*unsent(IID), *unsent(OTHER_IID)):
                self.assertEqual([event["type"] for event in run.lines("order", client_order_id=line["client_order_id"])],
                                 ["OrderInitialized", "OrderCanceled"])

            run.wait(lambda: had()[-1:] == [close + STEP], "the next kline", STEP)  # on time; the lost one never comes
            self.assertNotIn(close, had())
            at(close + STEP + 60, **{HELD: 2, OTHER: 2})
            run.wait(lambda: (opened(IID), opened(OTHER_IID)) == (1, 2), "entries again", 100)
            self.assertEqual((len(run.lines("kline_missing")), run.lines("late_aggregate")), (1, []))
            run.wait(lambda: 5 < time.time() % 60 < 40, "a minute's middle", 60)
            run.pause()
            self.assertEqual(run.lines("refusal"), [])
            run.resume()


if __name__ == "__main__":
    unittest.main()
