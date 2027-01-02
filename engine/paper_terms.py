"""Paper's TERMS_CHANGED: the contract's terms (engine.contract_terms.TERMS_COMPARED) against the market's at the run's market
day, on the instrument the loader gave at start and on Binance's terms read for each entry, as Live admits each entry
(engine.live_venue.require_admission): rc7's own reload of them is off (engine.realtime.node_base). The same read admits an entry only on an active
USDT-margined perpetual (engine.contract_terms.venue_inactive): on another the entry is not sent and the run goes on (PAPER_INSTRUMENT), as Live denies an entry on a contract that is not TRADING and goes on (Live's
LIVE_INSTRUMENT for another type or margin asset ends its run); Binance keeps sending bars of a SETTLING contract. A read that
shows the contract's delisting scheduled sends none either (PAPER_NOT_A_MEMBER), before the runner's own read ends its
membership (engine.delisting.listed) or a resumed run has made one. A read that fails (a Binance ban, a lost connection)
says nothing of the terms: its entries alone are not sent (PAPER_TERMS_UNREAD) and the run goes on, as Live goes on when
an entry's account read fails (#6748). A finer tick, or a smaller minimum notional, costs the contract's entries alone too, each
TERMS_CHANGED, and the run goes on (engine.contract_terms.still_sendable, as in Live; #6933), its stops and closes filled at
prices on the finer tick (`finer`); after a resume its entries trade on it too; a resume that loads a smaller minimum ends the run.

As Live's account observation, an entry's read runs off the node's thread: the entry waits in QUEUE, unsent, while
bars, timers and reduce-only orders go on, and the recorder's tick (`release`) sends it, or refuses it, once its read is
done, entries in the order they came. An entry its source cancels while it waits is never sent: once its read is
done it ends as CANCELED (engine.unsent), after the source's callback as a venue's answer would come. So does every entry the
run gives up while it goes on (`_given_up`), so that a source which waits for its order's end knows; Live denies it natively,
but in Paper a DENIED order would count as the run's fault. The end goes
through another strategy, so a market exit the source is in does not deny it. An entry in its pool that the source submits during its
market exit does not wait: Nautilus denies it at once, as in a replay. An entry submitted, or due to be sent, while a longer
kline that Binance never pushed is missing is given up too (PAPER_KLINE_MISSING, engine.paper_klines)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from typing import Any

from nautilus_trader.model import ExecAlgorithmId, StrategyId
from nautilus_trader.trading import ExecutionAlgorithm, ExecutionAlgorithmConfig, Strategy

from engine import klines, unsent
from engine.contract_terms import loaded_terms, still_sendable, terms_changed, venue_inactive, venue_terms
from engine.delisting import passed, rows_by_instrument, scheduled, scheduled_ms
from engine.order_rules import native_cache, strategy_ns
from engine.strategy import source_config

ENTRY_GATE = ExecAlgorithmId("PAPER-GATE")  # ends an entry its source cancelled while it waited (engine.unsent)
CANCELLER_ID = StrategyId("PAPER-unsent")  # its order ID tag is no contract's (lower case)
CANCELLER: Strategy | None = None  # the run's strategy that gives those commands and no other

# rc7's Binance loader gives every USD-M perpetual these margin rates (probe 2026-11-11; upstream
# nautechsystems/nautilus_trader#5531, open); neither the Sandbox's config nor rc7's Python cache can replace
# them. Nautilus locks notional x rate / leverage, Binance notional / leverage:
# the Sandbox's leverage is --leverage x this rate, and a loaded contract with other rates stops the run
# (TERMS_CHANGED; docs/plans/r1-2d-leverage-terms-20261111.zh.md).
LOADER_MARGIN = Decimal("0.1")


Answer = tuple[str | None, list[str] | None]  # an entry's (engine.paper_terms.entries)


def loaded(market: dict, instrument, held: Iterable[Any] | None = None) -> list[str]:
    """The differences of the loaded instrument (None: the loader gave none) from the market's terms and the rates its
    leverage is set from. A resumed run (`held`: its open orders on the contract) goes on with a finer tick (still_sendable), which
    `market` then holds: its entries trade on it (`entries`). A smaller minimum notional ends it, as nothing shows a comparison with
    the replay that an entry went out below the market's. An order of it off the loaded tick is a difference: the tick
    became coarser again while it was paused."""
    if instrument is None:
        return ["the loader gave no instrument"]
    terms = loaded_terms(instrument)
    if held is not None and still_sendable(market, terms) and Decimal(market["min_notional"]) == Decimal(str(terms["min_notional"])):
        changed = [f"price_increment: {order.client_order_id} at {price}, exchange {terms['price_increment']}" for order in held
                   for name in ("price", "trigger_price") if (price := getattr(order, name, None)) is not None
                   and Decimal(str(price)) % Decimal(str(terms["price_increment"]))]
        market.update({name: str(value) for name, value in terms.items()})
    else:
        changed = terms_changed(market, terms)
    return changed + [f"{name}: {rate}, leverage set from {LOADER_MARGIN}" for name, rate in
                      (("margin_init", instrument.margin_init), ("margin_maint", instrument.margin_maint))
                      if Decimal(str(rate)) != LOADER_MARGIN]


def entries(market_terms: dict, instrument_ids: list[str], proxy_url: str | None) -> list[Answer]:
    """For each of `instrument_ids`, of one read of Binance's contracts now (engine.klines.contracts): why the contract
    takes no entry (engine.contract_terms.venue_inactive) or None, and the differences of its terms from those this start
    loaded (`market_terms`, by symbol: the market's, or what `loaded` put there), [] when it takes none; terms an answer does not give are one too. With both, the
    differences cost the entry alone; without the first they end the run. When the read failed: why, and None."""
    try:
        rows = klines.contracts(proxy_url)
    except Exception as exc:  # the network, or an answer without its contracts
        return [(f"Binance's terms were not read ({type(exc).__name__}: {exc})", None)] * len(instrument_ids)
    return [_entry(market_terms, rows, instrument_id) for instrument_id in instrument_ids]


def _entry(market_terms: dict, rows: list[dict], instrument_id: str) -> Answer:
    try:
        row = klines.contract(rows, instrument_id)
        inactive = venue_inactive(row)
        if inactive or scheduled_ms(row) is not None:
            return inactive or SCHEDULED, []
        market, terms = market_terms[klines.symbol(instrument_id)], venue_terms(row)
        changed = terms_changed(market, terms, "loaded")
        return f"Binance changed the contract's terms ({'; '.join(changed)})" if changed and still_sendable(market, terms) else None, changed
    except Exception as exc:  # an answer without the contract, its fields or filters
        return None, [f"Binance's answer does not give the terms ({type(exc).__name__}: {exc})"]


def finer(instruments: Iterable[Any], rows: list[dict]) -> list:
    """Of the loaded `instruments`, those Binance's contract `rows` now give a finer tick, on it: the Sandbox fills no order at a
    price off its tick. Each keeps the decimals it was loaded with, on which the run's bars come: the Sandbox drops a bar with
    others. A tick of more decimals is thus that of the last one, to which the run's prices are rounded."""
    row_of, found = rows_by_instrument(rows), []
    for instrument in instruments:
        row = row_of(str(instrument.id)) if instrument else None
        if row is None or row.get("status") != "TRADING":  # a delisted one is the settlement's
            continue
        with suppress(LookupError, TypeError, ArithmeticError):  # an answer without its terms: the next entry's own read says so
            places, was = instrument.price_precision, instrument.price_increment.as_decimal()
            tick = max(Decimal(venue_terms(row)["price_increment"]), Decimal(1).scaleb(-places))
            if tick < was and not was % tick:
                found.append(type(instrument).from_dict(instrument.to_dict() | {"price_increment": f"{tick:.{places}f}"}))
    return found


@dataclass
class Reading:
    """An entry's terms read: what the reader thread holds of it, never the order or its source (Nautilus objects
    are dropped on the node's thread only)."""
    instrument_id: str
    inactive: str | None = None  # why the entry alone is not sent, or why the read failed, once it is done (entries)
    changed: list[str] | None = None  # the read's differences once it is done; None when it failed
    done: threading.Event = field(default_factory=threading.Event)


@dataclass
class Entry:
    instrument_id: str
    order: Any
    send: Callable[[], Any]  # the order rules' submit, bound to the order
    end: Callable[[bool], Any]  # the native end of the unsent order (engine.unsent), given whether its source cancelled it
    withheld: dict | None = None  # what already kept it back when it was submitted: its record's fields (_given_up)
    canceled: bool = False  # the source cancelled it while it waited
    answer: bool = False  # its source submitted it as a pause ended another (release)
    reading: Reading = field(init=False)

    def __post_init__(self) -> None:
        self.reading = Reading(self.instrument_id)


SCHEDULED = "Binance has scheduled the contract's delisting"  # it left the pool (engine.membership.Membership.listed)
QUEUE: list[Entry] = []
Read = Callable[[list[str]], list[Answer]]  # `entries` with the market's terms bound
PENDING: list[tuple[Read, Reading]] = []  # reads not begun, in the order their entries came
WAKE = threading.Condition()
READER: threading.Thread | None = None


def queue(read: Read, instrument_id: str, order, send: Callable[[], Any], end: Callable[[bool], Any],
          withheld: dict | None = None) -> None:
    """Queue an entry for its read (`read` never raises). One thread reads for every entry: the entries queued while a
    read runs share the next one, begun after they were queued, so a bar's entries cost one or two exchangeInfo
    answers (#4266). One `withheld` as it is submitted needs no read: it is not sent."""
    global READER
    item = Entry(instrument_id, order, send, end, withheld)
    QUEUE.append(item)
    if withheld:
        item.reading.changed = []
        item.reading.done.set()
        return
    with WAKE:
        PENDING.append((read, item.reading))
        if READER is None or not READER.is_alive():
            READER = threading.Thread(target=_read_pending, name="paper-terms", daemon=True)
            READER.start()
        WAKE.notify()


def _read_pending() -> None:
    while True:
        with WAKE:
            while not PENDING:
                WAKE.wait()
            batch = PENDING[:]
            PENDING.clear()
        try:
            for read in dict.fromkeys(read for read, _ in batch):  # one read per binding, in the order they came
                readings = [reading for bound, reading in batch if bound is read]
                answers = read([reading.instrument_id for reading in readings])
                for reading, (inactive, changed) in zip(readings, answers, strict=True):
                    reading.inactive, reading.changed = inactive, changed
                    reading.done.set()
        finally:  # a read that raised ends its entries unread (release); the next queue starts another thread
            for _, reading in batch:
                reading.done.set()


def cancel(instrument_id: str, match: Callable[[Any], bool]) -> set:
    """The source of `instrument_id` cancels its waiting entries whose order matches; their client order IDs."""
    found = [item for item in QUEUE if item.instrument_id == instrument_id and match(item.order)]
    for item in found:
        item.canceled = True
    return {item.order.client_order_id for item in found}


def release(record: Callable[..., None], stop: Callable[[str], None], *, stopping: bool, pausing: bool = False, final: bool = False,
            missing: Callable[[], list[str]] = list, waits: bool = False, unheard: str | None = None) -> None:
    """On the node's thread, the entries queued by now whose read is done (every one when `final`), in order: on terms the run
    cannot go on with the entry is refused and the run stops (TERMS_CHANGED); while the run is stopping it is not sent, and a pause (`pausing`), which saves the
    source's state for its resume, ends it natively too (#6839), but not one submitted in answer to that end, which could go on without end; one the run gives up
    while it goes on (`_given_up`) ends natively after its record, so its source knows; else it is sent. One its source
    cancelled is ended natively instead of any of these, after the record of what withheld it when it was submitted. While the
    start's first data is not complete (`waits`) none is sent, so the first that would be, and those behind it, stay."""
    absent = cache(missing)  # read once a call
    queued = len(QUEUE)  # one its source submits as another ends waits for the next call: it may do so each time
    while QUEUE and (final or queued > 0 and QUEUE[0].reading.done.is_set()):
        if waits and not (final or stopping or QUEUE[0].canceled or QUEUE[0].withheld):
            return
        item, queued = QUEUE.pop(0), queued - 1
        fields = {"instrument_id": item.instrument_id, "client_order_id": str(item.order.client_order_id)}
        if changed := item.reading.changed if item.reading.inactive is None else None:
            record("refusal", code="TERMS_CHANGED", changed=changed, **fields)
            stop("TERMS_CHANGED")
            stopping = True
        why = item.withheld or (None if item.canceled or stopping else _given_up(item, absent, unheard))
        if why:
            record("entry_not_sent", **why, **fields)
        if item.canceled:
            item.end(True)
        elif stopping:
            if not why and not changed:
                record("entry_not_sent", reason="the run is stopping", **fields)
            if pausing and not item.answer:
                waiting = len(QUEUE)
                item.end(False)
                for answer in QUEUE[waiting:]:
                    answer.answer = True
                    answer.reading.done.set()  # it is not sent, so the pause waits for no read
        elif why:
            item.end(False)  # its source hears OrderCanceled, and may submit another
        else:
            item.send()


def _given_up(item: Entry, absent: Callable[[], list[str]], unheard: str | None) -> dict | None:
    """Why the run does not send the entry though it goes on, as its record's fields, or None: what withheld it when it was
    submitted (`queue`); a scheduled delisting its read or since then the runner's shows (PAPER_NOT_A_MEMBER); a failed read
    (PAPER_TERMS_UNREAD); a contract that takes no entry (PAPER_INSTRUMENT), or whose terms changed (TERMS_CHANGED); contracts
    of which nothing came since the start (PAPER_FIRST_DATA_MISSING, `unheard`); a longer kline missing now (PAPER_KLINE_MISSING, `absent`)."""
    inactive, unread = item.reading.inactive, item.reading.changed is None
    if item.withheld:
        return item.withheld
    if inactive == SCHEDULED or (unread or item.reading.changed or not inactive) and scheduled(item.instrument_id):
        return {"code": "PAPER_NOT_A_MEMBER", "reason": SCHEDULED, "ts_ns": item.order.ts_init}  # when the source decided it
    if unread:
        return {"code": "PAPER_TERMS_UNREAD", "reason": inactive or "the terms read failed"}
    if inactive:
        return {"code": "TERMS_CHANGED" if item.reading.changed else "PAPER_INSTRUMENT", "reason": inactive}
    if unheard:
        return {"code": "PAPER_FIRST_DATA_MISSING", "reason": unheard}
    return kline_missing(absent())


def kline_missing(found: list[str]) -> dict | None:
    return {"code": "PAPER_KLINE_MISSING", "reason": f"not come: {', '.join(found)}"} if found else None


def add_gate(node) -> None:
    """What ends a cancelled entry natively (engine.unsent), on the run's node."""
    global CANCELLER
    CANCELLER = Strategy(source_config(CANCELLER_ID))  # type: ignore[call-arg]
    node.add_strategy(CANCELLER)
    node.add_exec_algorithm(ExecutionAlgorithm(ExecutionAlgorithmConfig(exec_algorithm_id=ENTRY_GATE)))


class Waiting(unsent.Waiting):
    """An entry waits in QUEUE; nothing more happens on a cancel the order rules refuse."""

    _paper_instrument_id: str
    _paper_entry_terms: Any
    _paper_missing: Callable[[int], list[str]]  # engine.paper_klines.missing
    _runner_orders_allowed: Any
    _runner_submit_held: Any

    def _paper_wait(self, order, *args, withheld: dict | None = None) -> None:
        """Queue an entry, one the run does not send (`withheld`, or a longer kline missing) to be ended out of the source's own call. Its order rules run again when it is sent or ended, a GTD order's lead counted from now,
        when the source submits it, as a replay counts it (engine.order_rules rule 5)."""
        submitted_ns = strategy_ns(self)
        withheld = withheld or kline_missing(self._paper_missing(submitted_ns))
        queue(self._paper_entry_terms, self._paper_instrument_id, order,
              lambda: self._runner_submit_held(submitted_ns, order, *args),
              lambda canceled: self._paper_end(canceled, not withheld, submitted_ns, order, *args), withheld)

    def _paper_end(self, canceled, due, submitted_ns, order, position_id, client_id, params) -> None:
        """End an entry its source `canceled` or the run gave up. An unsent order its source cancelled keeps the order rules too, as in a replay, which checks it before
        its cancel. The source's cancel passed the recovery's gate when it was made, so its end does not meet the
        gate again (unsent.Waiting._unsent_check). One given up, or never `due` to be sent, had them when it was submitted.
        Past the contract's delisting no order is ended: the audit takes no order event there, and none can enter it again."""
        if native_cache(self).order(order.client_order_id) is not None:  # an order the source submitted before
            if canceled:
                super(unsent.Waiting, self).cancel_order(order.client_order_id, None, None)  # type: ignore[misc]
        elif not passed(self._paper_instrument_id, time.time_ns()) and (
                not (canceled and due) or self._runner_orders_allowed(order, position_id, client_id, params, submitted_ns)):
            assert CANCELLER is not None  # add_gate's
            unsent.cancel(CANCELLER, order, ENTRY_GATE)

    def _unsent_held(self) -> list[tuple[Any, bool]]:
        return [(item.order, item.instrument_id == self._paper_instrument_id) for item in QUEUE]

    def _unsent_cancel(self, match: Callable[[Any], bool]) -> set:
        return cancel(self._paper_instrument_id, match)

    def _unsent_holds(self, instrument_id) -> bool:
        return str(instrument_id) == self._paper_instrument_id
