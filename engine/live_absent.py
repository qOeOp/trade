"""Whether an order Binance never answered is proven not to be there (#6771; the owner, 2027-01-01): an entry is then lost
alone and the run goes on, and a stopping run's outcome is known. Nautilus keeps such an order SUBMITTED for good; booking a
rejection instead would make it refuse a late fill, and the position would get no stop."""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field
import threading
import time

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id as decoded
from nautilus_trader.model import ClientOrderId, OrderType

from engine import live_connection, live_refused
from engine.config import symbol_of
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import NEVER_ARRIVED, owned
from engine.live_venue import require_clock, venue_legs
from engine.order_rules import ENTRY_EQUITY_MULTIPLE, entry_price, exposure, unclosed

# Two rounds of reads, the first begun this long after the submission and the second this long after the first. Binance refuses a
# request older than its recvWindow (5 s), again in its matching engine (-5028): the rest is for reads that lag behind it.
FIRST_SECONDS, APART_SECONDS, AGAIN_SECONDS = 30, 60, 10
RECHECK_SECONDS = 20  # of a closing stop's grace: what its one more round must be over by
PER_ROUND = 5  # orders asked for in one round, each up to four signed reads; the others go in the next
ROUND_SECONDS = 10  # a round that took longer proves nothing: its answers could be close to the other round's
STOP_NS = 100 * 10**9  # on a flat account a stop waits for the proof until this long after the order was sent
# Binance forgets an order that ended unfilled after three days: "does not exist" then proves nothing.
OLDEST_NS = 2 * 86_400 * 10**9
OVER = ("entry_over_with_lost", "past 3 times equity only with an entry counted that never arrived")
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


@dataclass
class Absent:
    orders: set[str] = field(default_factory=set)  # proven and left out of what the run waits for, those of earlier starts too
    lost: set[str] = field(default_factory=set)  # the entries journalled as lost, by any start
    cause: set[str] = field(default_factory=set)  # the orders whose silence alone began the stop: a failure while one is not proven
    proven: set[str] = field(default_factory=set)  # proven and not yet left out
    first: dict[str, float] = field(default_factory=dict)  # order -> when its first good round began
    read: Future | None = None  # the round under way
    asked: tuple[list[str], bool] = ([], False)  # its orders, and whether a stop had closed every position when it began
    last: float = float("-inf")  # when it was asked
    flat: bool = False  # the last round, begun after a stop's last close, found no position at Binance
    recheck: set[str] = field(default_factory=set)  # orders proven before a closing stop, which waits for one more round of them
    again: float | None = None  # when that stop took them back

    def load(self, lost: set[str], mode: str) -> None:
        """The entries earlier starts lost. A held start follows them as any order without an answer, and withdraws one that
        is there; the others leave them out."""
        self.lost = lost
        if mode != "held":
            self.orders = set(lost)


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
            reader.wait_room(symbols, clock=True, orders=sum(1 + conditional for _, _, conditional, _ in orders))
            began, clock = time.monotonic(), reader.clock()
            snapshot = {**reader.snapshot(symbols), "clock": clock}
            answers = [reader.holds_none(*order) for order in orders]
            if time.monotonic() - began > ROUND_SECONDS:
                raise Refusal("LIVE_OBSERVATION_STALE", "the reads for an order without an answer took too long")
            future.set_result((began, snapshot, answers))
        except BaseException as exc:
            future.set_exception(exc)

    threading.Thread(target=read, name="live-absent-order", daemon=True).start()
    return future


def kept(cache, cid: str):
    return cache.order(ClientOrderId(cid))


def silent(order) -> bool:
    return order is not None and order.venue_order_id is None and not order.is_closed


