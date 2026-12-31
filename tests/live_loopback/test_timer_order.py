"""Live on the loopback venue: a timer due at a close runs after that close's bar, which comes 0.15 s later, as in a replay;
whether or not the source handles bars (#6801)."""

import unittest

from tests.live_loopback.harness import Loopback
from tests.live_loopback.probe_source import SOURCE
from tests.live_loopback.test_settlement import ends_clean

TICKS = 3
MINUTE = 60 * 10**9
TIMED = SOURCE.replace("        self.subscribe_bars(self.bar_type)\n", """        self.subscribe_bars(self.bar_type)
        self.next(self.clock.timestamp_ns())

    def next(self, now):
        due = (now // 60_000_000_000 + 1) * 60_000_000_000
        self.clock.set_time_alert_ns(f"tick-{due}", due, self.tick)

    def tick(self, event):
        print(f"probe tick {event.ts_event} {self.cache.bar(self.bar_type).ts_event}", flush=True)
        self.next(event.ts_event)
""", 1)


class TimerOrderTests(unittest.TestCase):
    def ticks(self, source: str) -> None:
        run = self.enterContext(Loopback(source=source))
        run.start()
        run.ready()

        def ticks() -> list[tuple[int, int]]:
            """Each tick's close, its event a few milliseconds late at times, and the latest bar it found in the cache."""
            return [(int(line.split()[2]) // MINUTE * MINUTE, int(line.split()[3])) for line in run.log().splitlines() if line.startswith("probe tick ")]
        run.wait(lambda: len(ticks()) >= TICKS, (TICKS + 2) * 60, "the ticks")
        found = ticks()[:TICKS]
        self.assertEqual([close - bar for close, bar in found], [10**6] * TICKS, "each has its own close's bar")
        self.assertEqual([after - before for (before, _), (after, _) in zip(found, found[1:], strict=False)], [MINUTE] * (TICKS - 1))
        ends_clean(self, run)

    def test_a_source_without_on_bar(self):
        self.ticks(TIMED.replace("    def on_bar(self, bar):", "    def unused(self, bar):", 1))

    def test_a_source_with_one(self):
        self.ticks(TIMED)


if __name__ == "__main__":
    unittest.main()
