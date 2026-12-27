"""Audit native report integrity for every native run, and reconcile its reported economics in Paper's seal audit.

Besides reconciling the reports, the audit replays the native order event history and refuses a
run in which a position stays larger than its working reduce-only stop orders for more than one
one-minute execution bar (every source declares ``USES_STOP_LOSS = True``), and checks that
every contract terminated without a settlement price was flat with no working order before its
termination. Outside receipt-derived entry membership, only native reduce-only orders may operate;
old entries must have no unfilled remainder. Strategy geometry belongs in ``replay_integrity_findings``.
Every finding starts with a code of FINDINGS.
"""

from __future__ import annotations

import argparse
import ast
import bisect
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import sys
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import TypedDict

import pandas as pd

from engine import audit_prices, protection as stop_coverage
from engine.config import MARK_CARRY_MAX_MINUTES, MINUTE_NS, Refusal, parse_window
from engine.load import LIFECYCLE_COUNTS, entry_windows, lifecycle_events, run_end, strategy_id, trading_end
from engine.native_csv import dict_reader, refusal_reasons


ORDER_EVENTS = "order_events.jsonl.gz"
REPORTS = ("summary.json", "orders.csv", "fills.csv", "positions.csv", "account.csv", "returns_series.csv",
           ORDER_EVENTS)
COVERAGE = "input-coverage.json"  # the coverage receipt, in the report directory's parent
TERMINAL = {"FILLED", "CANCELED", "EXPIRED", "DENIED", "REJECTED"}
OPEN = {"ACCEPTED", "PARTIALLY_FILLED", "SUBMITTED", "PENDING_UPDATE"}
ENDING_EVENTS = {"OrderCanceled": "CANCELED", "OrderExpired": "EXPIRED",
                 "OrderDenied": "DENIED", "OrderRejected": "REJECTED"}
# Native status after an order event (engine.uncovered_intervals); a pending request remembers the status it returns to.
STATUS_EVENTS = {"OrderSubmitted": "SUBMITTED", "OrderAccepted": "ACCEPTED", "OrderTriggered": "TRIGGERED",
                 "OrderEmulated": "EMULATED", "OrderReleased": "RELEASED"}
PENDING_EVENTS = {"OrderPendingUpdate": "PENDING_UPDATE", "OrderPendingCancel": "PENDING_CANCEL"}
PASSIVE_EVENTS = {"OrderSubmitted", "OrderEmulated", "OrderReleased", "OrderTriggered", "OrderPendingUpdate",
                  "OrderPendingCancel", "OrderModifyRejected", "OrderCancelRejected"}


FINDINGS: dict[str, str] = {
    "REPORT_FIELDS_MISSING": "A report lacks a required column or scope field.",
    "ORDER_STATUS_UNKNOWN": "An order status is neither a known terminal nor an in-flight status.",
    "IDENTITY_MISSING_OR_DUPLICATED": "A client order, fill event or position ID is empty or repeats.",
    "ORDER_LINK_INVALID": "A contingent link names a missing order, the order itself or another scope.",
    "INTEGRITY_REPORTED_FAILED": "The summary reports an integrity failure, or orders were denied or rejected.",
    "DENIED_REJECTED_COUNT_MISMATCH": "The denied or rejected order counts differ from the summary.",
    "LIFECYCLE_COVERAGE_MISSING": "The summary counts lifecycle events but the coverage receipt is missing.",
    "ORDER_FILL_MISMATCH": "A fill has no unique order of its scope, quantities or commissions differ, a FILLED order "
                           "is not complete, or a quantity, price or side is invalid.",
    "POSITION_FILL_COVERAGE_MISMATCH": "Position events do not cover every fill exactly once, or quantities, links "
                                       "or commissions differ from the fills.",
    "FUNDING_BALANCE_MISMATCH": "An adjustment is not FUNDING, or funding differs from the account balance change.",
    "ACCOUNT_REPORT_INCONSISTENT": "total != locked + free, another currency or account, time disorder or no rows.",
    "SUMMARY_TOTALS_MISMATCH": "Starting balance, realized PnL, flat final equity or closed counts differ from the "
                               "summary.",
    **audit_prices.FINDINGS,
    "REPORT_PAYLOAD_INVALID": "A report value does not parse, a report does not read, or the order event "
                              "history cannot be replayed (EVENT_PAYLOAD_INVALID).",
    "TRADE_START_INVALID": "Runner-owned per-strategy trading starts are missing, invalid or inconsistent with inputs.",
    "ORDER_BEFORE_TRADE_START": "An order was submitted or emulated before its strategy instance's trading start.",
    "ENTRY_SCOPE_INVALID": "The trusted membership/lifecycle scope or a native reduce-only flag is missing or invalid.",
    "ENTRY_ORDER_OUTSIDE_MEMBERSHIP": "A non-reduce-only order was submitted, filled or left working outside its entry intervals.",
    "EVENT_ORDER_SET_MISMATCH": "The event history and the orders report hold different orders.",
    "EVENT_NOT_INITIALIZED": "An order's events do not start with exactly one initialization.",
    "EVENT_OUT_OF_ORDER": "An order's events go back in time.",
    "EVENT_SCOPE_CHANGED": "An order's events change strategy, instrument or account.",
    "EVENT_ORDER_STATE_MISMATCH": "The event history's status, quantity, filled quantity, side or type differs from "
                                  "the orders report.",
    "EVENT_FILL_MISMATCH": "The event history's fills differ from the fills report.",
    "UNPROTECTED_POSITION": "A position exceeded its working stops for longer than one execution bar without a closing stop's fill; "
                            "none is asked of a contract from the delisting its Paper run recorded.",
    "LIFECYCLE_NATIVE_COUNT_INVALID": "A native lifecycle count is not a nonnegative integer, or an instance repeats.",
    "LIFECYCLE_BUNDLE_MISSING": "Native lifecycle events exist but the inputs name no lifecycle bundle.",
    "LIFECYCLE_COVERAGE_MISMATCH": "The coverage receipt's format, window or market day differs from the summary.",
    "LIFECYCLE_COUNT_MISMATCH": "Receipt, episode and native lifecycle counts disagree.",
    "LIFECYCLE_EVENT_INVALID": "A lifecycle event is not native, has inconsistent clocks or an invalid close.",
    "LIFECYCLE_DUPLICATE_EVENT": "A termination of one type, instance and time appears twice.",
    "LIFECYCLE_EVIDENCE_INCONSISTENT": "Positions do not cover a terminated contract's fills exactly once, or its "
                                       "event fills differ from the fills report.",
    "POSITION_OPEN_AT_TERMINATION": "A native position was not flat before an unpriced termination (noticed or derived).",
    "ORDER_OPEN_AT_TERMINATION": "An order was not filled or ended before an unpriced termination (noticed or "
                                 "derived); an update or cancel request alone does not end it.",
    "DATA_ENDS_WITHOUT_TERMINATION": "A contract's bars end more than the MARK carry limit before the window's end "
                                     "and before its termination (or it has none): its lifecycle's, or "
                                     "the delisting its Paper run recorded.",
    "LATE_ORDER_EVENT": "An order of a terminated contract was created at or after its termination, or (without "
                        "a settlement price) has events at or after it.",
}


# The auditor's own outcomes (engine.audit_main): exit 2 without a result, or exit 1 with findings.
AUDIT_REFUSALS: dict[str, str] = {
    "REPORTS_INCOMPLETE": "A required report or the order event history is missing or empty; nothing is audited.",
    "SUMMARY_UNREADABLE": "summary.json is missing, unreadable or not a JSON object; nothing is audited.",
    "AUDIT_FINDINGS": "The audit result holds findings; it was written.",
}


def outcome(code: str, detail: str) -> str:
    AUDIT_REFUSALS[code]
    return f"{code}: {detail}"


def finding(code: str, detail: str) -> str:
    """One finding: a catalogued code and its locating detail."""
    FINDINGS[code]  # an uncatalogued code is a KeyError
    return f"{code}: {detail}"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _decimal(value) -> Decimal:
    return Decimal(str(value))


