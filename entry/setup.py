"""The entry's setup tools: start the setup container and read its progress (distribution plan §4.2, §4.3).

The entry container does no setup itself: each Agent session has its own and loses it when the session ends. It
starts one background setup container under a fixed name, `trade-setup`, which is the lock: while one runs, another
session's `prepare` reports that one's task instead of starting a second. The setup container is this entry image
run as `python -m deploy.setup`, as the data directory's owner, in the Docker connection's group, with the
Docker connection and the data directory mounted at the paths the entry container has them (the services and
docker-api must see the same absolute path). It writes its progress to `<data>/deploy/setup/<task>.json`, which
the entry reads through its own read-only mount of the data directory.

Every call returns at once: `prepare` and `check_environment` return a task id, `prepare_status` reads it.
"""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote


NAME = "trade-setup"  # the setup container's fixed name: only one runs at a time
TASK_LABEL, ACTION_LABEL = "trade.setup.task", "trade.setup.action"
TASK = re.compile(r"[0-9A-Za-z][0-9A-Za-z_.-]{0,127}\Z")  # deploy.setup.TASK
API_SECONDS = 20  # one Docker API request, at most
CALL_SECONDS = 45  # all of one tool call's requests, inside the entry's own 55 s bound
CREATED_SECONDS = 30  # a container left created this long was never started: its session ended between the two


class SetupRefused(Exception):
    def __init__(self, code: str, message: str, action: str):
        super().__init__(message)
        self.code, self.action = code, action


def task_id() -> str:
    """A new task's id: the UTC time it was asked for, and a random part."""
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(4)


def _demux(raw: bytes) -> bytes:
    """A container log as Docker frames it without a terminal (8-byte headers), as plain bytes."""
    out, at = bytearray(), 0
    while at + 8 <= len(raw) and raw[at] in (0, 1, 2) and raw[at + 1:at + 4] == b"\0\0\0":
        size = int.from_bytes(raw[at + 4:at + 8], "big")
        out += raw[at + 8:at + 8 + size]
        at += 8 + size
    return bytes(out) if at else raw


