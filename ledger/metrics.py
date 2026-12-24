"""Native run metrics (`ledger.metrics` and its parts, `ledger.product_commit`).

A sealed run keeps in the ledger only what its native reports cannot give back once they are
gone: the sealed single-run report (`metrics`), the daily series and one row per position cycle.
Everything here reads native report rows as the runner wrote them (strings, never converted in
place) and computes with Decimal; a native fact outside the supported scope or a failed
reconciliation is a named reason (`unreconciled`) that empties only the metric it belongs to and
is listed among the metric limitations, never a verdict on the run.
"""

from __future__ import annotations

from array import array
import bisect
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
import math
from pathlib import Path
import subprocess
from typing import Any, NamedTuple

from ledger.native_reports import (MONEY, AccountRows, ExposureRows, ExposureTable, OrderEvents, Reports, Unreconciled,
                                   _list, _usdt, iso_minute, money, unreconciled)
from shared import clock, paths
from shared.refusals import refuse


TOLERANCE = Decimal("0.000001")
EQUITY_TOLERANCE = Decimal("0.01")  # compounding to final equity; an uncalibrated example value
PLAN_TAG = "plan:"
PLAN_TAG_LIMIT = 160  # run_cycle.plan_tag VARCHAR(160)
DAY_NS = 86_400 * 10**9
ENGINE_ORDERS = ("EXPIRATION-", "LIQUIDATION-")  # the engine's own settlement and liquidation orders
SUMMARY_KEYS = ("starting_balance_usdt", "final_equity_usdt", "closed_trades", "data_interval_minutes",
                "period_start_utc", "period_end_utc")


def _sample(items: Iterable) -> str:
    items = sorted(str(item) for item in items)
    return ", ".join(items[:5]) + (f" and {len(items) - 5} more" if len(items) > 5 else "")


# Position cycles and economics

def cycles(positions: list[dict], fills: list[dict]) -> list[dict]:
    """Each position row's fill cash flow, commissions and funding; every fill belongs to exactly one row."""
    found: list[dict] = []
    events: Counter[str] = Counter()
    for row in positions:
        try:
            if row.get("is_inverse") != "False" or not row.get("multiplier"):
                raise unreconciled("UNSUPPORTED_INSTRUMENT", f"position {row.get('position_id')} is inverse or has no "
                                                             "recorded multiplier")
            multiplier = Decimal(row["multiplier"])
            funding = Decimal(0)
            for adjustment in _list(row.get("adjustments", "")):
                if adjustment.get("adjustment_type") != "FUNDING" or adjustment.get("quantity_change") is not None:
                    raise unreconciled("UNSUPPORTED_ADJUSTMENT", f"position {row.get('position_id')} has a "
                                                                 f"{adjustment.get('adjustment_type')} adjustment")
                funding += _usdt(adjustment["pnl_change"])
            price, event_ids, times = Decimal(0), [], []
            for event in _list(row.get("events", "")):
                events[event["event_id"]] += 1
                event_ids.append(event["event_id"])
                times.append(int(event["ts_event"]))
                notional = Decimal(event["last_qty"]) * Decimal(event["last_px"]) * multiplier
                price += notional if event["order_side"] == "SELL" else -notional
            closed = bool(row.get("ts_closed"))
            found.append({"closed": closed, "realized": _usdt(row["realized_pnl"]), "price": price,
                          "commissions": sum((_usdt(item) for item in _list(row.get("commissions", ""))), Decimal(0)),
                          "funding": funding, "event_ids": event_ids, "ts_last": int(row["ts_last"]),
                          "ts_opened": min(times) if times else clock.utc_ns(row["ts_opened"])})
        except Unreconciled:
            raise
        except (KeyError, TypeError, ValueError, SyntaxError, ArithmeticError) as exc:
            raise unreconciled("NATIVE_VALUE_UNREADABLE", f"position {row.get('position_id')}: "
                                                          f"{type(exc).__name__}") from exc
    if events != Counter(row.get("event_id") for row in fills) or any(count != 1 for count in events.values()):
        raise unreconciled("FILL_COVERAGE_MISMATCH", "position events do not cover each native fill exactly once")
    return found


