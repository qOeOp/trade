"""The long tools as tasks (docs/plans/product-distribution-20261208.zh.md §5.4, §5.7): a call of a long tool
(tools.LONG, tools.LONG_READS) answers a task id at once, and task_status, task_result and task_cancel follow it.

A task's state lives in this process only, never in the ledger: a restart forgets every task, and the commands it was
running end as the command line's own interrupt ends them (a replay seals its trial as interrupted on SIGTERM, which
`stop` sends), so what they recorded is read from the ledger (`research state`). Tasks run in submission order, at
most RUNNING commands at once, a bound on this service's own processes: what bounds the replays' memory in the
Docker engine is the host's replay reservations, in which each replay, a `line history`'s segments included, and a
registration's identity probe wait in their command for room, saying so in its progress (replay.room, #5920); so those tasks (tools.ROOM), the market reads (tools.LONG_READS) and the
others are each counted and ordered among their own, and a report read starts beside six replays (#6181). A task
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
from shared.errors import Refusal
from shared.refusals import refuse

# Commands of each kind (tools.ROOM, the others; READING for the market reads) running at once at most, each a
# process of this service, whose memory is capped (compose's mcp): the replays' memory is the host's replay
# reservations' (replay.room). The width the 98 GiB engine gave before #5920.
RUNNING = 6
WAITING = 16  # tasks queued or running at most, and as many market reads; another is refused TASK_LIMIT
KEPT = 64  # tasks remembered at most, and as many market reads; the oldest finished one is forgotten first
READING = 4  # market reads (tools.LONG_READS) running at once at most: as many as ran as calls (server.CALLS)
PROGRESS_BYTES = 4096  # the end of a running command's stderr task_status answers
GRACE_SECONDS = tools.GRACE_SECONDS  # a stop waits this long for the commands it sent SIGTERM

HOLD = "task_hold"  # unlisted, the entry's alone: its upgrade is pending (shared.locks.hold)
ID = {"type": "string", "pattern": "^t-[0-9a-f]{12}$", "description": "the task_id a long tool's call answered"}
# The longest wait of a task read: the service sends no notice when a task ends, so without it an Agent learns of the
# end only by reading again (#5975). The entry answers a forwarded call within 55 s, its join and checks included
# (entry/server.py CALL_SECONDS), under a client's 60 s per call.
WAIT_SECONDS = 40
WAIT = {"type": "integer", "minimum": 0, "maximum": WAIT_SECONDS,
        "description": f"seconds to wait for the task to finish before answering, at most {WAIT_SECONDS}; "
                       "it answers as soon as the task finishes (default 0: at once)"}
# The tools that follow a task, beside the command tools: (description, input schema, what it does).
TOOLS = {
    "task_status": ("The state of one task, or of every task this service remembers: queued, running (with the end "
                    "of the command's stderr as progress) or finished (and whether its result is an error). With "
                    "task_id and wait_seconds it answers once the task finishes or the wait ends.",
                    {"type": "object", "properties": {"task_id": ID, "wait_seconds": WAIT},
                     "additionalProperties": False}, tools.READS),
    "task_result": ("A finished task's result: the command's own JSON, or its refusal as an error result; refused "
                    "TASK_RUNNING while it runs, after waiting up to wait_seconds for it to finish.",
                    {"type": "object", "properties": {"task_id": ID, "wait_seconds": WAIT}, "required": ["task_id"],
                     "additionalProperties": False}, tools.READS),
    "task_cancel": ("Stop a task: one still queued never starts (TASK_CANCELLED); a running command gets SIGTERM and "
                    "ends as its command line's interrupt does, a replay sealing its trial as interrupted "
                    "(TASK_INTERRUPTED unless the command answered). task_result then has its result.",
                    {"type": "object", "properties": {"task_id": ID}, "required": ["task_id"],
                     "additionalProperties": False}, tools.ADDS),
}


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


def _kind(tool: tools.Tool) -> str:
    """The tasks counted and ordered among their own: those that wait for a replay's room, the market reads, the others."""
    command = (tool.noun, tool.verb)
    return "room" if command in tools.ROOM else "read" if command in tools.LONG_READS else "other"


