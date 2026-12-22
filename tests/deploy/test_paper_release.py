"""Fault injection uses stand-ins and temporary release state; no ledger or native run is modified."""

from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from deploy.paper_host import PAPER, PaperHost, held_starts, route_config
from deploy.paper_release import PaperRelease
from deploy.release_host import LEDGER, RELEASE_MEMORY_MIB, Config
from deploy.refusals import HostCondition
from tests.deploy._fakes import PaperStandIn

A, B, C = (letter * 40 for letter in "abc")
TARGET = {
    "revision": B,
    "service": "ghcr.io/qoeop/trade-service@sha256:" + "e" * 64,
    "runtime": "ghcr.io/qoeop/trade-runtime@sha256:" + "f" * 64,
}


class PaperReleaseTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.host = PaperStandIn(Path(root.name))
        self.source = Mock()
        self.source.ancestor.return_value = True
        self.release = PaperRelease(self.host, self.source)

    def test_the_release_waits_for_memory_also_when_paper_already_serves_its_revision(self):
        """The release's one memory wait: the Web and Live control candidates start even when Paper does not change."""
        self.host.disk = self.host.live = route_config(PAPER + B)
        self.host.memory_available = lambda: False
        with self.assertRaises(HostCondition) as raised:
            self.release.prepare(TARGET)
        self.assertEqual(raised.exception.summary,
                         f"host memory below the {RELEASE_MEMORY_MIB} MiB a handoff needs; the release waits")
        del self.host.memory_available
        self.assertIsNone(self.release.prepare(TARGET))

    def apply(self):
        """The Paper side as Release.apply drives it: warmed inside the journal, switched right after the Web commit."""
        plan = self.release.prepare(TARGET)
        self.release.start(TARGET, plan)
        self.release.switch(plan["candidate"])

    def test_start_warms_the_candidate_beside_the_routed_controller(self):
        self.release.start(TARGET, self.release.prepare(TARGET))
        self.assertEqual((self.host.disk, self.host.live), (route_config(PAPER + A),) * 2)
        self.assertEqual(self.host.running, {PAPER + A: True, PAPER + B: True})
        self.assertEqual(self.host.calls, [], "nothing is stopped or routed before the Web commit")

    def test_success_switches_the_api_once_under_the_lifecycle_barrier(self):
        before = self.host.protected()
        self.apply()
        self.assertEqual((self.host.disk, self.host.live), (route_config(PAPER + B),) * 2)
        self.assertEqual(self.host.running, {PAPER + A: False, PAPER + B: True})
        self.assertEqual(self.host.calls, [("held",), ("stop", PAPER + A), ("held",), ("switch", PAPER + B, None)])
        self.assertEqual(self.host.protected(), before)
        self.assertFalse((self.host.state / "paper-transaction.json").exists(), "one journal (ceremony audit D3)")

    def test_a_switch_to_the_routed_controller_changes_nothing(self):
        self.release.switch(PAPER + A)
        self.assertEqual(self.host.calls, [])

    def test_a_switch_interrupted_before_the_router_reload_reloads_it_when_it_runs_again(self):
        self.host.running[PAPER + B] = True
        self.host.disk = route_config(PAPER + B)  # on disk, never loaded
        self.release.switch(PAPER + B)
        self.assertEqual(self.host.live, route_config(PAPER + B))
        self.assertEqual(self.host.calls, [("switch", PAPER + B, None)])

    def test_a_held_starts_route_an_earlier_version_left_is_recognized_and_ended(self):
        """Ceremony audit D3: the earlier protocol's held-starts phase. Its route is no independent change, and the
        next release's `prepare` ends it."""
        with tempfile.TemporaryDirectory() as root:
            host = PaperHost(Config(state=Path(root)))
            held = held_starts(PAPER + A)
            host.disk_config = host.live_config = Mock(return_value=held)
            host.persist_route, host.switch = Mock(), Mock()
            host.known({PAPER + A})
            host.normalize()
            host.persist_route.assert_called_once_with(PAPER + A)
            host.switch.assert_called_once_with(PAPER + A)
            host.disk_config = Mock(return_value=route_config(PAPER + C, "all"))
            with self.assertRaisesRegex(RuntimeError, "independent change"):
                host.known({PAPER + A})

    def test_a_runtime_built_off_main_stops_before_candidate_creation(self):
        self.source.ancestor.return_value = False
        with self.assertRaisesRegex(RuntimeError, "not built from main"):
            self.apply()
        self.assertEqual(self.host.running, {PAPER + A: True})
        self.assertEqual(self.host.live, route_config(PAPER + A))
        self.assertEqual(self.host.calls, [])

    def test_a_lost_barrier_leaves_the_previous_controller_routed(self):
        self.host.failure = "lock"
        with self.assertRaisesRegex(RuntimeError, "lock lost"):
            self.apply()
        self.assertEqual((self.host.disk, self.host.live), (route_config(PAPER + A),) * 2)
        self.assertTrue(self.host.running[PAPER + A])

    def test_a_candidate_stopped_by_a_host_restart_is_started_and_warmed_before_the_switch(self):
        plan = self.release.prepare(TARGET)
        self.release.start(TARGET, plan)
        self.host.running[PAPER + B] = False
        self.host.failure = "warm"
        with self.assertRaisesRegex(RuntimeError, "never became ready"):
            self.release.switch(plan["candidate"])
        self.assertEqual(self.host.live, route_config(PAPER + A))
        self.host.failure = None
        self.release.switch(plan["candidate"])
        self.assertEqual(self.host.live, route_config(PAPER + B))

    def test_restore_stops_an_unrouted_candidate_without_the_lifecycle_barrier(self):
        self.release.start(TARGET, self.release.prepare(TARGET))
        self.release.restore(PAPER + B, PAPER + A)
        self.assertEqual(self.host.running, {PAPER + A: True, PAPER + B: False})
        self.assertEqual(self.host.calls, [("stop", PAPER + B)])
        self.assertEqual(self.host.live, route_config(PAPER + A))

    def test_restore_after_a_return_by_hand_routes_the_previous_controller_back(self):
        """deploy/remote/README.md: the Web was returned by hand, so the routed candidate gives the API back."""
        self.apply()
        self.release.restore(PAPER + B, PAPER + A)
        self.assertEqual((self.host.disk, self.host.live), (route_config(PAPER + A),) * 2)
        self.assertEqual(self.host.running, {PAPER + A: True, PAPER + B: False})
        del self.host.running[PAPER + A]  # no previous controller left: the rollback stops with its journal
        self.host.disk = self.host.live = route_config(PAPER + B)
        with self.assertRaisesRegex(RuntimeError, "previous Paper controller is gone"):
            self.release.restore(PAPER + B, PAPER + A)
        self.assertEqual(self.host.live, route_config(PAPER + B))

    def test_a_switch_holds_the_lifecycle_lock_on_the_image_of_the_controller_it_routes(self):
        """#5011: a candidate whose own image cannot run the barrier never wedges a return to the previous one."""
        images = {PAPER + A: "ghcr.io/qoeop/trade-service@sha256:" + "8" * 64,
                  PAPER + B: "ghcr.io/qoeop/trade-service@sha256:" + "9" * 64}
        inspect, barrier, used = self.host.inspect, self.host.barrier, []
        self.host.inspect = lambda name: {**inspect(name), "image": images[name]}

        @contextmanager
        def recorded(service):
            used.append(service)
            with barrier(service) as held:
                yield held

        self.host.barrier = recorded
        self.apply()
        self.release.restore(PAPER + B, PAPER + A)
        self.assertEqual(used, [images[PAPER + B], images[PAPER + A]])

    def test_real_boundary_rejects_all_native_strategy_names(self):
        host = PaperHost(Config())
        host.docker = Mock()
        for name in ("trade-paper-x-3-runner", "trade-paper-x-3-egress", "trade-ide-ledger-1"):
            with self.assertRaises(RuntimeError):
                host.stop(name)
        host.docker.assert_not_called()

    def test_a_controller_host_has_none_of_the_web_s_methods(self):
        """#5721: a Web's profiles, creation, probes and warm-up are WebHost's; a Paper controller called on one fails."""
        for method in ("prepare", "create", "probe", "exec_probe", "exec_health", "health", "warm"):
            self.assertFalse(hasattr(PaperHost, method), method)

    def test_a_controller_stops_and_starts_only_when_it_exists_in_the_other_state(self):
        """#5531: PaperHost's own stop() skipped DockerHost's exists() guard; it now inherits start() and stop()."""
        name, calls = PAPER + A, []
        state = {"listed": True, "running": True}

        def docker(*args, **kwargs):
            calls.append(args)
            if args[0] == "inspect":
                return json.dumps({"revision": A, "running": state["running"]})
            if args[0] == "ps":
                return name if state["listed"] else ""
            return ""

        host = PaperHost(Config())
        host.docker = docker
        host.stop(name)
        self.assertIn(("stop", "--time", "30", name), calls)
        state["listed"], calls[:] = False, []
        host.stop(name)
        self.assertEqual([call[0] for call in calls], ["inspect", "ps"], "a container gone is not stopped")
        state.update(listed=True, running=False)
        host.start(name)
        self.assertIn(("start", name), calls)
        state["running"], calls[:] = True, []
        host.start(name)
        self.assertEqual([call[0] for call in calls], ["inspect", "inspect"], "a running one is not started")

    def test_controllers_take_the_ledgers_numeric_user(self):
        host = PaperHost(Config())
        host.docker = Mock(return_value="1000:1000")
        common = host.common()
        self.assertEqual(common[:2], ["--user", "1000:1000"])
        host.docker.assert_called_once_with("inspect", "--format", "{{.Config.User}}", LEDGER)
        host.docker.return_value = "root"
        with self.assertRaisesRegex(RuntimeError, "numeric unprivileged"):
            host.common()

    def test_controllers_get_the_deployments_paper_memory_budget_only_when_set(self):
        for memory, expected in (("4g", ["TRADE_PAPER_MEMORY=4g"]), ("", [])):
            with self.subTest(memory=memory), tempfile.TemporaryDirectory() as root:
                host = PaperHost(Config(state=Path(root), paper_memory=memory))
                host.docker = Mock(return_value="1000:1000")
                host.exists = Mock(return_value=False)
                host.create_controller(PAPER + B, TARGET["service"], TARGET["runtime"])
                create = next(call.args for call in host.docker.call_args_list if call.args[0] == "create")
                env = [create[i + 1] for i, arg in enumerate(create) if arg == "--env"]
                self.assertEqual([value for value in env if value.startswith("TRADE_PAPER_MEMORY=")], expected)
                self.assertIn("MALLOC_ARENA_MAX=2", env)
