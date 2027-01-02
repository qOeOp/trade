"""A Live run renews its Binance connections before they are 24 hours old (docs/plans/live-continuous-operation-design-20261110.zh.md, §3.2)."""
from __future__ import annotations

import time

from nautilus_trader.model import ClientId, OrderStatus

from engine.live_records import pending_orders
from engine.realtime import RENEW_AFTER_SECONDS, RENEW_SECONDS

# When a held run renews: entries stay closed for about 80 s after it, and a slow reconnect has until the minute's close.
RENEW_HOLDING_MINUTES, RENEW_HOLDING_SECONDS = range(10, 50), range(20, 26)
MARKET_ENDPOINT = "binance-futures-market-streams"  # Nautilus's name of the klines' and marks' connections, "-1" and on after the first
RESTING = frozenset({OrderStatus.ACCEPTED, OrderStatus.TRIGGERED, OrderStatus.PARTIALLY_FILLED})


def renew(session, observer, now: float) -> None:
    """Renew a connection natively before Binance cuts it at 24 h, at a second nobody chooses: cut at a minute's close, one
    loses klines, and the run takes no entry until it is flat. While the run holds, that is done to its market data alone, with no
    entry open or on its way, no exit in flight, no comparison that just disagreed. Its exits stay at
    Binance, and the user stream hears them. Entries are closed until the checks after it agree, and the next connection waits for that."""
    state = session.connection
    old = [key for key, since in state.connected.items() if now - since >= RENEW_AFTER_SECONDS]
    moment = time.gmtime()
    if not old or session.pending_entries or moment.tm_sec not in RENEW_SECONDS:
        return
    cache = observer.cache
    positions, orders = cache.positions_open(), pending_orders(cache)
    if positions or orders:
        old = [key for key in old if key.split(" ", 1)[1].startswith(MARKET_ENDPOINT)]
        if not positions or not old or moment.tm_min not in RENEW_HOLDING_MINUTES or moment.tm_sec not in RENEW_HOLDING_SECONDS \
                or state.suspect or not all(order.is_reduce_only and order.status in RESTING for order in orders):
            return
    client, endpoint = old[0].split(" ", 1)
    state.connected[old[0]] = now  # one attempt per day; the socket events that follow drive the check
    session.event("connection_renewed", strict=False, socket=old[0])
    observer.reconnect_socket(ClientId(client), endpoint)
