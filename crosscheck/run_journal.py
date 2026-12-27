"""Readings of a Paper or Live run's journal (the runner's events.jsonl): its lines, the positions it held at each
funding settlement and that settlement's cash flow, its equity path, the audit of its native reports and the seal
readings (seal.json) a Paper run is sealed with (`capture`), and the verdict a seal's reasons give. Pure readings: the
Paper database's records are ledger.paper's; Binance's published rates and MARKs are read through market.sources.
"""

from __future__ import annotations

from array import array
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
import gzip
import io
import json
from pathlib import Path
import shutil
import tempfile
import zlib

from crosscheck import delistings
from engine.config import ACCOUNT_CONTRACT, instrument_id, symbol_of, utc_text
from engine.kline_events import KIND as KLINE_EVENTS, LATE_NS, MILLISECOND_NS, sent_times
from ledger import native_reports
from shared import clock


LOG_TAIL_BYTES = 1024 * 1024
# How much of a journal a seal reads at once: it never holds a whole journal, which a long pool run makes larger than the
# Paper controller's memory limit (#4451).
JOURNAL_BLOCK_BYTES = 1024 * 1024
# From how many compressed bytes on the whole journal of a run goes on in a next file. Each file is one INSERT, for which
# Dolt holds some eight times its bytes: a month of a pool run in one file took the ledger service's memory (#6588).
JOURNAL_FILE_BYTES = 16 * 1024 * 1024
# How a run may end without a reason recorded: the user's stop, the engineering duration, a signal, and the end of a
# held run once its positions are closed (engine.paper, HELD_FLAT).
CLEAN_STOPS = frozenset({"STOP_FILE", "SIGTERM", "SIGINT", "DURATION", "HELD_FLAT"})
# The stop reason of a runner killed from outside (a Docker or host restart that did not wait for its stop).
KILLED = "KILLED"
KILLED_EXIT = 137  # 128 + SIGKILL
# The exit status of a runner whose journal could not be written (engine.paper.JOURNAL_FAILED_EXIT; a test keeps them
# equal): with a full disk the summary is as likely missing as the journal's last lines, and this is what the seal has.
JOURNAL_FAILED_EXIT = 3


# The reasons that leave a run's evidence untrusted (user 2026-11-01): it ran other code than declared, or
# reached for a host beyond the allowed ones, or a runner that ran left no journal. Every other reason says
# how the run ended (it crashed, never started, ran out of memory, was refused, raised) and leaves what it
# journaled standing.
UNTRUSTED = frozenset({"SOURCE_MISMATCH", "LEVERAGE_MISMATCH", "EGRESS_DENIED"})


def verdict(reasons) -> str:
    """A sealed run's status from its reasons: invalid only when its evidence cannot be trusted (UNTRUSTED,
    or no journal from a runner that started), else complete, however it ended."""
    found = set(reasons or ())
    return "invalid" if found & UNTRUSTED or ("JOURNAL_MISSING" in found and "START_FAILED" not in found) else "complete"


def _decimal(value) -> Decimal | None:
    """A Nautilus money or quantity string ('99999.59855800 USDT', '0.01') as a Decimal."""
    if value is None:
        return None
    try:
        return Decimal(str(value).split(" ", 1)[0])
    except InvalidOperation:
        return None


MINUTE_NS = 60 * 10**9
DAY_NS = 86_400 * 10**9


def sealed_blocks(files: Mapping[str, bytes]) -> Iterator[bytes]:
    """A sealed run's journal from its files: each day's gzip file in path order, decompressed in blocks as
    journal_blocks reads a file. The one decoder of the sealed stream and the reconciliation (CF-24)."""
    for name in sorted(name for name in files if name.startswith("events/")):
        with gzip.GzipFile(fileobj=io.BytesIO(files[name])) as stream:
            yield from line_blocks(stream.read)


def journal_lines(data: bytes) -> tuple[list[dict], int]:
    """The parsed journal lines and the count of unreadable ones (a crash can cut the last line)."""
    lines, unreadable = [], 0
    for raw in data.splitlines():
        try:
            value = json.loads(raw)
        except ValueError:
            unreadable += 1
            continue
        if isinstance(value, dict) and isinstance(value.get("wall_ns"), int) and isinstance(value.get("kind"), str):
            lines.append(value)
        else:
            unreadable += 1
    return lines, unreadable


def journal_blocks(path: Path) -> Iterator[bytes]:
    """A journal file's bytes in blocks of whole lines of about JOURNAL_BLOCK_BYTES, the last one with any cut line;
    journal_lines of each, in order, are journal_lines of the whole file. Nothing for a missing file or a symlink."""
    if not path.is_file() or path.is_symlink():
        return
    with path.open("rb") as stream:
        yield from line_blocks(stream.read)


def line_blocks(read: Callable[[int], bytes], size: int | None = None, cut: bool = True) -> Iterator[bytes]:
    rest = b""
    while chunk := read(size or JOURNAL_BLOCK_BYTES):
        data = rest + chunk
        end = data.rfind(b"\n") + 1
        if end:
            yield data[:end]
        rest = data[end:]
    if rest and cut:
        yield rest


class JournalFile:
    """A journal's lines (journal_lines), read again in bounded blocks on each pass over them: a journal file's (the
    lines a seal reads), or a sealed run's from its files (paper_files with "events/", sealed_blocks: the lines a
    comparison reads). Neither holds a whole journal."""

    def __init__(self, source: Path | Mapping[str, bytes]):
        self.source = source

    def __iter__(self) -> Iterator[dict]:
        blocks = journal_blocks(self.source) if isinstance(self.source, Path) else sealed_blocks(self.source)
        for block in blocks:
            yield from journal_lines(block)[0]


