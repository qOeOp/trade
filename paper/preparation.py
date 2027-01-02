"""What a Paper start needs of the research ledger and the market, on the computer the user starts it from, whichever
machine runs it: the candidate's source, its contracts with their membership and terms, and the recovery check's
verdict. Nothing is written here; paper.runs declares the run and starts its containers."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import shutil
import time
import uuid

from engine.config import Refusal as RuntimeRefusal, leverage_of
from ledger import db, paper as records, strategies
from market.universe import offered, outside, selection
from paper.memory import EGRESS_MEMORY, mib
from replay import seams
from runtime import container, image
from shared.refusals import refuse

# The runner takes its input start T itself, the first whole minute at least 30 s after it boots
# (engine.warmup_venue.start_at): T falls within this long after a start's clock reading, the declaration, the egress wait
# and the runner's boot included, and up to a minute's wait for the request budget (engine.warmup_read.start), besides
# what the warm-up's history takes to read first (input_start_within).
# A start judges the universe from its reading to this bound, as the runner judges T.
INPUT_START_WITHIN_NS = 210 * 10**9
STAGE, SCRATCH = "trade-paper-recovery-check-", "paper-recovery-check-"  # a recovery check's containers and directory


def input_start_within(contracts: int, declared: Mapping[str, int]) -> int:
    """INPUT_START_WITHIN_NS and the minutes the runner's reads of `contracts` contracts' `declared` WARMUP wait for
    Binance's request budgets (engine.warmup_read.preread, engine.rest_pace) before it takes T. The funding table holds
    every contract's settlements: two pages for each 8 hours (engine.klines.all_settlements)."""
    from engine import klines, rest_pace  # loads Nautilus, as _stopped
    pages = [min(klines.LIMIT, count - at) for period, count in declared.items() if period != "FUNDING"
             for at in range(0, count, klines.LIMIT)]
    weight = contracts * sum(map(rest_pace.kline_weight, pages))
    minutes = weight // rest_pace.WEIGHT_PER_MINUTE + \
        2 * (declared.get("FUNDING", 0) + 1) // rest_pace.FUNDING_PER_5_MINUTES * 5
    return INPUT_START_WITHIN_NS + minutes * 60 * 10**9


def leverage_given(value) -> str:
    try:
        return leverage_of(value)  # as the runner checks it
    except RuntimeRefusal as exc:
        raise refuse("USAGE_ERROR", str(exc)) from exc


def scope_of(symbols: list[str] | None, pool: bool) -> str:
    """How a start chooses its contracts: as its declaration keeps it (paper_run.config `scope`)."""
    return "symbols" if symbols is not None else "pool" if pool else "last"


def reservation(given: dict) -> int:
    """What a prepared run reserves in MiB: its runner's limit, by its contracts and its source's WARMUP, and its
    egress proxy's."""
    return container.runner_mib(len(given["symbols"]), given["warmup"]) + mib(EGRESS_MEMORY)


def declared_warmup(identity: dict, source: bytes, entry_class: str) -> dict[str, int]:
    """The WARMUP `source` declares, as the image that runs it reads it (runtime.image.declared_warmup)."""
    from registration import seams
    return seams.current.declared_warmup(identity, source, entry_class)


def defaults(research: db.LedgerProfile, market: dict, candidate: str) -> dict:
    """paper defaults: the contracts of the candidate's last research replay the current month's universe holds, or
    the pool as it is now when it replayed the pool (`pool`; market.universe.offered), that Binance trades, and the rest:
    `outside` the universe, and `not_trading` with Binance's status (null: Binance did not answer); `last` None without
    a research replay."""
    with db.read_as_of(research) as conn:
        last = records.last_research_symbols(conn, strategies.read_candidate(conn, candidate)["source_sha256"])
    if last is None:
        return {"last": None}
    held, absent = offered(market, last, time.time_ns())
    stopped = _stopped(held)
    return {"last": last | {"symbols": [symbol for symbol in held if symbol not in (stopped or {})], "outside": absent,
                            "not_trading": stopped}}


def terms_of(market: dict, market_day: str, symbols: list[str]) -> dict:
    """inputs/terms.json: each contract's terms at the market day, which the runner compares with the
    loaded contract (TERMS_CHANGED). A working input, not stored: the market day and contracts give it back."""
    from market import files, instrument
    opened = files.open_market(market, "reader")
    return {symbol: instrument.terms(opened, market_day, symbol) for symbol in symbols}


