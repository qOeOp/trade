"""Paper trading: run one complete strategy on live Binance public market data with Nautilus's simulated fills.

The user authorized this on 2026-10-25 for public market data only, with no credential of any kind and only
the Sandbox execution client (docs/plans/paper-trading-design.zh.md). Nothing here can reach an account:

- the node gets one data client (Binance USD-M public data, no key) and one simulated execution client;
- the runner refuses to start while any exchange credential variable is in its environment
  (PAPER_CREDENTIALS_PRESENT), and refuses the run once the account it trades is not the Sandbox's
  (PAPER_EXEC_CLIENT_NOT_SANDBOX).

The strategy is the replay's: the same source file, entry class and hash, constructed with the same inputs
(``engine.strategy`` owns the common construction and callback boundaries). The account is ``ACCOUNT_CONTRACT``'s,
in the execution environment ``paper-bars``. The live feed differs from the replay's input in ways the runner
corrects where it can:

- MARK updates arrive every second; the strategy gets the first of each minute, as the replay gives one per
  minute.
- Funding estimates arrive every second; the strategy gets one update per settlement, stamped at the
  settlement's hour (the replay's is stamped at Binance's settlement time, up to some milliseconds later). The
  settlement of a T on a settlement hour is read from Binance's funding-rate history and given after on_start when
  Binance stamped it after T, as the replay streams it (engine.history).
- An instance starts at T, the first whole minute at least half a minute after the runner starts (engine.history):
  its declared WARMUP history and the minutes that warm its aggregations are read from Binance's public klines into
  a temporary Catalog and served as a replay serves them, so its first aggregated bars are complete.
- No trades are streamed (orders match bars, so a mid-bar trade signal would see the bar's end); a strategy
  subscribing to trades stops the run with ``TRADES_NOT_SERVED``. Metrics of the run's contracts are read from
  Binance's public REST at a replay's stamps and values (engine.metrics).
- The Sandbox matches a bar before the strategy sees it, as a replay's exchange does, but its fills reach the
  cache on the live runner's execution channel, after the bar's dispatch. The strategy's data callbacks
  therefore wait, in the order they came, until the next data event is dispatched: rc7's live runner dispatches
  data only once every queued time event, execution event and execution command is processed (its biased
  select), so the fills the held data caused, and the orders and fills those caused, are then applied. A stop or
  target filled on a bar is closed when the strategy's ``on_bar`` for it runs, as in the replay. A metrics row,
  which the Feed hands over on a timer (rc7 takes time events before execution events), joins the held callbacks
  and releases none. A fill stamped before a dispatch whose callbacks already ran is journaled as ``release_late``
  (PAPER_RELEASE_LATE).

The Sandbox matches with the replay's terms: its fill model, book type and bar ordering, and the maker and
taker rates the run is given (``--maker-fee``, ``--taker-fee``: the market's assumed rates, which a replay
reads from its export receipts).

Its own record is ``<output>/events.jsonl``: the market rows Live's evidence pack holds too (engine.realtime.MarketRows:
one-minute bars, late aggregated bars, the warm-up digests, Binance's time for each closed one-minute kline and its
side connection's state, the metrics rows), data gaps, socket state, orders, positions, funding
settlements, the account totals once a minute (at the next minute's first mark, its open positions valued at the
minute's last mark, as a replay values a minute at its MARK bar's close), and protection gaps. ``<output>/state.json`` holds the latest
totals with the open positions and orders, ``<output>/runtime_failures.jsonl`` is rewritten within a second of
each runtime failure, and ``<output>/summary.json`` and ``<output>/reports/`` (the native cache's reports and order
events as a replay writes them, which the sealing step audits) are written at the end. Sandbox
settles no funding (it takes no funding or MARK data), so the journal records each settlement the stream announced,
and the sealing step settles each one Binance published, at its rate and the MARK a replay settles at, for the
positions the journal held then (ledger.run_journal.settlements).

Explicit STOP/duration cancels working orders and stops the node. For a recovery-capable source, SIGTERM/
SIGINT instead pauses without calling the source terminal stop hook and without cancelling: it waits for the orders
in flight to be answered, then publishes a checkpoint holding the working orders. Only restorable orders
(engine.paper_session.unrestorable), no timer and completed callbacks can publish a native checkpoint. A dirty or
incomplete point refuses recovery and retains its original journal; no new account is substituted. A recovery refused
before it is ready (one whose interruption may have touched a restored order, engine.paper_session.touched, or whose
back-filled aggregated bars led the source to an order the interruption may have touched,
engine.paper_session.Session.submitted) journals a ``refusal`` and stops as a pause does, leaving the restored orders
as they were; it is then sealed. A recovery that crossed a bucket boundary of a declared aggregation hands the source
the aggregated bars it missed, built by the native aggregator from Binance's minutes, after its on_start and before
any live data (engine.paper_session.Session.backfill).

A source without the protocol is held, as Live holds (docs/plans/paper-recovery-open-orders-20261117.zh.md): SIGTERM/
SIGINT while a position is open pauses it the same way and publishes a checkpoint of the native cache alone (a flat
one cancels and ends as before), and its recovery starts no source but a ``Holder`` per contract under the source's
strategy ID. The holder checks the interruption as a recovery does, withdraws the entries it inherits and leaves the
stops and targets to the Sandbox on live bars; once no position is open it cancels the rest and the run stops with
``HELD_FLAT``. STOP and the duration end a held run as any; another SIGTERM pauses it again.
"""

