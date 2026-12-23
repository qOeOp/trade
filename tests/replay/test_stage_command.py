"""Replay stage containers run only the layout's modules, with existing read-only inputs and one writable /reports."""

from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from engine.config import RUNTIME_CONTRACT
from replay import entry, seams
from runtime import container, inputs as runtime_inputs
from runtime.identity import LAYOUT
from tests.helpers import refused


IDENTITY = {"image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64, "image_digest": "sha256:" + "a" * 64,
            "platform": "linux/arm64", "runtime_contract": RUNTIME_CONTRACT}


class StageCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("reports", "audit", "a,type=volume"):
            (self.root / name).mkdir()
        (self.root / "linked").symlink_to(self.root / "a,type=volume")  # its --mount source would carry the comma
        self.layout = LAYOUT

    def command(self, mounts, module=None, argv=("--run", "/native/reports")):
        return seams.current.container_command(IDENTITY, mounts, module or self.layout["audit_module"], list(argv),
                                               "replay-x-trial-1-audit")

    def test_each_wrong_stage_argument_is_a_program_error(self):
        reports = (self.root / "audit", "/reports", False)
        cases = [({"module": "engine.other"}, [reports], "layout declares"),
                 ({}, [(Path("relative"), "/inputs/x", True), reports], "mount source"),
                 ({}, [(self.root / "missing", "/inputs/x", True), reports], "mount source"),
                 ({}, [(self.root / "reports", "/tmp/x", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "//tmp", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/opt/trade/engine", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/opt", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/native/", True), (self.root / "reports", "/native", True), reports],
                  "mount target"),
                 ({}, [(self.root / "reports", "/reports/.", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/reports", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "inputs", True), reports], "mount target"),
                 ({}, [(self.root / "linked", "/inputs", True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/inputs\n", True), reports], "mount target"),
                 ({}, [(self.root / "reports", '/in"puts', True), reports], "mount target"),
                 ({}, [(self.root / "reports", "/native/reports", False), reports], "writable mounts"),
                 ({}, [(self.root / "reports", "/native/reports", True)], "no writable /reports"),
                 ({"argv": ["--run", 1]}, [reports], "must be a string")]
        for options, mounts, why in cases:
            with self.subTest(why=why, mounts=mounts), self.assertRaisesRegex(ValueError, why):
                self.command(mounts, **options)


    def test_a_stage_reads_an_inputs_volume_only_read_only_and_only_that_kind(self):
        """#5907: the export's volume is mounted read-only; any other volume, or a writable one, is a program error."""
        reports = (self.root / "audit", "/reports", False)
        volume = container.Volume(container.inputs_volume_name())
        command = self.command([(volume, "/inputs/market", True), reports])
        self.assertIn(f"type=volume,source={volume.name},target=/inputs/market,readonly", command)
        # After every bind: Docker Desktop inspects a bind created after a volume inside the VM at its /host_mnt path,
        # which docker-api's start check cannot resolve.
        self.assertEqual([value.split(",")[0].split("=")[1] for i, value in enumerate(command)
                          if command[i - 1] == "--mount"], ["bind", "volume"])
        for wrong, readonly in ((volume, False), (container.Volume("trade-ide_trade-ide-agent"), True),
                                (container.Volume("trade-inputs-x"), True),
                                (container.Volume(volume.name + ",readonly=false"), True)):
            with self.subTest(volume=wrong.name, readonly=readonly), self.assertRaisesRegex(ValueError, "volume"):
                self.command([(wrong, "/inputs/market", readonly), reports])
        with self.assertRaisesRegex(ValueError, "read-only inputs volume"):  # a stage never writes it, not even at /reports
            self.command([(volume, "/reports", False)])

    def test_a_fill_container_is_created_never_started_with_its_volume_as_its_one_mount(self):
        volume = container.Volume(container.inputs_volume_name())
        create, copy, remove = container.fill_commands(IDENTITY, volume, self.root / "reports", "replay-x-native-fill")
        self.assertEqual(create[:2], ["docker", "create"])
        self.assertEqual([create[i + 1] for i, value in enumerate(create) if value == "--mount"],
                         [f"type=volume,source={volume.name},target=/reports"])
        for flag in ("--read-only", "--network", "--memory", "--memory-swap", "--pids-limit", "--user"):
            self.assertIn(flag, create)
        self.assertEqual(copy, ["docker", "cp", "--quiet", f"{(self.root / 'reports').resolve()}/.",
                                "replay-x-native-fill:/reports"])
        self.assertEqual(remove, ["docker", "rm", "--force", "replay-x-native-fill"])
        for wrong in ((container.Volume("other"), self.root / "reports", "replay-x-native-fill"),
                      (volume, self.root / "reports", "replay-x-native"),
                      (volume, self.root / "missing", "replay-x-native-fill")):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                container.fill_commands(IDENTITY, *wrong)

    def test_a_stage_is_offline_with_its_memory_limit_without_swap_and_is_kept_for_its_exit_state(self):
        command = self.command([(self.root / "audit", "/reports", False)])
        self.assertEqual(command[:4], ["docker", "run", "--name", "replay-x-trial-1-audit"])
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertIn("noexec", command[command.index("--tmpfs") + 1].split(":", 1)[1].split(","))
        memory = command.index("--memory")
        self.assertEqual(command[memory:memory + 4], ["--memory", "16g", "--memory-swap", "16g"])
        self.assertNotIn("--rm", command)


class MemoryLimitTests(unittest.TestCase):
    """seams._run reads the kept container's exit state, removes it and raises MemoryLimit when the kernel killed
    it at its limit."""

    def run_stage(self, state: str, exit_code: int = 137):
        calls = []

        def docker(argv, **kwargs):
            calls.append(argv[:2])
            return subprocess.CompletedProcess(argv, 0, stdout=state + "\n", stderr="")
        sink = type("Sink", (), {"write": lambda self, chunk: None})()
        # a stand-in client exiting as the container did; the arguments after -c reach only sys.argv
        command = [sys.executable, "-c", f"raise SystemExit({exit_code})", "--name", "replay-x-trial-1-audit"]
        with patch.object(seams.subprocess, "run", side_effect=docker):
            try:
                return seams._run(command, sink, sink, None), calls
            except seams.MemoryLimit as exc:
                return exc, calls

    def test_a_container_killed_at_its_limit_raises_and_is_removed(self):
        # #5105: Docker may leave OOMKilled false for a container the kernel killed at its limit; its 137 says so
        for state in ("true exited 137", "false exited 137"):
            with self.subTest(state):
                raised, calls = self.run_stage(state)
                self.assertIsInstance(raised, seams.MemoryLimit)
                self.assertEqual((raised.exit_code, calls), (137, [["docker", "inspect"], ["docker", "rm"]]))

    def test_any_other_exit_is_returned_and_the_container_removed(self):
        for state, exit_code in (("false exited 1", 1), ("false running 0", 137), ("", 137)):
            with self.subTest(state):
                self.assertEqual(self.run_stage(state, exit_code), (exit_code, [["docker", "inspect"], ["docker", "rm"]]))

    def test_a_failed_removal_is_tried_again_and_a_container_made_after_its_client_was_killed_is_removed(self):
        """#6070: one try left a stage running when `docker rm` failed once, and one Docker had not yet created."""
        busy, gone, none = (1, "", "device or resource busy"), (0, "", ""), (1, "", "Error: No such container: n")
        running, killed = (0, "false running 0", ""), (0, "false exited 137", "")
        cases = {"removed": (True, [running, gone], False, ""), "gone": (False, [none, none], False, ""),
                 "busy once": (True, [running, busy, running, gone], False, ""),
                 "hung once": (True, [running, subprocess.TimeoutExpired("docker", 60), running, gone], False, ""),
                 "made late": (True, [none, none, none, none, running, gone], False, ""),
                 "never made": (True, [none, gone] * 3, False, ""),
                 "never removed": (False, [running, busy, killed, busy, killed, busy], False, "device or resource busy"),
                 "killed at its limit": (False, [killed, busy, killed, gone], True, "")}
        for name, (cut, answers, expected, said) in cases.items():
            docker = [answer if isinstance(answer, Exception) else subprocess.CompletedProcess([], *answer)
                      for answer in answers]
            stderr = io.StringIO()
            with (self.subTest(name), patch.object(seams, "REMOVE_AFTER", (0, 0)), contextlib.redirect_stderr(stderr),
                  patch.object(seams.subprocess, "run", side_effect=docker) as run):
                self.assertEqual((seams._remove("n", cut), run.call_count), (expected, len(answers)))
                self.assertIn(said, stderr.getvalue())
                self.assertEqual(bool(stderr.getvalue()), bool(said))


# A stage stopped by signals, in a process of its own (its handlers, and a hang the test's timeout ends): #6065.
STOPPED = """
import json, os, signal, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from replay import entry, seams
mode, number = sys.argv[1], getattr(signal, sys.argv[2])
started, removed, cuts = [], [], []

class Client(subprocess.Popen):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        started.append(self.pid)

    def _wait(self, timeout):  # the state #6065 left: an earlier wait's handler raised with _waitpid_lock held
        if mode == "leaked" and not removed:
            removed.append("leaked")
            self._waitpid_lock.acquire()
            raise SystemExit(128 + number)
        return super()._wait(timeout)

def remove(name, cut):  # a second signal while the container is removed, as `docker rm` runs
    os.kill(os.getpid(), number)
    time.sleep(0.3)
    removed.append(name)
    cuts.append(cut)
    return False

subprocess.Popen, seams._remove = Client, remove
sink = type("Sink", (), {"write": lambda self, chunk: None})()
seconds = "0" if mode == "ended" else "60"
command = [sys.executable, "-c", "import time; time.sleep(" + seconds + ")", "--name", "replay-x-trial-1-native"]
if mode in ("signalled", "leaked"):
    threading.Timer(0.5, lambda: [os.kill(os.getpid(), number) for _ in range(2)]).start()
began, raised = time.monotonic(), None
try:
    with seams.stopping() as stop:
        if mode == "threads":  # as replay.history runs its segments: the container is created after the stop (#6070)
            with ThreadPoolExecutor(1) as pool:
                stage = pool.submit(seams.run, command, sink, sink, None)
                try:
                    time.sleep(0.5)
                    raise RuntimeError
                except BaseException:
                    stop.ask()
                    pool.submit(seams.run, command, sink, sink, None)  # no further one starts
                    raise
        seams.run(command, sink, sink, 0.5 if mode == "timed" else None)
except BaseException as exc:
    raised = type(exc).__name__
try:  # reaped by _run: none is left to reap here
    os.waitpid(started[0], os.WNOHANG)
    reaped = False
except ChildProcessError:
    reaped = True
print(json.dumps({"started": len(started), "raised": raised, "removed": removed, "cuts": cuts, "reaped": reaped,
                  "seconds": time.monotonic() - began}))
"""


class InterruptTests(unittest.TestCase):
    """#6065: after SIGTERM or SIGINT, once or more, a stage's client is killed and reaped and its container removed,
    and the stop returns: a signal never raises inside Popen's waits or the removal."""

    def stopped(self, mode: str, number: str) -> dict:
        try:
            done = subprocess.run([sys.executable, "-c", STOPPED, mode, number], capture_output=True, text=True,
                                  timeout=60, cwd=Path(__file__).resolve().parents[2])
        except subprocess.TimeoutExpired:
            self.fail(f"{mode} {number}: the stop did not return within 60 s")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.splitlines()[-1])

    def test_a_stop_ends_whole_whatever_signals_arrive(self):
        raised = {"SIGTERM": "SystemExit", "SIGINT": "KeyboardInterrupt"}
        for mode in ("signalled", "leaked"):
            for number in raised:
                with self.subTest(mode=mode, signal=number):
                    found = self.stopped(mode, number)
                    self.assertEqual((found["raised"], found["removed"][-1:], found["reaped"]),
                                     (raised[number], ["replay-x-trial-1-native"], True))
                    self.assertEqual(found["cuts"], [True], "its client was killed: a container made late is looked for")
                    self.assertLess(found["seconds"], 30)

    def test_a_signal_while_a_stage_is_removed_waits_for_the_removal_and_is_not_lost(self):
        for mode in ("ended", "timed"):  # the client ended by itself, or was killed at the stage's timeout
            with self.subTest(mode):
                found = self.stopped(mode, "SIGTERM")
                self.assertEqual((found["raised"], found["removed"], found["reaped"]),
                                 ("SystemExit", ["replay-x-trial-1-native"], True))

    def test_a_stop_ends_the_stages_of_other_threads_at_their_own_wait(self):
        """#6070: the client is killed, whether or not its container exists yet; a removal by name alone missed one
        created after it, which the pool's exit then waited for without a limit."""
        found = self.stopped("threads", "SIGTERM")
        self.assertEqual((found["raised"], found["reaped"], found["removed"], found["started"]),
                         ("RuntimeError", True, ["replay-x-trial-1-native"], 1))

    def test_only_the_first_signal_of_a_stop_raises(self):
        escaped: list[int] = []
        previous = {number: signal.signal(number, lambda number, frame: escaped.append(number))
                    for number in (signal.SIGINT, signal.SIGTERM)}
        for number, handler in previous.items():
            self.addCleanup(signal.signal, number, handler)
        stopped = False
        with self.assertRaises(SystemExit), seams.stopping():
            try:
                with seams.stopping():  # nested, as replay.held runs replay_unrecorded
                    signal.raise_signal(signal.SIGTERM)
            finally:  # the stop: the containers' removal, which another signal must not cut short
                signal.raise_signal(signal.SIGTERM)
                signal.raise_signal(signal.SIGINT)
                stopped = True
        self.assertTrue(stopped)
        signal.raise_signal(signal.SIGTERM)
        self.assertEqual(escaped, [signal.SIGTERM], "the caller's handlers are restored")


def _runtime_image() -> str | None:
    """A local runtime image's digest reference, when Docker answers; the real-container test needs one."""
    if shutil.which("docker") is None:
        return None
    try:
        found = subprocess.run(["docker", "image", "ls", "--digests", "--format", "{{json .}}",
                                "ghcr.io/qoeop/trade-runtime"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in found.stdout.splitlines() if found.returncode == 0 else ():
        row = json.loads(line)
        if row.get("Digest", "").startswith("sha256:"):
            return f"{row['Repository']}@{row['Digest']}"
    return None


IMAGE = _runtime_image()


@unittest.skipUnless(IMAGE, "needs Docker and a local ghcr.io/qoeop/trade-runtime image")
class RealContainerTests(unittest.TestCase):
    def command(self, root: Path, name: str, workload: str) -> list[str]:
        """The stage's own options and image, with `workload` instead of the module."""
        platform = subprocess.run(["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", IMAGE],
                                  capture_output=True, text=True, check=True).stdout.strip()
        identity = {**IDENTITY, "image_ref": IMAGE, "image_digest": IMAGE.split("@")[1], "platform": platform}
        (root / "audit").mkdir()
        command = seams.current.container_command(identity, [(root / "audit", "/reports", False)],
                                                  LAYOUT["audit_module"], [], name)
        return command[:command.index(IMAGE) + 1] + ["-c", workload]

    def test_a_real_stage_over_a_low_limit_is_killed_at_it_and_removed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(container, "STAGE_MEMORY", "64m"):
            root = Path(folder)
            name = f"replay-memory-limit-test-{root.name}".lower()
            command = self.command(root, name, "x = bytearray(512 << 20); x[::4096] = b'1' * len(x[::4096])")
            self.assertIn("64m", command)
            caught = refused(entry._stage, command, name, root, "audit", None, None, error=seams.MemoryLimit)
            self.assertEqual(caught.exit_code, 137)
            gone = subprocess.run(["docker", "inspect", name], capture_output=True, text=True)
            self.assertNotEqual(gone.returncode, 0, "the stage container is removed")

    def test_a_real_stage_stopped_from_another_thread_leaves_no_container(self):
        """#6070, on Docker itself: stopped before, while and after Docker creates the container."""
        for wait in (0.0, 0.05, 0.2, None):  # None: until Docker has it running, however loaded the host (#6194)
            with self.subTest(wait=wait), tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as sink, \
                    ThreadPoolExecutor(1) as pool, seams.stopping() as stop:
                name = f"replay-stop-test-{Path(folder).name}".lower()
                command = self.command(Path(folder), name, "import time; time.sleep(120)")
                stage = pool.submit(seams.run, command, sink, sink, None)
                time.sleep(wait or 0)
                running, deadline = "running" if wait is not None else "", time.monotonic() + 60
                while running != "running" and time.monotonic() < deadline:
                    running = seams.state(name)[0]
                began = time.monotonic()
                stop.ask()
                self.assertEqual((running, type(stage.exception(60))), ("running", KeyboardInterrupt))
                self.assertLess(time.monotonic() - began, 30)
                time.sleep(1)
                left = subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", f"name=^{name}$"],
                                      capture_output=True, text=True, check=True).stdout
                self.assertEqual(left, "")


class InputsVolumeTests(unittest.TestCase):
    """#5907: on Docker Desktop each export is copied once into an inputs volume the stages read; elsewhere the
    stages read the export itself."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.guards = []
        self.enterContext(patch.object(runtime_inputs.leftovers, "guard", lambda *args: self.guards.append(args)))
        self.enterContext(patch.object(runtime_inputs.leftovers, "end", lambda key: self.guards.append(("end", key))))

    def test_off_docker_desktop_a_stage_reads_the_export_itself(self):
        with patch.object(runtime_inputs, "wanted", lambda: False):
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=self.fail), self.root)

    def test_an_export_is_filled_once_for_its_concurrent_stages_and_its_volume_released_with_it(self):
        import threading
        calls = []

        def run(command, **kwargs):
            calls.append(command[:2])
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(runtime_inputs, "wanted", lambda: True):
            found = []
            threads = [threading.Thread(target=lambda: found.append(runtime_inputs.mounted(
                IDENTITY, self.root, "replay-x-native", run=run))) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(len(set(found)), 1)
        self.assertEqual(calls, [["docker", "create"], ["docker", "cp"], ["docker", "rm"]])
        volume, = set(found)
        self.assertEqual(self.guards, [(volume.name, "runtime.inputs", "replay-x-native-fill", volume.name)])
        runtime_inputs.release(self.root)
        self.assertEqual(self.guards[-1], ("end", volume.name))

    def test_a_docker_api_that_refuses_the_fill_leaves_the_stages_on_the_export(self):
        """The docker-api image pinned before the inputs volumes refuses the fill: the stages read the export."""
        def run(command, **kwargs):
            return subprocess.CompletedProcess(command, 1, "", "Error response from daemon: DOCKER_API_REFUSED: x")

        with patch.object(runtime_inputs, "wanted", lambda: True), contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=run), self.root)
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=self.fail), self.root)
        self.assertIn("bind mount", said.getvalue())
        self.assertEqual(self.guards[-1][0], "end")
        runtime_inputs.release(self.root)
        self.assertNotIn(str(self.root), runtime_inputs._held)

    def test_a_failed_fill_ends_its_guard_and_holds_no_volume(self):
        def run(command, **kwargs):
            return subprocess.CompletedProcess(command, 1 if command[1] == "cp" else 0, "", "no space")

        with patch.object(runtime_inputs, "wanted", lambda: True), self.assertRaisesRegex(RuntimeError, "no space"):
            runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=run)
        self.assertEqual(self.guards[-1][0], "end")
        self.assertNotIn(str(self.root), runtime_inputs._held)


@unittest.skipUnless(IMAGE, "needs Docker and a local ghcr.io/qoeop/trade-runtime image")
class RealInputsVolumeTests(unittest.TestCase):
    def setUp(self):
        platform = subprocess.run(["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", IMAGE],
                                  capture_output=True, text=True, check=True).stdout.strip()
        self.identity = {**IDENTITY, "image_ref": IMAGE, "image_digest": IMAGE.split("@")[1], "platform": platform}
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "export" / "BTCUSDT").mkdir(parents=True)
        (self.root / "export" / "BTCUSDT" / "export.json").write_text("{}")
        (self.root / "reports").mkdir()
        self.enterContext(patch.object(runtime_inputs, "wanted", lambda: True))

    def gone(self, volume: str, seconds: float = 60) -> bool:
        import time
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if subprocess.run(["docker", "volume", "inspect", volume], capture_output=True).returncode != 0:
                return True
            time.sleep(0.5)
        return False

    def test_a_stage_reads_the_filled_volume_read_only_and_release_removes_it(self):
        name = f"replay-inputs-test-{self.root.name}".lower().replace("_", "-")
        volume = runtime_inputs.mounted(self.identity, self.root / "export", name + "-native")
        self.addCleanup(lambda: subprocess.run(["docker", "volume", "rm", "--force", volume.name], capture_output=True))
        command = seams.current.container_command(self.identity, [(volume, "/inputs/market", True),
                                                                  (self.root / "reports", "/reports", False)],
                                                  LAYOUT["audit_module"], [], name + "-native")
        command = command[:command.index(IMAGE) + 1] + ["-c", (
            "import os, pathlib; p = pathlib.Path('/inputs/market/BTCUSDT/export.json'); print(p.read_text()); "
            "open('/inputs/market/x', 'w')")]
        done = subprocess.run(command, capture_output=True, text=True, timeout=120)
        subprocess.run(["docker", "rm", "--force", name + "-native"], capture_output=True)
        self.assertEqual(done.stdout.strip(), "{}")
        self.assertIn("Read-only file system", done.stderr)
        self.assertNotEqual(subprocess.run(["docker", "inspect", name + "-native-fill"], capture_output=True).returncode,
                            0, "the fill container is removed")
        runtime_inputs.release(self.root / "export")
        self.assertTrue(self.gone(volume.name))

    def test_a_killed_process_leaves_no_volume(self):
        script = ("import json, pathlib, sys, time; from unittest.mock import patch; from runtime import inputs; "
                  "patch.object(inputs, 'wanted', lambda: True).start(); "
                  "v = inputs.mounted(json.loads(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]); "
                  "print(v.name, flush=True); time.sleep(600)")
        name = f"replay-inputs-kill-{self.root.name}".lower().replace("_", "-") + "-native"
        child = subprocess.Popen([sys.executable, "-c", script, json.dumps(self.identity), str(self.root / "export"),
                                  name], cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE, text=True,
                                 start_new_session=True)
        self.addCleanup(lambda: child.poll() is None and child.kill())
        volume = child.stdout.readline().strip()
        child.stdout.close()
        self.addCleanup(lambda: subprocess.run(["docker", "volume", "rm", "--force", volume], capture_output=True))
        self.assertTrue(container.INPUTS_VOLUME.fullmatch(volume))
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=30)
        self.assertTrue(self.gone(volume), "the guard removes the volume once its process is gone")
