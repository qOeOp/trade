"""Paper's native cache (engine.paper_redis.NativeCache) under Redis faults, with the runtime image's redis-server.

Hosts without it skip; run in the execution image with this checkout's engine and tests mounted:
docker run --rm --network none -v "$PWD/engine:/opt/trade/engine:ro" -v "$PWD/tests:/opt/trade/tests:ro" \
  --entrypoint python ghcr.io/qoeop/trade-runtime:exec-main -m unittest tests.engine.test_paper_cache_faults
"""

import json
from pathlib import Path
import signal
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock
import uuid

from engine import redis_child
from engine.config import Refusal
from engine.paper_redis import CacheUnavailable, NativeCache
from tests.live_loopback.redis_clock import elsewhere

IDENTITY, TRADER = "fault-identity", "TRADER-001"


def journal(output: Path, line: str) -> None:
    with (output / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"event": line}) + "\n")


@unittest.skipUnless((redis_child.REDIS / "redis-server").exists(), "needs the runtime image's redis-server")
class CacheFaultTests(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(redis_child, "start", elsewhere(redis_child.start)))  # modules run beside it
        self.cache = NativeCache(self.output, IDENTITY, TRADER)
        self.addCleanup(lambda: self.cache.close())
        journal(self.output, "warmup")
        self.cut = self.cache.snapshot(None, {"step": 1})

    def restart(self) -> NativeCache:
        cache = NativeCache(self.output, IDENTITY, TRADER)
        self.addCleanup(cache.close)
        return cache

    def test_a_killed_cache_ends_the_run_and_the_next_process_recovers_the_checkpoint(self):
        self.cache.process.send_signal(signal.SIGKILL)
        self.cache.process.wait()
        with self.assertRaisesRegex(CacheUnavailable, "exited with -9"):
            self.cache.health()
        again = self.restart()
        self.assertEqual((again.restored, again.state()), (self.cut, {"step": 1}))

    def test_a_missing_original_refuses_recovery_and_keeps_the_cut(self):
        self.cache.close()
        (self.output / "recovery" / f"{self.cut['cache_sha256']}.rdb").unlink()
        with self.assertRaisesRegex(Refusal, "PAPER_RECOVERY_UNAVAILABLE: recovery original is missing"):
            NativeCache(self.output, IDENTITY, TRADER)
        self.assertTrue((self.output / "recovery" / "current.json").exists())

    def test_a_cache_killed_during_save_publishes_nothing_and_the_earlier_cut_recovers(self):
        filler = "x" * 4096  # 100 MB of keys: SAVE is still writing when the kill comes
        for first in range(0, 25_000, 2500):
            redis_child.command(self.cache.port, "MSET", *(part for key in range(first, first + 2500)
                                                          for part in (f"filler:{key}", filler)), timeout=30)
        command = redis_child.command

        def killed_during_save(port, *parts, timeout=1):
            if parts[:1] == ("SAVE",):
                threading.Timer(0.02, self.cache.process.send_signal, (signal.SIGKILL,)).start()
            return command(port, *parts, timeout=timeout)

        journal(self.output, "bar")
        with mock.patch.object(redis_child, "command", killed_during_save), \
                self.assertRaisesRegex(Refusal, "the native cache snapshot failed"):
            self.cache.snapshot(None, {"step": 2})
        self.assertTrue(any(path.name.startswith("temp-") for path in Path(self.cache.working.name).iterdir()))
        self.assertEqual(json.loads((self.output / "recovery" / "current.json").read_bytes()), self.cut)
        self.cache.close()
        with self.assertRaisesRegex(Refusal, "unhandled tail"):  # the bar after the cut was journaled
            NativeCache(self.output, IDENTITY, TRADER)
        with (self.output / "events.jsonl").open("r+b") as stream:
            stream.truncate(self.cut["journal_bytes"])
        self.assertEqual(self.restart().state(), {"step": 1})

    def test_a_lost_altered_or_moved_account_state_is_found_wherever_it_stands(self):
        """#6917: the owner's account against Redis's list after two cuts that held, with one fault at each place. The states old
        enough to have been in both cuts are compared like the new ones."""
        key = f"trader-{TRADER}:accounts:BINANCE-001"
        rows = [json.dumps({
            "account_id": "BINANCE-001", "account_type": "MARGIN", "base_currency": "USDT",
            "balances": [{"currency": "USDT", "total": f"{100 + n}.00000000 USDT", "locked": "4.00000000 USDT", "free": f"{96 + n}.00000000 USDT"}],
            "margins": [{"initial": "0.00000000 USDT", "maintenance": "4.00000000 USDT", "currency": "USDT",
                         "instrument_id": "BTCUSDT-PERP.BINANCE"}],
            "is_reported": False, "event_id": str(uuid.uuid4()), "ts_event": n, "ts_init": n, "info": None}) for n in range(40)]

        def hold(states) -> None:
            redis_child.command(self.cache.port, "DEL", key)
            for state in states:
                redis_child.command(self.cache.port, "RPUSH", key, state)

        def cut(owned) -> dict:
            owner = SimpleNamespace(account_for_venue=lambda _: owned, orders=list, positions=list,
                                    add=lambda name, value: self.cache.reader.insert(f"general:{name}", [value]))
            return self.cache.snapshot(owner, {"step": 2})
        hold(rows[:30])
        [earlier] = self.cache.accounts().values()
        cut(MarginAccountOwner(earlier))
        hold(rows)
        [account] = self.cache.accounts().values()
        owned = MarginAccountOwner(account)
        held = cut(owned)
        moved = [*rows[:5], rows[6], rows[5], *rows[7:]]
        for name, states in (
                ("the first lost", rows[1:]), ("an old one lost", rows[:10] + rows[11:]), ("a new one lost", rows[:35] + rows[36:]),
                ("the last lost", rows[:-1]), ("all since the last cut lost", rows[:30]), ("two exchanged", moved),
                ("an old one repeated later", [*rows, rows[3]]), ("the first margin", altered(rows, 0, "4.00000000 USDT", "4.00000001 USDT")),
                ("an old margin", altered(rows, 7, "4.00000000 USDT", "4.00000001 USDT")),
                ("an old balance", altered(rows, 7, "107.00000000", "107.00000001", "103.00000000", "103.00000001")),
                ("an old time", altered(rows, 7, '"ts_event": 7', '"ts_event": 8')),
                ("the last margin", altered(rows, 39, "4.00000000 USDT", "4.00000001 USDT")),
                ("one more state", [*rows, rows[0].replace(json.loads(rows[0])["event_id"], str(uuid.uuid4()))])):
            with self.subTest(name):
                hold(states)
                with self.assertRaisesRegex(Refusal, "differs from the owner|conflicting payloads"):
                    cut(owned)
                self.assertEqual(json.loads((self.output / "recovery" / "current.json").read_bytes()), held)
        hold([*rows[:9], rows[8], *rows[9:]])  # Nautilus appends the last state again on an update that changes nothing
        cut(owned)


def altered(rows: list[str], index: int, *changes: str) -> list[str]:
    """`rows` with the `index`th changed: each text of `changes` into the one after it, once."""
    row = rows[index]
    for old, new in zip(changes[::2], changes[1::2], strict=True):
        assert old in row, (old, row)
        row = row.replace(old, new, 1) if old != "4.00000000 USDT" else row.replace(f'maintenance": "{old}', f'maintenance": "{new}')
    return [*rows[:index], row, *rows[index + 1:]]


class MarginAccountOwner:
    """A native account as its Sandbox owner has it: in the calculating mode, with the same events."""

    def __init__(self, account):
        self.events, self.calculate_account_state = account.events, True


if __name__ == "__main__":
    unittest.main()
