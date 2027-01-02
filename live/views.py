"""Browser-safe projections of retained Live facts; no venue access or persistent state.

The host read lock does not cover the native writer. Each file is sampled again
before return; changing or incomplete sources produce unknown, never a flat claim.
"""
from __future__ import annotations

from collections import deque
import contextlib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import stat
import threading
import time

from engine.live_errors import REFUSALS, LiveRefusal
from engine.live_stop import ENDED_EVENTS, MODES, begun_stop, first_stop
from ledger import db, native_reports
from live import daily, runs, state
from live.compare import WITHDRAWING_REASONS
from engine.config import SYMBOL, symbol_of
from shared.failures import FAILURES, failure_records


MAX_BYTES = 16 * 1024 * 1024  # a JSON sample, or one journal row
MAX_ROWS = 200
MAX_MINUTES = 1442  # the equity chart's window: one day in minutes, and the minute a run stops in
HASH = re.compile(r"[0-9a-f]{64}\Z")
STATUS = re.compile(r"[A-Z_]{1,40}\Z")  # a contract's at Binance, or TERMS_CHANGED (engine.live_terms)
CHANGES = re.compile(r"[A-Za-z0-9_.:;,+ -]{1,300}\Z")  # what changed of its terms (engine.contract_terms.terms_changed)
IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
OBSERVATION = re.compile(r"(?:preflight|connected-account|entry-account|final-account)-[0-9]{1,20}\.json\Z")
ORDER_EVENTS = frozenset({"OrderInitialized", "OrderDenied", "OrderEmulated", "OrderReleased", "OrderSubmitted",
                         "OrderAccepted", "OrderRejected", "OrderCanceled", "OrderExpired", "OrderTriggered",
                         "OrderPendingUpdate", "OrderPendingCancel", "OrderModifyRejected", "OrderCancelRejected",
                         "OrderUpdated", "OrderFilled"})
POSITION_EVENTS = frozenset({"PositionOpened", "PositionChanged", "PositionClosed"})
# What ends an order or position, beside a fill that completes its order (_entity), and the facts shown of one not ended.
ENDED = frozenset({"OrderCanceled", "OrderRejected", "OrderExpired", "OrderDenied", "PositionClosed"})
SHOWN = ("instrument_id", "order_side", "order_type", "quantity", "price", "trigger_price")
OBSERVATION_PREFIXES = {"preflight": ("preflight",), "started": ("connected-account",),
                        "reconciled": ("connected-account",), "held": ("connected-account",), "entry_verified": ("entry-account",),
                        "clean_stop": ("final-account",), "reconciled_flat": ("final-account",),
                        "venue_flat": ("preflight", "final-account")}
OBSERVATION_EVENTS = frozenset(OBSERVATION_PREFIXES)
HOST_STATES = frozenset({"prepared", "running", "clean_stopped", "not_armed", "unresolved", "reconciled_flat",
                         "venue_flat", "preflight_complete", "preflight_failed", "interrupted"})
# warmup: a trading start's source warmed up (after rewarming, entries are open again: live.notify).
# held_covered, held_uncovered: what a held start's account reads show of its positions' stops (engine.live_connection).
RESTART_EVENTS = frozenset({"interrupted", "resuming", "held", "venue_flat_while_held", "held_flat", "rewarming",
                            "warmup", "held_covered", "held_uncovered"})


def _text(value, pattern=IDENTIFIER):
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def _integer(value):
    return str(value) if type(value) is int and value >= 0 else None


def _decimal(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)) or len(str(value)) > 80:
        return None
    try:
        parsed = Decimal(str(value))
        return str(value) if parsed.is_finite() and abs(parsed.adjusted()) <= 100 else None
    except InvalidOperation:
        return None


def _boolean(value):
    return value if type(value) is bool else None


def _enum(value, allowed):
    return value if isinstance(value, str) and value in allowed else None


@dataclass
class _Sample:
    path: Path
    source: str
    data: dict | list | None
    identity: tuple | None  # the file's when it was read (_identity, _at)
    status: str
    observed_ns: str | None
    read_ns: str
    lines: tuple[int, ...] = ()  # a journal's kept rows' line numbers
    standing: dict[int, str | None] = field(default_factory=dict)  # those among them that still hold (_standing)
    fills: dict | None = None  # a journal's fills per UTC day (_journal)
    halted: dict[str, str | None] = field(default_factory=dict)  # its contracts that do not trade (_closing)

    def evidence(self):
        return {"source": self.source, "observed_ns": self.observed_ns, "read_ns": self.read_ns,
                "complete": self.status == "complete", "state": self.status}


def _identity(info: os.stat_result) -> tuple:
    """What a write to a file, or another file in its place, changes. The change time also tells a rewrite of the same
    size whose modification time was put back."""
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _at(path: Path) -> tuple | None:
    """The _identity of what the path names now, a link itself; () when it names nothing, None when that cannot be seen."""
    try:
        return _identity(path.lstat())
    except FileNotFoundError:
        return ()
    except OSError:
        return None


