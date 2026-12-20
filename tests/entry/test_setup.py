"""The entry's setup tools: one setup container under a fixed name, started as the data directory's owner with the
Docker connection and the data directory at their own paths, and its progress read from the data directory."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from entry import setup
from entry.setup import Setup, SetupRefused


class Engine:
    """The Docker Engine API as the setup tools ask it: this container, the setup container, create, start, delete."""

    def __init__(self, data: str, socket_path: str):
        self.calls: list[tuple] = []
        self.setup: dict | None = None
        self.mounts = [{"Destination": data, "Source": data}, {"Destination": socket_path, "Source": "/run/docker.sock"}]
        self.conflict = False

    def __call__(self, method: str, path: str, body: dict | None = None):
        self.calls.append((method, path, body))
        if path == "/containers/entry-1/json":
            return 200, {"Image": "sha256:" + "e" * 64, "Mounts": self.mounts}
        if path == f"/containers/{setup.NAME}/json":
            return (404, {"message": "no such container"}) if self.setup is None else (200, self.setup)
        if method == "POST" and path.startswith("/containers/create"):
            if self.conflict:
                self.setup = {"State": {"Status": "running"}, "Config": {"Labels": {
                    setup.TASK_LABEL: "other-task", setup.ACTION_LABEL: "prepare"}}}
                return 409, {"message": "name in use"}
            self.setup = {"State": {"Status": "created"}, "Config": {"Labels": body["Labels"]}}
            return 201, {"Id": "s1"}
        if method == "POST" and path.endswith("/start"):
            self.setup["State"]["Status"] = "running"
            return 204, None
        if method == "DELETE":
            self.setup = None
            return 204, None
        raise AssertionError(path)


class SetupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name) / "trade"
        self.data.mkdir()
        self.socket = str(Path(directory.name) / "docker.sock")
        Path(self.socket).touch()
        self.engine = Engine(str(self.data), self.socket)
        self.tools = Setup(self.socket, str(self.data), container="entry-1", api=self.engine)

    def created(self) -> dict:
        return next(body for method, path, body in self.engine.calls if path.startswith("/containers/create"))

    def test_prepare_starts_one_setup_container_as_the_data_owner_with_both_paths_its_own(self):
        started = self.tools.start("prepare")
        self.assertTrue(started["started"])
        body = self.created()
        owner = self.data.stat()
        self.assertEqual(body["Image"], "sha256:" + "e" * 64, "this very entry image")
        self.assertEqual(body["Entrypoint"], ["python", "-m", "deploy.setup"])
        self.assertEqual(body["Cmd"], ["prepare", "--data", str(self.data), "--task", started["task"]])
        self.assertEqual(body["User"], f"{owner.st_uid}:{owner.st_gid}")
        self.assertEqual(body["HostConfig"]["Binds"], ["/run/docker.sock:/var/run/docker.sock",
                                                       f"{self.data}:{self.data}"])
        self.assertEqual(body["HostConfig"]["GroupAdd"], [str(os.stat(self.socket).st_gid)])
        self.assertTrue(setup.TASK.fullmatch(started["task"]))

    def test_while_one_runs_another_session_gets_its_task_and_starts_none(self):
        first = self.tools.start("prepare")
        again = self.tools.start("check")
        self.assertEqual((again["task"], again["action"], again["started"]), (first["task"], "prepare", False))
        self.assertEqual(sum(path.startswith("/containers/create") for _, path, _ in self.engine.calls), 1)

    def test_a_race_lost_at_create_reports_the_winner(self):
        self.engine.conflict = True
        self.assertEqual(self.tools.start("prepare")["task"], "other-task")

    def test_an_ended_setup_container_is_replaced(self):
        self.tools.start("check")
        self.engine.setup["State"] = {"Status": "exited", "ExitCode": 0}
        self.assertTrue(self.tools.start("prepare")["started"])
        self.assertIn(("DELETE", f"/containers/{setup.NAME}", None), self.engine.calls)

    def test_the_paths_must_be_the_same_on_the_host(self):
        self.engine.mounts[0]["Source"] = "/elsewhere"
        with self.assertRaises(SetupRefused) as caught:
            self.tools.start("prepare")
        self.assertEqual(caught.exception.code, "DATA_PATH_DIFFERS")
        for data, code in ((None, "DATA_NOT_SET"), ("relative", "DATA_NOT_SET"), ("/no/such/dir", "DATA_NOT_MOUNTED")):
            with self.subTest(data=data), self.assertRaises(SetupRefused) as caught:
                Setup(self.socket, data, container="entry-1", api=self.engine).start("prepare")
            self.assertEqual(caught.exception.code, code)

    def test_status_reads_the_progress_file_and_says_when_the_container_ended_mid_task(self):
        task = self.tools.start("prepare")["task"]
        self.assertEqual(self.tools.status(task)["state"], "starting", "no file yet, the container runs")
        written = self.data / "deploy" / "setup" / f"{task}.json"
        written.parent.mkdir(parents=True)
        written.write_text(json.dumps({"task": task, "state": "running", "steps": [{"step": "engine"}]}))
        self.assertEqual(self.tools.status(task)["steps"], [{"step": "engine"}])
        self.engine.setup["State"] = {"Status": "exited", "ExitCode": 137}
        ended = self.tools.status(task)
        self.assertEqual((ended["state"], ended["code"]), ("interrupted", "SETUP_INTERRUPTED"))
        self.assertIn("137", ended["message"])
        written.write_text(json.dumps({"task": task, "state": "done", "message": "first"}))
        self.assertEqual(self.tools.status(task)["state"], "done")

    def test_an_unknown_or_malformed_task_is_refused(self):
        for task, code in (("nope", "TASK_UNKNOWN"), ("../etc", "USAGE_ERROR")):
            with self.subTest(task=task), self.assertRaises(SetupRefused) as caught:
                self.tools.status(task)
            self.assertEqual(caught.exception.code, code)
