"""Live comparison (`live compare`): a Live run's evidence pack against a replay of its source on the archive
(crosscheck.comparison, the tool Paper and Live share; docs/plans/live-evidence-pack-20261110.zh.md).

The run is read from its private directory: the source and manifest it was prepared with (inputs/), its journal
(out/events.jsonl: the warm-up's T, the account observation it started from, its position events and each minute's
result) and its evidence pack (out/evidence/: the market rows its source received, in Paper's
journal format (engine.realtime.MarketRows), and the native reports each process wrote when it stopped; a process
that wrote none has its orders from the journal). The replay runs that source on the run's image over the minutes the
source received, warmed at the same T, on the run's contracts at its leverage and on its contract terms (those of its
manifest's market day; where a later start loaded others, a difference has the cause `contract_terms`), starting from the USDT wallet the run started with. Nothing reaches a ledger: the comparison stays in a new temporary directory, and Live's execution
records never leave the private root (AGENTS.md).

A run that restarts trades in segments: each trading start (a process that warmed its source; one that held an
inherited position did not) rebuilds the source from its own T. A segment is compared on its own: its warm-up's T,
the wallet it started from, the evidence and journal lines of its process and the orders it initialized. Its result is
the native cache's since that process began (the cache outlives processes), and `measures` sums the comparison in a
time window for the weekly report (docs/plans/live-continuous-operation-design-20261110.zh.md §3.6). A comparison may
end before the run's evidence does (`until`, --to): a running run's evidence reaches this minute while the market's
archive reaches only its last whole day (docs/plans/live-continuous-step7b-daily-compare-20261113.zh.md).

Live's funding is the run's settlements at Binance's published rates, as a replay settles them; what Binance
actually charged is not in the evidence pack. Its equity path is that wallet plus each minute's result (native
realized and open profit) plus that funding.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import suppress
from datetime import datetime, UTC
from decimal import Decimal
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import secrets

from engine.config import instrument_id, symbol_of, utc_text
from engine.contract_terms import ended, venue_terms
from crosscheck import run_journal
from live import state
from crosscheck import comparison as shared, rerun
from shared.refusals import refuse


EVIDENCE = "evidence"
MARKET = "market.jsonl"
ORDER_EVENTS = "order_events.jsonl.gz"


# A demo run traded Binance Demo Trading's own book, prices and funding, the replay the archive's: its comparison shows
# how the run's path behaved, never that Live and the replay agree.
DEMO_NOTE = "Binance Demo Trading: its prices and funding are not the archive's; this is no evidence of consistency"

def stage_prefix(root: Path) -> str:
    """What the names of a Live root's comparison stage containers start with."""
    return f"trade-live-compare-{state.root_key(root)}-"


def _rows(path: Path) -> Iterator[dict]:
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as stream:  # its writers' json escapes every line break but the last
        for raw in stream:
            try:
                yield json.loads(raw)
            except ValueError:
                continue  # a torn last line of a stopped process


def _lines(path: Path) -> list[dict]:
    return list(_rows(path))


def ended_ns(rows: Iterable[dict]) -> int | None:
    """The latest time of a run's own starts; not of its reconciliations, which begin at their `preflight`."""
    return max((row["observed_ns"] for row, own in _owned(rows) if own and isinstance(row.get("observed_ns"), int)), default=None)


def _owned(rows: Iterable[dict]) -> Iterator[tuple[dict, bool]]:
    """Each journal row, and whether a start of the run wrote it rather than a reconciliation."""
    own = True
    for row in rows:
        if row.get("event") in ("preflight", "connecting"):
            own = row.get("mode") != "reconcile"
        yield row, own


def starts(path: Path) -> list[dict]:
    """The journal rows that tell a run's trading starts (segments) and its latest time (ended_ns), read row by
    row for a control whose memory a long run's whole journal passes (#6711)."""
    kept: list[dict] = []
    latest, at = None, 0  # its place among the kept rows: before a reconciliation's
    for row, own in _owned(_rows(path)):
        if row.get("event") in ("connecting", "warmup"):
            kept.append(row)
        elif own and isinstance(row.get("observed_ns"), int) and (latest is None or row["observed_ns"] > latest["observed_ns"]):
            latest, at = row, len(kept)
    return kept if latest is None else [*kept[:at], latest, *kept[at:]]


