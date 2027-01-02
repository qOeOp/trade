"""Run-local lifecycle state and evidence; orders and positions stay in native cache."""
from __future__ import annotations
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from contextlib import suppress
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any
from collections.abc import Callable
from nautilus_trader.model import OrderSide, OrderStatus, PositionSide
from nautilus_trader.trading import Strategy
from engine import protection, strategy as strategy_runtime
from engine.faults import LIVE_STOPS
from engine.live_errors import LiveRefusal as Refusal
from engine.live_brake import Brake
from engine import live_absent, live_connection, live_refused
from engine.live_absent import Absent
from engine.live_connection import Connection
from engine.live_stop import ENDED_EVENTS
from engine.live_evidence import Evidence
from engine.live_settlement import Settlement
from engine.live_observation import AccountObservation
from engine.config import symbol_of
from engine.live_refetch import Refetch
from engine.live_records import owned, pending_orders, strategy_ids
from engine.order_rules import native_cache

@dataclass
class PendingEntry:
    order: Any
    submit: Callable
    client_id: Any
    bar: Any = None  # the bar the source was handling when it decided, if any
    equity: Decimal | None = None  # the native portfolio's in USDT at its submit (engine.live_commands.outgrown)
    open_result: Decimal | None = None  # the open positions' in that
    # What its last account read and the native cache disagreed on, and how many reads disagreed (dispatch_entry).
    differed: dict = field(default_factory=dict)
    disagreed: int = 0
    queued: float = 0.0  # monotonic: the start of its wait for an account read
    held: bool = False  # it waited at a closed gate (engine.live_connection.hold)
    deadline_ns: int | None = None  # the latest send time of one held for more than a late answer of the native cache

    def held_ns(self) -> int | None:
        """How long a held entry has waited since its decision; None for one never held."""
        return time.time_ns() - self.order.ts_init if self.held else None


STOP_GRACE_SECONDS = 30  # from the stop, then from the read before its first close, then from each position's first close
CANCEL_RETRY_SECONDS = 5
# How long a stop's read and closes wait for the working entries' ends and for a close already in flight; then they go
# without them (#6707): an entry whose submission Binance never answered may have no end to hear of.
STOP_SETTLE_SECONDS = 5
# engine.protection's allowance plus its Live detection lag. A false alarm flattens a healthy trade.
PROTECTION_NS = protection.ALLOWANCE_NS + protection.LIVE_DETECTION_NS
# An order Binance's answer to its submission did not settle stays SUBMITTED (engine.live_node retains it: rc7
# SubmissionRecoveryPolicy.RETAIN_UNRESOLVED, which stops the native per-order queries once its in-flight check of about
# 30 s is spent). From SUBMISSION_QUERY_SECONDS on the run asks the venue for it natively (Strategy.query_order) every
# SUBMISSION_QUERY_SECONDS, which settles an order Binance holds or filled, and entries close until it is settled and
# the venue agrees (engine.live_connection, "unverified"); one still SUBMITTED after
# SUBMISSION_UNRESOLVED_SECONDS takes the STOP path, failed, but for an entry proven absent by then (engine.live_absent).
SUBMISSION_QUERY_SECONDS = 10
SUBMISSION_UNRESOLVED_SECONDS = 120
MARK_SECONDS = 60  # With a position open and no mark for this long, the run stops (design §3.2.4).


