"""paper: paper runs on live public market data with simulated fills."""

from __future__ import annotations

import json
from pathlib import Path

from cli.common import (CANDIDATE, EXECUTION_DEFAULT_HELP, MARKET, MARKET_DAY, OUTPUT, PAPER, _utc_time,
                        command, one_of, option)
from engine.config import ACCOUNT_CONTRACT
from ledger import db
from shared import clock, profiles
from shared.refusals import refuse


NOUNS = {"paper": "paper runs on live public market data with simulated fills"}
PAPER_ID = option("--paper-id", required=True, type=int, help="paper run ID")


def _paper(args) -> db.LedgerProfile:
    return db.profile(args.ledger, holds="paper")


def _machine(directory: str):
    """Requests to the remote machine registered in `directory` (paper.machines), and its name."""
    from paper import remote_start
    from shared import exec_ssh
    try:
        machine = exec_ssh.Remote.at(Path(directory))
    except exec_ssh.RemoteRefusal as exc:
        raise remote_start.relayed(exc.code, exc.message) from None
    return lambda method, path, body: exec_ssh.send(machine, method, path, body), machine.name


def _given(path: str):
    """What another computer sent, which paper serve writes for its child."""
    try:
        return json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        raise refuse("USAGE_ERROR", "--prepared is a readable JSON file") from None


def paper_start(args):
    from paper import remote_start, runs
    if args.prepared is not None:
        if args.remote is not None or args.op_id is None or args.symbols or args.universe or args.duration_seconds is not None:
            raise refuse("USAGE_ERROR", "a prepared start takes --op-id and --runtime alone: the rest is prepared")
        return remote_start.receive(_paper(args), _given(args.prepared), args.runtime, args.op_id)
    if args.candidate is None:
        raise refuse("USAGE_ERROR", "a start names its --candidate")
    if args.research_at and not db.COMMIT_HASH.fullmatch(args.research_at):
        raise refuse("USAGE_ERROR", "--research-at is a full commit hash")
    if args.remote is not None:
        if args.runtime is not None or args.duration_seconds is not None:
            raise refuse("USAGE_ERROR", "a remote start runs on the machine's own runtime, until it is stopped")
        send, name = _machine(args.remote)
        return remote_start.start(send, name, profiles.market(args.market), args.market_day, args.candidate, args.symbols,
                                  args.op_id, research=db.profile(args.research_ledger), research_at=args.research_at,
                                  leverage=args.leverage, pool=bool(args.universe))
    return runs.start(_paper(args), profiles.market(args.market), args.market_day, args.candidate,
                      args.symbols, args.runtime, args.duration_seconds, args.op_id,
                      research=db.profile(args.research_ledger), research_at=args.research_at, leverage=args.leverage,
                      pool=bool(args.universe))


def paper_resume(args):
    from paper import runs
    return runs.resume(_paper(args), profiles.market(args.market), args.paper_id)


def paper_stop(args):
    from paper import runs
    return (runs.request_stop if args.request_only else runs.stop)(_paper(args), args.paper_id)


def paper_seal(args):
    from paper import runs
    return runs.seal(_paper(args), args.paper_id)


def paper_delete(args):
    from paper import runs
    return runs.delete(_paper(args), args.paper_id)


def paper_list(args):
    from paper import parity, runs
    profile = _paper(args)
    found = runs.listing(profile)
    kept = parity.root(runs.ledger_key(profile))
    for run in found["runs"]:  # its latest in-run comparison with its replay (Gate B), while unsealed
        run["parity"] = None if run["seal"] else parity.shown(parity.latest(kept, run["paper_id"]))
    return found


def paper_months(args):
    from paper import remote_start, runs
    if args.remote is not None:
        send, name = _machine(args.remote)
        return remote_start.months(send, name, profiles.market(args.market))
    if args.paper_id is None:
        raise refuse("USAGE_ERROR", "paper months names a run, or with --remote a machine")
    if args.prepared is not None:
        return remote_start.take_months(_paper(args), args.paper_id, _given(args.prepared))
    return runs.months(_paper(args), profiles.market(args.market), args.paper_id)


def paper_defaults(args):
    from paper import preparation
    return preparation.defaults(db.profile(args.research_ledger), profiles.market(args.market), args.candidate)