class _Gzip:
    """gzip.compress(data, mtime=0) of data given in pieces, byte for byte: zlib's gzip stream at gzip's level with
    gzip.compress's header (no timestamp, OS byte 255)."""

    def __init__(self):
        self._zlib = zlib.compressobj(9, zlib.DEFLATED, 31)  # gzip's level and header
        self._parts: list[bytes] = []
        self.size = 0  # the compressed bytes given out so far

    def add(self, data: bytes) -> None:
        self._parts.append(self._zlib.compress(data))
        self.size += len(self._parts[-1])

    def finish(self) -> bytes:
        data = b"".join(self._parts) + self._zlib.flush()
        return data[:4] + b"\0\0\0\0" + data[8:9] + b"\xff" + data[10:]


MARK_LOOKBACK_MS = 10 * 60_000  # how far before a settlement its MARK minute is looked for
MARK_PAGE_MS = 499 * 60_000  # the MARK minutes one markPriceKlines request gives (market.sources.PAGE)
SIDES = {"LONG": 1, "SHORT": -1, "FLAT": 0}  # a position side's sign


def _money(value: Decimal) -> Decimal:
    return value.quantize(native_reports.MONEY, ROUND_HALF_EVEN)


def signed_quantity(event: dict) -> Decimal:
    """A position event's signed quantity: its exact quantity by its side (the native signed_qty is a float)."""
    if event.get("quantity") is not None and event.get("side") in SIDES:
        return (_decimal(event["quantity"]) or Decimal(0)) * SIDES[event["side"]]
    return _decimal(event.get("signed_qty")) or Decimal(0)


class Positions:
    """Each contract's position events, each with the latest bar close the contract had journaled before it: what
    held_at reads for any settlement times, so a seal learns them after its one pass (the settlements Binance
    published are asked once the pass has said which contracts held a position)."""

    def __init__(self) -> None:
        self._close: dict[str | None, int] = {}
        self._events: dict[str | None, list[tuple[int | None, str, Decimal | None]]] = {}

    def see(self, line: dict) -> None:
        iid = line.get("instrument_id")
        if line["kind"] == "bar":
            close = line.get("ts_event") or 0
            if iid not in self._close or close > self._close[iid]:
                self._close[iid] = close
        elif line["kind"] == "position" and line.get("position_id"):
            quantity = signed_quantity(line)
            self._events.setdefault(iid, []).append((self._close.get(iid), line["position_id"],
                                                     None if line.get("type") == "PositionClosed" or not quantity
                                                     else quantity))

    def held_at(self, due: dict[str, list[int]]) -> dict[tuple[str, int], dict[str, Decimal]]:
        """The positions (position ID -> signed quantity) each contract held at each settlement in `due` (contract ->
        settlement times). A replay settles once the bars closing before a settlement and every fill they caused are
        applied, and before the bar closing after it; so are the position events journaled before that contract's
        first bar stamped after the settlement: the first that takes its latest close past the settlement."""
        found: dict[tuple[str, int], dict[str, Decimal]] = {}
        for iid, times in due.items():
            events, applied, open_ = self._events.get(iid, []), 0, dict[str, Decimal]()
            for at in sorted(times):
                while applied < len(events) and ((close := events[applied][0]) is None or close <= at):
                    _, position, quantity = events[applied]
                    if quantity is None:
                        open_.pop(position, None)
                    else:
                        open_[position] = quantity
                    applied += 1
                found[(iid, at)] = dict(open_)
        return found


def settle(positions: dict[str, Decimal], rate: Decimal, mark: Decimal) -> Decimal:
    """The account's funding cash flow of one settlement, as Nautilus's simulated exchange settles it: each position's
    notional at the MARK, rounded to USDT's precision, times the rate, a long paying a positive rate (rc7
    crates/backtest/src/exchange.rs settle_funding_rate)."""
    return sum((_money(-(_money(abs(quantity) * mark)) * rate * (1 if quantity > 0 else -1))
                for quantity in positions.values()), Decimal(0))


def settlements(lines: Lines,
                published: dict[str, list[tuple[int, Decimal | None, Decimal | None]]] | None = None) -> list[dict]:
    """Each settlement's funding by time: {instrument_id, settlement_ns, rate, mark, positions, funding}, funding None
    when positions were held and the rate or MARK is unknown. Sandbox
    settles none (it takes no funding or MARK data, rc7 crates/adapters/sandbox), so these are the settlements a replay
    of the same journal would make. `published` gives each contract's settlements as the exchange published them
    (published_settlements: the rate, and the MARK a replay settles at), which a seal uses; without it they are the
    journal's estimate of a running run: the rate and latest MARK the stream gave right after each settlement."""
    read = Reading.of(lines)
    if published is None:
        published = read.streamed
    held = read.positions.held_at({iid: [at for at, _, _ in rows] for iid, rows in published.items()})
    found = []
    for iid, rows in published.items():
        for at, rate, mark in rows:
            positions = held[(iid, at)]
            # A position held without a published rate or MARK: its funding is unknown (None), not zero.
            funding = (Decimal(0) if not positions else settle(positions, rate, mark)
                       if rate is not None and mark is not None else None)
            found.append({"instrument_id": iid, "settlement_ns": at, "rate": rate, "mark": mark,
                          "positions": positions, "funding": funding})
    return sorted(found, key=lambda item: (item["settlement_ns"], item["instrument_id"]))


