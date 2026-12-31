"""A real Paper run's recorded market on the fake venue: its journalled one-minute klines sent again to `engine.paper` of
another version (docs/plans/recorded-paper-feed-20261230.zh.md, #6743).

    python -m tests.live_loopback.recorded take --run DIR --market PROFILE --start UTC --end UTC --to FILE   # on the host
    python -m tests.live_loopback.clock --rate 10 --start UTC --hold -- python -m tests.live_loopback.recorded feed ...  # in the execution image
    python -m tests.live_loopback.recorded judge --output DIR --market PROFILE --image REF                   # on the host

`take` reads the run (a directory with row.json, strategy.py, entry_class and its sealed `files/`) and what its journal lacks from
a market directory, and keeps which is which (`Recording.sources`): RECORDED, MADE (a longer kline from the recorded minutes)
or ARCHIVE; a minute the run missed is ARCHIVE too, taken only with `--fill`, and named a problem. `feed` runs the product's Paper runner
on it and leaves the run's own output directory; `judge` gives that to `paper compare` in a temporary ledger, then asks
what Live's start asks of it (live.reconcile.unreconciled). The recorded run is only read.

`feed` sends each kline at the time Binance stamped its event, never later than PROMPT_MS after its close: whether a bar came late is the first run's
history, and a comparison excuses a difference beside a late bar, so the judged feed has none (`--as-received`: when the
run received it). `--longer` puts every longer kline before its contract's minute or after it and the settlement: the journal does not hold when
one came, and a defect may need either order. `--watch` runs the source made to notice (tests.live_loopback.watch_source).
With the clock's `--hold` a machine that stops makes nothing late; `held.throttled` in feed.json must stay near 0, or the
container's CPU limit stopped the clock and hid a program too slow for the rate.
"""

from __future__ import annotations

import argparse
import bisect
import collections
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
import gc
import hashlib
import heapq
import itertools
import json
import os
from pathlib import Path
import pickle
import secrets
import signal
import subprocess
import sys
import tempfile
import time

from tests.live_loopback.clock import CLOCK, HELD, PRELOAD, held, limit, rate
from tests.live_loopback.venue import MINUTE_MS, UNIT_MS, Venue, now_ms
from tests.live_loopback.watch_source import source as watching

MS = 1_000_000
NO_FLOW = ("0", 1, "0", "0")  # a kline's quote volume, trades and taker buys where the archive gave none
RECORDED, MADE, ARCHIVE = "recorded", "made of recorded minutes", "archive"
PROMPT_MS = 1_500  # a bar over 2 s after its event is a late one (crosscheck.comparison.LATE_NS)
AFTER_MS = 3_000  # a longer kline "after": the minutes and the settlements of its close have come. A longer period comes later
# Binance sends a MARK a second, and Paper runs a source's callback on a bar once the contract's next market data came: these
# seconds of a minute have one, as the minute opened, and the last second one, as it closed. The first after a
# settlement's hour still names it.
MARKS_MS = (200, *range(1_200, 7_000, 1_000), MINUTE_MS - 1_000)


def ms(text: str) -> int:
    found = datetime.fromisoformat(text)
    return int((found if found.tzinfo else found.replace(tzinfo=UTC)).timestamp() * 1000)


def step_ms(interval: str) -> int:
    return int(interval[:-1]) * UNIT_MS[interval[-1]]


def longer(minutes: list[tuple]) -> tuple:
    """Binance's longer kline of its minutes' (open, high, low, close, volume) as text: it begins with its first trade, so a
    minute without one gives it no price."""
    traded = [row for row in minutes if Decimal(row[4])] or minutes
    return (traded[0][0], max((row[1] for row in traded), key=Decimal), min((row[2] for row in traded), key=Decimal),
            traded[-1][3], format(sum((Decimal(row[4]) for row in minutes), Decimal(0)), "f"))