def paper_compare(args):
    from market import sources
    from paper import compare
    sources.answered = compare.minutely("paper compare: reads Binance's public REST")
    fetched = None
    if args.remote is not None:
        if args.until is not None or args.preliminary:
            raise refuse("USAGE_ERROR", "a remote run is compared sealed, on the archive: no --until or --preliminary")
        from paper import remote
        from shared import exec_ssh
        try:
            machine = exec_ssh.Remote.at(Path(args.remote))
            fetched = remote.fetch(lambda method, path, body: exec_ssh.send(machine, method, path, body),
                                   machine.name, machine.fingerprint, args.paper_id)
        except exec_ssh.RemoteRefusal as exc:
            raise refuse("PAPER_REMOTE_UNREAD", f"{exc.code}: {exc.message}") from None
    return compare.compare(_paper(args), profiles.market(args.market), args.market_day, args.paper_id,
                           Path(args.output), args.timeout_seconds, args.preliminary,
                           None if args.until is None else clock.moment_ns(_utc_time(args.until)), fetched)


def paper_serve(args):
    from paper import serve
    _paper(args)
    serve.serve(args.ledger, args.market, args.host, args.port, args.hosts, Path(__file__).resolve().parents[1],
                args.runtime, args.research_ledger, args.release_route, args.release_name,
                Path(args.remote) if args.remote else None)
    return {}


