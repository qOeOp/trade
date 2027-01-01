"""Account reads off the native thread: one outstanding observation per run, read by REST in a worker."""
from __future__ import annotations
from concurrent.futures import Future
from dataclasses import dataclass
import threading
import time
from nautilus_trader.model import AccountId, PositionSide, TimeInForce
from nautilus_trader.trading import Strategy
from engine import binance_ban, live_settlement, protection, rest_pace
from engine.config import symbol_of
from engine.live_errors import LiveRefusal as Refusal
from engine.live_venue import RETRY_AFTER_LIMIT_SECONDS, VENUES
from engine.order_rules import GTD_MINIMUM_NS, native_cache


# engine.rest_pace's window: the longest an observation waits for room in Binance's minute before its first read.
PACE_SECONDS = 60

# The most entries one account read releases (may_leave), so the most positions whose stops a lost connection can catch on their way,
# where entries fill at once and their source submits the stop in the fill's callback.
GROUP = 3
ENTRY_SECONDS = 10  # a group that reads twice takes 2 of the 13 reads a minute there is room for (engine.rest_pace)
# The least a GTD entry has left when it is sent: Binance judges its own minimum when the order arrives there, and one it or
# Nautilus's client refuses then ends the run. The second is for the way; how far this clock is behind comes off too (in_time).
GTD_SENT_NS = GTD_MINIMUM_NS + 1_000_000_000
UNREAD_SECONDS = 600  # a trading run's comparisons that cannot read the account are told after this long (unread)
READ_SECONDS = 5  # what waiting for a limit's end leaves an entry's read, about 20 requests in turn


@dataclass
class AccountObservation:
    """An observation answers within 30 s of its first read (`begun`), which waits until Binance's minute has room for
    all its reads, at most PACE_SECONDS after it was asked (`asked`): the wait for room is no read (#4713; the owner,
    2026-12-07)."""
    purpose: str
    result: Future
    asked: float
    begun: float | None = None  # set by the worker, once; read by the Observer
    failures: int | None = None  # the reader's failed attempts when it was asked; None: not looked at (refreshed_again)

    @property
    def deadline(self) -> float:
        begun = self.begun
        return (self.asked + PACE_SECONDS if begun is None else begun) + 30


CLOCKED = frozenset({"entry", "compare"})


def observe_account(session, purpose: str) -> AccountObservation:
    """Read-only I/O must not block native socket, protection or expiry dispatch."""
    reader, symbols = session.account_reader, list(session.manifest["symbols"])
    origin = VENUES[session.manifest["config"]["environment"]]["rest"]
    awaited = {symbol: when for symbol, when in session.settlement.delivery.items()
               if symbol in session.settlement.awaited} \
        if purpose in ("connected", "entry", "compare", "held") else {}
    fees = purpose == "connected" and session.mode == "run"  # one that trades nothing never read them (engine.live)
    future: Future = Future()

    def read():
        if not future.set_running_or_notify_cancel():
            return
        try:
            reader.wait_room(symbols, fees=fees, clock=purpose in CLOCKED, wallet=purpose == "brake",
                             settlements=len(awaited))
            observation.begun = time.monotonic()
            # An entry's read and the connection's comparison also bound the clock (design §3.9, require_clock).
            clock = reader.clock() if purpose in CLOCKED else None
            snapshot = reader.wallet() if purpose == "brake" else reader.snapshot(symbols, fees=fees)
            if clock is not None:
                snapshot["clock"] = clock
            if awaited:
                snapshot["settlements"] = live_settlement.read(reader, snapshot, awaited)
        except BaseException as exc:
            if purpose == "entry":  # its native refresh (start_observation) probably failed too and is sent again
                rest_pace.sent(origin + "/fapi/v2/account")
            future.set_exception(exc)
        else:
            future.set_result(snapshot)

    observation = AccountObservation(purpose, future, time.monotonic(), failures=reader.failures)
    # The worker holds no Session, strategy, order or native object: only the reader and the symbols. A late HTTP
    # response cannot re-arm the run, and shutdown never joins this read-only task.
    threading.Thread(target=read, name="live-account-observation", daemon=True).start()
    return observation


