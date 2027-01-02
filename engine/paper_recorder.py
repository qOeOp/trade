"""The Paper recorder: journals the live data and the account and runs the stop sequence on the node's own thread;
and the runner's watcher of the STOP file, the duration and the runtime failures."""

from __future__ import annotations

from collections.abc import Callable
import functools
import time
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any, cast

from nautilus_trader.common import DataActor, SocketState
from nautilus_trader.model import BarType, ClientId, Currency, InstrumentId, Money, Price, Venue

from engine import boundary, delisting, paper_klines, paper_terms, settlement, strategy as strategy_runtime, warmup_venue
from engine import paper_checkpoint as checkpoint, protection
from engine.order_rules import OrderRules, unclosed
from engine.realtime import RENEW_AFTER_SECONDS, RENEW_SECONDS
from engine.paper_redis import CacheUnavailable
from engine.paper_session import in_flight, unrestorable
from engine.cadence import Cadence
from engine.config import ACCOUNT_CONTRACT, MINUTE_NS
from engine import paper_journal
from engine.paper_source import Holder, release_before
from engine.warmup import MILLISECOND_NS

VENUE = ACCOUNT_CONTRACT["venue"]
STOP_CANCEL_SECONDS = 10
STOP_LEAD_NS = 10**9  # a pause stops no node this shortly before a minute's close (Recorder._arriving)


