"""A `docker run` that failed and is proven to have started nothing leaves the run as it was (#6751)."""

from contextlib import suppress
import copy
import subprocess
import time
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import control, credentials, host as host_runtime, release, runs, state, views
from tests.live.authority_fixture import IDENTITY, launch, maintain
from tests.live.test_runs import FakeHost, LiveFixture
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

    def test_a_failed_first_start_is_no_restart_of_the_hour(self):
        with self.failing():
            refused(self.launched, error=LiveRefusal)
        self.launch_record()
        state.write_new(self.directory / "out" / "armed.json", b"{}")
        for left in (True, True, False):
            with self.failing():
                refused(self.launched, error=LiveRefusal)
            self.assertIs(runs.restarts_due(self.directory, time.time_ns()), left)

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
                 "being removed": dict(left={**CREATED, "Status": "removing"}),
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


class NeverRanResourcesTests(LiveFixture):
    """The same with the run's own network and egress, which the start made."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(host_runtime, "require_room"))
        self.names = host_runtime.resource_names(self.root, self.run_id)
        egress = self.inspected("egress")
        proxy = egress[("container", self.names["egress"])]
        proxy.update(Id="f" * 64, State={"Running": True, "Status": "running", "ExitCode": 0})
        stock = {"image": egress[("image", IDENTITY["image_ref"])], self.names["egress"]: proxy,
                 self.names["network"]: egress[("network", self.names["network"])]}
        self.host = FakeHost({}, {"bridge": egress[("network", "bridge")]}, stock)
        self.failed = True

        def docker(*argv, **kwargs):
            if argv[0] == "run" and "trade.live.role=runner" in argv:
                if self.failed:
                    return self.host.result(125, err="no space left on device")
                name = argv[argv.index("--name") + 1]
                made = self.inspected(mode="preflight" if "-preflight-" in name else "run")[("container", "runner")]
                self.host.stock[name] = {**made, "Name": "/" + name}
            return self.host(*argv, **kwargs)
        self.enterContext(patch.object(host_runtime, "docker", side_effect=docker))
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id, credential_ref="a" * 32)

    def test_nothing_made_for_it_is_left_and_the_next_start_makes_its_own(self):
        for mode in ("preflight", "run"):
            with self.subTest(mode):
                self.failed = True
                self.assertEqual(self.launch_refused(mode), "LIVE_DOCKER_UNAVAILABLE")
                self.assertEqual((self.host.containers, set(self.host.networks)), ({}, {"bridge"}))
                view = views.observed(self.root, self.run_id)[0]
                self.assertEqual((view["host"]["state"], view["host"]["started"], view["custody"]["archived"]),
                                 ("prepared", False, True))
        self.failed = False
        self.assertEqual(launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)["state"], "starting")
        self.assertEqual(maintain(self.root, self.run_id)["state"], "running")

    def test_a_removal_cut_short_is_finished_by_the_next_pass_or_start(self):
        for start in (False, True):
            self.host.fail = {"stop"}
            self.launch_refused("run")
            self.assertIn(self.names["egress"], self.host.containers)
            self.host.calls.clear()
            if start:
                self.failed = False
                launch(self.root, self.run_id, self.credentials, "run", scope=self.scope)
                self.assertIn(("rm", "f" * 64), self.host.calls, "the next start makes and records its own")
            else:
                self.assertEqual(maintain(self.root, self.run_id)["state"], "prepared")
                self.assertEqual((self.host.containers, set(self.host.networks)), ({}, {"bridge"}))

    def test_a_disk_too_full_to_give_the_account_back_still_answers_dockers_refusal(self):
        append = state.append

        def full(path, event, *args, **details):
            if event == "released":
                raise OSError(28, "No space left on device")
            append(path, event, *args, **details)
        with patch.object(state, "append", side_effect=full):
            self.assertEqual(self.launch_refused("run"), "LIVE_DOCKER_UNAVAILABLE")
        self.assertEqual(runs.active_run(self.root), self.run_id)
        maintain(self.root, self.run_id)
        self.assertEqual((runs.active_run(self.root), self.host.containers), (None, {}))

    def test_what_a_start_made_before_any_launch_or_did_not_record_is_removed_too(self):
        egress = patch.object(host_runtime, "egress_command", side_effect=LiveRefusal("LIVE_DOCKER_UNAVAILABLE", "no"))
        with egress:  # after its network, before its launch
            self.launch_refused("run")
        self.assertEqual([row["event"] for row in runs.host_events(self.directory)], ["prepared", "network_created"])
        maintain(self.root, self.run_id)
        self.assertEqual((set(self.host.networks), runs.active_run(self.root)), ({"bridge"}, None))
        (self.directory / "lifecycle.jsonl").unlink()
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id, credential_ref="a" * 32)
        self.host.networks[self.names["network"]] = self.host.stock[self.names["network"]]  # cut before its row
        self.launch_refused("run")
        self.assertEqual(set(self.host.networks), {"bridge"})

    def idle(self):
        with state.serialized(self.root) as root:
            credentials._require_idle(root, "live")
            return release.idle_locked(root)

    def checked(self):
        """An account check that ran and exited."""
        self.failed = False
        launch(self.root, self.run_id, self.credentials, "preflight", scope=self.scope)
        next(item for name, item in self.host.containers.items() if "-preflight-" in name)["State"] = {
            "Running": False, "Status": "exited", "ExitCode": 0}
        self.failed = True

    def test_while_its_resources_cannot_be_removed_the_run_still_reads_as_before(self):
        self.host.fail = {"logs"}
        self.launch_refused("run")
        self.assertEqual((runs.observe(self.root, self.run_id)["state"], self.idle()), ("prepared", "idle"))
        maintain(self.root, self.run_id)
        self.checked()
        self.host.fail = {"logs"}
        self.launch_refused("run")
        self.assertEqual((runs.observe(self.root, self.run_id)["state"], self.idle()), ("preflight_complete", "idle"))

    def test_a_journal_no_launch_can_have_written_is_no_idle_release(self):
        self.launch_refused("run")
        state.append(self.directory / "out" / "events.jsonl", "connecting", self.run_id)
        with state.serialized(self.root) as root:
            self.assertEqual(release.idle_locked(root), "unavailable")

    def test_a_removed_checks_result_still_describes_the_run(self):
        self.checked()
        maintain(self.root, self.run_id)
        self.assertEqual(self.host.containers, {})
        with patch.object(runs, "_recycle"):  # before what the start made is removed
            self.launch_refused("run")
        view = views.observed(self.root, self.run_id)[0]
        self.assertEqual((view["host"]["state"], view["host"]["mode"], view["custody"]["archived"]),
                         ("preflight_complete", "preflight", True))
        self.assertEqual(self.idle(), "idle")
        maintain(self.root, self.run_id)
        self.assertEqual(self.host.containers, {})

    def test_the_same_request_makes_it_again_and_only_once_it_ran(self):
        self.enterContext(patch.object(control.reconcile, "require"))
        confirm = self.manifest["source"]["source_sha256"]
        self.enterContext(patch.object(control, "_review"))
        self.enterContext(patch.object(credentials, "run_path_locked", return_value=self.credentials))

        def start():
            return control.execute(self.authority.config, "start", self.run_id, {
                "request_id": "start-request-one", "confirm_real_orders": confirm}, binding=self.authority.binding)[0]
        self.assertNotEqual(start(), 202)
        self.failed = False
        self.assertEqual([start(), start()], [202, 202])
        self.assertEqual([row["event"] for row in runs.host_events(self.directory)].count("launch_requested"), 2)
