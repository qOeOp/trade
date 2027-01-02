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
from shared.errors import Refusal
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
        (self.root / "a,type=volume" / "below").mkdir()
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
                 ({}, [(self.root / "linked" / "below", "/inputs", True), reports], "mount target"),  # #7064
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
        volume = container.Volume(container.inputs_volume_name("x"))
        command = self.command([(volume, "/inputs/market", True), reports])
        self.assertIn(f"type=volume,source={volume.name},target=/inputs/market,readonly", command)
        # After every bind: Docker Desktop inspects a bind created after a volume inside the VM at its /host_mnt path,
        # which docker-api's start check cannot resolve.
        self.assertEqual([value.split(",")[0].split("=")[1] for i, value in enumerate(command)
                          if command[i - 1] == "--mount"], ["bind", "volume"])
        for wrong, readonly in ((volume, False), (container.Volume("atelier-ledger-readers"), True),
                                (container.Volume("trade-inputs-x"), True),
                                (container.Volume(volume.name + ",readonly=false"), True)):
            with self.subTest(volume=wrong.name, readonly=readonly), self.assertRaisesRegex(ValueError, "volume"):
                self.command([(wrong, "/inputs/market", readonly), reports])
        with self.assertRaisesRegex(ValueError, "read-only inputs volume"):  # a stage never writes it, not even at /reports
            self.command([(volume, "/reports", False)])

    def test_a_fill_container_is_created_never_started_with_its_volume_as_its_one_mount(self):
        volume = container.Volume(container.inputs_volume_name("x"))
        create, copy, keep, remove = container.fill_commands(IDENTITY, volume, self.root / "reports",
                                                             "replay-x-native-fill")
        self.assertEqual(copy, ["docker", "cp", "--quiet", f"{(self.root / 'reports').resolve()}/.",
                                "replay-x-native-fill:/reports"])
        self.assertEqual(remove, ["docker", "rm", "--force", "replay-x-native-fill"])
        # The keeper, created once the copy is whole, mounts the volume read-only: docker-api admits no other
        # container that is not a fill container, and a stage's volume is whole exactly when its keeper exists.
        for made, name, mount in ((create, "replay-x-native-fill", ""), (keep, container.keeper(volume), ",readonly")):
            self.assertEqual(made[:4], ["docker", "create", "--name", name])
            self.assertEqual([made[i + 1] for i, value in enumerate(made) if value == "--mount"],
                             [f"type=volume,source={volume.name},target=/reports{mount}"])
            self.assertIn(f"{container.KEPT}={self.root / 'reports'}", made)
            for flag in ("--read-only", "--network", "--memory", "--memory-swap", "--pids-limit", "--user"):
                self.assertIn(flag, made)
        self.assertRegex(container.keeper(volume), r"^runtime-inputs-[0-9a-f]{8}-[0-9a-f]{32}$")  # check.go's names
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
                self.assertEqual((raised.exit_code, calls), (137, [["docker", "inspect"], ["docker", "inspect"], ["docker", "rm"]]))

    def test_any_other_exit_is_returned_and_the_container_removed(self):
        inspect, remove = ["docker", "inspect"], ["docker", "rm"]
        for state, exit_code, calls in (("false exited 0", 0, [inspect, remove]), ("", 1, [inspect, inspect, remove]),
                                        ("false exited 1", 1, [inspect, inspect, remove])):
            with self.subTest(state):
                self.assertEqual(self.run_stage(state, exit_code), (exit_code, calls))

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