class Market(Iterable[dict]):
    """The evidence pack's market rows that pass every test in `kept`, read again from its file on each pass over them:
    a comparison holds one row at a time, never the pack's market (#4826; crosscheck.comparison keeps a run's bars and kline
    events on disk, a contract at a time: #4783)."""

    def __init__(self, path: Path, kept: tuple[Callable[[Mapping], bool], ...] = ()):
        self.path, self.kept = path, kept

    def where(self, test: Callable[[Mapping], bool]) -> Market:
        return Market(self.path, (*self.kept, test))

    def __iter__(self) -> Iterator[dict]:
        return (row for row in _rows(self.path) if all(test(row) for test in self.kept))


def _reports(evidence: Path) -> Path | None:
    """The newest native reports (reports-<ns>/): each process writes the whole run's cache."""
    found = [(int(path.name.split("-", 1)[1]), path) for path in evidence.glob("reports-*")
             if path.is_dir() and path.name.split("-", 1)[1].isdigit()]
    return max(found)[1] if found else None


def read_pack(directory: Path) -> dict:
    """{manifest, source, events (the journal), market (the evidence rows, a Market), reports (path or None), orders
    (native order events: the newest reports' and those of the processes that began after them)} of one Live run."""
    inputs, out = directory / "inputs", directory / "out"
    try:
        manifest = json.loads((inputs / "manifest.json").read_text(encoding="utf-8"))
        source = (inputs / "strategy.py").read_bytes()
    except (OSError, ValueError) as exc:
        raise state.fail("LIVE_RECORD_UNAVAILABLE", "the run's inputs cannot be read") from exc
    state.declared(manifest, "source.source_sha256")
    if hashlib.sha256(source).hexdigest() != manifest["source"]["source_sha256"]:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the captured source does not match the manifest")
    events = state.journal(out / "events.jsonl")[0]  # a damaged line refuses: its decisions would read as never made
    reports = _reports(out / EVIDENCE)
    later = 0  # the first journal line of the processes the newest reports do not hold: all of them without any
    orders = []
    if reports is not None and (reports / ORDER_EVENTS).is_file():
        with gzip.open(reports / ORDER_EVENTS) as stream:
            orders = [json.loads(raw) for raw in stream]
        written = int(reports.name.split("-", 1)[1])  # a process writes its reports when it stops
        later = next((i for i, row in enumerate(events) if row.get("event") == "connecting"
                      and isinstance(row.get("observed_ns"), int) and row["observed_ns"] > written), len(events))
    # A process that began after them (still running, or killed before it wrote its own): the order events its source
    # received (#4997), without the fills the reports hold: a start journals those its predecessor was not told of (#6578).
    def trade(row: Mapping) -> tuple | None:
        return (row.get("client_order_id"), row.get("trade_id")) if row.get("type") == "OrderFilled" else None
    held = {trade(row) for row in orders} - {None}
    orders += [row["native"] for row in events[later:] if row.get("event") == "order" and isinstance(row.get("native"), dict)
               and trade(row["native"]) not in held]
    return {"manifest": manifest, "source": source, "events": events, "market": Market(out / EVIDENCE / MARKET),
            "reports": reports, "orders": orders, "out": out}


