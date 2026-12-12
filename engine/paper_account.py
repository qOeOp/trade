"""Paper's account report, written while the run goes, and the purge of its account's older states (#5271).

Each AccountState carries a margin for every contract holding one, and the node kept every state of the run, in its
cache and in the native Redis, so a run's memory grew with contracts times positions times days. As Live's node and the
replay do, the cache keeps the last ACCOUNT_LOOKBACK_MINUTES of them; the native Redis list is trimmed with it, so a
checkpoint's readback still compares the whole account (engine.paper_redis); and the report is written to the run's
account spool (engine.report.AccountSpool) before a state may leave, which every cut binds (engine.paper_checkpoint).
"""

from __future__ import annotations

import json
from pathlib import Path
import time

from nautilus_trader.model import Venue

from engine.config import ACCOUNT_LOOKBACK_MINUTES, ACCOUNT_PURGE_MINUTES
from engine.paper_checkpoint import ACCOUNT_SPOOL
from engine.report import AccountSpool

VENUE = "BINANCE"


class PaperAccount:
    """The run's account report (`spool`), the last state written to it, and when the account was last purged."""

    def __init__(self, output: Path, backend):
        self.output, self.backend = output, backend
        self.spool = AccountSpool(output / ACCOUNT_SPOOL, resume=True)  # the native cache made or cut it back
        restored = backend.accounts() if backend.restored else {}
        # A recovery's spool holds the checkpoint's states, up to the restored account's last one.
        self.last: str | None = str(next(iter(restored.values())).events[-1].event_id) if restored else None
        self.resumed: list[int] | None = None  # read at the first write, after the run journalled its `resumed`
        self.purged = time.monotonic()
        self.failed: str | None = None

    def write(self, cache) -> None:
        """Write the account's states since the last one written, as an uninterrupted run has them (account_states)."""
        if self.failed:
            raise RuntimeError(self.failed)
        account = cache.account_for_venue(Venue(VENUE))
        if account is None:
            return
        events = account.events
        if self.resumed is None:
            self.resumed = resumed_at(self.output)
        index = 0
        if self.last is not None:
            index = next((index for index in range(len(events) - 1, -1, -1)
                          if str(events[index].event_id) == self.last), -1)
            if index < 0:
                self.failed = "the account's last written state left the cache: the report would repeat or miss states"
                raise RuntimeError(self.failed)
            if index == len(events) - 1:
                return
        states = account_states(events[index:], self.resumed)
        try:
            self.spool.write(states[1:] if self.last is not None else states)
        except RuntimeError as exc:
            self.failed = str(exc)
            raise
        if events:
            self.last = str(events[-1].event_id)

    def tick(self, cache) -> None:
        """On the recorder's tick: write the new states, and every ACCOUNT_PURGE_MINUTES purge those older than the
        lookback, as Live's node does, and trim the native cache's list with them. A failed write stops the report and
        is printed; the report and the cuts then refuse with it. A failed purge or trim is printed and left pending:
        the native cache may stall a while (NativeCache.health), and the next purge or cut (`_freeze`) does it."""
        if self.failed:
            return
        try:
            self.write(cache)
        except Exception as exc:  # out of the timer callback it would stop rc7's dispatch for good
            self.failed = self.failed or f"{type(exc).__name__}: {exc}"
            print(f"paper: the account report failed: {self.failed}", flush=True)
            return
        if time.monotonic() - self.purged < ACCOUNT_PURGE_MINUTES * 60:
            return
        self.purged = time.monotonic()
        try:
            account = cache.account_for_venue(Venue(VENUE))
            if account is None or not account.events:
                return
            cache.purge_account_events(time.time_ns(), ACCOUNT_LOOKBACK_MINUTES * 60)
            account = cache.account_for_venue(Venue(VENUE))  # rc7 hands out a copy: this one is the purged
            self.backend.trim(str(account.id), str(account.events[0].event_id))
        except Exception as exc:
            print(f"paper: the account purge failed and is retried: {type(exc).__name__}: {exc}", flush=True)


def resumed_at(output: Path) -> list[int]:
    """The wall times of the run's `resumed` lines in its journal."""
    found = []
    with (output / "events.jsonl").open("rb") as stream:
        for raw in filter(lambda raw: b'"resumed"' in raw, stream):  # read before the pause's final cut
            try:
                line = json.loads(raw)
            except ValueError:  # an interrupted line
                continue
            if line.get("kind") == "resumed" and isinstance(line.get("wall_ns"), int):
                found.append(line["wall_ns"])
    return found


def account_states(events: list, resumed: list[int]) -> list:
    """The account's states as an uninterrupted run has them, for its report. rc7 adds two kinds to a resumed run's
    account that no trading made: its Redis cache appends the account's last state on every cache update
    (crates/infrastructure/src/redis/cache.rs, update_account), so the restored account repeats states under one event
    ID, kept here once; and the Sandbox, connecting again, restates the balance it was started with (the checkpoint's
    total, build_node) with nothing locked and no margins (crates/adapters/sandbox/src/execution.rs, connect) while
    the restored positions still hold theirs. That restatement is the first state after a `resumed`; it is left out
    only when it restates the state before it so, and any other state stays."""
    seen: set[str] = set()
    states = []
    for event in events:
        if str(event.event_id) not in seen:
            seen.add(str(event.event_id))
            states.append(event)
    restated = set()
    for at in resumed:
        index = next((index for index, state in enumerate(states) if state.ts_event >= at), None)
        if index and restates(states[index - 1], states[index]):
            restated.add(index)
    return [state for index, state in enumerate(states) if index not in restated]


def restates(before, state) -> bool:
    """Whether `state` holds `before`'s totals with nothing locked and no margins."""
    return (not state.margins and all(balance.locked.as_decimal() == 0 for balance in state.balances)
            and {str(balance.currency): balance.total for balance in state.balances}
            == {str(balance.currency): balance.total for balance in before.balances})
