"""A `docker run` that failed and is proven to have started nothing leaves the run as it was (#6751)."""

from contextlib import suppress
import copy
import subprocess
import time
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import credentials, host as host_runtime, release, runs, state
from tests.live.authority_fixture import launch, maintain
from tests.live.test_runs import LiveFixture
from tests.helpers import refused

ZERO = "0001-01-01T00:00:00Z"
CREATED = {"Status": "created", "Running": False, "ExitCode": 128, "StartedAt": ZERO}


class NeverRanTests(LiveFixture):
    def setUp(self):
        super().setUp()
        self.names = host_runtime.resource_names(self.root, self.run_id)
        self.enterContext(patch.object(runs, "_network", return_value=self.names))
        self.enterContext(patch.object(runs, "_recycle_others"))
        self.enterContext(patch.object(host_runtime, "require_room"))
        self.asked: list[str] = []
        self.prepared()

    def prepared(self):
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id, credential_ref="a" * 32)

    def failing(self, left=None, *, status=125, gone=True, down=False, checked=None):
        """Docker, whose `run` ends in `status` leaving a container in the state `left`; `gone`: its removal works;
        `checked`: the exit of an account check before it."""
        resources = self.inspected(running=False, mode="run" if checked is None else "preflight")
        resources[("container", "runner")]["State"] = {"Status": "exited", "Running": False,
                                                       "ExitCode": 137 if checked is None else checked}

        def call(*argv, **kwargs):
            if argv[0] == "run":
                name = argv[argv.index("--name") + 1]
                self.asked.append(name)
                if left is not None:
                    found = copy.deepcopy(resources[("container", "runner")])
                    labels = left.get("labels", {"trade.live.run": self.run_id, "trade.live.role": "runner"})
                    resources[("container", name)] = {**found, "Id": "f" * 64, "Name": "/" + name, "State": left,
                                                      "Config": {**found["Config"], "Labels": labels}}
                if status is None:
                    raise state.fail("LIVE_DOCKER_UNAVAILABLE", "Docker did not answer")
                return subprocess.CompletedProcess(argv, status, "", "docker: Error response from daemon: no space left")
            if self.asked and down:
                return subprocess.CompletedProcess(argv, 1, "", "Cannot connect to the Docker daemon")
            if argv[0] == "ps" or argv[:2] == ("network", "rm"):
                return subprocess.CompletedProcess(argv, 0, "", "")
            if argv[0] == "rm":
                if gone:
                    resources.pop(("container", self.asked[-1]))
                return subprocess.CompletedProcess(argv, 0 if gone else 1, "", "")
            return self.docker_view(resources, [])(*argv)
        return patch.object(host_runtime, "docker", side_effect=call)

    def launched(self, mode="run", **options):
        return launch(self.root, self.run_id, self.credentials, mode, scope=self.scope, **options)

    def test_a_first_start_gives_the_account_back_and_is_asked_again_with_its_checks(self):
        for left in (None, CREATED):
            with self.subTest(left=left), self.failing(left):
                self.assertEqual(refused(self.launched, error=LiveRefusal).code, "LIVE_DOCKER_UNAVAILABLE")
                self.assertIsNone(runs.active_run(self.root))
                self.assertEqual(maintain(self.root, self.run_id)["state"], "prepared")
                self.assertFalse(runs.started(self.directory), "no restart, which needs no Paper check or passphrase")
                with state.serialized(self.root) as root:
                    self.assertEqual(release.idle_locked(root), "idle")
                    credentials._require_idle(root, "live")
                checked: list[dict] = []
                self.assertEqual(refused(self.launched, reconciled=checked.append, error=LiveRefusal).code,
                                 "LIVE_DOCKER_UNAVAILABLE")
                self.assertEqual(len(checked), 1, "asked for its Paper run again")
        self.assertEqual(len(set(self.asked)), 4, "no launch takes the name of another")

    def test_an_armed_run_stays_interrupted_and_is_started_again_within_the_hours_limit(self):
        self.launch_record()
        state.write_new(self.directory / "out" / "armed.json", b"{}")
        for left in (None, CREATED, None):
            with self.failing(left):
                self.assertTrue(runs.restarts_due(self.directory, time.time_ns()))
                refused(self.launched, error=LiveRefusal)
                found = maintain(self.root, self.run_id)
                self.assertEqual((found["state"], found["account_owned"]), ("interrupted", True))
        self.assertEqual(len(self.asked), 3)
        self.assertFalse(runs.restarts_due(self.directory, time.time_ns()), "a failed one counts")

    def test_a_check_before_it_keeps_its_result(self):
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="preflight",
                     container="runner", credentials_path=str(self.credentials))
        for removed in (False, True):
            if removed:
                state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="preflight_complete", exit_code=0)
            with self.failing(checked=0):
                for mode in ("run", "preflight"):
                    with self.subTest(removed=removed, mode=mode):
                        self.assertEqual(self.launch_refused(mode), "LIVE_DOCKER_UNAVAILABLE")
                        self.assertEqual(runs.observe(self.root, self.run_id)["state"], "preflight_complete")
        self.assertEqual(len(self.asked), 4)

    def test_any_doubt_keeps_the_account_and_refuses_a_start(self):
        cases = {"timed out": dict(status=None), "timed out, created": dict(left=CREATED, status=None),
                 "killed client": dict(status=-9), "unknown status": dict(status=1), "daemon gone": dict(down=True),
                 "running": dict(left={**CREATED, "Status": "running", "Running": True, "StartedAt": "2026-12-30T00:00:00Z"}),
                 "ran": dict(left={**CREATED, "Status": "exited", "StartedAt": "2026-12-30T00:00:00Z"}),
                 "started once": dict(left={**CREATED, "StartedAt": "2026-12-30T00:00:00Z"}),
                 "not removed": dict(left=CREATED, gone=False), "another's": dict(left={**CREATED, "labels": {}})}
        for number, (name, options) in enumerate(cases.items()):
            with self.subTest(name), self.failing(**options):
                self.asked.clear()
                (self.root / "account.jsonl").unlink(missing_ok=True)
                (self.directory / "lifecycle.jsonl").unlink()
                self.prepared()
                refused(self.launched, error=LiveRefusal)
                self.assertEqual(runs.host_events(self.directory)[-1]["event"], "launch_unresolved", number)
                self.assertTrue(runs.started(self.directory))
                with suppress(LiveRefusal):  # one that runs is found: the launch is answered as made
                    self.launched()
                self.assertEqual((len(self.asked), runs.active_run(self.root)), (1, self.run_id))
                with state.serialized(self.root) as root:
                    self.assertNotEqual(release.idle_locked(root), "idle")
