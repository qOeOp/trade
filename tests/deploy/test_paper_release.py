"""Fault injection uses stand-ins and temporary release state; no ledger or native run is modified."""

from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from deploy.paper_host import PAPER, PaperHost, route_config
from deploy.paper_release import PaperRelease
from deploy.release_host import LEDGER, RELEASE_MEMORY_MIB, WEB, Config
from deploy.refusals import DockerFailure, HostCondition, ReaderFailure
from tests.deploy._fakes import Crash, PaperStandIn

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
        """The Paper side as Release.apply drives it; the Web side is reduced to its observation and route."""
        plan = self.release.prepare(TARGET)
        try:
            self.release.switch(TARGET, plan)
            assert self.host.live == route_config(PAPER + B, "starts"), "new runtime starts must wait until commit"
            if self.host.failure == "observe":
                raise RuntimeError("bad observation")  # the Web's observation through Web B and Paper B
            self.release.held(plan["candidate"])
            self.host.web.disk_route.return_value = WEB + B  # the Web release commits
            self.release.commit(plan["candidate"])
        except Exception:
            self.release.recover()
            raise

    def test_success_drains_controller_only_and_unfreezes_starts_after_commit(self):
        before = self.host.protected()
        self.apply()
        self.assertEqual(self.host.live, route_config(PAPER + B))
        self.assertFalse(self.host.running[PAPER + A])
        self.assertTrue(self.host.running[PAPER + B])
        self.assertFalse(self.release.transaction.exists())
        self.assertEqual(self.host.protected(), before)
        self.assertIn(("switch", PAPER + A, "all"), self.host.calls)
        self.assertGreater(sum(c[0] == "held" for c in self.host.calls), 1)

    def test_a_runtime_built_off_main_stops_before_handoff_or_candidate_creation(self):
        before = self.host.protected()
        self.source.ancestor.return_value = False
        with self.assertRaisesRegex(RuntimeError, "not built from main"):
            self.apply()
        self.assertEqual(self.host.running, {PAPER + A: True})
        self.assertEqual(self.host.live, route_config(PAPER + A))
        self.assertEqual(self.host.calls, [])
        self.assertFalse(self.release.transaction.exists())
        self.assertEqual(self.host.protected(), before)

    def test_pre_and_post_cutover_failures_restore_previous_without_new_runtime_starts(self):
        for failure in ("warm", "observe"):
            with self.subTest(failure=failure):
                self.setUp()
                self.host.failure = failure
                with self.assertRaises(RuntimeError):
                    self.apply()
                self.assertEqual(self.host.live, route_config(PAPER + A))
                self.assertTrue(self.host.running[PAPER + A])
                self.assertFalse(self.host.running[PAPER + B])
                self.assertTrue((self.release.failed / B).exists())
                self.assertFalse(self.release.transaction.exists())

    def test_crash_keeps_frozen_starts_until_recovery(self):
        self.host.failure = "crash"
        with self.assertRaises(Crash):
            self.apply()
        self.assertTrue(self.release.transaction.exists())
        self.assertEqual(self.host.disk, route_config(PAPER + B, "starts"))
        self.host.failure = None
        self.release.recover()
        self.assertEqual(self.host.live, route_config(PAPER + A))
        self.assertFalse(self.release.transaction.exists())

    def test_unknown_route_and_lost_barrier_preserve_transaction(self):
        self.host.failure = "crash"
        with self.assertRaises(Crash):
            self.apply()
        self.host.live = route_config(PAPER + C)
        with self.assertRaisesRegex(RuntimeError, "independent"):
            self.release.recover()
        self.assertTrue(self.release.transaction.exists())
        self.setUp()
        self.host.failure = "lock"
        with self.assertRaisesRegex(RuntimeError, "lock lost"):
            self.apply()
        self.assertTrue(self.host.running[PAPER + A])
        self.assertTrue(self.release.transaction.exists())

    def test_crash_after_the_web_commit_rolls_forward_and_an_open_web_journal_rolls_back(self):
        plan = self.release.prepare(TARGET)
        self.release.switch(TARGET, plan)
        self.host.web.disk_route.return_value = WEB + B
        (self.host.state / "transaction.json").write_text("{}")  # Web routed B on disk but not yet committed
        self.release.recover()
        self.assertEqual(self.host.live, route_config(PAPER + A))
        self.assertFalse(self.release.failed.exists(), "the Web's verified rollback marks the version")
        self.setUp()
        plan = self.release.prepare(TARGET)
        self.release.switch(TARGET, plan)
        self.host.web.disk_route.return_value = WEB + B  # the Web release committed B, then the process died
        self.release.recover()
        self.assertEqual((self.host.disk, self.host.live), (route_config(PAPER + B), route_config(PAPER + B)))
        self.assertFalse(self.host.running[PAPER + A])
        self.assertFalse(self.release.transaction.exists())
        self.assertFalse(self.release.failed.exists())

    def test_a_rollback_to_a_controller_that_cannot_stay_up_completes_and_one_that_stays_up_keeps_the_journal(self):
        """qOeOp/trade#4575: the previous controller is OOM-killed in a loop by its own image, so it never answers.
        Holding the journal cannot repair it and blocks the newer version that does; one that does not answer
        but is not restarting on its own keeps the journal, as does a changed protected container."""
        for silent in (DockerFailure("exec", 137, ""), ReaderFailure("Paper controller", "/api/paper/runs", "URLError")):
            with self.subTest(silent=silent):
                self.setUp()
                self.host.down = {PAPER + A: silent}
                self.host.restarts[PAPER + A] = 473
                self.host.failure = "observe"
                with self.assertRaisesRegex(RuntimeError, "bad observation"):
                    self.apply()
                self.assertEqual((self.host.disk, self.host.live), (route_config(PAPER + A),) * 2)
                self.assertTrue(self.host.running[PAPER + A])
                self.assertFalse(self.host.running[PAPER + B])
                self.assertTrue((self.release.failed / B).exists())
                self.assertFalse(self.release.transaction.exists())
        wrong = ReaderFailure("Paper controller", "/api/paper/health", "another active state")
        for change in ("not restarting", "answers wrongly", "protected"):
            with self.subTest(change=change):
                self.setUp()
                self.host.down = {PAPER + A: wrong if change == "answers wrongly" else DockerFailure("exec", 137, "")}
                self.host.restarts[PAPER + A] = 0 if change == "not restarting" else 473
                self.host.failure = "observe"
                self.host.changed = change == "protected"
                with self.assertRaisesRegex(RuntimeError, "docker exec failed|active state|protected container"):
                    self.apply()
                self.assertTrue(self.release.transaction.exists())
                self.assertFalse(self.release.failed.exists())

    def test_a_rollback_holds_the_lifecycle_lock_on_the_previous_controller_s_image(self):
        """A candidate whose own image cannot run the barrier would otherwise wedge every rollback (#5011); after a
        cutover the previous image cannot read the new ledger, so the candidate's holds it."""
        broken = "ghcr.io/qoeop/trade-service@sha256:" + "9" * 64
        images = {PAPER + A: TARGET["service"], PAPER + B: broken}
        inspect, barrier, used = self.host.inspect, self.host.barrier, []
        self.host.inspect = lambda name: {**inspect(name), "image": images[name]}

        @contextmanager
        def checked(service):
            used.append(service)
            if service == broken:
                raise RuntimeError("Paper lifecycle barrier was lost or did not become ready")
            with barrier(service) as held:
                yield held

        self.host.barrier = checked
        self.host.failure = "observe"
        with self.assertRaisesRegex(RuntimeError, "bad observation"):
            self.apply()
        self.assertNotIn(broken, used)
        self.assertEqual(self.host.live, route_config(PAPER + A))
        self.assertFalse(self.release.transaction.exists())
        self.release.lenient = True
        self.release.switch(TARGET, {"candidate": PAPER + B, "previous": PAPER + A})
        with self.assertRaisesRegex(RuntimeError, "barrier was lost"):
            self.release.recover()
        self.assertEqual(used[-1], broken)

    def test_rolling_forward_never_overwrites_an_independent_route(self):
        plan = self.release.prepare(TARGET)
        self.release.switch(TARGET, plan)
        self.host.web.disk_route.return_value = WEB + B
        self.host.live = route_config(PAPER + C)
        with self.assertRaisesRegex(RuntimeError, "independent"):
            self.release.recover()
        self.assertEqual(self.host.live, route_config(PAPER + C))
        self.assertTrue(self.release.transaction.exists())

    def test_commit_before_unfreeze_is_repaired_without_rolling_back_a_new_runtime(self):
        self.host.live = self.host.disk = route_config(PAPER + B, "starts")
        self.host.running[PAPER + B] = True
        self.release.recover()
        self.assertEqual(self.host.disk, route_config(PAPER + B))
        self.assertFalse(any(c[0] == "stop" for c in self.host.calls))

    def test_independent_route_change_inside_the_lifecycle_barrier_is_not_overwritten(self):
        self.host.ensure_protected = lambda _: setattr(self.host, "live", route_config(PAPER + C))
        with self.assertRaisesRegex(RuntimeError, "independent"):
            self.apply()
        self.assertEqual(self.host.live, route_config(PAPER + C))
        self.assertTrue(self.host.running[PAPER + A])
        self.assertFalse(any(call[0] == "stop" for call in self.host.calls))
        self.assertTrue(self.release.transaction.exists())

    def test_uncommitted_candidate_independently_unfrozen_must_not_be_stopped_or_rolled_back(self):
        self.host.failure = "crash"
        with self.assertRaises(Crash):
            self.apply()
        self.host.live = route_config(PAPER + B)
        before = list(self.host.calls)
        with self.assertRaisesRegex(RuntimeError, "independent unfreeze"):
            self.release.recover()
        self.assertEqual(self.host.calls, before)
        self.assertTrue(self.host.running[PAPER + B])
        self.assertTrue(self.release.transaction.exists())

    def test_real_boundary_rejects_all_native_strategy_names(self):
        host = PaperHost(Config())
        host.docker = Mock()
        for name in ("trade-paper-x-3-runner", "trade-paper-x-3-egress", "trade-ide-ledger-1"):
            with self.assertRaises(RuntimeError):
                host.stop(name)
        host.docker.assert_not_called()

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