def economics(found: list[dict], fills: list[dict], summary: dict, audited_economics: dict | None,
              limitations: list[str]) -> None:
    """Reconcile every cycle (price - commissions + funding = realized) and the totals with the audit."""
    closed = [cycle for cycle in found if cycle["closed"]]
    opened = [cycle for cycle in found if not cycle["closed"]]

    def total(items, key):
        return sum((item[key] for item in items), Decimal(0))

    try:
        fill_commissions = sum((_usdt(row["commission"]) for row in fills), Decimal(0))
    except (KeyError, ArithmeticError) as exc:
        raise unreconciled("NATIVE_VALUE_UNREADABLE", "a fill has no readable commission") from exc
    if abs(total(found, "commissions") - fill_commissions) > TOLERANCE:
        raise unreconciled("COMMISSION_MISMATCH", "position commissions differ from fill commissions")
    failed = [index for index, c in enumerate(found) if c["closed"]
              and abs(c["price"] - c["commissions"] + c["funding"] - c["realized"]) > TOLERANCE]
    if failed:
        raise unreconciled("CYCLE_IDENTITY_FAILED", f"closed cycles {_sample(failed)} do not reconcile")
    if len(closed) != summary.get("closed_trades"):
        raise unreconciled("CLOSED_COUNT_MISMATCH", f"{len(closed)} closed cycles, the summary has "
                                                    f"{summary.get('closed_trades')}")
    if audited_economics is None:
        limitations.append("AUDIT_ECONOMICS_ABSENT: the cycles are reconciled only with the run's own reports")
    else:
        expected: dict[str, Any] = {"realized": audited_economics.get("reported_realized_pnl_usdt"),
                                    "commissions": audited_economics.get("fill_commissions_usdt"),
                                    "funding": audited_economics.get("reported_funding_usdt")}
        try:
            differs = [key for key, value in expected.items() if abs(total(found, key) - Decimal(value)) > TOLERANCE]
            residual = Decimal(summary["final_equity_usdt"]) - Decimal(audited_economics["final_balance_usdt"])
        except (TypeError, KeyError, ArithmeticError) as exc:
            raise unreconciled("AUDIT_ECONOMICS_MISMATCH", "the audited account economics are incomplete") from exc
        if differs:
            raise unreconciled("AUDIT_ECONOMICS_MISMATCH", "cycle totals differ from the audit in " + ", ".join(differs))
        if not opened and residual != 0:
            limitations.append("UNREALIZED_RESIDUAL: final equity differs from the audited balance with no open "
                               "position")
    if any(abs(c["realized"] - (c["funding"] - c["commissions"])) > TOLERANCE for c in opened):
        limitations.append("OPEN_PARTIAL_CLOSE: an open cycle's realized PnL includes partial-close price PnL")
    if not closed:
        limitations.append("NO_CLOSED_CYCLE: the closed-position split is empty")


# Plans

def _plan_tags(order: dict) -> list[str]:
    try:
        return [tag for tag in _list(order.get("tags", "")) if str(tag).startswith(PLAN_TAG)]
    except (SyntaxError, ValueError) as exc:
        raise unreconciled("PLAN_ORDER_UNREADABLE", f"order {order.get('client_order_id')} has unreadable "
                                                    "tags") from exc


def expiry_plan_owners(orders: list[dict], fills: list[dict], positions: list[dict], found: list[dict],
                       plan_of: dict[str | None, str], order_events: list[dict] | OrderEvents | None,
                       lifecycle_events: tuple[dict, ...]) -> dict[str | None, str]:
    """Untagged engine settlement closes owned read-only by the one closed cycle's plan they end.

    Every condition must hold (one fill, events initialized/accepted/filled at the InstrumentClose
    of its instrument at the close price, the cycle's last order, earlier fills all one plan);
    anything ambiguous is skipped and left to plan_metrics as untagged.
    """
    closes = defaultdict(list)
    for event in lifecycle_events or ():
        if event.get("type") == "InstrumentClose":
            closes[event.get("instrument_id")].append(event)
    if not order_events or not closes:
        return {}
    closing = [order for order in orders if not (
        order.get("client_order_id") in plan_of or order.get("is_reduce_only") != "True" or order.get("type") != "MARKET"
        or order.get("status") != "FILLED" or "EXPIRY" not in str(order.get("tags", "")).upper())]
    events_of, wanted = defaultdict(list), {order.get("client_order_id") for order in closing}
    for event in order_events if wanted else ():  # only these orders' events are kept: the report's are streamed
        if event.get("client_order_id") in wanted:
            events_of[event.get("client_order_id")].append(event)
    fills_of = defaultdict(list)
    for fill in fills:
        fills_of[fill.get("client_order_id")].append(fill)
    cycle_of_event = {event_id: index for index, cycle in enumerate(found) for event_id in cycle["event_ids"]}
    owners: dict[str | None, str] = {}
    for order in closing:
        order_id = order.get("client_order_id")
        settlement = closes.get(order.get("instrument_id"), [])
        mine, sequence = fills_of.get(order_id, []), [event.get("type") for event in events_of.get(order_id, [])]
        if len(settlement) != 1 or len(mine) != 1 or sequence != ["OrderInitialized", "OrderAccepted", "OrderFilled"]:
            continue
        close, fill = settlement[0], mine[0]
        try:
            at, price = int(close["ts_event"]), Decimal(str(close["close_price"]))
            same_time = clock.utc_ns(fill["ts_event"]) == at and all(int(event["ts_event"]) == at
                                                               for event in events_of[order_id])
            same_price = Decimal(fill["last_px"]) == price
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue
        index = cycle_of_event.get(fill.get("event_id"))
        if not same_time or not same_price or index is None or not found[index]["closed"]:
            continue
        if positions[index].get("closing_order_id") != order_id:
            continue
        earlier = [event_id for event_id in found[index]["event_ids"] if event_id != fill.get("event_id")]
        order_of = {item.get("event_id"): item.get("client_order_id") for item in fills}
        plans = {plan_of.get(order_of.get(event_id)) for event_id in earlier}
        plan = plans.pop() if len(plans) == 1 else None
        if earlier and plan is not None:
            owners[order_id] = plan
    return owners