def _sample(path: Path, source: str, *, journal=False) -> _Sample:
    """The file as read now; _recheck finds a write made since, during the read included."""
    sample = _Sample(path, source, None, _at(path), "invalid", None, str(time.time_ns()))
    try:
        # All paths are fixed below the validated root, or an exact native filename allowlist.
        if any(parent.is_symlink() for parent in (path.parent, path.parent.parent)):
            raise ValueError
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            sample.identity = _identity(info)
            if not stat.S_ISREG(info.st_mode) or (not journal and info.st_size > MAX_BYTES):
                raise ValueError
            if journal:
                kept, sample.standing, sample.fills, sample.halted = _journal(path, stream, info)
                sample.lines, data = tuple(index for index, _ in kept), [row for _, row in kept]
                latest = data[-1] if data else {}
            else:
                raw = stream.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise ValueError
                latest = data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError
        sample.data, sample.observed_ns, sample.status = data, _integer(latest.get("observed_ns")), "complete"
    except FileNotFoundError:
        sample.status = "missing"
    except Cut:
        sample.status = "cut"
    except (OSError, ValueError, UnicodeError, RecursionError):
        pass
    return sample


@dataclass
class _Read:
    """How far a journal was read: its device and inode, its size, the bytes before `size` that a later read checks are
    still there, the next line's number and the rows kept so far (_journal)."""
    identity: tuple[int, int]
    size: int
    tail: bytes
    number: int
    kept: list
    latest: dict
    entities: dict  # each order or position not ended yet: its latest row and the latest carrying each SHOWN fact,
    # and an order's quantity filled so far
    closings: tuple[dict, dict]  # why entries were closed before their latest reopening, and since it (_closing)
    fills: dict  # fills per UTC day of their ts_event, each counted once, in the whole journal
    halted: dict  # each contract entries are closed on by itself, since it does not trade: its status at Binance


_READS: dict[Path, _Read] = {}  # each journal's last complete read: a later one parses only what was appended
_READS_LOCK = threading.Lock()
_TAIL = 4096
READS_KEPT = 16  # journals whose reads are kept: a few runs' lifecycle and native journals and the custody one


def _journal(path: Path, stream, info):
    """Read a journal a row at a time, checking every row, and keep as (line, row) in journal order each run's and
    event's first row and its latest MAX_MINUTES rows (of an order or position its latest MAX_ROWS), and whatever its
    age what still holds (_standing): every projection below reads only those, so a run that never ends is read whole
    without holding its whole journal. A journal only grows: a read goes on from the last one of the same file when
    the bytes before where that one stopped are unchanged, else from the start, so a request costs what was appended
    since, not the run's length. Returns (kept, what still holds, fills per UTC day, the contracts that do not trade)."""
    with _READS_LOCK:
        last = _READS.get(path)
    read = None
    if last is not None and last.identity == (info.st_dev, info.st_ino) and info.st_size >= last.size:
        stream.seek(last.size - len(last.tail))
        if stream.read(len(last.tail)) == last.tail:
            read = _Read(last.identity, last.size, last.tail, last.number, list(last.kept),
                         {key: queue.copy() for key, queue in last.latest.items()},
                         {key: {**facts, "": dict(facts[""])} for key, facts in last.entities.items()},
                         (last.closings[0], dict(last.closings[1])), dict(last.fills), dict(last.halted))
    if read is None:
        stream.seek(0)
        read = _Read((info.st_dev, info.st_ino), 0, b"", 0, [], {}, {}, ({}, {}), {}, {})
    tail = read.tail
    for line in iter(lambda: stream.readline(MAX_BYTES + 1), b""):
        row = _row(line)
        key = (row["run_id"], row["event"])
        if row["event"] in OWNERS:
            # An order's or position's own rows, never a first row of all of them: one ended long ago would read
            # as still working once its end left the latest rows.
            _entity(read, row)
            read.latest.setdefault(key, deque(maxlen=MAX_ROWS)).append((read.number, row))
        elif key in read.latest:
            read.latest[key].append((read.number, row))
        else:
            read.latest[key] = deque(maxlen=MAX_MINUTES)
            read.kept.append((read.number, row))
        _closing(read, row)
        read.number += 1
        read.size += len(line)
        tail = (tail + line)[-_TAIL:]
    read.tail = tail
    with _READS_LOCK:
        _READS.pop(path, None)
        _READS[path] = read
        while len(_READS) > READS_KEPT:  # the least recently read journal goes first
            del _READS[next(iter(_READS))]
    rows, standing = _standing(read)
    kept = dict(read.kept + [item for queue in read.latest.values() for item in queue]) | rows
    return sorted(kept.items()), standing, dict(read.fills), dict(read.halted)


OWNERS = {"order": "client_order_id", "position": "position_id"}


