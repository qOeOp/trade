"""Write one finished replay's native reports, order events and summary with its statistics
(engine.write_native_reports, engine.write_order_events, engine.summary_statistics); the capital
observer streams the exposure table through ExposureWriter."""

from __future__ import annotations

import csv
import gzip
import io
import shutil
import json
import math
import os
from collections.abc import Iterable, Mapping
from decimal import Decimal
from pathlib import Path

from nautilus_trader.analysis import SharpeRatio
from nautilus_trader.model import ClientOrderId, OrderType, Position, Venue

from engine.config import (ACCOUNT_LOOKBACK_MINUTES, EXECUTION_BAR_MINUTES, MARK_CARRY_MAX_MINUTES, MINUTE_NS,
                           AccountContract, Refusal, Window, utc_text)
from engine.load import DAY_NS, LIFECYCLE_COUNTS, catalog_files, diagnostics
from engine.compare import WORKING
from engine.index_klines import SERIES
from engine.native_csv import refusal_reasons
from engine.warmup import bar_files


EXPOSURE_COLUMNS = ("ts_event_ns", "position_id", "notional_value", "unrealized_pnl", "realized_pnl")
EXPOSURES = "exposures.csv.gz"
ORDER_EVENTS = "order_events.jsonl.gz"
TRAILING = frozenset({OrderType.TRAILING_STOP_MARKET, OrderType.TRAILING_STOP_LIMIT})
FILL_VOLUMES = "fill_volumes.csv"
FILL_VOLUME_COLUMNS = ("event_id", "instrument_id", "ts_event_ns", "bar_ts_open_ns", "bar_volume", "price_low",
                       "price_high")


def json_safe(value):
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def snapshot_equity_usdt(snapshot) -> Decimal:
    if snapshot is None or snapshot.is_stale or snapshot.unpriced_instruments:
        raise Refusal("EQUITY_SNAPSHOT_UNAVAILABLE", "native portfolio equity snapshot is missing or stale")
    equity = snapshot.base_currency_equity
    if equity is None or equity.currency.code != "USDT":
        raise Refusal("EQUITY_SNAPSHOT_UNAVAILABLE", "native portfolio snapshot lacks USDT base equity")
    return equity.as_decimal()


def orders_with_native_deadlines(cache, report):
    """Export optional GTD nanoseconds from native Orders without float coercion."""
    result = report.copy()
    deadlines = []
    for order_id in report.index:
        order = cache.order(ClientOrderId.from_str(str(order_id)))
        if order is None:
            raise Refusal("GTD_DEADLINE_MISSING", f"native order {order_id} missing during GTD deadline export")
        deadline = getattr(order, "expire_time", None)
        if str(order.time_in_force) == "GTD" and deadline is None:
            raise Refusal("GTD_DEADLINE_MISSING", f"native GTD order {order_id} has no deadline")
        deadlines.append(str(deadline) if deadline is not None else "")
    result["expire_time_ns"] = deadlines
    return result


def readable_empty_report(report, columns):
    """Give a zero-row native report the headers its consumers already use."""
    if not report.empty:
        return report
    return report.reindex(columns=list(dict.fromkeys([*report.columns, *columns])))


class ExposureWriter:
    """The exposure table as gzip CSV with a fixed header time, written row by row as the observer values. It holds a
    row per held position per minute, so it is compressed at zlib's level 6: level 9 took a quarter of a 303-contract
    buy-and-hold replay; on real precheck tables level 6 writes it about 6 times faster for 4-7% more bytes, where level 1
    kept in a precheck's ledger capture would be 26-31% larger (#4129); the rows, and so the semantic fingerprint, are
    the same at any level."""

    def __init__(self, path: Path):
        self._raw = path.open("wb")
        self._packed = gzip.GzipFile(filename="", mode="wb", fileobj=self._raw, mtime=0, compresslevel=6)
        self._text = io.TextIOWrapper(self._packed, encoding="utf-8", newline="")
        self._writer = csv.writer(self._text)
        self._writer.writerow(EXPOSURE_COLUMNS)

    def write(self, row) -> None:
        self._writer.writerow(row)

    def flush(self) -> None:
        """Write every row so far to the file, the compressed stream synced (engine.held: before a fork)."""
        self._text.flush()
        self._packed.flush()
        self._raw.flush()

    def move(self, directory: Path) -> None:
        """Go on in a copy of the file in `directory` (a held replay's child, engine.held: the parent keeps the
        original)."""
        copied = directory / Path(self._raw.name).name
        shutil.copyfile(self._raw.name, copied)
        self._raw = copied.open("ab")
        self._packed.fileobj = self._raw

    def close(self) -> None:
        if not self._raw.closed:
            self._text.close()
            self._packed.close()
            self._raw.close()