# The codes plan_metrics raises when a run breaks the plan contract; the reading names each among its limitations
# ("CODE: detail"), which is where report.measures reads whether the contract held.
PLAN_CONTRACT_CODES = frozenset({"PLAN_TAG_MULTIPLE", "PLAN_TAG_TOO_LONG", "PLAN_TAG_MISSING", "PLAN_MULTI_INSTRUMENT",
                                 "PLAN_ORDER_UNREADABLE", "PLAN_FILL_UNMATCHED", "CYCLE_MULTI_PLAN",
                                 "PLAN_MULTI_CYCLE"})


def plan_metrics(orders: list[dict], fills: list[dict], positions: list[dict], found: list[dict],
                 order_events: list[dict] | OrderEvents | None, lifecycle_events: tuple[dict, ...]) -> None:
    """Check the plan contract: plans read from order tags, matched one to one with position cycles."""
    plan_of: dict[str | None, str] = {}
    untagged: list[str | None] = []
    doubled: list[str | None] = []
    for order in orders:
        tags = _plan_tags(order)
        if len(tags) == 1 and len(tags[0]) > len(PLAN_TAG):
            plan_of[order["client_order_id"]] = tags[0]
        else:
            (doubled if tags else untagged).append(order.get("client_order_id"))
    if doubled:
        raise unreconciled("PLAN_TAG_MULTIPLE", f"orders {_sample(doubled)} carry more than one plan tag")
    long = [order_id for order_id, tag in plan_of.items() if len(tag) > PLAN_TAG_LIMIT]
    if long:
        raise unreconciled("PLAN_TAG_TOO_LONG", f"orders {_sample(long)} carry a plan tag longer than "
                                                f"{PLAN_TAG_LIMIT} characters")
    plan_of.update(expiry_plan_owners(orders, fills, positions, found, plan_of, order_events, lifecycle_events))
    untagged = [order_id for order_id in untagged if order_id not in plan_of]
    if untagged:
        raise unreconciled("PLAN_TAG_MISSING", f"orders {_sample(untagged)} carry no plan tag")
    # Plans on one contract may overlap: positions are HEDGING, one per entry order (engine.order_rules).
    instrument: dict[str, str] = {}
    try:
        for order in orders:
            plan = plan_of[order["client_order_id"]]
            if instrument.setdefault(plan, order["instrument_id"]) != order["instrument_id"]:
                raise unreconciled("PLAN_MULTI_INSTRUMENT", f"plan {plan} has orders on {instrument[plan]} and "
                                                            f"{order['instrument_id']}")
    except (KeyError, TypeError, ValueError) as exc:
        raise unreconciled("PLAN_ORDER_UNREADABLE", f"an order lacks a field plans need ({exc})") from exc
    order_of_event = {fill.get("event_id"): fill.get("client_order_id") for fill in fills}
    owned: set[str] = set()
    for row, cycle in zip(positions, found, strict=True):
        try:
            owners = {plan_of[order_of_event[event_id]] for event_id in cycle["event_ids"]}
        except KeyError as exc:
            raise unreconciled("PLAN_FILL_UNMATCHED", f"a fill of cycle {row.get('position_id')} has no "
                                                      "order") from exc
        if len(owners) != 1:
            raise unreconciled("CYCLE_MULTI_PLAN", f"cycle {row.get('position_id')} holds fills of "
                                                   f"{len(owners)} plans ({_sample(owners)})")
        plan, = owners
        if plan in owned:
            raise unreconciled("PLAN_MULTI_CYCLE", f"plan {plan} has fills in more than one cycle")
        owned.add(plan)


# Daily returns, the mark-equity path and drawdown