# A `docker` whose engine is cut off as DOCKER_CASE says; it counts its calls of each kind in its own directory.
LOST = """#!/bin/sh
cd "$(dirname "$0")"
echo x >> "$1"
n=$(($(wc -l < "$1")))
away() { echo "error during connect: EOF" >&2; exit 1; }
case "$DOCKER_CASE $1 $n" in
  "running run 1") printf 'one\\ntw'; echo "unexpected EOF" >&2; exit 125 ;;
  "running inspect 1") away ;;
  "running inspect 2") echo "false running 0" ;;
  "running logs 1") printf 'one\\ntwo\\n'; echo "Traceback" >&2; exit 1 ;;
  "running logs 2") printf 'one\\ntwo\\nthree\\n'; printf 'Traceback\\nboom\\n' >&2 ;;
  "running inspect "*) echo "false exited 3" ;;
  "unstarted run 1") echo "failed to connect to the docker API" >&2; exit 125 ;;
  "unstarted run 2") printf 'one\\n' ;;
  "unstarted inspect 1") away ;;
  "unstarted inspect 2") echo "Error: No such object: n" >&2; exit 1 ;;
  "unstarted inspect "*) echo "false exited 0" ;;
  "refused run "*) echo "invalid mount" >&2; exit 125 ;;
  "refused inspect "*) echo "Error: No such object: n" >&2; exit 1 ;;
  "killed run "*|"unread run "*|"away run "*) exit 125 ;;
  "killed inspect 1"|"unread inspect 1") echo "false running 0" ;;
  "killed inspect "*) echo "false exited 137" ;;
  "unread inspect "*) echo "false exited 0" ;;
  "killed logs "*|"unread logs "*) echo "can not get logs" >&2; exit 1 ;;
  "away inspect "*) away ;;
esac
"""


class LostClientTests(unittest.TestCase):
    """docker-api restarted (or Docker's own socket cut) under a running stage: the client ends with an exit code of its
    own, 125, which was sealed as the strategy's (an invalid run), its container killed."""

    def run_stage(self, case: str, timeout: float | None = None) -> tuple[object, bytes, dict[str, int]]:
        with tempfile.TemporaryDirectory() as folder:
            docker = Path(folder) / "docker"
            docker.write_text(LOST)
            docker.chmod(0o755)
            out, err = io.BytesIO(), io.BytesIO()
            with (patch.dict(seams.os.environ, {"PATH": f"{folder}:{seams.os.environ['PATH']}", "DOCKER_CASE": case}),
                  patch.object(seams, "ENGINE_SECONDS", 0.0 if case == "away" and timeout is None else 30.0),
                  patch.object(seams, "REMOVE_AFTER", ()), contextlib.redirect_stderr(io.StringIO())):
                try:
                    found: object = seams._run(["docker", "run", "--name", "n"], out, err, timeout)
                except Refusal as refusal:
                    found = refusal.code
                except subprocess.TimeoutExpired:
                    found = "timeout"
            self.err = err.getvalue()
            return found, out.getvalue(), {kind: len((Path(folder) / kind).read_text().split())
                                           for kind in ("run", "logs", "rm") if (Path(folder) / kind).exists()}

    def test_a_stage_whose_client_lost_it_is_followed_to_its_own_exit_with_its_output_once(self):
        self.assertEqual(self.run_stage("running"), (3, b"one\ntwo\nthree\n", {"run": 1, "logs": 2, "rm": 1}))
        self.assertTrue(self.err.endswith(b"Traceback\nboom\n"), "the lost client's own error hides none of the stage's")
        self.assertEqual(self.run_stage("unread"), (0, b"", {"run": 1, "logs": 4, "rm": 1}), "tried a few times, then left")

    def test_a_stage_docker_never_started_is_started_again(self):
        self.assertEqual(self.run_stage("unstarted"), (0, b"one\n", {"run": 2, "rm": 1}))
        self.assertEqual(self.run_stage("refused"), (125, b"", {"run": 3, "rm": 1}))

    def test_an_engine_that_stays_away_is_the_hosts_failure(self):
        self.assertEqual(self.run_stage("away")[0], "RUNTIME_UNAVAILABLE")
        self.assertEqual(self.run_stage("killed")[0], "RUNTIME_UNAVAILABLE", "Docker's end is no exit of the strategy")
        self.assertEqual(self.run_stage("away", 0.1)[0], "timeout", "a stage's own time ends the wait")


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


