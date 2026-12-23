"""Paper comparison (`paper compare`): a sealed paper run against a replay of its source on the archive
(crosscheck.comparison, the tool Paper and Live share).

The replay takes everything from the run's declaration and capture (its source, image, contracts, leverage, the
contract's starting balance and the interval its runner received bars for, warmed at its start as the run was) and
only the market day from the caller; it is no trial and writes nothing to the ledger (user decision 2026-10-26). Its
reports and comparison.json stay in a new temporary directory (docs/plans/paper-trading-design.zh.md
§5, step 7).

A running run is compared the same way up to a moment `until` (`--preliminary --until`, docs/plans/paper-parity-gates-20261207.zh.md):
its journal is read from its run directory with only the lines written before `until` (Cut), and its window ends
there; paper.parity does this on run days 1, 2, 4, 8, … (Gate B).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
import gzip
import json
import os
from pathlib import Path
import time

from engine.config import ACCOUNT_CONTRACT, symbol_of, utc_text
from ledger import db, paper as records
from crosscheck import run_journal
from crosscheck import comparison as shared, rerun
from shared import paths
from shared.files import atomic_write
from shared.refusals import refuse
from paper.remote import Fetched, host_key


# An in-run comparison (`until`) runs beside the Paper runners on the release host: its replay stages take one CPU and
# at most in_run_stage_mib, the one limit of its first attempt and any retry (replay.entry), which paper.parity waits
# for; its catalog export reads with one worker (four took 4.7-5.3 GiB, one 1.4-1.6 GiB, #5236), its process a lower
# CPU priority, and its REST reads half the klines budget an import may (market.sources.REST_INTERVAL), the rest left
# to the runners and seals on the same IP.
IN_RUN_CPUS = "1"
IN_RUN_WORKERS = 1


def in_run_stage_mib(contracts: int, input_start_ns: int, until: int, fills: int, metrics: bool) -> int:
    """The memory limit in MiB of the replay stages of an in-run comparison up to `until` of a run of `contracts`
    contracts from `input_start_ns` with `fills` fills, streaming metrics or not: a replay's of that size
    (crosscheck.rerun.stage_memory). paper.parity waits for it with the fills the run has so far, never fewer than the
    comparison counts before its cut."""
    return -(-rerun.stage_memory(contracts, input_start_ns, until, fills, metrics) // 2**20)


def window(lines: Iterable[dict], seal: Mapping) -> tuple[int, int]:
    """[start, end) of the bars the run's runner received: from its input start (its warm-up's T) to the minute it
    stopped."""
    started = next((line for line in lines if line["kind"] == "started"), None)
    stopped = seal.get("stopped_ns")
    if not started or not isinstance(started.get("input_start_ns"), int) or not isinstance(stopped, int):
        raise refuse("PAPER_COMPARE_EMPTY", "the run's capture has no input start or no stop time",
                     missing=("started", "stopped_ns"))
    start, end = started["input_start_ns"], stopped - stopped % shared.MINUTE_NS
    if end <= start:
        raise refuse("PAPER_COMPARE_EMPTY", f"the run stopped at {utc_text(stopped)}, before its first bar closed",
                     missing=("bars",))
    return start, end


def recovery_declared(lines: Iterable[dict]) -> bool | None:
    """Whether the run's source declares the recovery protocol, as its runner judged it and journalled it on the
    `started` line (engine.paper_session.declares_recovery); None before that line or when the line has no verdict."""
    started = next((line for line in lines if line["kind"] == "started"), None)
    found = None if started is None else started.get("recovery_declared")
    return found if isinstance(found, bool) else None


@dataclass
class Fell:
    """The wall times of the `resumed` lines the runner followed at once with a PAPER_RECOVERY_UNAVAILABLE `refusal`
    and then went on (a later `bar`): the journal read line by line, bars included (see), so a reader that keeps no
    bars (paper.journal.Journal) applies the same rule as one that reads them all."""
    held: set[int] = field(default_factory=set)
    resumed: int | None = None
    state: str = ""  # "resumed" on the line after a `resumed`, "refused" after its refusal until a bar

    def see(self, line: dict) -> None:
        kind = line["kind"]
        if kind == "resumed":
            self.resumed, self.state = line.get("wall_ns"), "resumed"
        elif self.state == "resumed":
            self.state = "refused" if kind == "refusal" and line.get("code") == "PAPER_RECOVERY_UNAVAILABLE" else ""
        elif self.state == "refused" and kind == "bar" and isinstance(self.resumed, int):
            self.held.add(self.resumed)
            self.state = ""


def fell(lines: Iterable[dict]) -> set[int]:
    found = Fell()
    for line in lines:
        found.see(line)
    return found.held


def held_since(lines: Iterable[dict], held: set[int] | None = None) -> int | None:
    """When the run was first held (engine.paper_session, held): the wall time of its first `resumed` for a source
    without the recovery protocol (the runner's verdict on the `started` line, recovery_declared), and for one with it
    the first `resumed` the runner followed at once with a PAPER_RECOVERY_UNAVAILABLE `refusal` and then went on (a
    later `bar`): a recovery that crossed a funding settlement (Session.hold). A refused recovery stops without a bar.
    Derived from the journal; a run with no verdict is not taken as held. `held` is Fell's reading of the whole
    journal, for a reader whose `lines` leave the bars out (paper.journal.Journal); default fell(lines)."""
    held = fell(lines) if held is None else held
    declared = recovery_declared(lines)
    if declared is None:
        return None
    return next((line["wall_ns"] for line in lines
                 if line["kind"] == "resumed" and (declared is False or line.get("wall_ns") in held)), None)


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


def parts(lines: Iterable[dict], settled: list[dict], terms: Mapping | None = None, fees: Mapping | None = None,
          held: int | None = None, trailing: Mapping[str, Mapping] | None = None) -> dict:
    """The run's own parts of the record crosscheck.comparison.run_record reads with its journal's market rows: its
    processes' starts, order events and equity path with the funding `settled` (which its account did not book), when
    each minute's snapshot was taken, when it was `held`, the interruptions it was held over and when it was paused
    (every pause and resume, held or not: a run receives no mark while it is down, #5886).
    An order's OrderInitialized takes its `trailing` terms (trails). `lines` is read a few times over, never held (#4783)."""
    starts, events, taken = [], [], {}
    for line in lines:
        kind = line["kind"]
        if kind in ("started", "resumed") and isinstance(line.get("wall_ns"), int):
            starts.append(line["wall_ns"])
        elif kind == "order":
            # Only an OrderInitialized carries the terms; an event without a client order ID has none to take.
            name = line.get("client_order_id")
            known = (trailing or {}).get(name) if line.get("type") == "OrderInitialized" and isinstance(name, str) else None
            events.append({**line, **known} if known else line)
        elif kind == "snapshot" and isinstance(line.get("minute_ns"), int) and isinstance(line.get("wall_ns"), int):
            taken[line["minute_ns"]] = line["wall_ns"]
    every, symbols = _resumes(lines)
    resumes = [item for item in every if held is not None and item[1] >= held]
    return {"side_starts": starts, "events": events, "settlements": settled,
            # The Sandbox books no funding (engine.paper), so an equity-sized entry after a settlement differs (#3717).
            "unbooked": settled,
            "equity": run_journal.equity_path(lines, settled)[0],
            "taken": taken, "terms": dict(terms or {}), "fees": fees, "held": held,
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
    on the market with the minutes it does not hold yet read from Binance's public REST (crosscheck.preliminary), in
    `output`/market; the result says so (`data_source` rest, `preliminary`). `until`: an unsealed run, compared while
    it runs on its journal written before `until` (Cut), preliminary only. `remote`: a sealed run of the remote
    execution host read back (paper.remote.fetch), compared here as a run of `profile` would be; its result names the
    host (`remote`)."""
    from market import files, instrument
    from paper import runs
    from paper.recovery import operation
    from replay import seams
    # One comparison of a run at a time, whichever process asks (serve, the CLI, Live): its stages have one name.
    if remote is not None and (until is not None or remote.paper_id != paper_id):
        raise refuse("USAGE_ERROR", "a remote run is compared sealed, to its stop, without --until")
    key = f"remote-{host_key(remote.host)}-" if remote else ""
    with operation(profile, f"paper-compare-{key}{paper_id}"):
        name = f"trade-paper-compare-{key or runs.ledger_key(profile) + '-'}{paper_id}"
        for stage in ("native", "audit"):  # under the lock only a killed comparison of this run left them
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
            from market import export, sources
            sources.REST_INTERVAL *= 2  # this process only, as the stage limits, its export and its CPU priority
            sources.FUNDING_INTERVAL *= 2
            export.MOST_WORKERS = IN_RUN_WORKERS
            os.nice(10)
            with suppress(OSError):  # not Linux: the kernel's first choice in the controller when it runs out (#5241)
                Path("/proc/self/oom_score_adj").write_text("1000")
        assert sealed is not None
        seal: Mapping = sealed
        start, end = window(lines, seal)
        symbols = list(row["symbols"])
        if not preliminary:  # the archive's coverage first: a run it does not hold yet waits on no Binance read (#5890)
            market_day, archived = rerun.archive(market, at, symbols, start, end)
        opened = files.open_market(market, "reader")
        read = run_journal.Reading.of(lines)  # one pass for the settlements' positions and the published ones
        settled = run_journal.settlements(read, run_journal.published_settlements(read, seal.get("stopped_ns")))
        del read
        run = shared.run_record(lines, **parts(
            lines, settled,
            # Each contract's terms at the run's market day, and the account's one rate on each.
            {symbol: instrument.terms(opened, str(row["market_day"]), symbol) for symbol in symbols},
            {symbol: row["config"]["fees"] for symbol in symbols} if row["config"].get("fees") else None,
            held_since(lines), trails(native.get("reports/order_events.jsonl.gz"))))
        if until is not None:  # the whole stage limit of this process: the first attempt's and its retry's (replay.entry)
            from runtime import container
            limit = in_run_stage_mib(len(symbols), start, until, sum(event.get("type") == "OrderFilled"
                                                                     for event in run.get("events") or []),
                                     bool(run["metrics"])) * 2**20
            container.STAGE_MEMORY_BYTES, container.STAGE_MEMORY = limit, container.memory_size(limit)
            container.STAGE_CPUS = IN_RUN_CPUS
        fetched = None
        if preliminary:
            from crosscheck import preliminary as rest
            output = paths.temporary_path(output)
            output.mkdir(mode=0o700, parents=True)
            intervals = rerun.kline_intervals(candidate["source"], candidate["entry_class"], row["image_ref"])
            market, fetched = rest.overlay(market, symbols, rerun.history_start(start, run["warmup"]), end,
                                           bool(run["metrics"]), output / "market", intervals)
            market_day, archived = rerun.archive(market, None, symbols, start, end)
        output, replayed, compared = rerun.replay_and_compare(
            run, market, market_day, archived, candidate["source"], candidate["entry_class"], row["image_ref"], symbols,
            start, end,
            row["config"]["leverage"], ACCOUNT_CONTRACT["starting_balance_usdt"],
            output, name, timeout, str(row["market_day"]), existing=preliminary)
        result = {"format": shared.FORMAT, "kind": "paper", "paper_id": paper_id, "candidate": row["config"]["candidate"],
                  "source_sha256": row["source_sha256"], "image_ref": row["image_ref"], "market_day": market_day,
                  "window": {"start": utc_text(start), "end": utc_text(end)}, "fees": row["config"].get("fees"),
                  "data_source": "rest" if preliminary else "archive", "preliminary": fetched,
                  "until": None if until is None else utc_text(until),
                  "replay": replayed, **({"remote": remote.host} if remote else {}), **compared}
        atomic_write(output / "comparison.json", json.dumps(result, indent=2, sort_keys=True, default=str).encode())
        return {"path": str(output / "comparison.json"), "data_source": result["data_source"], "until": result["until"],
                "summary": result["summary"], "replay": result["replay"]}


def read_result(path: Path) -> dict | None:
    """A comparison.json of this format; None for one unread, not an object, or of an older format."""
    with suppress(OSError, ValueError):
        result = json.loads(path.read_text(encoding="utf-8"))
        return result if isinstance(result, dict) and result.get("format") == shared.FORMAT else None
    return None