def daily_returns(returns: list[tuple[int, float]], summary: dict, limitations: list[str]):
    """Trade-window UTC daily returns that compound to the summary's final equity when it names one (sealing: the
    native one); None with a named limitation otherwise."""
    start, end = clock.utc_ns(summary["period_start_utc"]), clock.utc_ns(summary["period_end_utc"])
    window = [(ts, value) for ts, value in returns if ts >= start]
    if not window or any(value <= -1 for _, value in window):
        limitations.append("RETURN_SERIES_INVALID: the trade-window daily returns are empty or hold a value <= -1")
        return None
    times = [ts for ts, _ in window]
    first_day = start - start % DAY_NS
    expected = list(range(first_day if first_day == start else first_day + DAY_NS, end, DAY_NS))
    if times != expected:
        limitations.append("RETURN_CLOCK_GAP: the daily returns miss, repeat or misplace a UTC day")
        return None
    final = summary.get("final_equity_usdt")
    growth = Decimal(repr(math.prod(1 + value for _, value in window)))
    if final is not None and abs(Decimal(summary["starting_balance_usdt"]) * growth - Decimal(final)) > EQUITY_TOLERANCE:
        limitations.append("RETURN_COMPOUNDING_MISMATCH: the daily returns do not compound to final equity")
        return None
    return window


def _typed_exposures(rows) -> ExposureTable | None:
    rows = rows.table if isinstance(rows, ExposureRows) and rows.table is not None else rows
    if rows is None or isinstance(rows, ExposureTable):
        return rows
    try:
        table = ExposureTable(rows)
    except (KeyError, ValueError, ArithmeticError, TypeError, OSError, EOFError, csv.Error) as exc:
        raise unreconciled("EXPOSURE_REPORT_MISSING", "the exposure report is unreadable") from exc
    return table


def _labels(summary: dict, exposures: ExposureTable) -> tuple[int, range]:
    """(bar step, bar labels of the trade window), the label offset taken from the exposure rows."""
    step = int(summary["data_interval_minutes"]) * 60 * 10**9
    start, end = clock.utc_ns(summary["period_start_utc"]), clock.utc_ns(summary["period_end_utc"])
    offset = exposures.labels[0] % step if exposures else step - 1_000_000
    first = start - start % step + offset
    if first < start:
        first += step
    labels = range(first, end, step)  # not a list and a set of them: a three-year window has 1.6 million
    off = [label for label in exposures.labels if label not in labels]
    if off:
        raise unreconciled("EXPOSURE_GRID_MISMATCH", f"exposure labels {_sample(off)} are off the trade-window bar grid")
    return step, labels


def _account_states(account: list[dict] | AccountRows, *fields: str) -> list[tuple]:
    """(UTC ns, Decimal fields...) per account row, ordered by time only: rows tied on a timestamp keep
    report order."""
    rows = account.kept() if isinstance(account, AccountRows) else account  # the three columns it keeps
    return sorted(((clock.utc_ns(row["ts_event"]), *(Decimal(row[field]) for field in fields)) for row in rows),
                  key=lambda state: state[0])


class Bar(NamedTuple):
    """One bar label of the equity path."""
    label: int
    rows: int
    equity: Decimal
    gross: Decimal


@dataclass(frozen=True)
class EquityPath:
    """The equity path's bars in label order, read by iterating. Columns, not an object per bar: a three-year
    one-minute window has 1.6 million."""
    labels: range
    rows: array
    equity: list[Decimal]
    gross: list[Decimal]

    def __len__(self) -> int:
        return len(self.labels)

    def __iter__(self) -> Iterator[Bar]:
        return map(Bar, self.labels, self.rows, self.equity, self.gross, strict=True)


def equity_path(summary: dict, account: list[dict] | AccountRows, exposures) -> EquityPath:
    """Per bar label T: mark equity (the last account total at or before T, never a later row, plus
    the unrealized PnL of the exposure rows labelled T), gross notional and the number of open rows."""
    if exposures is None:
        raise unreconciled("EXPOSURE_REPORT_MISSING", "the run has no exposure report")
    if not account:
        raise unreconciled("ACCOUNT_STATE_MISSING", "the account report has no rows")
    exposures = _typed_exposures(exposures)
    if exposures.path is not None and exposures.path[0] == (summary, account):
        return exposures.path[1]  # the report and its daily rows read one path
    _, labels = _labels(summary, exposures)
    try:
        states = _account_states(account, "total")
    except (KeyError, ValueError, ArithmeticError) as exc:
        raise unreconciled("NATIVE_VALUE_UNREADABLE", "an account row has no readable time or total") from exc
    times = [ts for ts, _ in states]
    starting = Decimal(summary["starting_balance_usdt"])
    path = EquityPath(labels, array("q"), [], [])
    for label in labels:
        index = bisect.bisect_right(times, label) - 1
        rows, unrealized, gross = exposures.at(label)
        path.rows.append(rows)
        path.equity.append((states[index][1] if index >= 0 else starting) + unrealized)
        path.gross.append(gross)
    exposures.path = ((summary, account), path)
    return path


