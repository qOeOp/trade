"""The loopback tests' clock (tests/live_loopback/clock.py): every kind of wait a runner uses ends at the rate, on the
test's clock. A kind it missed would wait in real time, or not at all."""

import contextlib
from datetime import UTC, datetime
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from engine import paper_redis, redis_child
from tests.live_loopback import clock, redis_clock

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

    @unittest.skipUnless(sys.platform == "linux", "a clock that stops is Linux's")
    def test_a_clock_that_stops_with_the_machine_loses_none_of_a_wait_and_says_how_long_it_stopped(self):
        # The process that keeps the clock stops for 2 real seconds, as it does with the machine: 60 of the test's.
        script = """
import json, os, sys, threading, time
from tests.live_loopback import clock
keeper = int(open(f"/proc/self/task/{os.getpid()}/children").read().split()[0])
stop = threading.Thread(target=os.system, args=(f"kill -STOP {keeper}; env -u LD_PRELOAD sleep 2; kill -CONT {keeper}",))
began = time.monotonic()
stop.start(); time.sleep(30); waited = time.monotonic() - began; stop.join()
time.sleep(3)
print(json.dumps([waited, clock.held(), os.environ[clock.CLOCK].split()[3], keeper]))
"""
        start = """
import os, sys
from tests.live_loopback import clock
os.execve(sys.executable, [sys.executable, "-c", sys.argv[2]], {**os.environ, **clock.hold(clock.environment(float(sys.argv[1])), priority=0)})
"""
        done = subprocess.run([sys.executable, "-c", start, str(RATE), script], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        waited, held, path, keeper = json.loads(done.stdout)
        self.assertGreaterEqual(waited, WAIT)
        self.assertLess(waited, 1.5 * WAIT)
        self.assertGreater(held["longest"], 1.5)
        for _ in range(100):  # the keeper and its file end with the process whose clock it keeps
            if not os.path.exists(path):
                break
            time.sleep(0.05)
        else:
            os.kill(keeper, signal.SIGKILL)
            self.fail("the clock's keeper outlived its process")

    @unittest.skipUnless(sys.platform == "linux", "a clock that stops is Linux's")
    def test_a_clock_the_tested_program_could_stop_is_refused(self):
        done = subprocess.run([sys.executable, "-m", "tests.live_loopback.clock", "--rate", str(RATE), "--hold", "--", "python", "-c", """
import os
from tests.live_loopback import clock
keeper = int(open(f"/proc/self/task/{os.getpid()}/children").read().split()[0])
print({os.sched_getscheduler(int(thread)) for thread in os.listdir(f"/proc/{keeper}/task")} == {os.SCHED_FIFO})
"""], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode:  # no right to a real-time priority, as on CI's runners
            self.assertIn("PermissionError: --hold needs a real-time priority", done.stderr)
        else:
            self.assertEqual(done.stdout, "True\n")

    def test_a_process_on_another_clock_than_its_tests_is_refused(self):
        clock.check("")
        with self.assertRaises(RuntimeError):
            clock.check("30.0 1 1")

    def test_redis_beside_the_clock_gets_its_real_time_and_the_runners_stream_ids(self):
        self.assertEqual([patch.attribute for patch in redis_clock.patches()], ["start"])  # without the clock: only another port
        child = mock.Mock()
        waited = child.wait
        with mock.patch.dict(os.environ, {clock.CLOCK: "30.0 1 1"}), mock.patch.object(redis_child, "command") as sent, \
                mock.patch.object(redis_child, "start", return_value=(child, 7)), \
                mock.patch.object(redis_child, "ready", return_value=True):
            health = paper_redis.HEALTH_SECONDS
            with contextlib.ExitStack() as stack:
                for patch in redis_clock.patches():
                    stack.enter_context(patch)
                redis_child.command(7, "PING")
                redis_child.command(7, "PING", timeout=paper_redis.HEALTH_SECONDS)
                before = time.time_ns() // 10**6
                redis_child.command(7, "XADD", "stream", "*", "topic", "t")
                self.assertEqual(redis_child.connection(7)["response_timeout"], 30)
                process, _ = redis_child.start()
                for timeout in (10, paper_redis.SECONDS, None):  # Live's, Paper's, and one without a limit
                    process.wait(timeout)
        self.assertEqual([call.args[0] for call in waited.call_args_list], [300, 300, None])
        self.assertEqual([call.kwargs["timeout"] for call in sent.call_args_list], [30, 30 * health, 30])
        entry = sent.call_args.args[3]
        self.assertRegex(entry, r"^[0-9]+-\*$")
        self.assertGreaterEqual(int(entry[:-2]), before)

    def test_a_redis_child_whose_port_is_taken_starts_on_another(self):
        taken, up = mock.Mock(), mock.Mock()
        taken.poll.return_value, up.poll.return_value = 1, None
        for children, found in (([(taken, 1), (up, 2)], (up, 2)), ([(up, 3)], (up, 3)),
                                ([(taken, n) for n in range(redis_clock.STARTS)], (taken, redis_clock.STARTS - 1))):  # not for its port
            with self.subTest(children=len(children)), mock.patch.object(redis_child, "ready", side_effect=lambda process, port: process is up):
                start = mock.Mock(side_effect=children)
                self.assertEqual(redis_clock.elsewhere(start)("directory"), found)
                self.assertEqual(start.call_count, len(children))

    def test_redis_beside_another_date_gets_the_runners_stream_ids_at_the_real_rate_too(self):
        with mock.patch.dict(os.environ, {clock.CLOCK: "1.0 1 1"}):
            self.assertTrue(redis_clock.patches())


if __name__ == "__main__":
    unittest.main()