@dataclass
class Recording:
    start: int  # epoch ms
    end: int
    terms: dict[str, dict]
    klines: dict[tuple[str, str], dict[int, tuple]] = field(default_factory=lambda: defaultdict(dict))  # (symbol, interval) -> open ms -> o h l c v
    came: dict[tuple[str, int], int] = field(default_factory=dict)  # (symbol, minute's open) -> when the run received it (ts_init), ns
    stamped: dict[tuple[str, int], int] = field(default_factory=dict)  # (symbol, minute's open) -> its event's own time, ms after its close
    flows: dict[tuple[str, str], dict[int, tuple]] = field(default_factory=lambda: defaultdict(dict))  # quote volume, trades, taker buys
    marks: dict[str, dict[int, tuple]] = field(default_factory=dict)  # symbol -> the minute's open -> (open, close)
    funding: dict[str, list[tuple]] = field(default_factory=lambda: defaultdict(list))  # (settled ms, rate)
    metrics: dict[tuple[str, int], dict] = field(default_factory=dict)  # (symbol, ts_event ms) -> the row the source was handed
    sources: Counter = field(default_factory=Counter)  # (table, RECORDED | MADE | ARCHIVE) -> rows
    problems: list[str] = field(default_factory=list)  # why no gate may take it


def journal(files: Path) -> Iterator[dict]:
    from crosscheck import run_journal
    for path in sorted((files / "events").iterdir()):
        yield from run_journal.JournalFile({"events/" + path.name: path.read_bytes()})