def write_order_events(orders: Iterable, path: Path) -> None:
    """engine.write_order_events: every cached order's unchanged native events as gzip JSON lines,
    grouped by order ID.

    Only the order of one order's events is causal; the order across orders is a deterministic
    grouping, not the engine's processing order.
    """
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as packed, \
            io.TextIOWrapper(packed, encoding="utf-8", newline="\n") as text:
        for order in sorted(orders, key=lambda value: str(value.client_order_id)):
            events = order.events()
            if not events:
                raise Refusal("ORDER_WITHOUT_EVENTS", f"native order {order.client_order_id} has no event")
            for event in events:
                try:
                    line = json.dumps(event.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                      allow_nan=False)
                except ValueError as exc:
                    raise Refusal("NON_FINITE_EVENT_FIELD", f"an event of native order {order.client_order_id} "
                                                            f"holds NaN or infinity: {exc}") from exc
                text.write(line + "\n")


def write_fill_volumes(orders: Iterable, instruments: list[dict], path: Path, execution: str) -> None:
    """engine.write_fill_volumes: every native fill with the LAST volume and open of the one-minute execution bar it
    met, read from the exported Catalogs: in bars execution the last execution bar handed over at or before it, at its close
    but for a bar a run received late (its comparison's replay, crosscheck.causes.followed; a fill
    between two bars, from a timer or another feed, meets the earlier one's close), in quotes execution the bar of its
    minute (its time floored to the minute); empty without one. The ledger seals the fills' share of that volume from
    it. With it, the prices the market offered the fill (`price_low`, `price_high`): in bars execution the low and high
    of that same bar, in quotes execution the lowest bid and highest ask of the last quote before its nanosecond and
    every quote at it (the export keeps several states of a trade burst in one millisecond, and the engine fills on
    each); empty when there is none. The auditor refuses a buy below the low and a sell above the high
    (engine.audit_prices.fill_price_findings)."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as compute
    import pyarrow.parquet as parquet
    fills = sorted(((event.ts_event, str(order.client_order_id), index, event) for order in orders
                    for index, event in enumerate(order.events()) if type(event).__name__ == "OrderFilled"),
                   key=lambda item: item[:3])
    stamps_of: dict[str, list[int]] = {}
    for ts, _, _, event in fills:
        stamps_of.setdefault(str(event.instrument_id), []).append(ts)
    bar_ns = EXECUTION_BAR_MINUTES * MINUTE_NS
    opened_of: dict[tuple[str, int], int] = {}  # (contract, fill time) -> the open of the bar it met
    volumes: dict[tuple[str, int], str] = {}
    bounds: dict[tuple[str, int], tuple[str, str]] = {}
    for row in instruments:
        instrument = str(row["instrument_id"])
        if not stamps_of.get(instrument):
            continue
        fill_times = np.array(sorted(set(stamps_of[instrument])), dtype=np.int64)
        bars = bar_files(row, f"{EXECUTION_BAR_MINUTES}-MINUTE")
        quotes = execution == "quotes"
        files = catalog_files(row, "QuoteTick") if quotes else bars
        names = ["ts_event"] if quotes else ["ts_init", "ts_event"]  # when each was handed over, and when it closed
        read = [parquet.read_table(file, columns=names) for file in files]
        every, *closes_at = (np.concatenate([table[name].cast(pa.int64()).to_numpy() for table in read] or [np.array([], dtype=np.int64)])
                             for name in names)
        order = np.argsort(every, kind="stable") if np.any(np.diff(every) < 0) else np.arange(len(every))
        ordered = every[order]
        closed = closes_at[0][order] if closes_at else ordered
        # In bars execution the last bar at or before the fill; in quotes execution every state the engine may have
        # matched it on: the last quote before its nanosecond and each quote at it (a trade burst keeps several).
        last = np.searchsorted(ordered, fill_times, side="right") - 1
        first = np.searchsorted(ordered, fill_times, side="left") - 1 if quotes else last
        met = ({at: at - at % MINUTE_NS for at in fill_times.tolist()} if quotes else
               {at: int(closed[bar]) + 1_000_000 - bar_ns
                for at, bar in zip(fill_times.tolist(), last.tolist(), strict=True) if bar >= 0})
        opened_of.update(((instrument, at), opened) for at, opened in met.items())
        closes = pa.array(sorted({opened - 1_000_000 + bar_ns for opened in met.values()}), pa.int64())
        for file in bars:
            table = parquet.read_table(file, columns=["ts_event", "volume"])
            held = table.filter(compute.is_in(table["ts_event"].cast(pa.int64()), value_set=closes))
            for close, volume in zip(held["ts_event"].cast(pa.int64()).to_pylist(), held["volume"].to_pylist(),
                                     strict=True):
                volumes[instrument, close + 1_000_000 - bar_ns] = format(volume.normalize(), "f")
        low, high = ("bid_price", "ask_price") if quotes else ("low", "high")
        starts = np.cumsum([0] + [table.num_rows for table in read])
        chosen: dict[int, list[tuple[int, int]]] = {}  # file -> (row in it, fill time)
        for at, begin, end in zip(fill_times.tolist(), first.tolist(), last.tolist(), strict=True):
            for position in range(max(begin, 0), end + 1):
                flat = int(order[position])
                number = int(np.searchsorted(starts, flat, side="right")) - 1
                chosen.setdefault(number, []).append((flat - int(starts[number]), at))
        offered: dict[int, tuple[Decimal, Decimal]] = {}
        for number, picks in chosen.items():
            table = parquet.read_table(files[number], columns=[low, high]).take(pa.array([row for row, _ in picks]))
            for (_, at), lowest, highest in zip(picks, table[low].to_pylist(), table[high].to_pylist(), strict=True):
                seen = offered.get(at)
                offered[at] = (lowest, highest) if seen is None else (min(seen[0], lowest), max(seen[1], highest))
        for at, (lowest, highest) in offered.items():
            bounds[instrument, at] = (format(lowest.normalize(), "f"), format(highest.normalize(), "f"))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(FILL_VOLUME_COLUMNS)
        for ts, _, _, event in fills:
            instrument = str(event.instrument_id)
            opened = opened_of.get((instrument, ts))
            writer.writerow((str(event.event_id), instrument, ts, "" if opened is None else opened,
                             "" if opened is None else volumes.get((instrument, opened), ""),
                             *bounds.get((instrument, ts), ("", ""))))


def summary_statistics(returns_series: dict[int, float], trade_start_ns: int, end_ns: int,
                       starting_balance: Decimal, final_equity: Decimal) -> dict:
    """engine.summary_statistics: the trading window's return and annual return (final equity over the
    starting balance, annualized over the window's exact length in days) and the native 365-day Sharpe
    ratio of its daily returns, the warm-up left out. Drawdown and win rate are the ledger's, from the
    native reports; a figure that cannot be computed is null with its reason in statistics_notes."""
    if end_ns <= trade_start_ns:
        raise Refusal("TRADING_WINDOW_EMPTY", f"the trading window [{trade_start_ns}, {end_ns}) is empty")
    if starting_balance <= 0:
        raise Refusal("STARTING_BALANCE_NOT_POSITIVE", f"the starting balance is {starting_balance}")
    window_days = Decimal(end_ns - trade_start_ns) / Decimal(DAY_NS)
    trading = {ts: value for ts, value in returns_series.items() if trade_start_ns <= ts < end_ns}
    notes = []
    period_return = annual_return = None
    if final_equity > 0:
        ratio = final_equity / starting_balance
        period_return = str(ratio - 1)
        annual_return = str(ratio ** (Decimal(365) / window_days) - 1)
    else:
        notes.append(f"period_return and annual_return: the final equity {final_equity} USDT is not positive")
    sharpe = SharpeRatio(365).calculate_from_returns(trading)
    if not isinstance(sharpe, (int, float)) or not math.isfinite(sharpe):
        notes.append(f"sharpe_365: the native SharpeRatio of {len(trading)} daily returns is {sharpe!r}")
        sharpe = None
    return {
        "period_start_utc": utc_text(trade_start_ns),
        "period_end_utc": utc_text(end_ns),
        "trading_window_days": str(window_days),
        "trading_day_count": len(trading),
        "starting_balance_usdt": str(starting_balance),
        "final_equity_usdt": str(final_equity),
        "net_change_usdt": str(final_equity - starting_balance),
        "period_return": period_return,
        "annual_return": annual_return,
        "sharpe_365": float(sharpe) if sharpe is not None else None,
        "statistics_notes": notes,
    }


def fixed_limitations(account: Mapping) -> list[str]:
    """engine.fixed_limitations: the environment's standing limitations by execution mode (the account contract
    names the mode and, for quotes, the margin rates)."""
    if account["execution"] == "quotes":
        initial, maintenance = account["initial_margin_rate"], account["maintenance_margin_rate"]
        execution = ("Quotes drive matching: an order fills whole at the best bid or ask in force, one QuoteTick per "
                     "stored quote state and no depth, so a fill never moves the price; the quotes are inferred from "
                     "aggTrades by the import rule, a declared approximation of the exchange's book, not its record")
        liquidation = (f"Liquidation follows the venue's model: positions are valued at the quotes, the maintenance "
                       f"margin is the declared rate ({maintenance}; initial {initial}) on the entry notional and is "
                       f"not re-marked, and a liquidation closes the whole position at the quote in force with no "
                       f"latency; the rates are declared values, not Binance's tiers")
    else:
        execution = ("One-minute execution bars cannot resolve every intrabar order sequence; a resting limit fills "
                     "only when a bar trades through its price, the bar extreme nearer the open is visited first, and "
                     "stops trigger on the bar's traded prices")
        liquidation = "Liquidation is not modelled"
    return [
        execution,
        "Current contract terms approximate historical metadata; fees and margins are assumed values",
        "Contracts are the ones passed in; universe membership is an input the strategy applies, not a runner rule",
        "Open-position valuation is sampled after each one-minute bar close; intrabar exposure and drawdown are "
        "not observed",
        liquidation,
    ]


def write_reports(output: Path, cache, orders, fills, positions, account) -> dict:
    """engine.write_reports: Nautilus's orders, fills, positions and account reports as the CSV files a replay
    seals (engine.compare.TABLES), by file name. A replay, Paper and Live all write them through this."""
    reports = {
        "orders.csv": orders_with_native_deadlines(cache, readable_empty_report(orders, ("status",))),
        "fills.csv": readable_empty_report(fills, ("client_order_id",)),
        "positions.csv": readable_empty_report(positions, ("ts_closed", "realized_pnl", "instrument_id")),
        "account.csv": account,
    }
    for name, report in reports.items():
        report.to_csv(output / name, index=True, index_label="ts_event" if name == "account.csv" else None)
    return reports


def position_at(position, ts: int, instrument):
    """The native Position as it stood at `ts` (its fills and adjustments stamped at or before `ts`), or None when it
    was not open then. A position with no later event is returned as it is; any other is rebuilt from its own events."""
    if position.ts_last <= ts:
        return position if position.is_open else None
    fills = [fill for fill in position.events() if fill.ts_event <= ts]
    if not fills:
        return None
    held = Position(instrument, fills[0])
    for fill in fills[1:]:
        held.apply(fill)
    for adjustment in position.adjustments():
        if adjustment.ts_event <= ts:
            held.apply_adjustment(adjustment)
    return held if held.is_open else None


class HeldPositions:
    """The positions held at each label T, read in label order once T's events are complete: every open position, every
    one closed since the last label and, when there are new ones, every native snapshot (a HEDGING position ID closed
    and reopened by an order naming it keeps its earlier cycle only as a snapshot), each as it stood at T
    (position_at). Cycles of one ID do not overlap, so at most one of them is held at T.

    The cache hands out copies, each with every funding adjustment of its position, so copying every open position at
    every label made a year-long hold cost ever more (#5977). A copy is kept until its position can have changed: by a
    fill (an order closed, or an open one's filled quantity moved) or by its contract's next funding settlement.
    A settlement stamped after the label may still be due (the cache shows it first), so those copies serve one label."""

    def __init__(self) -> None:
        self.copies: list = []  # the open positions as last copied
        self.seen: tuple = ()  # their IDs, the fills (_fills) and their contracts' last settlements when copied
        self.trailing: set = set()  # the trailing orders seen open
        self.closed: set = set()  # the closed position IDs seen at a label
        self.opened: set = set()  # the open position IDs at the last label
        self.snapshots = 0  # the native position snapshots seen at a label

    def _fills(self, cache) -> tuple | None:
        """Differs after any fill; None while a trailing order is open, whose copy grows with each move of its stop."""
        if self.trailing and not self.trailing.isdisjoint(cache.client_order_ids_open()):
            return None
        orders = cache.orders_open()
        if trailing := {order.client_order_id for order in orders if order.order_type in TRAILING}:
            self.trailing |= trailing
            return None
        return cache.orders_closed_count(), {order.client_order_id: order.filled_qty for order in orders}

    def _settled(self, cache) -> list:
        """The time of each copy's contract's last funding settlement (two updates of one rate compare equal)."""
        return [(update := cache.funding_rate(held.instrument_id)) and update.ts_event for held in self.copies]

    def _open(self, cache, ts: int) -> list:
        """cache.positions_open(), in its order, at label ``ts``."""
        ids = set(cache.position_open_ids())
        fills = self._fills(cache) if ids else None
        if fills is None or (ids, fills, self._settled(cache)) != self.seen:
            self.copies = cache.positions_open()
            settled = self._settled(cache)
            self.seen = () if any(stamp and stamp > ts for stamp in settled) else (ids, fills, settled)
        return self.copies

    def at(self, cache, ts: int) -> list:
        opened = self._open(cache, ts)
        ids = {position.id for position in opened}
        self.closed -= ids  # a reopened ID: its next close is a new one
        cycles = list(opened)
        if (fresh := cache.positions_closed_count() - len(self.closed)) > 0:
            # The closed IDs not seen at a label (self.closed holds only closed ones) are those open at the last label
            # and not now, unless a position opened after it and is closed already: only then are all closed IDs
            # read. Reading them at every close made a replay's time grow with the square of its positions (#4789).
            closed = self.opened - ids
            if len(closed) != fresh:
                closed = set(cache.position_closed_ids()) - self.closed
            self.closed.update(closed)
            cycles += map(cache.position, sorted(closed, key=str))
        self.opened = ids
        if len(snapshots := cache.position_snapshots()) > self.snapshots:
            self.snapshots = len(snapshots)
            cycles += sorted(snapshots, key=lambda snapshot: str(snapshot.id))
        held = (position_at(cycle, ts, cache.instrument(cycle.instrument_id)) for cycle in cycles)
        return [position for position in held if position is not None]


def capital_findings(observer, expected_timestamps: int) -> list[str]:
    """engine.capital_findings: the capital observer (engine.run.CapitalObserver) valued every input timestamp and
    every open position in it."""
    findings = list(dict.fromkeys(observer.findings))
    if observer.timestamps != expected_timestamps:
        findings.append(f"CAPITAL_TIMESTAMP_COUNT_MISMATCH: capital observation valued {observer.timestamps} of "
                        f"{expected_timestamps} input timestamps")
    return findings


def write_native_reports(output: Path, replay, strategies: dict, instruments: list[dict], identity: dict,
                         window: Window, account: AccountContract, limitations: list[str],
                         expected_timestamps: int) -> tuple[dict, list[str]]:
    """engine.write_native_reports: write the native reports, order events and summary; return the summary
    and its integrity findings.

    ``replay`` exposes the engine's reports, cache, portfolio, result and capital observer (which
    already wrote the exposure table); ``strategies`` holds each contract's instance by coin (None for a
    contract whose lifecycle misses the window); ``instruments`` are engine.read_market's rows;
    ``identity`` is the strategy and runtime identity the summary carries.
    """
    starting_balance = Decimal(account["starting_balance_usdt"])
    integrity_findings = []
    native_account = replay.portfolio.account(venue=Venue(account["venue"]))
    if native_account is None:
        raise Refusal("NATIVE_ACCOUNT_MISSING", "native portfolio account missing")
    final_equity = snapshot_equity_usdt(replay.portfolio.build_snapshot(native_account.id))
    result = replay.result
    output.mkdir(parents=True, exist_ok=True)
    reports = write_reports(output, replay.cache, replay.orders(), replay.fills(), replay.positions(),
                            replay.account(Venue(account["venue"])))
    with (output / "returns_series.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("ts_event_ns", "native_return"))
        writer.writerows(sorted(result.returns_series.items()))
    positions = reports["positions.csv"]
    orders = reports["orders.csv"]
    denied_or_rejected = bool(orders["status"].isin(("DENIED", "REJECTED")).any())
    for native_strategy in strategies.values():
        if native_strategy is None:
            continue
        findings = native_strategy.replay_integrity_findings(denied_or_rejected)
        if not isinstance(findings, list) or any(not isinstance(item, str) or not item for item in findings):
            raise Refusal("SELF_CHECK_FINDINGS_INVALID", "strategy integrity findings must be nonempty strings")
        for finding in findings:
            coded = f"SELF_CHECK_FINDING: {finding}"
            if coded not in integrity_findings:
                integrity_findings.append(coded)
    if denied_or_rejected:
        reasons = refusal_reasons(event.to_dict() for order in replay.cache.orders() for event in order.events()
                                  if type(event).__name__ in ("OrderDenied", "OrderRejected"))
        integrity_findings.insert(0, "ORDERS_DENIED_OR_REJECTED: the orders report holds DENIED or REJECTED orders"
                                     + (f" ({reasons})" if reasons else ""))
    write_order_events(replay.cache.orders(), output / ORDER_EVENTS)
    write_fill_volumes(replay.cache.orders(), instruments, output / FILL_VOLUMES, account["execution"])
    for finding in capital_findings(replay.observer, expected_timestamps):
        if finding not in integrity_findings:
            integrity_findings.append(finding)
    closed = positions[positions["ts_closed"].notna()]
    pnl = (
        closed["realized_pnl"].astype(str).str.extract(r"(-?[0-9.]+)")[0].astype(float)
    )
    wins = int((pnl > 0).sum())
    statistics = summary_statistics(result.returns_series, window.trade_start_ns, window.end_ns, starting_balance,
                                    final_equity)
    summary = {
        **identity,
        "integrity_findings": integrity_findings,
        "integrity_passed": not integrity_findings,
        "execution": account["execution"],  # bars | quotes, the environment of the effective configuration
        **statistics,
        "closed_trades": len(closed),
        "winning_trades": wins,
        "denied_orders": int((orders["status"] == "DENIED").sum()),
        "rejected_orders": int((orders["status"] == "REJECTED").sum()),
        "data_interval_minutes": EXECUTION_BAR_MINUTES,  # the execution bar, under the name the ledger reads
        "input_start_utc": window.start,
        "trade_start_by_strategy": replay.trade_start_by_strategy,
        "per_coin": [
            {
                "coin": row["coin"],
                "instrument": str(row["instrument_id"]),
                "counts": {**{key: value for key, value in row["counts"].items() if key not in LIFECYCLE_COUNTS},
                           **replay.observer.lifecycle.get(str(row["instrument_id"]), {})},
                **(diagnostics(strategies[row["coin"]]) if strategies[row["coin"]] is not None else {}),
                "positions": sum(positions["instrument_id"] == str(row["instrument_id"])),
            }
            for row in instruments
        ],
        "limitations": [
            *fixed_limitations(account),
            *(["Trade ticks are signal input only: one TradeTick per stored aggregate trade, delivered as custom "
               "data the venue never sees, so it never matches an order or moves the book; a millisecond's trades "
               "follow its quotes, so their order within it is approximate"]
              if any("trade" in row["counts"] for row in instruments) else []),
            *(["Metrics are signal input only: one row of Binance open interest and long/short ratios per five "
               "minutes, delivered as custom data 10 minutes after the archive's create_time (to a source declaring METRICS = \"1-HOUR\" one an hour, of minute 35, at "
               "minute 55); a ratio the archive left empty is None"]
              if any("metrics" in row["counts"] for row in instruments) else []),
            *(f"The {series.words} is signal input only: the close of each of Binance's 5-minute klines, delivered as custom data "
              "5 minutes after it" for name, series in SERIES.items() if any(name in row["counts"] for row in instruments)),
            *([f"Positions on a contract without a MARK at a bar were valued at its latest MARK, at most "
               f"{MARK_CARRY_MAX_MINUTES} minutes old ({len(replay.observer.carried)} intervals in mark_carry)"]
              if replay.observer.carried else []),
            *dict.fromkeys(limitations),
        ],
        "mark_carry": list(replay.observer.carried),
    }
    payload = json.dumps(json_safe(summary), indent=2, allow_nan=False)
    (output / "summary.json").write_text(payload + "\n")  # not echoed to stdout: the capture keeps it once
    return summary, integrity_findings


class AccountSpool:
    """An account report (Nautilus's ReportProvider.generate_account_report) written in batches to a file as a run goes:
    a replay's (AccountReport) and Paper's (engine.paper_account). Each event carries a margin for every instrument
    that holds one, and keeping them all to build the report at the end grew with contracts squared times days: at 209
    contracts, 4.4 GiB at 8 days, and killed at 30 (#5082).

    to_csv writes the bytes DataFrame.to_csv would write from the report built of every event at once:
    - Each batch is Nautilus's own report of its events; each row keeps its ts_event before it in the file.
    - The timestamps are formatted together at the end, as one index.
    - Events stay in time order. The whole report's sort leaves an index in order as it is, and a batch out of
      order is refused.
    A spool reopened (`resume`) continues the file as it is: a Paper recovery cuts it back to its checkpoint first."""

    BATCH = 1000

    def __init__(self, path: Path, resume: bool = False):
        self.path = path
        self.columns: list[str] | None = None  # the header's, written with the first batch
        self.stamp: int | None = None  # the last row's ts_event
        if not resume or not path.is_file():
            path.write_bytes(b"")  # opened per write: a refused run leaves no open file
            return
        with path.open("rb") as stream:
            header = stream.readline()
            if header:
                self.columns = header.decode().rstrip("\n").split(",")[1:]
                stream.seek(max(len(header), path.stat().st_size - (1 << 22)))  # a row is far below 4 MiB
                rows = stream.read().splitlines()
                self.stamp = int(rows[-1].split(b",", 1)[0]) if rows else None

    def write(self, events: list) -> None:
        from types import SimpleNamespace
        from nautilus_trader.analysis import ReportProvider
        import pandas as pd
        for low in range(0, len(events), self.BATCH):
            batch = events[low:low + self.BATCH]
            stamps = [event.ts_event for event in batch]
            if any(later < earlier for earlier, later in zip([*([self.stamp] if self.stamp is not None else []),
                                                              *stamps], stamps, strict=False)):
                raise RuntimeError("account events out of time order: the account report cannot be written in batches")
            frame = ReportProvider.generate_account_report(SimpleNamespace(events=batch))
            if frame.empty:
                continue
            if self.columns is not None and list(frame.columns) != self.columns:
                raise RuntimeError("account report batches have different columns")
            written = [int(stamp.value) for stamp in frame.index]
            frame.index = pd.Index([""] * len(frame), dtype=object)  # each row's timestamp is written by to_csv
            lines = frame.to_csv(index=True, index_label="ts_event", header=self.columns is None).splitlines(True)
            if len(lines) != len(frame) + (self.columns is None):
                raise RuntimeError("an account report row spans lines: its timestamps cannot be written after it")
            rows = lines[1:] if self.columns is None else lines
            text = "".join(lines[:1] if self.columns is None else []) + "".join(
                f"{stamp}{row}" for stamp, row in zip(written, rows, strict=True))
            self.columns = self.columns or list(frame.columns)
            with self.path.open("a", newline="", encoding="utf-8") as stream:
                stream.write(text)
            self.stamp = written[-1]

    def sync(self) -> None:
        """Make the written rows durable: a Paper cut binds them (engine.paper_checkpoint), as it does the journal."""
        with self.path.open("rb") as stream:
            os.fsync(stream.fileno())

    def to_csv(self, path: Path, index: bool = True, index_label: str | None = None) -> None:
        """account.csv (engine.report.write_reports): the batches with each row's timestamp, formatted as one index."""
        import io
        import pandas as pd
        assert index and index_label == "ts_event"
        with self.path.open(newline="", encoding="utf-8") as source:
            source.readline()
            stamps = [int(line.split(",", 1)[0]) for line in source]
        text = io.StringIO()
        pd.DataFrame(index=[pd.Timestamp(stamp, tz="UTC") for stamp in stamps]).to_csv(text, header=False)
        labels = iter(text.getvalue().splitlines())
        with self.path.open(newline="", encoding="utf-8") as source, Path(path).open("w", newline="",
                                                                                     encoding="utf-8") as target:
            if self.columns is None:  # no event: an empty report, as pandas writes it
                target.write("ts_event\n")
            target.write(source.readline())  # the header
            for line in source:
                target.write(next(labels) + line[line.index(","):])


class AccountReport(AccountSpool):
    """The venue account's report, written while the replay runs (AccountSpool). After each chunk (stream), the
    account's new AccountState events go to a working file beside the reports, and those older than
    ACCOUNT_LOOKBACK_MINUTES leave the native cache (Cache.purge_account_events), as in Live, so a strategy reads back
    the same last day of them."""

    def __init__(self, engine, venue: Venue, directory: Path):
        super().__init__(directory / WORKING)
        self.engine, self.venue = engine, venue
        self.last: str | None = None  # the last event written: a purge keeps the latest event

    def drain(self, ts_now: int | None) -> None:
        """Write the account's events since the last drain; with `ts_now` (a chunk's end), then purge those older
        than the lookback from the cache."""
        account = self.engine.portfolio.account(self.venue)
        if account is None:
            return
        events = account.events
        names = [str(event.event_id) for event in events]
        if self.last is not None and self.last not in names:
            raise RuntimeError("the account's last written event left the cache: the report would repeat or miss events")
        fresh = events[names.index(self.last) + 1:] if self.last is not None else events
        self.write(fresh)
        if fresh:
            self.last = str(fresh[-1].event_id)
        if ts_now is not None:
            self.engine.cache.purge_account_events(ts_now, ACCOUNT_LOOKBACK_MINUTES * 60)

    def to_csv(self, path: Path, index: bool = True, index_label: str | None = None) -> None:
        self.drain(None)  # the events since the last chunk
        super().to_csv(path, index, index_label)
        self.path.unlink()


class Replay:
    """One finished engine run: its native reports, cache, portfolio, result and observer."""

    def __init__(self, engine, result, observer, trade_start_by_strategy: dict[str, int],
                 account_report: AccountReport | None = None):
        self.engine, self.result, self.observer, self.account_report = engine, result, observer, account_report
        self.trade_start_by_strategy = trade_start_by_strategy
        self.cache = engine.cache
        self.portfolio = engine.portfolio

    def orders(self):
        return self.engine.generate_orders_report()

    def fills(self):
        return self.engine.generate_fills_report()

    def positions(self):
        return self.engine.generate_positions_report()

    def account(self, venue):  # the one stream wrote, else the engine's (a Replay a test builds)
        return self.account_report or self.engine.generate_account_report(venue=venue)


def mark_timestamps(rows: list[dict]) -> int:
    """engine.report.mark_timestamps: distinct MARK update times over every contract, from the exported Parquet
    files' ts_event column. Updates stamped on a minute close (the export's) fill one bitmap over the
    files' minute range; any other stamp is counted exactly on its own. The files are read one at a time, twice (their
    range, then the bitmap), so one file's stamps are held at a time, not 8 bytes for every contract minute."""
    import numpy as np
    import pyarrow.parquet as parquet
    paths = []
    for row in rows:
        found = sorted((Path(row["catalog_path"]) / "data").glob("mark_prices/**/*.parquet"))
        if not found and (row.get("counts") or {}).get("mark"):
            raise Refusal("EXPORT_MARKS_UNREADABLE", f"{row.get('symbol')}: the receipt counts MARK updates but "
                                                     "no MARK file exists")
        paths += found

    def stamps(path):
        try:
            return parquet.read_table(path, columns=["ts_event"])["ts_event"].to_numpy().astype(np.int64)
        except Exception as exc:
            raise Refusal("EXPORT_MARKS_UNREADABLE", f"{path}: {type(exc).__name__}: {exc}") from exc

    low, high = None, None
    for path in paths:
        values = stamps(path)
        if len(values):
            low = values.min() if low is None else min(low, values.min())
            high = values.max() if high is None else max(high, values.max())
    if low is None:
        return 0
    base = low - low % MINUTE_NS
    seen = np.zeros((high - base) // MINUTE_NS + 1, dtype=bool)
    other = []
    for path in paths:
        values = stamps(path)
        closes = (values + 1_000_000) % MINUTE_NS == 0
        seen[(values[closes] - base) // MINUTE_NS] = True
        if not closes.all():
            other.append(np.unique(values[~closes]))
    return int(seen.sum()) + (len(np.unique(np.concatenate(other))) if other else 0)