COMMANDS = [
    command(paper_start, "paper", "start", "declare a paper run of a candidate and start its containers", (
        "the candidate's source copied into the Paper database (once per source) and one paper_run row; the run "
        "directory <service>/paper/<database>/<paper_id> (source, membership); an internal Docker network with "
        "the runner and the egress proxy, left running (the command returns at once); a runtime tag is pulled; the "
        "same --op-id again is a replay; when the containers do not start, the run stays declared (PAPER_START_FAILED, "
        "write_status written) and is sealed START_FAILED, unless sealing failed too, which the message names: then "
        "`paper seal` it once Docker answers",
        "paper_id, candidate, source_sha256, image_ref, symbols, market_day, directory, containers, "
        "ledger_commit, write_status (a replay gives paper_id, write_status, directory)"),
         PAPER, MARKET, MARKET_DAY,
         option("--candidate", help="published candidate, STRATEGY_ID@REVISION (required but with --prepared)"),
         option("--remote", help="start it on the remote machine registered in this directory (paper.machines): prepared "
                                 "here on that machine's runtime image, then sent once (paper.remote_start)"),
         option("--prepared", help="on a machine: start what another computer prepared, a JSON file (paper serve)"),
         one_of(option("--symbols", nargs="+", help="Binance symbols such as BTCUSDT, each in the universe from now "
                                                    "to the run's input start (default: the contracts of the "
                                                    "candidate's last research replay, which must exist)"),
                option("--universe", choices=("pool",), help="every member of the current month among the contracts this deployment's market holds (at least one)")),
         option("--runtime", help=EXECUTION_DEFAULT_HELP),
         option("--research-ledger", help="the research ledger the candidate is read from (default: the "
                                          "active one)"),
         option("--research-at", help="read the candidate at this exact research commit"),
         option("--leverage", default=ACCOUNT_CONTRACT["default_leverage"],
                help="the account's Binance leverage, an integer from 1 to 125 (default %(default)s)"),
         option("--duration-seconds", type=int, help="stop after this long (engineering trials)"),
         option("--op-id", help="operation ID of this start; the same ID and start again is a replay (default: a new one)"),
         epilog="Binance public market data and Nautilus Sandbox fills only, no credential (engine.paper); the runner "
                "reaches the network only through an egress proxy that admits Binance's public USD-M hosts. Membership "
                "is the current month's at the market day. Paper runs add no trial count and no exposure. One run per "
                "source at a time, and its memory reservation must fit the free paper memory (paper list). The source "
                "names PAPER_RECOVERY, on_save or on_load, and is checked first: replayed over the market's last day, "
                "recovering as Paper recovers it must order as it does uninterrupted (engine.recovery), with a "
                "verdict."),
    command(paper_resume, "paper", "resume", "continue one unsealed run from its consistent native checkpoint", (
        "records a recovery attempt, then starts the same runner and account; no new run or ledger row; "
        "all lifecycle commands share a database advisory lock",
        "paper_id, write_status (written or replayed), state (resuming or running)"),
         PAPER, MARKET, PAPER_ID,
         epilog="Needs an unsealed run the user did not stop, with a clean native checkpoint and journal cut, its "
                "identity unchanged, terms still those of its market day (--market), its container present, no other "
                "running run of the source and fewer than three recovery attempts in the hour; its reservation must "
                "fit the free paper memory. A lifecycle operation (start, stop, seal, delete) waits at most 120 s for "
                "the lock."),
    command(paper_stop, "paper", "stop", "stop a running paper run and seal it", (
        "a STOP file for the runner (it cancels its orders and writes its summary), then SIGTERM after "
        "60 s and SIGKILL 30 s later; then seals as paper seal. --request-only durably writes "
        "the final STOP request and returns without waiting; paper serve completes cancellation and sealing",
        "as paper seal; --request-only returns paper_id, state, write_status"),
         PAPER, PAPER_ID,
         option("--request-only", action="store_true", help="persist the final STOP request and return; "
                "the daemon completes cancellation and sealing")),
    command(paper_seal, "paper", "seal", "seal an ended paper run into the Paper database", (
        "the run's seal and its files (the journal by UTC day, summary, logs, seal.json) in one commit, then "
        "removes the containers and network; an existing seal stands and is returned (write_status replayed)",
        "paper_id, files {path: sha256}, seal (status complete or invalid, reasons, returns, drawdown, "
        "funding, fills, orders, gaps, limitations), ledger_commit, write_status"), PAPER, PAPER_ID,
         epilog="Seals an ended run; a running one is stopped first (paper stop)."),
    command(paper_delete, "paper", "delete", "delete a sealed paper run from the Paper database (the user's own action)",
         (
        "removes the sealed run's paper_run row, its seal and files in one commit paper_delete:<id>, then its run "
        "directory; Dolt history and the backup keep them; the user's own action (an Agent asks first)",
        "paper_id, files_deleted, ledger_commit, write_status"), PAPER, PAPER_ID,
         epilog="Deleting a run is the user's decision, never an Agent's own (AGENTS.md). The run leaves the Paper "
                "database in one commit; Dolt history and the backup keep it."),
    command(paper_list, "paper", "list", "every paper run with its state and seal readings", (
        "nothing",
        "runs [{paper_id, op_id, candidate, source_sha256, symbols, state (running, ended, unsealed or sealed), "
        "containers, created_at, image_ref, market_day, config, status, reasons, total_return, max_drawdown, seal}], "
        "running, memory {budget, reserved, host_available, headroom, free, smallest, full (why not even the smallest run fits, or null)}"), PAPER),
    command(paper_months, "paper", "months", "give a running paper run the month files the market now holds", (
        "inputs/membership/<YYYY-MM>.json in the run directory for each month after the run's start month that the "
        "market day holds and the directory lacks (a written file is never rewritten); the runner reads a month's "
        "file once the month has begun. paper serve runs it once the market has a month the run lacks",
        "paper_id, written (the months written); with --remote machine, written by run"),
         PAPER, MARKET, option("--paper-id", type=int, help="paper run ID"),
         option("--remote", help="give each running run this computer prepared on the machine registered in this "
                                 "directory the months it lacks"),
         option("--prepared", help="on a machine: the month files another computer sent, a JSON file (paper serve)")),
    command(paper_defaults, "paper", "defaults", "the contracts a page's start of a candidate defaults to", (
        "nothing",
        "last: {trial_id, symbols (those the current month's universe holds and Binance trades), outside "
        "(the universe), not_trading (with Binance's status; null: it did not answer)}, or null without a research replay"),
         MARKET, CANDIDATE,
         option("--research-ledger", help="the research ledger the candidate is read from (default: the active one)")),
    command(paper_compare, "paper", "compare", "replay a sealed paper run on the archive, or a running one up to --until "
                                               "on REST, and compare it group by group",
         (
        "nothing in any database (no trial, no exposure) and nothing in the market directory; the new --output "
        "directory (replay/ with the native reports and audit, comparison.json; with --preliminary, market/: the "
        "market's files linked and the months REST extends rewritten); the market export, into a reused cache "
        "under the temporary directory",
        "path, data_source (archive, or rest: preliminary), until (null, or the moment a running run was cut at), summary {run_orders, run_fills, replay_orders, replay_fills, groups, same, differs, run_only, "
        "replay_only, consequences, look_ahead_suspects, trail_unknown, missing_bars, late_bars, unknown_bars, side_down_bars, published_late_bars, early_bars, differing_bars, "
        "warmup_differs, terms_differ, equity_max_difference, equity_unexplained_minutes}, replay {status, problems, path}"), PAPER, MARKET, MARKET_DAY, PAPER_ID,
         OUTPUT,
         option("--timeout-seconds", type=float, help="stop the replay after this long"),
         option("--preliminary", action="store_true",
                help="read the minutes, funding and metrics the market does not hold yet from Binance's public "
                     "REST (klines, markPriceKlines, fundingRate and, for a source that read them, futures/data, premiumIndexKlines and indexPriceKlines) "
                     "into a working copy under --output, paced, stopping at the first rate limit (refused): a "
                     "preliminary result (data_source rest) before the day's archive; the comparison on the archive "
                     "is the one that counts"),
         option("--until", help="compare a running run (with --preliminary) on its journal written before this UTC "
                                "moment, YYYY-MM-DDTHH:MM:SSZ, not later than now; its window ends there (paper serve "
                                "does this after each UTC day boundary); never for a sealed run"),
         option("--remote", help="a remote machine's registration directory (<root>/<name>, paper.machines): "
                                 "--paper-id is a sealed run there, its records read back over SSH and compared "
                                 "here (paper.remote); nothing of it is kept"),
         epilog="The replay takes the run's source, runtime image, contracts, leverage and the interval its runner "
                "received bars for, warmed at the same start; only the market day is chosen here. It is no trial and "
                "adds no exposure; nothing reaches the ledger (paper.compare, crosscheck.comparison). The run is sealed, or "
                "running with --preliminary --until; one comparison of a run at a time; the market (or REST) must "
                "hold the interval's minutes. The replay runs on the run's own runtime image."),
    command(paper_serve, "paper", "serve", "serve the Paper database's runs to the trade IDE's Paper panel", (
        "nothing itself: page writes and explicit ends run paper start, stop, seal or delete; an interruption "
        "runs paper resume against the same unsealed run and verified native account; recovery failure "
        "retains the run without starting a replacement account",
        "nothing until stopped; over HTTP on loopback (inside a container, on its own address), /api/paper/ lists "
        "the runs, streams a run's journal and readings, and answers a start or stop with that command's result or "
        "refusal"),
         PAPER, MARKET,
         option("--host", default="127.0.0.1",
                help="address to listen on: loopback, or inside a container (with a usable TMPDIR) 0.0.0.0"),
         option("--port", type=int, default=8767, help="port to listen on (default: 8767)"),
         option("--allow-host", action="append", default=[], dest="hosts",
                help="Host header a request may carry (default: 127.0.0.1, localhost and "
                     "host.docker.internal at PORT); repeatable; any other Host or origin is refused"),
         option("--runtime", help=EXECUTION_DEFAULT_HELP + " for the runs it starts"),
         option("--research-ledger", help="the research ledger candidates and their last replays are read from "
                                          "(default: the active one)"),
         option("--release-route", type=Path, help="internal release router configuration; unselected controllers are read-only"),
         option("--release-name", help="this controller's identity in the internal release router"),
         option("--remote", help="where remote machines are registered, one directory each: the page registers and "
                                 "removes them (POST /api/paper/machines) and compares a sealed run of one "
                                 "(POST /api/paper/remote/<machine>/runs/<id>/compare)"),
         epilog="Listens on loopback only, or inside a container on its own address with TMPDIR a host directory "
                "mounted at its own path (paper.serve); the IDE service reaches it with --paper. Starts, stops and "
                "seals run this command line, and runs that end on their own are sealed as they are found; one that "
                "Docker stopped from outside resumes the same unsealed run only from a verified native "
                "checkpoint; unavailable recovery retains the records without starting a new account."),
]