def start_observation(session, purpose: str) -> None:
    if session.account_observation is not None:
        raise Refusal("LIVE_ENTRY_STOPPED", "only one account observation may be outstanding")
    if purpose == "entry" and not may_leave(session):
        session.connection.unsent_since = None
        return  # begun by a later tick
    origin = VENUES[session.manifest["config"]["environment"]]["rest"]
    banned = binance_ban.left(origin) if purpose == "entry" else 0.0
    if 0 < banned <= RETRY_AFTER_LIMIT_SECONDS and can_wait(session, banned + READ_SECONDS):
        return  # begun by a later tick (dispatch_entry): the read waits the end out, the native refresh would not (#6674)
    if purpose == "entry" and (left := session.account_reader.crowded()) \
            and can_wait(session, left + READ_SECONDS, len(session.pending_entries)):
        session.connection.unsent_since = None  # the native cache did not hold it up (live_connection.tick)
        return  # begun by a later tick too: what is left of the IP's minute is for closes and stops (#6758)
    if banned > RETRY_AFTER_LIMIT_SECONDS:
        # Binance lengthens a ban for an IP that keeps sending: neither the read nor the native refresh below goes out.
        # The read counts as failed at once, so the entry is never sent on a balance not refreshed for it (#6652).
        unread: Future = Future()
        unread.set_exception(Refusal("LIVE_ACCOUNT_UNAVAILABLE", "not sent: a ban's end is past the retry limit"))
        session.account_observation = AccountObservation(purpose, unread, time.monotonic())
        return
    source = session.any_source()
    if purpose == "entry" and source is not None:
        rest_pace.sent(origin + "/fapi/v2/account")  # the refresh below, before this read looks for its own room (#6677)
    session.account_observation = observe_account(session, purpose)
    if purpose == "entry" and source is not None:
        # Nautilus's risk engine checks the entry's margin against the native free balance, which a canceled or expired
        # order leaves reduced until the next REST refresh (Binance's stream sends no account update for it). The entry
        # is dispatched on a later Observer tick, after its own read: refresh the native account with that read.
        query_account(session, source)


def query_account(session, source) -> None:
    try:
        Strategy.query_account(source, AccountId(session.manifest["account_id"]))
    except Exception as exc:  # the periodic refresh (engine.live_lifecycle) still follows
        session.event("account_refresh_failed", strict=False, failure_type=type(exc).__name__)


def answered(order) -> bool:
    return order.is_closed or order.is_open and order.venue_order_id is not None  # a cancel may be asked for before the answer


def allows(session, cache, identity) -> int:
    """How many entries one that was sent lets leave next: may_leave."""
    order = cache.order(identity)
    if order is None or not answered(order):
        return 0
    if not order.filled_qty.as_decimal() or symbol_of(order.instrument_id) in session.settlement.unbooked:
        return GROUP
    position = None if (owned := cache.position_id(identity)) is None else cache.position(owned)
    if position is None:
        return 0  # its fill is known before its position
    held = position.quantity.as_decimal() * (1 if position.side == PositionSide.LONG else -1)
    orders = protection.of_position(cache, position, session.matching)
    if str(position.id) in session.closed_at_venue or protection.covered(held, orders) or protection.filling(held, orders)[1]:
        return GROUP
    return int(all(answered(one) for one in protection.orders_of(cache, position.id) if one.is_reduce_only))


def may_leave(session) -> int:
    """How many entries the next account read may release: GROUP once each entry sent is answered and what has filled of it has its stop
    confirmed by Binance (engine.protection) or is closed; one while a fill waits for its source to submit a stop, for which it has a
    minute; none while Binance has not answered an entry or a stop. One that rests holds nothing back. An entry that ended and holds
    nothing back is forgotten."""
    if not session.group:
        return GROUP
    cache = native_cache(session.any_source())
    found = {identity: allows(session, cache, identity) for identity in session.group}
    session.group[:] = [identity for identity, room in found.items() if room < GROUP or not cache.order(identity).is_closed]
    return min(found.values())