def _rows(run: Path, name: str) -> list[dict]:
    with (run / f"{name}.csv").open(newline="") as stream:
        return list(dict_reader(stream))


def _list(value: str) -> list:
    result = ast.literal_eval(value) if value else []
    if not isinstance(result, list):
        raise ValueError("native report list field is not a list")
    return result


def _money(value: str) -> Decimal:
    amount, currency = value.split()
    if currency != "USDT":
        raise ValueError("native R1 report money must use USDT")
    result = _decimal(amount)
    if not result.is_finite():
        raise ValueError("native report money is not finite")
    return result


def _quantity(value: str) -> Decimal:
    result = _decimal(value)
    if not result.is_finite() or result < 0:
        raise ValueError("native report quantity is negative or not finite")
    return result


def _scope(row: dict) -> tuple:
    return tuple(row[name] for name in ("strategy_id", "instrument_id", "account_id"))


def _order_scope_matches(left: dict, right: dict) -> bool:
    # Dormant OTO children have no account_id until Nautilus activates them.
    return (all(left[name] == right[name] for name in ("strategy_id", "instrument_id"))
            and (not left["account_id"] or not right["account_id"]
                 or left["account_id"] == right["account_id"]))


def _ns_utc(value: int) -> str:
    return pd.Timestamp(value, tz="UTC").isoformat()


