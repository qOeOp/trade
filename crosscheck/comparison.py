"""An execution run against a replay of its own source on the archive, one tool for Paper and Live
(docs/plans/execution-paths-replan-20261110.zh.md, R3.2; docs/plans/run-reconcile-20261112.zh.md).

Paper (paper.compare) and Live (live.compare) read their run into one record (run_record): the one-minute bars its source
received, the warm-up it received, its native order events, its funding settlements, its equity path and the
contract terms and fee rates it traded at. Each reads the archive's minutes for the run's window (crosscheck.rerun.archive,
with its own refusal) and passes them with that record to crosscheck.rerun.replay_and_compare, then writes comparison.json
with its own keys. The replay runs the run's source on its image over the same window, with the same instruments, leverage and starting balance and the same warm-up (the source's WARMUP, requested at the
window's start), and the membership the run had: to the end of the window's last month, as Paper and Live read it
month by month (engine.membership), not cut at the window's end, and from the moment the run's source heard of a contract's
delisting only to there (engine.load.KnownMembership), so a source that checks an entry's expiry against
it sends the entries of the window's last order lifetime as the run did; it is no trial and writes nothing to a
ledger.

The comparison goes in order: input bars, then decisions (which order, when, at what price and quantity), then
fills, fees and funding, then the equity path.

Orders are compared in groups. Positions are HEDGING, one per entry order (engine.order_rules), so an entry order,
the position it opened and every exit order of that position (its stops, targets and partial exits) are one group.
An exit that filled names its position; an exit that never filled is given to the position it could close (the
latest one opened on its contract and opposite side that still held its quantity). Groups pair per contract and
entry side, nearest entry decision first, within PAIR_NS; inside a pair the entries pair and the exits pair per role
in the order they were sent, so a scale-out's second target meets the other side's second target.

Each group's first difference since its contract's previous agreeing group takes its cause from what the product
knows, in this order (user 2026-11-12): Binance's settlement of a delisted contract (`delisted`: the settlement orders'
client order IDs; #6394), a live bar missing, a live bar late, a longer kline the source received
late (user 2026-11-21), a live bar unlike the archive's, a
warm-up unlike the archive's (while the difference falls within the warm-up's reach), contract terms or fee rates
unlike the replay's, a lone group, order or fill that parts the sides in the window's last minute, Live's entry gate, a Paper run held after an interruption
(its source without the recovery protocol: from the first `resumed` on it sends no entry and withdraws those it had;
user 2026-11-17) while the group was open, or funding Paper's account did not book (`unbooked`: the Sandbox settles
none, while a replay books each settlement into its balance, so an entry sized from equity after one differs): the
group's first difference is its entry's quantity, larger on the run's side when the funding settled before it was a
cost and smaller when it was income (#3717). Live's account books funding at Binance, so for Live it never applies. Only
when none applies is it unexplained, and only an
unexplained difference that the replay made alone (a group or an order only the replay had) is a look-ahead
suspect. Once the paths part, the positions they trade from differ, so each later difference up to the next
agreeing group is a consequence of that first one.

A live bar is late when the run received it more than LATE_NS after Binance sent it (its event time E,
engine.kline_events): only the run's own delay (user 2026-11-18), less its clock's lead (rows.Clock). A bar with no E is neither late nor on
time: it counts as the side connection's gap, with the reason, when that connection was down then (its kline_socket
lines), else as unknown.

A kline longer than a minute is late when the source received it more than engine.realtime.AGGREGATE_LATE_NS after its
close (the run's late_aggregate rows, engine.realtime.MarketRows), or decided without it (its kline_missing rows). A
kline of any period that never came or that Live read from REST counts as one (live.compare.never_came).

A first difference also carries, over the same span, the early bars of its contract with the largest lead (a live bar
the run's clock stamped before its close: that clock was behind the venue's), its unknown bars and those in a gap of the side connection with the reasons, and the bars Binance
itself sent more than LATE_NS after their close with the longest such delay. They are shown, not a cause: they do not
change the attribution or a look-ahead suspect (user 2026-11-14, 2026-11-18).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from bisect import bisect_left, bisect_right
from decimal import Decimal
import itertools
import json
from pathlib import Path

from engine.config import instrument_id, symbol_of, utc_text
from engine.kline_events import KIND as KLINE_EVENTS, LATE_NS, received, sent_times
from ledger import native_reports
from crosscheck import fed
from crosscheck.rows import Clock, Contracts, Sent, late_aggregates
from crosscheck.equity import (LISTED, MILLISECOND_NS, MINUTE_NS, amount, equity_differences,
                           replay_equity, replay_funding, run_funding, text)


FORMAT = "run-comparison@2026-12-31"
ON_TIME_NS = MINUTE_NS  # a decision or fill within one bar of its counterpart is on time
PAIR_NS = 10 * MINUTE_NS  # an uncalibrated example value: entries further apart are different trades
ROLES = {"ENTRY": "entry", "STOP_LOSS": "stop", "TAKE_PROFIT": "target"}
BAR_FIELDS = ("open", "high", "low", "close", "volume")
CAUSES = ("settlement", "missing_bar", "late_bar", "late_aggregate", "bar_mismatch", *fed.VALUES, "warmup", "contract_terms",
          "window_end", "entry_gate", "held", "unbooked_funding")  # in this order
# A contract's bar evidence kinds, each counted as `<kind>_bars` in this order (the summary's). Each is a list or dict of
# bars(), except `published_late`: the live bars Binance sent more than LATE_NS after their close (its `sent`).
BAR_KINDS = ("missing", "late", "late_aggregate", "unknown", "side_down", "published_late", "early", "differing")
CAUSAL_BAR_KINDS = ("missing", "late", "late_aggregate", "differing")  # the bar kinds a group's cause and `first` read
STAGES = ("decision", "fill", "fee", "funding")  # a group's first difference is looked for in this order
TRAILING = ("TRAILING_STOP_MARKET", "TRAILING_STOP_LIMIT")  # the order types whose terms include a trail
TRAIL_TERMS = ("trail", "activation", "trailing_offset", "trailing_offset_type")  # of an order's view (_view)
UNKNOWN = "unknown"  # a trailing stop's trail its events do not carry: never compared equal or unequal
FINAL = {"OrderFilled": "filled", "OrderCanceled": "canceled", "OrderExpired": "expired",
         "OrderRejected": "rejected", "OrderDenied": "denied"}


# Orders and groups

def orders(events: Iterable[Mapping]) -> list[dict]:
    """Each order the native events name, by its first event: {order, instrument, side, type, role (an order that is
    not reduce-only is an entry, engine.order_rules; an exit's from its tags), reduce_only, init_ns, qty (ordered),
    price (its limit), trigger, trail (a trailing stop's (activation_price, trailing_offset, trailing_offset_type);
    UNKNOWN when its events do not carry them; else None), status, position (of its fills), parent, filled (None, or {ts_ns of its first fill, seen_ns: when
    the run's clock took that fill (its ts_init; else ts_ns), qty, px: the quantity-weighted price, commission})}."""
    found: dict[str, dict] = {}
    for event in events:
        name, kind = event.get("client_order_id"), event.get("type")
        if name is None:
            continue
        item = found.setdefault(name, {"order": name, "instrument": event.get("instrument_id"),
                                       "side": event.get("order_side"), "type": event.get("order_type"),
                                       "role": "other", "reduce_only": False, "init_ns": event.get("ts_event"),
                                       "qty": None, "price": None, "trigger": None, "trail": None, "status": "open",
                                       "position": None, "parent": None, "filled": None})
        if kind == "OrderInitialized":
            tags = event.get("tags") or []
            # An OrderInitialized's ts_event is its ts_init; Paper's journal (engine.paper) records only ts_event.
            item.update(side=event.get("order_side"), type=event.get("order_type"),
                        init_ns=event.get("ts_init", event.get("ts_event")),
                        role="entry" if not event.get("reduce_only") else
                        next((ROLES[tag] for tag in tags if tag in ROLES), (tags[0] if tags else "other").lower()),
                        reduce_only=bool(event.get("reduce_only")), qty=amount(event.get("quantity")),
                        price=amount(event.get("price")), trigger=amount(event.get("trigger_price")),
                        # Paper's journal records none (paper.compare adds them from its sealed native events).
                        trail=(amount(event.get("activation_price")), amount(event.get("trailing_offset")),
                               event.get("trailing_offset_type")) if event.get("trailing_offset") is not None
                        else UNKNOWN if str(event.get("order_type")) in TRAILING else None,
                        parent=event.get("parent_order_id"))
        elif kind == "OrderFilled":
            qty, px = amount(event.get("last_qty")), amount(event.get("last_px"))
            assert qty is not None and px is not None, "a Nautilus OrderFilled always carries last_qty and last_px"
            filled = item["filled"] or {"ts_ns": event.get("ts_event"), "seen_ns": event.get("ts_init", event.get("ts_event")),
                                        "qty": Decimal(0), "notional": Decimal(0), "commission": Decimal(0)}
            filled["qty"] += qty
            filled["notional"] += qty * px
            filled["commission"] += amount(event.get("commission")) or Decimal(0)
            item["filled"] = filled
            item["position"] = item["position"] or event.get("position_id")
            item["status"] = "filled"
        elif kind in FINAL:
            item["status"] = FINAL[kind]
    for item in found.values():
        if item["filled"]:
            filled = item["filled"]
            filled["px"] = filled.pop("notional") / filled["qty"]
    return sorted(found.values(), key=lambda item: (item["init_ns"] or 0, item["order"]))


def _opposite(side: str | None) -> str | None:
    return {"BUY": "SELL", "SELL": "BUY"}.get(side or "")


def _start(group: Mapping) -> int:
    first = group["entry"] or group["exits"][0]
    return first["init_ns"] or 0


def groups(found: list[dict]) -> list[dict]:
    """The orders as groups {instrument, side (the position's), entry (None for exits of a position the window did not
    open), exits, position}, by their entry's decision time."""
    result: list[dict] = []
    by_position: dict[str, dict] = {}
    by_order: dict[str, dict] = {}
    for item in found:
        if not item["reduce_only"]:
            opened = {"instrument": item["instrument"], "side": item["side"], "entry": item, "exits": [],
                      "position": item["position"]}
            result.append(opened)
            by_order[item["order"]] = opened
            if item["position"]:
                by_position[item["position"]] = opened
    unplaced: list[dict] = []
    for item in found:
        if not item["reduce_only"]:
            continue
        group: dict | None = by_position.get(item["position"]) if item["position"] else by_order.get(item["parent"] or "")
        if group is None and item["position"]:
            group = {"instrument": item["instrument"], "side": _opposite(item["side"]), "entry": None, "exits": [],
                     "position": item["position"]}
            result.append(group)
            by_position[item["position"]] = group
        if group is None:
            unplaced.append(item)
        else:
            group["exits"].append(item)
    holders = _holders([group for group in result if group["entry"] and group["entry"]["filled"]], unplaced)
    for item, group in zip(unplaced, holders, strict=True):  # an exit that never filled: the position it could close
        if group is None:
            group = {"instrument": item["instrument"], "side": _opposite(item["side"]), "entry": None,
                     "exits": [], "position": None}
            result.append(group)
        group["exits"].append(item)
    for group in result:
        group["exits"].sort(key=_sent)
    return sorted(result, key=lambda group: (_start(group), (group["entry"] or group["exits"][0])["order"]))


def _sent(item: Mapping) -> tuple:
    """An exit's place among its group's: by when it was decided, then, among those decided at the same instant (a
    scale-out's targets), by its terms. Neither the IDs (a replay's are UUIDs) nor the native reports (grouped by ID)
    give the order they were sent in."""
    return (item["init_ns"] or 0, item["price"] if item["price"] is not None else Decimal(-1),
            item["trigger"] if item["trigger"] is not None else Decimal(-1), item["qty"] or Decimal(0), item["order"])


def _holders(opened: list[dict], exits: list[dict]) -> list[dict | None]:
    """Each never-filled exit's group: of `opened` (with a filled entry) the latest on its contract and opposite side,
    opened before the exit was sent, that still held its quantity then (of those filled at one instant, the last);
    else None. Both instants are the run's clock: its decision and the fills as the run took them (seen_ns), not
    the venue's fill time (#5513). One sweep by decision, over the groups still open (#5513: not quadratic)."""
    summed = {}  # per group, when the run took its exits' fills and the quantity they had closed by then
    for group in opened:
        fills = sorted((item["filled"]["seen_ns"] or 0, item["filled"]["qty"]) for item in group["exits"] if item["filled"])
        summed[id(group)] = [at for at, _ in fills], list(itertools.accumulate(qty for _, qty in fills))

    def held(group: Mapping, at: int) -> Decimal:
        times, totals = summed[id(group)]
        count = bisect_right(times, at)
        return group["entry"]["filled"]["qty"] - (totals[count - 1] if count else Decimal(0))

    waiting = deque(sorted(opened, key=lambda group: group["entry"]["filled"]["seen_ns"] or 0))
    open_: dict[tuple, list[dict]] = {}  # per contract and side, the groups opened so far that still hold some
    found: list[dict | None] = [None] * len(exits)
    for index in sorted(range(len(exits)), key=lambda index: exits[index]["init_ns"] or 0):
        exit_, at = exits[index], exits[index]["init_ns"] or 0
        while waiting and (waiting[0]["entry"]["filled"]["seen_ns"] or 0) <= at:
            open_.setdefault((waiting[0]["instrument"], waiting[0]["side"]), []).append(waiting.popleft())
        key = (exit_["instrument"], _opposite(exit_["side"]))
        open_[key] = [group for group in open_.get(key, ()) if held(group, at) > 0]  # a closed group stays closed
        found[index] = next((group for group in reversed(open_[key]) if held(group, at) >= (exit_["qty"] or Decimal(0))),
                            None)
    return found


def _terms_of(order: Mapping | None) -> tuple:
    return (order["type"], order["qty"], order["price"], order["trigger"]) if order else ()


def pair(run: list[dict], replay: list[dict]) -> list[tuple[dict | None, dict | None]]:
    """Run and replay groups paired per contract and side, the nearest entry decisions within PAIR_NS first (an equal
    order before a different one at the same distance); the rest stand alone. By the earlier side's start."""
    def kind(group: Mapping) -> tuple:
        return group["instrument"], group["side"], group["entry"] is None

    starts: dict[tuple, list[tuple[int, int]]] = {}  # each kind's replay groups by start, to find those within PAIR_NS
    for j, other in enumerate(replay):
        starts.setdefault(kind(other), []).append((_start(other), j))
    for held in starts.values():
        held.sort()
    candidates = []
    for i, mine in enumerate(run):
        start, near = _start(mine), starts.get(kind(mine), [])
        for at, j in near[bisect_left(near, (start - PAIR_NS, -1)):bisect_right(near, (start + PAIR_NS, len(replay)))]:
            other = replay[j]
            candidates.append((abs(start - at), _terms_of(mine["entry"]) != _terms_of(other["entry"]), i, j))
    taken_run: set[int] = set()
    taken_replay: set[int] = set()
    pairs: list[tuple[dict | None, dict | None]] = []
    for _, _, i, j in sorted(candidates):
        if i not in taken_run and j not in taken_replay:
            taken_run.add(i)
            taken_replay.add(j)
            pairs.append((run[i], replay[j]))
    pairs += [(mine, None) for i, mine in enumerate(run) if i not in taken_run]
    pairs += [(None, other) for j, other in enumerate(replay) if j not in taken_replay]
    return sorted(pairs, key=lambda p: min(_start(group) for group in p if group))


# Within a group

def _view(order: Mapping | None) -> dict | None:
    if order is None:
        return None
    filled = order["filled"]
    return {"order": order["order"], "type": order["type"], "init": utc_text(order["init_ns"] or 0),
            "init_ns": order["init_ns"], "qty": text(order["qty"]), "price": text(order["price"]),
            "trigger": text(order["trigger"]), "status": order["status"],
            **({"trail": UNKNOWN} if order["trail"] == UNKNOWN else
               {"activation": text(order["trail"][0]), "trailing_offset": text(order["trail"][1]),
                "trailing_offset_type": order["trail"][2]} if order["trail"] else {}),
            "fill": None if not filled else {"ts": utc_text(filled["ts_ns"]), "ts_ns": filled["ts_ns"],
                                             "qty": text(filled["qty"]), "px": text(filled["px"]),
                                             "commission": text(filled["commission"])}}


def _order_rows(run: Mapping | None, replay: Mapping | None) -> list[tuple[dict | None, dict | None]]:
    """The group's orders paired: the entries, then each role's exits in the order they were sent."""
    rows: list[tuple[dict | None, dict | None]] = []
    if (run and run["entry"]) or (replay and replay["entry"]):
        rows.append((run["entry"] if run else None, replay["entry"] if replay else None))
    exits_run = (run or {}).get("exits", [])
    exits_replay = (replay or {}).get("exits", [])
    roles = list(dict.fromkeys(item["role"] for item in [*exits_run, *exits_replay]))
    paired: list[tuple[dict | None, dict | None]] = []
    for role in roles:
        paired += itertools.zip_longest([item for item in exits_run if item["role"] == role],
                                        [item for item in exits_replay if item["role"] == role])
    rows += sorted(paired, key=lambda p: min(item["init_ns"] or 0 for item in p if item))
    return rows


def _row(run: dict | None, replay: dict | None) -> dict:
    """One order pair: its stage (decision, fill, fee) and class (same, time, type, quantity, price, amount,
    run_only, replay_only) of its first difference; `trail_unknown` when a side's trailing terms are UNKNOWN, so
    its terms were not compared."""
    either = run or replay
    assert either is not None
    item = {"role": either["role"], "side": either["side"], "run": _view(run), "replay": _view(replay)}
    if run is None or replay is None:
        stage, kind = "decision", "run_only" if replay is None else "replay_only"
    elif run["type"] != replay["type"]:
        stage, kind = "decision", "type"
    elif abs((run["init_ns"] or 0) - (replay["init_ns"] or 0)) > ON_TIME_NS:
        stage, kind = "decision", "time"
    elif run["qty"] != replay["qty"]:
        stage, kind = "decision", "quantity"
    elif (run["price"], run["trigger"]) != (replay["price"], replay["trigger"]) or (
            UNKNOWN not in (run["trail"], replay["trail"]) and run["trail"] != replay["trail"]):
        stage, kind = "decision", "price"
    elif bool(run["filled"]) != bool(replay["filled"]):
        stage, kind = "fill", "run_only" if run["filled"] else "replay_only"
    elif run["filled"] and abs(run["filled"]["ts_ns"] - replay["filled"]["ts_ns"]) > ON_TIME_NS:
        stage, kind = "fill", "time"
    elif run["filled"] and run["filled"]["qty"] != replay["filled"]["qty"]:
        stage, kind = "fill", "quantity"
    elif run["filled"] and run["filled"]["px"] != replay["filled"]["px"]:
        stage, kind = "fill", "price"
    elif run["filled"] and run["filled"]["commission"] != replay["filled"]["commission"]:
        stage, kind = "fee", "amount"
    else:
        stage, kind = None, "same"
    item |= {"stage": stage, "class": kind}
    if any(side and side["trail"] == UNKNOWN for side in (run, replay)):
        item["trail_unknown"] = True
    if run and replay:
        item["decision_delay_ms"] = ((run["init_ns"] or 0) - (replay["init_ns"] or 0)) // MILLISECOND_NS
        if run["filled"] and replay["filled"]:
            item["delay_ms"] = (run["filled"]["ts_ns"] - replay["filled"]["ts_ns"]) // MILLISECOND_NS
            item["price_bps"] = float((run["filled"]["px"] - replay["filled"]["px"]) / replay["filled"]["px"] * 10_000)
    return item


def _times(item: Mapping) -> list[int]:
    return [value for side in (item["run"], item["replay"]) if side
            for value in (side["init_ns"], (side["fill"] or {}).get("ts_ns")) if value is not None]


def compare_group(run: dict | None, replay: dict | None, run_funding: Mapping[str, Decimal],
                  replay_funding: Mapping[str, Decimal]) -> dict:
    """A group pair's orders, its funding and its first difference: stage, class and the order row it is in."""
    either = run or replay
    assert either is not None
    rows = [_row(a, b) for a, b in _order_rows(run, replay)]
    funding = {"run": text(run_funding.get(run["position"] or "", Decimal(0))) if run else None,
               "replay": text(replay_funding.get(replay["position"] or "", Decimal(0))) if replay else None}
    result: dict = {"instrument": either["instrument"], "side": either["side"],
              "at": utc_text(min(_start(group) for group in (run, replay) if group)),
              "at_ns": min(_start(group) for group in (run, replay) if group),
              "run_position": run["position"] if run else None,
              "replay_position": replay["position"] if replay else None,
              "orders": rows, "funding": funding}
    if run is None or replay is None:
        result |= {"class": "run_only" if replay is None else "replay_only", "stage": "decision", "first": 0}
        return result
    for stage in STAGES[:3]:
        found = next((i for i, item in enumerate(rows) if item["stage"] == stage), None)
        if found is not None:
            return result | {"class": "differs", "stage": stage, "first": found}
    if abs(Decimal(funding["run"] or 0) - Decimal(funding["replay"] or 0)) > native_reports.MONEY:
        return result | {"class": "differs", "stage": "funding", "first": None}
    return result | {"class": "same", "stage": None, "first": None}


def _span(group: Mapping) -> tuple[int, int]:
    """The first and last time a group's orders were sent or filled, on either side."""
    found = [value for item in group["orders"] for value in _times(item)] or [group["at_ns"]]
    return min(found), max(found)


def _arose(group: Mapping) -> int:
    """When a group's sides first parted: the earliest time of an order, or a fill, in which a pair differs. An order both
    sent and one side alone filled parts at that fill, not when it was sent; a fee alone (Live's own rates) parts nothing."""
    found = [at for item in group["orders"] if item["stage"] in ("decision", "fill") for side in (item["run"], item["replay"]) if side
             for at in [side["init_ns"] if item["stage"] == "decision" else (side["fill"] or {}).get("ts_ns")]
             if at is not None]
    return min(found, default=group["at_ns"])


def _alone(group: Mapping, sides: tuple[str, ...]) -> bool:
    """The group's first difference is something only one of `sides` ("run_only", "replay_only") did."""
    if group["class"] in sides:
        return True
    first = group["first"]
    return first is not None and group["orders"][first]["class"] in sides


# Inputs

SPAN = ("bars", "first_ts_event", "last_ts_event")
DIGEST = (*SPAN, "sha256")
# The market rows run_record keeps, by kind, and the key it keeps each under.
RECORD_KINDS = {"bar": "bars", "warmup": "warmup", "kline_socket": "kline_sockets",
                "late_aggregate": "late_aggregates", "kline_missing": "late_aggregates", **fed.RECORDS}


# What bars() and engine.kline_events.received read of a bar and of a kline event.
BAR_KEYS = ("instrument_id", "ts_event", "ts_init", *BAR_FIELDS)
EVENT_KEYS = ("instrument_id", "ts_event", "event_ns")


def run_record(market: Iterable[Mapping], **run) -> dict:
    """A run as compare reads it: from its rows the market rows (engine.realtime.MarketRows: Paper's journal, Live's
    evidence pack; other rows are passed over), its bars, kline events and fed rows (crosscheck.fed) as Contracts, and `run`'s own parts as given:
    side_starts (its processes' starts), events (its native order events), settlements, equity, taken, terms, fees, and
    Paper's held, interrupted, paused and unbooked (its settlements: its account booked none) or Live's gate and
    delisted; `noticed` ({symbol: when (ns) it gave the source the contract's PRE_CLOSE or, never given, ended its membership for the delisting}) is the replay's (crosscheck.rerun)."""
    kept: dict = {"bars": Contracts(BAR_KEYS), "warmup": [], "kline_events": Contracts(EVENT_KEYS), "kline_sockets": [],
                  "late_aggregates": [], **{name: Contracts(keys) for name, keys in fed.KEYS.items()}, "clock": Clock()}
    for row in market:  # one pass keeping the market rows alone: a sealed Paper journal is read, never held (#4783)
        if (into := RECORD_KINDS.get(row["kind"])) is not None:
            kept[into].append(row)
        elif row["kind"] == KLINE_EVENTS:
            for iid, close, sent in sent_times(row):
                kept["kline_events"].append({"instrument_id": iid, "ts_event": close, "event_ns": sent})
                kept["clock"].add(close, sent, row.get("wall_ns"))
    warmup: dict[str, dict[str, dict]] = {}
    for row in kept.pop("warmup"):  # the first of a contract's period is the start's, which its replay warms at; a resume's follow
        warmup.setdefault(row["instrument_id"], {}).setdefault(row["period"], {key: row.get(key) for key in DIGEST})
    return {**kept, "warmup": warmup, **run}


def bars(run_bars: Iterable[Mapping], archive: Mapping[str, list[list]], start: int, end: int,
         events: Iterable[Mapping] = (), sockets: Iterable[Mapping] = (), starts: Iterable[int] = (),
         clock: Clock | None = None) -> dict[str, dict]:
    """Per contract, the one-minute bars the run's source received against the archive's: {missing: closes of
    archive bars no live bar matched, late: closes of live bars received (ts_init) more than LATE_NS after Binance
    sent them (their E in `events`, engine.kline_events) once `clock`'s lead is taken out, unknown: closes of live bars with no E,
    side_down: {close: reason} of those with none while the side connection was down (`sockets`: its kline_socket
    lines, `starts`: the run's process starts, engine.kline_events.received), sent: {close: ns from the close to Binance sending it}, early: {close: ns by which the source's clock stamped
    (ts_init) the live bar before its close}, differing: {close: {field: [live, archive]}}, live_only,
    places: the decimals of the live bars' prices, its instrument's precision, on which the run also received its marks}.

    A bar reaches the source after its close, so an early one means the run's clock was behind the venue's. The
    Sandbox matches a bar at its ts_init, so Paper sees a GTD order expire at that close one bar late (probe
    2026-11-14). Of a minute's bars the first stands: the source drops a repeat (docs/plans/repeated-bar-20261121.zh.md)."""
    live: dict[str, dict[int, Mapping]] = {}
    for line in run_bars:
        if start < line["ts_event"] <= end:
            live.setdefault(symbol_of(line["instrument_id"]), {}).setdefault(line["ts_event"], line)
    sent = received([bar for rows in live.values() for bar in rows.values()], events, sockets, starts)
    result = {}
    for symbol, rows in archive.items():
        stored = {row[1] * MILLISECOND_NS: dict(zip(BAR_FIELDS, row[2:7], strict=True)) for row in rows}
        mine = live.get(symbol, {})
        differing = {}
        for close, bar in stored.items():
            if close in mine:
                fields = {name: [mine[close][name], bar[name]] for name in BAR_FIELDS
                          if Decimal(mine[close][name]) != Decimal(bar[name])}
                if fields:
                    differing[close] = fields
        timing = sent.get(instrument_id(symbol)) or {"late": [], "unknown": [], "side_down": {}, "sent": {}}
        late = [close for close in sorted(timing["late"]) if clock is None or mine[close]["ts_init"] - clock.lead(close)
                > close + MILLISECOND_NS + timing["sent"][close] + LATE_NS]
        early = {close: close - bar["ts_init"] for close, bar in sorted(mine.items())
                 if isinstance(bar.get("ts_init"), int) and bar["ts_init"] < close}
        result[symbol] = {"archive": len(stored), "live": len(mine), "late": late,
                          "unknown": sorted(timing["unknown"]), "side_down": dict(sorted(timing["side_down"].items())),
                          "sent": Sent(timing["sent"].items()), "early": early,
                          "missing": sorted(set(stored) - set(mine)), "live_only": sorted(set(mine) - set(stored)),
                          "differing": differing, "places": {len(bar["close"].partition(".")[2]) for bar in mine.values()}}
    return result


FUNDING_INTERVAL_NS = 8 * 60 * MINUTE_NS  # Binance's longest funding interval


def warmup(received: Mapping[str, Mapping[str, Mapping]], archived: Mapping[str, Mapping[str, Mapping]]) -> dict:
    """Per contract and period, the warm-up the run received against the archive's: {run, archive, same}, and its
    reach: how long after the start its bars stay in the source's window (bars times the period)."""
    from engine.warmup import PERIODS
    result = {}
    for iid, periods in received.items():
        symbol = symbol_of(iid)
        found = {}
        for period, got in periods.items():
            expected = (archived.get(symbol) or {}).get(period)
            found[period] = {"run": dict(got), "archive": expected, "same": expected is not None and all(
                got.get(key) == expected.get(key) for key in SPAN)
                and got.get("sha256") in expected.get("sha256s", ())}
        reach = max(((got.get("bars") or 0) * PERIODS[period] * MINUTE_NS if period in PERIODS else
                     (got.get("last_ts_event") or 0) - (got.get("first_ts_event") or 0) + FUNDING_INTERVAL_NS
                     for period, got in periods.items()), default=0)
        result[symbol] = {"periods": found, "reach_ns": reach, "same": all(item["same"] for item in found.values())}
    return result


def terms(symbols: Iterable[str], run_terms: Mapping[str, Mapping], replay_terms: Mapping[str, Mapping],
          run_fees: Mapping[str, Mapping] | None, replay_fees: Mapping | None) -> dict:
    """Per contract, the run's contract terms and its fee rates on that contract ({symbol: {maker, taker}}) against
    the replay's: {differs: [...] (engine.contract_terms.terms_changed, the replay's as the market's), fees: [...]}; terms either
    side lacks are not compared."""
    from engine.contract_terms import terms_changed

    def fees(symbol: str) -> list[str]:
        run = (run_fees or {}).get(symbol)
        return [f"{name}: run {run.get(name)}, replay {replay_fees.get(name)}"
                for name in ("maker", "taker") if run and replay_fees
                and Decimal(str(run[name])) != Decimal(str(replay_fees[name]))]
    return {symbol: {"differs": terms_changed(dict(replay_terms[symbol]), dict(run_terms[symbol]))
                     if symbol in run_terms and symbol in replay_terms else [], "fees": fees(symbol)}
            for symbol in symbols}


def traded_terms(replay_terms: Mapping[str, Mapping], reports: Path | None) -> dict[str, dict]:
    """The terms the replay's instruments traded on: the market's, with the price increment its export widened to
    where the archive's prices lie off the terms' grid (market.instrument.build_instrument: a current 0.10 tick over
    history on the 0.01 grid), as the replay's input-coverage.json beside its reports records it."""
    found = {symbol: dict(item) for symbol, item in replay_terms.items()}
    coverage = reports.parent / "input-coverage.json" if reports is not None else None
    if coverage is None or not coverage.is_file():
        return found
    for symbol, receipt in (json.loads(coverage.read_text(encoding="utf-8")).get("export_receipts") or {}).items():
        widened = [piece["price_precision"] for piece in receipt.get("pieces") or ()
                   if piece.get("price_precision_widened")]
        if widened and symbol in found:
            found[symbol]["price_increment"] = format(Decimal(1).scaleb(-max(widened)), "f")
    return found


# Attribution

def _within(closes: Sequence[int], since: int, until: int) -> Sequence[int]:
    """The sorted `closes` in (since, until]."""
    return closes[bisect_right(closes, since):bisect_right(closes, until)]


def _gated(group: Mapping, gate: Mapping) -> bool:
    """An entry gate, Live's (engine.live_connection) or Paper's (engine.paper_terms), changed this group: its run entry was sent after a hold, withdrawn
    or denied at a closed gate, decided as the replay's and filled otherwise, or the replay alone decided an entry Live
    refused after holding it or Paper did not send (gate: {released, withdrawn, denied: run client order IDs; refused: the
    decision times of those entries; unsent: (instrument ID, decision time) of Paper's; withheld: client
    order IDs of the entries Paper ended unsent for the contract's halt, scheduled delisting or pool, which it may have
    decided alone; missing: those of the entries it ended unsent while a longer kline had not come (engine.paper_klines); klines: the stamps of all that had
    not). Of the last only what not sending it explains, or waiting for a kline first: the replay decided within a minute from
    the stamp of one, and Paper later than the replay by no more than the minute of waiting and ON_TIME_NS, with the same size
    and prices."""
    entry = next((row for row in group["orders"] if row["run"] and row["run"]["order"] in gate.get("missing", ())), None)
    if entry is not None:
        if entry["class"] == "run_only" or entry["stage"] == "fill":
            return True
        run, replay = entry["run"], entry["replay"]
        return (entry["class"] == "time" and any(at <= replay["init_ns"] < at + MINUTE_NS for at in gate["klines"])
                and 0 < run["init_ns"] - replay["init_ns"] <= MINUTE_NS + ON_TIME_NS
                and all(run.get(term) == replay.get(term) for term in (
                    "qty", "price", "trigger", *(() if entry.get("trail_unknown") else TRAIL_TERMS))))
    gated = {*gate.get("withheld", ()), *gate.get("released", ()), *gate.get("withdrawn", ()), *gate.get("denied", ())}
    entry = next((row for row in group["orders"] if row["run"] and row["run"]["order"] in gated), None)
    if entry is not None:
        # Decided as the replay did, filled otherwise; what follows is its consequence.
        return entry["stage"] == "fill" or entry["class"] == "run_only" and entry["run"]["order"] in gate.get("withheld", ())
    return group["class"] == "replay_only" and any(
        abs(decided - row["replay"]["init_ns"]) <= ON_TIME_NS
        for row in group["orders"] if row["replay"] for decided in (
            *gate.get("refused", ()), *(at for instrument, at in gate.get("unsent", ()) if instrument == group["instrument"])))


def _settled(group: Mapping, delisted: Mapping[str, int]) -> bool:
    """Binance's settlement closed this group's run position, and the group agreed until its contract's delisting time:
    a replay closes the position then, by an order of its own, and the run some minutes later."""
    at = next((delisted[row["run"]["order"]] for row in group["orders"]
               if row["run"] and row["run"]["order"] in delisted), None)
    return (at is not None and group.get("first") is not None
            and min(_times(group["orders"][group["first"]])) >= at - ON_TIME_NS)


def _unbooked_size(group: Mapping, unbooked: Iterable[Mapping], step: Decimal | None) -> Decimal | None:
    """The funding the run's account did not book before the group's entry was decided (settlements: {settlement_ns,
    funding}), when the group's first difference is that entry's quantity and differs the way that funding moves an
    equity-sized entry: larger on the run's side after a cost (negative funding), smaller after income, by no more
    notional than an entry of at most ENTRY_EQUITY_MULTIPLE times equity moves with it, plus one quantity step of
    rounding (`step`, the contract's size increment; unknown, None). Else None."""
    from engine.order_rules import ENTRY_EQUITY_MULTIPLE  # Nautilus, as late_aggregates
    row = group["orders"][group["first"]] if group["stage"] == "decision" and group.get("first") is not None else None
    if (row is None or step is None or row["class"] != "quantity" or row["role"] != "entry"
            or None in (row["run"]["qty"], row["replay"]["qty"])):
        return None
    owed = sum((item["funding"] for item in unbooked
                if item.get("funding") is not None and item["settlement_ns"] <= row["run"]["init_ns"]), Decimal(0))
    run_qty, replay_qty = Decimal(row["run"]["qty"]), Decimal(row["replay"]["qty"])
    price = Decimal(row["run"]["price"] or row["run"]["trigger"] or 0)
    within = abs(run_qty - replay_qty) * price <= ENTRY_EQUITY_MULTIPLE * abs(owed) + step * price
    return owed if owed != 0 and (run_qty > replay_qty) == (owed < 0) and price > 0 and within else None


def attribute(compared: list[dict], found: Mapping[str, dict], warmed: Mapping[str, dict],
              contract: Mapping[str, dict], start: int, end: int, gate: Mapping | None = None,
              received_rows: Mapping[str, Mapping[str, dict]] | None = None, held: int | None = None,
              interrupted: Mapping[str, list[tuple[int, int]]] | None = None,
              unbooked: Iterable[Mapping] = (), steps: Mapping[str, Decimal] | None = None,
              delisted: Mapping[str, int] | None = None) -> list[dict]:
    """Each group pair with its cause when it differs (CAUSES, in order; else unexplained), whether it is a
    look-ahead suspect, or the earlier difference it follows. `held`: when a Paper run of a source without the
    recovery protocol was first held (engine.paper_session; its first `resumed`): from then on it sent no entry and
    withdrew those it had, so a group that reaches past it may differ for that. `interrupted`: per contract, the
    [from, to) of the interruptions it was held over (paper.compare.parts); for a group reaching past `held`,
    the bars missing there are the hold's, not `missing_bar` evidence (every resume misses at least one).
    `unbooked`: the settlements a Paper run's account did not book, `steps` its contracts' size increments
    (_unbooked_size)."""
    unbooked = list(unbooked)
    agreed: dict[str, int] = {}  # the decision of the contract's latest agreeing group
    parted: dict[str, int] = {}  # the contract's first difference since its previous agreeing group
    empty: dict = dict.fromkeys((*BAR_KINDS, "sent"), ())
    sorted_closes: dict[tuple[str, bool], tuple[dict, ...]] = {}  # each contract's closes sorted once, for _within
    for group in compared:
        symbol = symbol_of(group["instrument"])
        first, last = _span(group)
        if group["class"] == "same":
            agreed[symbol] = max(first, agreed.get(symbol, start))
            parted.pop(symbol, None)
            continue
        if symbol in parted:
            group |= {"cause": "consequence", "follows": utc_text(parted[symbol]), "look_ahead_suspect": False}
            continue
        parted[symbol] = first
        # The inputs since the previous agreeing group was decided: that it agreed later, while still open (a
        # concurrent position), shows nothing about the inputs this group's decision read.
        since = agreed.get(symbol, start)
        inputs = found.get(symbol) or empty
        rows = {name: (received_rows or {}).get(name, {}).get(symbol) or empty for name in fed.VALUES}
        after = held is not None and last >= held
        if (symbol, after) not in sorted_closes:
            spans = (interrupted or {}).get(symbol, ()) if after else ()
            listed_in = {**inputs, "late_aggregate": [closed for closed, _, _ in inputs["late_aggregate"]],
                         "missing": [close for close in inputs["missing"] if not any(lo <= close < hi for lo, hi in spans)]}
            sorted_closes[symbol, after] = tuple(
                {kind: item[kind].closes if isinstance(item[kind], Sent) else sorted(item[kind]) for kind in kinds}
                for item, kinds in ((listed_in, ("missing", "late", "late_aggregate", "unknown", "side_down", "early", "differing", "sent")),
                                    *((item, fed.KINDS) for item in rows.values())))
        bars, *others = sorted_closes[symbol, after]
        evidence: dict = {f"{kind}_bars": len(_within(bars[kind], since, last)) for kind in CAUSAL_BAR_KINDS}
        evidence |= {f"{kind}_{name}": len(_within(item[kind], since, last))
                     for name, item in zip(fed.VALUES, others, strict=True) for kind in fed.KINDS}
        listed = [at for item, kinds in ((bars, CAUSAL_BAR_KINDS), *((item, fed.KINDS) for item in others)) for kind in kinds
                  for at in _within(item[kind], since, last)]
        evidence["first"] = utc_text(min(listed)) if listed else None
        warm = warmed.get(symbol)
        evidence["warmup"] = bool(warm and not warm["same"] and first < start + warm["reach_ns"])
        item = contract.get(symbol) or {"differs": [], "fees": []}
        evidence["terms"] = item["differs"] + (item["fees"] if group["stage"] == "fee" else [])
        owed = _unbooked_size(group, unbooked, (steps or {}).get(symbol))
        evidence["unbooked_funding"] = text(owed)
        known = {"settlement": _settled(group, delisted or {}), "missing_bar": evidence["missing_bars"] > 0, "late_bar": evidence["late_bars"] > 0,
                 "late_aggregate": evidence["late_aggregate_bars"] > 0,
                 "bar_mismatch": evidence["differing_bars"] > 0,
                 **{name: any(evidence[f"{kind}_{name}"] for kind in fed.KINDS) for name in fed.VALUES},
                 "warmup": evidence["warmup"],
                 "contract_terms": bool(evidence["terms"]),
                 "window_end": _alone(group, ("run_only", "replay_only")) and _arose(group) >= end - MINUTE_NS, "entry_gate": _gated(group, gate or {}),
                 "held": held is not None and last >= held, "unbooked_funding": owed is not None}
        cause = next((name for name in CAUSES if known[name]), "unexplained")
        if cause == "entry_gate" and group["class"] == "run_only" and not any(row["run"]["fill"] for row in group["orders"]):
            del parted[symbol]  # an entry the run alone decided and never sent changed nothing that a later difference could follow
        early = [inputs["early"][close] for close in _within(bars["early"], since, last)]
        evidence |= {"early_bars": len(early), "early_lead_ms": text(Decimal(max(early)) / MILLISECOND_NS) if early else None}
        published = [inputs["sent"][close] for close in _within(bars["sent"], since, last)]
        down = [inputs["side_down"][close] for close in _within(bars["side_down"], since, last)]
        evidence |= {"unknown_bars": len(_within(bars["unknown"], since, last)),
                     "side_down_bars": len(down), "side_down_reasons": sorted(set(down)),
                     "published_late_bars": sum(delay > LATE_NS for delay in published),
                     "publication_delay_ms": text(Decimal(max(published)) / MILLISECOND_NS) if published else None}
        group |= {"cause": cause, "evidence": evidence,
                  "look_ahead_suspect": cause == "unexplained" and _alone(group, ("replay_only",))}
    return compared


# The whole comparison

def _bar_counts(item: Mapping) -> dict[str, int]:
    """A contract's complete count of each of BAR_KINDS: evidence; `published_late` is never a cause."""
    return {f"{kind}_bars": sum(delay > LATE_NS for delay in item["sent"].values()) if kind == "published_late"
            else len(item[kind]) for kind in BAR_KINDS}


def compare(run: Mapping, replay_events: list[dict] | None, archive: Mapping[str, list[list]],
            reports: Path | None, start: int, end: int, *, archived_warmup: Mapping | None = None,
            replay_terms: Mapping | None = None, replay_fees: Mapping | None = None,
            archived_rows: Mapping[str, fed.Archived] | None = None,
            archived_marks: Callable[[str], Mapping | None] = lambda symbol: None) -> dict:
    """A run against its replay. `run`: {bars, kline_events, clock (rows.Clock), warmup ({instrument: {period: digest}}), each of fed.VALUES (rows received and
    unsubscribes), late_aggregates (late_aggregate rows), events (native order events), settlements (funding), equity
    ([(minute, value)]), unbooked (the settlements its account did not book: Paper's), taken ({minute: the run clock when it took that value}, equity_differences), terms ({symbol:
    terms}), fees ({symbol: {maker, taker}}), delisted ({client order ID of a settlement
    order: its contract's delisting time in ns}), ended (Paper's delisted contracts: {symbol: [when (ns), price it
    settled at or None]})}.
    `archived_marks`: a contract's {minute: the archive's MARK close}, read only when a minute asks (#4966), for equity mark-rounding attribution (mark_rounding).
    `replay_events` None means the replay wrote no order events: its orders are unknown, not none."""
    run_bars = Contracts.of(run.get("bars") or [], BAR_KEYS)
    run_events = Contracts.of(run.get("kline_events") or [], EVENT_KEYS)
    sockets, starts = run.get("kline_sockets") or [], run.get("side_starts") or []
    found: dict[str, dict] = {}
    ended = {symbol: when for symbol, (when, _) in (run.get("ended") or {}).items()}  # a delisted contract's bars end there
    for symbol in archive:  # a contract at a time: its bars, kline events and archived minutes (#4783)
        found |= bars(run_bars.of_contract(symbol), {symbol: archive[symbol]}, start, min(end, ended.get(symbol, end)),
                      run_events.of_contract(symbol), sockets, starts, run.get("clock"))
    aggregates = late_aggregates(run.get("late_aggregates") or [], start, end)
    for symbol, item in found.items():
        item["late_aggregate"] = aggregates.get(symbol, [])
    warmed = warmup(run.get("warmup") or {}, archived_warmup or {})
    received_rows: dict[str, dict[str, dict]] = {}
    for name, keys in fed.KEYS.items():
        rows, stored = Contracts.of(run.get(name) or [], keys), (archived_rows or {}).get(name) or fed.Archived()
        received_rows[name] = {symbol: item for held in rows.symbols()
                               for symbol, item in fed.compare(name, rows.of_contract(held), stored, end).items()}
    contract = terms(sorted(archive), run.get("terms") or {}, traded_terms(replay_terms or {}, reports), run.get("fees"),
                     replay_fees)
    counts = {symbol: _bar_counts(item) for symbol, item in found.items()}
    inputs = {symbol: {"bars": {**{key: item[key] for key in ("archive", "live")},
                                # The lists stop at LISTED; the counts are complete.
                                **counts[symbol],
                                "missing": [utc_text(close) for close in item["missing"][:LISTED]],
                                "late": [utc_text(close) for close in item["late"][:LISTED]],
                                "late_aggregate": [{"bar_type": kind, "bucket_end": utc_text(closed),
                                                    "late_ms": text(Decimal(late) / MILLISECOND_NS)}
                                                   for closed, kind, late in item["late_aggregate"][:LISTED]],
                                "unknown": [utc_text(close) for close in item["unknown"][:LISTED]],
                                "side_down": [{"close": utc_text(close), "reason": reason}
                                              for close, reason in list(item["side_down"].items())[:LISTED]],
                                "published_late": [{"close": utc_text(close), "delay_ms": text(Decimal(delay) / MILLISECOND_NS)}
                                                   for close, delay in item["sent"].items() if delay > LATE_NS][:LISTED],
                                "early": [{"close": utc_text(close), "lead_ms": text(Decimal(lead) / MILLISECOND_NS)}
                                          for close, lead in list(item["early"].items())[:LISTED]],
                                "live_only": [utc_text(close) for close in item["live_only"][:LISTED]],
                                "differing": [{"close": utc_text(close), "fields": fields}
                                              for close, fields in list(item["differing"].items())[:LISTED]]},
                       **{name: fed.listed(name, item.get(symbol)) for name, item in received_rows.items()},
                       "warmup": warmed.get(symbol), "terms": contract.get(symbol)}
              for symbol, item in found.items()}
    run_orders = orders(run.get("events") or [])
    summary: dict = {"run_orders": len(run_orders), "run_fills": sum(bool(item["filled"]) for item in run_orders),
               **{f"{kind}_bars": sum(item[f"{kind}_bars"] for item in counts.values()) for kind in BAR_KINDS},
               **{f"{kind}_{name}": sum(len(item[kind]) for item in found_rows.values())
                  for name, found_rows in received_rows.items() for kind in fed.KINDS},
               "warmup_differs": sum(not item["same"] for item in warmed.values()),
               "terms_differ": sum(bool(item["differs"] or item["fees"]) for item in contract.values())}
    compared = None
    if replay_events is None:
        summary |= dict.fromkeys(("replay_orders", "replay_fills", "groups", "same", "differs", "run_only",
                                  "replay_only", "consequences", "look_ahead_suspects", "trail_unknown"))
    else:
        replay_orders = orders(replay_events)
        mine, theirs = run_funding(run.get("settlements") or []), replay_funding(reports)
        compared = attribute([compare_group(a, b, mine, theirs) for a, b in pair(groups(run_orders), groups(replay_orders))],
                             found, warmed, contract, start, end, run.get("gate"), received_rows, run.get("held"),
                             run.get("interrupted"), run.get("unbooked") or (),
                             {symbol: Decimal(str(item["size_increment"])) for symbol, item in (run.get("terms") or {}).items()
                              if item.get("size_increment") is not None}, run.get("delisted"))
        summary |= {"replay_orders": len(replay_orders),
                    "replay_fills": sum(bool(item["filled"]) for item in replay_orders),
                    "groups": len(compared),
                    **{kind: sum(group["class"] == kind for group in compared)
                       for kind in ("same", "differs", "run_only", "replay_only")},
                    "consequences": sum(group.get("cause") == "consequence" for group in compared),
                    "look_ahead_suspects": sum(bool(group.get("look_ahead_suspect")) for group in compared),
                    # Order pairs whose trailing terms a side's events did not carry (a Paper run with no sealed
                    # native events: a crash, a preliminary --until comparison), compared without them.
                    "trail_unknown": sum(bool(item.get("trail_unknown")) for group in compared
                                         for item in group["orders"])}
    run_equity = [(minute, value) for minute, value in run.get("equity") or [] if start <= minute < end]
    equity: dict[str, list] = {"run": [[minute, str(value)] for minute, value in run_equity],
              "replay": replay_equity(reports, [minute for minute, _ in run_equity])
              if reports and (reports / "account.csv").is_file() else []}
    replayed = {minute: Decimal(value) for minute, value in equity["replay"]}
    gaps = [abs(value - replayed[minute]) for minute, value in run_equity if minute in replayed]
    summary["equity_max_difference"] = str(max(gaps)) if gaps else None
    explained = equity_differences(run_equity, replayed, compared, run.get("taken") or {}, run.get("paused") or (),
                                   archived_marks, {symbol: next(iter(item["places"])) for symbol, item in found.items()
                                                    if len(item["places"]) == 1})
    # The list stops at LISTED, those with no known cause first; the count is complete.
    equity["differences"] = sorted(explained, key=lambda item: item["cause"] != "unexplained")[:LISTED]
    summary["equity_unexplained_minutes"] = sum(item["cause"] == "unexplained" for item in explained)
    return {"summary": summary, "inputs": inputs, "groups": compared, "equity": equity}
