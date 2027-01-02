"""The native Paper cache's local Redis process and durable FIFO barrier.

Redis contains Nautilus' own serialized state, not an alternative account or matching engine.
It listens only on loopback inside the runner. No credential is accepted or supplied.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from nautilus_trader.core import UUID4
# Published rc7 exports this class but omits it from infrastructure.pyi.
from nautilus_trader.infrastructure import RedisCacheDatabase  # type: ignore[attr-defined]
from nautilus_trader.model import TraderId, Venue

from engine import paper_checkpoint as checkpoint, redis_child
from engine.config import ACCOUNT_CONTRACT, atomic


MARKER = "paper-recovery"
SECONDS = 10.0
HEALTH_SECONDS = 2.0
# How long PING may go unanswered by a cache whose process is alive before the run ends. A host that stalls (the
# release host's VM did for seconds at a time on 2026-11-20, steal time to 9.8%) misses PINGs it answers again a moment
# later; both checks must hold, so one late check after a long stall is not enough on its own.
STALL_SECONDS = 30.0
STALL_PINGS = 5
TRIM_READ = 32  # the account states a trim reads at a time (redis_child reads at most 32 values a reply)


class CacheUnavailable(Exception):
    """The native cache process exited or does not answer: the run cannot keep the cache its checkpoint needs."""


def _compact(events, form) -> list[str] | None:
    """The digest of each event's `form`, an event repeated in a row once; None when one event ID has two."""
    seen: dict[str, str] = {}
    compact: list[str] = []
    for event in events:
        digest = hashlib.sha256(form(event).encode()).hexdigest()
        if seen.setdefault(str(event.event_id), digest) != digest:
            return None
        if not compact or compact[-1] != digest:
            compact.append(digest)
    return compact