class Engine:
    """The containers and volumes of a Docker engine, as the calls of runtime.inputs change and read them."""

    def __init__(self):
        self.containers: dict[str, tuple[str, str]] = {}  # name: (the export root it names, its volume)
        self.volumes: set[str] = set()
        self.calls: list[str] = []
        self.fails: str | None = None

    def __call__(self, command, **kwargs):
        verb = " ".join(command[1:3]) if command[1] in ("container", "volume") else command[1]
        self.calls.append(verb)
        code, out = 0, ""
        if verb == self.fails:
            code = 1
        elif verb == "container inspect":
            code = 0 if command[3] in self.containers else 1
        elif verb == "create":
            root = next(value.split("=", 1)[1] for value in command if value.startswith(container.KEPT + "="))
            volume = command[command.index("--mount") + 1].split("source=")[1].split(",")[0]
            self.containers[command[command.index("--name") + 1]] = (root, volume)
            self.volumes.add(volume)
        elif verb == "rm":
            for name in command[3:]:
                self.containers.pop(name, None)
        elif verb == "volume rm":
            code = 1 if any(volume == command[3] for _, volume in self.containers.values()) else 0
            self.volumes -= {command[3]} if code == 0 else set()
        elif verb == "ps" and any(value.startswith("volume=") for value in command):
            wanted = next(value for value in command if value.startswith("volume=")).split("=")[1]
            out = "".join(f"{name}\n" for name, (_, volume) in self.containers.items() if volume == wanted)
        elif verb == "ps":  # only the inputs containers carry the export root they copy
            out = "".join(f"{name}\t{root}\t{volume}\n"  # the newest first, as `docker ps` lists them
                          for name, (root, volume) in reversed(self.containers.items()) if root)
        return subprocess.CompletedProcess(command, code, out, "no space" if code else "")


