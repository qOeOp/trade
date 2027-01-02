"""Live on the loopback venue: a contract of which a start never hears a mark price, or never a minute, as when the
connection for its stream fails (#7040). Nothing is traded, and the run starts again and asks for every stream anew."""

import functools
import time
import unittest

from engine.live_bars import FIRST_DATA_NS
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.test_settlement import OTHER, ends_clean


class FirstDataTests(unittest.TestCase):
    def begin(self, stream: str | None):
        """A start that never hears `stream` of OTHER, once its first minute has closed: each source enters on it."""
        self.lost = stream
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER)))
        for name in ("_mark", "_kline"):
            setattr(run.venue, name, functools.partial(self.hear, name, getattr(run.venue, name)))
        run.start()
        run.ready()
        for symbol in (SYMBOL, OTHER):
            run.venue.bar(symbol, TERMS["price"], volume=2)
        return run

    def hear(self, name: str, send, symbol: str, *rest) -> None:
        if (symbol, name) != (OTHER, self.lost):
            send(symbol, *rest)

    def starts_again(self, run) -> None:
        self.assertEqual(run.wait_exit(FIRST_DATA_NS // 10**9 + 150), 3, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "rewarming")
        [closed] = run.named("entries_closed")
        self.assertEqual((closed["reason"], closed["bar_type"]), ("bars_missing", f"{OTHER}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"))
        self.assertEqual(run.venue.requested("POST", "/fapi/v1/order"), 0)
        self.assertEqual({row["reasons"][0] for row in run.named("entry_held")}, {"first_data"})
        self.assertEqual(run.named("entry_refused"), [])

    def test_a_contract_without_a_mark_price_is_never_entered_and_the_run_starts_again(self):
        run = self.begin("_mark")
        self.starts_again(run)
        self.lost = None
        run.start()
        run.wait(lambda: len(run.named("warmup")) == 4, 150, "the second warm-up of both contracts")
        at = run.named("warmup")[-1]["at_ns"]
        run.wait(lambda: time.time_ns() > at + 10**9, what="T gone by")
        for symbol in (SYMBOL, OTHER):
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == 2, what="both entries' stops")
        self.assertEqual(len(run.named("entries_closed")), 1)
        ends_clean(self, run)

    def test_a_contract_without_minutes_closes_entries_and_the_run_starts_again(self):
        self.starts_again(self.begin("_kline"))

    def test_one_lost_push_of_the_first_minute_is_read_and_the_run_goes_on(self):
        run = self.begin("_kline")
        run.wait(lambda: run.named("klines_fetched"), 90, "the first minute read from REST")
        self.assertEqual(run.venue.requested("POST", "/fapi/v1/order"), 0)
        self.lost = None  # its stream is there: the next minute comes, and the entry that waited for it goes out
        run.wait(lambda: run.venue.position(SYMBOL, "LONG"), 90, "the entry that waited")
        run.venue.bar(OTHER, TERMS["price"], volume=2)  # the kline read from REST asked for no entry
        run.wait(lambda: len(run.venue.open_algos()) == 2, 90, "both entries' stops")
        self.assertEqual(run.named("klines_fetched")[0]["bar_types"], [f"{OTHER}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"])
        self.assertEqual((run.named("entries_closed"), run.named("entry_denied")), ([], []))
        ends_clean(self, run)

    def test_streams_whose_connection_failed_are_asked_for_again_and_the_run_goes_on(self):
        """110 contracts have more streams than one connection takes: the market's next one is refused for a second."""
        symbols = tuple(f"C{number:03}USDT" for number in range(110))
        wanted = {f"{symbol.lower()}@{kind}" for symbol in symbols for kind in ("markPrice@1s", "kline_1m")}
        run = self.enterContext(Loopback(wallet="1000", symbols=symbols))
        whole, tries = run.venue._upgrade, []

        def upgrade(handler, parts):
            if not parts.query:  # the market's: the user stream's names its key
                tries.append(time.monotonic())
                if len(tries) > 2 and time.monotonic() < tries[2] + 1:
                    handler.close_connection = True
                    return None
            return whole(handler, parts)
        run.venue._upgrade = upgrade
        run.start()
        run.ready(300)
        lost = wanted - {name for found in list(run.venue.market_sockets) for name in found.streams}
        self.assertTrue(lost)
        run.venue.bar(symbols[-1], TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), 150, "an entry's stop: every contract's first data has come")
        self.assertEqual(wanted - {name for found in list(run.venue.market_sockets) for name in found.streams}, set())
        self.assertEqual((run.named("entries_closed"), run.named("klines_fetched")), ([], []))
        ends_clean(self, run)


if __name__ == "__main__":
    unittest.main()
