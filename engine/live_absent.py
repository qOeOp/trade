"""Whether an order Binance never answered is proven not to be there (#6771; the owner, 2027-01-01): an entry is then lost
alone and the run goes on, and a stopping run's outcome is known. Nautilus keeps such an order SUBMITTED for good; booking a
rejection instead would make it refuse a late fill, and the position would get no stop."""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field
import threading
import time

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id as decoded
from nautilus_trader.model import OrderType

from engine import live_connection, live_refused
from engine.config import symbol_of
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import NEVER_ARRIVED, owned
from engine.live_venue import require_clock, venue_legs

# Two rounds of reads, the first this long after the submission and the second this long after the first. Binance refuses a
# request older than its recvWindow (5 s), again in its matching engine (-5028): the rest is for reads that lag behind it.
FIRST_SECONDS, APART_SECONDS, AGAIN_SECONDS = 30, 60, 10
STOP_NS = 100 * 10**9  # on a flat account a stop waits for the proof until this long after the order was sent
# Binance forgets an order that ended unfilled after three days: "does not exist" then proves nothing.
OLDEST_NS = 2 * 86_400 * 10**9
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


@dataclass
class Absent:
    orders: set[str] = field(default_factory=set)  # proven and left out of what the run waits for, those of earlier starts too
    proven: set[str] = field(default_factory=set)  # proven by this start
    first: dict[str, float] = field(default_factory=dict)  # order -> when its first good round was read
    read: Future | None = None  # the round under way
    asked: tuple[list[str], bool] = ([], False)  # its orders, and whether a stop had closed every position when it began
    last: float = float("-inf")  # when it was asked
    flat: bool = False  # a read after a stop's last close found no position at Binance
    alone: bool = False  # the run failed for nothing but an order without an answer (engine.live)


def at_binance(client_order_id: str) -> str | None:
    """The client ID rc7 gives Binance for a UUID order ID (encoder.rs); None when Nautilus does not read it back."""
    try:
        value, digits = int(client_order_id.replace("-", ""), 16), ""
    except ValueError:
        return None
    for _ in range(22):
        value, digit = divmod(value, 62)
        digits = ALPHABET[digit] + digits
    encoded = "x-aHRE4BCj-U" + digits
    return encoded if decoded(encoded) == client_order_id else None


def observe(reader, symbols: list[str], orders: list[tuple[str, str, bool, int]]) -> Future:
    """One round, off the native thread: the account with its clock, and for each (symbol, Binance's client ID, conditional,
    sent in ms) whether Binance says twice that it holds none. Any failed or partial read fails the whole round."""
    future: Future = Future()

    def read():
        try:
            reader.wait_room(symbols, clock=True)
            began, clock = time.monotonic(), reader.clock()
            snapshot = {**reader.snapshot(symbols), "clock": clock}
            future.set_result((began, snapshot, [reader.holds_none(*order) for order in orders]))
        except BaseException as exc:
            future.set_exception(exc)

    threading.Thread(target=read, name="live-absent-order", daemon=True).start()
    return future


def silent(order) -> bool:
    return order is not None and order.venue_order_id is None and not order.is_closed


def tick(session, cache, now: float) -> None:
    """Drive the rounds for the orders without an answer (Session.submitted); beside a stop, take what they proved at once."""
    state, waiting = session.absent, session.submitted or {}
    state.first = {cid: at for cid, at in state.first.items() if cid in waiting}
    state.proven &= waiting.keys() | state.orders
    if session.mode not in ("run", "finish") or session.persistence_late:
        return
    if state.read is not None:
        if not state.read.done():
            return
        judge(session, cache)
    if session.stopping:
        for cid in state.proven - state.orders:
            lose(session, cache.order(cid))
    waiting = {cid: times for cid, times in waiting.items() if cid not in state.proven}
    if not waiting:
        return
    closed = session.stopping and not owned(cache.positions_open, session.manifest)
    due = [cid for cid, (since, _) in waiting.items()
           if (now - state.first[cid] >= APART_SECONDS if cid in state.first else now - since >= FIRST_SECONDS)]
    if not (due or closed and not state.flat) or now - state.last < AGAIN_SECONDS:
        return
    orders, asked = [], []
    for cid in due:
        order, name = cache.order(cid), at_binance(cid)
        if name is not None and silent(order) and time.time_ns() - order.ts_submitted < OLDEST_NS:
            asked.append(cid)
            orders.append((symbol_of(order.instrument_id), name, order.order_type not in (OrderType.LIMIT, OrderType.MARKET),
                           order.ts_init // 10**6))
    if orders or closed:
        state.last, state.asked = now, (asked, closed)
        state.read = observe(session.account_reader, list(session.manifest["symbols"]), orders)


def judge(session, cache) -> None:
    """What the round that ended says of each order. One that failed says nothing; one that shows the order, or on its contract
    another position than the run knows, begins the proof anew."""
    state = session.absent
    read, (asked, closed), state.read = state.read, state.asked, None
    try:
        began, snapshot, answers = read.result()
        require_clock(snapshot)
        listed = {client for rows in live_refused.venue_orders(snapshot, session.manifest["symbols"]).values() for _, client in rows}
        differ = {row["symbol"] for row in live_connection.position_differences(snapshot, cache, session.manifest)}
        state.flat = state.flat or closed and not any(venue_legs(snapshot).values())
    except (Refusal, KeyError, TypeError, ValueError, ArithmeticError):
        return
    for cid, none in zip(asked, answers, strict=True):
        order = cache.order(cid)
        if not silent(order):
            continue
        if not none or cid in listed or symbol_of(order.instrument_id) in differ:
            state.first.pop(cid, None)
        elif began - state.first.setdefault(cid, began) >= APART_SECONDS:
            state.proven.add(cid)


def lose(session, order) -> None:
    """Leave a proven order out of what the run waits for; an entry is journalled and told as one denied alone."""
    cid = str(order.client_order_id)
    session.absent.orders.add(cid)
    if not order.is_reduce_only:
        session.group[:] = [found for found in session.group if str(found) != cid]  # it holds no other entry back
        live_connection.record_denial(session, order, NEVER_ARRIVED)


def lost_alone(session, order) -> bool:
    """At the bound of an unanswered order (Session.follow_submissions): whether it is an entry proven absent, which alone is
    lost. A stop or a close without an answer ends the run as before."""
    if order.is_reduce_only or str(order.client_order_id) not in session.absent.proven:
        return False
    lose(session, order)
    return True


def awaited(session, cache, pending: list) -> bool:
    """Whether a stop whose time has run out still waits for the proof: every position is closed, Binance's account shows none,
    and only orders without an answer are left, the last sent within STOP_NS."""
    return (session.absent.flat and bool(pending) and not owned(cache.positions_open, session.manifest)
            and all(silent(order) and time.time_ns() - order.ts_submitted <= STOP_NS for order in pending))