def docker_api(socket_path: str, method: str, path: str, body: dict | None = None,
               seconds: float = API_SECONDS) -> tuple[int, Any]:
    """One Docker Engine API request over its Unix socket: the status and the decoded body (text when not JSON)."""

    class Connection(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(seconds)
            self.sock.connect(socket_path)

    connection = Connection("docker")
    try:
        connection.request(method, path, None if body is None else json.dumps(body),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read()
    except (OSError, http.client.HTTPException) as error:
        raise SetupRefused("SERVICES_UNREACHABLE", f"the Docker connection {socket_path} cannot be used: {error}",
                           "Check the plugin's Docker connection setting, then call the tool again.") from error
    finally:
        connection.close()
    text = (_demux(raw) if "/logs?" in path else raw).decode(errors="replace")
    try:
        return response.status, json.loads(text) if text and "/logs?" not in path else text or None
    except ValueError:
        return response.status, text


def _age(created: str) -> float:
    """Seconds since Docker's `Created` time (RFC 3339 with nanoseconds); 0 when it cannot be read."""
    try:
        when = datetime.strptime(created[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return 0.0
    return (datetime.now(UTC) - when).total_seconds()


@dataclass
class Setup:
    """What the setup tools reach: the Docker connection inside this container, the data directory (TRADE_DATA,
    mounted read-only at its own path) and this container's id. Tests replace `api`."""
    socket_path: str
    data: str | None
    container: str = ""
    api: Any = None

    def __post_init__(self):
        self.container = self.container or socket.gethostname()  # Docker names a container's host after its id
        self.deadline: float | None = None
        if self.api is None:
            self.api = lambda method, path, body=None: docker_api(self.socket_path, method, path, body,
                                                                  self._seconds())

    def _seconds(self) -> float:
        """API_SECONDS, or what this call has left (one deadline for all its requests); refused when none is."""
        if self.deadline is None:
            return API_SECONDS
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise SetupRefused("SERVICES_UNREACHABLE", f"Docker did not answer within {CALL_SECONDS} s",
                               "Call the tool again; if it persists, check Docker.")
        return min(API_SECONDS, left)

    def _data(self) -> Path:
        if not self.data or not os.path.isabs(self.data):
            raise SetupRefused("DATA_NOT_SET", f"the plugin's data directory is {self.data or 'not set'}; it must be an "
                                               "absolute path", "Ask the user to set the plugin's data directory.")
        path = Path(self.data)
        if not path.is_dir():
            raise SetupRefused("DATA_NOT_MOUNTED", f"the data directory {path} is not mounted in the entry container",
                               "Ask the user to create the data directory, then restart the Agent.")
        return path

    def _found(self) -> dict | None:
        """The setup container, if one exists: its id, state, age and labels."""
        status, found = self.api("GET", f"/containers/{NAME}/json")
        if status == 404:
            return None
        if status != 200 or not isinstance(found, dict):
            raise SetupRefused("SERVICES_UNREACHABLE", f"Docker did not describe {NAME}: {status} {str(found)[:300]}",
                               "Call the tool again; if it persists, check Docker.")
        labels = (found.get("Config") or {}).get("Labels") or {}
        state = found.get("State") or {}
        status_text = state.get("Status")
        return {"id": found.get("Id") or NAME, "state": status_text, "exit_code": state.get("ExitCode"),
                "task": labels.get(TASK_LABEL), "action": labels.get(ACTION_LABEL),
                "ours": TASK_LABEL in labels and ACTION_LABEL in labels,
                # running, or created moments ago by a session about to start it; a created one older than that
                # was never started (its session ended between create and start) and holds the name for nothing
                "live": status_text == "running" or (status_text == "created"
                                                      and _age(str(found.get("Created", ""))) < CREATED_SECONDS)}

    def _self(self) -> tuple[str, dict[str, str]]:
        """This container's image id and where its mounts come from on the host (destination: source)."""
        status, found = self.api("GET", f"/containers/{quote(self.container, safe='')}/json")
        if status != 200 or not isinstance(found, dict):
            raise SetupRefused("SERVICES_UNREACHABLE", f"Docker did not describe this entry container: {status}",
                               "Call the tool again; if it persists, check Docker.")
        return str(found.get("Image", "")), {str(mount.get("Destination")): str(mount.get("Source"))
                                             for mount in found.get("Mounts") or []}

    def _remove(self, container: str) -> None:
        status, answer = self.api("DELETE", f"/containers/{quote(container, safe='')}?force=true")
        if status not in (204, 404):
            raise SetupRefused("SETUP_NOT_STARTED", f"Docker did not remove the ended {NAME}: {status} "
                                                    f"{str(answer)[:300]}",
                               "Call the tool again; if it persists, check Docker.")

    def _foreign(self, found: dict) -> None:
        if not found["ours"]:
            raise SetupRefused("SETUP_FOREIGN", f"a container named {NAME} exists that these tools did not start",
                               f"Ask the user to remove or rename that container ({NAME}), then call the tool again.")

    def start(self, action: str) -> dict:
        """Start the setup container for `action` (prepare or check), or report the one that runs."""
        assert action in ("prepare", "check")
        self.deadline = time.monotonic() + CALL_SECONDS
        try:
            return self._start(action)
        finally:
            self.deadline = None

    def _start(self, action: str) -> dict:
        data = self._data()
        found = self._found()
        if found:
            self._foreign(found)
            if found["live"]:
                return {"task": found["task"], "action": found["action"], "state": "running", "started": False}
        image, mounts = self._self()
        source = mounts.get(str(data))
        if source != str(data):
            raise SetupRefused("DATA_PATH_DIFFERS", f"the data directory is {source or 'not mounted'} on the host and "
                                                    f"{data} here; the services need one absolute path for both",
                               "Ask the user to mount the data directory at its own path in the plugin's settings.")
        engine = mounts.get(self.socket_path)
        if not engine:
            raise SetupRefused("DOCKER_NOT_MOUNTED", f"{self.socket_path} is not a mount of this container",
                               "Check the plugin's Docker connection setting, then restart the Agent.")
        if found:  # an ended or never-started one, by its id: its progress file stays in the data directory
            self._remove(found["id"])
        owner, group = data.stat(), os.stat(self.socket_path).st_gid
        task = task_id()
        status, made = self.api("POST", f"/containers/create?name={NAME}", {
            "Image": image, "Entrypoint": ["python", "-m", "deploy.setup"],
            "Cmd": [action, "--data", str(data), "--task", task],
            "User": f"{owner.st_uid}:{owner.st_gid}", "Env": ["HOME=/tmp"],
            "Labels": {TASK_LABEL: task, ACTION_LABEL: action},
            "HostConfig": {"Mounts": [{"Type": "bind", "Source": engine, "Target": "/var/run/docker.sock"},
                                      {"Type": "bind", "Source": str(data), "Target": str(data)}],
                           "GroupAdd": [str(group)], "NetworkMode": "none", "ReadonlyRootfs": True,
                           "Tmpfs": {"/tmp": ""}, "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"]}})
        if status == 409:  # another session made one between the look and the create: report it if it lives
            found = self._found()
            if found and found["ours"] and found["live"]:
                return {"task": found["task"], "action": found["action"], "state": "running", "started": False}
            raise SetupRefused("SETUP_NOT_STARTED", f"another {NAME} was made meanwhile and is not running",
                               "Call the tool again.")
        if status != 201 or not isinstance(made, dict) or not made.get("Id"):
            raise SetupRefused("SETUP_NOT_STARTED", f"Docker did not create {NAME}: {status} {str(made)[:300]}",
                               "Call the tool again; if it persists, check Docker.")
        status, started = self.api("POST", f"/containers/{made['Id']}/start")  # by id: never another session's
        if status not in (204, 304):
            self._remove(made["Id"])
            raise SetupRefused("SETUP_NOT_STARTED", f"Docker did not start {NAME}: {status} {str(started)[:300]}",
                               "Call the tool again; if it persists, check Docker.")
        return {"task": task, "action": action, "state": "running", "started": True}

    def status(self, task: str) -> dict:
        """The task's progress as the setup container wrote it, and whether that container still runs."""
        if not TASK.fullmatch(task):
            raise SetupRefused("USAGE_ERROR", f"{task!r} is not a task id", "Pass the task id `prepare` returned.")
        self.deadline = time.monotonic() + CALL_SECONDS
        try:
            return self._status(task)
        finally:
            self.deadline = None

    def _status(self, task: str) -> dict:
        data = self._data()
        path = data / "deploy" / "setup" / f"{task}.json"
        try:
            progress = json.loads(path.read_text())
        except FileNotFoundError:
            progress = None
        except (OSError, ValueError) as error:
            raise SetupRefused("TASK_UNREADABLE", f"{path} cannot be read: {error}",
                               "Call `prepare_status` again in a moment.") from error
        if progress is not None and not isinstance(progress, dict):
            raise SetupRefused("TASK_UNREADABLE", f"{path} holds no task state", "Call `prepare` for a new task.")
        if progress is not None and progress.get("state") != "running":
            return progress  # it ended and said how: the container is not needed for that
        found = self._found()
        own = found if found and found["ours"] and found["task"] == task else None
        if progress is None:
            if own is None:
                raise SetupRefused("TASK_UNKNOWN", f"no setup task {task} here",
                                   "Call `prepare` or `check_environment` for a new task.")
            if own["live"]:
                return {"task": task, "action": own["action"], "state": "starting", "steps": []}
            # It ended before it wrote anything: say why from its log.
            return {"task": task, "action": own["action"], "state": "failed", "steps": [], "code": "SETUP_FAILED",
                    "message": f"the setup container ended (exit code {own['exit_code']}) before it wrote any "
                               f"progress: {self._log(own['id'])}"}
        if own is None or own["state"] != "running":
            # It wrote no end: the container stopped (the engine restarted, or it was removed) mid-task.
            ended = "" if own is None else f" (exit code {own['exit_code']})"
            progress = {**progress, "state": "interrupted", "code": "SETUP_INTERRUPTED",
                        "message": f"the setup container ended before the task finished{ended}"}
        return progress

    def _log(self, container: str) -> str:
        status, text = self.api("GET", f"/containers/{quote(container, safe='')}/logs?stdout=1&stderr=1&tail=20")
        return str(text or "")[-1500:].strip() if status == 200 else f"its log could not be read ({status})"