def _entity(read: _Read, row: dict) -> None:
    """Keep each order or position not ended: its latest row and the latest carrying each fact it shows (OrderSubmitted
    and OrderAccepted carry no side or type), or a stop reads as none; and count fills. A fill ends an order only once
    its fills reach its quantity, or without both quantities: a limit order filled in part still works at Binance."""
    native = row.get("native")
    if not isinstance(native, dict):
        return
    if row["event"] == "order" and native.get("type") == "OrderFilled" and type(native.get("ts_event")) is int:
        day = native_reports.utc_day(native["ts_event"])
        read.fills[day] = read.fills.get(day, 0) + 1
    owner = native.get(OWNERS[row["event"]])
    if not isinstance(owner, str):
        return
    key = (row["run_id"], row["event"], owner)
    entity = read.entities.setdefault(key, {"": {}, "filled": Decimal(0)})
    for fact in ("", *SHOWN):
        if fact == "" or fact in native:
            entity[""][fact] = (read.number, row)
    ended = native.get("type") in ENDED
    if native.get("type") == "OrderFilled":
        filled = _number(native.get("last_qty"))
        entity["filled"] += filled or 0
        left = _left(entity)
        ended = filled is None or left is None or left <= 0
    if ended:
        read.entities.pop(key, None)


def _left(entity: dict) -> Decimal | None:
    """What an order's fills leave of its quantity; None when its quantity is not known."""
    quantity = _number(entity[""].get("quantity", (0, {}))[1].get("native", {}).get("quantity"))
    return None if quantity is None else quantity - entity["filled"]


# entries_checking with a contract: it trades again, and entries on it wait for the account check that follows.
CLOSINGS = frozenset({"entries_closed", "connection_lost", "entries_held", "entries_checking", "foreign_gone"})


def _closing(read: _Read, row: dict) -> None:
    """Keep why entries are closed: since they last reopened, each event's and reason's latest row. The engine names a
    reason that holds for the rest of the run once, and each reconnect after it closes and names its own. The closings
    before the latest reopening are kept with it: it is told only after one that was (live.notify._gate_messages).
    Beside them the contracts that do not trade, which no reopening of the run's opens; each process of the run reads
    and journals them anew."""
    symbol = _text(row.get("symbol"), SYMBOL)
    if row["event"] == "resuming":
        read.halted.clear()
    elif symbol and read.halted.get(symbol) == "TERMS_CHANGED":
        pass  # until the next start, whether it trades or not
    elif row["event"] == "entries_checking":
        read.halted.pop(symbol, None)
    elif row["event"] == "entries_closed" and row.get("reason") == "contract_status" and symbol:
        read.halted[symbol] = _text(row.get("status"), STATUS)
    if row["event"] == "entries_opened":
        read.closings = {**read.closings[1], "entries_opened": (read.number, row)}, {}
    elif row["event"] in CLOSINGS:
        read.closings[1][row["event"], str(row.get("reason")), symbol] = (read.number, row)


def _standing(read: _Read) -> tuple[dict[int, dict], dict[int, str | None]]:
    """The rows by line of what still holds, whatever its age: each order and position not ended (_entity) and the
    entry gate (_closing); and by the same lines the quantity left of an order filled in part."""
    rows = {number: row for closings in read.closings for number, row in closings.values()}
    standing: dict[int, str | None] = dict.fromkeys(rows)
    for entity in read.entities.values():
        left = _left(entity) if entity["filled"] else None
        rows |= dict(entity[""].values())
        standing |= dict.fromkeys(dict(entity[""].values()), None if left is None else format(left, "f"))
    return rows, standing


def _number(value) -> Decimal | None:
    parsed = _decimal(value)
    return Decimal(parsed) if parsed is not None else None


class Cut(ValueError):
    """A journal's final line cut short (live.state.journal)."""


def _row(line: bytes) -> dict:
    """One journal line: a complete JSON object with its event, run and observation time, else ValueError."""
    if len(line) > MAX_BYTES:
        raise ValueError
    if not line.endswith(b"\n"):
        raise Cut
    row = json.loads(line)
    if not (isinstance(row, dict) and isinstance(row.get("event"), str)
            and isinstance(row.get("run_id"), str) and _integer(row.get("observed_ns")) is not None):
        raise ValueError
    return row


def _stop_marker(path: Path) -> _Sample:
    """The STOP file itself is an accepted intent even if its following journal append failed."""
    identity, read_ns = _at(path), str(time.time_ns())
    if identity is None or identity and not stat.S_ISREG(identity[2]):
        return _Sample(path, "stop_intent", None, identity, "invalid", None, read_ns)
    return _Sample(path, "stop_intent", {"present": bool(identity)}, identity, "complete", None, read_ns)