class Tasks:
    """The tasks of one service: `workspace` and `service` as tools.call takes them; at most `running` commands of
    each kind run at once."""

    def __init__(self, workspace: Path, service: dict[str, str] | None = None, running: int = RUNNING) -> None:
        self.workspace, self.service, self.running = workspace, service, running
        self.words: tools.Words | None = None  # tools.call's `words`, which the server sets
        self._lock = threading.Condition()
        self._tasks: dict[str, Task] = {}
        self._queue: list[Task] = []  # waiting, in submission order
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
            outputs = {tools._in_workspace(arguments[action.dest], self.workspace, action): action.option_strings[-1]
                       for action in tool.actions if tools.OUTPUTS.intersection(action.option_strings)
                       and action.dest in arguments}
        except Refusal as refusal:
            return refusal.as_dict(), True
        except (jsonschema.ValidationError, ValueError) as unfit:  # a ValueError: a NUL byte or a lone surrogate in a path
            return tools.invalid(tool.name, tool.schema, unfit)
        with self._lock:
            # Checked here, not only when it starts: a task that ran would otherwise lose its result to PATH_EXISTS
            # when its output is copied in after another task's.
            taken = sorted(path for path in outputs if os.path.lexists(path) or any(
                path in task.outputs for task in self._tasks.values() if task.state != "finished"))
            if taken:
                options = sorted({outputs[path] for path in taken})
                return refuse("PATH_EXISTS", f"{'/'.join(options)} {', '.join(taken)} already exists or another task makes it",
                              missing=tuple(options), expected="a path that does not exist yet").as_dict(), True
            if self._stopping:
                return refuse("TASK_LIMIT", "the service is stopping").as_dict(), True
            # The market reads are bounded among their own: queued replays refuse no read, and reads push out no replay.
            alike = {key: task for key, task in self._tasks.items() if (_kind(task.tool) == "read") == (_kind(tool) == "read")}
            if sum(task.state != "finished" for task in alike.values()) >= WAITING:
                return refuse("TASK_LIMIT", f"{WAITING} tasks are queued or running").as_dict(), True
            finished = [key for key, task in alike.items() if task.state == "finished"]
            for key in finished[:max(0, len(alike) - KEPT + 1)]:
                del self._tasks[key]
            task = Task(f"t-{secrets.token_hex(6)}", tool, arguments, outputs=frozenset(outputs), progress=progress)
            if work is not None:
                try:
                    task.work = work(lambda: task.cancelled or self._stopping)
                except OSError as failed:
                    return tools.tool_failed(tool, "starting its work", failed, wrote="not_written"), True
                task.state, task.started, task.since = "running", _now(), time.monotonic()
            self._tasks[task.id] = task
            if work is None:
                self._queue.append(task)
        thread = threading.Thread(target=self._run, args=(task,), name=task.id, daemon=True)
        self._threads = [*[item for item in self._threads if item.is_alive()], thread]
        thread.start()
        return {**task.status(), "next_actions": [
            f"`task_result(task_id={task.id}, wait_seconds={WAIT_SECONDS})`, again while it answers "
            f"TASK_RUNNING; `task_status(task_id={task.id})` for its progress"]}, False

    def _run(self, task: Task) -> None:
        try:
            if task.work is not None:
                answer, error = task.work()
            elif not self._wait(task):
                return
            else:
                answer, error = tools.call(task.tool, task.arguments, self.workspace, self.service,
                                           started=lambda process, stderr: self._started(task, process, stderr),
                                           words=self.words)
        except Exception as failed:  # noqa: BLE001 - a task's own failure is its result, not the service's
            answer, error = tools.tool_failed(task.tool, "running the task", f"{type(failed).__name__}: {failed}"), True
        with self._lock:
            if (task.signalled and isinstance(answer, dict) and answer.get("code") == "TOOL_FAILED"
                    and "answer" not in answer and answer["write_status"] != "written"):  # else it had finished (#6605)
                # A replay sealed as interrupted on SIGTERM exits 143 with no JSON (replay.entry).
                answer = refuse("TASK_INTERRUPTED", f"task {task.id} was stopped with SIGTERM: {answer['message']}",
                                write_status=answer["write_status"]).as_dict()
            if task.stderr is not None:
                os.close(task.stderr)
            task.stderr, task.process = None, None
            self._finish(task, answer, error)

    def _wait(self, task: Task) -> bool:
        """Whether `task` got a slot: of its kind it is first in the queue and fewer than `running` commands run."""
        def kind(other: Task) -> bool:
            return other.work is None and _kind(other.tool) == _kind(task.tool)
        width = min(self.running, READING) if _kind(task.tool) == "read" else self.running

        with self._lock:
            while True:
                if task.cancelled:
                    return False
                commands = sum(other.state == "running" and kind(other) for other in self._tasks.values())
                if next(filter(kind, self._queue)) is task and commands < width:
                    self._queue.remove(task)
                    task.state, task.started, task.since = "running", _now(), time.monotonic()
                    self._lock.notify_all()
                    return True
                self._lock.wait()  # woken when a task ends, is cancelled or the service stops

    def _started(self, task: Task, process: subprocess.Popen, stderr: Any) -> None:
        with self._lock:
            task.process, task.stderr = process, os.dup(stderr.fileno())
            if task.cancelled or self._stopping:
                self._terminate(task)

    def _finish(self, task: Task, answer: Any, error: bool) -> None:
        task.answer, task.error, task.state, task.finished = answer, error, "finished", _now()
        self._lock.notify_all()

    def status(self, task_id: str | None = None, wait: float = 0) -> tuple[Any, bool]:
        """The state of `task_id` once it has finished or `wait` seconds passed; of every task, at once."""
        with self._lock:
            if task_id is None:
                return {"tasks": [task.status() for task in self._tasks.values()]}, False
            self._wait_finished(task_id, wait)
            task = self._tasks.get(task_id)
            return (self._unknown(task_id), True) if task is None else (task.status(), False)

    def result(self, task_id: str, wait: float = 0) -> tuple[Any, bool]:
        with self._lock:
            self._wait_finished(task_id, wait)
            task = self._tasks.get(task_id)
            if task is None:
                return self._unknown(task_id), True
            if task.state != "finished":
                return refuse("TASK_RUNNING", f"task {task_id} is {task.state}").as_dict(), True
            return task.answer, task.error

    def tool(self, task_id: Any) -> tools.Tool | None:
        """The tool of the task `task_id`, None for no task."""
        with self._lock:
            task = self._tasks.get(task_id) if isinstance(task_id, str) else None
        return task.tool if task else None

    def _wait_finished(self, task_id: str, wait: float) -> None:
        """Wait, holding the lock, until `task_id` is finished or unknown or the service stops, at most `wait` seconds
        (_finish and stop notify): a read that waited on would hold the server's own stop back (#6191)."""
        self._lock.wait_for(lambda: self._stopping
                            or getattr(self._tasks.get(task_id), "state", "finished") == "finished", wait)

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
