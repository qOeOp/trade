"""The long tools as tasks (docs/plans/product-distribution-20261208.zh.md §5.4, §5.7): a call of a LONG tool
(tools.LONG) answers a task id at once, and task_status, task_result and task_cancel follow it.

A task's state lives in this process only, never in the ledger: a restart forgets every task, and the commands it was
running end as the command line's own interrupt ends them (a replay seals its trial as interrupted on SIGTERM, which
`stop` sends), so what they recorded is read from the ledger (`research runs`). Tasks run in submission order, as
many at once as the Docker engine's memory holds replay stages at their limit (runtime.container.STAGE_MEMORY_BYTES:
a replay runs one stage at a time); `line history` sizes its own width by that memory, so it runs alone. A task
of in-process work instead of a command (market.py's watch) starts at once and holds no slot. The entry's `task_hold`
holds `line history` for the services' upgrade, which waits for every task to end (shared.locks.hold, #5898).
"""

from __future__ import annotations

import contextlib
import os
import secrets
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

from mcp_service import tools
from runtime.container import STAGE_MEMORY_BYTES
from shared.errors import Refusal
from shared.refusals import refuse

MARGIN = 2**30  # the engine's own memory beside its containers (replay.history.MARGIN)
ALONE = frozenset({("line", "history")})  # a tool that fills the engine's memory itself
WAITING = 16  # tasks queued or running at most; another is refused TASK_LIMIT
KEPT = 64  # tasks remembered at most; the oldest finished one is forgotten first
PROGRESS_BYTES = 4096  # the end of a running command's stderr task_status answers
GRACE_SECONDS = 50  # a stop waits this long for the commands it sent SIGTERM (compose's stop_grace_period is 60 s)

HOLD = "task_hold"  # the entry's: its upgrade is pending (shared.locks.hold)
ID = {"type": "string", "pattern": "^t-[0-9a-f]{12}$", "description": "the task_id a long tool's call answered"}
# The tools that follow a task, beside the command tools.
TOOLS = {
    "task_status": ("The state of one task, or of every task this service remembers: queued, running (with the end "
                    "of the command's stderr as progress) or finished (and whether its result is an error).",
                    {"type": "object", "properties": {"task_id": ID}, "additionalProperties": False}, False),
    "task_result": ("A finished task's result: the command's own JSON, or its refusal as an error result; refused "
                    "TASK_RUNNING while it runs.",
                    {"type": "object", "properties": {"task_id": ID}, "required": ["task_id"],
                     "additionalProperties": False}, False),
    "task_cancel": ("Stop a task: one still queued never starts (TASK_CANCELLED); a running command gets SIGTERM and "
                    "ends as its command line's interrupt does, a replay sealing its trial as interrupted "
                    "(TASK_INTERRUPTED unless the command answered). task_result then has its result.",
                    {"type": "object", "properties": {"task_id": ID}, "required": ["task_id"],
                     "additionalProperties": False}, True),
    HOLD: ("The entry's, which lists it to no client: the services' upgrade is pending, so for the next hours (each "
           "call renews it) a running `line history` starts no other segment and ends with the rest left; nothing "
           "running stops. The upgrade recreates the services without it (#5898).",
           {"type": "object", "properties": {}, "additionalProperties": False}, True),
}