from __future__ import annotations

if __name__ == "__main__":  # before third-party imports: native workers inherit the mask, allocations base pages
    from engine import pages, signals
    signals.block()
    pages.base_pages_only()

import argparse
import functools
import importlib.metadata
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from decimal import Decimal
from pathlib import Path
from typing import Any
from collections.abc import Callable

from nautilus_trader.adapters.sandbox import SandboxExecutionClientConfig, SandboxExecutionClientFactory
from nautilus_trader.common import CacheConfig, Environment
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.live import LiveRiskEngineConfig
from nautilus_trader.model import AccountType, BookType, Currency, Money, OmsType, Venue

from engine import delisting, history, klines, metrics, paper_terms, strategy as strategy_runtime, warmup_read
from engine.kline_events import KlineEvents
from engine import paper_checkpoint as checkpoint
from engine.order_rules import MARKET_CAP, set_caps
from engine.fill import fill_model
from engine.paper_redis import NativeCache
from engine.paper_session import Session, declares_recovery
from engine.signals import Signals
from engine.cadence import Cadence
from engine.realtime import node_base
from engine.config import (ACCOUNT_CONTRACT, atomic, Refusal, instrument_id, leverage_of, runtime_source_metadata,
                           read_universe, utc_text)
from engine.load import LoadedStrategy, diagnostics, load_strategy, strategy_id, strategy_metadata
from engine import membership as membership_months
from engine import paper_journal
from engine.paper_journal import Journal, STOP_REASON, disk, journal, pausing, record_kline_events, request_stop
from engine.paper_source import Holder, Membership, PaperInputs, fetch_at, paper_class, release_before
from engine.paper_recorder import VENUE, Recorder, RecorderConfig, watch

EXECUTION = "paper-bars"
# The runner's exit status after its journal failed (ledger.run_journal.JOURNAL_FAILED_EXIT reads it: with a full disk the
# summary is as likely missing as the journal's last lines, and the exit status is what the seal still has).
JOURNAL_FAILED_EXIT = 3
JOURNAL_WRITE_FAILED = "PAPER_JOURNAL_WRITE_FAILED"
# Names of variables that may hold an exchange credential. Matching is on names only: values are never read.
CREDENTIAL_NAME = re.compile(
    r"^(BINANCE|BNB|OKX|OKEX|BYBIT|BITMEX|BITGET|COINBASE|KRAKEN|DERIBIT|HYPERLIQUID|DYDX|GATE|KUCOIN|MEXC|HTX|"
    r"HUOBI|POLYMARKET|LIGHTER|ARCHITECT)_|(API_KEY|API_SECRET|SECRET_KEY|PASSPHRASE|PRIVATE_KEY)", re.IGNORECASE)


def credential_names(environ) -> list[str]:
    """engine.paper.credential_names: the environment variable names that may hold an exchange credential."""
    return sorted(name for name in environ if CREDENTIAL_NAME.search(name))


# The run