def _failures(path: Path) -> list[dict] | None:
    """The strategy's runtime failure receipts, as Paper shows them (shared.failures): none before its first
    exception; unknown (None) when the file is not a regular file within MAX_BYTES. The runner replaces the
    file whole, so a read never sees half of one."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            raw = stream.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return []
    except OSError:
        return None
    return failure_records(raw) if len(raw) <= MAX_BYTES else None


def _refusal(directory: Path, container) -> str | None:
    """Why a failed account check refused, from the runner's output the control keeps once it is ended (runs._recycle,
    as `live logs` reads it): the code of its last line, which engine.live main prints, if it is a known one."""
    name, kept = _text(container), os.path.join(os.path.realpath(directory), "containers") + os.sep
    path = os.path.realpath(runs._log_file(directory, name or ""))
    if name is None or not path.startswith(kept):
        return None  # a name or a link that leads out of the kept output is never read
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 4096))
            last = stream.read().decode(errors="replace").strip().rsplit("\n", 1)[-1]
    except OSError:
        return None
    code = last.split(":", 1)[0]
    return code if code in REFUSALS else None


def _recheck(sample: _Sample) -> None:
    if _at(sample.path) != sample.identity:
        sample.status, sample.data = "changed", None


def _rows(sample: _Sample, run_id: str):
    if sample.status != "complete" or not isinstance(sample.data, list):
        return None
    if any(row.get("run_id") != run_id for row in sample.data):
        sample.status = "invalid"
        return None
    return sample.data


def _prepared(manifest):
    source, candidate, runtime, config = (manifest.get(key) for key in ("source", "candidate", "runtime", "config"))
    source, candidate, runtime, config = (item if isinstance(item, dict) else {} for item in
                                         (source, candidate, runtime, config))
    symbols = manifest.get("symbols")
    return {
        "source": {"source_sha256": _text(source.get("source_sha256"), HASH),
                   "entry_class": _text(source.get("entry_class"), re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z"))},
        "candidate": {"strategy_id": _text(candidate.get("strategy_id")),
                      "revision": _integer(candidate.get("revision"))},
        "runtime": {"digest": _image(runtime)["digest"]},
        "symbols": [value for value in symbols if _text(value, SYMBOL)]
                   if isinstance(symbols, list) else None,
        "config": {"environment": _enum(config.get("environment"), {"live", "demo"}),
                   "drawdown_brake": _decimal(config.get("drawdown_brake")),
                   "duration_seconds": _integer(config.get("duration_seconds")),
                   "leverage": _decimal(config.get("leverage"))},
    }


def _native_rows(rows, sample: _Sample, kind: str):
    if rows is None:
        return None
    allowed = ORDER_EVENTS if kind == "order" else POSITION_EVENTS
    owner = "client_order_id" if kind == "order" else "position_id"
    working = {row["native"][owner]: sample.standing[line] for line, row in zip(sample.lines, rows, strict=True)
               if line in sample.standing and row["event"] == kind}
    result = []
    for index, row in enumerate(rows):
        native = row.get("native")
        if row.get("event") != kind or not isinstance(native, dict) or not isinstance(native.get("type"), str) \
                or native["type"] not in allowed:
            continue
        item = {"event_type": native["type"], "observed_ns": _integer(row.get("observed_ns")),
                # its line in the journal, unique among the run's rows (the page's row key)
                "event_ref": {"source": sample.source, "cursor": str(sample.lines[index])}}
        for key in ("client_order_id", "position_id", "instrument_id", "trade_id"):
            if key in native:
                item[key] = _text(native[key])
        for key in ("quantity", "last_qty", "last_px", "price", "trigger_price", "avg_px_open", "signed_qty"):
            if key in native:
                item[key] = _decimal(native[key])
        if "ts_event" in native:
            item["ts_event"] = _integer(native["ts_event"])
        for key, choices in (("order_side", {"BUY", "SELL"}), ("side", {"LONG", "SHORT", "FLAT"}),
                             ("order_type", {"MARKET", "LIMIT", "STOP_MARKET", "STOP_LIMIT",
                                             "MARKET_IF_TOUCHED", "LIMIT_IF_TOUCHED", "TRAILING_STOP_MARKET",
                                             "TRAILING_STOP_LIMIT"})):
            if key in native:
                item[key] = _enum(native[key], choices)
        # A fill event is a fill, not proof that the entire order is FILLED. These
        # are event rows; never sum fills or synthesize current order/position state.
        if kind == "order":  # whether the order has not ended now, over the whole journal (_entity)
            item["open"] = item.get(owner) in working
            if working.get(item.get(owner)) is not None:
                item["left"] = working[item[owner]]
        result.append(item)
    return result


def _minute_results(rows):
    """The run's result at the end of each minute (at the next one's first mark) and when it stopped
    (engine.live_lifecycle, record_minute), as
    [minute_ns, result] in journal order; a damaged row is left out, an unknown result stays unknown."""
    if rows is None:
        return None
    return [[minute, _decimal(row.get("result"))] for row in rows
            if row.get("event") == "minute_result" and (minute := _integer(row.get("minute_ns"))) is not None][-MAX_MINUTES:]


# What the page and the notices read of the gate: when entries closed, why, and when they reopened. What it did to each
# entry (entry_held and the like) is live.compare's, but for an entry denied alone for one of these: the user is told (#6816, #6845, #6873, #6933).
TOLD_DENIALS = frozenset({"entry_account_incomplete", "entry_position_smaller", "entry_equity_fell",
                          "entry_margin_insufficient", "entry_trigger_passed", "entry_would_trade", "entry_price_outside_band",
                          "entry_counterparty_outside_band", "entry_over_position_limit", "entry_under_minimum", "entry_wallet_low",
                          "entry_minimum_too_large", "entry_never_arrived", "entry_over_with_lost"})
GATE_EVENTS = CLOSINGS | {"entries_opened", "account_unread", "account_read", "orphan_orders", "stops_exceed_position", "contract_settled",
                           "stop_denied"}
# Every reason a gate event names: the withdrawing ones, and a contract not TRADING (its staged entries are denied,
# none withdrawn).
GATE_REASONS = WITHDRAWING_REASONS | {"contract_status"}


def _gate(rows, sample: _Sample):
    """The entry gate's events (engine.live_connection): the latest, and those that still say why entries are closed."""
    if rows is None:
        return None
    result = []
    held: bool | None = False  # whether the start holds; None: it finishes a begun stop
    for index, (line, row) in enumerate(zip(sample.lines, rows, strict=True)):
        if row.get("event") == "resuming":
            held = row.get("held") is True if begun_stop(rows[:index]) is None else None
        told = row.get("event") == "entry_denied" and row.get("detail") in TOLD_DENIALS
        if row.get("event") not in GATE_EVENTS and not told or type(row.get("observed_ns")) is not int \
                or row["event"] == "entries_checking" and not row.get("symbol"):
            continue
        reasons = row.get("reasons") if isinstance(row.get("reasons"), list) else [row.get("reason")]
        detail = row["detail"] if told else _text(row.get("detail"), CHANGES) if row.get("status") == "TERMS_CHANGED" else None
        result.append((line, {"event": row["event"], "observed_ns": str(row["observed_ns"]),
                              "reasons": [reason for reason in reasons if reason in GATE_REASONS] if reasons else [],
                              "symbol": _text(symbol_of(row["bar_type"]) if isinstance(row.get("bar_type"), str) else row.get("symbol"), SYMBOL),
                              "held": held,
                              "status": _text(row.get("status"), STATUS)} | ({"detail": detail} if detail else {})))
    return [item for i, (line, item) in enumerate(result) if i >= len(result) - MAX_ROWS or line in sample.standing]