def published_settlements(lines: Lines, stopped_ns: int | None, asked: dict[tuple, list] | None = None,
                          ) -> dict[str, list[tuple[int, Decimal | None, Decimal | None]]]:
    """The settlements Binance published for each contract the run held a position on, from its input start to its
    stop: (settlement_ns, rate, mark), the mark the close of the last MARK minute ending at or before the settlement,
    the one a replay settles at (market.write_marks stamps a minute at its close). The rates are those the market
    imports (market.rest_funding); a mark is read only where a position was held. A source that does not answer
    refuses the seal, which the next round retries. `asked`: answers already read, by request, added to (#4787)."""
    from market import sources

    def ask(name: str, *request) -> list:  # `asked`'s answer to the request, else Binance's, kept in `asked`
        known = {} if asked is None else asked
        if (name, *request) not in known:
            known[(name, *request)] = getattr(sources, name)(*request)
        return known[(name, *request)]
    read = Reading.of(lines)
    started, held = read.started, read.held
    if not held or started is None or not isinstance(started.get("input_start_ns"), int) or not stopped_ns:
        return {}
    start_ms, end_ms = started["input_start_ns"] // 10**6, stopped_ns // 10**6 + 1
    rates = {iid: [(at * 10**6, Decimal(rate)) for at, rate in ask("rest_funding", symbol_of(iid), start_ms, end_ms)]
             for iid in sorted(held)}
    positions = read.positions.held_at({iid: [at for at, _ in rows] for iid, rows in rates.items()})
    found: dict[str, list[tuple[int, Decimal | None, Decimal | None]]] = {}
    for iid, rows in rates.items():
        # Each held settlement's MARK window: the minutes from MARK_LOOKBACK_MS before the last minute closing at or
        # before it to that minute. Windows that fit one page together are read in one request.
        windows = {at: ((at // 10**6 - 59_999) // 60_000 * 60_000 - MARK_LOOKBACK_MS,
                        (at // 10**6 - 59_999) // 60_000 * 60_000 + 60_000)
                   for at, _ in rows if positions[(iid, at)]}
        spans: list[list[int]] = []
        for low, high in sorted(windows.values()):
            if spans and max(spans[-1][1], high) - spans[-1][0] <= MARK_PAGE_MS:
                spans[-1][1] = max(spans[-1][1], high)
            else:
                spans.append([low, high])
        opens = {int(row[0]): row[4] for low, high in spans
                 for row in ask("rest_klines", "MARK", symbol_of(iid), "1m", low, high)}
        for at, rate in rows:
            mark = None
            if at in windows:
                low, high = windows[at]
                # the close of the last minute in its window closing at or before the settlement
                mark = next((Decimal(opens[opened]) for opened in range(high - 60_000, low - 1, -60_000)
                             if opened in opens and (opened + 59_999) * 10**6 <= at), None)
            found.setdefault(iid, []).append((at, rate, mark))
    return found


def equity_path(lines: Lines, settled: list[dict] | None = None,
                ) -> tuple[list[tuple[int, Decimal]], list[tuple[int, Decimal | None]]]:
    """The account's equity at each journalled minute (balance, open profit and the funding Sandbox does not
    settle: `settled`, settlements(lines) when not given) and each settlement's funding cash flow, by time."""
    read = Reading.of(lines)
    return with_funding(sorted(read.points, key=lambda point: point[0]), settlements(read) if settled is None else settled)


def with_funding(points: list[tuple[int, Decimal]], settled: list[dict],
                 ) -> tuple[list[tuple[int, Decimal]], list[tuple[int, Decimal | None]]]:
    """Each (minute, equity without funding) point, in time order, plus the funding settled before its minute's end (a
    snapshot is taken as its minute ends; one stamped at the end is the next minute's, as in crosscheck.equity), and each
    settlement's funding by time (None when unknown, which the equity leaves out)."""
    funding_by_ns = sorted(((item["settlement_ns"], item["funding"]) for item in settled), key=lambda item: item[0])
    path: list[tuple[int, Decimal]] = []
    applied, funding = 0, Decimal(0)
    for minute, value in points:
        while applied < len(funding_by_ns) and funding_by_ns[applied][0] < minute + MINUTE_NS:
            funding += funding_by_ns[applied][1] or Decimal(0)
            applied += 1
        path.append((minute, value + funding))
    return path, funding_by_ns


def _ceil_minute(ns: int) -> int:
    return -(-ns // MINUTE_NS) * MINUTE_NS


def audit_inputs(row: dict, inputs: Path, lines: Lines, summary: dict) -> tuple[dict, dict]:
    """(summary.json, input-coverage.json) for engine.audit over a run's native reports, in a replay's shape. The
    window runs from the input start (a recovery keeps its run's, so the first started line holds it) to the minute
    after the last stop was asked (the stop's own cancels are no gap), every instance trading from it. Entry membership
    is the declaration's (inputs/universe.json, from the input start to that month's end) and each later month the
    journal says the runner read with the contract a member (engine.membership.Membership); each contract's data ends at
    the last bar the journal took (stamped at its close, as the export's last_bar_ns); the fees are the declared
    ones; the clock is live (Sandbox stamps a fill's account update after the fill). The counts the audit holds the reports to come from the journal and the runner's summary, not from the
    reports (both from the one native event stream)."""
    from engine.load import COVERAGE_FORMAT, strategy_id
    read = Reading.of(lines)
    started, asked, members, closed, ended, last_bar = (read.started, read.asked, read.members, read.closed, read.ended,
                                                        read.last_bar)
    if started is None:
        raise ValueError("the journal has no started line: audit() audits none")
    start = started["input_start_ns"]
    end = max(_ceil_minute(asked or summary["stopped_ns"]), start + MINUTE_NS)
    universe = json.loads((inputs / "universe.json").read_bytes())["membership"]
    first_month_end = clock.month_end(start // clock.MS_NS) * clock.MS_NS
    membership = {symbol: [[max(low, start), min(high, first_month_end)] for low, high in universe.get(symbol, [])
                           if high > start and low < first_month_end] for symbol in row["symbols"]}
    for line in members:
        if line.get("symbol") in membership:
            month = date.fromisoformat(line["month"] + "-01")
            span = [clock.day_ns(month), clock.day_ns(clock.next_month(month))]
            if span not in membership[line["symbol"]]:
                membership[line["symbol"]].append(span)
    instances = (summary.get("instances") or {}).values()
    window = {"start": utc_text(start), "trade_start": utc_text(start), "end": utc_text(end)}
    audited = {
        "input_start_utc": window["start"], "period_start_utc": window["trade_start"], "period_end_utc": window["end"],
        "market_day": row["market_day"], "per_coin": [], "clock": "live", "delisted": read.delisted,
        "trade_start_by_strategy": {item["strategy_id"]: item["input_start_ns"] for item in instances},
        "integrity_passed": not summary.get("orders_denied_or_rejected")
                            and not any(item.get("integrity_findings") for item in instances),
        "denied_orders": sum(kind == "OrderDenied" for kind in ended.values()),
        "rejected_orders": sum(kind == "OrderRejected" for kind in ended.values()),
        "closed_trades": len(closed), "winning_trades": sum((_decimal(line.get("realized_pnl")) or 0) > 0 for line in closed),
        "starting_balance_usdt": (summary.get("account") or {}).get("starting_balance_usdt"),
        "final_equity_usdt": str(_decimal(summary.get("balance_total"))),
    }
    fees = row["config"].get("fees") or {}
    coverage = {"format": COVERAGE_FORMAT, "effective_config": window,
                "input_identity": {"market_day": row["market_day"], "run_settlements": delistings.of(read)},
                "membership": {"market_day": row["market_day"], "membership": membership},
                "export_receipts": {symbol: {"pieces": [{"instrument_id": instrument_id(symbol),
                                                         "strategy_id": strategy_id(symbol),
                                                         "last_bar_ns": last_bar.get(instrument_id(symbol))}],
                                             "assumed": {"maker_fee": fees.get("maker"), "taker_fee": fees.get("taker")}}
                                    for symbol in row["symbols"]}}
    return audited, coverage


def audit(row: dict, output: Path, lines: Lines, summary: dict | None) -> dict | None:
    """engine.audit over the native reports the runner left in ``<output>/reports/`` (engine.paper.write_native_reports),
    with its inputs from audit_inputs (on a live clock: engine.live_fill_changes): {passed, findings, scope,
    fill_account_lag_ns_max, venue_cancels, venue_cancel_lead_ns_max (engine.audit.venue_cancel_lead)}. passed is None
    when a runner that wrote its summary left no reports, took no bar and stopped before any was due (_due), or
    when its inputs or the audit raised (their own defect or the writer's, never a finding). None without a summary."""
    from engine import audit as native
    reports = output / "reports"
    if summary is None:
        return None
    read = Reading.of(lines)
    start = read.started.get("input_start_ns") if read.started is not None else None
    if not (reports / "orders.csv").is_file() or not isinstance(start, int):
        return {"passed": None, "findings": [], "scope": "the runner left no native reports or no input start"}
    if not _due(read.started, read.asked or summary["stopped_ns"])[1] and \
            not (read.latest_close is not None and read.latest_close > start):
        return {"passed": None, "findings": [], "scope": "the run stopped before any bar was due or taken"}
    try:  # any exception, from the audit's inputs or the audit, so the run still seals (ledger.paper)
        audited, coverage = audit_inputs(row, output.parent / "inputs", read, summary)
        with tempfile.TemporaryDirectory(prefix="paper-audit-") as name:
            run = Path(name) / "reports"
            shutil.copytree(reports, run)
            (run / "summary.json").write_text(json.dumps(audited), encoding="utf-8")
            (Path(name) / native.COVERAGE).write_text(json.dumps(coverage), encoding="utf-8")
            result = native.audit(run)
    except Exception as exc:
        return {"passed": None, "findings": [], "scope": f"the audit failed: {type(exc).__name__}: {exc}"}
    return {**{key: result[key] for key in ("passed", "findings", "scope")},
            "fill_account_lag_ns_max": (result.get("native_economics") or {}).get("fill_account_lag_ns_max"),
            "venue_cancels": result.get("venue_cancels"), "venue_cancel_lead_ns_max": result.get("venue_cancel_lead_ns_max")}


def killed(asked: bool, summary: dict | None, exit_code: int | None, oom_killed: bool) -> bool:
    """Whether the runner was killed from outside: SIGKILL, not at its memory limit, before it wrote its summary,
    and not after `paper stop` asked it through the STOP file (`asked`: that kill is the stop's own fallback for a
    runner that did not stop)."""
    return exit_code == KILLED_EXIT and summary is None and not oom_killed and not asked


class Closes:
    """A run's bars by contract and close, five bytes a contract's minute and nothing of the bars themselves: the closes
    that came (came) and how many bars, each repeat counted, the run received more than LATE_NS after Binance sent them
    (late: the first kline_events E of a bar's close, engine.kline_events.received). A bar and its E come in either
    order, any time apart, and neither's clock is trusted to be past the close. A row is a UTC day of a contract's
    closes at one offset in the minute; each minute there has a state and one time, in ms from its close: E, or until
    it is journalled the receipt of the bar waiting for it."""
    CAME, SENT, WAITS = 1, 2, 4  # a minute's state: a bar came, its time is E, its time is a receipt
    LATE = LATE_NS // MILLISECOND_NS
    FAR = 2**31 - 1  # ms, 24 days: a time further from its close is kept as this far

    def __init__(self) -> None:
        self.late = 0
        self._rows: dict[str, dict[tuple[int, int], tuple[bytearray, array]]] = {}
        self._repeats: dict[str, dict[int, list[int]]] = {}  # contract -> close -> the further receipts waiting for its E

    def _minute(self, iid: str, close: int) -> tuple[bytearray, array, int]:
        """The states and times of the contract's row with the close, grown to hold it, and its place there."""
        rows, key = self._rows.setdefault(iid, {}), (close // DAY_NS, close % MINUTE_NS)
        states, times = rows.get(key) or rows.setdefault(key, (bytearray(), array("i")))
        at = close % DAY_NS // MINUTE_NS
        if at >= len(states):
            states.extend(bytes(at + 1 - len(states)))
            times.extend([0] * (at + 1 - len(times)))
        return states, times, at

    def bar(self, iid: str, close: int, receipt: object) -> None:
        states, times, at = self._minute(iid, close)
        states[at] |= self.CAME
        if not isinstance(receipt, int):
            return
        received = -((close - receipt) // MILLISECOND_NS)  # rounded up: E and LATE are whole ms, so late stays exact
        if states[at] & self.SENT:
            self.late += received - times[at] > self.LATE
        elif states[at] & self.WAITS:
            self._repeats.setdefault(iid, {}).setdefault(close, []).append(received)
        else:
            states[at] |= self.WAITS
            times[at] = max(-self.FAR, min(received, self.FAR))

    def event(self, iid: str, close: int, sent_ns: int) -> None:
        states, times, at = self._minute(iid, close)
        if states[at] & self.SENT:  # the first of a close stands
            return
        sent = (sent_ns - close) // MILLISECOND_NS
        if states[at] & self.WAITS:
            waiting = [times[at], *self._repeats.get(iid, {}).pop(close, ())]
            self.late += sum(received - sent > self.LATE for received in waiting)
        states[at], times[at] = states[at] & self.CAME | self.SENT, max(-self.FAR, min(sent, self.FAR))

    def came(self, iid: str, after: int, last: int) -> int:
        """The distinct closes of the contract's bars in (after, last]."""
        found = 0
        for (day, offset), (states, _) in self._rows.get(iid, {}).items():
            first = day * DAY_NS + offset
            due = states[max(0, (after - first) // MINUTE_NS + 1):max(0, (last - first) // MINUTE_NS + 1)]
            found += len(due.translate(None, bytes((0, self.SENT))))  # less the minutes no bar came for
        return found


def _due(started: dict | None, stopped_ns: int | None) -> tuple[list[str], int, int]:
    """(the run's contracts, the one-minute bars due for each, the last due close): every close after T (the started
    line's input start) that Binance would have sent more than engine.kline_events.LATE_NS before the stop."""
    if started is None or not isinstance(started.get("input_start_ns"), int) or not stopped_ns:
        return [], 0, 0
    start = started["input_start_ns"]
    # The closes start + k minutes - 1 ms, k from 1, with close + LATE_NS before the stop.
    due = max(0, (stopped_ns - LATE_NS + MILLISECOND_NS - start - 1) // MINUTE_NS)
    return [instrument_id(symbol) for symbol in started.get("symbols") or ()], due, start + due * MINUTE_NS - MILLISECOND_NS


def missing_bars(read: Reading, stopped_ns: int | None) -> int:
    """The bars due for each of the run's contracts (_due) less the distinct closes the journal took: a feed that
    comes up late, drops before the stop or never answers counts, as does one down across a recovery."""
    missing = 0
    for iid in _due(read.started, stopped_ns)[0]:
        # Binance owes a delisted contract no bar after it; the last one it does owe closes at that time.
        ended = min(stopped_ns or 0, read.delisted.get(iid, stopped_ns or 0) + LATE_NS)
        _, due, last = _due(read.started, ended)
        missing += max(0, due - read.closes.came(iid, last - due * MINUTE_NS, last)) if due else 0
    return missing


class Reading:
    """What a run's journal says, taken line by line (see) as it is read or grows: held, never the journal. The one
    reading of a sealed run (capture), a running one (paper.journal.Journal) and a compared one (paper.compare)."""

    def __init__(self) -> None:
        self.first: dict | None = None
        self.last: dict | None = None
        self.started: dict | None = None  # the first started line
        self.kinds: Counter = Counter()
        self.orders: Counter = Counter()  # order lines by type
        self.refused: list[str] = []
        self.stop_file = False  # whether a stop was asked through the STOP file
        self.asked: int | None = None  # when the last stop was asked
        self.members: list[dict] = []  # membership lines with the contract a member
        self.closed: list[dict] = []  # PositionClosed lines
        self.ended: dict = {}  # client order ID -> OrderDenied or OrderRejected
        self.last_bar: dict[str, int] = {}  # contract -> its latest bar close
        self.latest_close: int | None = None  # of any bar
        self.held: set[str] = set()  # the contracts of the position lines
        self.points: list[tuple[int, Decimal]] = []  # each snapshot's minute and equity without funding, journal order
        # contract -> (settlement_ns, rate, mark) as the stream gave them right after each settlement
        self.streamed: dict[str, list[tuple[int, Decimal | None, Decimal | None]]] = {}
        self.delisted: dict[str, int] = {}  # contract -> when Binance delisted it
        self.scheduled: dict[str, int] = {}  # contract -> when the run read its delisting scheduled, unless withdrawn since
        self.noticed: dict[str, int] = {}  # contract -> when the run first gave its source the PRE_CLOSE
        self.settlements: dict[str, dict] = {}  # contract -> its latest settlement line (engine.settlement)
        self.positions = Positions()
        self.closes = Closes()
        self.input_start: int | None = None  # the first `waiting` line's: a run warming up
        # Wall times (held_since): of the first `resumed`, and of the first that fell back: the runner followed it at once
        # with a PAPER_RECOVERY_UNAVAILABLE refusal and went on (a later bar; a refused recovery stops without one).
        self._resumed: int | None = None
        self._fallen: int | None = None
        self._latest: int | None = None  # of the latest `resumed`
        self._after = ""  # "resumed" on the line after a `resumed`, "refused" after its refusal until a bar

    @property
    def recovery_declared(self) -> bool | None:
        """Whether the run's source declares the recovery protocol, as its runner judged it and journalled it on the
        `started` line (engine.paper_session.declares_recovery); None before that line or when it has no verdict."""
        found = (self.started or {}).get("recovery_declared")
        return found if isinstance(found, bool) else None

    @property
    def held_since(self) -> int | None:
        """When the run was first held (engine.paper_session, held): its first `resumed` for a source without the
        recovery protocol, and for one with it the first that fell back (_fallen): a recovery that crossed a funding
        settlement (Session.hold). A run with no verdict is not taken as held."""
        return {None: None, False: self._resumed, True: self._fallen}[self.recovery_declared]

    @classmethod
    def of(cls, lines: Lines) -> Reading:
        """The reading of `lines`, or `lines` when already one."""
        if isinstance(lines, Reading):
            return lines
        read = cls()
        for line in lines:
            read.see(line)
        return read

    def see(self, line: dict) -> None:
        kind = line["kind"]
        if self.first is None:
            self.first = line
        self.last = line
        self.kinds[kind] += 1
        self.positions.see(line)
        if kind == "resumed":
            self._after, self._latest = kind, line.get("wall_ns")
            self._resumed = self._resumed or self._latest
        elif self._after == "resumed":
            self._after = "refused" if kind == "refusal" and line.get("code") == "PAPER_RECOVERY_UNAVAILABLE" else ""
        elif self._after == "refused" and kind == "bar":
            self._after, self._fallen = "", self._fallen or self._latest
        if kind == "bar":
            close = line.get("ts_event")
            if isinstance(close, int):
                self.closes.bar(str(line.get("instrument_id")), close, line.get("ts_init"))
                self.last_bar[line["instrument_id"]] = max(close, self.last_bar.get(line["instrument_id"], 0))
            if self.latest_close is None or (close or 0) > self.latest_close:
                self.latest_close = close or 0
        elif kind == KLINE_EVENTS:
            for iid, at, sent in sent_times(line):
                self.closes.event(iid, at, sent)
        elif kind == "started":
            self.started = self.started or line
        elif kind == "waiting":
            self.input_start = line.get("until_ns") if self.input_start is None else self.input_start
        elif kind == "stop_requested":
            self.stop_file = self.stop_file or line.get("reason") == "STOP_FILE"
            self.asked = line["wall_ns"] if self.asked is None else max(self.asked, line["wall_ns"])
        elif kind == "refusal":
            self.refused.append(f"REFUSED:{line.get('code')}")
        elif kind == "order":
            self.orders[line.get("type")] += 1
            if line.get("type") in ("OrderDenied", "OrderRejected"):
                self.ended[line.get("client_order_id")] = line.get("type")
        elif kind == "position":
            if line.get("instrument_id"):
                self.held.add(line["instrument_id"])
            if line.get("type") == "PositionClosed":
                self.closed.append(line)
        elif kind == "membership":
            if line.get("member") is True:
                self.members.append(line)
        elif kind == "delisted":
            self.delisted[line["instrument_id"]] = line["termination_ns"]
        elif kind == "instrument_status" and line.get("action") == "PRE_CLOSE":
            self.noticed.setdefault(line["instrument_id"], line["ts_event"])
        elif kind == "delisting_scheduled" and line["scheduled_ms"] is None:
            self.scheduled.pop(line["symbol"], None)
        elif kind == "delisting_scheduled":
            self.scheduled.setdefault(line["symbol"], line["ts_event"])
        elif kind == "settlement":
            self.settlements[line["instrument_id"]] = line
        elif kind == "snapshot":
            balance, unrealized = _decimal(line.get("balance_total")), _decimal(line.get("unrealized_pnl"))
            if balance is not None and unrealized is not None:
                self.points.append((line.get("minute_ns") or 0, balance + unrealized))
        elif kind == "funding_settlement":
            if line.get("settlement_ns"):
                self.streamed.setdefault(line["instrument_id"], []).append(
                    (line["settlement_ns"], _decimal(line.get("stream_rate")), _decimal(line.get("mark"))))


# A journal's lines, or what one pass over them read.
type Lines = Iterable[dict] | Reading


def readings(row: dict, lines: Lines, unreadable: int, summary: dict | None, exit_code: int | None,
             egress: bytes | None, start_failed: bool = False, oom_killed: bool = False, failures: int = 0,
             path_and_funding: tuple[list[tuple[int, Decimal]], list[tuple[int, Decimal | None]]] | None = None,
             audited: dict | None = None) -> dict:
    """seal.json: the run's status with its reasons, and the readings computed once at sealing. A runner killed
    from outside (killed()) ends the run as a stop does: what it journaled stands, its stop reason is KILLED.
    `failures` counts the records of the run's runtime_failures.jsonl; `path_and_funding` is equity_path(lines, ...)
    with the settlements to account (a seal's are the published ones), else the journal's estimate; `audited` is
    audit()'s result: findings add AUDIT_FINDINGS, reports it could not audit AUDIT_NOT_RUN."""
    reasons: list[str] = ["START_FAILED"] if start_failed else []
    read = Reading.of(lines)
    first, last, started, kinds, orders = read.first, read.last, read.started, read.kinds, read.orders
    refused, asked, closed = read.refused, read.stop_file, len(read.closed)
    ended_by_kill = killed(asked, summary, exit_code, oom_killed)
    if first is None:
        reasons.append("JOURNAL_MISSING")
    if summary is None and not ended_by_kill:
        reasons.append("SUMMARY_MISSING")
    if not ended_by_kill and (exit_code not in (0, None) or (exit_code is None and summary is None)):
        reasons.append("RUNNER_EXIT_NONZERO" if exit_code is not None else "RUNNER_EXIT_UNKNOWN")
    if exit_code == JOURNAL_FAILED_EXIT:
        reasons.append("PAPER_JOURNAL_WRITE_FAILED")
    if oom_killed:
        reasons.append("OUT_OF_MEMORY")
    if ended_by_kill and not kinds["bar"]:
        reasons.append("STOPPED_BEFORE_START")
    if failures:
        reasons.append("RUNTIME_FAILURES")
    if audited is not None and audited["passed"] is False:
        reasons.append("AUDIT_FINDINGS")
    elif audited is not None and audited["passed"] is None:
        reasons.append("AUDIT_NOT_RUN")
    reasons.extend(refused)
    if started is not None and started.get("source_sha256") != row["source_sha256"]:
        reasons.append("SOURCE_MISMATCH")
    stop_reason = KILLED if ended_by_kill else None
    if summary is not None:
        stop_reason = summary.get("stop_reason")
        if (summary.get("identity") or {}).get("source_sha256") != row["source_sha256"]:
            reasons.append("SOURCE_MISMATCH")
        if (summary.get("account") or {}).get("default_leverage") != row["config"].get("leverage"):
            reasons.append("LEVERAGE_MISMATCH")  # the runner's account is not the declared one
        if summary.get("runtime_failures"):
            reasons.append("RUNTIME_FAILURES")
        if stop_reason not in CLEAN_STOPS:
            reasons.append(f"STOPPED:{stop_reason}")
    denied = sum(1 for line in (egress or b"").decode("utf-8", "replace").splitlines() if " DENY " in line)
    if denied:
        reasons.append("EGRESS_DENIED")

    starting = _decimal(((summary or {}).get("account") or {}).get("starting_balance_usdt")) or Decimal(
        ACCOUNT_CONTRACT["starting_balance_usdt"])
    path, funding_by_ns = equity_path(read) if path_and_funding is None else path_and_funding
    funding_total = sum((flow for _, flow in funding_by_ns if flow is not None), Decimal(0))
    unknown = sum(flow is None for _, flow in funding_by_ns)
    final = None
    if summary is not None and _decimal(summary.get("balance_total")) is not None:
        balance = _decimal(summary["balance_total"])
        open_pnl = [_decimal(item.get("unrealized_pnl")) for item in summary.get("positions_at_stop") or ()]
        if balance is not None and all(value is not None for value in open_pnl):
            final = balance + sum((value for value in open_pnl if value is not None), Decimal(0)) + funding_total
    if final is None and path:
        final = path[-1][1]
    peak, drawdown = starting, Decimal(0)
    for _, equity in path + ([(0, final)] if final is not None else []):
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak - equity) / peak)
    daily: dict[str, Decimal] = {}
    for minute, equity in path:
        daily[native_reports.utc_day(minute)] = equity
    if final is not None and summary is not None and summary.get("stopped_ns"):
        daily[native_reports.utc_day(summary["stopped_ns"])] = final
    returns, previous = [], starting
    for day, equity in sorted(daily.items()):
        # An account at or below zero has no capital to return on: its later days return 0 (#4983).
        returns.append([day, float(equity / previous - 1) if previous > 0 else 0.0])
        previous = equity
    return {
        "paper_id": row["paper_id"],
        "status": verdict(reasons), "reasons": sorted(set(reasons)),
        "started_ns": (summary or {}).get("started_ns") or (first["wall_ns"] if first else None),
        "stopped_ns": (summary or {}).get("stopped_ns") or (last["wall_ns"] if last else None),
        "stop_reason": stop_reason, "runner_exit_code": exit_code,
        "starting_balance_usdt": str(starting), "final_equity_usdt": str(final) if final is not None else None,
        "total_return": float(final / starting - 1) if final is not None else None,
        "max_drawdown": float(drawdown), "funding_usdt": str(funding_total), "funding_settlements": len(funding_by_ns),
        "daily_returns": returns, "fills": orders.get("OrderFilled", 0),
        "orders_submitted": orders.get("OrderSubmitted", 0),
        "orders_rejected_or_denied": orders.get("OrderRejected", 0) + orders.get("OrderDenied", 0),
        "positions_closed": closed,
        "bars": kinds.get("bar", 0),
        "missing_bars": missing_bars(read, (summary or {}).get("stopped_ns") or (last["wall_ns"] if last else None)),
        "late_bars": read.closes.late, "protection_gaps": kinds.get("protection_gap", 0),
        "socket_events": kinds.get("socket", 0), "egress_denied": denied, "unreadable_journal_lines": unreadable,
        "audit": audited,
        "limitations": ["Sandbox settles no funding: equity adds each settlement Binance published, at its rate and "
                        "the MARK a replay settles at, for the positions the journal held then",
                        *([f"{unknown} funding settlement{'s' if unknown > 1 else ''} with a position open "
                           f"{'have' if unknown > 1 else 'has'} no published rate or MARK: "
                           f"{'their' if unknown > 1 else 'its'} funding is unknown and left out of the equity"]
                          if unknown else []),
                        *(["Killed from outside: no summary; the equity at the stop is the journal's last, and "
                           "runtime failures are those the runner wrote up to a second before the kill"]
                          if ended_by_kill else []),
                        *delistings.said(read)],
    }


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() and not path.is_symlink() else None


def _tail(data: bytes | None) -> bytes | None:
    if not data:
        return None
    return data[-LOG_TAIL_BYTES:]


def capture(row: dict, output: Path, egress_log: Path, runner_log: bytes | None, exit_code: int | None,
            start_failed: bool = False, oom_killed: bool = False, asked: dict[tuple, list] | None = None,
            ) -> dict[str, bytes]:
    """The capture bundle's files from a run's directories: the journal by UTC day (gzip without a
    timestamp, so the same journal always gives the same bytes), the order events, the logs and seal.json, whose funding
    is the settlements Binance published (published_settlements, with the answers `asked` already holds)."""
    journal = output / "events.jsonl"
    # The journal by UTC day, or whole (a recovery manifest binds an exact byte cut, including any interrupted tail:
    # keep that original instead of a second, re-encoded per-day copy), compressed as it is read in blocks, in files cut
    # between lines whose contents in path order are its bytes.
    whole = [_Gzip()] if (output / "recovery").is_dir() else None
    days: dict[str, _Gzip] = {}
    summary_bytes = _read(output / "summary.json")
    try:
        summary = json.loads(summary_bytes) if summary_bytes else None
    except ValueError:
        summary = None
    read = Reading()  # the one pass over the journal
    unreadable = 0
    files: dict[str, bytes] = {}
    for block in journal_blocks(journal):
        if whole is not None:
            if whole[-1].size >= JOURNAL_FILE_BYTES:
                files[f"events/native-{len(whole):06}.jsonl.gz"] = whole[-1].finish()
                whole.append(_Gzip())
            whole[-1].add(block)
        found, cut = journal_lines(block)
        unreadable += cut
        for line in found:
            read.see(line)
            if whole is None:
                day = native_reports.utc_day(line["wall_ns"])
                (days.get(day) or days.setdefault(day, _Gzip())).add(json.dumps(line, sort_keys=True).encode() + b"\n")
    egress = _read(egress_log)
    if whole is not None:
        files[f"events/native-{len(whole):06}.jsonl.gz"] = whole[-1].finish()
    for day, compressed in sorted(days.items()):
        files[f"events/{day}.jsonl.gz"] = compressed.finish()
    failures = _read(output / "runtime_failures.jsonl")
    if failures:
        files["runtime_failures.jsonl"] = _tail(failures)  # type: ignore[assignment]
    if egress:
        files["egress.log"] = _tail(egress)  # type: ignore[assignment]
    if runner_log:
        files["runner.log"] = _tail(runner_log)  # type: ignore[assignment]
    launches = _read(output / "launches.jsonl")
    if launches:
        files["launches.jsonl"] = launches
    # Of the native reports only the order events are read back (paper compare); the cache originals under
    # recovery/, summary.json and the csv reports serve only an unsealed run on disk (#5806).
    name = f"{native_reports.REPORTS_DIR}/{native_reports.REPORT_FILES['order_events']}"
    order_events = output / name
    if order_events.is_file() and not order_events.is_symlink() and not order_events.parent.is_symlink():
        files[name] = order_events.read_bytes()
    stopped = (summary or {}).get("stopped_ns") or (read.last["wall_ns"] if read.last else None)
    path_and_funding = equity_path(read, settlements(read, published_settlements(read, stopped, asked)))
    seal = readings(row, read, unreadable, summary, exit_code, egress, start_failed, oom_killed,
                    len((failures or b"").splitlines()), path_and_funding, audited=audit(row, output, read, summary))
    files["seal.json"] = json.dumps(seal, indent=2, sort_keys=True).encode()
    return files