def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m engine.paper", description=__doc__.split("\n")[0])
    parser.add_argument("--strategy-file", type=Path, required=True)
    parser.add_argument("--strategy-class", required=True)
    parser.add_argument("--strategy-sha256", required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--universe", type=Path, required=True, help="the membership file the replay takes")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--maker-fee", type=Decimal, required=True, help="the market's assumed maker rate")
    parser.add_argument("--taker-fee", type=Decimal, required=True, help="the market's assumed taker rate")
    parser.add_argument("--leverage", type=leverage_of, required=True, help="the account's Binance leverage")
    parser.add_argument("--terms", type=Path, required=True,
                        help="the market's terms of each symbol at the run's market day (TERMS_CHANGED)")
    parser.add_argument("--proxy-url", help="the egress proxy that admits only Binance's public hosts")
    parser.add_argument("--duration-seconds", type=int, help="stop after this long (engineering trials)")
    return parser.parse_args(argv)


def plan(symbols: list[str], membership: dict, start_ns: int, warm_at: int, months: Path | None = None, *,
         fetch: Callable, read_metrics: Callable, entry_terms: Callable) -> list:
    """The instances: each contract in the universe at the input start, with its membership from there to the end
    of that month and, month by month after it, from the host's month files in `months` (Membership), and the
    network reads of their warm-ups, metrics and entry terms."""
    planned = []
    end = membership_months.month_end_ns(start_ns)
    for symbol in symbols:
        intervals = membership_months.opening(membership[symbol], start_ns, end)
        if not any(low <= start_ns < high for low, high in intervals):
            raise Refusal("PAPER_NOT_IN_UNIVERSE", f"{symbol}: the universe does not hold it at the input start "
                                                   f"{utc_text(start_ns)}")
        planned.append(PaperInputs(instrument_id(symbol), start_ns, strategy_id(symbol),
                                   Membership(symbol, intervals, end, months), warm_at, fetch, read_metrics,
                                   entry_terms))
    return planned


def build_node(planned: list[PaperInputs], loaded: LoadedStrategy, proxy_url: str | None,
               fees: tuple[Decimal, Decimal], catalog: Path, leverage: str, terms: dict,
               session: Session) -> tuple[Any, Recorder]:
    """The node, and the recorder it holds."""
    account = ACCOUNT_CONTRACT
    usdt = Currency.from_str(account["base_currency"])
    builder = node_base("paper", account["trader_id"], Environment.SANDBOX, catalog,
                        [item.instrument_id for item in planned], proxy_url)
    balance = Money.from_decimal(Decimal(account["starting_balance_usdt"]), usdt)
    builder.with_cache_config(CacheConfig(use_instance_id=False, tick_capacity=history.TICK_CAPACITY,
                                          bar_capacity=history.bar_capacity(loaded.warmup)))
    session.expected_starts = len(planned) + 1
    builder.with_cache_database_factory(session.backend.config).with_load_state(bool(session.saved))
    # Strategy hook state belongs to the same frozen native FIFO marker as this journal cut.
    # A second, independently saved strategy state would not define the same cut.
    builder.with_save_state(False)
    accounts = session.backend.accounts()
    if session.saved:
        session.working = session.backend.open_contracts()
    if accounts:
        # A held checkpoint has the account and no source state: of a source without the protocol, or of one with
        # it whose earlier recovery fell back to held, which the Session already holds (Session.hold).
        sources = bool((session.saved or {}).get("sources"))
        if len(accounts) != 1 or sources and not session.declared or session.supported and not sources:
            raise checkpoint.fail("native accounts and checkpoint strategy state disagree")
        original = next(iter(accounts.values()))
        if "SANDBOX" not in str(original.id):
            raise checkpoint.fail("the checkpoint account is not a Sandbox account")
        balance = original.balance_total(usdt)
    elif (session.saved or {}).get("sources"):
        raise checkpoint.fail("the checkpoint strategy state has no native account")
    builder.with_reconciliation(True)
    builder.with_risk_engine_config(LiveRiskEngineConfig(max_order_submit_rate=account["max_order_submit_rate"]))
    builder.add_simulated_exec_client(VENUE, SandboxExecutionClientFactory(), SandboxExecutionClientConfig(
        venue=Venue(VENUE), starting_balances=[balance],
        base_currency=usdt, oms_type=getattr(OmsType, account["oms_type"]),
        account_type=getattr(AccountType, account["account_type"]), default_leverage=Decimal(leverage) * paper_terms.LOADER_MARGIN,
        book_type=getattr(BookType, account["book_type"]), bar_execution=account["bar_execution"],
        bar_adaptive_high_low_ordering=account["bar_adaptive_high_low_ordering"],
        reject_stop_orders=account["reject_stop_orders"], support_gtd_orders=account["support_gtd_orders"],
        support_contingent_orders=account["support_contingent_orders"],
        # The matching engine's own position IDs restart from 0 in every process and collide with the cached
        # ones after a recovery; the execution engine's (strategy-side `P-…`) are kept in the cache.
        use_position_ids=False, fill_model=fill_model(account), fee_model=MakerTakerFeeModel(*fees),
        # The contract's matching terms a replay's venue takes (engine.run.add_venue), so a change of the contract
        # reaches Paper's Sandbox too (finding 20261114-39).
        liquidity_consumption=account["liquidity_consumption"], queue_position=account["queue_position"]))
    node = builder.build()
    paper_terms.add_gate(node)
    for inputs in planned:
        node.add_strategy(Holder(inputs, proxy_url) if session.held
                          else strategy_runtime.configure_strategy(loaded, inputs, paper_class))
    node.add_actor(history.WarmupActor(history.WarmupActorConfig(live=True)))
    recorder = Recorder(RecorderConfig([item.instrument_id for item in planned], terms))
    recorder.delisting = delisting.Poll(functools.partial(klines.contracts, proxy_url))
    node.add_actor(recorder)
    if recorder.trader_id is None:  # the node registers this instance itself; one it does not would record nothing
        raise Refusal("NATIVE_EXECUTION_FAILED", "the node did not register the paper recorder")
    return node, recorder