class NativeCache:
    def __init__(self, output: Path, identity: str, trader_id: str):
        self.output, self.identity = output, identity
        self.root = output / "recovery"
        self.root.mkdir(parents=True, exist_ok=True)
        self.process: subprocess.Popen | None = None
        self.io = ThreadPoolExecutor(max_workers=1, thread_name_prefix="paper-native-cache")
        self.working = tempfile.TemporaryDirectory(prefix="paper-native-cache-")
        self.restored = checkpoint.read(output, identity) if (output / "events.jsonl").exists() else None
        self.journal = checkpoint.Prefix(output / "events.jsonl")
        spool = output / checkpoint.ACCOUNT_SPOOL
        if self.restored:
            with spool.open("r+b") as stream:  # read checked its bytes up to the cut: what follows is not in it
                stream.truncate(self.restored["account_bytes"])
        else:
            spool.write_bytes(b"")
        self.account = checkpoint.Prefix(spool)
        self.trader_id = trader_id
        self.trimming: tuple[str, str] | None = None  # (account, first event kept) the Redis list is still to start at
        directory = Path(self.working.name)
        self.rdb = directory / "dump.rdb"
        if self.restored:
            # Never bootstrap from a mutable cache left behind by the process which crashed.
            atomic(self.rdb, checkpoint.retain_used(output, self.restored).read_bytes())
        try:
            self.process, port = redis_child.start(
                # A cut SAVEs every second; at the notice level each would add a line to the runner log (#4191).
                directory, ["--dbfilename", "dump.rdb", "--save", "", "--appendonly", "no", "--loglevel", "warning"],
                sys.stderr)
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
        try:
            self.reader = RedisCacheDatabase(
                TraderId(trader_id), UUID4(), json.dumps({"encoding": "json", "use_instance_id": False}).encode(),
                json.dumps(redis_child.connection(port)).encode(),
            )
        except BaseException:
            self.close()
            raise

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
        values = self.reader.read(f"general:{MARKER}")
        if len(values) != 1:
            raise checkpoint.fail("the native checkpoint has no unique runner/strategy state")
        try:
            return json.loads(values[0])["state"]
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

    def accounts(self) -> dict:
        return self.reader.load_all()["accounts"]

    def trim(self, account: str | None = None, first: str | None = None) -> bool:
        """Start the native cache's list of the account's states at `first`, the oldest event the owner kept after a
        purge (engine.paper_account): Nautilus purges only the cache in memory, and Redis appends every state, so the
        checkpoint's readback would differ and Redis would grow with the run (#5271). Whether no trim is left to do;
        `first` may not have reached Redis yet, and a cut finishes the trim after its FIFO barrier (`_freeze`)."""
        if account is not None and first is not None:
            self.trimming = (account, first)
        if self.trimming is None:
            return True
        key = f"trader-{self.trader_id}:accounts:{self.trimming[0]}"
        needle = f'"event_id":"{self.trimming[1]}"'.encode()
        start = 0
        while True:
            found = redis_child.command(self.port, "LRANGE", key, str(start), str(start + TRIM_READ - 1),
                                        timeout=SECONDS, largest=1 << 24)
            assert isinstance(found, list)
            if not found:
                return False
            index = next((start + offset for offset, value in enumerate(found) if needle in value), None)
            if index is not None:
                if index and redis_child.command(self.port, "LTRIM", key, str(index), "-1", timeout=SECONDS) != b"OK":
                    raise checkpoint.fail("the native cache refused to trim the account's states")
                self.trimming = None
                return True
            start += TRIM_READ

    def open_contracts(self) -> set[str]:
        """The contracts of the checkpoint's unfinished orders, which a recovery checks (engine.paper_session.touched)."""
        return {str(order.instrument_id) for order in self.reader.load_all()["orders"].values() if not order.is_closed}

    def snapshot(self, cache, state: dict) -> dict:
        """The owner must already be at a quiescent cut and keep callbacks stopped until this returns."""
        marker = json.dumps({"nonce": uuid.uuid4().hex, "state": state}, sort_keys=True).encode()
        if cache is None:
            # Before the node exists the native cache has no account or strategies to lose.
            # This writer's own FIFO is the only one, so an interrupted warm-up can continue.
            self.reader.insert(f"general:{MARKER}", [marker])
            accounts: list = []
            expected: dict[str, list[str]] = {"orders": [], "positions": []}
        else:
            account = cache.account_for_venue(Venue(ACCOUNT_CONTRACT["venue"]))
            if account and account.calculate_account_state is not True:
                raise checkpoint.fail("the Sandbox account calculation mode is not initialized")
            accounts = [account] if account else []
            expected = {"orders": self._native(cache.orders()), "positions": self._native(cache.positions())}
            cache.add(MARKER, marker)
        # RedisCacheDatabase.read drives its own Tokio runtime. Running it on a LiveNode
        # callback's Tokio thread aborts the process (published rc7). Keep the owner blocked
        # while a separate I/O thread drains that same native FIFO and freezes the file.
        return self.io.submit(self._freeze, marker, accounts, expected).result()

    def _accounts_differ(self, owned: list, loaded: list) -> bool:
        """Whether the accounts' events differ, or one event ID holds two payloads. Every event is compared at every cut, by
        its native text first: that holds every field to_dict does (tests.engine.test_paper_redis) and takes a fifth of
        its time, of a whole day's states on the node's thread (#6917). Only to_dict finds a difference. rc7's own
        `==` of two events looks at no balance, margin or time."""
        texts = [[_compact(account.events, repr) for account in accounts] for accounts in (owned, loaded)]
        if None not in texts[0] and texts[0] == texts[1]:
            return False
        return self._native(owned) != self._native(loaded)

    @staticmethod
    def _native(values) -> list[str]:
        found = []
        for value in values:
            if hasattr(value, "calculate_account_state"):
                # rc7's native account loader constructs a non-calculating account, then Sandbox/portfolio owns its
                # runtime calculation mode, which is not compared. Native Redis also appends repeated historical
                # AccountState entries with the same UUID.
                # The account is compared as Redis keeps it: its events, the last of which carries the balances and
                # margins. rc7's Portfolio.initialize_positions sets the maintenance margin of every open position in
                # memory and drops the AccountState it generates, so after a resume the owner's margins and locked
                # balance have no event behind them and Redis never gets them. Compared, they refused every cut until
                # the positions carried across the resume closed, and a kill then lost the run (finding 20261115-03).
                # A restore recomputes them from the positions the readback does compare.
                # One event at a time, kept as its digest: a day of them, each with a margin for every contract held,
                # took a run past its memory limit as one dict (#6713). rc7's to_dict of an account holds no more.
                compact = _compact(value.events, lambda event: json.dumps(event.to_dict(), sort_keys=True, default=str))
                if compact is None:
                    raise checkpoint.fail("a native account event UUID has conflicting payloads")
                found.append(json.dumps(compact))
                continue
            data = value.to_dict()
            if "liquidity_side" in data and Decimal(str(data.get("filled_qty") or 0)) == 0:
                # Without a fill an order has no liquidity side. rc7's Sandbox sets MAKER on a resting limit order
                # without an event, and the order Redis rebuilds from its events has NO_LIQUIDITY_SIDE, so an unfilled
                # limit order that expired or was canceled would keep every later checkpoint dirty.
                data.pop("liquidity_side")
            # A position's price decimals are its contract's when it was built, in no event of it: after a resume on a finer tick of
            # more decimals the owner's has the old ones and the one Redis rebuilds the new (#6933).
            data.pop("price_precision", None)
            found.append(json.dumps(data, sort_keys=True, default=str))
        return sorted(found)

    def _freeze(self, marker: bytes, accounts: list, expected: dict) -> dict:
        deadline = time.monotonic() + SECONDS
        while self.reader.read(f"general:{MARKER}") != [marker]:
            if time.monotonic() >= deadline:
                raise checkpoint.fail("native cache writes did not reach their FIFO barrier")
            time.sleep(0.01)
        # The adapter logs some failed writes and keeps processing. A successful marker alone
        # proves FIFO progress, not that earlier economic writes succeeded. Verify native
        # deserialization against the owner's frozen native objects before publishing any cut.
        if not self.trim():  # every write has reached Redis: the first event the purge kept is there
            raise checkpoint.fail("the native cache does not hold the account's first event the purge kept")
        loaded = self.reader.load_all()
        if (self._accounts_differ(accounts, list(loaded["accounts"].values()))
                or any(self._native(loaded[key].values()) != values for key, values in expected.items())):
            raise checkpoint.fail("native cache readback differs from the owner; the checkpoint stays dirty")
        try:
            saved = redis_child.command(self.port, "SAVE", timeout=SECONDS)
        except OSError as exc:
            raise checkpoint.fail(f"the native cache snapshot failed: {exc}") from exc
        if saved != b"OK":
            raise checkpoint.fail("the native cache snapshot failed")
        found = checkpoint.publish(self.output, self.identity, self.rdb, self.journal, self.account)
        # Only current and actually-used originals are retained. Unused generations are working cache.
        for old in self.root.glob("*.rdb"):
            if old.name != f"{found['cache_sha256']}.rdb":
                old.unlink()
        return found

    def close(self) -> None:
        self.io.shutdown(wait=True)
        reader = getattr(self, "reader", None)
        if reader is not None:
            reader.close()
            self.reader = None
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=SECONDS)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.working.cleanup()