def read_order_events(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def submission_findings(events: list[dict], summary: dict, coverage: dict | None = None) -> list[str]:
    """engine.submission_findings: native submissions obey their submitting instance's runner-owned start.

    Initialization is preparation, not submission. OrderEmulated is the native acknowledgement of
    submission to the emulator, which need not produce OrderSubmitted until much later (or ever).
    """
    starts = summary.get("trade_start_by_strategy")
    try:
        window = parse_window(summary["input_start_utc"], summary["period_start_utc"], summary["period_end_utc"])
        if not isinstance(starts, dict) or not starts:
            raise ValueError("summary has no runner-owned trade_start_by_strategy")
        if any(not isinstance(key, str) or not key or type(value) is not int
               or not window.trade_start_ns <= value < window.end_ns for key, value in starts.items()):
            raise ValueError("instance starts must be integer nanoseconds inside the trading window")
        if coverage is not None:
            config = coverage["effective_config"]
            trusted = parse_window(config["start"], config["trade_start"], config["end"])
            if trusted != window:
                raise ValueError("summary window differs from the input coverage receipt")
            expected = {}
            for symbol, receipt in coverage["export_receipts"].items():
                for piece in receipt["pieces"]:
                    key = strategy_id(symbol, piece.get("index"))
                    if key in expected:
                        raise ValueError(f"duplicate exported strategy instance {key}")
                    expected[key] = max(window.trade_start_ns, (piece.get("episode") or {}).get("start_ns") or 0)
            if any(key not in expected or value < expected[key] for key, value in starts.items()):
                raise ValueError("instance start has no exported identity or precedes its listing")
    except (Refusal, KeyError, TypeError, ValueError, AttributeError) as exc:
        return [finding("TRADE_START_INVALID", str(exc))]
    findings, seen = [], set()
    for event in events:
        if event["type"] not in {"OrderSubmitted", "OrderEmulated"}:
            continue
        strategy, order = event["strategy_id"], event["client_order_id"]
        if order in seen:
            continue
        start = starts.get(strategy)
        if start is None:
            findings.append(finding("TRADE_START_INVALID", f"{order} submitted by unplanned instance {strategy}"))
            seen.add(order)
        elif int(event["ts_event"]) < start:
            findings.append(finding("ORDER_BEFORE_TRADE_START", f"{order} ({strategy}, {event['instrument_id']}) "
                                    f"{event['type']} at {_ns_utc(int(event['ts_event']))}, "
                                    f"before {_ns_utc(start)}"))
            seen.add(order)
    return findings


# On a live clock a venue's own cancel of a reduce-only order may precede the strategy's cancel request by at most this
# (user 2026-11-13, Paper seal audit option A for EVENT_OUT_OF_ORDER).
VENUE_CANCEL_LEAD_MAX_NS = 10**9


def venue_cancel_lead(order_events: list[dict], fills_ns: list[int]) -> int | None:
    """engine.venue_cancel_lead: on a live clock (Paper's Sandbox) the venue cancels a reduce-only order itself once a
    fill closes its position, and the strategy, called on that fill before the queued cancel reaches its cache, asks
    to cancel it too: the order's last two events are its OrderPendingCancel and the venue's earlier-stamped
    OrderCanceled. Returns how far the cancel precedes the request when that is the order's only step back in time,
    the order is reduce-only, the cancel is stamped no earlier than the latest fill on its contract before the request
    (`fills_ns`, sorted) and at most VENUE_CANCEL_LEAD_MAX_NS before it; else None."""
    if len(order_events) < 3 or order_events[0].get("reduce_only") is not True:
        return None
    request, cancel = order_events[-2:]
    if (request["type"], cancel["type"]) != ("OrderPendingCancel", "OrderCanceled"):
        return None
    if any(int(left["ts_event"]) > int(right["ts_event"]) for left, right in pairwise(order_events[:-1])):
        return None
    requested, canceled = int(request["ts_event"]), int(cancel["ts_event"])
    at = bisect.bisect_left(fills_ns, requested)
    if at == 0 or canceled < fills_ns[at - 1] or not 0 < requested - canceled <= VENUE_CANCEL_LEAD_MAX_NS:
        return None
    return requested - canceled


def venue_updates_before_cancel(order_events: list[dict], fills_ns: list[int]) -> bool:
    """engine.venue_updates_before_cancel: on a live clock (Paper's Sandbox) the venue resizes a working reduce-only
    order after each partial fill of a burst while the strategy queues cancel requests (each resize returns the order
    to ACCEPTED, so later fills in the burst can queue another): OrderUpdated events are recorded after one or more
    OrderPendingCancel requests with earlier stamps. True when that is the order's only step back in time (in order
    once those requests follow those updates), reduce-only, ending OrderCanceled, and each update follows a fill on its
    contract (`fills_ns`, sorted) within VENUE_CANCEL_LEAD_MAX_NS of the latest request."""
    if order_events[0].get("reduce_only") is not True or order_events[-1]["type"] != "OrderCanceled":
        return False
    first = next((index for index, event in enumerate(order_events) if event["type"] == "OrderPendingCancel"), None)
    if first is None or any(event["type"] not in ("OrderPendingCancel", "OrderUpdated") for event in order_events[first:-1]):
        return False
    requests = [event for event in order_events[first:-1] if event["type"] == "OrderPendingCancel"]
    updates = [event for event in order_events[first:-1] if event["type"] == "OrderUpdated"]
    ordered = [*order_events[:first], *updates, *requests, order_events[-1]]
    if not updates or any(int(left["ts_event"]) > int(right["ts_event"]) for left, right in pairwise(ordered)):
        return False
    latest = int(requests[-1]["ts_event"])
    return all((at := bisect.bisect_right(fills_ns, int(update["ts_event"]))) > 0
               and latest - fills_ns[at - 1] <= VENUE_CANCEL_LEAD_MAX_NS for update in updates)


def event_report_findings(events: list[dict], orders: list[dict], fills: list[dict],
                          venue_cancels: list[int] | None = None) -> list[str]:
    """engine.event_report_findings: the event history holds exactly the reported orders and fills. With
    `venue_cancels` (a live clock) an order whose only step back in time is a venue's cancel crossing the strategy's
    request (venue_cancel_lead; its lead is appended there) or the venue's resizing during a fill burst crossing it
    (venue_updates_before_cancel) is no finding."""
    history: defaultdict[str, list] = defaultdict(list)
    fills_ns: defaultdict[str, list[int]] = defaultdict(list)  # each contract's fill times
    for event in events:
        history[event["client_order_id"]].append(event)
        if event["type"] == "OrderFilled":
            fills_ns[event["instrument_id"]].append(int(event["ts_event"]))
    for times in fills_ns.values():
        times.sort()
    reported = {row["client_order_id"]: row for row in orders}
    findings = [finding("EVENT_ORDER_SET_MISMATCH", f"{identity} is in only one of the event history and the orders "
                                                    "report") for identity in sorted(set(history) ^ set(reported))]
    for identity, order_events in history.items():
        first, row = order_events[0], reported.get(identity)
        if first["type"] != "OrderInitialized" or any(
                event["type"] == "OrderInitialized" for event in order_events[1:]):
            findings.append(finding("EVENT_NOT_INITIALIZED", f"{identity} does not start with one initialization"))
            continue
        if any(int(left["ts_event"]) > int(right["ts_event"]) for left, right in pairwise(order_events)):
            contract_fills = fills_ns[first["instrument_id"]]
            lead = None if venue_cancels is None else venue_cancel_lead(order_events, contract_fills)
            if venue_cancels is not None and lead is not None:
                venue_cancels.append(lead)
            elif venue_cancels is None or not venue_updates_before_cancel(order_events, contract_fills):
                findings.append(finding("EVENT_OUT_OF_ORDER", f"{identity} events go back in time"))
        accounts = {event.get("account_id") for event in order_events if event.get("account_id")}
        if any((event["strategy_id"], event["instrument_id"]) != (first["strategy_id"], first["instrument_id"])
               for event in order_events) or len(accounts) > 1:
            findings.append(finding("EVENT_SCOPE_CHANGED", f"{identity} events change scope"))
        if row is None:
            continue
        quantity = _quantity(first["quantity"])
        for event in order_events:
            if event["type"] == "OrderUpdated" and event.get("quantity") is not None:
                quantity = _quantity(event["quantity"])
        filled = sum((_quantity(event["last_qty"]) for event in order_events if event["type"] == "OrderFilled"),
                     Decimal(0))
        ended = [ENDING_EVENTS[event["type"]] for event in order_events if event["type"] in ENDING_EVENTS]
        status = row["status"]
        if (quantity != _quantity(row["quantity"]) or filled != _quantity(row["filled_qty"])
                or (first["strategy_id"], first["instrument_id"]) != (row["strategy_id"], row["instrument_id"])
                or first["order_side"] != row["side"] or first["order_type"] != row["type"]
                or ("is_reduce_only" in row and row["is_reduce_only"] != str(first.get("reduce_only")))
                or (status in ENDING_EVENTS.values()) != bool(ended)
                or (ended and ended[-1] != status)):
            findings.append(finding("EVENT_ORDER_STATE_MISMATCH", f"{identity} event history differs from the "
                                                                  "orders report"))
    event_fills = {event["event_id"]: event for event in events if event["type"] == "OrderFilled"}
    reported_fills = {row["event_id"]: row for row in fills}
    for event_id in sorted(set(event_fills) ^ set(reported_fills)):
        found = event_fills.get(event_id) or reported_fills[event_id]  # in exactly one of the two
        findings.append(finding("EVENT_FILL_MISMATCH", f"fill {event_id} (order {found['client_order_id']}, trade "
                                                       f"{found['trade_id']}) is in only one of the event history "
                                                       "and the fills report"))
    for event_id, event in event_fills.items():
        row = reported_fills.get(event_id)
        if row is not None and ((event["client_order_id"], event["trade_id"], _quantity(event["last_qty"]),
                                 int(event["ts_event"])) != (row["client_order_id"], row["trade_id"],
                                                             _quantity(row["last_qty"]),
                                                             pd.Timestamp(row["ts_event"]).value)):
            findings.append(finding("EVENT_FILL_MISMATCH", f"fill {event_id} (order {event['client_order_id']}, "
                                                           f"trade {event['trade_id']}) differs from the fills report"))
    return findings


class EventPayloadInvalid(ValueError):
    """EVENT_PAYLOAD_INVALID: the order event history cannot be replayed (an unknown event type, a non-positive quantity,
    an invalid side or an order without its initialization); engine.protection records it as REPORT_PAYLOAD_INVALID."""

    def __init__(self, detail: str):
        super().__init__(f"EVENT_PAYLOAD_INVALID: {detail}")


def _positive(value: str, what: str) -> Decimal:
    quantity = _quantity(value)
    if quantity <= 0:
        raise EventPayloadInvalid(f"{what} {value} is not positive")
    return quantity


def uncovered_intervals(events: list[dict], end_ns: int, bar_delay_ns: int = 0, delisted: dict | None = None) -> list[dict]:
    """engine.uncovered_intervals: intervals longer than one bar (and `bar_delay_ns` while a stop closes the side, as Gaps)
    in which a strategy's positions on one side of a contract exceed the working reduce-only stops that close that side.

    Positions are HEDGING, several to a contract (engine.order_rules). Native order events name a fill's position but
    not a resting stop's, so positions and stops are summed per (strategy, contract, side); order rule 3 keeps one
    position's stops within its quantity, so a covered side covers each of its positions (engine.protection). A
    timestamp's events are applied together (a position's fills summed, its side the net fill's if it was flat) and the
    state read after them, so nothing depends on the order of different orders' events within one nanosecond. Each
    order's native status is rebuilt from its events and coverage is engine.protection's: a stop covers its unfilled
    quantity while ACCEPTED, and once one is triggered each stop fill of a side's only position starts the interval
    again (filling). Indexes keep a timestamp to its own sides' live state. A contract of `delisted` ({ID: when}) ends then.
    """
    Side = tuple[str, str, str]  # strategy, contract, LONG or SHORT
    held_by: defaultdict[str, Decimal] = defaultdict(Decimal)  # position ID -> its open quantity
    side_of: dict[str, Side] = {}  # position ID -> its side, from its first fill
    opened_by: defaultdict[str, list[str]] = defaultdict(list)  # position ID -> the orders filled into it
    open_on: defaultdict[Side, set[str]] = defaultdict(set)  # side -> its positions with an open quantity
    resting: defaultdict[tuple[str, str], dict[str, int]] = defaultdict(dict)  # contract -> its stops that may yet fill
    previous_stops: defaultdict[Side, set[str]] = defaultdict(set)
    uncovered: dict[Side, dict] = {}
    orders: dict[str, dict] = {}
    intervals: list[dict] = []

    def close(scope, end, open_at_end=False):
        value, end = uncovered.pop(scope), min(end, (delisted or {}).get(scope[1], end))
        if end - value["start_ns"] > stop_coverage.ALLOWANCE_NS + (bar_delay_ns if value.pop("closing") else 0):
            intervals.append({**value, "end_ns": end, "open_at_end": open_at_end})

    timeline = defaultdict(list)
    for event in events:
        timeline[int(event["ts_event"])].append(event)
    for timestamp in sorted(timeline):
        touched: set[Side] = set()
        stopped: list[list[str]] = []  # the positions a stop filled into now, each as a side's only one (open_ids)
        moves: defaultdict[str, list] = defaultdict(list)  # position ID -> its fills now: (scope, bought, order)
        for event in timeline[timestamp]:
            kind, identity = event["type"], event["client_order_id"]
            if kind == "OrderInitialized":
                if event["order_side"] not in ("BUY", "SELL"):
                    raise EventPayloadInvalid(f"{identity} has side {event['order_side']!r}")
                orders[identity] = {"scope": (event["strategy_id"], event["instrument_id"]),
                                    "side": event["order_side"], "type": event["order_type"],
                                    "reduce_only": event["reduce_only"] is True,
                                    "quantity": _positive(event["quantity"], f"{identity} quantity"),
                                    "filled": Decimal(0), "status": "INITIALIZED", "previous": None,
                                    "number": orders[identity]["number"] if identity in orders else len(orders)}
            if identity not in orders:
                raise EventPayloadInvalid(f"{identity} has a {kind} before its initialization")
            order = orders[identity]
            touched.update((*order["scope"], side) for side in ("LONG", "SHORT"))
            if kind in STATUS_EVENTS:
                order["status"] = STATUS_EVENTS[kind]
            elif kind in PENDING_EVENTS:
                order["previous"], order["status"] = order["status"], PENDING_EVENTS[kind]
            elif kind in ("OrderModifyRejected", "OrderCancelRejected") and order["previous"] is not None:
                order["status"], order["previous"] = order["previous"], None
            elif kind == "OrderUpdated":
                if event.get("quantity") is not None:
                    order["quantity"] = _positive(event["quantity"], f"{identity} quantity")
                if order["status"] == "PENDING_UPDATE" and order["previous"] is not None:
                    order["status"], order["previous"] = order["previous"], None
            elif kind == "OrderFilled":
                if event["order_side"] not in ("BUY", "SELL"):
                    raise EventPayloadInvalid(f"a fill of {identity} has side {event['order_side']!r}")
                position_id = event.get("position_id")
                if not position_id:
                    raise EventPayloadInvalid(f"a fill of {identity} names no position")
                quantity = _positive(event["last_qty"], f"a fill of {identity}")
                order["filled"] += quantity
                if order["reduce_only"] and order["type"] in stop_coverage.STOP_TYPES:
                    stopped.append([position_id])
                order["status"] = "FILLED" if order["filled"] >= order["quantity"] else "PARTIALLY_FILLED"
                moves[position_id].append((order["scope"], quantity if event["order_side"] == "BUY" else -quantity, identity))
            elif kind in ENDING_EVENTS:
                order["status"] = ENDING_EVENTS[kind]
            elif kind not in PASSIVE_EVENTS | {"OrderInitialized"}:
                raise EventPayloadInvalid(f"unknown native order event type {kind}")
            resting[order["scope"]].pop(identity, None)
            if (order["reduce_only"] and order["type"] in stop_coverage.STOP_TYPES
                    and order["status"] in ("ACCEPTED", *stop_coverage.TRIGGERED) and order["quantity"] - order["filled"] > 0):
                resting[order["scope"]][identity] = order["number"]
        for position_id, fills in sorted(moves.items()):
            bought = sum((fill[1] for fill in fills), Decimal(0))
            if held_by[position_id] == 0:  # flat before this nanosecond: its net fill gives its side
                side_of[position_id], opened_by[position_id] = (*min(fill[0] for fill in fills), "SHORT" if bought < 0 else "LONG"), []
            opened_by[position_id] += [found for found in sorted({fill[2] for fill in fills}) if found not in opened_by[position_id]]
            side = side_of[position_id]
            held_by[position_id] += bought if side[2] == "LONG" else -bought
            if held_by[position_id] < 0:
                raise EventPayloadInvalid(f"the fills at {timestamp} reduce position {position_id} below zero")
            (open_on[side].add if held_by[position_id] > 0 else open_on[side].discard)(position_id)
        for scope in sorted(touched):
            open_ids = sorted(open_on[scope])
            held = sum((held_by[found] for found in open_ids), Decimal(0)) * (1 if scope[2] == "LONG" else -1)
            closing = {identity: stop_coverage.Order(order["side"], order["type"], order["reduce_only"], order["status"],
                                                     order["quantity"] - order["filled"])
                       for identity in sorted(resting[scope[:2]], key=resting[scope[:2]].__getitem__) if (order := orders[identity])}
            stops = {found: covering for found, stop in closing.items() if (covering := stop_coverage.stop_quantity(held, [stop]))}
            covered = sum(stops.values(), Decimal(0))
            if held and covered < abs(held):
                single = len(open_ids) == 1 and stop_coverage.filling(held, closing.values())[1]
                if scope in uncovered and single and open_ids in stopped:
                    close(scope, timestamp)
                if scope not in uncovered:
                    uncovered[scope] = {
                        "strategy_id": scope[0], "instrument_id": scope[1], "side": scope[2],
                        "position_id": ",".join(open_ids), "start_ns": timestamp,
                        "position_quantity": str(abs(held)), "stop_quantity": str(covered),
                        "position_order_ids": [order_id for found in open_ids for order_id in opened_by[found]],
                        "ended_stop_order_ids": sorted(previous_stops[scope] - set(stops))}
                gap = uncovered[scope]
                gap["position_quantity"] = str(max(Decimal(gap["position_quantity"]), abs(held)))
                gap["closing"] = single and (gap.get("closing") or timestamp - gap["start_ns"] <= stop_coverage.ALLOWANCE_NS)
                continue
            if scope in uncovered:
                close(scope, timestamp)
            previous_stops[scope] = set(stops)
    for scope in sorted(uncovered):
        close(scope, end_ns, open_at_end=True)
    return sorted(intervals, key=lambda value: [value[key] for key in ("instrument_id", "strategy_id", "side", "start_ns")])


def protection(events: list[dict], orders: list[dict], fills: list[dict], summary: dict) -> tuple[list[str], dict]:
    """engine.protection: reconcile the order event history and refuse unprotected positions."""
    venue_cancels: list[int] | None = [] if summary.get("clock") == "live" else None
    findings = event_report_findings(events, orders, fills, venue_cancels)
    try:
        intervals = uncovered_intervals(events, pd.Timestamp(summary["period_end_utc"]).value,
                                        0 if venue_cancels is None else stop_coverage.LIVE_DETECTION_NS, summary.get("delisted"))
    except (ValueError, ArithmeticError) as exc:
        # Recorded here, not by generic_audit: the reconciliation findings above and the remaining checks stay.
        findings.append(finding("REPORT_PAYLOAD_INVALID", f"the event history cannot be replayed: {type(exc).__name__}: {exc}"))
        intervals = []
    for value in intervals:
        findings.append(finding(
            "UNPROTECTED_POSITION",
            f"{value['instrument_id']} ({value['strategy_id']}, {value['side']}): "
            f"{value['position_quantity']} held with {value['stop_quantity']} reduce-only stop from "
            f"{_ns_utc(value['start_ns'])} to {'replay end' if value['open_at_end'] else _ns_utc(value['end_ns'])}; "
            f"position orders {value['position_order_ids']}, ended stops {value['ended_stop_order_ids']}"))
    crossed = {} if venue_cancels is None else {"venue_cancels": len(venue_cancels),
                                                "venue_cancel_lead_ns_max": max(venue_cancels, default=None)}
    return findings, {"native_order_events": len(events),
                      "uncovered_intervals": intervals, **crossed}


EXPIRATION_PREFIX = "EXPIRATION-"  # the engine's own closing orders at a settlement (rc7 matching_engine/settlement.rs)


def entry_findings(events: list[dict], summary: dict, coverage: dict | None) -> list[str]:
    """engine.entry_findings: only native reduce-only orders may operate outside entry membership.

    Track only submitted order quantity, native fills and terminal events, never simulate execution
    or reconstruct net positions. Cancellation/expiry at the cutoff is allowed, a fill there is not.
    """
    try:
        if coverage is None:
            raise ValueError("input-coverage.json is missing")
        windows = entry_windows(coverage, summary)
        config = coverage["effective_config"]
        window = parse_window(config["start"], config["trade_start"], config["end"])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return [finding("ENTRY_SCOPE_INVALID", str(exc))]
    history = defaultdict(list)
    for event in events:
        history[event["client_order_id"]].append(event)
    findings = []
    for identity, order_events in history.items():
        first, detail = order_events[0], None
        instrument = first["instrument_id"]
        if instrument not in windows or type(first.get("reduce_only")) is not bool:
            findings.append(finding("ENTRY_SCOPE_INVALID", f"{identity}: unknown instrument or no native boolean reduce_only"))
            continue
        if first["reduce_only"]:
            continue
        intervals = windows[instrument]

        def forbidden(low, high, intervals=intervals):
            """The first excluded nanosecond in [low, high), clipped to the replay input window."""
            low, high = max(low, window.start_ns), min(high, window.end_ns)
            for start, end in intervals:
                if end <= low:
                    continue
                if start > low:
                    break
                low = end
            return low if low < high else None

        quantity, filled, active, previous = _quantity(first["quantity"]), Decimal(0), False, int(first["ts_event"])
        timeline = defaultdict(list)
        for event in order_events:
            timeline[int(event["ts_event"])].append(event)
        for at, batch in sorted(timeline.items()):
            outside = forbidden(previous, at) if active and quantity > filled else None
            if outside is not None:
                detail = f"{quantity - filled} unfilled at {_ns_utc(outside)}"
                break
            if forbidden(at, at + 1) is not None and any(event["type"] in {
                    "OrderSubmitted", "OrderEmulated", "OrderReleased", "OrderUpdated", "OrderFilled"} for event in batch):
                detail = (f"non-reduce-only submission, update, release or fill at {_ns_utc(at)}; "
                          f"{quantity - filled} unfilled before event")
                break
            for event in batch:
                kind = event["type"]
                if kind in {"OrderSubmitted", "OrderEmulated", "OrderReleased", "OrderAccepted"}:
                    active = True
                elif kind == "OrderUpdated" and event.get("quantity") is not None:
                    quantity = _quantity(event["quantity"])
                elif kind == "OrderFilled":
                    filled += _quantity(event["last_qty"])
                elif kind in ENDING_EVENTS:
                    active = False
            previous = at
        if detail is None and active and quantity > filled:
            outside = forbidden(previous, window.end_ns)
            if outside is not None:
                detail = f"{quantity - filled} unfilled at {_ns_utc(outside)}"
        if detail:
            findings.append(finding("ENTRY_ORDER_OUTSIDE_MEMBERSHIP", f"{identity} ({first['strategy_id']}, "
                                    f"{instrument}): {detail}"))
    return findings


class _OrderState(TypedDict):
    """An order's state before a termination, from its events (engine.lifecycle_findings)."""
    quantity: Decimal | None
    filled: Decimal
    ended: bool
    pending: bool


def _listed_after(receipt, end_ns: int) -> bool:
    """Whether a contract's whole stored history (market.coverage_facts) starts at or after the window's end, and the
    export holds no bar of it. A derived episode states no listing time, so the history does."""
    try:
        first = receipt["coverage"]["listing_delisting"]["data_bounds_proxy"]["last"]["first_open_ms"]
        return (type(first) is int and first * 1_000_000 >= end_ns
                and all(piece["last_bar_ns"] is None for piece in receipt["pieces"]))
    except (KeyError, TypeError):
        return False


def lifecycle_findings(lifecycle, fills: list[dict], positions: list[dict], events: list[dict],
                       coverage: dict) -> list[str]:
    """engine.lifecycle_findings: no order is created at or after a contract's termination (the engine's own EXPIRATION
    orders at a settlement excepted); before a termination without a settlement price every native position of the
    contract is flat and every order filled or ended, and no order has events at or after it. A settlement price is the
    engine's own settlement and reconciles like any fill. One finding per order. A contract whose bars stop before the
    window's end without a termination there is DATA_ENDS_WITHOUT_TERMINATION: held unvalued and untradeable unsaid.
    One whose first stored bar opens at or after the window's end was not listed yet and has no bar to check."""
    config = coverage["effective_config"] if isinstance(coverage.get("effective_config"), dict) else {}
    # Unvalidated JSON: a value that is not a string fails parse_window, which generic_audit records.
    window = parse_window(config.get("start"), None, config.get("end"))  # type: ignore[arg-type]
    found = []
    for symbol, receipt in sorted((coverage.get("export_receipts") or {}).items()):
        if _listed_after(receipt, window.end_ns):
            continue
        pieces = receipt.get("pieces") if isinstance(receipt, dict) else None
        for piece in pieces if isinstance(pieces, list) and pieces else [{}]:
            episode = piece.get("episode") if isinstance(piece, dict) else None
            until = min(trading_end(episode, window.end_ns), run_end(coverage, symbol, window.end_ns))
            if episode is not None and ((episode.get("start_ns") or 0) >= window.end_ns or until <= window.start_ns):
                continue  # listed after the window or terminated before it
            last = piece.get("last_bar_ns") if isinstance(piece, dict) else None
            name = piece.get("instrument_id") or symbol if isinstance(piece, dict) else symbol
            if last is None or int(last) + 1_000_000 < until - DATA_END_TOLERANCE_NS:
                ended = f"its last bar closes at {_ns_utc(int(last))}" if last is not None else "the input holds no bar of it"
                found.append(finding("DATA_ENDS_WITHOUT_TERMINATION", f"{name}: {ended}, "
                                     f"{'the termination' if until < window.end_ns else 'the window end'} is {_ns_utc(until)}"))

    priced = {(item["instrument_id"], item["ts_event"]) for item in lifecycle if item["type"] == "InstrumentClose"}
    first = {item["instrument_id"]: item for item in sorted(lifecycle, key=lambda item: item["ts_event"], reverse=True)}
    ended_at = {instrument: item["ts_event"] for instrument, item in first.items()}
    if not ended_at:
        return found
    findings = []
    reported = {row["event_id"]: row for row in fills}
    for instrument in sorted(ended_at):
        own = {row["event_id"] for row in fills if row["instrument_id"] == instrument}
        covered = Counter(event["event_id"] for position in positions if position["instrument_id"] == instrument
                          for event in _list(position["events"]))
        history = {event["event_id"]: event for event in events
                   if event["type"] == "OrderFilled" and event["instrument_id"] == instrument}
        if (covered != Counter({identity: 1 for identity in own}) or set(history) != own
                or any((history[identity]["trade_id"], _quantity(history[identity]["last_qty"]))
                       != (reported[identity]["trade_id"], _quantity(reported[identity]["last_qty"]))
                       for identity in own)):
            findings.append(finding("LIFECYCLE_EVIDENCE_INCONSISTENT", f"{instrument}: positions, event history "
                                                                       "and fills report disagree"))
    if findings:
        return found + findings
    by_order = defaultdict(list)
    for event in events:
        by_order[event["client_order_id"]].append(event)
    for instrument, termination in sorted(ended_at.items()):
        settled = (instrument, termination) in priced
        cited = first[instrument]["sources"]  # a derived termination may be an input defect, not the strategy's
        when = f"{_ns_utc(termination)} ({'notice ' + ', '.join(cited) if cited else 'derived from the data end'})"
        held: defaultdict[tuple, Decimal] = defaultdict(Decimal)
        for identity, order_events in sorted(by_order.items()):
            if order_events[0]["instrument_id"] != instrument:
                continue
            created = int(order_events[0]["ts_event"])
            if created >= termination:
                if not (settled and created == termination and identity.startswith(EXPIRATION_PREFIX)):
                    findings.append(finding("LATE_ORDER_EVENT", f"{instrument} order {identity} created at "
                                                                f"{_ns_utc(created)}, termination {when}"))
                continue
            if settled:
                continue  # the engine cancels and closes at the settlement itself
            state: _OrderState = {"quantity": None, "filled": Decimal(0), "ended": False, "pending": False}
            late = []
            for event in order_events:
                kind, at = event["type"], int(event["ts_event"])
                if at >= termination:
                    late.append(kind)
                    continue
                if kind == "OrderInitialized":
                    state["quantity"] = _quantity(event["quantity"])
                elif kind == "OrderUpdated":
                    state["pending"] = False
                    if event.get("quantity") is not None:
                        state["quantity"] = _quantity(event["quantity"])
                elif kind in ("OrderPendingUpdate", "OrderPendingCancel"):
                    state["pending"] = True
                elif kind in ("OrderModifyRejected", "OrderCancelRejected"):
                    state["pending"] = False
                elif kind == "OrderFilled":
                    quantity = _quantity(event["last_qty"])
                    if quantity <= 0 or event["order_side"] not in ("BUY", "SELL"):
                        return found + [finding("LIFECYCLE_EVIDENCE_INCONSISTENT", f"{instrument}: fill of "
                                                                                   f"{identity} is invalid")]
                    state["filled"] += quantity
                    if state["quantity"] is not None and state["filled"] >= state["quantity"]:
                        state["pending"] = False  # nothing is left to update or cancel
                    scope = (event["strategy_id"], event.get("account_id"), event.get("position_id"))
                    held[scope] += quantity if event["order_side"] == "BUY" else -quantity
                elif kind in ENDING_EVENTS:
                    state["ended"], state["pending"] = True, False
                elif kind != "OrderAccepted" and kind not in PASSIVE_EVENTS:
                    return found + [finding("LIFECYCLE_EVIDENCE_INCONSISTENT", f"{instrument}: unknown event "
                                                                               f"type {kind} of {identity}")]
            complete = state["quantity"] is not None and state["filled"] >= state["quantity"]
            tail = f" ({len(late)} events at or after it: {', '.join(sorted(set(late)))})" if late else ""
            if state["pending"] or not (complete or state["ended"]):
                findings.append(finding("ORDER_OPEN_AT_TERMINATION", f"{instrument} order {identity} is not "
                                                                     f"filled or ended before {when}{tail}"))
            elif late:
                findings.append(finding("LATE_ORDER_EVENT", f"{instrument} order {identity}{tail}, termination "
                                                            f"{when}"))
        for (strategy, account, position), quantity in sorted(held.items(), key=str):
            if quantity:
                findings.append(finding("POSITION_OPEN_AT_TERMINATION", f"{instrument} position {position} "
                                                                        f"({strategy}, {account}) holds {quantity} "
                                                                        f"before {when}"))
    return found + findings


DATA_END_TOLERANCE_NS = MARK_CARRY_MAX_MINUTES * MINUTE_NS  # a shorter trailing hole is a hole
# A live clock's account update may follow its fill by at most this (user 2026-11-12, Paper seal audit option A).
FILL_ACCOUNT_LAG_MAX_NS = 10**9


def live_fill_changes(fills: list[dict], positions: list[dict], balance_changes: dict[int, Decimal],
                      ) -> tuple[set[int], list[int], list[str]]:
    """engine.live_fill_changes: on a live clock (Paper's Sandbox, summary clock "live") the account update a fill
    causes is stamped after the fill, not at its nanosecond as in a replay. Fills with no balance change between them
    (one, or a burst of partial fills) take the next as many balance changes, one each in order, when no later fill
    comes before the last of them, each lags its fill by at most FILL_ACCOUNT_LAG_MAX_NS and each equals its fill's
    effect: minus the commission for a fill that opens or adds; a position whose fills include a reducing one has its
    fills' changes and its funding together equal its realized PnL (which holds both). Otherwise none of the burst's
    changes count. Returns (the attributed change times, their lags in ns, findings)."""
    reducing, owner = set(), {}
    for position in positions:
        held = Decimal(0)
        for event in _list(position["events"]):
            quantity = _quantity(event["last_qty"]) * (1 if event["order_side"] == "BUY" else -1)
            if held and (held > 0) != (quantity > 0):
                reducing.add(event["event_id"])
            held += quantity
            owner[event["event_id"]] = position["position_id"]
    changes = sorted(time for time, change in balance_changes.items() if change)  # a margin-only update moves no cash
    bursts: defaultdict[int, list[tuple[int, str, dict]]] = defaultdict(list)  # by the first change at or after them
    for fill in fills:
        fill_ns = pd.Timestamp(fill["ts_event"]).value
        bursts[bisect.bisect_left(changes, fill_ns)].append((fill_ns, fill["event_id"], fill))
    attributed: set[int] = set()
    lags: list[int] = []
    summed: defaultdict[str, Decimal] = defaultdict(Decimal)
    starts = sorted(bursts)
    for number, at in enumerate(starts):
        burst = sorted(bursts[at])
        following = min(bursts[starts[number + 1]])[0] if number + 1 < len(starts) else None
        taken = changes[at:at + len(burst)]
        if len(taken) < len(burst) or (following is not None and following <= taken[-1]):
            continue
        matched = list(zip(taken, burst, strict=True))
        if any(change - fill_ns > FILL_ACCOUNT_LAG_MAX_NS
               or (event_id not in reducing and balance_changes[change] != -_money(fill["commission"]))
               for change, (fill_ns, event_id, fill) in matched):
            continue
        for change, (fill_ns, event_id, _) in matched:
            attributed.add(change)
            lags.append(change - fill_ns)
            summed[owner.get(event_id, "")] += balance_changes[change]
    found = [finding("FUNDING_BALANCE_MISMATCH", f"the account changes after the fills of position "
                                                 f"{position['position_id']} differ from its realized PnL")
             for position in positions
             if any(event["event_id"] in reducing for event in _list(position["events"]))
             and summed[position["position_id"]] + sum((_money(item["pnl_change"]) for item in _list(position["adjustments"])),
                                                       Decimal(0)) != _money(position["realized_pnl"])]
    return attributed, lags, found


def generic_result(run_dir: Path, orders: list[dict], fills: list[dict], positions: list[dict], findings: list[str],
                   economics: dict, protection: dict | None) -> dict:
    """engine.generic_result: what the audit checks and leaves out, the reports' hashes and counts, and
    the findings; it adds no finding."""
    return {"run": str(run_dir),
            "scope": "submission timing, entry membership, protection history, limit fills within bar volume and reported economics, read from the native reports; on a live clock (Paper) also identities and links, and the ledgers reconciled with each other",
            "file_sha256": {name: _sha(run_dir / name) for name in REPORTS if (run_dir / name).is_file()},
            "native_orders": len(orders), "native_fills": len(fills), "native_positions": len(positions),
            "native_economics": economics, **(protection or {}),
            "coverage_limits": ["No strategy signal or target geometry reconstruction",
                                "Entry membership uses trusted input receipts and native reduce-only flags, not net-position inference",
                                "Protection is the unfilled quantity of accepted reduce-only stop orders on the "
                                "closing side, or a triggered one's fill each bar; a trigger is held only to the account balance",
                                "Events of one nanosecond are applied together; an uncovered interval of at most "
                                "one one-minute execution bar is allowed",
                                "Funding uses native reported adjustments; no rate-based settlement recalculation",
                                "Per-timestamp funding reconciliation (live clock) excludes timestamps with concurrent fills",
                                "Open positions' final value is the replay's own valuation (exposures), none on a live clock"],
            "findings": findings, "passed": not findings}


def generic_audit(run_dir: Path, summary: dict) -> dict:
    """engine.generic_audit: reconcile native report facts; never calculate fills or market PnL."""
    orders, fills, positions, accounts = (_rows(run_dir, name) for name in ("orders", "fills", "positions", "account"))
    findings: list[str] = []
    ledger = findings.append if summary.get("clock") == "live" else lambda _: None  # Paper only; research trusts it (C1)
    scope_fields = {"strategy_id", "instrument_id", "account_id"}
    required = (
        ("orders", orders, scope_fields | {"client_order_id", "status", "side", "type", "quantity", "filled_qty",
                                         "linked_order_ids", "parent_order_id", "ts_init", "commissions"}),
        ("fills", fills, scope_fields | {"client_order_id", "event_id", "trade_id", "order_side", "order_type",
                                       "last_qty", "last_px", "commission", "ts_event"}),
        ("positions", positions, scope_fields | {"position_id", "events", "adjustments", "commissions", "side", "quantity",
                                               "buy_qty", "sell_qty", "ts_closed", "realized_pnl", "opening_order_id", "closing_order_id",
                                               "multiplier", "avg_px_open"}),
        ("account", accounts, {"account_id", "currency", "base_currency", "total", "locked", "free", "ts_event"}),
    )
    for name, rows, fields in required:
        if any(not fields <= row.keys() for row in rows):
            findings.append(finding("REPORT_FIELDS_MISSING", f"the {name} report lacks a required field"))
    if findings:
        return generic_result(run_dir, orders, fills, positions, findings, {}, None)
    by_id = {row["client_order_id"]: row for row in orders}
    if "" in by_id or len(by_id) != len(orders):
        ledger(finding("IDENTITY_MISSING_OR_DUPLICATED", "a client order ID is empty or repeats"))
    if any(row["status"] not in TERMINAL | OPEN for row in orders):
        ledger(finding("ORDER_STATUS_UNKNOWN", "an order status is unknown: " + ", ".join(sorted({row["status"] for row in orders} - TERMINAL - OPEN))))
    position_ids = [row["position_id"] for row in positions]
    if "" in position_ids or len(set(position_ids)) != len(position_ids):
        ledger(finding("IDENTITY_MISSING_OR_DUPLICATED", "a position ID is empty or repeats"))
    denied = sum(row["status"] == "DENIED" for row in orders)
    rejected = sum(row["status"] == "REJECTED" for row in orders)
    integrity_at = None
    if not summary["integrity_passed"] or denied or rejected:
        integrity_at = len(findings)
        findings.append(finding("INTEGRITY_REPORTED_FAILED", f"integrity_passed {summary['integrity_passed']}, {denied} denied, {rejected} rejected"))
    if denied != summary["denied_orders"] or rejected != summary["rejected_orders"]:
        findings.append(finding("DENIED_REJECTED_COUNT_MISMATCH", f"{denied} denied and {rejected} rejected orders, the summary says {summary['denied_orders']} and {summary['rejected_orders']}"))
    protection_info: dict
    economics, protection_info = {}, {}
    try:
        events = read_order_events(run_dir / ORDER_EVENTS)
        if integrity_at is not None and (reasons := refusal_reasons(events)):
            findings[integrity_at] += f" ({reasons})"
        protection_findings, protection_info = protection(events, orders, fills, summary)
        findings.extend(protection_findings)
        coverage = None
        lifecycle: tuple[dict, ...] = ()
        # Lifecycle: rebuilt from the coverage receipt beside the reports (engine.lifecycle_events), then
        # checked against the reports (engine.lifecycle_findings).
        counted = [str(coin.get("instrument")) for coin in summary.get("per_coin") or []
                   if any((coin.get("counts") or {}).get(name) for name in LIFECYCLE_COUNTS)]
        coverage_path = run_dir.parent / COVERAGE
        if not coverage_path.is_file():
            if counted:
                findings.append(finding("LIFECYCLE_COVERAGE_MISSING", f"the summary counts lifecycle events for "
                                                                      f"{counted} but no coverage receipt {COVERAGE} "
                                                                      "is beside the reports"))
        else:
            try:
                coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
                lifecycle = lifecycle_events(coverage, summary)
            except Refusal as exc:
                findings.append(finding(exc.code, str(exc).split(": ", 1)[1]))
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                findings.append(finding("LIFECYCLE_COVERAGE_MISMATCH", f"{COVERAGE} is unreadable: {exc}"))
            else:
                findings.extend(lifecycle_findings(lifecycle, fills, positions, events, coverage))
                findings.extend(audit_prices.commission_findings(fills, coverage))
        findings.extend(submission_findings(events, summary, coverage))
        findings.extend(entry_findings(events, summary, coverage))
        if summary.get("execution") == "bars":
            findings += audit_prices.volume_findings(orders, fills, run_dir)
        for row in orders:
            original, filled = _quantity(row["quantity"]), _quantity(row["filled_qty"])
            if original <= 0 or filled > original or row["side"] not in {"BUY", "SELL"}:
                ledger(finding("ORDER_FILL_MISMATCH", f"invalid order quantity or side: {row['client_order_id']}"))
            if row["status"] == "FILLED" and filled != original:
                ledger(finding("ORDER_FILL_MISMATCH", f"FILLED order is not fully filled: {row['client_order_id']}"))
            links = _list(row["linked_order_ids"])
            if row["parent_order_id"]:
                links.append(row["parent_order_id"])
            for identity in links:
                target = by_id.get(identity)
                if target is None or identity == row["client_order_id"] or not _order_scope_matches(target, row):
                    ledger(finding("ORDER_LINK_INVALID", f"invalid contingent link: {row['client_order_id']}"))
        quantities: defaultdict[str, Decimal]
        commissions: defaultdict[str, Decimal]
        quantities, commissions = defaultdict(Decimal), defaultdict(Decimal)
        native_fills, fill_times = {}, set()
        for fill in fills:
            identity, event_id = fill["client_order_id"], fill["event_id"]
            order = by_id.get(identity)
            if not event_id or event_id in native_fills:
                ledger(finding("IDENTITY_MISSING_OR_DUPLICATED", f"a fill event ID is empty or repeats: {event_id}"))
            native_fills[event_id] = fill
            fill_ns = pd.Timestamp(fill["ts_event"]).value
            fill_times.add(fill_ns)
            if (order is None or _scope(fill) != _scope(order)
                    or fill["order_side"] != order["side"] or fill["order_type"] != order["type"]):
                ledger(finding("ORDER_FILL_MISMATCH", f"fill {event_id} has no matching order of its scope: {identity}"))
            elif fill_ns < int(order["ts_init"]):
                ledger(finding("ORDER_FILL_MISMATCH", f"fill {event_id} precedes the order's initialization: {identity}"))
            qty, price = _quantity(fill["last_qty"]), _quantity(fill["last_px"])
            if qty <= 0 or price <= 0:
                ledger(finding("ORDER_FILL_MISMATCH", f"fill {event_id} has an invalid quantity or price: {identity}"))
            quantities[identity] += qty
            commissions[identity] += _money(fill["commission"])
        for identity, order in by_id.items():
            if quantities[identity] != _quantity(order["filled_qty"]):
                ledger(finding("ORDER_FILL_MISMATCH", f"filled quantity differs from the fills: {identity}"))
            order_fees = sum((_money(value) for value in _list(order["commissions"])), Decimal(0))
            if commissions[identity] != order_fees:
                ledger(finding("ORDER_FILL_MISMATCH", f"order commission differs from the fills: {identity}"))
        seen_events: Counter[str]
        seen_events, seen_adjustments = Counter(), set()
        position_fees, realized, funding = Decimal(0), Decimal(0), Decimal(0)
        funding_by_time: defaultdict[int, Decimal] = defaultdict(Decimal)
        live, closed_pnl = [], []
        for position in positions:
            fills_of = _list(position["events"])
            if not fills_of or fills_of[0]["client_order_id"] != position["opening_order_id"]:
                ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"opening order differs from the first position fill: {position['position_id']}"))
            if position["ts_closed"] and (
                not fills_of or fills_of[-1]["client_order_id"] != position["closing_order_id"]
            ):
                ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"closing order differs from the last position fill: {position['position_id']}"))
            if any(int(left["ts_event"]) > int(right["ts_event"]) for left, right in pairwise(fills_of)):
                ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"position fill events are out of time order: {position['position_id']}"))
            bought, sold, event_fees = Decimal(0), Decimal(0), Decimal(0)
            for event in fills_of:
                event_id = event["event_id"]
                seen_events[event_id] += 1
                reported_fill = native_fills.get(event_id)
                fill_fields = ("client_order_id", "strategy_id", "instrument_id", "account_id",
                               "order_side", "order_type", "last_qty", "last_px", "commission", "trade_id")
                if (event.get("type") != "OrderFilled" or reported_fill is None
                        or _scope(event) != _scope(position)
                        or any(str(event[field]) != reported_fill[field] for field in fill_fields)
                        or int(event["ts_event"]) != pd.Timestamp(reported_fill["ts_event"]).value):
                    ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"position event {event_id} differs from its fill: {position['position_id']}"))
                qty = _quantity(event["last_qty"])
                if event["order_side"] == "BUY":
                    bought += qty
                elif event["order_side"] == "SELL":
                    sold += qty
                else:
                    ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"unknown position fill side: {position['position_id']}"))
                event_fees += _money(event["commission"])
            for field in ("opening_order_id", "closing_order_id"):
                identity = position[field]
                order = by_id.get(identity) if identity else None
                if (not identity and (field == "opening_order_id" or position["ts_closed"])) or (
                    identity and (order is None or _scope(order) != _scope(position)
                                  or quantities[identity] <= 0
                                  or identity not in {event["client_order_id"] for event in fills_of})
                ):
                    ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"invalid position {field}: {position['position_id']}"))
            signed = _quantity(position["quantity"]) * (-1 if position["side"] == "SHORT" else 1)
            if (bought != _quantity(position["buy_qty"]) or sold != _quantity(position["sell_qty"])
                    or bought - sold != signed
                    or position["side"] not in {"LONG", "SHORT", "FLAT"}
                    or bool(position["ts_closed"]) != (signed == 0)):
                ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"position quantity differs from its fills: {position['position_id']}"))
            fees = sum((_money(value) for value in _list(position["commissions"])), Decimal(0))
            if fees != event_fees:
                ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", f"position commission differs from its fills: {position['position_id']}"))
            position_fees += fees
            pnl = _money(position["realized_pnl"])
            realized += pnl
            if position["ts_closed"]:
                closed_pnl.append(pnl)
            else:
                live.append(position)
            for adjustment in _list(position["adjustments"]):
                event_id = adjustment["event_id"]
                if (not event_id or event_id in seen_adjustments
                        or _scope(adjustment) != _scope(position)
                        or adjustment["adjustment_type"] != "FUNDING"
                        or adjustment.get("quantity_change") is not None):
                    ledger(finding("FUNDING_BALANCE_MISMATCH", f"adjustment {event_id} is not a FUNDING adjustment of the position's scope: {position['position_id']}"))
                seen_adjustments.add(event_id)
                amount = _money(adjustment["pnl_change"])
                funding += amount
                funding_by_time[int(adjustment["ts_event"])] += amount
        findings += audit_prices.stop_findings(events, accounts, positions)
        if seen_events != Counter({identity: 1 for identity in native_fills}):
            ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", "position events do not cover every fill exactly once"))
        if position_fees != sum(commissions.values(), Decimal(0)):
            ledger(finding("POSITION_FILL_COVERAGE_MISMATCH", "position and fill commission totals differ"))
        if (summary["closed_trades"] != len(closed_pnl)
                or summary["winning_trades"] != sum(value > 0 for value in closed_pnl)):
            ledger(finding("SUMMARY_TOTALS_MISMATCH", "closed and winning position counts differ from the summary"))
        if not accounts:
            ledger(finding("ACCOUNT_REPORT_INCONSISTENT", "the account report is empty"))
        else:
            for account in accounts:
                balances = [_decimal(account[name]) for name in ("total", "locked", "free")]
                if (account["currency"] != "USDT" or account["base_currency"] != "USDT"
                        or not all(value.is_finite() for value in balances)
                        or balances[0] != balances[1] + balances[2]):
                    ledger(finding("ACCOUNT_REPORT_INCONSISTENT", f"total, locked, free or currency disagree at {account['ts_event']}"))
            if any(pd.Timestamp(left["ts_event"]).value > pd.Timestamp(right["ts_event"]).value
                   for left, right in pairwise(accounts)):
                ledger(finding("ACCOUNT_REPORT_INCONSISTENT", "the account report is out of time order"))
            balance_changes: defaultdict[int, Decimal] = defaultdict(Decimal)
            for left, right in pairwise(accounts):
                balance_changes[pd.Timestamp(right["ts_event"]).value] += (
                    _decimal(right["total"]) - _decimal(left["total"]))
            attributed: set[int] = set()
            if summary.get("clock") == "live":
                attributed, lags, found = live_fill_changes(fills, positions, balance_changes)
                findings += found
                economics_live = {"fill_account_updates": len(lags), "fill_account_lag_ns_max": max(lags, default=None)}
            for timestamp in set(balance_changes) | set(funding_by_time):
                if timestamp not in fill_times and timestamp not in attributed and (
                    timestamp not in balance_changes
                    or abs(balance_changes[timestamp] - funding_by_time[timestamp]) > Decimal("0.00000001")
                ):
                    ledger(finding("FUNDING_BALANCE_MISMATCH", f"funding differs from the account balance change at {_ns_utc(timestamp)}"))
            starting, final_balance = _decimal(accounts[0]["total"]), _decimal(accounts[-1]["total"])
            if starting != _decimal(summary["starting_balance_usdt"]):
                ledger(finding("SUMMARY_TOTALS_MISMATCH", "the starting balance differs from the summary"))
            if abs(final_balance - starting - realized) > Decimal("0.00000001"):
                ledger(finding("SUMMARY_TOTALS_MISMATCH", "the account balance change differs from the realized PnL"))
            if not live and abs(final_balance - _decimal(summary["final_equity_usdt"])) > Decimal("0.00000001"):
                ledger(finding("SUMMARY_TOTALS_MISMATCH", "the flat account balance differs from the final equity"))
            elif live and summary.get("clock") != "live":
                findings += audit_prices.open_equity_findings(run_dir, live, final_balance, summary)
            if summary.get("clock") != "live":
                findings += audit_prices.fill_price_findings(fills, run_dir, {(item["instrument_id"], item["ts_event"]) for item in
                                                              lifecycle if item["type"] == "InstrumentClose"}, orders)
            if any(row["account_id"] != accounts[0]["account_id"] for row in [*orders, *fills, *positions, *accounts]
                   if row["account_id"]):
                ledger(finding("ACCOUNT_REPORT_INCONSISTENT", "the reports span different accounts"))
            economics = {"starting_balance_usdt": str(starting), "final_balance_usdt": str(final_balance),
                         "reported_realized_pnl_usdt": str(realized),
                         "fill_commissions_usdt": str(sum(commissions.values(), Decimal(0))),
                         "funding_adjustments": len(seen_adjustments),
                         "reported_funding_usdt": str(funding),
                         "funding_timestamps_with_concurrent_fills": len(set(funding_by_time) & fill_times)}
            if summary.get("clock") == "live":
                economics.update(economics_live)
    except (ValueError, ArithmeticError, OSError, EOFError) as error:
        findings.append(finding("REPORT_PAYLOAD_INVALID", f"{type(error).__name__}: {error}"))
    return generic_result(run_dir, orders, fills, positions, findings, economics, protection_info)