def summary(args, loaded: LoadedStrategy, planned: list[PaperInputs], recorder: Recorder, node, started_ns: int) -> dict:
    cache = node.cache
    usdt = Currency.from_str(ACCOUNT_CONTRACT["base_currency"])
    account = cache.account_for_venue(Venue(VENUE))
    denied = any(str(order.status).endswith(("DENIED", "REJECTED")) for order in cache.orders())
    instances = {}
    for inputs in planned:
        strategy = strategy_runtime.STRATEGIES.get(inputs.instrument_id)
        if isinstance(strategy, Holder):
            strategy = None  # a held run has no source to ask
        found = None
        try:
            found = strategy.replay_integrity_findings(denied) if strategy is not None else None  # type: ignore[attr-defined]
        except Exception as exc:
            strategy_runtime.execution_failure("replay_integrity_findings", exc, strategy)
        instances[inputs.instrument_id] = {
            "strategy_id": inputs.strategy_id, "input_start_ns": inputs.input_start_ns,
            "diagnostics": diagnostics(strategy) if strategy is not None else None, "integrity_findings": found}
    positions = []
    for position in cache.positions_open():
        mark = recorder.marks.get(str(position.instrument_id))
        positions.append({"position_id": str(position.id), "signed_qty": str(position.signed_qty),
                          "avg_px_open": str(position.avg_px_open), "mark": str(mark[1]) if mark else None,
                          "unrealized_pnl": str(position.unrealized_pnl(mark[1])) if mark else None})
    return {
        "execution": EXECUTION,
        "identity": {**strategy_metadata(loaded), **runtime_source_metadata(),
                     "engine_version": importlib.metadata.version("nautilus_trader")},
        # Binance's terms: rates 1 at --leverage lock what the Sandbox's loader rates at the derived leverage do.
        "account": dict(ACCOUNT_CONTRACT, execution=EXECUTION, default_leverage=args.leverage),
        "fees": {"maker": str(args.maker_fee), "taker": str(args.taker_fee)},
        "symbols": args.symbols, "started_ns": started_ns, "stopped_ns": time.time_ns(),
        "stop_reason": STOP_REASON[0] if STOP_REASON else "node_stopped",
        "instances": instances,
        "balance_total": str(account.balance_total(usdt)) if account else None,
        "positions_at_stop": positions,
        "orders_denied_or_rejected": denied,
    }


REPORTS = "reports"