def take(run: Path, market: dict, start: int, end: int, symbols: list[str] | None, intervals: Iterable[str],
         fill: bool = False) -> Recording:
    """The recording of the run's `symbols` in [start, end), `end` no later than the last minute closed before its stop."""
    from engine.config import symbol_of, utc_text
    from market import coverage, files, instrument, kline_flow, read, series
    row = json.loads((run / "row.json").read_text())
    names = symbols or row["symbols"]
    opened = files.open_market(market, "reader")
    day = files.latest_market_day(opened)
    assert day is not None, "an empty market"
    found = Recording(start, end, {name: instrument.terms(opened, row["market_day"], name) for name in names})
    wanted, first, stopped = set(names), None, None
    for line in journal(run / "files"):
        if line["kind"] == "started":
            first = line["input_start_ns"] // MS
        elif line["kind"] == "stop_requested":
            stopped = line["wall_ns"] // MS
        elif line["kind"] == "kline_events":
            opens = (line["ts_event"] + MS) // MS - MINUTE_MS
            found.stamped |= {(name, opens): sent for name, sent in line["sent_ms"] if name in wanted}
        symbol = symbol_of(line.get("instrument_id") or "-")
        if symbol not in wanted:
            continue
        if line["kind"] == "bar":
            opens = (line["ts_event"] + MS) // MS - MINUTE_MS
            found.klines[symbol, "1m"][opens] = tuple(line[name] for name in ("open", "high", "low", "close", "volume"))
            found.came[symbol, opens] = line["ts_init"]
            found.sources["1m", RECORDED] += 1
        elif line["kind"] == "funding_settlement":
            found.funding[symbol].append((round(line["settlement_ns"] / MS / MINUTE_MS) * MINUTE_MS, line["stream_rate"]))
            found.sources["funding", RECORDED] += 1
        elif line["kind"] == "metrics":
            found.metrics[symbol, line["ts_event"] // MS] = line
            found.sources["metrics", RECORDED] += 1

    def text(value: int) -> str:
        return utc_text(value * MS)
    assert first is not None
    if stopped is not None and end > stopped // MINUTE_MS * MINUTE_MS:
        end = found.end = stopped // MINUTE_MS * MINUTE_MS
    for name in names:
        minutes = found.klines[name, "1m"]
        missing = [at for at in range(max(first, start), end, MINUTE_MS) if at not in minutes]
        if missing:
            found.problems.append(f"{name}: {len(missing)} minutes from {text(missing[0])} are not in the recording")
            if fill:
                archived = {item[0]: tuple(item[2:7]) for item in read.stored_bars(
                    market, day, name, "LAST", "1m", text(missing[0]), text(missing[-1] + MINUTE_MS), None, funding=False)["bars"]["rows"]}
                for at in missing:
                    minutes[at], found.came[name, at] = archived[at], (at + MINUTE_MS + 500) * MS
                    found.sources["1m", ARCHIVE] += 1
        for interval in intervals:
            step, own = step_ms(interval), found.klines[name, interval]
            low, high = start // step * step - 200 * step, end // step * step
            stored = {item[0]: tuple(item[2:7]) for item in read.stored_bars(
                market, day, name, "LAST", interval, text(low), text(high + step), None, funding=False)["bars"]["rows"]}
            for at in range(low, high, step):
                parts = [minutes.get(at + n * MINUTE_MS) for n in range(step // MINUTE_MS)]
                if None not in parts:
                    own[at] = longer(parts)  # type: ignore[arg-type]
                    found.sources[interval, MADE] += 1
                    if at in stored and list(map(Decimal, own[at][:4])) != list(map(Decimal, stored[at][:4])):
                        found.problems.append(f"{name}: the {interval} kline of {text(at)} made of the recording is not Binance's")
                elif at in stored:
                    own[at] = stored[at]
                    found.sources[interval, ARCHIVE] += 1
            table = kline_flow.stored(opened, day, name, high + step).get(interval)
            for flow in table.to_pylist() if table is not None else ():
                if low <= flow["ts_open"] < high:
                    found.flows[name, interval][flow["ts_open"]] = (
                        format(flow["quote_volume"], "f"), flow["count"],
                        format(Decimal(flow["taker_buy_volume"]).scaleb(-series.VOLUME_SCALE), "f"),
                        format(flow["taker_buy_quote_volume"], "f"))
                    found.sources["flow " + interval, ARCHIVE] += 1
        for item in read.stored_bars(market, day, name, "LAST", "1m", text(start - 200 * MINUTE_MS), text(first), None,
                                     funding=False)["bars"]["rows"] if first > start - 200 * MINUTE_MS else ():
            minutes[item[0]] = tuple(item[2:7])
            found.sources["1m", ARCHIVE] += 1
        found.marks[name] = {item[0]: (item[2], item[5]) for item in read.stored_bars(
            market, day, name, "MARK", "1m", text(start - 5 * MINUTE_MS), text(end), None, funding=False)["bars"]["rows"]}
        found.sources["mark", ARCHIVE] += len(found.marks[name])
        settled = {at for at, _ in found.funding[name]}
        for at, settled_rate in coverage.read_funding(opened, day, name, start - 70 * 86_400_000, end + 86_400_000):
            hour = round(at / MINUTE_MS) * MINUTE_MS
            if hour not in settled:
                found.funding[name].append((hour, format(settled_rate, "f")))
                found.sources["funding", ARCHIVE] += 1
        found.funding[name].sort()
        for batch in files.read_table(opened, day, "metrics", [name], start - 2 * 3_600_000, end):
            for item in batch.to_pylist():
                if (key := (name, item["create_time"])) not in found.metrics:
                    found.metrics[key] = item
                    found.sources["metrics", ARCHIVE] += 1
    return found


class Recorded(Venue):
    """The fake venue whose market is a Recording."""

    def __init__(self, recording: Recording, *, longer: str = "after", as_received: bool = False):
        self.recording, self.longer, self.as_received = recording, longer, as_received
        symbols = {name: {"price": next(iter(recording.klines[name, "1m"].values()))[3], "tick": terms["price_increment"],
                          "step": terms["size_increment"], "min_notional": terms["min_notional"]}
                   for name, terms in recording.terms.items()}
        super().__init__(api_key="-", api_secret="-", symbols=symbols)
        self.behind: list[int] = []  # how much later than planned each kline left, ns of the test's clock
        self.sent: Counter = Counter()

    def _instrument(self, symbol: str) -> dict:
        found, terms = super()._instrument(symbol), self.recording.terms[symbol]
        for item in found["filters"]:
            most = terms["max_quantity"] if item["filterType"] == "LOT_SIZE" else terms["max_market_quantity"] \
                if item["filterType"] == "MARKET_LOT_SIZE" else None
            if most:
                item["maxQty"] = most
            if item["filterType"] == "PRICE_FILTER" and terms["max_price"]:
                item["minPrice"], item["maxPrice"] = terms["min_price"] or item["minPrice"], terms["max_price"]
        return found

    # -- what is sent, in time order ------------------------------------------------------------------------------

    def _plan(self) -> Iterator[tuple[int, int, str, str, int]]:
        """(when in ns, order, symbol, interval or "mark", the kline's open or the MARK's minute), of [now, end)."""
        now, klines = time.time_ns(), []

        def due(symbol: str, opens: int) -> int:  # when a minute's kline leaves
            if self.as_received:
                return self.recording.came[symbol, opens]
            return (opens + MINUTE_MS + self._stamp(symbol, opens)) * MS
        for symbol, opens in self.recording.came:
            klines.append((due(symbol, opens), 1, symbol, "1m", opens))
        for (symbol, interval), rows in self.recording.klines.items():
            step = step_ms(interval)
            later = AFTER_MS + step // UNIT_MS["h"] * 50
            klines += [((opens + step + later) * MS if self.longer == "after" else due(symbol, last), -step, symbol, interval, opens) for opens in rows
                       if interval != "1m" and (symbol, last := opens + step - MINUTE_MS) in self.recording.came]
        yield from (item for item in heapq.merge(sorted(klines), self._marks(now)) if item[0] >= now)

    def _marks(self, now: int) -> Iterator[tuple[int, int, str, str, int]]:
        """The MARKs from the minute of `now` on, made as they are asked for: two days of a pool have seven million."""
        marks = self.recording.marks
        for minute in sorted({minute for rows in marks.values() for minute in rows if (minute + MINUTE_MS) * MS > now}):
            names = sorted(symbol for symbol, rows in marks.items() if minute in rows)
            for offset in MARKS_MS:
                for symbol in names:
                    yield (minute + offset) * MS, 1, symbol, f"mark{offset}", minute

    def _stamp(self, symbol: str, opens: int) -> int:
        """The time of a minute's kline event, ms after its close, and of the longer kline that closes with it."""
        found = self.recording.stamped.get((symbol, opens), 500)
        return found if self.as_received else min(max(found, 50), PROMPT_MS)

    def start(self) -> Recorded:
        """The plan and its first messages before the runner's warm-up needs the venue's answers in time."""
        self.plan: Iterator = self._plan()
        self.ready: collections.deque = collections.deque()
        self._prepare()
        super().start()
        return self

    def _prepare(self) -> None:
        """The messages of about the next minute, made in the quiet part of the one before: a pool's take longer than its burst may."""
        self.ready.extend((at, symbol, what, opens, self._mark_message(symbol, opens, int(what[4:])) if what.startswith("mark")
                           else self._kline_message(symbol, what, opens))
                          for at, _, symbol, what, opens in itertools.islice(self.plan, len(self.terms) * (len(MARKS_MS) + 3)))

    def _minutes(self) -> None:
        ready = self.ready
        while ready:
            if len(ready) == 1 or len(ready) < len(self.terms) * len(MARKS_MS) and ready[0][0] - time.time_ns() > 20_000 * MS:
                self._prepare()
            at, symbol, what, opens, message = ready.popleft()
            while (wait := at - time.time_ns()) > 0:
                if self.stopping.wait(wait / 1e9):
                    return
            if self.stopping.is_set():
                return
            if what.startswith("mark"):
                self._send(message, f"{symbol.lower()}@markPrice@1s", "mark")
                continue
            if what == "1m":
                self.last[symbol] = Decimal(self.recording.klines[symbol, what][opens][3])
            stream = f"{symbol.lower()}@kline_{what}"
            self._send(message, stream, what)
            combined = b'{"stream": "%s", "data": %s}' % (stream.encode(), message)
            for socket in list(self.side_sockets):
                if stream in socket.streams:
                    socket.send_raw(combined)
            self.behind.append(time.time_ns() - at)

    def _send(self, message: bytes, stream: str, what: str) -> None:
        for socket in list(self.market_sockets):
            if stream in socket.streams:
                socket.send_raw(message)
                self.sent[what] += 1

    def _seconds(self) -> None:
        """The MARKs are planned (_plan)."""

    def _flow(self, symbol: str, interval: str, opens: int) -> tuple:
        return self.recording.flows.get((symbol, interval), {}).get(opens, NO_FLOW)

    def _kline_message(self, symbol: str, interval: str, opens: int) -> bytes:
        step, (quote, trades, base, taker) = step_ms(interval), self._flow(symbol, interval, opens)
        row = self.recording.klines[symbol, interval][opens]
        return json.dumps({"e": "kline", "E": opens + step + self._stamp(symbol, opens + step - MINUTE_MS), "s": symbol, "k": {
            "t": opens, "T": opens + step - 1, "s": symbol, "i": interval, "f": 1, "L": 1, "o": row[0], "h": row[1],
            "l": row[2], "c": row[3], "v": row[4], "x": True, "q": quote, "n": trades, "V": base, "Q": taker, "B": "0"}}).encode()

    def next_settlement(self, symbol: str, at: int) -> tuple[int, str]:
        rows = self.recording.funding[symbol]
        if (after := bisect.bisect_right(rows, at, key=lambda row: row[0])) < len(rows):
            return rows[after]
        last = rows[-1][0] if rows else at
        return last + 8 * 3_600_000 * ((at - last) // (8 * 3_600_000) + 1), "0"

    def _mark_message(self, symbol: str, minute: int, offset: int) -> bytes:
        row, stamp = self.recording.marks[symbol][minute], minute + offset
        settled, rate = self.next_settlement(symbol, minute - 1 if offset == MARKS_MS[0] else stamp)
        price = row[1] if offset == MARKS_MS[-1] else row[0]
        return json.dumps({"e": "markPriceUpdate", "E": stamp, "s": symbol, "p": price, "i": price, "P": price, "r": rate, "T": settled}).encode()

    # -- REST -----------------------------------------------------------------------------------------------------

    def _klines(self, params: dict) -> tuple[int, object]:
        symbol, interval = params["symbol"], str(params["interval"])
        step, limit = step_ms(interval), min(int(params.get("limit", 500)), 1500)
        last = min(int(params.get("endTime", now_ms())), now_ms())
        opens = sorted(at for at in self.recording.klines.get((symbol, interval), {}) if at <= last)
        opens = [at for at in opens if at >= int(params["startTime"])][:limit] if "startTime" in params else opens[-limit:]
        return 200, [[at, *self.recording.klines[symbol, interval][at], at + step - 1,
                      *self._flow(symbol, interval, at), "0"] for at in opens]

    def _funding_rates(self, params: dict) -> tuple[int, object]:
        names = [params["symbol"]] if params.get("symbol") else sorted(self.terms)
        first, last = int(params.get("startTime", 0)), min(int(params.get("endTime", now_ms())), now_ms())
        limit = min(int(params.get("limit", 100)), 1000)
        rows = sorted(({"symbol": name, "fundingTime": at, "fundingRate": rate, "markPrice": ""} for name in names
                       for at, rate in self.recording.funding[name] if first <= at <= last), key=lambda row: row["fundingTime"])
        return 200, rows[:limit] if "startTime" in params else rows[-limit:]

    def answer(self, method: str, path: str, params: dict) -> tuple[int, object]:
        if path == "/fapi/v1/fundingInfo":
            return 200, [{"symbol": name, "fundingIntervalHours": self._interval(name), "adjustedFundingRateCap": "0.02",
                          "adjustedFundingRateFloor": "-0.02", "disclaimer": False} for name in self.terms]
        if path.startswith("/futures/data/"):
            return self._metrics_rows(path.rsplit("/", 1)[1], params)
        return super().answer(method, path, params)

    def _interval(self, symbol: str) -> int:
        times = [at for at, _ in self.recording.funding[symbol] if at <= now_ms()][-2:]
        return max(1, (times[-1] - times[0]) // 3_600_000) if len(times) == 2 else 8

    def _metrics_rows(self, endpoint: str, params: dict) -> tuple[int, object]:
        from engine.metrics import ENDPOINTS
        name, given = next((name, given) for name, (known, given) in ENDPOINTS.items() if known == endpoint)
        low, high = int(params["startTime"]), int(params["endTime"])
        from market.writers import shown_ratio
        def shown(value) -> str:
            value = Decimal(value) if name == "sum_open_interest" else shown_ratio(name, Decimal(value))
            return format(value.normalize(), "f")
        rows = ((at, self.recording.metrics.get((params["symbol"], at))) for at in range(-(-low // 300_000) * 300_000, high + 1, 300_000))
        return 200, [{"symbol": params["symbol"], "timestamp": at, given: shown(row[name])}
                     for at, row in rows if row is not None and at <= now_ms() and row.get(name) not in (None, "None")]


def inputs(run: Path, recording: Recording, directory: Path, watch: bool) -> tuple[list[str], dict]:
    """The runner's input files in `directory`, its arguments but --output, and the run's declaration on these contracts."""
    row = json.loads((run / "row.json").read_text())
    source, entry_class = (watching(len(recording.terms)).encode(), "Watch") if watch else ((run / "strategy.py").read_bytes(), (run / "entry_class").read_text().strip())
    names = list(recording.terms)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "strategy.py").write_bytes(source)
    (directory / "recovery.json").write_text(json.dumps({"identity": "a" * 64}))
    (directory / "universe.json").write_text(json.dumps({
        "market_day": row["market_day"], "membership": {name: [[0, 9_999_999_999_999_999_999]] for name in names}}))
    (directory / "terms.json").write_text(json.dumps(recording.terms, default=str))
    fees = row["config"]["fees"]
    return ["--strategy-file", str(directory / "strategy.py"), "--strategy-class", entry_class,
            "--strategy-sha256", hashlib.sha256(source).hexdigest(), "--symbols", *names,
            "--universe", str(directory / "universe.json"), "--maker-fee", fees["maker"], "--taker-fee", fees["taker"],
            "--leverage", row["config"]["leverage"], "--terms", str(directory / "terms.json")], {**row, "symbols": names, "entry_class": entry_class, "source_sha256": hashlib.sha256(source).hexdigest()}


def feed(recording: Recording, run: Path, output: Path, pause: int | None = None, watch: bool = False, **venue) -> dict:
    """Run engine.paper on the recording from the test's clock to the recording's end, paused once at `pause` (epoch ms) and
    resumed at once; its output is left in `output`/out. The report says what was distorted; it judges no trade."""
    out = output / "out"
    out.mkdir(parents=True)
    arguments, row = inputs(run, recording, output / "inputs", watch)
    (output / "row.json").write_text(json.dumps(row, default=str))
    exchange = Recorded(recording, **venue)
    gc.collect()
    gc.freeze()  # a collection that walks the whole recording would hold the feed for a second of this machine's
    exchange.start()
    command = [sys.executable, "-m", "tests.live_loopback.paper_runner", "--own-pace", "--http", exchange.http_origin,
               "--ws", exchange.ws_origin, "--clock", os.environ.get(CLOCK, ""), "--", *arguments, "--output", str(out)]
    clean = {key: value for key, value in os.environ.items() if key in ("PATH", "HOME", "TMPDIR", "LANG", "PYTHONPATH",
                                                                        "PYTHONSAFEPATH", "PYTHONDONTWRITEBYTECODE", CLOCK, HELD, PRELOAD)}
    exits, began = [], time.monotonic()
    with (output / "runner.log").open("wb") as log:
        def start() -> subprocess.Popen:
            return subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=clean)
        process = start()
        try:
            for until, end in ((pause, False), (recording.end + AFTER_MS, True)):
                if until is None:
                    continue
                while process.poll() is None and now_ms() < until:
                    time.sleep(1)
                if process.poll() is None:
                    (out / "STOP").touch() if end else process.send_signal(signal.SIGTERM)
                exits.append(process.wait(limit(None, 300)))
                if exits[-1] or end:
                    break
                process = start()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            exchange.close()
    late = sorted(exchange.behind) or [0]
    report = {"exits": exits, "seconds": round((time.monotonic() - began) / rate(), 1), "rate": rate(), "held": held(), "sent": dict(exchange.sent),
              "late_ms": {str(q): late[int(q * (len(late) - 1))] // MS for q in (0.5, 0.99, 1)}, "venue_errors": exchange.errors[:20],
              "sources": {f"{name}: {origin}": count for (name, origin), count in recording.sources.items()},
              "problems": recording.problems, **distortion(recording, out / "events.jsonl")}
    (output / "feed.json").write_text(json.dumps(report, indent=1))
    return report


def distortion(recording: Recording, events: Path) -> dict:
    """What the run received otherwise than the recording: minutes missing, and how long after its close each came."""
    from crosscheck import run_journal
    from engine.config import symbol_of
    got: dict = {}
    kinds: Counter = Counter()
    first = None
    for line in run_journal.JournalFile(events):
        kinds[line["kind"]] += 1
        if line["kind"] == "started":
            first = line["input_start_ns"] // MS
        if line["kind"] == "bar":
            got[symbol_of(line["instrument_id"]), (line["ts_event"] + MS) // MS - MINUTE_MS] = line["ts_init"]
    asked = {key for key in recording.came if first is not None and first <= key[1] < recording.end - 2 * MINUTE_MS}
    behind = sorted(got[key] // MS - key[1] - MINUTE_MS for key in asked & got.keys()) or [0]
    late = sum(got[key] // MS - key[1] - MINUTE_MS - min(max(recording.stamped.get(key, 500), 50), PROMPT_MS) > 2_000 for key in asked & got.keys())
    return {"minutes": len(asked), "missing": len(asked - got.keys()), "late": late, "journal": dict(kinds),
            "after_close_ms": {str(q): behind[int(q * (len(behind) - 1))] for q in (0.5, 0.99, 0.999, 1)}}


def judge(output: Path, market: dict, image_ref: str) -> dict:
    """`paper compare` of the feed's output, sealed as a run is, in a temporary ledger; `reason` is what refuses it at Live's
    start (live.reconcile.unreconciled), None when nothing does. `uneven` is the inputs that came late or not at all and the
    differences laid to them: `paper compare` excuses any difference after one, a defect's too, so a feed with any proves nothing."""
    from crosscheck import run_journal
    from ledger import control, db
    from live.reconcile import unreconciled
    from paper.compare import compare
    from paper.remote import Fetched
    out = output / "out"
    row = {**json.loads((output / "row.json").read_text()), "paper_id": 1, "image_ref": image_ref}
    files = run_journal.capture(row, out, output / "none", (output / "runner.log").read_bytes(), 0)
    source = {"source_sha256": row["source_sha256"], "source": (output / "inputs" / "strategy.py").read_bytes(), "entry_class": row["entry_class"]}
    with tempfile.TemporaryDirectory(prefix="recorded-judge-") as directory:
        made = control.temp(str(Path(directory) / "ledger"))
        profile = db.profile(made["profile"], None)
        try:
            found = compare(profile, market, None, 1, Path(directory) / "compare",
                            remote=Fetched("recorded", secrets.token_hex(4), 1, row, json.loads(files["seal.json"]), source, files))
            result = json.loads(Path(found["path"]).read_text())
        finally:
            control.stop(profile)
    (output / "comparison.json").write_text(json.dumps(result, indent=1))
    groups = result["groups"] or []
    summary = result["summary"]
    uneven = {name: count for name, count in summary.items() if name.startswith(("late_", "missing_")) and count}
    uneven |= Counter(group["cause"] for group in groups if group.get("cause") not in (None, "unexplained", "consequence"))
    return {"reason": unreconciled(result), "window": result["window"], "replay": result["replay"], "summary": summary, "uneven": uneven,
            "seal": json.loads(files["seal.json"]).get("reasons")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    actions = parser.add_subparsers(dest="action", required=True)
    taking, feeding = actions.add_parser("take"), actions.add_parser("feed")
    for action in (taking, feeding):
        action.add_argument("--run", type=Path, required=True)
        action.add_argument("--market", type=Path, required=True)
    for name in ("--start", "--end"):
        taking.add_argument(name, type=ms, required=True)
    taking.add_argument("--symbols", nargs="*")
    taking.add_argument("--intervals", nargs="*", default=[])
    taking.add_argument("--fill", action="store_true", help="the minutes the run missed from the archive: for a test, never evidence")
    taking.add_argument("--to", type=Path, required=True)
    feeding.add_argument("--output", type=Path, required=True)
    feeding.add_argument("--pause", type=ms)
    feeding.add_argument("--longer", choices=("before", "after"), default="after")
    feeding.add_argument("--as-received", action="store_true")
    feeding.add_argument("--watch", action="store_true")
    judging = actions.add_parser("judge")
    judging.add_argument("--output", type=Path, required=True)
    judging.add_argument("--market", type=Path, required=True)
    judging.add_argument("--image", required=True, help="the replay's image, of the runner's replay code")
    args = parser.parse_args()
    if args.action == "take":
        found = take(args.run, json.loads(args.market.read_text()), args.start, args.end, args.symbols, args.intervals, args.fill)
        args.to.write_bytes(pickle.dumps(found))
        print(json.dumps({"sources": {f"{name}: {origin}": count for (name, origin), count in found.sources.items()},
                          "problems": found.problems[:10], "contracts": len(found.terms)}, indent=1))
    elif args.action == "feed":
        print(json.dumps(feed(pickle.loads(args.market.read_bytes()), args.run, args.output, args.pause, args.watch,
                              longer=args.longer, as_received=args.as_received)))
    else:
        print(json.dumps(judge(args.output, json.loads(args.market.read_text()), args.image), indent=1))


if __name__ == "__main__":
    from tests.live_loopback.recorded import main as recorded_main  # one module: a Recording is pickled by this name
    recorded_main()