def instant(text: str) -> int:
    """An ISO time (UTC when it names no zone) in nanoseconds: --from and --to."""
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return round((moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp() * 10**6) * 1000


def segments(pack: Mapping) -> list[dict]:
    """The run's trading starts, oldest first: {start (its warm-up's T), first, last (its process's journal lines),
    since, until (the wall time its process began, the next one began; None when unbounded)}. A process begins at its
    `connecting`; a journal without any is one process."""
    events = pack["events"]
    cuts = [i for i, row in enumerate(events) if row.get("event") == "connecting"][1:]
    found = []
    for first, last in itertools.pairwise([0, *cuts, len(events)]):
        warmed = next((row for row in events[first:last] if row.get("event") == "warmup"
                       and isinstance(row.get("at_ns"), int)), None)
        if warmed is not None:
            found.append({"start": warmed["at_ns"], "first": first, "last": last,
                          "since": events[first].get("observed_ns") if first else None,
                          "until": events[last].get("observed_ns") if last < len(events) else None})
    return found


def replayed_from(events: list[dict], since: int, bound: int) -> int:
    """The earliest warm-up a comparison of [since, bound) replays from: each trading start that began before `bound`
    and whose process ran past `since` replays from its own (as live.daily's week); `bound` when there is none."""
    return min((item["start"] for item in segments({"events": events}) if item["start"] < bound
                and (item["until"] is None or item["until"] > since)), default=bound)


def segment(pack: Mapping, number: int | None) -> tuple[dict, dict]:
    """(segment `number` (1 is the first; None the latest) as a pack of its own, {number, of}): its process's journal
    lines and evidence rows, the orders it initialized, and each minute's result since its process began."""
    found = segments(pack)
    if not found:
        raise refuse("LIVE_COMPARE_EMPTY", "the run's journal has no warm-up: its source never started",
                     missing=("warmup",))
    number = len(found) if number is None else number
    if not 1 <= number <= len(found):
        raise refuse("LIVE_COMPARE_EMPTY", f"the run has {len(found)} trading starts, not a start {number}",
                     missing=("segment",))
    item = found[number - 1]
    since, until = item["since"], item["until"]

    def inside(ns) -> bool:
        return (since is None or (ns or 0) >= since) and (until is None or (ns or 0) < until)

    lines = [dict(row) for row in pack["events"][item["first"]:item["last"]]]
    # The cache outlives processes: a process begins flat, so its first known result is what it inherited.
    inherited = next((Decimal(row["result"]) for row in lines
                      if row.get("event") == "minute_result" and row.get("result") is not None), Decimal(0))
    for row in lines:
        if row.get("event") == "minute_result" and row.get("result") is not None:
            row["result"] = shared.text(Decimal(row["result"]) - inherited)
    initialized = {event["client_order_id"] for event in pack["orders"] if event.get("type") == "OrderInitialized"
                   and item["start"] <= (event.get("ts_init") or 0) and (until is None or event["ts_init"] < until)}
    return ({**pack, "events": lines, "market": pack["market"].where(lambda row: inside(row.get("wall_ns"))),
             "orders": [event for event in pack["orders"] if event.get("client_order_id") in initialized]},
            {"number": number, "of": len(found)})


def _before(row: Mapping, until: int, *keys: str) -> bool:
    ns = next((row[key] for key in keys if isinstance(row.get(key), int)), None)
    return ns is None or ns < until


def in_window(orders: list[dict], end: int) -> list[dict]:
    """The order events a replay to `end` can have, by their ts_event (a decision's is its ts_init, a fill's the
    venue's: one received after `end` may have been made before it): those before `end`, and those of an order decided
    on the window's last bar, which reached the run after `end`, up to the next bar's close. An order the run decided
    earlier keeps none after `end`, a fill of the minute after it included (#5514)."""
    def before(event: Mapping, until: int) -> bool:
        return _before(event, until, "ts_event", "ts_init")
    last = {event["client_order_id"] for event in orders if event.get("type") == "OrderInitialized"
            and not before(event, end) and before(event, end + shared.MINUTE_NS)}
    return [event for event in orders if before(event, end + shared.MINUTE_NS if event.get("client_order_id") in last else end)]


GATE_EVENTS = frozenset({"entry_held", "entry_released", "entry_cancel_requested", "entry_denied", "entry_refused"})  # gate() reads them


def cut(pack: Mapping, until: int) -> dict:
    """The pack as it stood at `until`: journal lines observed, minutes and evidence rows (by event time when they have
    one). Its orders are those of its window (in_window), so of the minute after `until` it keeps what the entry gate did with
    the entries decided on the window's last bar (#7053)."""
    last = {event["client_order_id"] for event in pack["orders"] if event.get("type") == "OrderInitialized"
            and not _before(event, until, "ts_event", "ts_init")}

    def kept(row: Mapping) -> bool:
        if _before(row, until, "minute_ns", "observed_ns"):
            return True
        return (row.get("event") in GATE_EVENTS and row.get("client_order_id") in last
                and _before(row, until + shared.MINUTE_NS, "observed_ns"))
    events = [row for row in pack["events"] if kept(row)]
    return {**pack, "events": events, "market": pack["market"].where(lambda row: _before(row, until, "ts_event", "wall_ns"))}


def window(pack: Mapping) -> tuple[int, int]:
    """[start, end): from the warm-up's T to the close of the last one-minute bar the sources received on any
    contract (none is recorded after a stop was asked for)."""
    warmed = next((row for row in pack["events"] if row.get("event") == "warmup" and isinstance(row.get("at_ns"), int)),
                  None)
    if warmed is None:
        raise refuse("LIVE_COMPARE_EMPTY", "the run's journal has no warm-up: its source never started",
                     missing=("warmup",))
    start = warmed["at_ns"]
    end = max((row["ts_event"] for row in pack["market"] if row.get("kind") == "bar"), default=start) \
        + shared.MILLISECOND_NS
    if end < start + shared.MINUTE_NS:
        raise refuse("LIVE_COMPARE_EMPTY", "the run's source received no whole minute", missing=("bars",))
    return start, end


def wallet(pack: Mapping) -> tuple[str, dict]:
    """(the USDT wallet of the account observation the run started from, that observation)."""
    started = next((row for row in pack["events"] if row.get("event") == "started" and row.get("observation")), None)
    try:
        snapshot = json.loads((pack["out"] / started["observation"]).read_text(encoding="utf-8"))  # type: ignore[index]
        value = Decimal(next(row["walletBalance"] for row in snapshot["account"]["assets"] if row["asset"] == "USDT"))
    except (TypeError, OSError, ValueError, KeyError, StopIteration) as exc:
        raise refuse("LIVE_COMPARE_EMPTY", "the run has no account observation it started from",
                     missing=("started",)) from exc
    return format(value.normalize(), "f"), snapshot


def _terms(manifest: Mapping, snapshot: Mapping) -> dict:
    """{symbol: its terms}: those of the manifest's market day, which the replay trades on, with the compared ones as Binance gave
    them at this start, which loads them anew: they may have changed since the run was armed (engine.live_terms)."""
    found = {symbol: dict(terms) for symbol, terms in ((manifest.get("market") or {}).get("terms") or {}).items()}
    for symbol, terms in found.items():
        with suppress(KeyError, TypeError):  # the read gives none
            terms |= venue_terms(snapshot["symbols"][symbol]["instrument"])
    return found


def _fees(snapshot: Mapping, symbols: list[str]) -> dict:
    """{symbol: {maker, taker}}: the account's commission on each contract the observation reported."""
    found = {}
    for symbol in symbols:
        rates = ((snapshot.get("symbols") or {}).get(symbol) or {}).get("commission") or {}
        if "makerCommissionRate" in rates and "takerCommissionRate" in rates:
            found[symbol] = {"maker": rates["makerCommissionRate"], "taker": rates["takerCommissionRate"]}
    return found


def journal(pack: Mapping, start: int) -> list[dict]:
    """The pack as a Paper journal's lines, for crosscheck.run_journal's funding: the start, and the position events in the
    order they were written (by observed_ns), each after a bar line for each contract whose latest close moved since the
    one before: that close, the latest of the bars written at or before it (wall_ns), which is all a position event
    reads of the bars (run_journal.Positions); the rest of the bars after the last. One pass over the bars, holding a
    close per contract and position event, not the bars (#4826)."""
    positions = sorted(((row.get("observed_ns") or 0, {**row["native"], "kind": "position"}) for row in pack["events"]
                        if row.get("event") == "position" and isinstance(row.get("native"), dict)),
                       key=lambda item: item[0])
    observed = [ns for ns, _ in positions]
    latest: list[dict[str, int]] = [{} for _ in range(len(positions) + 1)]  # before each position event, then after all
    for row in pack["market"]:
        if row.get("kind") == "bar":
            moved = latest[bisect_left(observed, row.get("wall_ns") or 0)]
            iid, close = row.get("instrument_id"), row.get("ts_event") or 0
            if iid not in moved or close > moved[iid]:
                moved[iid] = close
    lines: list[dict] = [{"kind": "started", "input_start_ns": start}]
    for closes, position in itertools.zip_longest(latest, positions):
        lines += [{"kind": "bar", "instrument_id": iid, "ts_event": close} for iid, close in closes.items()]
        if position is not None:
            lines.append(position[1])
    return lines


# The reasons engine.live_connection closes the entry gate for, withdrawing working entries (close_entries;
# live.views.GATE_REASONS adds those a gate event can name besides).
WITHDRAWING_REASONS = frozenset({"disconnected", "unverified", "unknown_orders", "account_mode", "foreign",
                                 "bars_missing"})


def gate(events: list[dict]) -> dict:
    """The entries Live's entry gate changed (engine.live_connection), as crosscheck.comparison attributes them: those sent
    after a hold, those withdrawn when the gate closed or cancelled by their source while held (held, and neither
    sent, denied nor refused after it), those it denied natively and those withdrawn that had been sent. An entry refused before it is sent ends the run
    (engine.live_connection.refuse_entries), and the journal names no contract of it: the replay's own there is `window_end`, or
    unexplained when the source received another bar before the refusal."""
    ended = {row.get("client_order_id") for row in events
             if row.get("event") in ("entry_released", "entry_refused", "entry_denied")}
    return {"released": [row["client_order_id"] for row in events if row.get("event") == "entry_released"],
            "denied": [row["client_order_id"] for row in events if row.get("event") == "entry_denied"],
            "withdrawn": [row["client_order_id"] for row in events if row.get("event") == "entry_cancel_requested"
                          and row.get("reason") in WITHDRAWING_REASONS]
            + [row["client_order_id"] for row in events if row.get("event") == "entry_held"
               and row["client_order_id"] not in ended],
            "sent": [row["client_order_id"] for row in events if row.get("event") == "entry_cancel_requested"]}


def delisted(pack: Mapping) -> dict[str, int]:
    """{Binance's order ID, under which rc7 books it: the contract's delisting time (ns)} of each settlement order in the
    account reads the run journalled as `contract_settled` (engine.live_settlement)."""
    found: dict[str, int] = {}
    for row in pack["events"]:
        if row.get("event") != "contract_settled":
            continue
        try:
            snapshot = json.loads((pack["out"] / row["observation"]).read_text(encoding="utf-8"))
            delivery = snapshot["symbols"][row["symbol"]]["instrument"]["deliveryDate"] * shared.MILLISECOND_NS
            found |= {str(order["orderId"]): delivery for order in snapshot["settlements"][row["symbol"]]}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise state.fail("LIVE_RECORD_UNAVAILABLE",
                             "the account read of a contract Binance settled cannot be read") from exc
    return found


def never_came(events: list[dict]) -> list[dict]:
    """The longer klines that never came (engine.live_bars.kline_lost) and the klines of any period read from REST
    (engine.live_refetch), as klines the source received late."""
    lost = [(row["bar_type"], row["missing_ns"], row) for row in events if row.get("event") == "kline_missing"]
    lost += [(kind, row["close_ns"] - shared.MILLISECOND_NS, row) for row in events if row.get("event") == "klines_fetched"
             for kind in row["bar_types"]]
    return [{"kind": "late_aggregate", "bar_type": kind, "ts_event": at, "wall_ns": row["observed_ns"]} for kind, at, row in lost]


def noticed(events: list[dict]) -> dict[str, int]:
    """{symbol: when (ns) the process first gave its source the contract's PRE_CLOSE (engine.live_connection.hand) or, never
    given, the contract left the pool for its delisting (engine.membership.Membership.listed), unless Binance withdrew it:
    the entries denied meanwhile are the gate's."""
    left: dict[str, int] = {}
    for row in events:
        if row.get("event") == "delisting_scheduled" and row.get("scheduled_ms") is None:
            left.pop(row["symbol"], None)
        elif row.get("event") == "delisting_scheduled":
            left.setdefault(row["symbol"], row["ts_event"])
    return left | {row["symbol"]: row["ts_event"] for row in reversed(events)
                   if row.get("event") == "instrument_status" and row.get("action") == "PRE_CLOSE"}


def delistings(pack: Mapping, end: int) -> dict[str, list]:
    """{symbol: [its delisting time (ns), None]} of each contract whose scheduled delisting, as journalled, came before
    `end`. A postponement is not journalled (engine.membership.Membership.listed): a contract the run received a minute
    with volume of that opened a minute or more after it, past a delisting's stray trades, was not delisted then."""
    when: dict[str, int | None] = {row["symbol"]: row.get("scheduled_ms") for row in pack["events"]
                                   if row.get("event") == "delisting_scheduled"}
    gone = {symbol: at * shared.MILLISECOND_NS for symbol, at in when.items()
            if at is not None and at * shared.MILLISECOND_NS < end}
    traded = {symbol for row in pack["market"] if gone and row.get("kind") == "bar"
              and (symbol := symbol_of(row["instrument_id"])) in gone and Decimal(row["volume"])
              and row["ts_event"] - 2 * shared.MINUTE_NS + shared.MILLISECOND_NS >= gone[symbol]}
    return {symbol: [at, None] for symbol, at in gone.items() if symbol not in traded}


def parts(pack: Mapping, balance: str, snapshot: Mapping, settled: list[dict]) -> dict:
    """The run's own parts of the record crosscheck.comparison.run_record reads with its evidence pack's market rows:
    its native order events, the entries its gate changed, its process's start, its equity path from `balance` with
    the funding `settled`, its contracts' terms and the account's fee rates in
    `snapshot`."""
    equity, _ = run_journal.with_funding(sorted(
        ((row["minute_ns"], Decimal(balance) + Decimal(row["result"])) for row in pack["events"]
         if row.get("event") == "minute_result" and isinstance(row.get("minute_ns"), int)
         and row.get("result") is not None), key=lambda point: point[0]), settled)
    # One process (segment): its side connection is down from its first journal line to its first up.
    return {"side_starts": [row["observed_ns"] for row in pack["events"][:1] if isinstance(row.get("observed_ns"), int)],
            "events": pack["orders"], "gate": gate(pack["events"]), "venue_fills": True,
            "delisted": delisted(pack), "noticed": noticed(pack["events"]),
            "settlements": settled, "equity": equity,
            "terms": _terms(pack["manifest"], snapshot),
            "fees": _fees(snapshot, list(pack["manifest"]["symbols"]))}


def _percentile(values: list[int], share: float) -> int | None:
    """The nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(math.ceil(share * len(ordered)) - 1, 0)] if ordered else None


def _change(path: list[list], since: int | None, until: int | None) -> Decimal | None:
    inside = [Decimal(value) for minute, value in path
              if (since is None or minute >= since) and (until is None or minute < until)]
    return inside[-1] - inside[0] if inside else None


def measures(compared: Mapping, events: list[dict], since: int | None = None, until: int | None = None) -> dict:
    """The comparison's sums over the groups decided in [since, until) (§3.6's fills and holds): entries the replay
    filled and Live did not, Live orders filled in part, the mean adverse fill price difference in basis points (Live's
    buy above or sell below the replay's is positive) over the `fills_paired` orders both sides filled, sent as one
    type within a minute of each other (orders sent hours apart differ by the market's move, #5461), the `fills_apart`
    orders both sides filled that the mean leaves out, fees (Live's less the replay's), the equity change in the window (Live's less the replay's), and the entries Live's gate held: how many, how long until each was sent or refused,
    and how many runs a hold ended."""
    def inside(ns) -> bool:
        return isinstance(ns, int) and (since is None or ns >= since) and (until is None or ns < until)

    rows = [row for group in compared["groups"] or [] if inside(group["at_ns"]) for row in group["orders"]]
    both = [row for row in rows if row["run"] and row["replay"] and row["run"]["fill"] and row["replay"]["fill"]]
    filled = [row for row in both if not (row["stage"] == "decision" and row["class"] in ("type", "time"))]
    adverse = [row["price_bps"] * (1 if row["side"] == "BUY" else -1) for row in filled]
    fees = {side: sum((Decimal(row[side]["fill"]["commission"] or 0) for row in rows
                       if row[side] and row[side]["fill"]), Decimal(0)) for side in ("run", "replay")}
    text = shared.text
    run, replay = (_change(compared["equity"][side], since, until) for side in ("run", "replay"))
    held = [row for row in events if row.get("event") == "entry_held" and inside(row.get("ts_init"))]
    ended = [row["held_ns"] for row in events if row.get("event") in ("entry_released", "entry_refused", "entry_denied")
             and isinstance(row.get("held_ns"), int) and inside(row.get("ts_init"))]
    return {"groups": sum(inside(group["at_ns"]) for group in compared["groups"] or []),
            # Listed for reading by hand (crosscheck.causes.attribute), but for those `told`, each when its latest such order was decided.
            "unclear": sum(bool(group.get("by_hand")) and not told(group) and inside(
                max((_sent(group, row) for row in group["orders"] if row["stage"] == "decision"), default=group["at_ns"])) for group in compared["groups"] or []),
            "entries_unfilled": sum(row["role"] == "entry" and bool(row["run"]) and not row["run"]["fill"]
                                    and bool(row["replay"]) and bool(row["replay"]["fill"]) for row in rows),
            "partial_fills": sum(bool(row["run"] and row["run"]["fill"] and row["run"]["qty"] is not None
                                      and Decimal(row["run"]["fill"]["qty"]) < Decimal(row["run"]["qty"]))
                                 for row in rows),
            "fills_paired": len(filled), "fills_apart": len(both) - len(filled),
            "adverse_slippage_bps": sum(adverse) / len(adverse) if adverse else None,
            "fees": {"run": text(fees["run"]), "replay": text(fees["replay"]),
                     "difference": text(fees["run"] - fees["replay"])},
            "equity_change": {"run": text(run), "replay": text(replay),
                              "difference": text(run - replay) if run is not None and replay is not None else None},
            "holds": {"held": len(held), "held_ns": sorted(ended), "held_ns_median": _percentile(ended, 0.5),
                      "held_ns_p90": _percentile(ended, 0.9),
                      "ended_runs": sum(row.get("event") == "entry_refused" and isinstance(row.get("held_ns"), int)
                                        and inside(row.get("ts_init")) for row in events)}}


def _sent(group: Mapping, row: Mapping) -> int:
    """When one of the group's orders was decided, on the side that did so first."""
    return min((side["init_ns"] for side in (row["run"], row["replay"]) if side and side["init_ns"] is not None), default=group["at_ns"])


def told(group: Mapping, refusals: Mapping[str, int] | None = None) -> list[int]:
    """When each thing `compare` lists as unexplained came about in the group, empty for a group it does not list: a decision
    with no known cause, and an order that one side alone had refused and neither filled, whatever the group's cause (as
    crosscheck.rerun.divergence). Not when its trade began: the daily comparison tells each day's, and a stop can be refused,
    or an exit decided otherwise, days after the entry (#7054). `refusals`: when Binance or the run refused each of its orders,
    which can be long after it was sent; a replay's refusal is dated by its order.

    The decision is the first that no price paid brings about (causes.attribute). What one side alone did in the window's last
    minute the other may still do, so it reads `window_end`, or by hand. So it is dated a minute later, when the other has not:
    the day whose cut fell between does not tell it, the next one does (#7102)."""
    found = {(refusals or {}).get(row["run"]["order"], _sent(group, row)) for row in group["orders"] if row.get("refused_alone")}
    if group.get("cause") == "unexplained" and group.get("stage") == "decision":
        row = group["orders"][group["first"]]
        at = [side and side["init_ns"] for side in (row["run"], row["replay"])]
        followed = None not in at and abs(at[0] - at[1]) < shared.MINUTE_NS  # not by the order's class: a later day pairs a late one
        found.add(_sent(group, row) + (0 if followed else shared.MINUTE_NS))
    return sorted(found)


def compare(root: Path, run_id: str, market: dict, at: str | None, output: Path, timeout: float | None = None,
            number: int | None = None, since: int | None = None, until: int | None = None,
            held: Path | None = None, stages: str | None = None) -> dict:
    """live compare: replay one trading start of a Live run (the latest by default) up to `until` (its last minute by
    default) on the archive and write comparison.json, with its measures over [since, until). Its result also lists
    the decisions the comparison could not explain (cause unexplained, at the decision stage) and those with an order that one
    side alone had refused and neither filled, whatever their cause, so a caller never reads comparison.json. The replay runs on the run's runtime image; with `held` (Live's daily comparison) it
    continues the replay held in that directory (replay.held). `stages`: what its containers' names start with, this
    root's prefix (stage_prefix) without it."""
    pack, numbered = segment(read_pack(state.directory(root, run_id)), number)
    if until is not None:
        pack = cut(pack, until)
    manifest = pack["manifest"]
    state.declared(manifest, "source.entry_class", "runtime.image_ref", "symbols", "candidate", "config.environment",
                   "config.leverage", "market.market_day")
    image_ref = manifest["runtime"]["image_ref"]
    start, end = window(pack)
    pack = {**pack, "orders": in_window(pack["orders"], end)}
    balance, snapshot = wallet(pack)
    # A contract Binance had delisted for good had no instance in the start (engine.live_settlement.traded), so no
    # warm-up; one delisted after the start chose its contracts had both.
    warmed = {row["instrument_id"] for row in pack["market"] if row.get("kind") == "warmup"}
    symbols = [symbol for symbol in manifest["symbols"] if instrument_id(symbol) in warmed
               or not ended(((snapshot.get("symbols") or {}).get(symbol) or {}).get("instrument") or {}, start)]
    gone = delistings(pack, end)  # the market holds no traded minute of them later (#6983)
    market_day, archived = rerun.archive(market, at, symbols, start, end, gone)
    lines = journal(pack, start)
    run = shared.run_record(itertools.chain(pack["market"], never_came(pack["events"])), ended=gone, **parts(
        pack, balance, snapshot, run_journal.settlements(lines, run_journal.published_settlements(lines, end - shared.MILLISECOND_NS))))  # before `end`, as the replay (#6945)
    output, replayed, compared = rerun.replay_and_compare(
        run, market, market_day, archived, pack["source"], manifest["source"]["entry_class"], image_ref, symbols,
        start, end, manifest["config"]["leverage"], balance, output,
        f"{stages or stage_prefix(root)}{run_id}-{secrets.token_hex(4)}", timeout, manifest["market"]["market_day"],
        held=held)
    environment = manifest["config"]["environment"]
    result = {"format": shared.FORMAT, "kind": "live", "run_id": run_id, "environment": environment,
              "note": DEMO_NOTE if environment == "demo" else None, "candidate": manifest["candidate"],
              "source_sha256": manifest["source"]["source_sha256"], "image_ref": image_ref,
              "market_day": market_day, "window": {"start": utc_text(start), "end": utc_text(end)},
              "segment": numbered, "starting_balance_usdt": balance, "replay": replayed, **compared,
              "measures": {"from": utc_text(since) if since is not None else None,
                           "to": utc_text(until) if until is not None else None,
                           **measures(compared, pack["events"], since, until)}}
    state.replace(output / "comparison.json", json.dumps(result, indent=2, sort_keys=True, default=str).encode())
    refusals = {event["client_order_id"]: event["ts_event"] for event in pack["orders"] if event.get("type") in ("OrderRejected", "OrderDenied")}
    unexplained = [{"at": utc_text(at), "at_ns": at, "class": group["class"]}
                   for group in compared["groups"] or [] for at in told(group, refusals)]
    return {"path": str(output / "comparison.json"), "environment": environment, "note": result["note"],
            "segment": numbered, "window": result["window"],
            "market_day": market_day, "summary": result["summary"], "measures": result["measures"],
            "replay": result["replay"], "unexplained": unexplained}