class AuditNotRun(Exception):
    """The reports cannot be audited; the auditor exits 2 and writes no result."""


def audit(run_dir: Path) -> dict:
    """engine.audit: reconcile one run's native reports; the result names every finding."""
    try:
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise AuditNotRun(outcome("SUMMARY_UNREADABLE", f"{run_dir / 'summary.json'}: {exc}")) from exc
    if not isinstance(summary, dict):
        raise AuditNotRun(outcome("SUMMARY_UNREADABLE", f"{run_dir / 'summary.json'} is not a JSON object"))
    return generic_audit(run_dir, summary)


def audit_main(run_dir: Path, output_path: Path) -> None:
    """engine.audit_main: audit a complete report set into `output_path`. It returns when the run passed and exits 1
    with findings (the result written), 2 without auditing, or 1 on its own defect (neither writes a result)."""
    missing = [name for name in REPORTS if not (run_dir / name).is_file() or not (run_dir / name).stat().st_size]
    if missing:
        print(outcome("REPORTS_INCOMPLETE", f"{run_dir} lacks {missing}"), file=sys.stderr)
        raise SystemExit(2)
    try:
        result = audit(run_dir)
    except AuditNotRun as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2) from exc
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2) + "\n")
    if not result["passed"]:
        print(outcome("AUDIT_FINDINGS", f"{len(result['findings'])} findings in {output_path}"), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run", type=Path, required=True,
                        help=f"the report directory (read only); its parent may hold {COVERAGE}")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit_main(args.run, args.output)