def _stopped(symbols: list[str]) -> dict[str, str] | None:
    """The contracts of `symbols` that Binance says are not trading, with its status: Nautilus's loader gives the runner no
    instrument for one, which ends the run TERMS_CHANGED. None when Binance does not answer."""
    from engine import klines  # loads Nautilus, which the daemon that imports this module does not
    from engine.contract_terms import not_trading
    try:
        return not_trading(klines.contracts(None), symbols)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # the network, or an answer without its contracts
        return None


def recovery_diverges(market: dict, market_day: str, source: bytes, entry_class: str, identity: dict,
                      symbols: list[str], leverage: str, declared: Mapping[str, int]) -> None:
    """The recovery check (engine.recovery): the source replayed on its image over `symbols` from the day before
    `market_day` to its first hour, after the 1-minute bars and funding (at most 8 h apart) its WARMUP (`declared`) declares, then
    recovered as Paper recovers it at the day's close (`--recovery-check`), as no trial (replay.unrecorded.replay_unrecorded).
    PAPER_RECOVERY_UNSUPPORTED for a source no checkpoint of Paper's could ever hold; PAPER_RECOVERY_DIVERGES when the
    recovered replay's orders differ; PAPER_RECOVERY_UNCHECKED without that verdict."""
    import tempfile
    from datetime import UTC, datetime, timedelta
    from engine.config import utc_text
    from crosscheck import rerun
    from replay import entry, unrecorded
    from shared import clock
    start = clock.moment_ns(datetime.fromisoformat(market_day).replace(tzinfo=UTC) - timedelta(days=1))
    end, image_ref = start + 25 * 3600 * 10**9, identity["image_ref"]
    first = start - max(declared.get("1-MINUTE", 0) * 60, declared.get("FUNDING", 0) * 8 * 3600) * 10**9
    argv = ["--symbols", *symbols, "--start", utc_text(first), "--trade-start", utc_text(start), "--end",
            utc_text(end), "--execution", "bars", "--leverage", leverage, "--recovery-check"]
    scratch = Path(tempfile.mkdtemp(prefix=SCRATCH))

    def replayed(path: Path) -> dict:
        # Its stages limited as a comparison's are (#6271), not to the whole stage limit; no fills counted: a day's
        # are within the limit's headroom, and a stage killed at it is replayed again at the whole limit.
        return unrecorded.replay_unrecorded(unrecorded.Unrecorded(
            market=market, at=market_day, source=source, entry_class=entry_class, runtime=image_ref, argv=argv,
            name=f"{STAGE}{uuid.uuid4().hex[:8]}",
            memory=rerun.stage_memory(len(symbols), 0, rerun.kline_periods(declared))), path)
    try:
        found = replayed(scratch / "replay")
        while flag := rerun.unserved([str(item) for item in found["problems"]], argv):
            argv = [*argv, flag]
            found = replayed(scratch / flag[2:])
        problems = found["problems"]
        # The runner records the refusal as a runtime failure of its recovery_check stage (engine.run.main).
        unsupported = [str(item["message"]) for item in problems if "RECOVERY_UNSUPPORTED: " in str(item.get("message", ""))]
        if unsupported:
            raise refuse("PAPER_RECOVERY_UNSUPPORTED", unsupported[0].split("RECOVERY_UNSUPPORTED: ", 1)[1][:2000])
        diverged = [item for item in problems if "RECOVERY_DIVERGES" in str(item.get("message", ""))]
        if diverged:
            raise refuse("PAPER_RECOVERY_DIVERGES", f"a replay recovered as Paper recovers it made other decisions "
                                                    f"than the uninterrupted one: {str(diverged[0].get('message', ''))[:2000]}")
        if found["status"] != "passed":  # the stages' stderr goes with the scratch directory: its tail is said (#5400)
            raise refuse("PAPER_RECOVERY_UNCHECKED", "the recovery check's replay did not reach its verdict: "
                         + "; ".join(f"{item.get('code')}: {str(item.get('message', ''))[:300]} "
                                     f"({str(item.get('locator'))[:500]})" for item in problems[:5])
                         + "".join(f"\n\nThe {stage} stage's stderr ended:\n{text}" for stage in ("native", "audit")
                                   if found.get("path") and (text := entry.stage_stderr_tail(found["path"], stage))))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def require_recovery(candidate: str, source: bytes) -> None:
    if unnamed := strategies.unnamed_recovery(source):
        raise refuse("PAPER_RECOVERY_UNDECLARED",
                     f"{candidate} does not declare Paper recovery (its source never names "
                     f"{', '.join(unnamed)}), so a release, host restart or stall would end or hold its run",
                     missing=tuple(unnamed))


