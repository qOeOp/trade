"""Paper comparison (`paper compare`): a sealed paper run against a replay of its source on the archive
(crosscheck.comparison, the tool Paper and Live share).

The replay takes everything from the run's declaration and capture (its source, image, contracts, leverage, the
contract's starting balance and the interval its runner received bars for, warmed at its start as the run was) and
only the market day from the caller; it is no trial and writes nothing to the ledger (user decision 2026-10-26). Its
reports and comparison.json stay in a new temporary directory (docs/plans/paper-trading-design.zh.md
§5, step 7).

A running run is compared the same way up to a moment `until` (`--preliminary --until`, docs/plans/paper-parity-gates-20261207.zh.md):
its journal is read from its run directory with only the lines written before `until` (Cut), and its window ends
a minute before the minute of `until`; paper.parity does this on run days 1, 2, 4, 8, … (Gate B).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from contextlib import ExitStack, suppress
import gzip
import json
import math
import os
from pathlib import Path
import sys
import time

from engine.config import ACCOUNT_CONTRACT, symbol_of, utc_text
from engine.tracks import TRACKS
from ledger import db, paper as records
from crosscheck import comparison as shared, delistings, fed, rerun, run_journal
from shared import paths
from shared.files import atomic_write
from shared.refusals import refuse
from paper.remote import Fetched


# An in-run comparison (`until`) runs beside the Paper runners on the release host: its replay stages take one CPU and
# at most in_run_stage_mib, the one limit of its first attempt and any retry (replay.entry), which paper.parity waits
# for; its catalog export reads with one worker (four took 4.7-5.3 GiB, one 1.4-1.6 GiB, #5236), its process a lower
# CPU priority.
IN_RUN_CPUS = "1"
IN_RUN_WORKERS = 1


def in_run_stage_mib(contracts: int, fills: int, periods: int) -> int:
    """The memory limit in MiB of the replay stages of an in-run comparison of a run of `contracts` contracts with
    `fills` fills on `periods` kline periods over a minute (nothing replays a stage killed at it at a higher one): a replay's of that size
    (crosscheck.rerun.stage_memory). paper.parity waits for it with the fills the run has so far, never fewer than the
    comparison counts before its cut."""
    return -(-rerun.stage_memory(contracts, fills, periods) // 2**20)


def minutely(line: str) -> Callable[[], None]:
    """What says `line` on stderr, once a minute however often it is called: progress, which paper.comparisons.watched
    waits for."""
    last = -math.inf

    def say() -> None:
        nonlocal last
        if (now := time.monotonic()) - last >= 60:
            last = now
            print(line, file=sys.stderr, flush=True)
    return say


def window(started: Mapping | None, seal: Mapping) -> tuple[int, int]:
    """[start, end) of the bars the run's runner received: from its input start (its warm-up's T) to the minute it
    stopped."""
    stopped = seal.get("stopped_ns")
    if not started or not isinstance(started.get("input_start_ns"), int) or not isinstance(stopped, int):
        raise refuse("PAPER_COMPARE_EMPTY", "the run's capture has no input start or no stop time",
                     missing=("started", "stopped_ns"))
    start, end = started["input_start_ns"], stopped - stopped % shared.MINUTE_NS
    if end <= start:
        raise refuse("PAPER_COMPARE_EMPTY", f"the run stopped at {utc_text(stopped)}, before its first bar closed",
                     missing=("bars",))
    return start, end


def _resumes(lines: Iterable[dict]) -> tuple[list[tuple[int, int, dict[str, int]]], set[str]]:
    """(pause, resume, each contract's first bar close after it) of every `resumed`, and every contract with a bar, in
    one pass. A contract's interruption runs from the pause to its first live bar after the `resumed` (none: to the
    run's end): for a held run the bars that closed in it are the hold's to miss, not a live gap. Derived, never stored.
    A pause is the first `stop_requested` since the run last started or resumed, else the last line before the
    `resumed` (a crash)."""
    found: list[tuple[int, int, dict[str, int]]] = []
    symbols: set[str] = set()
    asked: int | None = None  # the first stop_requested since the run last started or resumed
    last: int | None = None  # the last line's wall time since then
    for line in lines:
        kind = line["kind"]
        if kind == "bar":
            symbol = symbol_of(line["instrument_id"])
            symbols.add(symbol)
            for _, _, first in found:
                first.setdefault(symbol, line["ts_event"])
        if kind == "resumed" and isinstance(line.get("wall_ns"), int):
            found.append((asked if asked is not None else last if last is not None else line["wall_ns"],
                          line["wall_ns"], {}))
        if kind in ("started", "resumed"):
            asked = last = None
            continue
        if isinstance(line.get("wall_ns"), int):
            last = line["wall_ns"]
            if kind == "stop_requested" and asked is None:
                asked = line["wall_ns"]
    return found, symbols


TRAIL = ("activation_price", "trailing_offset", "trailing_offset_type")


def trails(native: bytes | None) -> dict[str, dict]:
    """By client order ID, the trailing terms (TRAIL) of each trailing stop in a sealed run's native order events
    (engine.report.write_order_events, Nautilus to_dict); Paper's journal records none (#5512)."""
    found: dict[str, dict] = {}
    for line in gzip.decompress(native).splitlines() if native else ():
        event = json.loads(line)
        if event.get("type") == "OrderInitialized" and event.get("trailing_offset") is not None:
            found[event["client_order_id"]] = {key: event.get(key) for key in TRAIL}
    return found


MARKET_SOCKET = "binance-futures-market-streams"  # Nautilus's connection that brings marks; the next ones end in -1, -2, ...


def outages(sockets: Iterable[dict]) -> list[tuple[int, int]]:
    """When the run's market connection was down, [down, up], from its journal's `socket`, `started` and `resumed` lines
    (#6605). None for a run that had several: nothing in it tells which contracts' marks each brings."""
    market = [line for line in sockets if line["kind"] != "socket" or str(line.get("endpoint")).startswith(MARKET_SOCKET)]
    if len({line["endpoint"] for line in market if line["kind"] == "socket"}) > 1:
        return []
    found: list[tuple[int, int]] = []
    up, down = False, None
    for line in market:
        if line["kind"] != "socket":
            up, down = False, None  # a new process: what it was down for is an interruption (_resumes)
        elif isinstance(line.get("ts_event"), int):
            connected = line.get("state") == "SocketState.CONNECTED"
            if connected and down is not None:
                found.append((down, line["ts_event"]))
                down = None
            elif not connected and up:
                down = line["ts_event"]
            up = connected
    return found if down is None else [*found, (down, 2**63)]


def parts(lines: Iterable[dict], read: run_journal.Reading, settled: list[dict], terms: Mapping | None = None,
          fees: Mapping | None = None, trailing: Mapping[str, Mapping] | None = None) -> dict:
    """The run's own parts of the record crosscheck.comparison.run_record reads with its journal's market rows: its
    processes' starts, the contracts Binance delisted (`ended`) and the orders that settled them (`delisted`: order ID ->
    delisting time), order events and equity path with the funding `settled` (which its account did not book), when each
    minute's snapshot was taken, when its source heard of a contract's delisting or, never told, the contract left the pool
    for it (`noticed`), the entries the run gave up (`gate`), when it was `held`, the interruptions it was held over and when it was paused
    (every pause and resume, held or not: a run receives no mark while it is down, #5886).
    `outages`: when its one market connection was down. An order's OrderInitialized takes its `trailing` terms (trails). `lines` is read twice over, never held (#4783), and
    `read` is one more pass over them."""
    starts, events, taken, held, unsent, begun = [], [], {}, read.held_since, [], set()
    # The client order IDs of the entries given up: for unread terms or a pause, for a missing longer kline, and for the contract's own state or the start's first data.
    given_up: dict[str, list[str]] = {"withdrawn": [], "missing": [], "withheld": []}
    klines = []  # the stamps of the longer klines journalled as missing
    sockets = []
    for line in lines:
        kind = line["kind"]
        if kind in ("socket", "started", "resumed"):
            sockets.append(line)
        if kind in ("started", "resumed") and isinstance(line.get("wall_ns"), int):
            starts.append(line["wall_ns"])
        elif kind == "order":
            # Only an OrderInitialized carries the terms; an event without a client order ID has none to take.
            name = line.get("client_order_id")
            known = (trailing or {}).get(name) if line.get("type") == "OrderInitialized" and isinstance(name, str) else None
            events.append({**line, **known} if known else line)
            begun.add(name)
        elif kind == "entry_not_sent" and line.get("client_order_id"):  # without a code: the run was stopping
            if line.get("code") == "PAPER_NOT_A_MEMBER":
                unsent.append((line["instrument_id"], line["ts_ns"]))
            # Written before the entry's own events (engine.paper_terms.release). An order with earlier ones was submitted
            # again: what withheld it then explains nothing of its first submission.
            if line["client_order_id"] not in begun:
                given_up[{None: "withdrawn", "PAPER_TERMS_UNREAD": "withdrawn", "PAPER_KLINE_MISSING": "missing"}.get(line.get("code"), "withheld")].append(
                    line["client_order_id"])
        elif kind == "kline_missing":
            klines.append(line["missing_ns"])
        elif kind == "snapshot" and isinstance(line.get("minute_ns"), int) and isinstance(line.get("wall_ns"), int):
            taken[line["minute_ns"]] = line["wall_ns"]
    every, symbols = _resumes(lines)
    resumes = [item for item in every if held is not None and item[1] >= held]
    return {"side_starts": starts, "events": events, "settlements": settled,
            # The Sandbox books no funding (engine.paper), so an equity-sized entry after a settlement differs (#3717).
            "unbooked": settled,
            "matched_on_arrival": True,  # the Sandbox matches a bar when the run receives it
            "ended": delistings.of(read), "gate": {"unsent": unsent, **given_up, "klines": klines},
            "noticed": {**read.scheduled, **{symbol_of(iid): at for iid, at in read.noticed.items()}},
            "delisted": {order: line["termination_ns"] for line in read.settlements.values()
                         for order in line.get("orders") or ()},
            "equity": run_journal.equity_path(read, settled)[0],
            "taken": taken, "outages": outages(sockets), "terms": dict(terms or {}), "fees": fees, "held": held,
            "interrupted": {symbol: [(pause, first.get(symbol, 2**63)) for pause, _, first in resumes]
                            for symbol in symbols} if held is not None else {},
            # The [pause, resume] of each interruption (_resumes), for the minutes it was down in.
            "paused": [(pause, resume) for pause, resume, _ in every]}


class Cut:
    """A running run's journal lines written (their writer's `wall_ns`) before the minute `until` falls in, read again
    from its file on each pass: never held whole (#4783). The comparison's window ends a minute before that minute
    (window); a cut inside it would keep fills its replay cannot have (#5514). A resume only appends lines it leaves
    out; a seal removes the file (paper.runs._collect), and a pass that ends without it is refused, never read short."""

    def __init__(self, path: Path, until: int):
        self.path, self.lines, self.until = path, run_journal.JournalFile(path), until - until % shared.MINUTE_NS

    def __iter__(self):
        for line in self.lines:
            if not (isinstance(line.get("wall_ns"), int) and line["wall_ns"] >= self.until):
                yield line
        if not self.path.is_file():
            raise refuse("USAGE_ERROR", "the run's journal is not there: the run was sealed meanwhile (compare it without "
                         "--until) or has not begun")


def _journal(conn: db.LedgerConnection, paper_id: int) -> run_journal.JournalFile:
    """The sealed run's journal, read again from its compressed files on each pass: never held whole (#4783)."""
    return run_journal.JournalFile(records.paper_files(conn, paper_id, "events/"))


def compare(profile: db.LedgerProfile, market: dict, at: str | None, paper_id: int, output: Path,
            timeout: float | None = None, preliminary: bool = False, until: int | None = None,
            remote: Fetched | None = None) -> dict:
    """paper compare: replay a sealed paper run's interval on the archive and write comparison.json. `preliminary`:
    on the market with the minutes it does not hold yet read from Binance's public REST (crosscheck.preliminary), a
    working copy that goes when the comparison ends; the result says so (`data_source` rest, `preliminary`).
    `until`: an unsealed run, compared while it runs on its journal written before `until` (Cut), preliminary only.
    `remote`: a sealed run of a remote machine read back (paper.remote.fetch), compared here as a run of `profile`
    would be; its result names the machine (`remote`)."""
    from market import files, instrument
    from paper import runs
    from paper.recovery import operation
    from replay import seams
    # One comparison of a run at a time, whichever process asks (serve, the CLI, Live): its stages have one name.
    if remote is not None and (until is not None or remote.paper_id != paper_id):
        raise refuse("USAGE_ERROR", "a remote run is compared sealed, to its stop, without --until")
    key = f"remote-{remote.key}-" if remote else ""
    with operation(profile, f"paper-compare-{key}{paper_id}"), ExitStack() as copied:
        name = f"trade-paper-compare-{key or runs.ledger_key(profile) + '-'}{paper_id}"
        for stage in ("native", "audit", "received-native", "received-audit", "late-native", "late-audit"):  # under the lock only a killed comparison of this run left them
            seams.current.stop(f"{name}-{stage}")
        if remote is None:
            with db.connect(profile, "reader") as conn:
                row = records.read_paper_run(conn, paper_id)
                sealed = records.seal_of(conn, paper_id)
                candidate = records.read_source(conn, row["source_sha256"])
                # A run sealed without its native reports (a crash, reports_failed) and a running one have none.
                native = records.paper_files(conn, paper_id, "reports/order_events.jsonl.gz") if until is None else {}
                lines = _journal(conn, paper_id) if until is None else Cut(runs.run_dir(profile, paper_id) / "out" /
                                                                            "events.jsonl", until)
        else:
            row, sealed, candidate = remote.row, remote.seal, remote.source
            native = remote.wanted("reports/order_events.jsonl.gz")
            lines = run_journal.JournalFile(remote.wanted("events/"))
        if sealed is None and (until is None or not preliminary):
            raise refuse("PAPER_RUN_ACTIVE", f"paper run {paper_id} is not sealed; a running run is compared with "
                         "--preliminary --until", missing=(str(paper_id),))
        if sealed is not None and until is not None:
            raise refuse("USAGE_ERROR", f"paper run {paper_id} is sealed: it is compared to its stop, without --until")
        if until is not None:
            if until > time.time_ns():
                raise refuse("USAGE_ERROR", f"--until {utc_text(until)} is later than now")
            # Its window ends a minute before the cut, as a sealed run's at its stop: the bar that closes at the cut
            # reaches the runner after it.
            sealed = {"stopped_ns": until - shared.MINUTE_NS}
            from market import export
            export.MOST_WORKERS = IN_RUN_WORKERS  # this process only, as the stage limits and its CPU priority
            os.nice(10)
            with suppress(OSError):  # not Linux: the kernel's first choice in the controller when it runs out (#5241)
                Path("/proc/self/oom_score_adj").write_text("1000")
        assert sealed is not None
        seal: Mapping = sealed
        read = run_journal.Reading.of(lines)
        start, end = window(read.started, seal)
        symbols = list(row["symbols"])
        if not preliminary:  # the archive's coverage first: a run it does not hold yet waits on no Binance read (#5890)
            market_day, archived = rerun.archive(market, at, symbols, start, end, delistings.of(read))
        opened = files.open_market(market, "reader")
        settled = run_journal.settlements(read, run_journal.published_settlements(read, end - shared.MILLISECOND_NS))  # before `end`, as the replay (#6945)
        run = shared.run_record(lines, **parts(
            lines, read, settled,
            # Each contract's terms at the run's market day, and the account's one rate on each.
            {symbol: instrument.terms(opened, str(row["market_day"]), symbol) for symbol in symbols},
            {symbol: row["config"]["fees"] for symbol in symbols} if row["config"].get("fees") else None,
            trails(native.get("reports/order_events.jsonl.gz"))))
        intervals = rerun.kline_intervals(candidate["source"], candidate["entry_class"], row["image_ref"]) if preliminary else ()
        if until is not None:  # the whole stage limit of this process: the first attempt's and its retry's (replay.entry)
            from runtime import container
            limit = in_run_stage_mib(len(symbols), sum(event.get("type") == "OrderFilled"
                                                       for event in run.get("events") or []),
                                     len(intervals)) * 2**20
            container.STAGE_MEMORY_BYTES, container.STAGE_MEMORY = limit, container.memory_size(limit)
            container.STAGE_CPUS = IN_RUN_CPUS
        fetched = None
        if preliminary:
            from crosscheck import preliminary as rest
            output = paths.temporary_path(output)
            output.mkdir(mode=0o700, parents=True)
            market, fetched = rest.overlay(market, symbols, rerun.history_start(start, run["warmup"]), end,
                                           [table for table in fed.VALUES if TRACKS[table].type_name.encode() in candidate["source"]],
                                           copied.enter_context(rest.working(output)), intervals)
            market_day, archived = rerun.archive(market, None, symbols, start, end, run["ended"])
        output, replayed, compared = rerun.replay_and_compare(
            run, market, market_day, archived, candidate["source"], candidate["entry_class"], row["image_ref"], symbols,
            start, end,
            row["config"]["leverage"], ACCOUNT_CONTRACT["starting_balance_usdt"],
            output, name, timeout, str(row["market_day"]), existing=preliminary, periods=len(intervals))
        result = {"format": shared.FORMAT, "kind": "paper", "paper_id": paper_id, "candidate": row["config"]["candidate"],
                  "source_sha256": row["source_sha256"], "image_ref": row["image_ref"], "market_day": market_day,
                  "window": {"start": utc_text(start), "end": utc_text(end)}, "fees": row["config"].get("fees"),
                  "data_source": "rest" if preliminary else "archive", "preliminary": fetched,
                  "until": None if until is None else utc_text(until),
                  "replay": replayed, **({"remote": remote.machine} if remote else {}), **compared}
        atomic_write(output / "comparison.json", json.dumps(result, indent=2, sort_keys=True, default=str).encode())
        return {"path": str(output / "comparison.json"), "data_source": result["data_source"], "until": result["until"],
                "summary": result["summary"], "replay": result["replay"]}


def read_result(path: Path) -> dict | None:
    """A comparison.json of this format; None for one unread, not an object, or of an older format."""
    with suppress(OSError, ValueError):
        result = json.loads(path.read_text(encoding="utf-8"))
        return result if isinstance(result, dict) and result.get("format") == shared.FORMAT else None
    return None