def together(one, other) -> bool:
    """Whether two entries were decided at one bar's close: they may share an account read (engine.live_commands.shares)."""
    return one.bar is not None and other.bar is not None and one.bar.ts_event == other.bar.ts_event


def in_time(order, behind_ms: int = 0) -> bool:
    """A GTD order can still be sent: it reaches Binance with more than its minimum left, by Binance's clock,
    which this one is at most `behind_ms` behind."""
    return order.time_in_force != TimeInForce.GTD or order.expire_time_ns - time.time_ns() - behind_ms * 1_000_000 > GTD_SENT_NS


def expired(pending, ahead_ms: int = 0) -> bool:
    """A held entry's limit has passed, or a GTD one, held or not, waited until it can be sent no more (#6750): it is
    denied alone. `ahead_ms`: whether that will be so as much later."""
    return pending.deadline_ns is not None and time.time_ns() + ahead_ms * 1_000_000 > pending.deadline_ns \
        or not in_time(pending.order, ahead_ms)


def can_wait(session, seconds: float = 0.0, entries: int = 1) -> bool:
    """Whether the first `entries`, sent two ticks after another `seconds`, have not `expired` by then: one that has
    is denied alone (#6750). ENTRY_SECONDS lie between two reads; the first entry has one to itself, and those decided together
    share the next ones, as many to each as may leave now."""
    waiting, place, size, room = session.pending_entries[:entries], 0, 0, max(may_leave(session), 1)
    for number, pending in enumerate(waiting):
        if number and (place == 0 or size == room or not together(waiting[number - 1], pending)):
            place, size = place + 1, 0
        size += 1
        if expired(pending, int((seconds + 2 + ENTRY_SECONDS * place) * 1000)):
            return False
    return True


def refreshed_again(session) -> bool:
    """Whether the native account is asked for once more, answered by the next tick: the entry's read succeeded only after a
    failed attempt, which the refresh asked for beside it probably met too, and Nautilus repeats that 20 s later (#6674)."""
    observation, source = session.account_observation, session.any_source()
    if source is None or observation.failures in (None, session.account_reader.failures) \
            or observation.deadline - time.monotonic() < 2 or not can_wait(session):  # overdue at the next tick
        return False
    observation.failures = None
    rest_pace.sent(VENUES[session.manifest["config"]["environment"]]["rest"] + "/fapi/v2/account")
    query_account(session, source)
    return True


def drop_observation(session) -> None:
    """Drop the outstanding account observation; an HTTP request already running is not cancelled."""
    observation, session.account_observation = session.account_observation, None
    if observation is not None:
        observation.result.cancel()


def observed_account(session, purpose: str, observation: AccountObservation | None = None) -> dict | None:
    observation = session.account_observation if observation is None else observation
    if observation is None or observation.purpose != purpose:
        raise Refusal("LIVE_CONNECTION_UNVERIFIED", "the account observation does not match this operation")
    if time.monotonic() > observation.deadline:
        raise Refusal("LIVE_OBSERVATION_STALE", "the account observation did not complete within 30 seconds of its "
                                                "first read")
    if not observation.result.done():
        return None
    return observation.result.result()


def unread(session, failed: float | None) -> None:
    """A comparison's read failed or came without the account (now, `failed`), or showed the account (None). UNREAD_SECONDS
    of failures are told once, and their end: nothing says meanwhile whether Binance and the run agree (#6912). A check that
    keeps entries closed that long is told as `entries_held` alone."""
    state = session.connection
    if failed is None:
        state.unread_since = None
        if "unread" in state.notified:
            state.notified.discard("unread")
            session.event("account_read", strict=False)
    elif state.unread_since is None:
        state.unread_since = failed
    elif failed - state.unread_since >= UNREAD_SECONDS and not state.notified & {"unread", "held"}:
        state.notified.add("unread")
        session.event("account_unread", strict=False, seconds=int(failed - state.unread_since))