# What a start that holds around what it inherited (engine.live held) tells the user, after the run's name, on the Live
# page and in Telegram alike. The user's decision of 2026-11-13 (docs/plans/live-continuous-step4-resume-20261113.zh.md):
# say at once that the strategy no longer manages the inherited position, so it can be closed by hand.
TRADES_AGAIN = "The run trades again by itself once the account is flat"
HELD_END = f" {TRADES_AGAIN}; close the position at Binance if you want to end it sooner."
# Instead, beside a settlement the run could not book (engine.live_settlement).
ENDS_FLAT = "Once the account is flat the run ends, since it cannot book Binance's settlement of a delisted contract"
UNCONNECTED_TEXT = ("ended before it had connected to Binance and read the account: it sent no order, closed no position and cancelled no stop. Unless it was "
                    "stopped from outside, the connection failed or Binance did not let it read the account: check both. The control starts "
                    "it again, at most 3 times an hour.")
HELD_TEXT = ("started again and found a position, open orders or an order of unknown outcome it inherited. The strategy no longer manages its exits "
             "and opens nothing, and the run cancels entry orders it inherited. Whether each position has its stop at "
             "Binance is being checked, now and every 30 seconds, and what the check finds is said here next." + HELD_END)
HELD_COVERED = ("holds only positions that have their stop at Binance (stops of at least each position's size, read "
                "every 30 seconds), and no entry order is working. Nothing else protects them: the strategy does not "
                "manage their exits." + HELD_END)
HELD_ORDERS = ("holds no position, but orders are still open at Binance, or what became of one is not known yet. "
               f"{TRADES_AGAIN}; cancel open ones at Binance if nothing needs them.")
HELD_UNREADABLE = ("cannot verify that its positions have stops: Binance does not answer, or its answer could not be read. The run only "
                   "observes while it holds: check the position and its stop at Binance now.")


def held_text(row: dict) -> str:
    """What a held start's check of the stops at Binance found (_held_verdict), in those words."""
    if row["event"] == "held_covered":
        return HELD_ORDERS if row["holding"] == 0 else HELD_COVERED
    parts = []
    if row["uncovered"]:
        parts.append("has a position with NO STOP at Binance: " + "; ".join(
            f"{item['symbol'] or '?'} {item['side'] or '?'} {item['position'] or '?'} (stops {item['stops'] or '?'})"
            for item in row["uncovered"]) + ". Nothing will close it: the run only observes while it holds. Close it "
            "or place a stop at Binance now.")
    if row["entries"]:
        parts.append(f"could NOT cancel {row['entries']} inherited entry order(s): they are still working at Binance. "
                     "A fill has no stop: cancel them at Binance now." if row["entries_kept"] else
                     f"has {row['entries']} inherited entry order(s) working at Binance and is cancelling them. A fill "
                     "before they are gone has no stop.")
    return " It also ".join(parts) or HELD_UNREADABLE  # `unreadable`, or a row that names nothing: no stop is shown


