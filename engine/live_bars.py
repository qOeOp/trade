"""The bars a Live source receives have no gap: a missing one closes entries on every contract of the run
(engine.live_connection), and once the run holds nothing its next start warms up on Binance's complete bars."""
from __future__ import annotations

from engine import boundary, live_connection
from engine.config import symbol_of
from engine.live_records import owned
from engine.order_rules import native_cache
from engine.warmup import MILLISECOND_NS, bar_type


def bar(session, bar, symbol: str, since: int | None = None) -> bool:
    """Continuity of the external bars the instance of `symbol` receives: a missing one closes entries until a restart
    warms the source up again (rewarm); the first one follows the close its subscription counts from (`since`: the latest
    the source had). Whether the bar is a repeat: one stamped no later than the latest of its type (Binance
    pushing a closed kline again, revised or not; rc7's validate_data_sequence passes an equal stamp), which the
    source must not see, or it decides twice on one bar. A replay never repeats a bar, so this keeps parity."""
    try:
        kind, step = str(bar.bar_type), bar.bar_type.spec.get_interval_ns()
    except Exception:
        return False
    state = session.connection
    previous = state.bars.get((symbol, kind))
    if previous is not None and bar.ts_event <= previous:
        session.event("bar_repeated", strict=False, bar_type=kind, after_ns=previous, received_ns=bar.ts_event)
        return True
    state.bars[symbol, kind] = bar.ts_event
    if since is not None:  # later than `previous` after the source subscribed again
        previous = max(since - MILLISECOND_NS, previous or 0)
    fetched = session.refetch is not None and session.refetch.fetched.get(kind) == bar.ts_event + MILLISECOND_NS
    if state.reconnected is not None and not state.bar_since_reconnect and not fetched:  # one read shows no feed
        state.bar_since_reconnect = True
    if previous is not None and bar.ts_event - previous > step:
        # The source is rebuilt by the next start (rewarm): its working entries go now, while this process still
        # protects a fill; positions keep their exits (design §3.2 item 3).
        live_connection.close_entries(session, "bars_missing", bar_type=kind, after_ns=previous, received_ns=bar.ts_event)
    return False


def kline_lost(session, source) -> None:
    """Before the source decides on a close whose minute of waiting is over (engine.boundary): a longer kline of a contract
    that trades which has not come by then is a missing bar (bar). Its own next one would show it up to a day later. A
    contract that Binance does not list as TRADING, or whose minutes stopped too, has none to send. Each is journalled once."""
    state = session.connection
    for kind, iid, came, due in boundary.behind(source):
        symbol = symbol_of(iid)
        if state.bars.get((source._live_symbol, kind), -1) >= due - MILLISECOND_NS:
            continue  # it came; a flat run after a gap hands the source no bar
        if (kind, due) in state.lost or symbol in state.halted or symbol in session.settlement.ended or \
                state.trading is not None and symbol not in state.trading:
            continue
        minute = native_cache(source).bar(bar_type(iid, "1-MINUTE"))
        if minute is not None and minute.ts_event + MILLISECOND_NS < due:
            continue
        state.lost.add((kind, due))
        after_ns = came - MILLISECOND_NS
        session.event("kline_missing", strict=False, bar_type=kind, after_ns=after_ns, missing_ns=due - MILLISECOND_NS)
        live_connection.close_entries(session, "bars_missing", bar_type=kind, after_ns=after_ns)


def flat_after_gap(session, cache_of, symbol: str) -> bool:
    """A missing bar closed entries, the run holds no position and `symbol` is TRADING: an entry would be refused, not
    denied (the user, 2026-11-13), so the source decides on no bar until the next start warms it up again, also while
    an order of the run stays open and no restart is due yet (rewarm_pending; #4099)."""
    return ("bars_missing" in session.connection.closed and symbol not in session.connection.halted
            and not owned(cache_of().positions_open, session.manifest))
