"""The native Paper cache's local Redis process and durable FIFO barrier.

Redis contains Nautilus' own serialized state, not an alternative account or matching engine.
It listens only on loopback inside the runner. No credential is accepted or supplied.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from nautilus_trader.model import Venue

from engine import paper_checkpoint as checkpoint, redis_child
from engine.config import ACCOUNT_CONTRACT, atomic


MARKER = "paper-recovery"
SECONDS = 10.0
ITEMS = 1 << 20  # the longest list or set a read takes: an account's states grow by one per account update
HEALTH_SECONDS = 2.0
# How long PING may go unanswered by a cache whose process is alive before the run ends. A host that stalls (the
# release host's VM did for seconds at a time on 2026-11-20, steal time to 9.8%) misses PINGs it answers again a moment
# later; both checks must hold, so one late check after a long stall is not enough on its own.
STALL_SECONDS = 30.0
STALL_PINGS = 5


class CacheUnavailable(Exception):
    """The native cache process exited or does not answer: the run cannot keep the cache its checkpoint needs."""


class NativeCache:
    def __init__(self, output: Path, identity: str, trader_id: str):
        self.output, self.identity = output, identity
        self.root = output / "recovery"
        self.root.mkdir(parents=True, exist_ok=True)
        self.process: subprocess.Popen | None = None
        self.io = ThreadPoolExecutor(max_workers=1, thread_name_prefix="paper-native-cache")
        self.working = tempfile.TemporaryDirectory(prefix="paper-native-cache-")
        self.restored = checkpoint.read(output, identity) if (output / "events.jsonl").exists() else None
        directory = Path(self.working.name)
        self.rdb = directory / "dump.rdb"
        if self.restored:
            # Never bootstrap from a mutable cache left behind by the process which crashed.
            atomic(self.rdb, checkpoint.retain_used(output, self.restored).read_bytes())
        try:
            self.process, port = redis_child.start(
                directory, ["--dbfilename", "dump.rdb", "--save", "", "--appendonly", "no"], sys.stderr)
        except FileNotFoundError:
            raise checkpoint.fail("the pinned runtime does not carry the native cache service") from None
        if not redis_child.ready(self.process, port):
            exited = self.process.poll() is not None
            self.close()
            raise checkpoint.fail("the native cache service failed to load; its log and originals are retained"
                                  if exited else "the native cache service did not become ready")
        self.port = port
        # (monotonic time of the first, count) of the PINGs unanswered in a row; None while the cache answers.
        self.unanswered: tuple[float, int] | None = None
        self.config = redis_child.config(port)
        # Nautilus' keys of this trader (JSON encoding, no instance ID: engine.paper.build_node's CacheConfig).
        self.prefix = f"trader-{trader_id}:"

    def health(self) -> None:
        """CacheUnavailable once the child exited, or once PING has gone unanswered within HEALTH_SECONDS for at least
        STALL_PINGS checks in a row spanning STALL_SECONDS; an answered PING clears the count. Nothing is written, so
        the checkpoint's RDB holds Nautilus' keys only. A write the adapter lost to an alive cache is the readback's
        to find (`_freeze`)."""
        if self.process is not None and self.process.poll() is not None:
            raise CacheUnavailable(f"OSError: the native cache process exited with {self.process.returncode}")
        try:
            if redis_child.command(self.port, "PING", timeout=HEALTH_SECONDS) != b"PONG":
                raise OSError("the native cache did not answer PING")
        except (OSError, ValueError) as exc:
            now = time.monotonic()
            since, count = self.unanswered or (now, 0)
            count += 1
            self.unanswered = (since, count)
            print(f"paper: native cache PING unanswered ({count} in a row): {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
            if count >= STALL_PINGS and now - since >= STALL_SECONDS:
                raise CacheUnavailable(f"{type(exc).__name__}: {exc} ({count} in a row over {now - since:.0f} s)") from None
            return
        self.unanswered = None

    def state(self) -> dict | None:
        if not self.restored:
            return None
        value = self._read("GET", f"general:{MARKER}")
        if not isinstance(value, bytes):
            raise checkpoint.fail("the native checkpoint has no unique runner/strategy state")
        try:
            return json.loads(value)["state"]
        except (ValueError, KeyError, TypeError) as exc:
            raise checkpoint.fail("the native checkpoint runner state is invalid") from exc

    def retain_attempt(self) -> None:
        """Preserve per-attempt originals before the conventional latest files are replaced."""
        for name in ("summary.json", "runtime_failures.jsonl"):
            path = self.output / name
            if path.is_file():
                data = path.read_bytes()
                target = self.root / "attempts" / f"{hashlib.sha256(data).hexdigest()}.{name}"
                if not target.exists():
                    atomic(target, data)

    def _read(self, *parts: str):
        """One read of Nautilus' own keys (`parts[1]` without the trader prefix); OSError fails the checkpoint."""
        try:
            return redis_child.command(self.port, parts[0], self.prefix + parts[1], *parts[2:], timeout=SECONDS,
                                       items=ITEMS)
        except OSError as exc:
            raise checkpoint.fail(f"the native cache read failed: {exc}") from exc

    def _events(self, key: str) -> list[dict]:
        """The events Nautilus keeps under `key` (an account's, order's or position's list), in their order."""
        found = []
        for payload in self._read("LRANGE", key, "0", "-1") or []:
            event = json.loads(payload)
            if "event_id" not in event and len(event) == 1:
                event = next(iter(event.values()))  # an order event is stored tagged with its kind
            found.append(event)
        return found

    def _members(self, key: str) -> set[str]:
        return {value.decode() for value in self._read("SMEMBERS", key) or []}

    def accounts(self) -> dict[str, dict]:
        """Each checkpoint account's last state (balances and margins), by account ID."""
        found = {}
        for key in self._keys("accounts"):
            events = self._events(f"accounts:{key}")
            if events:
                found[key] = events[-1]
        return found

    def open_contracts(self) -> set[str]:
        """The contracts of the checkpoint's unfinished orders, which a recovery checks (engine.paper_session.touched)."""
        unfinished = self._members("index:orders") - self._members("index:orders_closed")
        return {self._events(f"orders:{order}")[0]["instrument_id"] for order in unfinished}

    def _keys(self, collection: str) -> set[str]:
        """The IDs Nautilus keeps under `collection` (accounts, orders or positions)."""
        found: set[str] = set()
        cursor, pattern = "0", f"{self.prefix}{collection}:*"
        while True:
            try:
                reply = redis_child.command(self.port, "SCAN", cursor, "MATCH", pattern, "COUNT", "1000",
                                            timeout=SECONDS, items=ITEMS)
                if not isinstance(reply, list):
                    raise ValueError(f"SCAN answered {reply!r}")
                cursor, keys = reply[0].decode(), reply[1]
                found |= {key.decode()[len(pattern) - 1:] for key in keys}
            except (OSError, TypeError, ValueError, IndexError, AttributeError) as exc:
                raise checkpoint.fail(f"the native cache read failed: {exc}") from exc
            if cursor == "0":
                return found

    def snapshot(self, cache, state: dict) -> dict:
        """The owner must already be at a quiescent cut and keep callbacks stopped until this returns."""
        marker = json.dumps({"nonce": uuid.uuid4().hex, "state": state}, sort_keys=True).encode()
        if cache is None:
            # Before the node exists the native cache has no account or strategies to lose.
            # This writer's own FIFO is the only one, so an interrupted warm-up can continue.
            if self._read("SET", f"general:{MARKER}", marker.decode()) != b"OK":
                raise checkpoint.fail("the native cache did not take the checkpoint marker")
            expected: dict[str, dict[str, list[str]]] = {key: {} for key in ("accounts", "orders", "positions")}
        else:
            account = cache.account_for_venue(Venue(ACCOUNT_CONTRACT["venue"]))
            if account and account.to_dict().get("calculate_account_state") is not True:
                raise checkpoint.fail("the Sandbox account calculation mode is not initialized")
            expected = {"accounts": self._native([account] if account else [], "id"),
                        "orders": self._native(cache.orders(), "client_order_id"),
                        "positions": self._native(cache.positions(), "id")}
            cache.add(MARKER, marker)
        # Keep the owner blocked while a separate I/O thread waits for that same native FIFO and freezes the file.
        return self.io.submit(self._freeze, marker, expected).result()

    @staticmethod
    def _native(values, name: str) -> dict[str, list[str]]:
        """The owner's event IDs of each account, order or position, in their order."""
        found = {}
        for value in values:
            events = value.events() if callable(value.events) else value.events
            found[str(getattr(value, name))] = [str(event.event_id) for event in events]
        return found

    def _stored(self, collection: str) -> dict[str, list[str]]:
        """The event IDs Redis holds of each account, order or position, in their order."""
        return {key: [str(event["event_id"]) for event in self._events(f"{collection}:{key}")]
                for key in self._keys(collection)}

    def _freeze(self, marker: bytes, expected: dict) -> dict:
        deadline = time.monotonic() + SECONDS
        while self._read("GET", f"general:{MARKER}") != marker:
            if time.monotonic() >= deadline:
                raise checkpoint.fail("native cache writes did not reach their FIFO barrier")
            time.sleep(0.01)
        # The adapter logs some failed writes and keeps processing. A successful marker alone proves FIFO progress,
        # not that earlier economic writes succeeded: every account, order and position the owner holds must be
        # stored with the same events in the same order, and Redis must hold no other, before any cut is published.
        # Nautilus rebuilds each of them from exactly these events when a recovery loads the cache.
        if any(self._stored(key) != values for key, values in expected.items()):
            raise checkpoint.fail("native cache readback differs from the owner; the checkpoint stays dirty")
        try:
            saved = redis_child.command(self.port, "SAVE", timeout=SECONDS)
        except OSError as exc:
            raise checkpoint.fail(f"the native cache snapshot failed: {exc}") from exc
        if saved != b"OK":
            raise checkpoint.fail("the native cache snapshot failed")
        found = checkpoint.publish(self.output, self.identity, self.rdb)
        # Only current and actually-used originals are retained. Unused generations are working cache.
        for old in self.root.glob("*.rdb"):
            if old.name != f"{found['cache_sha256']}.rdb":
                old.unlink()
        return found

    def close(self) -> None:
        self.io.shutdown(wait=True)
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=SECONDS)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.working.cleanup()