def write_native_reports(output: Path, cache) -> None:
    """``<output>/reports/``: the native cache's orders, fills, positions and account reports and its order events,
    as a replay writes them (engine.report.write_cache_reports), replaced whole: an earlier end's are
    removed first, so a failed write leaves none. A recovered run's cache holds the whole run, so the latest end's
    reports do."""
    from engine.report import write_cache_reports
    partial = output / f".{REPORTS}.partial"
    shutil.rmtree(output / REPORTS, ignore_errors=True)
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir()
    account = cache.account_for_venue(Venue(VENUE))
    write_cache_reports(partial, cache, Venue(VENUE),
                        account_states(account.events, resumed_at(output)) if account is not None else None,
                        unfilled_liquidity=False)
    os.replace(partial, output / REPORTS)


def resumed_at(output: Path) -> list[int]:
    """The wall times of the run's `resumed` lines in its journal."""
    found = []
    with (output / "events.jsonl").open("rb") as stream:
        for raw in filter(lambda raw: b'"resumed"' in raw, stream):  # read before the pause's final cut
            try:
                line = json.loads(raw)
            except ValueError:  # an interrupted line
                continue
            if line.get("kind") == "resumed" and isinstance(line.get("wall_ns"), int):
                found.append(line["wall_ns"])
    return found


def account_states(events: list, resumed: list[int]) -> list:
    """The account's states as an uninterrupted run has them, for its report. rc7 adds two kinds to a resumed run's
    account that no trading made: its Redis cache appends the account's last state on every cache update
    (crates/infrastructure/src/redis/cache.rs, update_account), so the restored account repeats states under one event
    ID, kept here once; and the Sandbox, connecting again, restates the balance it was started with (the checkpoint's
    total, build_node) with nothing locked and no margins (crates/adapters/sandbox/src/execution.rs, connect) while
    the restored positions still hold theirs. That restatement is the first state after a `resumed`; it is left out
    only when it restates the state before it so, and any other state stays."""
    seen: set[str] = set()
    states = []
    for event in events:
        if str(event.event_id) not in seen:
            seen.add(str(event.event_id))
            states.append(event)
    restated = set()
    for at in resumed:
        index = next((index for index, state in enumerate(states) if state.ts_event >= at), None)
        if index and restates(states[index - 1], states[index]):
            restated.add(index)
    return [state for index, state in enumerate(states) if index not in restated]


def restates(before, state) -> bool:
    """Whether `state` holds `before`'s totals with nothing locked and no margins."""
    return (not state.margins and all(balance.locked.as_decimal() == 0 for balance in state.balances)
            and {str(balance.currency): balance.total for balance in state.balances}
            == {str(balance.currency): balance.total for balance in before.balances})


def main(argv: list[str] | None = None) -> None:
    args = parse(argv)  # first, so --help answers in any shell; every run is still checked below
    found = credential_names(os.environ)
    if found:
        raise Refusal("PAPER_CREDENTIALS_PRESENT", "exchange credential variables are in the environment: " +
                      ", ".join(found) + "; start the runner with an allowlisted environment")
    with Signals(request_stop):
        failed = _main(args)
    if failed:
        sys.exit(JOURNAL_FAILED_EXIT)


def _main(args) -> bool:
    """Run the node to its end; whether the journal failed on the way (the runner then exits JOURNAL_FAILED_EXIT).
    A refusal is journalled, so the seal reads its code (REFUSED:<code>) and the daemon seals a run that ended on one
    before its summary (#4163). Bytes that are not the declared source are no verdict on it, and a resumed run refused
    before its journal opened keeps the journal at its checkpoint."""
    try:
        return _run(args)
    except Refusal as exc:
        if not exc.code.startswith("CONTENT_HASH_") and (paper_journal.JOURNAL is not None or
                                                          not (args.output / "events.jsonl").exists()):
            written = Journal(args.output)
            written.write("refusal", code=exc.code, reason=str(exc))
            written.close()
        raise


