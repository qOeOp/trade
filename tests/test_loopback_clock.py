"""The loopback tests' clock (tests/live_loopback/clock.py): every kind of wait a runner uses ends at the rate, on the
test's clock. A kind it missed would wait in real time, or not at all."""

from datetime import UTC, datetime
import json
import os
import subprocess
import sys
import unittest

from tests.live_loopback import clock

RATE, WAIT = 30, 30
WAITS = """
import asyncio, json, queue, select, socket, subprocess, sys, threading, time
from tests.live_loopback import clock
clock.check(sys.argv[1])
left, right = socket.socketpair()
left.settimeout(30)
def received():
    try:
        left.recv(1)
    except TimeoutError:
        pass
def queued():
    try:
        queue.Queue().get(timeout=30)
    except queue.Empty:
        pass
def polled():
    poller = select.poll(); poller.register(left, select.POLLIN); poller.poll(30_000)
waits = {
    "sleep": lambda: time.sleep(30), "event": lambda: threading.Event().wait(30),
    "lock": lambda: (held := threading.Lock()).acquire() and held.acquire(timeout=30), "queue": queued,
    "select": lambda: select.select([left], [], [], 30), "poll": polled, "socket": received,
    "asyncio": lambda: asyncio.run(asyncio.sleep(30)),
    "child": lambda: subprocess.run([sys.executable, "-c", "import time; time.sleep(30)"], check=True),
}
found = {"start": time.time()}
for name, wait in waits.items():
    wall, mono = time.time(), time.monotonic()
    wait()
    found[name] = time.time() - wall, time.monotonic() - mono
print(json.dumps(found))
"""


class ClockTests(unittest.TestCase):
    def test_every_wait_ends_at_the_rate_on_the_tests_clock(self):
        start = datetime(2025, 12, 31, 22, 30, tzinfo=UTC)
        given = clock.environment(RATE, start)
        done = subprocess.run([sys.executable, "-c", WAITS, given[clock.CLOCK]], env={**os.environ, **given},
                              capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(done.stdout)
        self.assertLess(found.pop("start") - start.timestamp(), 60 * RATE)
        for name, (wall, mono) in found.items():
            with self.subTest(wait=name):
                self.assertGreaterEqual(wall, WAIT - 0.1)
                self.assertLess(wall, 5 * WAIT)  # one the library missed takes WAIT real seconds: RATE * WAIT here
                self.assertAlmostEqual(wall, mono, delta=RATE / 2)  # half a real second between two reads of the clock

    def test_a_process_on_another_clock_than_its_tests_is_refused(self):
        clock.check("")
        with self.assertRaises(RuntimeError):
            clock.check("30.0 1 1")


if __name__ == "__main__":
    unittest.main()
