"""The long tools as tasks: a call answers a task id at once, the command runs without the call's time limit, its
progress and result are read by task tools, tasks start in order, a bounded number at once and a history
test among them, and a cancel or a stop ends a running command with SIGTERM. If this fails, an Agent's replay either
times out its client, cannot be followed or fetched, or holds back every other task behind one."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.request

import anyio
import mcp

from cli.main import COMMANDS, build_parser
from mcp_service import server, tasks, tools
from shared import locks

# A command that says it started, then waits for its release file, as a replay waits for its stages; on SIGTERM it
# exits 143 with no JSON, as a replay sealed as interrupted does (replay.entry).
SCRIPT = """
import json, pathlib, signal, sys, time
def interrupted(*_):
    sys.exit(143)
signal.signal(signal.SIGTERM, interrupted)
release = pathlib.Path(sys.argv[1]) / sys.argv[2]
print("started " + sys.argv[2], file=sys.stderr, flush=True)
while not release.exists():
    time.sleep(0.05)
print(json.dumps({"argv": sys.argv[3:]}))
"""


def registry() -> dict[str, tools.Tool]:
    return tools.registry(COMMANDS, build_parser())


class TaskTests(unittest.TestCase):
    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        patcher = patch.object(tools, "command", self.command)
        patcher.start()
        self.addCleanup(patcher.stop)

    def command(self, line: list[str]) -> list[str]:
        """The stand-in command, released by the file named as its first option (release)."""
        return [sys.executable, "-c", SCRIPT, str(self.home), line[2], *line]

    def tasks(self, running: int = 3) -> tasks.Tasks:
        found = tasks.Tasks(self.home, running=running)
        self.addCleanup(found.stop, 5)
        return found

    def release(self, label: str) -> None:
        (self.home / label).touch()

    def until(self, check, seconds: float = 10.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            found = check()
            if found:
                return found
            time.sleep(0.05)
        self.fail("timed out")

    def state(self, found: tasks.Tasks, task_id: str) -> dict:
        status, error = found.status(task_id)
        self.assertFalse(error, status)
        return status

    def test_a_call_answers_a_task_and_its_result_is_the_commands(self) -> None:
        found = self.tasks()
        with patch.object(tools, "TIMEOUT_SECONDS", 0.2):
            submitted, error = found.submit(registry()["replay_reproduce"], {"trial_id": 7, "output": "out"})
            self.assertFalse(error, submitted)
            self.assertIn(submitted["state"], ("queued", "running"))
            task_id = submitted["task_id"]
            running = self.until(lambda: (status := self.state(found, task_id))["progress"] and status)
            self.assertEqual(running["state"], "running")
            self.assertEqual(running["progress"], ["started --trial-id=7"])
            refused, error = found.result(task_id)
            self.assertTrue(error)
            self.assertEqual(refused["code"], "TASK_RUNNING")
            time.sleep(0.5)  # past the call's time limit, which a task has none of
            self.release("--trial-id=7")
            self.until(lambda: self.state(found, task_id)["state"] == "finished")
        answer, error = found.result(task_id)
        self.assertFalse(error, answer)
        self.assertEqual(answer["argv"][:3], ["replay", "reproduce", "--trial-id=7"])
        self.assertTrue(answer["argv"][3].startswith("--output="))

    def test_arguments_outside_the_schema_start_no_task(self) -> None:
        found = self.tasks()
        answer, error = found.submit(registry()["replay_run"], {"candidate": "a@1"})
        self.assertTrue(error)
        self.assertEqual(answer["code"], "USAGE_ERROR")
        self.assertEqual(found.status()[0]["tasks"], [])

    def test_runner_arguments_follow_the_options(self) -> None:
        found = self.tasks()
        submitted, _ = found.submit(registry()["replay_run"], {"candidate": "a@1", "registration": 3,
                                                               "runner": ["--start", "2024-01-01T00:00Z"]})
        self.release("--candidate=a@1")
        self.until(lambda: self.state(found, submitted["task_id"])["state"] == "finished")
        answer, error = found.result(submitted["task_id"])
        self.assertFalse(error, answer)
        self.assertEqual(answer["argv"], ["replay", "run", "--candidate=a@1", "--registration=3", "--", "--start",
                                          "2024-01-01T00:00Z"])

    def test_tasks_start_in_order_as_slots_free(self) -> None:
        found = self.tasks(running=2)
        tool = registry()["replay_reproduce"]
        ids = [found.submit(tool, {"trial_id": index + 1, "output": f"out{index}"})[0]["task_id"]
               for index in range(3)]
        self.until(lambda: [self.state(found, task_id)["state"] for task_id in ids] == ["running", "running", "queued"])
        self.release("--trial-id=2")
        self.until(lambda: self.state(found, ids[2])["state"] == "running")
        self.assertEqual(self.state(found, ids[0])["state"], "running")

    def test_a_history_test_is_one_task_among_others(self) -> None:
        """#5920: a line history's segments wait for room in the host's replay reservations (replay.room), as every
        replay does. If this fails, one session's line history stalls every other session's tasks for hours.
        #6181: a replay that runs may only be waiting there, so a task that takes no room needs none of the replays'
        slots. If this fails, a finished replay's report cannot be read until a replay ends."""
        found = self.tasks(running=3)
        replay = found.submit(registry()["replay_reproduce"], {"trial_id": 1, "output": "out"})[0]["task_id"]
        history = found.submit(registry()["line_history"], {"line": "ema"})[0]["task_id"]
        later = found.submit(registry()["replay_reproduce"], {"trial_id": 2, "output": "out2"})[0]["task_id"]
        queued = found.submit(registry()["replay_reproduce"], {"trial_id": 3, "output": "out3"})[0]["task_id"]
        read = found.submit(registry()["replay_report"], {"trial_id": 4})[0]["task_id"]
        self.until(lambda: [self.state(found, task_id)["state"] for task_id in (replay, history, later, queued, read)]
                   == ["running"] * 3 + ["queued", "running"])
        for name in ("--trial-id=1", "--line=ema", "--trial-id=2", "--trial-id=3", "--trial-id=4"):
            self.release(name)

    def test_queued_replays_refuse_no_market_read_and_reads_push_out_no_replay(self) -> None:
        """#6458: the market reads were answered as calls whatever the replays did."""
        found = self.tasks(running=1)
        with patch.object(tasks, "WAITING", 2), patch.object(tasks, "KEPT", 2):
            replays = [found.submit(registry()["replay_reproduce"], {"trial_id": index, "output": f"out{index}"})[0]["task_id"]
                       for index in (1, 2)]
            for line in ("a", "b", "c"):
                self.release(f"--line={line}")
                read, error = found.submit(registry()["research_status"], {"line": line})
                self.assertFalse(error, read)
                self.until(lambda read=read: self.state(found, read["task_id"])["state"] == "finished")
            self.assertEqual([self.state(found, task_id)["state"] for task_id in replays], ["running", "queued"])
            refused, error = found.submit(registry()["replay_report"], {"trial_id": 4})
            self.assertEqual((refused["code"], error), ("TASK_LIMIT", True))
            for index in (1, 2):
                self.release(f"--trial-id={index}")
                self.until(lambda index=index: self.state(found, replays[index - 1])["state"] == "finished")
            for line in ("a", "b", "c"):
                found.submit(registry()["research_status"], {"line": line})
            self.assertFalse(found.result(replays[0])[1])

    def test_a_watch_takes_no_commands_slot(self) -> None:
        found = self.tasks(running=1)
        ended = threading.Event()
        self.addCleanup(ended.set)
        found.submit(registry()["line_history"], {"line": "w"}, work=lambda stopped: lambda: (ended.wait(20), False))
        for bound in ("while the watch runs", "after it ended"):
            first, second = (found.submit(registry()["line_history"], {"line": f"{line}-{len(bound)}"})[0]["task_id"]
                             for line in ("a", "b"))
            self.until(lambda: self.state(found, first)["progress"])
            self.assertEqual(self.state(found, second)["state"], "queued", bound)
            for line in ("a", "b"):
                self.release(f"--line={line}-{len(bound)}")
            self.until(lambda: self.state(found, second)["state"] == "finished")
            ended.set()

    def test_a_cancel_ends_a_queued_task_before_it_starts_and_a_running_one_with_sigterm(self) -> None:
        found = self.tasks(running=1)
        tool = registry()["replay_reproduce"]
        running = found.submit(tool, {"trial_id": 1, "output": "out"})[0]["task_id"]
        queued = found.submit(tool, {"trial_id": 2, "output": "out2"})[0]["task_id"]
        self.until(lambda: self.state(found, running)["progress"])
        found.cancel(queued)
        answer, error = found.result(queued)
        self.assertEqual((answer["code"], error), ("TASK_CANCELLED", True))
        found.cancel(running)
        self.until(lambda: self.state(found, running)["state"] == "finished")
        answer, error = found.result(running)
        self.assertEqual((answer["code"], error), ("TASK_INTERRUPTED", True))
        self.assertEqual(answer["write_status"], "unknown", "a replay sealed as interrupted has written (#5971)")
        self.assertIn("research state", answer["next_actions"][0])

    def test_a_cancel_while_a_finished_replay_s_output_is_copied_keeps_its_result(self) -> None:
        found, copying, cancelled = self.tasks(), threading.Event(), threading.Event()

        def lost(*_, **__):
            copying.set()
            cancelled.wait(20)
            raise OSError("disk full")
        with patch.object(tools.Staging, "copy_out", lost):
            task = found.submit(registry()["replay_reproduce"], {"trial_id": 1, "output": "out"})[0]["task_id"]
            self.release("--trial-id=1")
            self.assertTrue(copying.wait(20))
            found.cancel(task)
            cancelled.set()
            answer, error = found.result(task, 20)
        self.assertEqual((answer["code"], answer["write_status"], error), ("TOOL_FAILED", "written", True))
        self.assertIn("--trial-id=1", answer["answer"]["argv"], "the finished replay's result is lost (#6605)")

    def test_a_read_with_wait_seconds_answers_once_the_task_ends(self) -> None:
        # The service sends no notice when a task ends: an Agent that cannot wait reads blindly, and in one session
        # read its tasks 78 minutes after they had ended (#5975).
        found = self.tasks()
        running = found.submit(registry()["line_history"], {"line": "ema"})[0]["task_id"]
        self.until(lambda: self.state(found, running)["progress"])
        self.assertEqual(found.result(running, 0.2)[0]["code"], "TASK_RUNNING")
        timer = threading.Timer(0.5, self.release, ("--line=ema",))
        timer.start()
        self.addCleanup(timer.cancel)
        started = time.monotonic()
        answer, error = found.result(running, 20)
        self.assertFalse(error, answer)
        self.assertLess(time.monotonic() - started, 10, "the wait ran past the task's end")
        self.assertEqual(found.status(running, 20)[0]["state"], "finished")
        self.assertLess(tasks.WAIT_SECONDS, 55, "over the entry's bound for a forwarded call")

    def test_a_stop_ends_running_commands_with_sigterm(self) -> None:
        found = self.tasks()
        running = found.submit(registry()["line_history"], {"line": "ema"})[0]["task_id"]
        self.until(lambda: self.state(found, running)["progress"])
        found.stop(10)
        self.assertEqual(found.result(running)[0]["code"], "TASK_INTERRUPTED")
        answer, error = found.submit(registry()["line_history"], {"line": "ema"})
        self.assertEqual((answer["code"], error), ("TASK_LIMIT", True))

    def test_an_output_another_task_makes_or_that_exists_is_refused_at_submit(self) -> None:
        found = self.tasks(running=1)
        tool = registry()["replay_reproduce"]
        self.assertFalse(found.submit(tool, {"trial_id": 1, "output": "out"})[1])
        (self.home / "made").mkdir()
        for output in ("out", "./out", "made"):
            answer, error = found.submit(tool, {"trial_id": 2, "output": output})
            self.assertEqual((answer["code"], error), ("PATH_EXISTS", True), output)
        reviewed = next(each for each in registry().values() if "--review" in {
            option for action in each.actions for option in action.option_strings})
        with patch.object(tasks.jsonschema, "validate"):  # its other arguments are not read here
            answer, error = found.submit(reviewed, {"review": "made"})
        self.assertEqual((answer["code"], answer["missing"], error), ("PATH_EXISTS", ["--review"], True), "#6940")
        answer, error = found.submit(tool, {"trial_id": 2, "output": "../elsewhere"})
        self.assertEqual((answer["code"], error), ("USAGE_ERROR", True))
        self.release("--trial-id=1")

    def test_an_unknown_task_is_refused(self) -> None:
        found = self.tasks()
        for answer, error in (found.status("t-000000000000"), found.result("t-000000000000"),
                              found.cancel("t-000000000000")):
            self.assertEqual((answer["code"], error), ("TASK_UNKNOWN", True))

    def test_the_tasks_waiting_are_bounded(self) -> None:
        found = self.tasks(running=1)
        with patch.object(tasks, "WAITING", 2):
            for index in range(2):
                self.assertFalse(found.submit(registry()["replay_reproduce"],
                                              {"trial_id": index + 1, "output": f"o{index}"})[1])
            answer, error = found.submit(registry()["replay_reproduce"], {"trial_id": 3, "output": "o3"})
        self.assertEqual((answer["code"], error), ("TASK_LIMIT", True))


