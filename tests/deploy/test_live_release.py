"""Paired releases use fake Docker and isolated custody; no venue or active ledger is touched."""

import contextlib
import copy
import dataclasses
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy import release
from deploy.live_configuration import CONTROL, EXECUTION, PASSPHRASE_MOUNT
from deploy.live_host import LIVE, LiveHost
from deploy.notices import Notices
from deploy.release import Release, failure_summary
from deploy.release_host import PULL_TIMEOUT_SECONDS, PULL_WAIT_SECONDS, RELEASE_MEMORY_MIB
from deploy.release_host import FRONTEND, RUNTIME_REF, SERVICE_REF, SOURCE, WEB, Config
from deploy.web_host import WebHost
from deploy.refusals import DockerFailure, HostCondition, ReleaseRefusal
from tests.deploy._fakes import (A, B, C, OWNER, PAIR, RUNTIME, SERVICE, TARGET, Crash, PairHost, PairLive,
                                 paper_release)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


class PairedReleaseTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.host = PairHost(Path(directory.name).resolve())
        self.source = Mock()
        self.live = PairLive(self.host, self.source)
        self.release = Release(self.host, self.source, live=self.live, paper=paper_release(self.host))
        original = self.release.journal

        def journal(*args, **kwargs):
            self.host.assert_locked()
            return original(*args, **kwargs)

        self.release.journal = journal
        clear = self.release.clear

        def checked_clear():
            self.host.assert_locked()
            clear()

        self.release.clear = checked_clear

    def test_two_releases_keep_their_companion_and_socket(self):
        self.release.apply(PAIR)
        self.release.apply({**PAIR, "revision": C})
        self.assertEqual(self.host.disk, WEB + C)
        self.assertEqual(self.host.live, WEB + C)
        self.assertEqual(self.live.created, [(WEB + B, SERVICE), (WEB + C, SERVICE)])
        self.assertEqual(self.host.socket_mounts, {
            WEB + B: self.host.state / "live" / B / "socket",
            WEB + C: self.host.state / "live" / C / "socket"})
        self.assertEqual(self.host.controls, [("start", WEB + B), ("stop", WEB + A),
                                             ("start", WEB + C), ("stop", WEB + B)])

    def test_busy_unavailable_or_existing_operation_defers_without_failure_or_container_changes(self):
        for status in ("busy", "unavailable"):
            with self.subTest(status=status):
                self.host.idle = status
                before = dict(self.host.containers)
                self.release.apply(PAIR)
                self.assertEqual(before, self.host.containers)
                self.assertFalse(self.release.transaction.exists())
                self.assertFalse(self.release.failed.exists())
        self.host.idle = "idle"
        fd = os.open(self.host.lock, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.release.apply(PAIR)
            self.assertFalse(self.release.transaction.exists())
        finally:
            os.close(fd)
        self.release.apply(PAIR)
        self.assertEqual(self.host.disk, WEB + B)

    def test_low_memory_refuses_before_the_journal_and_marks_nothing_failed(self):
        paper = self.release.paper().host  # the release's one memory wait is Paper's, on the same host
        paper.memory_available = lambda: False
        before = dict(self.host.containers)
        self.release.apply(PAIR)  # a host condition: the version waits (doctor 20261122-31)
        self.assertEqual(list(self.release.waits), [f"wait:host:{B}:host memory below the {RELEASE_MEMORY_MIB} MiB a "
                                                    "handoff needs; the release waits"])
        self.assertEqual((self.host.disk, self.host.live, self.host.containers), (WEB + A, WEB + A, before))
        self.assertFalse(self.release.transaction.exists())
        self.release.recover()
        self.assertFalse(self.release.failed.exists())
        del paper.memory_available
        self.release.apply(PAIR)  # the next tick, once there is headroom
        self.assertEqual(self.host.disk, WEB + B)

    def test_a_tick_that_meets_the_account_lock_leaves_the_wait_told_before_it(self):
        """#7010: such a tick cleared the wait, so the next one told it again."""
        sent: list[str] = []
        notices = Notices(self.host.state, call=lambda token, method, body: sent.append(body["text"]), log=lambda line: None)
        notices._token = lambda: ("token", 1)
        paper = self.release.paper()
        self.host.condition = Mock(return_value=None)
        for owner in (True, False):  # the lock is met as the owner is asked, or only before the journal
            sent.clear()
            for state, told in (("low", 1), ("locked", 1), ("low", 1), ("busy", 1), ("low", 2)):  # a busy Live is an answer
                fresh = Release(self.host, self.source, live=self.live, paper=paper)
                with (patch.object(release, "Release", return_value=fresh), patch.object(release, "drift", return_value={}),
                      patch.object(Notices, "watch"), patch.object(fresh, "tick", Mock(side_effect=lambda fresh=fresh: fresh.apply(PAIR) or False)),
                      patch.object(self.live, "current", return_value=owner), self.host.lock.open() as lock,
                      patch.object(paper.host, "memory_available", return_value=state != "low"),
                      patch.object(self.host, "idle", "busy" if state == "busy" else self.host.idle)):
                    if state == "locked":
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                    release.tick(self.host, notices)
                with self.subTest(owner=owner, state=state):
                    self.assertEqual((len(sent), self.host.disk), (told, WEB + A))
            notices.observe("wait", {})
            notices.send()

    def test_late_independent_cli_or_unknown_state_rolls_back_without_requiring_idle(self):
        self.host.on_warm = lambda name: name == WEB + B and setattr(self.host, "idle", "busy")
        self.release.apply(PAIR)  # rolled back; a Live run is the host's, not a verdict on B (doctor 20261122-31)
        self.assertEqual((self.host.disk, self.host.live), (WEB + A, WEB + A))
        self.assertTrue(self.host.containers[LIVE + A])
        self.assertFalse(self.host.containers[LIVE + B])
        self.assertFalse(self.release.transaction.exists())
        self.assertFalse(self.release.failed.exists())
        self.assertEqual(list(self.release.waits), [f"wait:host:{B}:Live account admission unavailable"])

    def test_failure_and_crash_restore_both_sides_and_never_stop_current_control(self):
        self.host.fail = "crash"
        with self.assertRaises(Crash):
            self.release.apply(PAIR)
        self.assertTrue(self.release.transaction.exists())
        self.assertTrue(self.host.containers[LIVE + A])
        self.assertTrue(self.host.containers[LIVE + B])
        self.host.fail = None
        self.release.recover()
        self.assertEqual(self.host.disk, WEB + A)
        self.assertEqual(self.host.controls, [("start", WEB + B), ("start", WEB + A), ("stop", WEB + B)])

    def test_a_crash_after_the_disk_commit_rolls_forward_whether_or_not_the_journal_was_removed(self):
        clear = self.release.clear
        self.release.clear = Mock(side_effect=Crash())
        with self.assertRaises(Crash):
            self.release.apply(PAIR)
        self.assertEqual(self.host.disk, WEB + B)
        self.assertTrue(self.release.transaction.exists())
        self.release.clear = clear
        self.release.recover()
        self.assertEqual(self.host.disk, WEB + B)
        self.assertFalse(self.release.transaction.exists())
        self.assertFalse(self.release.failed.exists())
        self.assertFalse(self.host.containers[LIVE + A], "the roll forward stops the previous control")
        self.setUp()
        self.live.stop_others = Mock(side_effect=Crash())  # the process dies once the journal is removed
        with self.assertRaises(Crash):
            self.release.apply(PAIR)
        self.assertFalse(self.release.transaction.exists())
        self.release.recover()
        self.assertEqual(self.host.disk, WEB + B)

    def test_withdrawal_prevents_any_switch(self):
        self.host.on_warm = lambda _: setattr(self.source.ensure, "side_effect", RuntimeError("main changed"))
        with self.assertRaises(RuntimeError):
            self.release.apply(PAIR)
        self.assertEqual(self.host.disk, WEB + A)
        self.assertTrue(self.host.containers[LIVE + A])

    def test_lock_missing_symlink_or_replaced_inode_is_not_a_new_lock(self):
        self.live.configs[WEB + B] = self.live.facts()
        self.host.lock.unlink()
        with self.assertRaises(FileNotFoundError):
            with self.live.barrier(WEB + B, SERVICE, idle=True):
                self.fail("missing lock was accepted")
        self.assertFalse(self.host.lock.exists())
        other = self.host.lock.with_name("other")
        other.touch(mode=0o600)
        self.host.lock.symlink_to(other)
        with self.assertRaises(OSError):
            with self.live.barrier(WEB + B, SERVICE):
                self.fail("symlink lock was accepted")
        self.host.lock.unlink()
        self.host.lock.touch(mode=0o600)
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            with self.live.barrier(WEB + B, SERVICE) as held:
                self.host.lock.unlink()
                self.host.lock.touch(mode=0o600)
                held()

    def test_host_keeps_lock_after_read_only_inspector_returns_until_metadata_is_written(self):
        self.live.configs[WEB + B] = self.live.facts()
        code = ("import fcntl,os,sys; f=os.open(sys.argv[1],os.O_RDONLY); print('waiting',flush=True);"
                "fcntl.flock(f,fcntl.LOCK_EX); print('acquired',flush=True)")
        with self.live.barrier(WEB + B, SERVICE, idle=True):
            child = subprocess.Popen([sys.executable, "-c", code, str(self.host.lock)],
                                     stdout=subprocess.PIPE, text=True)
            self.assertEqual(child.stdout.readline().strip(), "waiting")
            with self.assertRaises(subprocess.TimeoutExpired):
                child.wait(timeout=.1)
            self.release.journal(WEB + B, WEB + A)
        self.assertEqual(child.communicate(timeout=5)[0].strip(), "acquired")
        self.assertEqual(child.returncode, 0)


    def test_a_held_account_lock_is_not_a_busy_account(self):
        fd = os.open(self.host.lock, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)  # a reader, as the browser's listing holds it
            self.release.apply(PAIR)
        finally:
            os.close(fd)
        self.assertEqual((self.host.disk, self.host.inspected, self.live.created), (WEB + A, [], []))
        self.assertFalse(self.release.failed.exists())

    def test_busy_live_waits_and_asks_only_the_owner_each_tick(self):
        self.host.idle = "busy"
        for _ in range(2):
            self.release.apply(PAIR)
        self.assertEqual((self.host.disk, self.host.inspected, self.live.created), (WEB + A, [A, A], []))
        self.assertFalse(self.release.transaction.exists())
        self.host.idle = "idle"
        self.release.apply(PAIR)
        self.assertEqual(self.host.disk, WEB + B)

    def test_live_turning_busy_after_the_owner_answered_idle_keeps_the_pair_for_the_next_tick(self):
        answers = iter(("idle", "busy"))
        self.host.inspect_hook = lambda: setattr(self.host, "idle", next(answers))
        self.release.apply(PAIR)
        self.assertEqual((self.host.disk, self.host.inspected), (WEB + A, [A, B]))
        self.assertFalse(self.release.transaction.exists())
        self.assertFalse(self.release.failed.exists())

    def test_a_live_busy_or_account_lock_wait_journals_neither_side(self):
        from deploy.paper_host import PAPER, route_config

        def owner_busy():
            self.host.idle = "busy"

        def candidate_busy():
            answers = iter(("idle", "busy"))
            self.host.inspect_hook = lambda: setattr(self.host, "idle", next(answers))

        for wait in (owner_busy, candidate_busy):
            with self.subTest(wait=wait.__name__):
                self.setUp()
                paper = self.release.paper()
                wait()
                self.release.apply(PAIR)
                self.assertFalse(self.release.transaction.exists())
                self.assertEqual(paper.host.live, route_config(PAPER + A))
                self.assertNotIn(PAPER + B, paper.host.running)
                self.assertFalse(self.release.failed.exists())
        self.setUp()
        paper = self.release.paper()
        fd = os.open(self.host.lock, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            self.release.apply(PAIR)
        finally:
            os.close(fd)
        self.assertNotIn(PAPER + B, paper.host.running)
        self.release.apply(PAIR)
        self.assertEqual((self.host.disk, paper.host.disk), (WEB + B, route_config(PAPER + B)))

    def test_a_failing_inspection_is_an_unavailable_account_and_fails_no_tick(self):
        self.host.inspect_failure = True
        self.release.apply(PAIR)
        self.assertEqual((self.host.disk, self.live.created), (WEB + A, []))
        self.assertFalse(self.release.failed.exists())
        self.assertEqual(self.release.waits, {})  # told in the journal alone (deploy/remote/README.md)

    def test_a_host_without_lives_directory_waits_with_that_reason(self):
        with patch.object(self.live, "common", side_effect=HostCondition("x", "Live's market directory missing")):
            self.release.apply(PAIR)
        self.assertEqual((self.host.disk, self.release.failed.exists()), (WEB + A, False))
        self.assertEqual(list(self.release.waits), [f"wait:host:{B}:Live's market directory missing"])

    def test_a_changed_market_directory_pairs_a_new_control_once_live_is_idle(self):
        self.live.configs[WEB + A] = {**self.live.facts(), "market_root": "/earlier/market"}
        self.host.idle = "busy"
        self.release.apply(PAIR)
        self.assertEqual(self.host.disk, WEB + A, "a busy account keeps the pair")
        self.host.idle = "idle"
        self.release.apply(PAIR)
        self.assertEqual(self.host.disk, WEB + B)
        # Only the candidate's control reads the host's current inputs, so only its inspection answers.
        self.assertEqual(set(self.host.inspected), {B})
        self.assertEqual(self.live.configs[WEB + B]["market_root"], str(self.host.config.data / "market"))
        self.assertEqual(self.live.configs[WEB + A]["market_root"], "/earlier/market", "the old control keeps its inputs")


class LiveHostBoundaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.market = self.base / "data/market"
        self.market.mkdir(parents=True)
        self.web = WebHost(Config(state=self.base / "release", data=self.base / "data"))
        self.web.state.mkdir(mode=0o700)
        self.web.docker = Mock()
        self.web.pull = Mock(return_value=A)
        self.web.exists = Mock(return_value=False)
        self.source = Mock()
        self.live = LiveHost(self.web, self.source)
        self.live.owner = Mock(return_value=OWNER)
        self.root = self.web.state / "live-root"
        self.live.prepare(None, PAIR)

    def test_a_runtime_built_off_main_writes_no_new_control(self):
        self.source.ancestor.return_value = False
        with patch.object(self.live, "checked"), self.assertRaisesRegex(RuntimeError, "not built from main"):
            self.live.prepare(B, {**PAIR, "revision": C})
        self.source.ensure.assert_called_once()  # only by setUp's prepare
        self.assertFalse(os.path.lexists(self.live.configuration(WEB + C)))
        self.assertFalse(os.path.lexists(self.live.socket(WEB + C)))

    def write_snapshot(self, name, **changes):
        path = self.live.configuration(name)
        path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))

    def test_the_snapshot_is_the_hosts_inputs_and_a_changed_market_reaches_only_a_new_control(self):
        self.assertEqual(self.live.snapshot(WEB + B), {
            "format": CONTROL, "root": str(self.root),
            "research_ledger": str(self.web.state / "profiles/research.json"), "market_root": str(self.market),
            "runtime": RUNTIME, "socket": str(self.live.socket(WEB + B) / "control.sock")})
        self.assertEqual(self.live.configuration(WEB + B).stat().st_mode & 0o777, 0o600)
        with patch.object(self.live, "checked") as checked:
            self.live.prepare(B, {**PAIR, "revision": C})
        checked.assert_called_once_with(WEB + B)
        self.assertTrue(self.live.current(B))
        moved = self.base / "moved/market"
        moved.mkdir(parents=True)
        self.web.config = dataclasses.replace(self.web.config, data=moved.parent)
        self.assertFalse(self.live.current(B))
        with self.live.barrier(WEB + B) as held:
            held()  # the owner stays inspectable: its custody is unchanged
        with patch.object(self.live, "checked"):
            self.live.prepare(B, {**PAIR, "revision": A})
        self.assertEqual(self.live.snapshot(WEB + A)["market_root"], str(moved))
        self.assertEqual(self.live.snapshot(WEB + B)["market_root"], str(self.market))

    def test_a_switch_to_execution_only_reaches_only_a_new_control_with_the_passphrase_read_only(self):
        self.web.config = dataclasses.replace(self.web.config, live_execution_only=True)
        self.assertFalse(self.live.current(B), "the owner's full control is not this host's mode")
        with patch.object(self.live, "checked"):
            self.live.prepare(B, {**PAIR, "revision": C})
        self.assertEqual(self.live.snapshot(WEB + C)["format"], EXECUTION)
        self.assertEqual(self.live.snapshot(WEB + B)["format"], CONTROL, "the old control keeps its inputs")
        passphrase = self.base / "passphrase"
        with patch("deploy.live_host.PASSPHRASE_DIR", passphrase):
            with self.assertRaisesRegex(HostCondition, "install-exec.sh"):
                self.live.common(WEB + C)
            with self.assertRaises(HostCondition), self.live.barrier(WEB + C, SERVICE, idle=True):  # no busy Live (#6984)
                pass
            passphrase.mkdir(mode=0o700)
            mounts = self.live.common(WEB + C)
        self.assertIn(f"type=bind,src={passphrase},dst={PASSPHRASE_MOUNT},readonly", mounts)
        self.assertFalse(any(PASSPHRASE_MOUNT in item for item in self.live.common(WEB + B)))
        # Neither ledger readers nor the market: what it never reads, it cannot read.
        self.assertFalse(any("ledger-readers" in item or str(self.market) in item for item in mounts))
        self.assertTrue(any(str(self.market) in item for item in self.live.common(WEB + B)))

    def test_a_snapshot_names_only_its_own_states_root_and_reader_in_the_current_format(self):
        for changes in ({"root": str(self.base / "custody")},
                        {"research_ledger": str(self.base / "reader.json")},
                        {"format": "live-control-v1"},
                        {"sources": []},
                        {"market_root": "relative/market"}):
            with self.subTest(changes=changes):
                original = self.live.configuration(WEB + B).read_bytes()
                self.write_snapshot(WEB + B, **changes)
                with self.assertRaisesRegex(RuntimeError, "does not match its release|absolute bind paths"):
                    self.live.prepare(B, {**PAIR, "revision": C})
                with self.assertRaisesRegex(RuntimeError, "does not match its release|absolute bind paths"):
                    with self.live.barrier(WEB + B):
                        pass
                self.live.configuration(WEB + B).write_bytes(original)

    def test_a_snapshot_without_a_control_follows_the_host_and_one_with_a_control_is_kept(self):
        self.web.config = dataclasses.replace(self.web.config, data=self.base / "moved")
        (self.base / "moved/market").mkdir(parents=True)
        self.live.prepare(None, PAIR)  # the earlier attempt at B created no control
        self.assertEqual(self.live.snapshot(WEB + B)["market_root"], str(self.base / "moved/market"))
        self.web.config = dataclasses.replace(self.web.config, data=self.base / "data")
        self.web.exists.return_value = True
        with self.assertRaisesRegex(RuntimeError, "binds different inputs"):
            self.live.prepare(None, PAIR)
        self.assertEqual(self.live.snapshot(WEB + B)["market_root"], str(self.base / "moved/market"))

    def test_the_first_pairing_creates_the_root_and_lock_once_for_their_owner(self):
        root, lock = self.root.lstat(), (self.root / "account.lock").lstat()
        self.assertEqual((root.st_mode & 0o7777, lock.st_mode & 0o7777), (0o700, 0o600))
        self.assertEqual({(root.st_uid, root.st_gid), (lock.st_uid, lock.st_gid)}, {(os.getuid(), os.getgid())})
        self.live.prepare(None, PAIR)
        self.assertEqual((self.root / "account.lock").lstat().st_ino, lock.st_ino, "never created again")
        self.assertEqual(LiveHost.owner(self.live), (0, 0), "on a host, root's")
        # The owner's group, even where the release state's directory would give another.
        other = next((gid for gid in os.getgroups() if gid != os.getgid()), None)
        if other is None:
            self.skipTest("this user belongs to one group only")
        shutil.rmtree(self.root)
        self.live.owner.return_value = (os.getuid(), other)
        self.live.prepare(None, PAIR)
        for path in (self.root, self.root / "account.lock"):
            self.assertEqual((path.lstat().st_uid, path.lstat().st_gid), (os.getuid(), other))

    def test_an_existing_root_that_differs_is_refused_and_never_repaired(self):
        lock = self.root / "account.lock"

        def refused():
            with self.assertRaisesRegex(RuntimeError, "differs from its product installation"):
                self.live.prepare(None, PAIR)

        self.live.owner.return_value = (os.getuid(), os.getgid() + 4242)  # another owner
        refused()
        self.assertEqual((self.root.lstat().st_gid, lock.lstat().st_gid), (os.getgid(), os.getgid()))
        self.live.owner.return_value = OWNER
        for mode, path in ((0o750, self.root), (0o640, lock)):
            path.chmod(mode)
            refused()
            self.assertEqual(path.lstat().st_mode & 0o777, mode)
            path.chmod(mode & 0o700)
        lock.unlink()
        refused()
        self.assertFalse(os.path.lexists(lock), "a missing lock is never recreated in an existing root")
        self.root.rmdir()
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        (elsewhere / "account.lock").touch(mode=0o600)
        self.root.symlink_to(elsewhere, target_is_directory=True)
        refused()
        self.assertTrue(self.root.is_symlink())

    def test_an_unfinished_creation_is_started_again_and_no_other_state_is_touched(self):
        shutil.rmtree(self.root)
        staged = self.web.state / "live-root.new"
        staged.mkdir(mode=0o700)
        (staged / "account.lock").touch(mode=0o600)
        (staged / "stray").write_text("")
        self.live.prepare(None, PAIR)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["account.lock"])
        self.assertFalse(os.path.lexists(staged))

    def test_prune_and_runtimes_without_any_paired_control(self):
        shutil.rmtree(self.web.state / "live")
        shutil.rmtree(self.root)
        self.web.managed = Mock(return_value=[])
        self.live.prune(set())
        self.assertEqual(self.live.runtimes(), set())
        self.assertFalse(os.path.lexists(self.web.state / "live"))

    def test_control_and_inspector_mount_scopes_and_immutable_image_pair(self):
        self.web.pull.assert_any_call(SERVICE, SERVICE_REF, B)
        self.web.pull.assert_any_call(RUNTIME, RUNTIME_REF)
        self.source.ancestor.assert_any_call(A, B)  # the runtime's build commit is held to main
        with patch("deploy.live_host.DOCKER_SOCKET", self.root / "account.lock"), patch.object(self.live, "checked"):
            self.live.create(WEB + B, SERVICE)
            control = self.web.docker.call_args.args
            inspector = self.live.common(WEB + B, helper=True)
        self.assertIn(f"type=bind,src={self.root},dst={self.root}", control)
        self.assertIn(f"type=bind,src={self.root},dst={self.root},readonly", inspector)
        self.assertIn(f"type=bind,src={self.market},dst={self.market},readonly", control)
        self.assertFalse(any("research.json" in arg for arg in control), "the state mount holds the reader profile")
        self.assertIn(f"type=bind,src={self.live.state},dst={self.live.state},readonly", control)
        self.assertIn(f"type=bind,src={self.live.socket(WEB + B)},dst={self.live.socket(WEB + B)}", control)
        self.assertNotIn(FRONTEND, control)
        self.assertNotIn("--publish", control)
        self.assertIn(SERVICE, control)
        self.assertIn("--release-web", control)

    # What Docker said on the release host on 2026-12-23, when the lookup of ghcr.io failed: containerd reports the
    # 404 of its second path. And a registry that answers a download with a signed URL.
    NO_LOOKUP = (f'Error response from daemon: failed to resolve reference "{SERVICE}": {SERVICE}: not found')
    SIGNED = ('failed to copy: Get "https://pkg-containers.githubusercontent.com/ghcr1/blobs/x?se=2026&sig=SECRET": '
              "dial tcp: i/o timeout")

    def engine(self, host, held, *pulls):
        """`host.docker` with (`held` True) or without the image, whose pulls answer `pulls` in turn: an error, or None
        for one that succeeds."""
        image = json.dumps({"Architecture": "amd64", "RepoDigests": [SERVICE], "Config": {"Labels": {
            "org.opencontainers.image.revision": B, "org.opencontainers.image.source": SOURCE}}})
        answers, state = iter(pulls), {"held": held}

        def docker(*args, check=True, timeout=120):
            if args[0] == "image":
                return image if state["held"] else ""
            answer = next(answers)
            if answer is not None:
                raise answer
            state["held"] = True
            return ""

        host.docker = Mock(side_effect=docker)

    def pulled(self, host):
        return sum(call.args[0] == "pull" for call in host.docker.call_args_list)

    def test_a_held_digest_is_checked_without_asking_the_registry(self):
        host = WebHost(self.web.config)
        self.engine(host, True)
        self.assertEqual(host.pull(SERVICE, SERVICE_REF, B), B)
        with self.assertRaisesRegex(RuntimeError, "differs from admission"):  # held or not, it is held to admission
            host.pull(SERVICE, SERVICE_REF, A)
        self.assertEqual(self.pulled(host), 0)

    def test_a_pull_that_fails_is_tried_again_and_fails_the_tick_only_when_every_try_fails(self):
        host, out = WebHost(self.web.config), io.StringIO()
        failed = DockerFailure("pull", 1, self.NO_LOOKUP)
        with patch("deploy.release_host.time.sleep") as sleep, contextlib.redirect_stdout(out):
            self.engine(host, False, failed, failed, None)
            self.assertEqual(host.pull(SERVICE, SERVICE_REF, B), B)
            self.assertEqual([call.args[0] for call in sleep.call_args_list], list(PULL_WAIT_SECONDS[:2]))
            for said, reason in ((self.NO_LOOKUP, "the registry was not reached or did not serve the image"),
                                 (self.SIGNED, "the registry was not reached or did not serve the image"),
                                 ("write /var/lib/x: no space left on device", "the disk is full"),
                                 ("toomanyrequests: rate exceeded", "the registry limits this host's requests"),
                                 ("snapshot extract-1 does not exist: not found", "Docker's reason is in the log")):
                with self.subTest(said=said):
                    self.engine(host, False, *[DockerFailure("pull", 1, said)] * (len(PULL_WAIT_SECONDS) + 1))
                    with self.assertRaises(ReleaseRefusal) as raised:
                        host.pull(SERVICE, SERVICE_REF, B)
                    self.assertEqual(failure_summary(raised.exception),
                                     f"docker pull {SERVICE} failed on every try: {reason}")
                    self.assertEqual(raised.exception.key, f"docker pull {SERVICE}")  # one notice, whatever the reason
        self.assertIn("snapshot extract-1 does not exist", out.getvalue())
        self.assertIn("i/o timeout", out.getvalue())
        self.assertNotIn("SECRET", out.getvalue())

    def test_a_signature_whose_url_was_cut_off_is_not_logged(self):
        host, out = WebHost(self.web.config), io.StringIO()
        said = 'Get "https://x.example/blob?sig=' + "SECRET" * 300 + '": dial tcp: i/o timeout'
        error = subprocess.CompletedProcess([], 1, "", said)
        with patch("deploy.release_host.subprocess.run", return_value=error), \
                patch("deploy.release_host.time.sleep"), contextlib.redirect_stdout(out), \
                self.assertRaises(ReleaseRefusal):
            host.fetch(SERVICE)
        self.assertIn("dial tcp: i/o timeout", out.getvalue())
        self.assertNotIn("SECRET", out.getvalue())

    def test_the_tries_of_one_pull_share_its_time(self):
        host, clock = WebHost(self.web.config), [0.0]
        self.engine(host, False, *[DockerFailure("pull", 1, "EOF")] * 4)
        docker = host.docker.side_effect

        def slow(*args, **kwargs):
            clock[0] += 390 if args[0] == "pull" else 0
            return docker(*args, **kwargs)

        host.docker.side_effect = slow
        with patch("deploy.release_host.time") as time, contextlib.redirect_stdout(io.StringIO()):
            time.monotonic.side_effect = lambda: clock[0]
            time.sleep.side_effect = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
            with self.assertRaises(ReleaseRefusal):
                host.pull(SERVICE, SERVICE_REF, B)
        self.assertEqual([call.kwargs["timeout"] for call in host.docker.call_args_list if call.args[0] == "pull"],
                         [PULL_TIMEOUT_SECONDS, PULL_TIMEOUT_SECONDS - 400])

    def test_execution_image_admission_checks_actual_platform_source_revision_and_digest(self):
        image = {"Architecture": "amd64", "RepoDigests": [SERVICE], "Config": {"Labels": {
            "org.opencontainers.image.revision": B, "org.opencontainers.image.source": SOURCE}}}
        host = WebHost(self.web.config)
        host.docker = Mock(side_effect=lambda *args, **kwargs: json.dumps(image) if args[0] == "image" else "")
        self.assertEqual(host.pull(SERVICE, SERVICE_REF, B), B)
        variants = []
        for field, value in (("Architecture", "arm64"), ("RepoDigests", [])):
            changed = copy.deepcopy(image)
            changed[field] = value
            variants.append(changed)
        for field, value in (("org.opencontainers.image.revision", A),
                             ("org.opencontainers.image.source", "https://example.com/other")):
            changed = copy.deepcopy(image)
            changed["Config"]["Labels"][field] = value
            variants.append(changed)
        for changed in variants:
            with self.subTest(image=changed):
                host.docker.side_effect = lambda *args, **kwargs: json.dumps(changed) if args[0] == "image" else ""
                with self.assertRaisesRegex(RuntimeError, "differs from admission"):
                    host.pull(SERVICE, SERVICE_REF, B)
        self.engine(host, None, subprocess.TimeoutExpired(["docker", "pull", SERVICE], PULL_TIMEOUT_SECONDS))
        with self.assertRaises(ReleaseRefusal) as raised:  # a timed-out pull names the image, nothing else
            host.pull(SERVICE, SERVICE_REF, B)
        self.assertEqual(failure_summary(raised.exception),
                         f"docker pull {SERVICE} did not finish in {PULL_TIMEOUT_SECONDS} s")

    def test_retained_control_requires_bound_command_and_read_only_release_metadata(self):
        name = WEB + B
        value = self.live.snapshot(name)
        command = ["python", "-m", "cli.main", "live", "serve", "--configuration",
                   str(self.live.configuration(name)), "--release-state", str(self.live.state), "--release-web", name]
        mounts = [{"Type": "bind", "Source": path, "Destination": path, "RW": writable}
                  for path, writable in ((value["root"], True), (str(self.live.state), False),
                                         (str(self.live.socket(name)), True))]
        self.web.checked = Mock(return_value={"id": "control-id", "image": SERVICE, "running": True})
        self.web.docker.side_effect = lambda *args, **kwargs: json.dumps(command if "Cmd" in args[2] else mounts)
        self.assertEqual(self.live.checked(name)["id"], "control-id")
        mounts[1]["RW"] = True
        with self.assertRaisesRegex(RuntimeError, "mounts differ"):
            self.live.checked(name)
        mounts[1]["RW"] = False
        command[-1] = WEB + A
        with self.assertRaisesRegex(RuntimeError, "command or image"):
            self.live.checked(name)

    def test_existing_socket_directory_cannot_redirect_the_binding_or_expose_it(self):
        path = self.live.socket(WEB + B)
        path.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, "private release binding"):
            self.live.prepare(None, PAIR)
        path.rmdir()
        path.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "private release binding"):
            self.live.prepare(None, PAIR)

    def test_web_mount_is_read_only(self):
        self.web.docker.reset_mock()
        self.web.create(WEB + B, TARGET["image"], live_socket=self.live.socket(WEB + B))
        command = self.web.docker.call_args_list[0].args
        self.assertIn(f"type=bind,src={self.live.socket(WEB + B)},dst=/run/trade-live,readonly", command)
        self.assertIn("--live-socket=/run/trade-live/control.sock", command)
        self.assertIn("--live-router=ide-router", command)
        self.assertFalse(any(str(self.root) in arg for arg in command))
        self.assertFalse(any("docker.sock" in arg for arg in command))

    def test_stopping_the_other_controls_stops_each_verified_id_and_never_the_kept_one(self):
        self.web.managed = Mock(return_value=[LIVE + A, LIVE + B, LIVE + C])
        self.web.checked = Mock(side_effect=lambda name, prefix: {"id": "id-" + name.removeprefix(prefix)[:1]})
        self.live.stop_others(WEB + B)
        self.web.managed.assert_called_once_with(LIVE, running_only=True)
        self.assertEqual([call.args for call in self.web.docker.call_args_list[-2:]],
                         [("stop", "--time", "30", "id-a"), ("stop", "--time", "30", "id-c")])
        self.assertFalse(any(call.args[0] in {"rm", "kill", "update"} for call in self.web.docker.call_args_list))