class InputsVolumeTests(unittest.TestCase):
    """#5907, #6190: on Docker Desktop an export is copied into an inputs volume the stages read, once for as long
    as the export stays what it is; elsewhere the stages read the export itself. If this fails, every replay of a
    cached export copies it again, or a replay reads the copy of an export that changed since."""

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.enterContext(patch.object(tempfile, "tempdir", str(self.tmp)))  # the lock files and the volumes' owner
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": ""}))
        self.enterContext(patch.dict(runtime_inputs._held, clear=True))
        self.root = self.tmp / "export"
        (self.root / "BTCUSDT").mkdir(parents=True)
        (self.root / "BTCUSDT" / "bars.parquet").write_bytes(b"bars")
        self.engine = Engine()
        self.enterContext(patch.object(runtime_inputs, "wanted", lambda: True))

    def replay(self, root: Path, fresh: bool = False):
        """One replay's use of the export at `root`: its stages' mount source, then its cleanup."""
        volume = runtime_inputs.mounted(IDENTITY, root, "replay-x-native", run=self.engine)
        runtime_inputs.release(root, kept=not fresh, run=self.engine)
        return volume

    def test_off_docker_desktop_a_stage_reads_the_export_itself(self):
        with patch.object(runtime_inputs, "wanted", lambda: False):
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=self.fail), self.root)

    def test_an_export_is_copied_once_for_its_concurrent_stages_and_for_every_later_replay_of_it(self):
        import threading
        found = []
        threads = [threading.Thread(target=lambda: found.append(runtime_inputs.mounted(
            IDENTITY, self.root, "replay-x-native", run=self.engine))) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        volume, = set(found)
        self.assertEqual(self.engine.calls.count("cp"), 1)
        runtime_inputs.release(self.root, kept=True, run=self.engine)
        self.assertEqual(self.engine.containers, {container.keeper(volume): (str(self.root), volume.name)})
        (self.root / "lifecycle-evidence").mkdir()  # an export writes its evidence again, the same bytes, each time
        (self.root / "lifecycle-evidence" / "lifecycle.json").write_text("{}")
        second = self.replay(self.root)
        (self.root / "lifecycle-evidence" / "lifecycle.json").write_text("{}")
        os.utime(self.root / "lifecycle-evidence" / "lifecycle.json", ns=(1, 1))
        self.assertEqual(self.replay(self.root), second)
        self.assertEqual(self.engine.calls.count("cp"), 2)

    def test_an_export_that_changed_is_another_volume_and_the_earlier_one_goes_unless_a_process_holds_it(self):
        import fcntl
        first = self.replay(self.root)
        cases = {"a contract more": lambda: (self.root / "ETHUSDT").mkdir(),
                 "a small file's bytes": lambda: (self.root / "ETHUSDT" / "export.json").write_text("{}"),
                 "a large file written again": lambda: (
                     (self.root / "BTCUSDT" / "bars.parquet").write_bytes(b"bars" * runtime_inputs.SMALL),
                     os.utime(self.root / "BTCUSDT" / "bars.parquet", ns=(1, 1))),
                 "a large file's time": lambda: os.utime(self.root / "BTCUSDT" / "bars.parquet", ns=(2, 2))}
        for case, change in cases.items():
            with self.subTest(case=case):
                change()
                second = self.replay(self.root)
                self.assertNotEqual(second, first)
                self.assertEqual(self.engine.volumes, {second.name})
                first = second
        held = os.open(self.tmp / f"{first.name}.lock", os.O_RDWR)  # another process between two of its stages
        self.addCleanup(os.close, held)
        fcntl.flock(held, fcntl.LOCK_SH)
        (self.root / "SOLUSDT").mkdir()
        third = self.replay(self.root)
        self.assertEqual(self.engine.volumes, {first.name, third.name})
        fcntl.flock(held, fcntl.LOCK_UN)
        other = self.tmp / "other"
        other.mkdir()
        self.replay(other)  # the next fill under this temporary root
        self.assertEqual(len(self.engine.volumes), 2)
        self.assertNotIn(first.name, self.engine.volumes)

    def test_a_fresh_export_has_a_volume_of_its_own_that_goes_with_it(self):
        kept = self.replay(self.root)
        fresh = self.tmp / "market-export-x"
        shutil.copytree(self.root, fresh)
        volume = runtime_inputs.mounted(IDENTITY, fresh, "replay-y-native", run=self.engine)
        self.assertNotEqual(volume, kept)
        self.assertEqual(self.engine.volumes, {kept.name, volume.name})
        runtime_inputs.release(fresh, kept=False, run=self.engine)
        self.assertEqual((self.engine.volumes, list(self.engine.containers)), ({kept.name}, [container.keeper(kept)]))

    def test_what_a_killed_process_left_goes_at_the_next_fill(self):
        """Its half-filled volume and fill container, and the volume of a fresh export its guard removed."""
        gone, half = (container.Volume(container.inputs_volume_name(name)) for name in ("gone", "half"))
        self.engine.containers = {container.keeper(gone): (str(self.tmp / "market-export-gone"), gone.name),
                                  "replay-k-native-fill": (str(self.root), half.name)}
        self.engine.volumes = {gone.name, half.name}
        volume = self.replay(self.root)
        self.assertEqual(self.engine.volumes, {volume.name})

    def test_a_volume_a_stage_container_still_mounts_stays_with_its_keeper(self):
        """A stage its replay has not removed yet: removing the keeper alone would leave a volume nothing names."""
        fresh = self.tmp / "market-export-x"
        shutil.copytree(self.root, fresh)
        volume = runtime_inputs.mounted(IDENTITY, fresh, "replay-y-native", run=self.engine)
        self.engine.containers["replay-y-native"] = ("", volume.name)
        runtime_inputs.release(fresh, kept=False, run=self.engine)
        self.assertEqual(set(self.engine.containers), {container.keeper(volume), "replay-y-native"})
        del self.engine.containers["replay-y-native"]
        shutil.rmtree(fresh)
        self.replay(self.root)
        self.assertNotIn(volume.name, self.engine.volumes)

    def test_the_volumes_no_process_holds_stay_up_to_a_size_the_newest_first(self):
        roots = [self.tmp / f"cache-{n}" for n in range(3)]
        for root in roots:
            root.mkdir()
            (root / "bars.parquet").write_bytes(b"x" * 100)
        with patch.object(runtime_inputs, "KEPT_BYTES", 150):
            first, second, third = (self.replay(root) for root in roots)
        self.assertEqual(self.engine.volumes, {second.name, third.name})  # the one just filled, and 100 bytes more
        self.assertEqual(self.replay(roots[2]), third)

    def test_where_no_lock_excludes_another_process_the_stages_read_the_export(self):
        """A temporary root on a Docker Desktop bind mount and no TRADE_LOCKS: a refusal here would end the replay."""
        from shared import locks
        with patch.object(locks, "mount_type", lambda folder: container.DESKTOP_SHARE), \
                contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=self.fail), self.root)
        self.assertIn("LOCK_UNSAFE", said.getvalue())
        runtime_inputs.release(self.root, kept=True, run=self.fail)

    def test_a_docker_api_that_refuses_the_fill_leaves_the_stages_on_the_export(self):
        """The docker-api image pinned before the inputs volumes refuses the fill: the stages read the export."""
        def run(command, **kwargs):
            return subprocess.CompletedProcess(command, 1, "", "Error response from daemon: DOCKER_API_REFUSED: x")

        with contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=run), self.root)
            self.assertEqual(runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=self.fail), self.root)
        self.assertIn("bind mount", said.getvalue())
        runtime_inputs.release(self.root, kept=True, run=self.fail)
        self.assertNotIn(str(self.root), runtime_inputs._held)

    def test_a_failed_fill_leaves_no_volume_and_holds_none(self):
        self.engine.fails = "cp"
        with self.assertRaisesRegex(Refusal, "no space"):
            runtime_inputs.mounted(IDENTITY, self.root, "replay-x-native", run=self.engine)
        self.assertEqual((self.engine.volumes, self.engine.containers), (set(), {}))
        self.assertNotIn(str(self.root), runtime_inputs._held)


