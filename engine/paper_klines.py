"""The klines longer than a minute that Binance never pushed to a Paper run (#6704): recorded, and no entry goes out without
them, on any contract of the run (docs/plans/paper-kline-missing-20261231.zh.md).

Binance's push of one can be lost while the minutes go on; a minute after its close the source decides on the older one
(engine.boundary). Before it does, the kline is journalled (``kline_missing``, once a run). Exits go on; entries of every
instance end unsent (PAPER_KLINE_MISSING, engine.paper_terms), as an instance that does not follow the kline may order by a
ranking another one computes from it. Whether one is missing is read by the clock over every source when an entry is
submitted and again when it would be sent, so it does not matter which instance came first.

Entries reopen once the kline or a later one of its type was handed to the source, or its contract no longer trades. When a
later one came first the source goes on without the lost one, as after a missing minute; Live instead reads it from Binance's
REST (engine.live_refetch) and, if that fails, starts again on complete bars (engine.live_bars), and shares what counts as lost
(engine.boundary.lost)."""
from __future__ import annotations

from engine import boundary, paper_journal, strategy as strategy_runtime
from engine.config import MINUTE_NS, symbol_of
from engine.order_rules import native_cache
from engine.warmup import MILLISECOND_NS, bar_type, period_ns


# After T. An entry that waits goes out before the second minute closes, or not at all: a replay fills it in that minute, so a
# later one would fill a minute after the replay's. What was asked for again last (engine.warmup_venue.AGAIN) has come by then.
FIRST_DATA_NS = 115 * 10**9


def first_data(recorder, now: int) -> tuple[bool, str | None]:
    """Whether entries wait, and why none goes out (PAPER_FIRST_DATA_MISSING), or None: from the close of the first minute
    until every contract that trades has sent a mark price and a minute since T (#7040), entries wait, as in Live, at most
    FIRST_DATA_NS after T; from then on they end unsent until it has come. Those of the first minute itself, of on_start,
    go out at once: a replay fills them in it. A contract that stops trading meanwhile is not waited for again."""
    at = paper_journal.SESSION.warm_at if recorder.awaited else 0
    if not recorder.awaited or now < at + MINUTE_NS:
        return False, None
    recorder.awaited = {iid for iid in recorder.awaited if _trades(iid) and not (
        recorder.last_bar.get(iid, 0) >= at and recorder.marks.get(iid, (0, None))[0] >= at)}
    if not recorder.awaited or now < at + FIRST_DATA_NS:
        return bool(recorder.awaited), None
    why = f"no first data since the start: {', '.join(sorted(recorder.awaited))}"
    if not recorder.awaited_told:
        recorder.awaited_told = True
        print(f"Paper: no entry goes out: {why}", flush=True)
    return False, why


def _trades(iid: str) -> bool:
    session = paper_journal.SESSION
    return iid not in session.ended and (session.trading is None or symbol_of(iid) in session.trading)


def _record(kind: str, close: int) -> None:
    missed = paper_journal.SESSION.missed_klines
    if (kind, close) not in missed:
        missed.add((kind, close))
        paper_journal.journal("kline_missing", bar_type=kind, missing_ns=close - MILLISECOND_NS)


def note(source, by: int = -1) -> None:
    """Before `source` decides: each longer kline due by the latest close it was handed, or by `by`, that has not come."""
    for kind, _, _, due in boundary.lost(source, _trades, by):
        boundary.missed(source)[kind] = due
        _record(kind, due)


def missing(now: int) -> list[str]:
    """The bar types without which no entry goes out at `now`."""
    by, found = now // MINUTE_NS * MINUTE_NS - MINUTE_NS, set()
    for source in strategy_runtime.STRATEGIES.values():
        note(source, by)
        found |= {kind for kind in boundary.missed(source) if kind in strategy_runtime.klines_of(source)["bars"]
                  and _trades(str(boundary.parts(kind)[0]))}
    return sorted(found)


def arrived(source, bar) -> None:
    """`bar` came to `source`: an outage over several closes leaves none unrecorded but those of a halt."""
    kind = str(bar.bar_type)
    (iid, period), came = boundary.parts(kind), boundary.latest(source, kind)
    if iid is None or period is None or came is None or (step := period_ns(period)) <= MINUTE_NS:
        return
    halts = paper_journal.SESSION.halts.get(symbol_of(iid), ())
    for close in range(came + step, bar.ts_event + MILLISECOND_NS, step):
        if not any(first <= close <= last for first, last in halts):
            _record(kind, close)


def handed(source, bar) -> None:
    """`source` is handed `bar`."""
    kind, lost = str(bar.bar_type), boundary.missed(source)
    if lost.get(kind, 2**63) <= bar.ts_event + MILLISECOND_NS:
        del lost[kind]


def awaited(source, iid: str, since: int) -> bool:
    """Whether a kline whose one before did not come is waited for (engine.boundary): its contract trades and sent a minute
    since the close of the one lost."""
    minute = native_cache(source).bar(bar_type(iid, "1-MINUTE"))
    return _trades(iid) and minute is not None and minute.ts_event + MILLISECOND_NS >= since


def listed(rows: list, now: int) -> None:
    """A read of Binance's contracts: which trade, and from the first to the last read that showed a followed one did not."""
    session = paper_journal.SESSION
    trading = frozenset(row["symbol"] for row in rows if "symbol" in row and row.get("status") == "TRADING")
    followed = {symbol_of(kind) for source in strategy_runtime.STRATEGIES.values() for kind in strategy_runtime.klines_of(source)["bars"]}
    for symbol in followed - trading:
        spans = session.halts.setdefault(symbol, [])
        if spans and session.trading is not None and symbol not in session.trading:
            spans[-1][1] = now
        else:
            spans.append([now, now])
    session.trading = trading