def _run(args) -> bool:
    strategy_runtime.begin_run(args.output, {"Metrics": {instrument_id(symbol) for symbol in args.symbols}})
    loaded = load_strategy(args.strategy_file, args.strategy_class, args.strategy_sha256)
    membership = read_universe(args.universe, list(args.symbols))
    binding = args.strategy_file.parent / "recovery.json"  # paper.recovery.bind writes it before every start
    if not binding.is_file():
        raise checkpoint.fail("the run has no native recovery binding (recovery.json beside the strategy file)")
    backend = NativeCache(args.output, json.loads(binding.read_bytes())["identity"], ACCOUNT_CONTRACT["trader_id"])
    try:
        saved = backend.state()
    except BaseException:
        backend.close()
        raise
    started_ns = saved["started_ns"] if saved else time.time_ns()
    warmup_read.preread_source(loaded, [instrument_id(symbol) for symbol in args.symbols], args.proxy_url)  # T follows it
    # T: a new run's input starts at its warm-up; a recovery warms again at its own first minute, or at the input
    # start when that is still ahead.
    warm_at = history.start_at(time.time_ns())
    start_ns = saved["input_start_ns"] if saved else warm_at
    warm_at = max(warm_at, start_ns)
    paper_journal.JOURNAL = written = Journal(args.output, on_failure=lambda: request_stop(JOURNAL_WRITE_FAILED))
    catalog = Path(tempfile.mkdtemp(prefix="paper-warmup-"))
    try:
        paper_journal.SESSION = session = Session(backend, written, loaded, saved, started_ns, start_ns, warm_at,
                                                  release=release_before)
        checkpoint.dirty(args.output)
        warm_at = session.warm_at  # a recovery that back-fills an aggregation may move it (Session.crossed)
        if saved:
            backend.retain_attempt()
            journal("resumed", execution=EXECUTION)
            if session.fallen:
                # The source's recovery is refused and the run is held (Session.hold); `paper compare` reads the
                # held start from this line following `resumed` (paper.compare.held_since).
                journal("refusal", code="PAPER_RECOVERY_UNAVAILABLE", reason=f"{session.fallen}; the run is held")
        else:
            # The runner's own protocol verdict (paper_session.declares_recovery), which the page and paper compare
            # read; not in strategy_metadata, which also feeds the replay summary.
            journal("started", symbols=args.symbols, input_start_ns=start_ns, execution=EXECUTION,
                    recovery_declared=declares_recovery(loaded.strategy_class), **strategy_metadata(loaded))
            journal("waiting", until_ns=start_ns)
        market_terms = json.loads(args.terms.read_bytes())
        set_caps({instrument_id(symbol): terms.get(MARKET_CAP) for symbol, terms in market_terms.items()})
        Cadence.published = functools.partial(warmup_read.published_settlements, proxy_url=args.proxy_url)
        planned = plan(list(args.symbols), membership, start_ns, warm_at, args.universe.parent / membership_months.MONTHS,
                       fetch=functools.partial(fetch_at, catalog=catalog, proxy_url=args.proxy_url, session=session),
                       read_metrics=functools.partial(metrics.read, proxy_url=args.proxy_url),
                       entry_terms=functools.partial(paper_terms.entries, market_terms, proxy_url=args.proxy_url))
        node, recorder = build_node(planned, loaded, args.proxy_url,
                          (args.maker_fee, args.taker_fee), catalog, args.leverage,
                          {instrument_id(symbol): market_terms[symbol] for symbol in args.symbols}, session)
        recorder.handle = node.handle()

        threading.Thread(target=watch, args=(args, started_ns), daemon=True).start()
        paper_journal.KLINES = kline_events = KlineEvents(args.symbols, args.proxy_url)
        kline_events.start()
        try:
            node.run()
        finally:
            kline_events.stop()
            record_kline_events()
            disk(lambda: checkpoint.dirty(args.output))
            result = summary(args, loaded, planned, recorder, node, started_ns)
            result["runtime_failures"] = len(strategy_runtime.FAILURES)
            if strategy_runtime.FAILURES:
                disk(strategy_runtime.write_failures)
            disk(lambda: atomic(args.output / "summary.json",
                                           json.dumps(result, default=str, indent=2, sort_keys=True).encode()))
            journal("summary_written", stop_reason=result["stop_reason"])
            try:
                write_native_reports(args.output, node.cache)
            except Exception as exc:  # the seal then audits nothing and says so
                journal("reports_failed", error=f"{type(exc).__name__}: {exc}")
            if pausing():
                session.final_cut(node.cache, signal=STOP_REASON[0] in ("SIGTERM", "SIGINT"))
            node.dispose()
    finally:
        written.close()
        backend.close()
        paper_journal.KLINES = None
        shutil.rmtree(catalog, ignore_errors=True)
    return written.failure is not None


if __name__ == "__main__":
    from engine.paper import main as paper_main
    try:
        paper_main()
    except Refusal as refusal:
        print(json.dumps({"refused": refusal.code, "message": str(refusal)}), file=sys.stderr)
        sys.exit(2)
