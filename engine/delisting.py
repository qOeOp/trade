"""Paper and Live: the PRE_CLOSE status of a perpetual Binance has scheduled for delisting, which a replay's lifecycle
bundle gives (engine.load, lifecycle episodes) and the pinned Nautilus's Binance adapter never sends (#4093).

Binance keeps such a perpetual at TRADING until it settles and sets its deliveryDate to the delisting time. The
adapter of 2.0.0rc7 maps only PRE_DELIVERING and PRE_SETTLE to PRE_CLOSE (SETTLING to CLOSE), so a source heard
nothing before the settlement. From 2.0.0rc10 (nautechsystems/nautilus_trader#5691, common/status.rs
`futures_symbol_status`) the adapter maps a TRADING perpetual whose deliveryDate is in [1, 2100-12-25 08:00 UTC) to
PRE_CLOSE and replays the cached status to a later subscriber. This module does the same from the exchangeInfo rows
the runner reads: each source that subscribed to a contract's status gets one native InstrumentStatus PRE_CLOSE for
it, once per process, with no is_trading, as the replay's (market.notices). In Live the adapter still
sends the CLOSE at SETTLING; in Paper its status read is off, as a CLOSE makes the Sandbox refuse the order that closes the
position (engine.settlement), and this module hands the CLOSE too. The upgrade to an adapter
with #5691 deletes announce's PRE_CLOSE, or the source hears it twice; the Polls and what ends membership stay.

The same reads end the contract's membership (engine.membership.Membership.listed), before the source hears.

What differs from a replay, by construction: the replay stamps PRE_CLOSE at the first official notice's publication;
here it comes when a read first shows the deliveryDate (every POLL_SECONDS; in Live also at its account reads,
engine.live_connection.contract), and its stamp is that moment. A restarted process hands it again.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress
from datetime import UTC, datetime
import time
from typing import Any

from nautilus_trader.model import InstrumentId, InstrumentStatus, MarketStatusAction

from engine import klines, strategy as strategy_runtime, warmup_venue

# Binance's deliveryDate of a perpetual with no delivery scheduled is this instant or later (2100-12-25 08:00 UTC).
UNSCHEDULED_MS = 4_133_404_800_000
PERPETUALS = frozenset({"PERPETUAL", "TRADIFI_PERPETUAL"})
# Between two reads of exchangeInfo (weight 1 of an IP's 2 400 a minute): a contract falls fastest in the minutes after its
# delisting notice (docs/plans/delisting-notice-lag-20261227.zh.md).
POLL_SECONDS = 30
UNREAD_SECONDS = 600  # reads that fail this long are told (Poll)


def scheduled_ms(row: Any) -> int | None:
    """The delisting time (ms) of an exchangeInfo contract row Binance still trades but has scheduled to settle, else
    None: rc10's `futures_symbol_status` PRE_CLOSE."""
    if not isinstance(row, dict) or row.get("status") != "TRADING" or row.get("contractType") not in PERPETUALS:
        return None
    when = row.get("deliveryDate")
    return when if type(when) is int and 1 <= when < UNSCHEDULED_MS else None


def delisted_ms(row: Any, now_ns: int) -> int | None:
    """The delisting time (ms) of an exchangeInfo row of a perpetual Binance no longer trades, else None: none is
    delisted before its time (PRE_SETTLE)."""
    if not isinstance(row, dict) or row.get("contractType") not in PERPETUALS or \
            row.get("status") in (None, "TRADING"):
        return None
    when = row.get("deliveryDate")
    return when if type(when) is int and 1 <= when <= now_ns // 10**6 else None


class Follows:
    """A source's status subscriptions, as the runner hands the statuses rc7 does not send."""

    def subscribe_instrument_status(self, instrument_id, *args, **kwargs):
        self.__dict__.setdefault("_runner_status_followed", set()).add(str(instrument_id))
        return super().subscribe_instrument_status(instrument_id, *args, **kwargs)  # type: ignore[misc]

    def unsubscribe_instrument_status(self, instrument_id, *args, **kwargs):
        self.__dict__.setdefault("_runner_status_followed", set()).discard(str(instrument_id))
        return super().unsubscribe_instrument_status(instrument_id, *args, **kwargs)  # type: ignore[misc]