def _held_verdict(row) -> dict:
    """A held start's verdict (engine.live_held.held_verdict): the positions short of stops at Binance, how many
    entry orders still work there and whether their cancel failed; a held_covered row only says how many it holds."""
    def rows(name):
        return row.get(name) if isinstance(row.get(name), list) else []
    found = {"event": row["event"], "holding": row.get("holding") if type(row.get("holding")) is int else None,
            "uncovered": [{"symbol": _text(item.get("symbol"), SYMBOL),
                           "side": _enum(item.get("side"), {"LONG", "SHORT"}),
                           "position": _decimal(item.get("position")), "stops": _decimal(item.get("stops"))}
                          for item in rows("positions")[:MAX_ROWS] if isinstance(item, dict)],
            "entries": len(rows("entries")), "entries_kept": row.get("entries_kept") is True,
            "unreadable": row.get("unreadable") is True}
    return {**found, "text": held_text(found)}


def _unbooked(native) -> int | None:
    """When the start began that proved a settlement the run has not booked (engine.live_settlement): from then on the
    run ends once the account is flat. Not booked while the native position is open: its rows are kept whatever their
    age (_standing), and the contract takes no other."""
    began = 0  # when the latest start did
    proven: dict[str | None, int] = {}  # contract -> when the start that proved its settlement began
    held: dict[str, str | None] = {}  # position -> its contract, None once closed
    for row in native:
        event = row.get("event")
        if event == "resuming" and type(row.get("observed_ns")) is int:
            began = row["observed_ns"]
        elif event == "contract_settled":
            proven.setdefault(_text(row.get("symbol"), SYMBOL), began)
        elif event == "position" and isinstance(row.get("native"), dict):
            held[str(row["native"].get("position_id"))] = None if row["native"].get("type") == "PositionClosed" else \
                str(row["native"].get("instrument_id")).removesuffix("-PERP.BINANCE")
    return min((start for symbol, start in proven.items() if symbol and symbol in held.values()), default=None)


def _count(row, name) -> int:
    return row[name] if type(row.get(name)) is int else 0


def _restarts(native, lifecycle):
    """Interruptions and starts again of the same run (engine.live), and the control's restart_limited. A start
    again after a terminal stop was begun (engine.live_stop) only finishes it: its `resuming` reads `finishing`."""
    if native is None or lifecycle is None:
        return None
    finishing = {index for index, row in enumerate(native) if row.get("event") == "resuming" and begun_stop(native[:index]) is not None}
    # The row that tells of a start whose source reported a finding of its own (engine.live_lifecycle): its end, or the next start when killed before it.
    found, reported = False, set()
    for index, row in enumerate(native):
        if row.get("event") == "source_findings":
            found = _count(row, "finding_count") > _count(row, "entry_gate_findings")
        elif found and row.get("event") in ("interrupted", "rewarming", "resuming") and index not in finishing:
            reported.add(index)
            found = False
    ended = _unbooked(native)
    rows = [{"event": "finishing" if index in finishing else row["event"], "observed_ns": str(row["observed_ns"]),
             "held": row.get("held") if isinstance(row.get("held"), bool) else None, "retry": row.get("retry") is True,
             **({"finding": True} if index in reported else {}),
             **(_held_verdict(row) if row["event"] in ("held_covered", "held_uncovered") else
                {"text": UNCONNECTED_TEXT} if row["event"] == "interrupted" and next(
                    ((earlier["event"], earlier.get("mode")) for earlier in reversed(native[:index]) if earlier.get("event") in ("connecting", "started", "held")),
                    None) == ("connecting", "run") else
                {"text": HELD_TEXT} if row["event"] == "resuming" and row.get("held") is True and index not in finishing else {})}
            for index, row in enumerate(native) if row.get("event") in RESTART_EVENTS and type(row.get("observed_ns")) is int]
    rows += [{"event": "restart_limited", "observed_ns": str(row["observed_ns"]), "held": None, "retry": False}
             for row in lifecycle if row.get("event") == "restart_limited" and type(row.get("observed_ns")) is int]
    for row in rows:
        row["settled"] = ended is not None and int(row["observed_ns"]) >= ended
        if row["settled"] and "text" in row:
            row["text"] = row["text"].replace(TRADES_AGAIN, ENDS_FLAT)
    return sorted(rows, key=lambda row: int(row["observed_ns"]))[-MAX_ROWS:]


def _image(runtime) -> dict:
    runtime = runtime if isinstance(runtime, dict) else {}
    image = runtime.get("image_ref")
    digest = db.image_digest(image) if isinstance(image, str) else ""
    return {"digest": digest if re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else None,
            "build_revision": _text(runtime.get("build_revision"), re.compile(r"[0-9a-f]{40}\Z"))}