def engine_bytes() -> int:
    """The memory of the Docker engine (`docker info` MemTotal: the VM's on Docker Desktop), 0 when it does not
    answer."""
    try:
        return int(subprocess.run(["docker", "info", "--format", "{{.MemTotal}}"], capture_output=True, text=True,
                                  check=True, timeout=60).stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def slots(memory: int) -> int:
    """How many replay stages at their limit `memory` bytes of the engine hold, at least one."""
    return max(1, (memory - MARGIN) // STAGE_MEMORY_BYTES)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass
class Task:
    id: str
    tool: tools.Tool
    arguments: dict[str, Any]
    submitted: str = field(default_factory=_now)
    state: str = "queued"  # queued, running, finished
    started: str | None = None
    since: float | None = None  # monotonic, when it started
    finished: str | None = None
    weight: int = 0  # the slots it holds while running
    process: subprocess.Popen | None = None
    stderr: int | None = None  # a duplicate of its stderr file's descriptor, while it runs
    answer: Any = None
    error: bool = False
    cancelled: bool = False
    signalled: bool = False  # the service sent its command SIGTERM (task_cancel, stop)
    outputs: frozenset[str] = frozenset()  # the workspace paths its --output makes, claimed until it finishes
    work: Callable[[], tuple[Any, bool]] | None = None  # in-process work run instead of the tool's command
    progress: Callable[[], list[str]] | None = None  # the in-process work's progress, as stderr's tail is a command's

    def status(self) -> dict[str, Any]:
        found: dict[str, Any] = {"task_id": self.id, "tool": self.tool.name, "state": self.state,
                                 "submitted": self.submitted, "started": self.started, "finished": self.finished}
        if self.state == "running":
            found["seconds"] = round(time.monotonic() - (self.since or time.monotonic()))
            found["progress"] = self._progress()
        if self.state == "finished":
            found["error"] = self.error
        return found

    def _progress(self) -> list[str]:
        if self.progress is not None:
            return self.progress()
        if self.stderr is None:
            return []
        with contextlib.suppress(OSError):
            size = os.fstat(self.stderr).st_size
            tail = os.pread(self.stderr, PROGRESS_BYTES, max(0, size - PROGRESS_BYTES))
            lines = tail.decode(errors="replace").splitlines()
            return lines[1:] if size > PROGRESS_BYTES else lines  # the first may be cut
        return []


class Tasks:
    """The tasks of one service: `workspace` and `service` as tools.call takes them; `memory` answers the engine's
    memory in bytes (engine_bytes), read as each task waits to start."""

    def __init__(self, workspace: Path, service: dict[str, str] | None = None, memory=engine_bytes) -> None:
        self.workspace, self.service, self.memory = workspace, service, memory
        self.notes: Callable[[str], str] | None = None  # tools.call's `notes`, which the server sets (wording.py)
        self._lock = threading.Condition()
        self._tasks: dict[str, Task] = {}
        self._queue: list[Task] = []  # waiting, in submission order
        self._held = 0
        self._threads: list[threading.Thread] = []
        self._stopping = False

    def submit(self, tool: tools.Tool, arguments: dict[str, Any],
               work: Callable[[Callable[[], bool]], Callable[[], tuple[Any, bool]]] | None = None,
               progress: Callable[[], list[str]] | None = None) -> tuple[dict[str, Any], bool]:
        """(the new task's status, False), or a refusal (USAGE_ERROR for arguments outside the schema, TASK_LIMIT).
        `work`, called at once with whether the task is to stop, answers the in-process work the task runs instead
        of the tool's command, and `progress` the lines task_status answers while it runs."""
        try:
            jsonschema.validate(arguments, tool.schema)
            outputs = frozenset(tools._in_workspace(arguments[action.dest], self.workspace, action)
                                for action in tool.actions if "--output" in action.option_strings
                                and action.dest in arguments)
        except jsonschema.ValidationError as invalid:
            return refuse("USAGE_ERROR", f"{tool.name}: {invalid.message}",
                          expected=", ".join(tool.schema["properties"]) or "no arguments").as_dict(), True
        except Refusal as refusal:
            return refusal.as_dict(), True
        except (ValueError, UnicodeError) as invalid:  # a NUL byte or a lone surrogate in a path
            return refuse("USAGE_ERROR", f"{tool.name}: {invalid}").as_dict(), True
        with self._lock:
            # Checked here, not only when it starts: a task that ran would otherwise lose its result to PATH_EXISTS
            # when its output is copied in after another task's.
            taken = sorted(path for path in outputs if os.path.lexists(path) or any(
                path in task.outputs for task in self._tasks.values() if task.state != "finished"))
            if taken:
                return refuse("PATH_EXISTS", f"--output {', '.join(taken)} already exists or another task makes it",
                              missing=("--output",), expected="a path that does not exist yet").as_dict(), True
            if self._stopping:
                return refuse("TASK_LIMIT", "the service is stopping").as_dict(), True
            if sum(task.state != "finished" for task in self._tasks.values()) >= WAITING:
                return refuse("TASK_LIMIT", f"{WAITING} tasks are queued or running").as_dict(), True
            finished = [key for key, task in self._tasks.items() if task.state == "finished"]
            while len(self._tasks) >= KEPT and finished:
                del self._tasks[finished.pop(0)]
            task = Task(f"t-{secrets.token_hex(6)}", tool, arguments, outputs=outputs, progress=progress)
            if work is not None:
                try:
                    task.work = work(lambda: task.cancelled or self._stopping)
                except OSError as failed:
                    return refuse("TOOL_FAILED", f"{tool.name}: {failed}").as_dict(), True
                task.state, task.started, task.since = "running", _now(), time.monotonic()
            self._tasks[task.id] = task
            if work is None:
                self._queue.append(task)
        thread = threading.Thread(target=self._run, args=(task,), name=task.id, daemon=True)
        self._threads = [*[item for item in self._threads if item.is_alive()], thread]
        thread.start()
        return {**task.status(), "next_actions": [f"task_status task_id={task.id} for its progress, task_result "
                                                  f"task_id={task.id} once it has finished"]}, False

    def _run(self, task: Task) -> None:
        try:
            if task.work is not None:
                answer, error = task.work()
            elif not self._wait(task):
                return
            else:
                answer, error = tools.call(task.tool, task.arguments, self.workspace, self.service,
                                           started=lambda process, stderr: self._started(task, process, stderr),
                                           notes=self.notes)
        except Exception as failed:  # noqa: BLE001 - a task's own failure is its result, not the service's
            answer, error = refuse("TOOL_FAILED", f"{task.tool.name}: {failed}").as_dict(), True
        with self._lock:
            if task.signalled and isinstance(answer, dict) and answer.get("code") == "TOOL_FAILED":
                # A replay sealed as interrupted on SIGTERM exits 143 with no JSON (replay.entry).
                answer = refuse("TASK_INTERRUPTED", f"task {task.id} was stopped with SIGTERM: "
                                f"{answer['message']}").as_dict()
            if task.stderr is not None:
                os.close(task.stderr)
            task.stderr, task.process = None, None
            self._held -= task.weight
            self._finish(task, answer, error)

    def _wait(self, task: Task) -> bool:
        """Whether `task` got its slots: it is first in the queue and they are free (or nothing runs)."""
        while True:
            room = slots(self.memory())
            with self._lock:
                if task.cancelled:
                    return False
                weight = room if (task.tool.noun, task.tool.verb) in ALONE else 1
                if self._queue[0] is task and (self._held == 0 or self._held + weight <= room):
                    self._queue.pop(0)
                    self._held += weight
                    task.weight, task.state, task.started, task.since = weight, "running", _now(), time.monotonic()
                    self._lock.notify_all()
                    return True
                self._lock.wait(30)  # woken when a task ends; else the engine's memory is read again

    def _started(self, task: Task, process: subprocess.Popen, stderr: Any) -> None:
        with self._lock:
            task.process, task.stderr = process, os.dup(stderr.fileno())
            if task.cancelled or self._stopping:
                self._terminate(task)

    def _finish(self, task: Task, answer: Any, error: bool) -> None:
        task.answer, task.error, task.state, task.finished = answer, error, "finished", _now()
        self._lock.notify_all()

    def status(self, task_id: str | None = None) -> tuple[Any, bool]:
        with self._lock:
            if task_id is None:
                return {"tasks": [task.status() for task in self._tasks.values()]}, False
            task = self._tasks.get(task_id)
            return (self._unknown(task_id), True) if task is None else (task.status(), False)

    def result(self, task_id: str) -> tuple[Any, bool]:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return self._unknown(task_id), True
            if task.state != "finished":
                return refuse("TASK_RUNNING", f"task {task_id} is {task.state}").as_dict(), True
            return task.answer, task.error

    def cancel(self, task_id: str) -> tuple[Any, bool]:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return self._unknown(task_id), True
            if task.state == "queued":
                task.cancelled = True
                self._queue.remove(task)
                self._finish(task, refuse("TASK_CANCELLED", f"task {task_id} was cancelled before it started")
                             .as_dict(), True)
            elif task.state == "running" and not task.cancelled:
                task.cancelled = True
                if task.process is not None:
                    self._terminate(task)
            return task.status(), False

    def stop(self, grace: float = GRACE_SECONDS) -> None:
        """Start nothing more, send every running command SIGTERM, and wait up to `grace` seconds for them."""
        with self._lock:
            self._stopping = True
            for task in self._tasks.values():
                if task.state == "queued":
                    task.cancelled = True
                elif task.process is not None:
                    self._terminate(task)
            self._queue.clear()
            self._lock.notify_all()
        deadline = time.monotonic() + grace
        for thread in self._threads:
            thread.join(max(0.0, deadline - time.monotonic()))

    @staticmethod
    def _terminate(task: Task) -> None:
        if task.process is not None:  # every caller holds the lock and has seen it running
            task.signalled = True
            task.process.send_signal(signal.SIGTERM)

    @staticmethod
    def _unknown(task_id: str) -> dict[str, Any]:
        return refuse("TASK_UNKNOWN", f"no task {task_id} in this service").as_dict()
