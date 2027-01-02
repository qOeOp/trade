"""The bars a Live source receives have no gap: a missing one closes entries on every contract of the run
(engine.live_connection), and once the run holds nothing its next start warms up on Binance's complete bars."""
from __future__ import annotations

import sys

from engine import boundary, live_connection
from engine.config import symbol_of
from engine.live_records import contract, owned
from engine.order_rules import native_cache
from engine.warmup import MILLISECOND_NS, bar_type

# After the latest source started, which asks for the start's last streams: one connection's queue of at most 200 requests,
# 300 ms apart, holds its data up 60 s at most, and the first minute closes within 60 s too. The rest is slack.
FIRST_DATA_NS = 90 * 10**9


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
    if state.reconnected is not None and not state.bar_since_reconnect:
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
        if (kind, due) in state.lost or not trades(session, symbol):
            continue
        minute = native_cache(source).bar(bar_type(iid, "1-MINUTE"))
        if minute is not None and minute.ts_event + MILLISECOND_NS < due:
            continue
        state.lost.add((kind, due))
        after_ns = came - MILLISECOND_NS
        session.event("kline_missing", strict=False, bar_type=kind, after_ns=after_ns, missing_ns=due - MILLISECOND_NS)
        live_connection.close_entries(session, "bars_missing", bar_type=kind, after_ns=after_ns)


def first_data(session, cache, now_ns: int) -> None:
    """Entries wait from the start until every contract that Binance lists as TRADING has delivered a mark price and a
    minute that closed after T (#7040). Nautilus asks only once for a stream, so one whose new connection failed stays away
    for the whole run: the source would trade on without that contract's minutes, or hold a position nothing values. One
    still away after FIRST_DATA_NS is a missing bar: this start's streams are gone for good, and the next asks for all
    again. A contract not TRADING is not waited for; once it trades again, entries on it alone are denied until its data has
    come (live_connection.shut), for as long."""
    state = session.connection
    if not state.awaited or session.begun is None:
        return
    at, asked_ns = session.begun
    for symbol in [symbol for symbol in state.awaited if symbol in session.marks]:
        minute = cache.bar(bar_type(contract(symbol), "1-MINUTE"))
        if minute is not None and minute.ts_event >= at:
            del state.awaited[symbol]
    absent = sorted(symbol for symbol in state.awaited if trades(session, symbol))
    state.awaited.update(dict.fromkeys(state.awaited.keys() - absent, now_ns))
    lost = [symbol for symbol in absent if now_ns - max(asked_ns, state.awaited[symbol]) >= FIRST_DATA_NS]
    if lost:
        print(f"no first data since the start: {', '.join(lost)}", file=sys.stderr)  # `live logs` shows the line
        live_connection.close_entries(session, "bars_missing", bar_type=str(bar_type(contract(lost[0]), "1-MINUTE")))
        for symbol in lost:
            del state.awaited[symbol]
    if state.awaiting and (lost or not absent):
        state.awaiting = False
        for symbol in list(state.awaited):  # the run opens without it
            live_connection.deny_staged(session, "contract_status", symbol)


def trades(session, symbol: str) -> bool:
    """Whether Binance lists the contract as TRADING, by the latest reads of its status."""
    state = session.connection
    return not (symbol in state.halted or symbol in session.settlement.ended
                or state.trading is not None and symbol not in state.trading)


def flat_after_gap(session, cache_of, symbol: str) -> bool:
    """A missing bar closed entries, the run holds no position and `symbol` is TRADING: an entry would be refused, not
    denied (the user, 2026-11-13), so the source decides on no bar until the next start warms it up again, also while
    an order of the run stays open and no restart is due yet (rewarm_pending; #4099)."""
    return ("bars_missing" in session.connection.closed and symbol not in session.connection.halted
            and not owned(cache_of().positions_open, session.manifest))
