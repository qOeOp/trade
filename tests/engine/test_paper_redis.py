"""Native readback is checked after the FIFO marker: every owner event stored, in order, and nothing else."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from engine import paper_checkpoint as checkpoint, paper_redis
from engine.paper_redis import NativeCache


def stored(**lists):
    """A fake reply of Nautilus' keys: {"accounts:A-1": [event IDs], ...}, under the backend's trader prefix."""
    keys = {f"trader-T-1:{key}": [json.dumps({"Kind": {"event_id": event}}).encode() for event in events]
            for key, events in lists.items()}

    def command(port, *parts, timeout=1, items=32):
        if parts[0] == "SCAN":
            pattern = parts[3][:-1]
            return [b"0", [key.encode() for key in keys if key.startswith(pattern)]]
        if parts[0] == "LRANGE":
            return keys.get(parts[1], [])
        if parts[0] == "GET":
            return b"marker"
        if parts[0] == "SAVE":
            return b"OK"
        raise AssertionError(parts)
    return command


class NativeReadbackTests(unittest.TestCase):
    def backend(self):
        backend = NativeCache.__new__(NativeCache)
        backend.port, backend.prefix = 12345, "trader-T-1:"
        backend.output = backend.identity = backend.rdb = backend.root = Path("unused")
        return backend

    def freeze(self, expected, **lists):
        with mock.patch("engine.redis_child.command", side_effect=stored(**lists)) as command, \
                mock.patch.object(checkpoint, "publish", return_value={"cache_sha256": "x"}) as publish, \
                mock.patch.object(Path, "glob", return_value=[]):
            self.backend()._freeze(b"marker", {"accounts": {}, "orders": {}, "positions": {}, **expected})
        return command, publish

    def test_every_owner_event_stored_in_its_order_and_nothing_else_publishes_the_cut(self):
        _, publish = self.freeze({"accounts": {"A-1": ["a", "b"]}, "orders": {"O-1": ["i", "f"]}},
                                 **{"accounts:A-1": ["a", "b"], "orders:O-1": ["i", "f"]})
        publish.assert_called_once()

    def test_a_lost_reordered_or_unknown_write_keeps_the_checkpoint_dirty(self):
        owner = {"accounts": {"A-1": ["a", "b"]}, "orders": {"O-1": ["i", "f"]}}
        for case in ({"accounts:A-1": ["a"], "orders:O-1": ["i", "f"]},
                     {"accounts:A-1": ["b", "a"], "orders:O-1": ["i", "f"]},
                     {"accounts:A-1": ["a", "b"], "orders:O-1": ["i", "f"], "positions:P-1": ["f"]},
                     {"accounts:A-1": ["a", "b"]}):
            with self.subTest(case=case), self.assertRaisesRegex(checkpoint.Refusal, "readback differs"):
                self.freeze(owner, **case)

    def test_successful_marker_does_not_hide_a_failed_earlier_native_write(self):
        with mock.patch("engine.redis_child.command", side_effect=stored()) as command, \
                mock.patch.object(checkpoint, "publish") as publish:
            with self.assertRaisesRegex(checkpoint.Refusal, "readback differs"):
                self.backend()._freeze(b"marker", {"accounts": {"A-1": ["a"]}, "orders": {}, "positions": {}})
        self.assertNotIn("SAVE", [call.args[1] for call in command.call_args_list])
        publish.assert_not_called()


class NativeHealthTests(unittest.TestCase):
    def cache(self, poll=None, returncode=None):
        backend = NativeCache.__new__(NativeCache)
        backend.port = 12345
        backend.process = SimpleNamespace(poll=lambda: poll, returncode=returncode)
        backend.unanswered = None
        return backend

    def test_a_child_that_answers_is_healthy(self):
        with mock.patch("engine.redis_child.command", return_value=b"PONG") as ping:
            self.cache().health()
        ping.assert_called_once_with(12345, "PING", timeout=2.0)

    def test_an_exited_child_or_one_that_does_not_answer_is_unavailable(self):
        with mock.patch("engine.redis_child.command") as ping:
            with self.assertRaisesRegex(paper_redis.CacheUnavailable, "exited with -9"):
                self.cache(poll=-9, returncode=-9).health()
            ping.assert_not_called()
        for failure in ({"side_effect": ConnectionRefusedError("refused")}, {"side_effect": TimeoutError("timed out")},
                        {"return_value": b"LOADING"}, {"side_effect": OSError("native cache rejected the command")}):
            with self.subTest(failure=failure), mock.patch("engine.redis_child.command", **failure), \
                    mock.patch("time.monotonic", side_effect=[0.0, 10.0, 20.0, 30.0, 40.0]):
                backend = self.cache()
                for _ in range(4):
                    backend.health()
                with self.assertRaisesRegex(paper_redis.CacheUnavailable, "5 in a row over 40 s"):
                    backend.health()

    def test_a_host_stall_that_ends_within_the_window_does_not_end_the_run(self):
        """Release host runs 3 and 4 ended together on 2026-11-20 when the VM stalled and one PING went unanswered."""
        backend = self.cache()
        answers = [TimeoutError("timed out")] * 6 + [b"PONG"] + [TimeoutError("timed out")] * 4
        with mock.patch("engine.redis_child.command", side_effect=answers), \
                mock.patch("time.monotonic", side_effect=[float(t) for t in range(0, 100, 5)]):
            for _ in answers:
                backend.health()
        self.assertEqual(backend.unanswered[1], 4)

    def test_many_quick_misses_alone_and_one_late_miss_alone_do_not_end_the_run(self):
        for clock, misses in (([0.0, 1.0, 2.0, 3.0, 4.0, 5.0], 6), ([0.0, 60.0], 2)):
            with self.subTest(misses=misses), mock.patch("engine.redis_child.command", side_effect=TimeoutError()), \
                    mock.patch("time.monotonic", side_effect=clock):
                backend = self.cache()
                for _ in range(misses):
                    backend.health()

    def test_the_native_side_fails_fast_on_a_dead_cache(self):
        """rc7's defaults retry for minutes and `node.dispose()` then never returns (measured 2026-11-15: 92 s)."""
        process = SimpleNamespace(poll=lambda: None)
        with tempfile.TemporaryDirectory() as name, \
                mock.patch("engine.redis_child.start", return_value=(process, 4242)), \
                mock.patch("engine.redis_child.ready", return_value=True):
            backend = NativeCache(Path(name), "identity", "TRADER-001")
            backend.working.cleanup()
        fast = {"connection_timeout": 1, "response_timeout": 1, "number_of_retries": 0, "max_delay": 1}
        self.assertEqual({key: getattr(backend.config, key) for key in fast}, fast)
        self.assertEqual(backend.prefix, "trader-TRADER-001:")
