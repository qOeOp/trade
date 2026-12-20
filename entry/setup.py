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
from typing import Any
from urllib.parse import quote


NAME = "trade-setup"  # the setup container's fixed name: only one runs at a time
TASK_LABEL, ACTION_LABEL = "trade.setup.task", "trade.setup.action"
TASK = re.compile(r"[0-9A-Za-z][0-9A-Za-z_.-]{0,127}\Z")  # deploy.setup.TASK
API_SECONDS = 20  # one Docker API request, at most


class SetupRefused(Exception):
    def __init__(self, code: str, message: str, action: str):
        super().__init__(message)
        self.code, self.action = code, action


def task_id() -> str:
    """A new task's id: the UTC time it was asked for, and a random part."""
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(4)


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
        raw = response.read().decode(errors="replace")
    except (OSError, http.client.HTTPException) as error:
        raise SetupRefused("SERVICES_UNREACHABLE", f"the Docker connection {socket_path} cannot be used: {error}",
                           "Check the plugin's Docker connection setting, then call the tool again.") from error
    finally:
        connection.close()
    try:
        return response.status, json.loads(raw) if raw else None
    except ValueError:
        return response.status, raw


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
        if self.api is None:
            self.api = lambda method, path, body=None: docker_api(self.socket_path, method, path, body)

    def _data(self) -> Path:
        if not self.data or not os.path.isabs(self.data):
            raise SetupRefused("DATA_NOT_SET", f"the plugin's data directory is {self.data or 'not set'}; it must be an "
                                               "absolute path", "Ask the user to set the plugin's data directory.")
        path = Path(self.data)
        if not path.is_dir():
            raise SetupRefused("DATA_NOT_MOUNTED", f"the data directory {path} is not mounted in the entry container",
                               "Ask the user to create the data directory, then restart the Agent.")
        return path

    def _running(self) -> dict | None:
        """The setup container, if one exists: its state and labels."""
        status, found = self.api("GET", f"/containers/{NAME}/json")
        if status == 404:
            return None
        if status != 200 or not isinstance(found, dict):
            raise SetupRefused("SERVICES_UNREACHABLE", f"Docker did not describe {NAME}: {status} {str(found)[:300]}",
                               "Call the tool again; if it persists, check Docker.")
        labels = (found.get("Config") or {}).get("Labels") or {}
        return {"state": (found.get("State") or {}).get("Status"), "exit_code": (found.get("State") or {}).get("ExitCode"),
                "task": labels.get(TASK_LABEL), "action": labels.get(ACTION_LABEL)}

    def _self(self) -> tuple[str, dict[str, str]]:
        """This container's image id and where its mounts come from on the host (destination: source)."""
        status, found = self.api("GET", f"/containers/{quote(self.container, safe='')}/json")
        if status != 200 or not isinstance(found, dict):
            raise SetupRefused("SERVICES_UNREACHABLE", f"Docker did not describe this entry container: {status}",
                               "Call the tool again; if it persists, check Docker.")
        return str(found.get("Image", "")), {str(mount.get("Destination")): str(mount.get("Source"))
                                             for mount in found.get("Mounts") or []}

    def start(self, action: str) -> dict:
        """Start the setup container for `action` (prepare or check), or report the one that runs."""
        assert action in ("prepare", "check")
        data = self._data()
        found = self._running()
        if found and found["state"] in ("created", "running", "restarting"):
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
        if found:  # an earlier setup container that ended: its progress file stays in the data directory
            self.api("DELETE", f"/containers/{NAME}")
        owner, group = data.stat(), os.stat(self.socket_path).st_gid
        task = task_id()
        status, made = self.api("POST", f"/containers/create?name={NAME}", {
            "Image": image, "Entrypoint": ["python", "-m", "deploy.setup"],
            "Cmd": [action, "--data", str(data), "--task", task],
            "User": f"{owner.st_uid}:{owner.st_gid}", "Env": ["HOME=/tmp"],
            "Labels": {TASK_LABEL: task, ACTION_LABEL: action},
            "HostConfig": {"Binds": [f"{engine}:/var/run/docker.sock", f"{data}:{data}"],
                           "GroupAdd": [str(group)], "NetworkMode": "none", "ReadonlyRootfs": True,
                           "Tmpfs": {"/tmp": ""}, "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"]}})
        if status == 409:  # another session started one between the look and the create: report that one
            found = self._running()
            return {"task": found and found["task"], "action": found and found["action"], "state": "running",
                    "started": False}
        if status != 201:
            raise SetupRefused("SETUP_NOT_STARTED", f"Docker did not create {NAME}: {status} {str(made)[:300]}",
                               "Call the tool again; if it persists, check Docker.")
        status, started = self.api("POST", f"/containers/{NAME}/start")
        if status not in (204, 304):
            raise SetupRefused("SETUP_NOT_STARTED", f"Docker did not start {NAME}: {status} {str(started)[:300]}",
                               "Call the tool again; if it persists, check Docker.")
        return {"task": task, "action": action, "state": "running", "started": True}

    def status(self, task: str) -> dict:
        """The task's progress as the setup container wrote it, and whether that container still runs."""
        if not TASK.fullmatch(task):
            raise SetupRefused("USAGE_ERROR", f"{task!r} is not a task id", "Pass the task id `prepare` returned.")
        data = self._data()
        path = data / "deploy" / "setup" / f"{task}.json"
        found = self._running()
        own = found if found and found["task"] == task else None
        try:
            progress = json.loads(path.read_text())
        except FileNotFoundError:
            if own is None:
                raise SetupRefused("TASK_UNKNOWN", f"no setup task {task} here",
                                   "Call `prepare` or `check_environment` for a new task.") from None
            return {"task": task, "action": own["action"], "state": "starting", "steps": []}
        except (OSError, ValueError) as error:
            raise SetupRefused("TASK_UNREADABLE", f"{path} cannot be read: {error}",
                               "Call `prepare_status` again in a moment.") from error
        if progress.get("state") == "running" and (own is None or own["state"] not in ("created", "running")):
            # It wrote no end: the container stopped (the engine restarted, or it was removed) mid-task.
            ended = "" if own is None else f" (exit code {own['exit_code']})"
            progress = {**progress, "state": "interrupted", "code": "SETUP_INTERRUPTED",
                        "message": f"the setup container ended before the task finished{ended}"}
        return progress