def require_members(membership: dict, symbols: list[str], now: int, within: int) -> None:
    """Every contract is in the universe from now to the run's latest input start, `within` ns later."""
    if absent := outside(membership["membership"], symbols, now, now + within):
        raise refuse("PAPER_NOT_IN_UNIVERSE",
                     f"{len(absent)} of the {len(symbols)} contracts are not in the universe from now to the run's "
                     f"input start: {', '.join(absent)}", missing=tuple(absent))


@seams.stopping()  # a SIGTERM leaves neither the recovery check's container nor its directory (#6902)
def prepare(market: dict, at: str | None, candidate: str, symbols: list[str] | None, runtime: str | None, room, *,
            research: db.LedgerProfile, research_at: str | None, leverage: str, pool: bool) -> tuple[dict, dict]:
    """What a start needs of the research ledger and the market, on this computer whichever machine runs it
    (paper.remote_start): the runtime's identity, and the candidate's source, its contracts with their membership and
    terms, and what the start declares. The contracts are `symbols`, else the pool (`pool`), else those of its last
    research replay, which are the pool as it is now when that replayed the pool; one that does not trade on Binance is refused when `symbols` names it, as Live refuses it, and
    left out of the others, as a replay gives none an instance that terminated before its window (`not_trading`, with
    Binance's status; null: Binance did not answer). Refused if a replay of the market's last two days recovered as
    Paper recovers it changes its decisions, or if `room` (paper.runs.Room, or another machine's) does not take the run."""
    with db.read_as_of(research, research_at) as source:
        runnable = strategies.read_runnable(source, candidate)
        if symbols is None and not pool:
            if (last := records.last_research_symbols(source, runnable["source_sha256"])) is None:
                raise refuse("NO_LAST_REPLAY", f"{candidate} has no research replay to take contracts from")
            chosen_from = None if last["pool"] else last["symbols"]
        else:
            chosen_from = symbols
    require_recovery(candidate, runnable["source"])
    identity = image.resolve(runtime or image.EXECUTION, execution=True)
    room.source(runnable["source_sha256"])
    now = time.time_ns()
    members = selection(market, at, chosen_from, now)[2]
    declared = declared_warmup(identity, runnable["source"], runnable["entry_class"])
    within = input_start_within(len(members), declared)
    market_day, membership, chosen = selection(market, at, chosen_from, now, now + within)  # the runner's input start is in it (#4115)
    require_members(membership, chosen, now, within)
    stopped = _stopped(chosen)
    if stopped and (symbols is not None or len(stopped) == len(chosen)):
        raise refuse("PAPER_INSTRUMENT", "not trading on Binance now: " + ", ".join(
            f"{symbol} is {status}" for symbol, status in stopped.items()), missing=tuple(stopped))
    chosen = [symbol for symbol in chosen if symbol not in (stopped or {})]
    terms = terms_of(market, market_day, chosen)
    room.memory(reservation({"symbols": chosen, "warmup": declared}))
    recovery_diverges(market, market_day, runnable["source"], runnable["entry_class"], identity, chosen, leverage,
                      declared)
    now = time.time_ns()  # the check took minutes, in which a month may have begun (#6947)
    membership = selection(market, market_day, chosen, now, now + within)[1]
    require_members(membership, chosen, now, within)
    return identity, {"warmup": declared, "candidate": candidate, "source": runnable["source"], "source_sha256": runnable["source_sha256"],
                      "entry_class": runnable["entry_class"], "symbols": chosen, "not_trading": stopped,
                      "market_day": market_day, "membership": membership, "terms": terms, "leverage": leverage,
                      "scope": scope_of(symbols, pool), "input_start_within_ns": within}
