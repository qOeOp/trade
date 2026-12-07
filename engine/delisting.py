"""Paper and Live: the PRE_CLOSE status of a perpetual Binance has scheduled for delisting, which a replay's lifecycle
bundle gives (engine.load, lifecycle episodes) and the pinned Nautilus's Binance adapter never sends (#4093).

Binance keeps such a perpetual at TRADING until it settles and sets its deliveryDate to the delisting time. The
adapter of 2.0.0rc7 maps only PRE_DELIVERING and PRE_SETTLE to PRE_CLOSE (SETTLING to CLOSE), so a source heard
nothing before the settlement. From 2.0.0rc10 (nautechsystems/nautilus_trader#5691, common/status.rs
`futures_symbol_status`) the adapter maps a TRADING perpetual whose deliveryDate is in [1, 2100-12-25 08:00 UTC) to
PRE_CLOSE and replays the cached status to a later subscriber. This module does the same from the exchangeInfo rows
the runner reads: each source that subscribed to a contract's status gets one native InstrumentStatus PRE_CLOSE for
it, once per process, with no is_trading, as the replay's (market.notices). The adapter still sends the CLOSE at SETTLING. The upgrade to an adapter
with #5691 deletes this module, or the source hears PRE_CLOSE twice.

What differs from a replay, by construction: the replay stamps PRE_CLOSE at the first official notice's publication;
here it comes when a read first shows the deliveryDate (Paper reads every POLL_SECONDS; Live at its account reads,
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
POLL_SECONDS = 300  # Paper's exchangeInfo read, as often as Live's periodic account read (engine.live_connection)


def scheduled_ms(row: Any) -> int | None:
    """The delisting time (ms) of an exchangeInfo contract row Binance still trades but has scheduled to settle, else
    None: rc10's `futures_symbol_status` PRE_CLOSE."""
    if not isinstance(row, dict) or row.get("status") != "TRADING" or row.get("contractType") not in PERPETUALS:
        return None
    when = row.get("deliveryDate")
    return when if type(when) is int and 1 <= when < UNSCHEDULED_MS else None


class Follows:
    """A source's status subscriptions, as the runner hands the statuses rc7 does not send."""

    def subscribe_instrument_status(self, instrument_id, *args, **kwargs):
        self.__dict__.setdefault("_runner_status_followed", set()).add(str(instrument_id))
        return super().subscribe_instrument_status(instrument_id, *args, **kwargs)  # type: ignore[misc]

    def unsubscribe_instrument_status(self, instrument_id, *args, **kwargs):
        self.__dict__.setdefault("_runner_status_followed", set()).discard(str(instrument_id))
        return super().unsubscribe_instrument_status(instrument_id, *args, **kwargs)  # type: ignore[misc]


def followed() -> bool:
    """Whether a source of the run follows some contract's status."""
    return any(getattr(source, "_runner_status_followed", None) for source in strategy_runtime.STRATEGIES.values())


def announce(row_of: Callable[[str], Any], now_ns: int, deliver: Callable[[Any, InstrumentStatus], None]) -> None:
    """Hand each source the PRE_CLOSE of every contract it follows whose row (`row_of(instrument ID)`, None when the
    read has none) shows a scheduled delisting, unless it had it in this process. A source callback that raises was
    recorded by its guard (engine.strategy.guard_callback) and does not stop the rest."""
    for source in list(strategy_runtime.STRATEGIES.values()):
        wanted = getattr(source, "_runner_status_followed", None)
        if not wanted:
            continue
        handed = source.__dict__.setdefault("_runner_status_handed", set())
        for instrument_id in sorted(set(wanted) - handed):
            when = scheduled_ms(row_of(instrument_id))
            if when is None:
                continue
            handed.add(instrument_id)
            status = InstrumentStatus(
                InstrumentId.from_str(instrument_id), MarketStatusAction.PRE_CLOSE, now_ns, now_ns,
                reason=f"Binance deliveryDate {datetime.fromtimestamp(when / 1000, UTC).isoformat()}")
            with suppress(Exception):
                deliver(source, status)


def rows_by_instrument(rows: Iterable[Any]) -> Callable[[str], Any]:
    """`row_of` for announce from exchangeInfo contract rows."""
    found = {row.get("symbol"): row for row in rows if isinstance(row, dict)}
    return lambda instrument_id: found.get(klines.symbol(instrument_id))


class Poll:
    """Paper's exchangeInfo read for announce: every POLL_SECONDS while a source follows a status, on the shared
    reader threads (engine.warmup_venue.POOL); `tick` runs on the node's thread."""

    def __init__(self, read: Callable[[], list], clock: Callable[[], float] = time.monotonic):
        self.read, self.clock = read, clock
        self.future: Any = None
        self.last: float | None = None

    def tick(self, deliver: Callable[[Any, InstrumentStatus], None]) -> None:
        if self.future is not None:
            if not self.future.done():
                return
            future, self.future = self.future, None
            try:
                rows = future.result()
            except Exception:  # the network, or an answer without its contracts: the next read tries again
                return
            announce(rows_by_instrument(rows), time.time_ns(), deliver)
            return
        now = self.clock()
        if followed() and (self.last is None or now - self.last >= POLL_SECONDS):
            self.last = now
            self.future = warmup_venue.POOL.submit(self.read)