def _brake(native):
    """The run's equity at its first arming (its first `equity_peak`), its highest equity and, once it fired, the
    drawdown brake (engine.live_brake)."""
    if native is None:
        return None
    start = next((row for row in native if row.get("event") == "equity_peak"), None)
    peak = next((row for row in reversed(native) if row.get("event") == "equity_peak"), None)
    fired = next((row for row in native if row.get("event") == "drawdown_brake"), None)
    return {"start": _decimal(start.get("equity")) if start else None,
            "peak": _decimal(peak.get("equity")) if peak else None,
            "fired": {name: _decimal(fired.get(name)) for name in ("equity", "peak", "drawdown")} | {
                "observed_ns": str(fired["observed_ns"]) if type(fired.get("observed_ns")) is int else None}
            if fired else None}


def _key_checks(lifecycle):
    """The control's periodic checks of the run's key that failed, and a pass after one (live.control)."""
    if lifecycle is None:
        return None
    return [{"event": row["event"], "code": row.get("code") if row.get("code") in REFUSALS else None,
             "observed_ns": str(row["observed_ns"])}
            for row in lifecycle if row.get("event") in runs.KEY_EVENTS
            and type(row.get("observed_ns")) is int][-MAX_ROWS:]


def _account(sample: _Sample | None, reference, native_rows, latest_launch_ns):
    if sample is None or sample.status != "complete" or not isinstance(sample.data, dict):
        return None
    data = sample.data
    config, account = data.get("config"), data.get("account")
    config = config if isinstance(config, dict) else {}
    assets = account.get("assets", []) if isinstance(account, dict) else []
    usdt = [row for row in assets if isinstance(row, dict) and row.get("asset") == "USDT"] if isinstance(assets, list) else []
    wallet = usdt[0] if len(usdt) == 1 else {}
    # Only the product's successful terminal event asserts require_flat passed;
    # an arbitrary saved preflight snapshot is not a newly computed admission.
    row = native_rows[reference]
    flat = True if (row["event"] in runs.FLAT
                    and type(row.get("observed_ns")) is int
                    and latest_launch_ns is not None and row["observed_ns"] >= latest_launch_ns) else None
    return {"observed_ns": _integer(data.get("observed_ns")),
            "can_trade": _boolean(config.get("canTrade")), "hedge_mode": _boolean(config.get("dualSidePosition")),
            "multi_assets": _boolean(config.get("multiAssetsMargin")),
            "usdt_wallet": _decimal(wallet.get("walletBalance")),
            "usdt_available": _decimal(wallet.get("availableBalance")), "venue_flat": flat}


def run_view(root: Path, run_id: str) -> dict:
    return observed(root, run_id)[0]


