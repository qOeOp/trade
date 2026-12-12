"""A real process signal reaches the runner's stop request, and the caller's mask is restored; the runner's parent
reads a kill at the memory limit (#5107)."""
import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.signals import MEMORY_LIMIT_EXIT

# The runner under its parent (engine.signals.supervise), the cgroup's memory.events read from argv[1]; the runner
# then does argv[2]. "stopped late" holds the parent between fork and its handlers, where a stop once killed it and left
# the runner an orphan that never ended (it hung its module's run).
SUPERVISED = """
import os, signal, sys, time
from pathlib import Path
from engine import signals
signals.MEMORY_EVENTS = Path(sys.argv[1])
if sys.argv[2] == "stopped late":
    fork = os.fork
    os.fork = lambda: (pid := fork()) and (time.sleep(0.5) or pid)
signals.supervise()
if sys.argv[2] == "killed":
    os.kill(os.getpid(), signal.SIGKILL)
if sys.argv[2].startswith("stopped"):
    print(os.getpid(), flush=True)
    signal.sigwait([signal.SIGTERM])
    os._exit(7)
os._exit(int(sys.argv[2]))
"""


class SignalTests(unittest.TestCase):
    def test_sigterm_is_consumed_without_invoking_an_owned_node_handler(self):
        program = '''
import os, signal, threading
from engine.signals import Signals
seen=[]
ready=threading.Event()
def requested(name):
    seen.append(name)
    ready.set()
original=signal.pthread_sigmask(signal.SIG_BLOCK, [])
with Signals(requested):
    # Models the native run() replacing the ordinary Python handler.
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(AssertionError('native handler ran')))
    os.kill(os.getpid(), signal.SIGTERM)
    assert ready.wait(3), 'the runner did not receive SIGTERM'
assert seen==['SIGTERM'], seen
assert signal.pthread_sigmask(signal.SIG_BLOCK, [])==original
'''
        result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)


class SupervisedTests(unittest.TestCase):
    @staticmethod
    def kill(pid: int) -> None:
        with contextlib.suppress(ProcessLookupError):  # the runner ended, as it should
            os.kill(pid, signal.SIGKILL)

    def run_supervised(self, oom_kills: int, then: str) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            events = Path(tmp, "memory.events")
            events.write_text(f"low 0\nhigh 0\nmax 3\noom 1\noom_kill {oom_kills}\noom_group_kill 0\n")
            # stderr is the test's own pipe, so a runner left behind cannot hold the module's output open
            with subprocess.Popen([sys.executable, "-c", SUPERVISED, str(events), then], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as process:
                if then.startswith("stopped"):
                    runner = int(process.stdout.readline())
                    self.addCleanup(self.kill, runner)
                    process.send_signal(signal.SIGTERM)  # to the parent, as `docker stop` sends it to PID 1
                return process.wait(timeout=20)

    def test_a_runner_killed_at_the_memory_limit_exits_memory_limit_exit_and_nothing_else_does(self):
        self.assertEqual(self.run_supervised(1, "killed"), MEMORY_LIMIT_EXIT)
        self.assertEqual(self.run_supervised(0, "killed"), 137)  # a SIGKILL the kernel did not count at the limit
        self.assertEqual(self.run_supervised(1, "3"), 3)  # the runner's own status is kept
        self.assertEqual(self.run_supervised(0, str(MEMORY_LIMIT_EXIT)), 1)  # only the parent says it
        self.assertEqual(self.run_supervised(0, "stopped"), 7)  # SIGTERM is passed on to the runner
        self.assertEqual(self.run_supervised(0, "stopped late"), 7)  # also before the parent's handlers exist