def announce(row_of: Callable[[str], Any], now_ns: int, deliver: Callable[[Any, InstrumentStatus], None],
             action: MarketStatusAction = MarketStatusAction.PRE_CLOSE,
             when_of: Callable[[Any], int | None] = scheduled_ms) -> None:
    """Hand each source the PRE_CLOSE of every contract it follows whose row (`row_of(instrument ID)`, None when the
    read has none) shows a scheduled delisting, unless it had it in this process; or the CLOSE (`action`) of one whose
    row shows it delisted (`when_of`). A source callback that raises was recorded by its guard
    (engine.strategy.guard_callback) and does not stop the rest."""
    for source in list(strategy_runtime.STRATEGIES.values()):
        wanted = getattr(source, "_runner_status_followed", None)
        if not wanted:
            continue
        handed = source.__dict__.setdefault("_runner_status_handed", {}).setdefault(action.name, set())
        for instrument_id in sorted(set(wanted) - handed):
            when = when_of(row_of(instrument_id))
            if when is None:
                continue
            handed.add(instrument_id)
            status = InstrumentStatus(
                InstrumentId.from_str(instrument_id), action, now_ns, now_ns,
                reason=f"Binance deliveryDate {datetime.fromtimestamp(when / 1000, UTC).isoformat()}")
            with suppress(Exception):
                deliver(source, status)


def listed(row_of: Callable[[str], Any], now_ns: int, deliver: Callable[[Any, InstrumentStatus], None]) -> None:
    """A read of Binance's contract list: every source's membership takes its contract's row, then announce."""
    for instrument_id, source in list(strategy_runtime.STRATEGIES.items()):
        membership = getattr(source, "_runner_membership", None)
        if membership is not None:
            membership.listed(row_of(instrument_id))
    announce(row_of, now_ns, deliver)


def scheduled(instrument_id: str) -> bool:
    """Whether the contract left its source's pool because Binance scheduled its delisting (listed)."""
    membership = getattr(strategy_runtime.STRATEGIES.get(instrument_id), "_runner_membership", None)
    return membership is not None and membership.scheduled


def passed(instrument_id: str, now_ns: int) -> bool:
    """Whether the contract's scheduled delisting time has come (listed): the audit takes no order event from then on
    (engine.audit.lifecycle_findings), and the runner's next read is up to POLL_SECONDS away."""
    when = getattr(getattr(strategy_runtime.STRATEGIES.get(instrument_id), "_runner_membership", None), "delists_ms", None)
    return when is not None and now_ns >= when * 10**6


def rows_by_instrument(rows: Iterable[Any]) -> Callable[[str], Any]:
    """`row_of` for announce from exchangeInfo contract rows."""
    found = {row.get("symbol"): row for row in rows if isinstance(row, dict)}
    return lambda instrument_id: found.get(klines.symbol(instrument_id))


class Poll:
    """The exchangeInfo read of Paper and Live, for listed and Paper's engine.settlement, on the shared reader threads
    (engine.warmup_venue.POOL); `tick` runs on the node's thread. `closes`: it hands the CLOSE too (Paper).
    `journal`: takes reads that fail for UNREAD_SECONDS, once, as no delisting is seen meanwhile, and their end (#6916);
    Live's account check reads the same list and tells that itself."""

    def __init__(self, read: Callable[[], list], clock: Callable[[], float] = time.monotonic, *, closes: bool = True,
                 journal: Callable[..., None] = lambda kind, **fields: None):
        self.read, self.clock, self.closes, self.journal = read, clock, closes, journal
        self.failing: float | None = None  # since when its reads fail
        self.told = False
        self.future: Any = None
        self.last: float | None = None

    def tick(self, deliver: Callable[[Any, InstrumentStatus], None], every: int = POLL_SECONDS) -> list | None:
        """Read again once `every` seconds passed since the last read began; the rows of a read that ended since the
        last tick, already announced, else None."""
        if self.future is not None:
            if not self.future.done():
                return None
            future, self.future = self.future, None
            try:
                rows = future.result()
            except Exception as exc:  # the network, or an answer without its contracts: the next read tries again
                now = self.clock()
                self.failing = now if self.failing is None else self.failing
                if not self.told and now - self.failing >= UNREAD_SECONDS:
                    self.told = True
                    self.journal("contracts_unread", failure_type=type(exc).__name__)
                return None
            if self.told:
                self.journal("contracts_read")
            self.failing, self.told = None, False
            row_of, now_ns = rows_by_instrument(rows), time.time_ns()
            listed(row_of, now_ns, deliver)
            if self.closes:
                announce(row_of, now_ns, deliver, MarketStatusAction.CLOSE, lambda row: delisted_ms(row, now_ns))
            return rows
        now = self.clock()
        if self.last is None or now - self.last >= every:
            self.last = now
            self.future = warmup_venue.POOL.submit(self.read)
        return None