def observed(root: Path, run_id: str) -> tuple[dict, str | None]:
    """Read one run, and its own stop reason (engine.live_stop.first_stop, over the journal rows this read kept) for the
    notifier only: never in the browser-safe view. Invalid root/run-id uses existing Live refusals; damaged facts
    become unknown.

    No lifecycle command, credential reader, or account client is invoked. Docker
    inspection is delegated to the existing read-only host observation.
    """
    with state.existing(root) as root:
        directory = state.directory(root, run_id)
        if any(path.is_symlink() for path in (root / "runs", directory, directory / "inputs", directory / "out")):
            raise state.fail("LIVE_RECORD_UNAVAILABLE", "the private Live record is not available for observation")
        samples = {name: _sample(path, name, journal=journal) for name, path, journal in (
            ("inputs", directory / "inputs" / "manifest.json", False),
            ("lifecycle", directory / "lifecycle.jsonl", True),
            ("custody", root / "account.jsonl", True),
            ("native", directory / "out" / "events.jsonl", True))}
        stop = _stop_marker(directory / "out" / "STOP")
        host_read = str(time.time_ns())
        host = None
        # A native journal cut short leaves the host's own facts whole: they say the run is unresolved (#5455).
        if all(sample.status not in {"invalid", "changed", *(() if name == "native" else ("cut",))}
               for name, sample in samples.items()):
            with contextlib.suppress(LiveRefusal, OSError, ValueError, KeyError, TypeError):
                host = runs.observe(root, run_id)
        native = _rows(samples["native"], run_id)
        reference, observation = None, None
        if native is not None:
            for index, row in enumerate(native):
                if row.get("event") in OBSERVATION_EVENTS and _text(row.get("observation"), OBSERVATION):
                    reference = index
            if reference is not None:
                observation = _sample(directory / "out" / native[reference]["observation"], "account_observation")
        for sample in (*samples.values(), stop, *([] if observation is None else [observation])):
            _recheck(sample)
        native = _rows(samples["native"], run_id)
        lifecycle = _rows(samples["lifecycle"], run_id)
        inputs = samples["inputs"]
        manifest = inputs.data if inputs.status == "complete" and isinstance(inputs.data, dict) else {}
        if manifest.get("run_id") != run_id:
            manifest = {}
            inputs.status = "invalid"
        elif host is None:  # the host's view may be missing for want of what the manifest lacks (#6234)
            try:
                state.declared(manifest, *runs.RUNTIME, *runs.SHOWN)
            except LiveRefusal:
                inputs.status = "invalid"  # what it does say is still shown, as unverified
        if observation is not None and observation.status == "complete":
            data = observation.data
            expected = ({f"{prefix}-{data.get('observed_ns')}.json"
                         for prefix in OBSERVATION_PREFIXES[native[reference]["event"]]}
                        if isinstance(data, dict) and native is not None and reference is not None else set())
            if (not isinstance(data, dict) or _integer(data.get("observed_ns")) is None
                    or data.get("credential_binding") != manifest.get("credential_binding")
                    or _text(manifest.get("credential_binding"), HASH) is None
                    or observation.path.name not in expected):
                observation.status, observation.data = "invalid", None
        custody = samples["custody"].data if samples["custody"].status == "complete" else None
        if custody is not None and any(not state.RUN_ID.fullmatch(str(row.get("run_id", ""))) for row in custody):
            custody = None
            samples["custody"].status = "invalid"
        host_stable = (host is not None
                       and all(samples[name].status == "complete" for name in ("inputs", "lifecycle"))
                       and samples["custody"].status in {"complete", "missing"}
                       and samples["native"].status in {"complete", "missing", "cut"})
        host_view = {"state": _enum(host.get("state"), HOST_STATES) if host_stable and host is not None else None,
                     "mode": _enum(host.get("mode"), MODES) if host else None,
                     "account_owned": None, "exit_code": host.get("exit_code") if host and
                     type(host.get("exit_code")) is int else None,
                     **({"memory_killed": True} if host and host.get("memory_killed") else {}),
                     # a remote start's IDE reads it (ide/research_graph/exec_remote.py)
                     "started": runs.started(directory) if host else None}
        released, reason = None, None
        if custody is not None:
            host_view["account_owned"] = runs.holder(custody) == run_id  # known whatever the host says (#6176)
            last = next((row for row in reversed(custody) if row.get("run_id") == run_id
                         and row.get("event") in {"reserved", "released"}), None)
            released = last["event"] == "released" if last else False
            reason = _enum(last.get("reason"), {"never_armed", "native_and_venue_flat", "venue_flat"}) if released and last is not None else None
        ran = runs.launches(lifecycle or [])
        latest_launch = ran[-1] if ran else None
        latest_launch_ns = (latest_launch.get("observed_ns") if latest_launch else 0) if lifecycle is not None else None
        if type(latest_launch_ns) is not int:
            latest_launch_ns = None
        host_view["refusal"] = _refusal(directory, latest_launch.get("container")) \
            if latest_launch and host_view["state"] == "preflight_failed" else None
        archived = None
        if lifecycle is not None:
            last_resource = next((row["event"] for row in reversed(lifecycle)
                                  if row.get("event") == "recycled" or row in ran), None)
            archived = last_resource == "recycled"
        terminal = None
        if native is not None and latest_launch_ns is not None:
            terminal = next(({"event": row["event"], "observed_ns": _integer(row.get("observed_ns")),
                              "source_failed": _boolean(row.get("source_failed"))}
                             for row in reversed(native) if row.get("event") in ENDED_EVENTS
                             and type(row.get("observed_ns")) is int
                             and row["observed_ns"] >= latest_launch_ns), None)
        stop_requested = None
        if stop.status == "complete" and isinstance(stop.data, dict):
            if stop.data["present"] or any(row.get("event") == "stop_requested" for row in lifecycle or []):
                stop_requested = True
            elif lifecycle is not None:
                stop_requested = False
        result = {"run_id": run_id, **_prepared(manifest), "host": host_view,
                  "stop_requested": stop_requested,
                  "terminal": terminal,
                  "custody": {"released": released, "release_reason": reason,
                              "archived": archived},
                  "account": _account(observation, reference, native, latest_launch_ns)
                  if native is not None and reference is not None else None,
                  "orders": _native_rows(native, samples["native"], "order"),
                  # every fill of the run per UTC day, where the orders shown are only the latest rows
                  "daily_fills": samples["native"].fills if native is not None else None,
                  "positions": _native_rows(native, samples["native"], "position"),
                  "minute_results": _minute_results(native),
                  "gate": _gate(native, samples["native"]),
                  "halted": [{"symbol": symbol, "status": status} for symbol, status in
                             sorted(samples["native"].halted.items())] if native is not None else None,
                  "restarts": _restarts(native, lifecycle),
                  "brake": _brake(native),
                  "key_checks": _key_checks(lifecycle),
                  # The control's daily comparison with a replay (live.daily); never read through a link.
                  "compare": daily.read_record(directory),
                  "failures": _failures(directory / "out" / FAILURES)}
        evidence = [sample.evidence() for sample in (*samples.values(), stop)]
        if observation is not None:
            evidence.append(observation.evidence())
        else:
            evidence.append({"source": "account_observation", "observed_ns": None,
                             "read_ns": str(time.time_ns()), "complete": False, "state": "missing"})
        evidence.append({"source": "host", "observed_ns": None, "read_ns": host_read,
                         "complete": host_stable, "state": "complete" if host_stable else "unknown"})
        result["evidence"] = evidence
        result["complete"] = all(row["complete"] for row in evidence)
        # A journal cut short keeps no rows here, and its whole lines still say why.
        return result, runs.stop_reason(directory) if samples["native"].status == "cut" else first_stop(native or [])
