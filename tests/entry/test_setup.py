"""The entry's setup tools: one setup container under a fixed name, started as the data directory's owner with the
Docker connection and the data directory at their own paths, and its progress read from the data directory."""

from __future__ import annotations

import json
import os
from pathlib import Path
from datetime import UTC, datetime, timedelta
import tempfile
import unittest

from entry import setup
from entry.setup import Setup, SetupRefused


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")


class Engine:
    """The Docker Engine API as the setup tools ask it: this container, the setup container, create, start, delete,
    logs."""

    def __init__(self, data: str, socket_path: str):
        self.calls: list[tuple] = []
        self.setup: dict | None = None
        self.mounts = [{"Destination": data, "Source": data}, {"Destination": socket_path, "Source": "/run/docker.sock"}]
        self.conflict: dict | None = None  # what another session made, answered with 409 at create
        self.start_status, self.delete_status, self.made = 204, 204, 0

    def __call__(self, method: str, path: str, body: dict | None = None):
        self.calls.append((method, path, body))
        if path == "/containers/entry-1/json":
            return 200, {"Image": "sha256:" + "e" * 64, "Mounts": self.mounts}
        if path == f"/containers/{setup.NAME}/json":
            return (404, {"message": "no such container"}) if self.setup is None else (200, self.setup)
        if method == "POST" and path.startswith("/containers/create"):
            if self.conflict is not None:
                self.setup = self.conflict
                return 409, {"message": "name in use"}
            self.made += 1
            self.setup = {"Id": f"s{self.made}", "Created": now(), "State": {"Status": "created"},
                          "Config": {"Labels": body["Labels"]}}
            return 201, {"Id": f"s{self.made}"}
        if method == "POST" and path.endswith("/start"):
            assert path == f"/containers/{self.setup['Id']}/start", "started by its id"
            if self.start_status == 204:
                self.setup["State"]["Status"] = "running"
            return self.start_status, None
        if method == "DELETE":
            assert path == f"/containers/{self.setup['Id']}?force=true", "removed by its id"
            if self.delete_status == 204:
                self.setup = None
            return self.delete_status, None
        if path.startswith(f"/containers/{self.setup and self.setup['Id']}/logs?"):
            return 200, "ModuleNotFoundError: No module named 'deploy'\n"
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
        host = body["HostConfig"]
        self.assertEqual(host["Mounts"], [{"Type": "bind", "Source": "/run/docker.sock", "Target": "/var/run/docker.sock"},
                                          {"Type": "bind", "Source": str(self.data), "Target": str(self.data)}])
        self.assertEqual(host["GroupAdd"], [str(os.stat(self.socket).st_gid)])
        self.assertEqual((host["NetworkMode"], host["ReadonlyRootfs"], host["Tmpfs"], host["CapDrop"],
                          host["SecurityOpt"]), ("none", True, {"/tmp": ""}, ["ALL"], ["no-new-privileges"]))
        self.assertNotIn("Binds", host, "no colon-joined host paths")
        self.assertTrue(setup.TASK.fullmatch(started["task"]))

    def test_while_one_runs_another_session_gets_its_task_and_starts_none(self):
        first = self.tools.start("prepare")
        again = self.tools.start("check")
        self.assertEqual((again["task"], again["action"], again["started"]), (first["task"], "prepare", False))
        self.assertEqual(sum(path.startswith("/containers/create") for _, path, _ in self.engine.calls), 1)

    def test_a_race_lost_at_create_reports_the_winner_and_a_vanished_one_is_refused(self):
        self.engine.conflict = {"Id": "w", "Created": now(), "State": {"Status": "running"}, "Config": {"Labels": {
            setup.TASK_LABEL: "other-task", setup.ACTION_LABEL: "prepare"}}}
        self.assertEqual(self.tools.start("prepare")["task"], "other-task")
        self.engine.setup = None
        self.engine.conflict = {**self.engine.conflict, "State": {"Status": "exited", "ExitCode": 0}}
        with self.assertRaises(SetupRefused) as caught:
            self.tools.start("prepare")
        self.assertEqual(caught.exception.code, "SETUP_NOT_STARTED")

    def test_a_failed_start_leaves_no_container_holding_the_name(self):
        self.engine.start_status = 500
        with self.assertRaises(SetupRefused) as caught:
            self.tools.start("prepare")
        self.assertEqual(caught.exception.code, "SETUP_NOT_STARTED")
        self.assertIsNone(self.engine.setup)
        self.engine.start_status = 204
        self.assertTrue(self.tools.start("prepare")["started"])

    def test_one_never_started_is_replaced_once_its_session_has_had_time(self):
        first = self.tools.start("prepare")
        self.engine.setup["State"]["Status"] = "created"
        self.assertFalse(self.tools.start("prepare")["started"], "another session may be about to start it")
        self.engine.setup["Created"] = (datetime.now(UTC) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        again = self.tools.start("prepare")
        self.assertTrue(again["started"])
        self.assertNotEqual(again["task"], first["task"])

    def test_a_container_that_cannot_be_removed_or_is_not_ours_is_refused(self):
        self.tools.start("check")
        self.engine.setup["State"] = {"Status": "exited", "ExitCode": 0}
        self.engine.delete_status = 409
        with self.assertRaises(SetupRefused) as caught:
            self.tools.start("prepare")
        self.assertEqual(caught.exception.code, "SETUP_NOT_STARTED")
        self.engine.setup["Config"]["Labels"] = {}
        with self.assertRaises(SetupRefused) as caught:
            self.tools.start("prepare")
        self.assertEqual(caught.exception.code, "SETUP_FOREIGN")

    def test_an_ended_setup_container_is_replaced(self):
        self.tools.start("check")
        self.engine.setup["State"] = {"Status": "exited", "ExitCode": 0}
        self.assertTrue(self.tools.start("prepare")["started"])
        self.assertIn(("DELETE", "/containers/s1?force=true", None), self.engine.calls)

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

    def test_a_container_that_ended_before_writing_anything_failed_and_says_why(self):
        task = self.tools.start("prepare")["task"]
        self.engine.setup["State"] = {"Status": "exited", "ExitCode": 1}
        ended = self.tools.status(task)
        self.assertEqual((ended["state"], ended["code"]), ("failed", "SETUP_FAILED"))
        self.assertIn("No module named 'deploy'", ended["message"])

    def test_an_ended_task_is_read_without_docker(self):
        written = self.data / "deploy" / "setup" / "t1.json"
        written.parent.mkdir(parents=True)
        written.write_text(json.dumps({"task": "t1", "state": "refused", "code": "BUSY"}))
        self.engine.calls.clear()
        self.assertEqual(self.tools.status("t1")["code"], "BUSY")
        self.assertEqual(self.engine.calls, [])
        written.write_text("[]")
        with self.assertRaises(SetupRefused) as caught:
            self.tools.status("t1")
        self.assertEqual(caught.exception.code, "TASK_UNREADABLE")

    def test_the_log_frames_are_taken_off(self):
        frame = b"\x02\0\0\0" + (5).to_bytes(4, "big") + b"boom\n"
        self.assertEqual(setup._demux(frame + frame), b"boom\nboom\n")
        self.assertEqual(setup._demux(b"plain text"), b"plain text")

    def test_an_unknown_or_malformed_task_is_refused(self):
        for task, code in (("nope", "TASK_UNKNOWN"), ("../etc", "USAGE_ERROR")):
            with self.subTest(task=task), self.assertRaises(SetupRefused) as caught:
                self.tools.status(task)
            self.assertEqual(caught.exception.code, code)
