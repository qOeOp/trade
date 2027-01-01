"""Paper and Live: the rows a source follows that Binance gives only on its public REST, read there and handed over as a replay
streams them from its export, at the same stamps. A Kind is one sort of row: open interest and long/short ratios
(engine.metrics) and the closes of each engine.index_klines series (engine.index_read, which also lists a run's `kinds`).
Outside the replay image: a replay never imports it.

A row describes ts_event and reaches the strategy at ts_init, its rhythm's visible_ns later. It is read from published_ns after
ts_event, when REST gives its final values, and again every RETRY_NS for what is still missing, kept as read, and handed over on
the first tick at or after ts_init, never before. A row still incomplete then is not waited for, nor is a read still running: one
without its `needed` field is skipped, any other missing field is None.

A process reads each row once for all its sources (ROWS), every contract's row of a kind a first time before any of it a second,
within the budgets engine.rest_pace gives the kind's endpoint."""
from __future__ import annotations

from abc import ABC, abstractmethod
import time
from datetime import timedelta
from typing import Any

from nautilus_trader.model import CustomData
from nautilus_trader.trading import Strategy

from engine import boundary, history, strategy as strategy_runtime, warmup_venue
from engine.config import MINUTE_NS, MetricsRhythm

RETRY_NS = 30 * 1_000_000_000
STEP_NS = 5 * MINUTE_NS  # REST's rows
UNASKED_NS = 5 * 1_000_000_000  # a row no source asked for in this long is no longer waited for (its source stopped)
TICK = timedelta(seconds=1)
TIMER = "runner-feed"  # the Feed's own timer on the source's clock, not a source timer (engine.paper_session)


class Kind(ABC):
    """One sort of row, as a run reads it: `name` in the run's records, the custom data type a source subscribes to."""

    name: str
    type_name: str
    words: str
    fields: tuple[str, ...]
    needed: str  # the field without which a row is skipped
    published_ns: int  # how long after ts_event REST gives a row's final values
    past_start_ns = 0  # 1 for a row that ends at its ts_event: one that ends at an instance's start is not the instance's
    page: int  # the most rows a recovery's pre-read asks a contract's request for
    limit: str  # Binance's limit its reads keep to, in a skipped row's warning

    def __init__(self, rhythm: MetricsRhythm):
        self.rhythm = rhythm

    @abstractmethod
    def read(self, instrument_id: str, ts_event: int, wanted: list[str]) -> dict:
        """The fields of `wanted` REST holds for its row stamped ts_event; None for one it says has no value."""

    @abstractmethod
    def read_many(self, instrument_id: str, first: int, last: int) -> dict[int, dict]:
        """{ts_event: fields} of the rows stamped `first` to `last`, five minutes apart."""

    @abstractmethod
    def reserve(self, wanted, rows: int = 1, **waiting) -> bool:
        """Count the requests of `read` (or of `read_many`, `rows` long) for the fields `wanted` once they fit Binance's
        limit (engine.rest_pace.reserve)."""

    @abstractmethod
    def preread_ns(self, contracts: int) -> int:
        """About how long a pass of `preread` over so many contracts takes."""

    @abstractmethod
    def custom(self, instrument_id: str, ts_event: int, found: dict) -> CustomData | None:
        """The row as the replay streams it; None for one an export leaves out."""


# (kind, instrument ID, ts_event) -> what the process read of that row: the values found, the running or last read, when to read
# again, why the last read failed, and whether a pre-read already saw what REST will ever give.
ROWS: dict[tuple[str, str, int], dict] = {}
UNREAD: dict[str, dict[tuple[str, int], int]] = {}  # kind -> the rows due for a first read, not sent yet -> when a source last asked
history.CLEARS.extend((ROWS.clear, UNREAD.clear))


def row_of(kind: Kind, instrument_id: str, ts_event: int) -> dict:
    return ROWS.setdefault((kind.name, instrument_id, ts_event),
                           {"found": {}, "thread": None, "retry_ns": 0, "error": "", "final": False})