@dataclass
class Session:
    manifest: dict
    output: Path
    mode: str
    # SIGTERM or SIGINT (Docker stop, a host shutdown): entries are withdrawn, positions and their exchange stops stay,
    # and the same run resumes when its runner starts again (design §3.4).
    interrupt_requested: threading.Event = field(default_factory=threading.Event)
    interrupting: bool = False
    # An interruption whose node is not stopped: it waits for its entries' cancels (engine.live_lifecycle.Observer), and a
    # stop that ends the run may still take the STOP path instead (observe_stop_intent, #4100).
    awaiting_cancels: bool = False
    held_flat: bool = False  # a held resume saw the venue flat: the next start trades again
    # Binance held nothing while the native cache still held a position: the run ended there, nothing sent
    # (engine.live_connection.venue_flat_exit).
    venue_flat: bool = False
    # The STOP path's closes and cancels are done and the native cache holds only what Binance no longer held at the
    # stop's read (engine.live_lifecycle.Observer.observe): engine.live.start ends the run venue_flat on a final read.
    stop_venue_flat: bool = False
    rewarming: bool = False  # a missing bar while flat: the next start warms the source up again
    # This start follows one that ended to warm up again (engine.live warmup_retry): if its warm-up fails, the run
    # starts once more instead of ending (the user, 2026-11-13); warmup_retried says this start does so.
    warmup_retry: bool = False
    warmup_retried: bool = False
    begun_stop: str | None = None  # the terminal stop an earlier start began and this start finishes (mode "finish")
    armed_ns: int | None = None  # a resumed run's first arming: its duration counts from there, across starts
    node: Any = None
    sources: dict[str, Any] = field(default_factory=dict)  # the run's instances: contract -> instance (engine.live_source)
    # A start without sources (held, reconcile) registers each instance's identity as an inert native Strategy
    # (engine.live_node), and a trading one that of each contract delisted for good; a held start cancels the entries
    # it inherited through them (engine.live_connection), and a start that finishes a stop closes its positions through
    # them too (engine.live_lifecycle).
    keepers: dict[str, Any] = field(default_factory=dict)
    entry_gate: Any = None  # the native ExecutionAlgorithm that denies entries, or ends cancelled unsent ones (engine.unsent)
    denied: set[str] = field(default_factory=set)  # client order IDs of the entries it denied in this start
    # What each instance added to its own findings while it handled one of those denials (engine.live_source):
    # strategy ID -> finding -> count. The gate's denial is the product's doing, so these do not fail the start.
    gate_findings: dict[str, Counter] = field(default_factory=dict)
    # Client order ID -> a close of the source's refused for having nothing to close, until its position is found flat
    # or the run fails for it (engine.live_refused).
    refused_closes: dict[str, live_refused.RefusedClose] = field(default_factory=dict)
    denying: bool = False  # inside a denial's native callbacks
    started: float | None = None
    stopping: bool = False
    stop_at: float | None = None  # what STOP_GRACE_SECONDS counts from
    native_flat: bool = False
    ended: bool = False  # this start journalled an event that ends the run (ENDED_EVENTS)
    failed: bool = False
    native_order_failure: bool = False
    persistence_failed: bool = False
    persistence_late: bool = False  # the native cache has not answered yet whether it keeps a write (check_storage)
    journal_failed: bool = False
    account_reader: Any = None
    account_observation: AccountObservation | None = None
    group: list = field(default_factory=list)  # the client order IDs of the entries sent that may hold the next back (engine.live_observation.may_leave)
    group_room: int = 1  # how many more that read may release
    pending_entries: list[PendingEntry] = field(default_factory=list)  # entries not yet sent, in order
    # Entries their source cancelled while they waited, to be ended natively (engine.live_commands.end_canceled).
    source_canceled: list[PendingEntry] = field(default_factory=list)
    deciding: Any = None  # the bar the source is handling (engine.live_source)
    account_verified: bool = False
    connection_failed: bool = False  # the connected start could not be verified; a later disconnect only closes entries
    connection: Connection = field(default_factory=Connection)  # the entry gate (engine.live_connection)
    brake: Brake = field(default_factory=Brake)  # the drawdown brake and cash floor (engine.live_brake)
    settlement: Settlement = field(default_factory=Settlement)  # delisted contracts (engine.live_settlement)
    cache_guard: Any = None
    canceled: dict[str, float] = field(default_factory=dict)
    # Position ID -> how much had been entered when the STOP path's latest close of it was sent, which that close covers.
    exits: dict[str, Decimal] = field(default_factory=dict)
    closed: set[str] = field(default_factory=set)  # positions whose first close was sent (STOP_GRACE_SECONDS)
    stop_waited: bool = False  # the STOP path's wait for entries and closes in flight is over (STOP_SETTLE_SECONDS)
    # The STOP path's read of Binance before its first close (engine.live_lifecycle.venue_held): what had been entered of
    # each position when it was asked, the snapshot ({} when it failed), how much of each position Binance held then,
    # and the native quantity of each that it did not hold.
    stop_asked: dict[str, Decimal] = field(default_factory=dict)
    stop_read: dict | None = None
    stop_held: dict = field(default_factory=dict)
    phantoms: dict[str, Decimal] = field(default_factory=dict)
    priced: dict[str, float] = field(default_factory=dict)  # contract -> when a finishing start last asked for its bars
    early_cancels: set[Any] = field(default_factory=set)  # stops whose cancel waits for Binance's answer to them (live_stops.early_cancel)
    resent: Counter = field(default_factory=Counter)  # position ID -> closes sent again after a rejection or an expiry
    gaps: protection.Gaps = field(default_factory=lambda: protection.Gaps(PROTECTION_NS))  # position ID -> gap start
    excess: protection.Gaps = field(default_factory=lambda: protection.Gaps(PROTECTION_NS))  # as gaps (check_excess)
    # The order IDs Binance's matching engine listed as open at the last comparison (engine.protection.native).
    matching: frozenset[str] = frozenset()
    # Contract -> its working orders that the last two comparisons did not list, and the positions such an order was to
    # protect that Binance no longer holds (engine.live_connection.missing_orders).
    missing: dict[str, set[str]] = field(default_factory=dict)
    closed_at_venue: set[str] = field(default_factory=set)
    unplaced: set[str] = field(default_factory=set)  # the SUBMITTED stops Binance does not hold (engine.live_refused.unlisted_stops)
    unsettled: list[str] = field(default_factory=list)  # the entries still without an end when the stop's time ran out
    # Order Binance has not answered -> [since, last query]; None before this start first looks (follow_submissions).
    submitted: dict[str, list[float]] | None = None
    absent: Absent = field(default_factory=Absent)  # the unanswered orders proven not to be at Binance (engine.live_absent)
    begun: tuple[int, int] | None = None  # T, and when the latest source started after its warm-up (live_bars.first_data)
    marks: dict[str, tuple[float, Any]] = field(default_factory=dict)  # contract -> when its latest mark arrived, its value
    exposed_since: dict[str, float] = field(default_factory=dict)  # contract -> since when the run holds a position on it
    warmup_catalog: Path | None = None  # the run's temporary Catalog of warm-up bars (engine.history)
    refetch: Refetch = field(default_factory=Refetch)  # a run's reads of klines Binance did not push
    delisting: Any = None  # a run's read of the contracts Binance schedules for delisting (engine.delisting.Poll)
    kline_events: Any = None  # a run's closed-kline event times (engine.kline_events.KlineEvents)
    evidence: Evidence = field(init=False)

    def __post_init__(self):
        self.evidence = Evidence(self.output, lambda part, failure: self.event(
            "evidence_unavailable", strict=False, part=part, failure_type=failure))

    def record_kline_events(self) -> None:
        """The side connection's state changes and the closed klines' event times read since the last call, into
        the evidence pack."""
        if self.kline_events is not None:
            self.evidence.market("kline_events", self.kline_events)

    def catalog(self) -> Path:
        """The run's temporary Catalog of warm-up bars (engine.history), made once."""
        if self.warmup_catalog is None:
            self.warmup_catalog = Path(tempfile.mkdtemp(prefix="live-warmup-"))
        return self.warmup_catalog

    def event(self, event: str, *, strict: bool = True, **fields) -> bool:
        # venue_flat is not guarded: its evidence is Binance's whole account, not this process's native state.
        if event in {"clean_stop", "reconciled_flat"} and (
                self.persistence_failed or self.journal_failed or self.connection_failed):
            raise Refusal("LIVE_JOURNAL_UNAVAILABLE", "failed persistence cannot publish a clean terminal event")
        self.evidence.flush()
        try:
            row = {"event": event, "run_id": self.manifest["run_id"], "observed_ns": time.time_ns(), **fields}
            with (self.output / "events.jsonl").open("ab+") as stream:
                # A failed write may have left a line cut short. Nothing is written behind it: the host reads a cut
                # final line as a run to reconcile, and a damaged line elsewhere not at all (live.state.journal).
                if stream.seek(0, os.SEEK_END) and (stream.seek(-1, os.SEEK_END), stream.read(1))[1] != b"\n":
                    raise OSError("the journal ends in a cut line")
                stream.write((json.dumps(row, sort_keys=True, default=str) + "\n").encode())
                stream.flush()
                os.fsync(stream.fileno())
            self.ended = self.ended or event in ENDED_EVENTS
            return True
        except (OSError, ValueError, TypeError):
            self.failed, self.journal_failed, self.native_flat = True, True, False
            if not self.stopping:
                self.stopping, self.stop_at = True, time.monotonic()
            if strict:
                raise Refusal("LIVE_JOURNAL_UNAVAILABLE", "the private journal cannot persist lifecycle evidence") from None
            return False

    @property
    def marked_failed(self) -> bool:
        """What the run's records say: also when nothing but an order's silence failed it (Absent.cause)."""
        return self.failed or bool(self.absent.cause)

    def begin_stop(self, reason: str, *, source_reason: str | None = None, silent: set[str] | None = None) -> None:
        if silent and not self.stopping:
            self.absent.cause = silent  # a failure unless they are proven absent (live_absent.exit_status)
        else:
            self.failed = self.failed or LIVE_STOPS.get(reason, True)  # also when a stop has begun already
        if not self.stopping:
            self.stopping, self.stop_at = True, time.monotonic()
            self.event("stopping", reason=reason, source_reason=source_reason, strict=False)
        elif source_reason is not None:
            self.event("source_shutdown", source_reason=source_reason, strict=False)

    def _on_persistence(self) -> None:
        """The native cache's answer became late, or came (check_storage). Entries wait meanwhile and go on with the
        answer, unless the gate is closed: no socket was lost and no order went unheard, so there is nothing to compare.
        Working entries stay."""
        if self.stopping:
            return  # no entry is sent any more
        self.event("storage_late" if self.persistence_late else "storage_answered", strict=False)
        if not self.persistence_late:
            live_connection.next_entry(self)
            return
        if self.pending_entries and self.connection.unsent_since is None:
            self.connection.unsent_since = time.monotonic()
        live_connection.hold_queued(self)  # a start's own read is dropped too: it would grow stale meanwhile, and is asked again

    def check_storage(self) -> bool:
        """False once the journal or the native cache failed to keep what is written, which ends the run. An answer that
        is late is no failure: it holds entries until it comes (persistence_late)."""
        if self.persistence_failed or self.journal_failed:
            self.persistence_late = False  # nothing asks for the answer any more
            return False
        try:
            late = self.cache_guard is not None and not self.cache_guard.health()
            if late != self.persistence_late:
                self.persistence_late = late
                self._on_persistence()
            return True
        except (Refusal, OSError):
            self.persistence_failed, self.native_flat = True, False
            self.persistence_late = False
            self.begin_stop("persistence_failure")
            self.event("unresolved", reason="persistence_failure", strict=False)
            return False

    def settle_storage(self) -> bool:
        """check_storage once a late answer has come: for a claim that rests on what the native cache kept."""
        while self.check_storage() and self.persistence_late:
            time.sleep(0.05)
        return not (self.persistence_failed or self.journal_failed)

    def observe_stop_intent(self) -> bool:
        """Apply operator intent at dispatch/submission, without waiting for a timer."""
        if self.mode == "finish":  # the begun stop is the run's end already; an operator's STOP or the duration adds nothing
            if self.interrupt_requested.is_set() and not self.stopping:
                self.interrupting = True
                self.begin_stop("interrupted")
            return self.stopping
        if self.refused_closes and self.interrupt_requested.is_set() and not self.stopping:
            live_refused.fail_refused(self)  # no later start would judge it
        superseding = (self.rewarming or self.interrupting and self.awaiting_cancels) and bool(
            strategy_runtime.FAILURES or (self.output / "STOP").exists() or self.duration_reached())
        if superseding:
            # A stop that ends the run supersedes starting it again, or leaving it to start again (an interruption whose
            # entries' cancels are still pending, #4100): the Observer takes the STOP path and closes.
            self.failed = self.failed or self.rewarming and self.warmup_retried  # a failed warm-up not tried again
            self.rewarming = self.interrupting = self.awaiting_cancels = self.stopping = False
        if strategy_runtime.FAILURES:
            self.begin_stop("source_failure")
        elif (self.output / "STOP").exists():
            self.begin_stop("requested")
        elif self.interrupt_requested.is_set() and not self.stopping and not superseding:
            self.interrupting = True
            self.begin_stop("interrupted")
        elif self.duration_reached():
            self.begin_stop("duration")
        return self.stopping

    def stop_verifies(self) -> bool:
        """Whether a run's stop seen before its connected start is verified waits for that read and ends through the
        STOP path, as one seen after it (#4136): an operator's STOP or the lapsed duration ends a flat run clean."""
        return self.mode == "run" and self.stopping and not (self.interrupting or self.marked_failed)

    def finish_stop(self) -> None:
        """Once its account is verified, a start that finishes an earlier start's stop takes the STOP path for it."""
        if self.begun_stop is None or self.observe_stop_intent() and self.interrupting:
            return
        self.begin_stop(self.begun_stop)  # it may fail the run also when Binance was found flat (venue_flat_exit)

    def duration_reached(self) -> bool:
        duration = self.manifest["config"]["duration_seconds"]
        return duration is not None and (
            time.time_ns() - self.armed_ns >= duration * 10**9 if self.armed_ns is not None
            else self.started is not None and time.monotonic() - self.started >= duration)

    def owner(self, strategy_id):
        """The instance of `strategy_id`, which sends its orders' commands; in a start without sources, or for a contract
        delisted for good, the inert Strategy registered with that identity."""
        instances = {**self.keepers, **self.sources}
        return next((instances.get(symbol) for symbol, found in strategy_ids(self.manifest).items()
                     if found == strategy_id), None)

    def any_source(self):
        """An instance for native commands that belong to no one strategy (account queries); a start that finishes a stop
        or holds has only its registered identities (#4101)."""
        instances = self.keepers if self.mode in ("finish", "held") else self.sources
        return next(iter(instances.values()), None)

    def check_protection(self, cache, now: float) -> None:
        """engine.protection on the native cache (native orders keep reduce-only; Binance Hedge orders carry none),
        timed by its Gaps as Paper's, on the monotonic clock `now` in seconds. A gap whose stop is known not to be at
        Binance (`unplaced`) is late at once, unless another stop is closing the position, or another stop or a market close of it
        is on its way."""
        try:
            uncovered, unplaced = {}, set()
            for position in owned(cache.positions_open, self.manifest):
                if symbol_of(position.instrument_id) in self.settlement.unbooked:
                    continue  # proven settled: Binance holds nothing there to protect (engine.live_settlement)
                if str(position.id) in self.closed_at_venue:
                    continue
                quantity = position.quantity.as_decimal()
                held = quantity if position.side == PositionSide.LONG else -quantity
                orders = protection.of_position(cache, position, self.matching)
                gone = self.missing.get(symbol_of(position.instrument_id), ())
                listed = [protection.native(order, self.matching) for order in protection.orders_of(cache, position.id)
                          if order.instrument_id == position.instrument_id and str(order.venue_order_id) not in gone] \
                    if gone else orders
                if not protection.covered(held, listed):
                    _, closing = uncovered[str(position.id)] = protection.filling(held, orders)
                    if self.unplaced and not closing:
                        sent = {str(order.client_order_id) for order in protection.orders_of(cache, position.id)
                                if order.is_reduce_only and (order.order_type.name == "MARKET" and not order.is_closed
                                or order.status == OrderStatus.SUBMITTED and order.order_type.name in protection.STOP_TYPES)}
                        if sent and sent <= self.unplaced:
                            unplaced.add(str(position.id))
        except Exception as exc:
            self.event("protection_unverified", strict=False, failure_type=type(exc).__name__)
            self.begin_stop("protection_unverified")
            return
        late = sorted(unplaced.union(self.gaps.update(round(now * 1_000_000_000), uncovered)))
        if late:
            self.event("protection_missing", strict=False, positions=late)
            # Nothing but silence: each of them has a stop or market close that Binance never answered.
            silent: list[set[str]] = [set()]
            with suppress(Exception):  # the stop begins all the same, as a failure
                silent = [{str(order.client_order_id) for order in protection.orders_of(cache, position.id) if order.is_reduce_only
                           and order.status == OrderStatus.SUBMITTED and order.order_type.name in (*protection.STOP_TYPES, "MARKET")}
                          for position in owned(cache.positions_open, self.manifest) if str(position.id) in late]
            self.begin_stop("protection_missing", silent=set().union(*silent) if all(silent) else None)

    def check_excess(self, cache, now: float) -> None:
        """Journal once each position whose resting stops hold more than it (none of it left included) while another
        position of the run is open on that side of its contract: Binance would fill the rest out of that one (#6593),
        where the replay's and Paper's venue shrinks the stop with its position. Timed as check_protection; the run
        goes on. A position Binance closed without the run hearing of it (closed_at_venue) is left out with its stops
        until a comparison settles it, after which an excess already journalled may be journalled again."""
        held: dict[tuple, dict] = {}
        for position in owned(cache.positions_open, self.manifest):
            if str(position.id) not in self.closed_at_venue:
                held.setdefault((position.instrument_id, position.side), {})[position.id] = position.quantity.as_decimal()
        stops: dict[tuple, Decimal] = defaultdict(Decimal)
        for order in owned(cache.orders_open, self.manifest) if held else ():
            stop = protection.native(order, self.matching)
            if stop.reduce_only and stop.order_type in protection.STOP_TYPES and stop.status == "ACCEPTED" and \
                    str(order.venue_order_id) not in self.missing.get(symbol_of(order.instrument_id), ()):
                side = PositionSide.LONG if order.side == OrderSide.SELL else PositionSide.SHORT
                stops[order.instrument_id, side, cache.position_id(order.client_order_id)] += stop.leaves
        symbols = {str(position): symbol_of(contract) for (contract, side, position), quantity in stops.items()
                   if str(position) not in self.closed_at_venue and held.get((contract, side), {}).keys() - {position}
                   and quantity > held[contract, side].get(position, 0)}
        for position in self.excess.update(round(now * 1_000_000_000), dict.fromkeys(symbols, (Decimal(0), False))):
            self.event("stops_exceed_position", strict=False, symbol=symbols[position], position=position)

    def follow_submissions(self, cache, now: float) -> None:
        """The run's orders Binance has not answered, on the monotonic clock `now` (SUBMISSION_QUERY_SECONDS). Read from the native
        in-flight index, which holds every SUBMITTED order: Cache.orders would build each order the run ever sent,
        every second for as long as the run lasts. A held start only asks (#5248): it admits no entry, so it closes no
        gate, and the bound is left to the start that trades again, as before."""
        found = {str(order.client_order_id): order for order in owned(cache.orders_inflight, self.manifest)
                 if order.venue_order_id is None and str(order.client_order_id) not in self.absent.orders}  # SUBMITTED, or its cancel was asked for since
        # One this start inherited is asked for, and closes entries, at once: what became of it comes first (#6605).
        asked = now if self.submitted is not None else now - SUBMISSION_QUERY_SECONDS
        self.submitted = {cid: (self.submitted or {}).get(cid, [now, asked]) for cid in found}
        for cid, times in self.submitted.items():
            since, asked = times
            if self.mode != "held" and now - since >= SUBMISSION_UNRESOLVED_SECONDS and not self.stopping:
                if live_absent.lost_alone(self, found[cid]):
                    continue
                self.event("submission_unresolved", strict=False, client_order_id=cid, seconds=int(now - since))
                self.begin_stop("submission_unresolved", silent={cid})
            if now - asked >= SUBMISSION_QUERY_SECONDS:
                times[1] = now
                order = found[cid]
                Strategy.query_order(self.owner(order.strategy_id), order)
                if self.mode != "held":
                    # No further entry while one may be at Binance unknown to the run: the gate reopens as after a
                    # reconnect, once the order is settled and two comparisons with the venue agree.
                    live_connection.close_entries(self, "unverified", withdraw=False, client_order_id=cid)

    def check_mark(self, cache, now: float) -> bool:
        """Whether a position of the run is open; with one open on a contract and no mark price of that contract for
        MARK_SECONDS (a lost market stream) the run takes the STOP path, failed. The drawdown brake reads the venue
        (engine.live_brake). A proven settlement's position has nothing left at Binance to
        price (engine.live_settlement)."""
        try:
            exposed = {symbol_of(position.instrument_id) for position in owned(cache.positions_open, self.manifest)}
        except Exception as exc:
            self.event("exposure_unverified", strict=False, failure_type=type(exc).__name__)
            self.begin_stop("exposure_unverified")
            return True
        self.exposed_since = {symbol: self.exposed_since.get(symbol, now)
                              for symbol in exposed - self.settlement.unbooked}
        late = {symbol: since for symbol, since in self.exposed_since.items() if now - since >= MARK_SECONDS
                and not (symbol in self.marks and now - self.marks[symbol][0] < MARK_SECONDS)}
        if late:
            self.event("mark_missing", strict=False, seconds=int(now - min(late.values())), symbols=sorted(late))
            self.begin_stop("mark_missing")
        return bool(exposed)

    def record_minute(self, cache, minute_ns: int, prices: dict) -> None:
        """The run's result from native fills at the end of minute `minute_ns` (contract -> its last mark price), or
        when the run stops, for the chart of its account: only read and journalled, no check, stop or order follows from it.
        Unknown while a position is open without a price of its contract, or when it cannot be read."""
        result = None
        try:
            positions = owned(cache.positions, self.manifest)
            if all(symbol_of(position.instrument_id) in prices for position in positions if position.is_open):
                result = str(run_result(cache, positions, prices))
        except Exception:
            pass
        self.event("minute_result", strict=False, minute_ns=minute_ns, result=result)


    def lose_connection(self, reason: str, error: Exception | None = None) -> None:
        # The connected start could not be verified, so nothing was ever admitted: stop. A disconnect after the start
        # only closes entries (engine.live_connection). Keep existing venue orders and cache custody.
        self.account_verified, self.connection_failed, self.native_flat = False, True, False
        live_connection.discard_observation(self)
        # Stop native command producers before any journal I/O or the node's asynchronous
        # stop-check. The native manage_stop=False check makes this a local lifecycle stop;
        # residual fills still update the execution cache and native logs.
        try:
            self.cancel_entries(reason)
            for source in self.sources.values():
                if Strategy.is_running(source):
                    Strategy.stop(source)
        finally:
            # It closes nothing, so its ending event comes first: no later start may take it for a stop to finish.
            self.event("unresolved", reason=reason, strict=False, **({} if error is None else {
                "failure_type": type(error).__name__, "code": error.code if isinstance(error, Refusal) else None}))
            self.begin_stop(reason)
            self.node.handle().stop()

    def give_back(self, reason: str | None, *, first: bool = False) -> bool:
        """End a start again, and with `first` a run's first one too, before its account is verified as an interruption:
        nothing of it was admitted, so the control starts the run again, within its hourly limit. Whether this start
        ends as one; any other first start, failed storage, or a stop or failure that came first keeps ending the run. Without a
        `reason` its node never started and takes no command: its inherited entries are the next start's to cancel."""
        if self.armed_ns is None and not (first and self.mode == "run") or not self.check_storage():
            return False  # a late answer is waited for once the node has stopped (engine.live)
        if not self.observe_stop_intent():
            live_connection.discard_observation(self)
            self.interrupting = True
            self.begin_stop("interrupted")
            if reason is not None:
                self.cancel_entries(reason)  # a begun stop's, inherited by its finish
                self.node.handle().stop()
        return self.interrupting

    def resend_cancel(self, cache, order) -> bool:
        """Native cancel_order sends nothing for an order already PENDING_CANCEL, so after a request
        with an unknown outcome only cancel-all reaches the venue, and rc7 scopes it by side alone.
        Under HEDGING that side can carry reduce-only orders protecting open positions; while one does,
        the resend is withheld and the order stays unresolved rather than strip their protection."""
        if cache.positions_open(instrument_id=order.instrument_id):
            kept = [str(other.client_order_id) for other in cache.orders_open(instrument_id=order.instrument_id,
                                                                              side=order.side)
                    if other.is_reduce_only and other.client_order_id != order.client_order_id]
            if kept:
                self.event("cancel_resend_withheld", client_order_id=str(order.client_order_id),
                           reduce_only=kept, strict=False)
                return False
        Strategy.cancel_all_orders(self.owner(order.strategy_id), order.instrument_id, order.side, None, False)
        return True

    def cancel_entries(self, reason: str) -> None:
        """Withdraw working entries when no process will protect a later fill.

        Orders travel over REST, so a lost socket does not block this request. It bypasses the
        source's closed command gate and leaves reduce-only protection on the venue. The outcome
        may never be observed: the run stays unresolved, and the next read of the venue decides.
        """
        source = self.any_source()
        if source is None:
            return
        cache = native_cache(source)
        for order in owned(lambda strategy_id: pending_orders(cache, strategy_id, self.absent.orders), self.manifest):
            if order.is_reduce_only:
                continue
            cid = str(order.client_order_id)
            try:
                if order.status != OrderStatus.PENDING_CANCEL:
                    Strategy.cancel_order(self.owner(order.strategy_id), order.client_order_id)
                elif not self.resend_cancel(cache, order):
                    continue
            except Exception as exc:
                self.event("entry_cancel_failed", reason=reason, client_order_id=cid,
                           failure_type=type(exc).__name__, strict=False)
            else:
                self.event("entry_cancel_requested", reason=reason, client_order_id=cid, strict=False)

    def cancel_open(self, cache, orders: list, now: float) -> None:
        """Cancelling is idempotent, so a lost or rejected request is repeated while the order is open."""
        for order in orders:
            cid = str(order.client_order_id)
            if cid in self.canceled and now - self.canceled[cid] < CANCEL_RETRY_SECONDS:
                continue
            if order.status != OrderStatus.PENDING_CANCEL:
                self.owner(order.strategy_id).cancel_order(order.client_order_id)
            elif cid in self.canceled:
                self.resend_cancel(cache, order)
            self.canceled[cid] = now

    def observe_source_state(self) -> None:
        """A source that stopped itself receives no fills, so it can neither protect nor exit."""
        if not self.stopping and any(not Strategy.is_running(source) for source in self.sources.values()):
            self.begin_stop("source_not_running")


def run_result(cache, positions, prices: dict) -> Decimal:
    """`positions`' realized result and, at its contract's price in `prices`, the open ones' unrealized result, from
    native fills. A position that closes and reopens restarts its realized result; earlier cycles are in snapshots."""
    return sum(((position.total_pnl(prices[symbol_of(position.instrument_id)]) if position.is_open
                 else position.realized_pnl).as_decimal() + sum(
        (snapshot.realized_pnl.as_decimal() for snapshot in cache.position_snapshots(position_id=position.id)),
        Decimal(0)) for position in positions), Decimal(0))