# The service as `python -m mcp_service` starts it, its commands the stand-in below: it says it started, and on
# SIGTERM takes a second to seal, as a replay does, and says so.
SERVICE = """
import sys
from mcp_service import server, tools
tools.command = lambda line: [sys.executable, "-c", sys.argv[3], sys.argv[1]]
raise SystemExit(server.main(["--port", sys.argv[2], "--workspace", sys.argv[1]]))
"""
SEALING = """
import os, pathlib, signal, sys, time
home = pathlib.Path(sys.argv[1])
def interrupted(*_):
    time.sleep(1)
    (home / "sealed").touch()
    sys.exit(143)
signal.signal(signal.SIGTERM, interrupted)
(home / "started").write_text(str(os.getpid()))
while True:
    time.sleep(0.05)
"""


class ServiceStopTests(unittest.TestCase):
    def test_sigterm_stops_the_tasks_and_a_waiting_read_does_not_hold_it_back(self) -> None:
        """#6191: SIGTERM is what `docker stop`, compose and a host restart send. If this fails, the service ends
        without a signal to its commands, so a replay runs on alone and its trial keeps no capture, or a client
        waiting in task_result spends the stop's grace period."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        service = subprocess.Popen([sys.executable, "-c", SERVICE, home.name, str(port), SEALING],
                                   cwd=Path(__file__).parents[2], env={**os.environ, "TMPDIR": home.name})
        self.addCleanup(service.wait)
        self.addCleanup(service.kill)

        def call(tool: str, arguments: dict, answers: list) -> None:
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": tool, "arguments": arguments}}).encode()
            request = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", body, {
                "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
            with urllib.request.urlopen(request, timeout=60) as answer:
                answers.append(json.loads(answer.read())["result"]["structuredContent"])

        def until(condition) -> None:
            deadline = time.monotonic() + 60
            while not condition():
                self.assertIsNone(service.poll(), "the service ended")
                self.assertLess(time.monotonic(), deadline, "timed out")
                time.sleep(0.05)

        def serves() -> bool:
            with socket.socket() as probe:
                return probe.connect_ex(("127.0.0.1", port)) == 0

        until(serves)
        submitted, read = [], []
        call("line_history", {"line": "ema"}, submitted)
        started = Path(home.name) / "started"
        until(started.exists)
        self.addCleanup(lambda: os.kill(int(started.read_text()), signal.SIGKILL) if not sealed.exists() else None)
        sealed = Path(home.name) / "sealed"
        reader = threading.Thread(target=call, args=("task_result", {"task_id": submitted[0]["task_id"],
                                                                     "wait_seconds": tasks.WAIT_SECONDS}, read))
        reader.start()
        time.sleep(1)  # the read is waiting in the service
        began = time.monotonic()
        service.send_signal(signal.SIGTERM)
        time.sleep(0.3)
        if service.poll() is None:  # a second one, as two stops that overlap send, while the command still seals
            service.send_signal(signal.SIGTERM)
        code = service.wait(60)
        self.assertTrue(sealed.exists(), "the command was not sent SIGTERM and waited for")
        self.assertLess(time.monotonic() - began, 15, "the stop waited for the read")
        self.assertEqual(code, 0)
        reader.join(10)
        self.assertEqual(read[0]["code"], "TASK_RUNNING")


class ServerTaskTests(unittest.TestCase):
    """A long tool and the task tools through an MCP client, as an Agent sees them."""

    def test_a_long_tool_answers_a_task_the_task_tools_follow(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            script = "import json, sys; print(json.dumps({'argv': sys.argv[1:]}))"
            found = tasks.Tasks(Path(home), running=1)

            async def session():
                async with mcp.Client(server.build(Path(home), tasks=found)) as client:
                    listed = {tool.name: tool for tool in (await client.list_tools()).tools}
                    submitted = await client.call_tool("line_history", {"line": "ema"})
                    task_id = json.loads(submitted.content[0].text)["task_id"]
                    for _ in range(200):
                        status = json.loads((await client.call_tool("task_status", {"task_id": task_id}))
                                            .content[0].text)
                        if status["state"] == "finished":
                            break
                        await anyio.sleep(0.05)
                    await client.call_tool("line_history", {"line": "ema"})  # a finished task outlives the next submit
                    cancelled = await client.call_tool("task_cancel", {"task_id": task_id})
                    self.assertFalse(cancelled.is_error, cancelled.content[0].text)
                    return listed, submitted, await client.call_tool("task_result", {"task_id": task_id}), \
                        await client.call_tool("task_result", {"task_id": "nope"})

            with patch.object(tools, "command", lambda line: [sys.executable, "-c", script, *line]):
                listed, submitted, result, invalid = anyio.run(session)
            found.stop(5)
        self.assertLessEqual({"task_status", "task_result", "task_cancel"}, set(listed))
        self.assertTrue(listed["task_status"].annotations.read_only_hint)
        self.assertFalse(listed["task_cancel"].annotations.read_only_hint)
        self.assertIn("task_status", listed["line_history"].description)
        self.assertFalse(submitted.is_error)
        answer = json.loads(submitted.content[0].text)
        self.assertIn(f"`task_result(task_id={answer['task_id']}, wait_seconds={tasks.WAIT_SECONDS})`",
                      answer["next_actions"][0])
        self.assertFalse(result.is_error)
        self.assertEqual(json.loads(result.content[0].text)["argv"], ["line", "history", "--line=ema"])
        self.assertTrue(invalid.is_error)
        self.assertEqual(json.loads(invalid.content[0].text)["code"], "USAGE_ERROR")

    def test_the_entrys_hold_marks_the_upgrade_pending_where_line_history_reads_it(self) -> None:
        """#5898: the entry holds the services' long work for their upgrade through task_hold. If this fails, a line
        history never learns of the pending upgrade and keeps the services busy."""
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "locks"

            async def session():
                async with mcp.Client(server.build(Path(home), tasks=tasks.Tasks(Path(home)))) as client:
                    return [tool.name for tool in (await client.list_tools()).tools], \
                        await client.call_tool(tasks.HOLD, {})

            with patch.dict(os.environ, {"TRADE_LOCKS": str(folder)}):
                listed, answer = anyio.run(session)
            self.assertNotIn(tasks.HOLD, listed, "an older entry offers every listed tool to its client")
            self.assertEqual((answer.is_error, json.loads(answer.content[0].text)), (False, {"held": True}))
            self.assertTrue(locks.held(folder))
            os.utime(folder / locks.HOLD, (0, 0))
            self.assertFalse(locks.held(folder), "a hold the entry no longer renews lapses")


if __name__ == "__main__":
    unittest.main()