def bar_gap(previous_ns: int | None, ts_event: int) -> int:
    """engine.paper_recorder.bar_gap: the one-minute bars missing between two consecutive bars' close stamps."""
    if previous_ns is None:
        return 0
    return max(0, (ts_event - previous_ns) // MINUTE_NS - 1)


def signed(position) -> Decimal:
    """A position's exact signed quantity (crosscheck.run_journal.signed_quantity): the native signed_qty is a float, which
    a position built from 0.1 and 0.2 holds as 0.30000000000000004 (#5171)."""
    return position.quantity.as_decimal() * (1 if position.side.name == "LONG" else -1)


def watch(args, started_ns: int) -> None:
    """The runner's watcher, every second until the stop: the STOP file, the set duration (counted from the run's
    start, which a resumed runner keeps) and the strategy's runtime failures."""
    deadline = None if args.duration_seconds is None else started_ns + args.duration_seconds * 10**9
    written = 0
    while not paper_journal.STOP.is_set():
        if (args.output / "STOP").exists():
            paper_journal.request_stop("STOP_FILE")
        elif deadline is not None and time.time_ns() >= deadline:
            paper_journal.request_stop("DURATION")
        total = sum(receipt["count"] for receipt in strategy_runtime.FAILURES)
        if total != written:
            paper_journal.disk(strategy_runtime.write_failures)
            written = total
        paper_journal.STOP.wait(1)


RECORDER_FAILED = "PAPER_RECORDER_FAILED"
STRATEGY_FAILED = "PAPER_STRATEGY_FAILED"  # an exception in the source, which stops a Live run too (the owner, 2027-01-02)


def guarded(callback):
    """A data or timer callback of the recorder whose own exception leaves a receipt and stops the run: Nautilus would log
    it and go on, and the journal, the checkpoint or the stop itself would be missing unseen (#6934). Nothing is raised on: an
    exception out of a timer callback has ended rc7's dispatch for good (finding 20261114-34). One out of on_start ends the run
    as it is; none of a source's callbacks reaches here (engine.paper_source.release_before)."""
    @functools.wraps(callback)
    def call(self, *args):
        try:
            callback(self, *args)
        except Exception as exc:
            strategy_runtime.execution_failure(f"recorder:{callback.__name__}", exc, self)
            stopping = paper_journal.STOP.is_set()
            paper_journal.request_stop(RECORDER_FAILED)
            if stopping and callback.__name__ == "on_stop_timer":
                self._stop_failed()
    return call


@dataclass
class RecorderConfig:
    instrument_ids: list
    terms: dict  # instrument ID -> the market's terms at the run's market day (paper start's inputs/terms.json); the entries' read holds the same dicts


class Recorder(DataActor):
    """Journals the live data and account; runs the stop sequence on the node's own thread."""

    def __init__(self, config: RecorderConfig):
        super().__init__(None)
        self.instrument_ids = [InstrumentId.from_str(value) for value in config.instrument_ids]
        self.terms = config.terms
        self.last_bar: dict[str, int] = {}
        self.marks: dict[str, tuple[int, Price]] = {}
        self.settling: dict[str, tuple[int, Price]] = {}  # the last MARK at or before each contract's next settlement
        self.cadence: dict[str, Cadence] = {}
        self.awaited: set[str] = set()  # contracts without a mark price or a minute since T (engine.paper_klines.first_data)
        self.awaited_told = False
        self.minute: int | None = None
        # The clock runs on before the next minute's bar, and a closing stop's next fill, arrives: Live's margin.
        self.gaps = protection.Gaps(bar_delay_ns=protection.LIVE_DETECTION_NS)  # position ID -> since when it exceeded its resting stops (engine.protection)
        self.stopping_since: float | None = None
        self.handle = None
        self.checked_account = False
        self.sockets: dict[tuple[str, str], float | None] = {}  # (client, endpoint) -> connected since; None: down
        self.delisting: delisting.Poll | None = None  # Binance's contract rows, bound to the run's proxy (build_node)
        self.settlements: settlement.Settlements | None = None  # of the contracts Binance delists (build_node)
        self.hand: Callable[[Any], None] = lambda instrument: None  # a contract on its finer tick, to the Sandbox (build_node)

    def on_start(self):
        self.subscribe_socket_state()  # at once: rc7 hands on the startup's events, the first connections among them
        self.clock.set_timer("paper-stop", timedelta(seconds=1), callback=self.on_stop_timer)
        self._check_terms()
        session = paper_journal.SESSION
        session.cache = self.cache
        session.restore_recorder(self)
        self.awaited = set() if session.held else {str(iid) for iid in self.instrument_ids}
        session.start(self.start_subscriptions)

    def start_subscriptions(self):
        for iid in self.instrument_ids:
            self.subscribe_bars(BarType.from_str(f"{iid}-1-MINUTE-LAST-EXTERNAL"))
            self.subscribe_mark_prices(iid)
            self.subscribe_funding_rates(iid)
            self.subscribe_instrument_status(iid)
            for subscribe in (self.subscribe_instrument, self.subscribe_trades):  # none comes but a settlement's
                subscribe(iid, client_id=settlement.CLIENT)
        if paper_journal.SESSION.held:  # no warm-up asks again for it (engine.warmup_venue.WarmupActor)
            for index, (from_t, _) in enumerate(warmup_venue.AGAIN):
                self.clock.set_time_alert_ns(f"paper-again-{index}", time.time_ns() + from_t + MINUTE_NS, functools.partial(self.ask_again, index))

    @guarded
    def ask_again(self, index: int, _event=None) -> None:
        for iid in map(str, self.instrument_ids):
            warmup_venue.ask_again(self, iid, [warmup_venue.warmup.bar_type(iid, "1-MINUTE")], index)

    @guarded
    @paper_journal.mutation
    def on_socket_state(self, event):
        paper_journal.journal("socket", endpoint=event.endpoint, state=str(event.state), ts_event=event.ts_event)
        connected = event.state == SocketState.CONNECTED
        self.sockets[str(event.client_id), event.endpoint] = time.monotonic() if connected else None

    def _renew(self) -> None:
        """Reconnect a socket Binance would soon cut for its age, in the middle of a minute, as Live does
        (engine.live_connection.renew): an outage over a minute's last MARK leaves an open position valued at an earlier
        one, and its comparison `diverged` (#6605). One at a time, none while another is down. Positions do not matter to
        it: orders here match bars, which come at a minute's end."""
        if None in self.sockets.values() or time.gmtime().tm_sec not in RENEW_SECONDS:
            return
        old = [key for key, since in self.sockets.items() if time.monotonic() - cast(float, since) >= RENEW_AFTER_SECONDS]
        if old:
            self.sockets[old[0]] = None  # until it is back
            self.reconnect_socket(ClientId(old[0][0]), old[0][1])

    @guarded
    @paper_journal.mutation
    def on_instrument_status(self, status):
        release_before(status)
        paper_journal.journal("instrument_status", instrument_id=str(status.instrument_id), status=repr(status))

    @guarded
    @paper_journal.mutation
    def on_bar(self, bar):
        release_before(bar)
        iid = str(bar.bar_type.instrument_id)
        missing = bar_gap(self.last_bar.get(iid), bar.ts_event)
        if missing:
            paper_journal.market("data_gap", instrument_id=iid, missing_bars=missing, after_ts=self.last_bar[iid],
                    before_ts=bar.ts_event)
        self.last_bar[iid] = bar.ts_event
        paper_journal.MARKET.bar(bar)
        if not self.checked_account:
            self._check_account()

    @guarded
    @paper_journal.mutation
    def on_mark_price(self, update):
        release_before(update)
        minute = update.ts_event // MINUTE_NS
        if self.minute is None or minute > self.minute:
            if self.minute is not None:
                self._snapshot()  # at the minute's own marks: this one belongs to the next minute
            self.minute = minute
        iid = str(update.instrument_id)
        self.marks[iid] = (update.ts_event, update.value)
        due = self.cadence[iid].next_funding_ns if iid in self.cadence else None
        if due is None or update.ts_event <= due:
            self.settling[iid] = (update.ts_event, update.value)

    @guarded
    @paper_journal.mutation
    def on_funding_rate(self, update):
        release_before(update)
        iid = str(update.instrument_id)
        passed = self.cadence.setdefault(iid, Cadence()).funding(update)
        if not passed:
            return
        positions = [{"position_id": str(position.id), "signed_qty": str(signed(position))}
                     for position in self.cache.positions_open(instrument_id=update.instrument_id)]
        # A replay settles at the MARK at or before the settlement, not the one a feed gap's reconnect brings (#5171).
        mark = self.settling.get(iid)
        mark = mark if mark is not None and mark[0] <= passed[0].ts_event else None
        for settled in passed:
            record = {"instrument_id": iid, "settlement_ns": settled.ts_event, "stream_rate": str(settled.rate),
                      "mark": str(mark[1]) if mark else None, "mark_ts": mark[0] if mark else None,
                      "positions": positions}
            paper_journal.market("funding_settlement", **record)

    def _check_terms(self) -> None:
        """TERMS_CHANGED: each loaded contract has the market's terms, or a resumed run a finer tick (which
        then is its entries' too), and the rates its leverage is set from."""
        for iid in self.instrument_ids:
            changed = paper_terms.loaded(self.terms[str(iid)], self.cache.instrument(iid), self.cache.orders_open(instrument_id=iid) if paper_journal.SESSION.saved else None)
            if changed:
                paper_journal.journal("refusal", code="TERMS_CHANGED", instrument_id=str(iid), changed=changed)
                paper_journal.request_stop("TERMS_CHANGED")

    def _check_account(self) -> None:
        account = self.cache.account_for_venue(Venue(VENUE))
        if account is None:
            return
        self.checked_account = True
        if "SANDBOX" not in str(account.id):
            paper_journal.journal("refusal", code="PAPER_EXEC_CLIENT_NOT_SANDBOX", account_id=str(account.id))
            paper_journal.request_stop("PAPER_EXEC_CLIENT_NOT_SANDBOX")

    def _snapshot(self) -> None:
        account = self.cache.account_for_venue(Venue(VENUE))
        usdt = Currency.from_str(ACCOUNT_CONTRACT["base_currency"])
        positions = []
        for position in self.cache.positions_open():
            mark = self.marks.get(str(position.instrument_id))
            positions.append({
                "position_id": str(position.id), "instrument_id": str(position.instrument_id),
                "signed_qty": str(signed(position)), "avg_px_open": str(position.avg_px_open),
                "mark": str(mark[1]) if mark else None,
                "unrealized_pnl": str(position.unrealized_pnl(mark[1])) if mark else None,
                "realized_pnl": str(position.realized_pnl)})
        orders = [{"client_order_id": str(order.client_order_id), "instrument_id": str(order.instrument_id),
                   "side": str(order.side), "type": str(order.order_type), "quantity": str(order.quantity),
                   "price": str(getattr(order, "price", None)), "trigger_price": str(getattr(order, "trigger_price", None)),
                   "reduce_only": order.is_reduce_only}
                  for order in self.cache.orders_open()]
        unrealized = [item["unrealized_pnl"] for item in positions]
        totals = {"minute_ns": (self.minute or 0) * MINUTE_NS,
                  "balance_total": str(account.balance_total(usdt)) if account else None,
                  "balance_free": str(account.balance_free(usdt)) if account else None,
                  "unrealized_pnl": None if None in unrealized else str(sum(
                      (Money.from_str(value).as_decimal() for value in unrealized if value is not None), Decimal(0)))}
        # The journal keeps the account totals; the positions and orders behind them are already journalled
        # as events, and state.json carries them for the live view.
        paper_journal.journal("snapshot", **totals)
        if paper_journal.JOURNAL is not None:
            paper_journal.JOURNAL.state({**totals, "positions": positions, "orders": orders})

    def _protection(self) -> None:
        """engine.protection on the native cache, every tick: a position its resting stops do not cover for longer
        than the allowance is journalled once per gap."""
        uncovered, filled = {}, {}
        for position in self.cache.positions_open():
            if str(position.instrument_id) in paper_journal.SESSION.ended - paper_journal.SESSION.paused:
                continue  # delisted: no order protects it any more
            held, orders = signed(position), protection.of_position(self.cache, position)
            stops = protection.stop_quantity(held, orders)
            if stops < abs(held):
                uncovered[str(position.id)] = (position, held, stops)
                filled[str(position.id)] = protection.filling(held, orders)
        for key in self.gaps.update(self.clock.timestamp_ns(), filled):
            position, held, stops = uncovered[key]
            paper_journal.journal("protection_gap", position_id=key, instrument_id=str(position.instrument_id),
                                  position=str(held), stop_quantity=str(stops), since_ns=self.gaps.since[key])

    def _settling(self) -> bool:
        return self.settlements is not None and self.settlements.busy

    @guarded
    def on_trade(self, trade):
        cast(settlement.Settlements, self.settlements).heard(str(trade.instrument_id), trade.ts_event, self.cache)

    def _delisted(self, found: dict[str, int]) -> None:
        """Binance delisted these contracts at these times: their open orders end, their sources send no more
        (engine.paper_source) and no kline or funding settlement of them is waited for."""
        session = paper_journal.SESSION
        session.ended, session.paused = session.ended | found.keys(), session.paused - found.keys()
        for iid, stopped_ns in found.items():
            self._cancel(iid)
            paper_journal.journal("delisted", instrument_id=iid, termination_ns=stopped_ns)
            for cadences in (self.cadence, *(getattr(source, "_paper_cadence", {}) for source in
                                             strategy_runtime.STRATEGIES.values())):
                if iid in cadences:
                    cadences[iid].end(stopped_ns)

    def _arriving(self, now: int) -> bool:
        """Whether a minute's bars may come in the moment the node takes to stop, which a pause waits out: rc7 looks at the
        stop every 100 ms and dispatches on until then, so a bar would stay held (engine.paper_source._hold) and refuse the
        final cut (#6637). True from STOP_LEAD_NS before a close until every contract that had the bar and a MARK of the
        minute before has this one's, and one that settles at the close its next settlement: Binance's first MARK after the
        hour still names the old one. A contract whose feed stalled earlier is not waited for."""
        session, close = paper_journal.SESSION, now // MINUTE_NS * MINUTE_NS
        if now + STOP_LEAD_NS >= close + MINUTE_NS:
            return True
        for iid in map(str, self.instrument_ids):
            bar = max(self.last_bar.get(iid, 0) + MILLISECOND_NS, session.warm_at)
            mark = self.marks.get(iid, (0, None))[0] // MINUTE_NS * MINUTE_NS
            settles = self.cadence[iid].next_funding_ns if iid in self.cadence else None
            if iid not in session.ended and (close - MINUTE_NS in (bar, mark) or settles == close):
                return True
        return False

    @guarded
    def on_stop_timer(self, _event):
        session = paper_journal.SESSION
        paper_journal.record_kline_events()
        paper_journal.flush()
        self._protection()
        if not paper_journal.STOP.is_set():
            try:
                session.backend.health()
            except CacheUnavailable as exc:
                # The cache holds the checkpoint's originals and the native writes; a run which trades on without it
                # cannot be recovered and says nothing about it (finding 20261114-34). It stops like a refused one.
                paper_journal.journal("refusal", code="PAPER_CACHE_UNAVAILABLE", reason=str(exc))
                paper_journal.request_stop("PAPER_CACHE_UNAVAILABLE")
                return  # the next tick runs the stop sequence
        if not session.ready and not paper_journal.STOP.is_set() and (
                session.refused or time.monotonic() >= session.restore_deadline):
            # A refusal by the disk stops the run as the journal's failure (paper_journal.disk), not out of the timer.
            paper_journal.disk(lambda: checkpoint.dirty(session.backend.output))
            # Latched, so a start that completes after the deadline starts nothing (Session.maybe_begin).
            session.refused = session.refused or "native initialization did not complete"
            paper_journal.journal("refusal", code="PAPER_RECOVERY_UNAVAILABLE", reason=session.refused)
            paper_journal.request_stop("PAPER_RECOVERY_UNAVAILABLE")
        found = strategy_runtime.breaches()
        if found is not None and not paper_journal.STOP.is_set():
            code, subscriptions = found
            paper_journal.journal("refusal", code=code, subscriptions=subscriptions)
            paper_journal.request_stop(code)
            return  # the next tick runs the stop sequence
        if strategy_runtime.FAILURES and not paper_journal.STOP.is_set():
            first = strategy_runtime.FAILURES[0]["stage"]  # the fill model is the runner's own (engine.fill)
            paper_journal.request_stop(RECORDER_FAILED if first == "fill_model" else STRATEGY_FAILED)
            return  # as above; no entry that waits for its terms is sent any more
        waits, unheard = paper_klines.first_data(self, time.time_ns())
        if paper_terms.QUEUE:  # a callback of the run: it sends orders (Session.callback), unless refused (Session.submitted)
            with session.callback():
                paper_terms.release(paper_journal.journal, paper_journal.request_stop,
                                    stopping=paper_journal.STOP.is_set() or bool(session.refused),
                                    pausing=session.supported and session.ready and paper_journal.pausing(),
                                    missing=lambda: paper_klines.missing(time.time_ns()), waits=waits, unheard=unheard)
        if self.delisting and self.settlements and session.ready and not paper_journal.STOP.is_set():
            rows = self.delisting.tick(lambda source, status: source._paper_status(status), self.settlements.every())
            if rows is not None:
                paper_klines.listed(rows, time.time_ns())
                for instrument in paper_terms.finer(map(self.cache.instrument, self.instrument_ids), rows):
                    self.hand(instrument)
                self._delisted(self.settlements.observe(rows))
            self.settlements.tick(self, self._cancel)
        elif self._settling():
            cast(settlement.Settlements, self.settlements).tick(self, self._cancel)
        if session.held and session.ready and not paper_journal.STOP.is_set() and not self.cache.positions_open():
            # The held run's positions are closed: it ends (engine.paper_session, held).
            paper_journal.request_stop("HELD_FLAT")
            return  # the next tick runs the stop sequence, which cancels what is left
        if not paper_journal.STOP.is_set():
            self._renew()
            if not self._settling():
                session.try_cut(self.cache)
            return
        open_orders = self.cache.orders_open()
        if self.stopping_since is None:
            self._begin_stop()
            return
        if session.holding and not session.supported and not self.cache.positions_open():
            # The held pause's last position closed while it waited for the orders in flight: nothing is left to hold
            # and its cut needs an open position, so it cancels what is left and ends as a flat stop does.
            session.holding = False
            self._cancel_all()
            return
        # A pause keeps the working orders but waits for those in flight: Sandbox `stop()` refuses the commands still
        # queued, and a checkpoint cannot hold an order the venue has not answered (engine.paper_session.unrestorable).
        # It also waits for the kline of a declared period whose bucket has ended, and for what engine.boundary holds:
        # the final cut cannot be published before they reached the source (engine.paper_session.Session.due); and for the
        # bars of a minute that closes now (_arriving).
        pending = (any(strategy._paper_held or boundary.pending(strategy)
                       for strategy in strategy_runtime.STRATEGIES.values())
                   or bool(paper_terms.QUEUE) or self._settling() or any(in_flight(order) for order in unclosed(self.cache, {}))
                   or bool(session.ready and (session.due(self.cache, now := time.time_ns()) or self._arriving(now)))
                   ) if paper_journal.pausing() else open_orders or self._settling()
        if self.handle is None or pending and time.monotonic() - self.stopping_since < STOP_CANCEL_SECONDS:
            return
        if paper_journal.pausing():
            session.before_stop(self.cache)
        paper_terms.release(paper_journal.journal, paper_journal.request_stop, stopping=True, final=True)
        paper_journal.journal("stopping", open_orders=len(open_orders))
        self.handle.stop()
        self.handle = None

    def _begin_stop(self) -> None:
        session, self.stopping_since = paper_journal.SESSION, time.monotonic()
        # A source without the protocol is held only with a position whose working orders a checkpoint can
        # hold (in flight ones are waited for); otherwise it cancels and ends as before.
        session.holding = bool(self.cache.positions_open()) and not any(
            unrestorable(order) and not in_flight(order) for order in unclosed(self.cache, {}))
        reason = paper_journal.STOP_REASON[0] if paper_journal.STOP_REASON else None
        paper_journal.journal("stop_requested", reason=reason, open_orders=len(self.cache.orders_open()))
        if not paper_journal.pausing():
            self._cancel_all()

    def _stop_failed(self) -> None:
        """A tick of the stop sequence raised (`guarded`). The stop begins all the same, and a later tick goes on with it; while
        every tick fails, nothing else would stop the node, so it stops once the cancels have had their time."""
        if self.stopping_since is None:
            try:
                self._begin_stop()
            except Exception as exc:
                strategy_runtime.execution_failure("recorder:begin_stop", exc, self)
        elif self.handle is not None and time.monotonic() - self.stopping_since >= STOP_CANCEL_SECONDS:
            self.handle.stop()
            self.handle = None

    def _cancel_all(self) -> None:
        for iid in strategy_runtime.STRATEGIES:
            self._cancel(iid)

    @staticmethod
    def _cancel(iid: str) -> None:
        """The runner's own cancel, past the gate on the source's commands (Session.command): a STOP cancels even
        after a refused back-fill whose refusal has not been journalled yet. A held run's holder is the runner's own
        strategy, without that gate."""
        strategy = strategy_runtime.STRATEGIES[iid]
        if isinstance(strategy, Holder):
            strategy.cancel_all_orders(InstrumentId.from_str(iid))
        else:
            OrderRules.cancel_all_orders(cast(Any, strategy), InstrumentId.from_str(iid))