def tick(session, cache, now: float) -> None:
    """Drive the rounds for the orders without an answer (Session.submitted); beside a stop, take what they proved at once."""
    state, waiting = session.absent, session.submitted or {}
    state.first = {cid: at for cid, at in state.first.items() if cid in waiting}
    state.proven &= waiting.keys()
    for cid in [cid for cid in state.orders if not silent(kept(cache, cid))]:
        state.orders.discard(cid)  # it was there after all, or the cache no longer keeps it
        if kept(cache, cid) is not None and not session.stopping:
            live_connection.close_entries(session, "unverified", withdraw=False, client_order_id=cid)
    if state.recheck and now - state.again > RECHECK_SECONDS:
        state.orders, state.recheck = state.orders | state.recheck, set()  # no answer: the earlier proof holds, and the final read decides
    if session.mode not in ("run", "finish") or session.persistence_late:
        return
    if state.read is not None:
        if not state.read.done():
            return
        judge(session, cache)
    if session.stopping:
        for cid in list(state.proven):
            lose(session, kept(cache, cid))
    waiting = {cid: times for cid, times in waiting.items() if cid not in state.proven}
    if not waiting:
        return
    closed = session.stopping and not owned(cache.positions_open, session.manifest)
    due = [cid for cid, (since, _) in waiting.items()
           if cid in state.recheck or (now - state.first[cid] >= APART_SECONDS if cid in state.first else now - since >= FIRST_SECONDS)]
    # A read for the flat account alone must not hold back a round that is due soon, which reads it too.
    soon = min(state.first[cid] + APART_SECONDS if cid in state.first else since + FIRST_SECONDS for cid, (since, _) in waiting.items())
    if not (due or closed and not state.flat and soon - now > ROUND_SECONDS) or now - state.last < AGAIN_SECONDS:
        return
    orders, asked = [], []
    for cid in due[:PER_ROUND]:
        order, name = kept(cache, cid), at_binance(cid)
        if name is not None and silent(order) and time.time_ns() - order.ts_submitted < OLDEST_NS:
            asked.append(cid)
            orders.append((symbol_of(order.instrument_id), name, order.order_type not in (OrderType.LIMIT, OrderType.MARKET),
                           order.ts_init // 10**6))
    if orders or closed:
        state.last, state.asked = now, (asked, closed)
        state.read = observe(session.account_reader, list(session.manifest["symbols"]), orders)


def take_back(session, now: float) -> None:
    """Have a closing stop wait for one more round of the orders proven before it: one may have filled unheard since, and the stop
    closes only what its order's answer books in the native cache."""
    state = session.absent
    if state.again is None:
        state.again, state.recheck, state.orders = now, set(state.orders), set()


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
        state.flat = closed and not any(venue_legs(snapshot).values())
    except (Refusal, KeyError, TypeError, ValueError, ArithmeticError):
        return
    for cid, none in zip(asked, answers, strict=True):
        order = kept(cache, cid)
        if not silent(order):
            continue
        if not none or cid in listed or symbol_of(order.instrument_id) in differ and cid not in state.recheck:
            state.first.pop(cid, None)
            state.recheck.discard(cid)
        elif cid in state.recheck:  # its own stop closes positions meanwhile: one this order opened shows in the answer on it
            state.recheck.discard(cid)
            state.proven.add(cid)
        elif began - state.first.setdefault(cid, began) >= APART_SECONDS:
            state.proven.add(cid)


def lose(session, order) -> None:
    """Leave a proven order out of what the run waits for; an entry is journalled and told as one denied alone."""
    cid = str(order.client_order_id)
    session.absent.proven.discard(cid)
    session.absent.orders.add(cid)
    if not order.is_reduce_only and cid not in session.absent.lost:
        session.absent.lost.add(cid)
        session.group[:] = [found for found in session.group if str(found) != cid]  # it holds no other entry back
        live_connection.record_denial(session, order, NEVER_ARRIVED)


def lost_alone(session, order) -> bool:
    """At the bound of an unanswered order (Session.follow_submissions): whether it is an entry proven absent, which alone is
    lost. A stop or a close without an answer ends the run as before."""
    if str(order.client_order_id) not in session.absent.proven or order.is_reduce_only:
        return False
    lose(session, order)
    return True


def cancelable(session, orders: list) -> list:
    """Without those Binance does not list: it would refuse their cancel, which the source could take for a failure of its own."""
    away = session.unplaced | session.absent.lost
    return [order for order in orders if str(order.client_order_id) not in away or order.venue_order_id is not None]


def exit_status(session) -> int:
    """Of a run that ended clean: a failure but when it failed for the silence of orders proven absent since (the owner, 2027-01-01)."""
    return 1 if session.failed or session.absent.cause - session.absent.orders else 0


def only_over_with_lost(session, cache, order, equity) -> bool:
    """Whether the entry `order` passes ENTRY_EQUITY_MULTIPLE times `equity` only because an entry proven absent is counted
    (engine.order_rules.exposure): it alone is refused (the owner, 2027-01-01). The limit counts that one still."""
    found = exposure(cache, order)
    if not session.absent.orders or found is None or equity is None:
        return False
    instrument = cache.instrument(order.instrument_id)
    lost = sum(instrument.notional_value(one.leaves_qty, entry_price(one)).as_decimal()
               for one in unclosed(cache, {"instrument_id": order.instrument_id, "strategy_id": order.strategy_id})
               if silent(one) and not one.is_reduce_only and str(one.client_order_id) in session.absent.orders)
    return found - lost <= ENTRY_EQUITY_MULTIPLE * equity < found


def awaited(session, cache, pending: list) -> bool:
    """Whether a stop whose time has run out still waits for the proof: every position is closed, Binance's account shows none,
    and only orders without an answer are left, the last sent within STOP_NS."""
    return (session.absent.flat and bool(pending) and not owned(cache.positions_open, session.manifest)
            and all(silent(order) and time.time_ns() - order.ts_submitted <= STOP_NS for order in pending))