@unittest.skipUnless(IMAGE, "needs Docker and a local ghcr.io/qoeop/trade-runtime image")
class RealInputsVolumeTests(unittest.TestCase):
    def setUp(self):
        platform = subprocess.run(["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", IMAGE],
                                  capture_output=True, text=True, check=True).stdout.strip()
        self.identity = {**IDENTITY, "image_ref": IMAGE, "image_digest": IMAGE.split("@")[1], "platform": platform}
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.root, True)
        # A temporary root of its own: its volumes' owner, so the next fill's sweep sees no other process's.
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": "", "TMPDIR": str(self.root)}))
        (self.root / "export" / "BTCUSDT").mkdir(parents=True)
        (self.root / "export" / "BTCUSDT" / "export.json").write_text("{}")
        (self.root / "reports").mkdir()
        self.enterContext(patch.object(runtime_inputs, "wanted", lambda: True))
        self.volumes: list[str] = []
        self.addCleanup(lambda: [subprocess.run(command, capture_output=True) for volume in self.volumes for command in (
            ["docker", "rm", "--force", container.keeper(container.Volume(volume))], ["docker", "volume", "rm", volume])])

    def left(self, volume: str) -> bool:
        return subprocess.run(["docker", "volume", "inspect", volume], capture_output=True).returncode == 0

    def test_a_stage_reads_the_filled_volume_read_only_and_a_fresh_exports_release_removes_it(self):
        name = f"replay-inputs-test-{self.root.name}".lower().replace("_", "-")
        volume = runtime_inputs.mounted(self.identity, self.root / "export", name + "-native")
        self.volumes.append(volume.name)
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
        runtime_inputs.release(self.root / "export", kept=True)
        self.assertTrue(self.left(volume.name), "a cached export's volume stays for the next replay of it")
        self.assertEqual(runtime_inputs.mounted(self.identity, self.root / "export", name + "-native", run=self.inspects),
                         volume)
        runtime_inputs.release(self.root / "export", kept=False)
        self.assertFalse(self.left(volume.name))

    def inspects(self, command, **kwargs):
        self.assertEqual(command[:3], ["docker", "container", "inspect"], "the second replay copies nothing")
        return subprocess.run(command, **kwargs)

    def test_a_killed_process_leaves_a_volume_the_services_start_removes_and_no_other_roots(self):
        """#6190: a volume was left for good when the service stopped between a fill and the stages: no container
        mounted it, so the start's sweep never named it. Its keeper mounts it now; another root's stays."""
        from mcp_service import sweep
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
        self.volumes.append(volume)
        self.assertTrue(container.INPUTS_VOLUME.fullmatch(volume))
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=30)
        self.assertTrue(self.left(volume), "between its fill and its stages")
        other = tempfile.mkdtemp(dir=self.root)
        self.assertEqual(sweep.containers(Path(other)), 0)
        self.assertTrue(self.left(volume), "another root's volume")
        self.assertEqual(sweep.containers(self.root), 1)
        self.assertFalse(self.left(volume))