def next_row(at_ns: int, rhythm: MetricsRhythm) -> int:
    """The ts_event of the first row of `rhythm` stamped at or after `at_ns`."""
    return -(-(at_ns - rhythm.offset_ns) // rhythm.period_ns) * rhythm.period_ns + rhythm.offset_ns


def due_after(kind: Kind, after_ns: int) -> int:
    """The ts_event of the first row of `kind` due after `after_ns`."""
    return next_row(after_ns - kind.rhythm.visible_ns + 1, kind.rhythm)


def preread(kind: Kind, contracts, after_ns: int, *, passes: int = 1, stopped=lambda: False, clock=time.time_ns) -> int:
    """Read into ROWS what a Paper recovery owes: of each of `contracts` every row of `kind` due after `after_ns` that REST
    has published, in one read_many (up to `page` rows of five minutes), on POOL within the limit; the contracts asked for. A
    pool's takes minutes: a second pass takes the row published meanwhile, of the contracts read before it. Once `stopped`
    it waits for the limit no longer. A read that fails or a stop leaves its rows to the back-fill (engine.paper_session)."""
    first, period = due_after(kind, after_ns), kind.rhythm.period_ns
    through, sent = dict.fromkeys(contracts, 0), 0

    def newest() -> int:  # the last row REST has published by now, of those a request reaches
        return min(next_row(clock() - kind.published_ns + 1, kind.rhythm) - period, first + (kind.page - 1) * STEP_NS)

    def work(contract: str, last: int, now: int) -> None:
        found = kind.read_many(contract, first, last)
        for ts_event in range(first, last + 1, period):
            row = row_of(kind, contract, ts_event)
            row["found"].update(found.get(ts_event, {}))
            # An hour on, REST has all it will give; before, a row without what it needs may still come.
            row["final"] = kind.needed in row["found"] or now - ts_event > 60 * MINUTE_NS
    for _ in range(passes):
        reads = []
        for contract in contracts:
            if newest() < max(first, through[contract] + 1):
                continue
            if not kind.reserve(kind.fields, (newest() - first) // STEP_NS + 1, wait=True, stopped=stopped):
                return sent
            through[contract], sent = newest(), sent + 1
            reads.append(warmup_venue.POOL.submit(work, contract, through[contract], clock()))
        for read_ in reads:
            read_.exception()
    return sent


class Feed:
    """Paper and Live: a source's subscriptions to the rows of `kinds` (engine.strategy.Subscriptions) served from REST on the
    runner's clock, each row handed to the source's on_data as the replay hands it. `_runner_feed(kinds)` comes first."""

    on_data: Any  # the strategy's
    log: Any

    def _runner_feed(self, kinds: dict[str, Kind]) -> None:
        self._runner_kinds = kinds  # by the custom data type
        self._runner_followed: dict[tuple[str, str], dict] = {}  # (the kind's name, the contract) -> its next row
        self._runner_sorted = True

    def _runner_clock(self):
        """The runner's, not the source's."""
        return boundary.RunnerClock(Strategy.clock.__get__(self, type(self)), self)

    def _runner_follow(self, kind: Kind, instrument_id: str, after_ns: int | None = None) -> None:
        """From the first row the replay would still deliver: one the instance's input start does not lie past
        (engine.strategy.guard_callback) and due after now, or after `after_ns` (a Paper recovery's checkpoint cut:
        the rows due since then are back-filled, engine.paper_session)."""
        if (kind.name, instrument_id) in self._runner_followed:
            return
        clock = self._runner_clock()
        after = clock.timestamp_ns() if after_ns is None else after_ns
        first = next_row(getattr(self, "_replay_input_start_ns", 0) + kind.past_start_ns, kind.rhythm)
        self._runner_followed[kind.name, instrument_id] = {"kind": kind, "instrument_id": instrument_id,
                                                           "ts_event": max(first, due_after(kind, after))}
        self._runner_sorted = False
        if TIMER not in clock.timer_names():
            clock.set_timer(TIMER, TICK, callback=self._runner_tick)

    def _runner_unfollow(self, kind: Kind, instrument_id: str) -> None:
        self._runner_followed.pop((kind.name, instrument_id), None)
        if not self._runner_followed and TIMER in self._runner_clock().timer_names():
            self._runner_clock().cancel_timer(TIMER)

    def _runner_owed(self, now: int) -> list[dict]:
        """The followed rows' states whose next row is due by `now` and not yet handed over."""
        return [state for state in self._runner_followed.values()
                if state["ts_event"] + state["kind"].rhythm.visible_ns <= now]

    def _runner_tick(self, _event=None) -> None:
        """Each followed contract's due rows, in the order a replay streams rows due at once (engine.run.market_events: by
        contract, then kind); none once the source unfollowed it, even from a row's own on_data."""
        now = self._runner_clock().timestamp_ns()
        if not self._runner_sorted:
            rank = {iid: index for index, iid in enumerate(strategy_runtime.STRATEGIES)}
            kinds = {kind.name: index for index, kind in enumerate(self._runner_kinds.values())}
            self._runner_followed = dict(sorted(self._runner_followed.items(), key=lambda item: (
                rank.get(item[0][1], len(rank)), kinds[item[0][0]])))
            self._runner_sorted = True
        for key, state in list(self._runner_followed.items()):
            while self._runner_followed.get(key) is state and self._runner_step(state, now):
                pass

    def _runner_step(self, state: dict, now: int) -> bool:
        """Advance one followed contract; True when it moved on to its next row. A row is read from published_ns after its
        timestamp and handed over on the first tick at or after due, as read by then: a read still running is not waited for."""
        kind, instrument_id, ts_event = state["kind"], state["instrument_id"], state["ts_event"]
        if now < ts_event + kind.published_ns:
            return False
        due, row = ts_event + kind.rhythm.visible_ns, row_of(kind, instrument_id, ts_event)
        thread = row["thread"]
        if thread is not None and not thread.done() and now < due:
            return False
        complete = len(row["found"]) == len(kind.fields)
        if now >= due and (complete or thread is not None or row["error"]):
            self._runner_hand(state)
            return True
        if not complete and now >= row["retry_ns"]:
            unread = UNREAD.setdefault(kind.name, {})
            if thread is None:
                unread[instrument_id, ts_event] = now
            elif any(now - asked < UNASKED_NS for asked in unread.values()):
                return False  # every row a first time before any a second
            wanted = [name for name in kind.fields if name not in row["found"]]
            if not kind.reserve(wanted):  # a later tick reads it, or the row is skipped
                row["error"] = f" (past {kind.limit})"
                return False
            unread.pop((instrument_id, ts_event), None)
            row["error"] = ""

            def work():
                try:
                    row["found"].update(kind.read(instrument_id, ts_event, wanted))
                except Exception as exc:  # the network or an answer REST changed: try again until the deadline
                    row["error"] = f" ({type(exc).__name__}: {exc})"
            row["retry_ns"] = now + RETRY_NS
            row["thread"] = warmup_venue.POOL.submit(work)  # a few threads for every contract (engine.warmup_venue.POOL)
        return False

    def _runner_hand(self, state: dict) -> None:
        """Hand the state's row over as read (one without its needed field is skipped) and move on to the next row."""
        kind, instrument_id, ts_event = state["kind"], state["instrument_id"], state["ts_event"]
        read_, state["ts_event"] = row_of(kind, instrument_id, ts_event), ts_event + kind.rhythm.period_ns
        UNREAD.get(kind.name, {}).pop((instrument_id, ts_event), None)
        if read_["thread"] is not None:
            read_["thread"].cancel()  # one still queued would hold back the reads of the next rows
        ROWS.pop((kind.name, instrument_id, ts_event - kind.rhythm.period_ns), None)  # every source of the contract has had that one
        if kind.needed not in read_["found"]:
            self.log.warning(f"{kind.words} of {instrument_id} at {ts_event} not read in time{read_['error']}; skipped")
        elif (data := kind.custom(instrument_id, ts_event, read_["found"])) is not None:
            self.on_data(data)