def segment_cuts(start_ns: int, end_ns: int, months: int) -> tuple[list[int], int] | None:
    """(bounds in UTC ns, whole segments) of a trade window cut every `months` months from its start (development
    years at 12), the window's end closing a last part segment when it falls on no cut. None for a window of one
    whole segment or less, or a start whose day some month lacks."""
    start, end = datetime.fromtimestamp(start_ns // 10**9, UTC), datetime.fromtimestamp(end_ns // 10**9, UTC)

    def shifted(k: int) -> datetime:
        month = start.month - 1 + k * months
        return start.replace(year=start.year + month // 12, month=month % 12 + 1)

    cuts = [start]
    try:
        while (following := shifted(len(cuts))) <= end:
            cuts.append(following)
    except ValueError:  # a start on a day some month lacks (29-31) has no regular cuts
        return None
    whole = len(cuts) - 1
    if end > cuts[-1]:
        cuts.append(end)
    if whole == 0 or len(cuts) < 3:
        return None
    return [int(moment.timestamp()) * 10**9 for moment in cuts], whole


def _falls(starting: Decimal, path: Iterable[Bar], bounds: list[int]) -> list[tuple[Decimal, int | None, int | None]]:
    """(largest fall, its peak's label, its trough's label) of bar-close mark equity from its running peak in each
    segment [bounds[k], bounds[k + 1]) of the bar labels; the peak runs from the starting balance across segments."""
    falls: list[tuple[Decimal, int | None, int | None]] = [(Decimal(0), None, None)] * (len(bounds) - 1)
    peak, peak_at, k = starting, None, 0
    for point in path:
        while k < len(falls) - 1 and point.label >= bounds[k + 1]:
            k += 1
        if point.equity > peak:
            peak, peak_at = point.equity, point.label
        fall = (peak - point.equity) / peak
        if fall > falls[k][0]:
            falls[k] = (fall, peak_at, point.label)
    return falls


def mark_drawdown(summary: dict, path: EquityPath | list[Bar]) -> dict:
    """Largest fall of bar-close mark equity from its running peak (from the starting balance), over the trade
    window and in each of its development years (segment_cuts at 12 months; null for a window of one year or less), the peak
    carried across years."""
    starting = Decimal(summary["starting_balance_usdt"])
    (worst, worst_peak_at, worst_at), = _falls(starting, path, [-1, 2**63])
    cut = segment_cuts(clock.utc_ns(summary["period_start_utc"]), clock.utc_ns(summary["period_end_utc"]), 12)
    years = None if cut is None else [
        {"mark_max_drawdown": float(fall), "peak_utc": iso_minute(peak_at), "trough_utc": iso_minute(trough_at)}
        for fall, peak_at, trough_at in _falls(starting, path, cut[0])]
    return {"max_drawdown": float(worst), "price_source": "mark", "sampling": "bar_close", "bars": len(path),
            "peak_ns": worst_peak_at, "trough_ns": worst_at, "years": years,
            "limitations": ["Equity inside a bar is not observed; the drawdown is sampled at bar closes"]}


def daily_notional(path: Iterable[Bar]) -> dict[int, Decimal]:
    """Mean gross notional over each UTC day's bar labels of the trade window (flat labels count zero)."""
    sums: defaultdict[int, Decimal] = defaultdict(Decimal)
    counts: Counter[int] = Counter()
    for point in path:
        day = point.label - point.label % DAY_NS
        sums[day] += point.gross
        counts[day] += 1
    return {day: (sums[day] / counts[day]).quantize(MONEY) for day in counts}


# The sealed single-run report

def product_commit(checkout: Path | None = None) -> str:
    """The HEAD commit of the product checkout holding this metrics code (default: this repository),
    recorded as it is: uncommitted or untracked files in the work tree do not change it. The product
    runs from its Git checkout or a product image, which holds its `.git`; outside either it is SOURCE_UNKNOWN."""
    root = Path(checkout) if checkout is not None else paths.REPOSITORY
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True,
                              timeout=30).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise refuse("SOURCE_UNKNOWN", f"{root} is not a Git checkout, and a run records the commit it ran from: "
                                       "use `git clone`, not a downloaded archive", missing=(str(root),)) from exc


def runner_limitations(summary) -> list[str]:
    """The limitations the runner listed in its native summary (engine.write_native_reports: a list)."""
    found = summary.get("limitations") if isinstance(summary, dict) else None
    return [str(item) for item in found] if isinstance(found, list) else []


def _measure(value, population: str) -> dict:
    return {"value": value, "population": population}


def _fact(passed: bool, code: str | None, **counts) -> dict:
    return {"passed": passed, "code": None if passed else code, **counts}


def metrics(reports: Reports) -> dict:
    """The sealed single-run report: only what the stored cycles and daily series cannot give back.

    The product commit that computed it is not part of it: its run row records it. Nothing the stored
    cycles, daily returns or trial row give back is in it (counts of stored rows, compounded or final equity)."""
    summary, audit = reports.summary or {}, reports.audit or {}
    absent = [key for key in SUMMARY_KEYS if summary.get(key) is None]
    if absent:
        raise refuse("REPORT_UNREADABLE", "the native summary lacks " + ", ".join(absent), missing=tuple(absent))
    limitations: list[str] = []  # the runner's own stay in its summary (runner_limitations), which the capture keeps
    fills, orders = reports.fills, reports.orders
    order_ids = {order.get("client_order_id") for order in orders}
    fill_orders = {fill.get("client_order_id") for fill in fills}
    filled = {order.get("client_order_id") for order in orders if _positive(order.get("filled_qty"))}
    activity = {"real_fills": _fact(bool(fills), "NO_FILLS", count=len(fills)),
                "fills_match_orders": _fact(fill_orders <= order_ids and filled <= fill_orders, "FILL_ORDER_UNMATCHED",
                                            count=len(fill_orders))}
    found = None
    try:
        found = cycles(reports.positions, fills)
        activity["cycles_cover_fills"] = _fact(True, None)
    except Unreconciled as exc:
        activity["cycles_cover_fills"] = _fact(False, exc.code)
        limitations.append(str(exc))
    series = daily_returns(reports.returns, summary, limitations)
    activity["returns_compound_to_equity"] = _fact(series is not None, "RETURN_SERIES_UNUSABLE")
    native = audit.get("native_economics")
    try:
        states = _account_states(reports.account, "total", "locked")
    except (KeyError, ValueError, ArithmeticError) as exc:
        states = []
        limitations.append(f"NATIVE_VALUE_UNREADABLE: an account row is unreadable ({type(exc).__name__})")
    endpoints = bool(states) and states[0][1] == Decimal(summary.get("starting_balance_usdt", "NaN")) and (
        native is None or states[-1][1] == Decimal(str(native.get("final_balance_usdt"))))
    activity["account_endpoints_match"] = _fact(endpoints, "ACCOUNT_ENDPOINTS_MISMATCH")
    if found is not None:
        try:
            economics(found, fills, summary, native, limitations)
            activity["cycles_reconcile_audit"] = _fact(native is not None, "AUDIT_ECONOMICS_ABSENT")
        except Unreconciled as exc:
            activity["cycles_reconcile_audit"] = _fact(False, exc.code)
            limitations.append(str(exc))

    drawdown, capital, path = None, None, None
    try:
        exposures = _typed_exposures(reports.exposures)
        path = equity_path(summary, reports.account, exposures)
        assert exposures is not None  # equity_path refused a run without an exposure report
        drawn = mark_drawdown(summary, path)
        drawdown = _drawdown_section(drawn, path, found, reports.positions, exposures,
                                     Decimal(summary["starting_balance_usdt"]))
        active = sum(1 for point in path if point.rows)
        busiest = max(path, key=lambda point: point.gross, default=None)
        capital = {"peak_gross_notional": _measure(money(busiest.gross) if busiest else None, "bars"),
                   "peak_utc": _measure(iso_minute(busiest.label) if busiest and busiest.gross else None, "bars"),
                   "time_in_market": _measure(active / len(path) if path else None, "bars"),
                   "peak_locked_margin": _measure(money(max((locked for _, _, locked in states), default=None))
                                                  if states else None, "account")}
    except Unreconciled as exc:
        limitations.append(str(exc))
    if capital is not None:
        try:
            reading = participation(fills, reports.fill_volumes, _multipliers(reports.positions),
                                    summary.get("execution"))
        except Unreconciled as exc:
            reading = None
            limitations.append(str(exc))
        except (KeyError, ValueError, ArithmeticError, SyntaxError, TypeError):
            reading = None
            limitations.append("NATIVE_VALUE_UNREADABLE: a fill or its minute's volume is unreadable")
        capital["participation"] = _measure(reading, "fills")

    fees: defaultdict[str, dict[str, Any]] = defaultdict(lambda: {"commissions": Decimal(0), "notional": Decimal(0),
                                                                   "fills": 0})
    try:
        multiplier = _multipliers(reports.positions)
        for fill in fills:
            side = fees[fill.get("liquidity_side") or "NO_LIQUIDITY_SIDE"]
            side["commissions"] += _usdt(fill["commission"])
            side["notional"] += Decimal(fill["last_qty"]) * Decimal(fill["last_px"]) * multiplier[fill["event_id"]]
            side["fills"] += 1
        fee_section = {side: {"commissions": money(item["commissions"]), "notional": money(item["notional"]),
                              "fills": item["fills"]} for side, item in sorted(fees.items())}
    except (Unreconciled, KeyError, ValueError, ArithmeticError, SyntaxError, TypeError) as exc:
        fee_section = None
        limitations.append(str(exc) if isinstance(exc, Unreconciled) else
                           "NATIVE_VALUE_UNREADABLE: a fill has no readable commission, quantity, price or position "
                           "multiplier")
    entries = [order for order in orders if not order.get("parent_order_id") and order.get("is_reduce_only") != "True"]
    if found is not None:
        try:
            plan_metrics(orders, fills, reports.positions, found, reports.order_events, reports.lifecycle_events)
        except Unreconciled as exc:
            limitations.append(str(exc))
    return {"populations": {"bars": len(path) if path is not None else None},
            "activity": activity, "drawdown": drawdown, "capital": capital,
            "fees_by_liquidity_side": fee_section,
            "order_funnel": dict(sorted(Counter(order.get("status") for order in entries).items())),
            "limitations": list(dict.fromkeys(limitations))}


def participation(fills: list[dict], volumes: list[dict], multiplier: Mapping[str, Decimal],
                  execution: str | None) -> dict:
    """capital.participation@1: each fill's quantity (times its contract multiplier) over the LAST
    volume of the one-minute execution bar it met (engine.write_fill_volumes), every fill weighted
    equally: median, p95, p99 (nearest rank) and maximum; the largest summed quantity of one contract on
    one bar over that bar's volume; the fills without a bar, on a zero-volume bar and above their bar's
    volume. The engine's settlement and liquidation fills are counted apart. A capacity
    description of the run under its execution mode (a bars market order is not held to the volume, a
    quotes order fills whole), never a measure of fill quality."""
    by_event = {row["event_id"]: row for row in volumes}
    ratios: list[Decimal] = []
    minutes: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
    bars: dict[tuple[str, str], Decimal] = {}
    counts = {"no_bar": 0, "zero_volume": 0, "above_volume": 0, "engine_fills": 0}
    for fill in fills:
        if str(fill.get("client_order_id", "")).startswith(ENGINE_ORDERS):
            counts["engine_fills"] += 1
            continue
        row = by_event.get(fill["event_id"])
        if row is None:
            raise unreconciled("FILL_VOLUME_MISSING", f"fill {fill['event_id']} has no row in fill_volumes.csv")
        if not row["bar_volume"]:
            counts["no_bar"] += 1
            continue
        volume = Decimal(row["bar_volume"])
        if volume == 0:
            counts["zero_volume"] += 1
            continue
        quantity = Decimal(fill["last_qty"]) * multiplier[fill["event_id"]]
        ratios.append(quantity / volume)
        key = (row["instrument_id"], row["bar_ts_open_ns"])
        minutes[key] += quantity
        bars[key] = volume
    counts["above_volume"] = sum(1 for ratio in ratios if ratio > 1)
    ranked = sorted(ratios)

    def rank(share: float) -> float | None:
        return float(ranked[max(math.ceil(share * len(ranked)) - 1, 0)]) if ranked else None

    return {"execution": execution, "fills": len(ranked), "median": rank(0.5), "p95": rank(0.95),
            "p99": rank(0.99), "max": float(ranked[-1]) if ranked else None,
            "minute_max": float(max(total / bars[key] for key, total in minutes.items())) if minutes else None,
            **counts}


def _multipliers(positions: list[dict]) -> dict[str, Decimal]:
    """The contract multiplier of each fill, by event ID, from the position row holding it."""
    found = {}
    for row in positions:
        multiplier = Decimal(row["multiplier"])
        for event in _list(row.get("events", "")):
            found[event["event_id"]] = multiplier
    return found


def _positive(value) -> bool:
    try:
        return Decimal(value) > 0
    except (TypeError, ValueError, ArithmeticError):
        return False


def _safe_tags(order: dict) -> list:
    try:
        return _list(order.get("tags", ""))
    except (SyntaxError, ValueError):
        return []


def _drawdown_section(drawn: dict, path: Iterable[Bar], found: list[dict] | None, positions: list[dict],
                      exposures: ExposureTable, starting: Decimal) -> dict:
    peak, trough = drawn["peak_ns"], drawn["trough_ns"]
    share, top, reason = None, None, None
    if found is None or trough is None:
        reason = "DRAWDOWN_INTERVAL_MISSING"
    else:
        # A label's exposure rows hold positions as of the label, as equity_path's account row at or before it.
        owners: defaultdict[str, set[str]] = defaultdict(set)
        for row in positions:
            owners[row["position_id"]].add(row["instrument_id"])
            # NETTING snapshot IDs differ from the live ID; resolve via instrument ownership
            # only when the exposure ID has a direct, unambiguous native report match.
        def endpoint(label: int | None) -> defaultdict[str, Decimal]:
            values: defaultdict[str, Decimal] = defaultdict(Decimal)
            if label is None:
                return values
            for row, cycle in zip(positions, found, strict=True):
                if cycle["closed"] and cycle["ts_last"] <= label:
                    values[row["instrument_id"]] += cycle["realized"]
            for row in exposures.rows_at(peak, trough)[label]:  # both read in one pass
                names = owners.get(row["position_id"], set())
                if len(names) != 1 or row["realized_pnl"] is None:
                    raise ValueError("NATIVE_REALIZED_SNAPSHOT_MISSING")
                values[next(iter(names))] += row["realized_pnl"] + row["unrealized_pnl"]
            return values
        try:
            high, low = endpoint(peak), endpoint(trough)
            changes = {name: low.get(name, Decimal(0)) - high.get(name, Decimal(0)) for name in low.keys() | high.keys()}
            points = {point.label: point.equity for point in path if point.label in (peak, trough)}
            # The native replay starts flat; the declared initial account is the baseline.
            base = points[peak] if peak is not None else starting
            if abs(sum(changes.values(), Decimal(0)) - (points[trough] - base)) > EQUITY_TOLERANCE:
                reason = "DRAWDOWN_CONTRIBUTION_UNRECONCILED"
            else:
                negative = {name: -value for name, value in changes.items() if value < 0}
                if negative:
                    top, worst = max(negative.items(), key=lambda item: item[1])
                    share = float(worst / sum(negative.values()))
        except ValueError as exc:
            reason = str(exc)
    duration = None if peak is None or trough is None else (trough - peak) / DAY_NS
    return {"mark_max_drawdown": _measure(drawn["max_drawdown"], "bars"),
            "peak_utc": _measure(iso_minute(peak), "bars"), "trough_utc": _measure(iso_minute(trough), "bars"),
            "duration_days": _measure(duration, "bars"), "years": _measure(drawn["years"], "bars"),
            "top_instrument_share_in_drawdown": {**_measure(share, "negative_contributing_instruments"),
                                                     "null_reason": reason},
            "top_instrument": {**_measure(top, "negative_contributing_instruments"), "null_reason": reason}}


def cycle_rows(reports: Reports, found: list[dict]) -> list[dict]:
    """The run_cycle rows: one per native position row, in report order."""
    orders = {order.get("client_order_id"): order for order in reports.orders}
    last_unrealized: dict[str | None, Decimal] = {}
    exposures = _typed_exposures(reports.exposures)
    if exposures:
        for row in exposures.rows_at(latest := exposures.labels[-1])[latest]:
            last_unrealized[row["position_id"]] = last_unrealized.get(row["position_id"], Decimal(0)) + row[
                "unrealized_pnl"]
    rows = []
    for seq, (row, cycle) in enumerate(zip(reports.positions, found, strict=True), 1):
        opening = orders.get(row.get("opening_order_id"), {})
        closing = orders.get(row.get("closing_order_id"), {}) if cycle["closed"] else {}
        plan = _plan_tags(opening) if opening else []
        others = [str(tag) for tag in _safe_tags(closing) if not str(tag).startswith(PLAN_TAG)]
        rows.append({"seq": seq, "instrument_id": row["instrument_id"], "side": "long" if row["entry"] == "BUY" else "short",
                     "ts_opened_ns": cycle["ts_opened"], "ts_closed_ns": cycle["ts_last"] if cycle["closed"] else None,
                     "realized_pnl": cycle["realized"],
                     # not stored: the ledger reads it back as PRICE_PNL
                     "price_pnl": cycle["realized"] + cycle["commissions"] - cycle["funding"],
                     "commissions": cycle["commissions"], "funding": cycle["funding"],
                     "open_unrealized": None if cycle["closed"] else last_unrealized.get(row.get("position_id")),
                     "plan_tag": plan[0] if len(plan) == 1 and len(plan[0]) <= PLAN_TAG_LIMIT else None,
                     "closing_order_type": closing.get("type") or None,
                     "closing_order_tag": others[0][:160] if others else None})
    return rows


def daily_rows(reports: Reports) -> list[tuple[int, float, Decimal | None]]:
    """The run_return rows: trade-window native daily returns with the day's mean gross notional."""
    summary = reports.summary or {}
    start = clock.utc_ns(summary["period_start_utc"])
    try:
        notional = daily_notional(equity_path(summary, reports.account, _typed_exposures(reports.exposures)))
    except Unreconciled:
        notional = {}
    return [(ts, value, notional.get(ts - ts % DAY_NS)) for ts, value in reports.returns if ts >= start]
