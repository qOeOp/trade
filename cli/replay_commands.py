"""replay: explore, precheck, run, report and reproduce."""

from __future__ import annotations

from pathlib import Path

from cli.common import (AT, CANDIDATE, LEDGER, MARKET, MARKET_DAY, OUTPUT, RUNTIME_DEFAULT_HELP, RUNTIME_HELP,
                        command, market_day, option, research_profile)
from ledger import db
from registration.precheck import PRECHECK_MAX_DAYS
from shared import clock, profiles


NOUNS = {"replay": "replays"}
RUNTIME = option("--runtime", help=RUNTIME_DEFAULT_HELP + "; a CI build of this repository, any branch's")


def replay_explore(args):
    from replay import entry
    found = entry.explore(research_profile(args), profiles.market(args.market), args.market_day, Path(args.strategy_file),
                          args.strategy_class, Path(args.output), args.runtime, list(args.runner_argv), args.line)
    found["metrics_note"] = "source unverified: for orientation only, never evidence"
    found["next_actions"] = ["This source is now exposed by an exploration; derive and publish a new candidate to "
                             "register."]
    return found


def replay_precheck(args):
    from replay import entry
    found = entry.precheck(research_profile(args), profiles.market(args.market), args.market_day, args.candidate,
                           args.runtime, list(args.runner_argv), Path(args.output), args.line)
    if found["status"] != "passed":
        return found, 1
    from report import runs
    return {**found, **runs.handed_to_review(research_profile(args), found["trial_id"], Path(found["path"]))}, 0


def replay_run(args):
    from replay import entry
    profile = research_profile(args)
    found = entry.run(profile, profiles.market(args.market), args.market_day, args.candidate, args.runtime,
                      list(args.runner_argv), args.registration, Path(args.output) if args.output else None)
    return found, 0 if found.get("status") == "passed" else 1


def replay_analyze(args):
    from replay import analysis
    return analysis.analyze(research_profile(args), Path(args.script), Path(args.inputs) if args.inputs else None, Path(args.output),
                            args.runtime, list(args.runner_argv))


def replay_source(args):
    from replay import source
    return source.source(research_profile(args), args.image, args.path or "", args.offset, args.limit)


def _instant(text: str) -> int:
    """UTC nanoseconds of an ISO-8601 time with Z, nothing else: --exposures-from and --exposures-to."""
    return clock.moment_ns(clock.utc(text))


def replay_report(args):
    """replay report: a sealed run's report (with --tables its drill-down tables, native ones from the
    run's kept directory or a verified reproduction), or an unsealed directory's report marked unverified."""
    from report import single
    # --directory alone reads no ledger, so it needs none to be found.
    profile = None if args.directory is not None and args.trial_id is None else research_profile(args)
    return single.report(profile, args.trial_id, args.directory, args.at, args.tables, args.reproduction,
                         args.reproduction_trial, args.account, args.exposures, args.review, (args.exposures_from, args.exposures_to),
                         args.first_precheck)


def replay_reproduce(args):
    from replay import reproduce
    return reproduce.reproduce(args.trial_id, Path(args.output), ledger=db.profile(args.ledger),
                               market=profiles.market(args.market), image=args.image, klines=args.klines)


COMMANDS = [
    command(replay_explore, "replay", "explore", "replay an unpublished strategy file (not evidence)", (
        "an explore trial with its start receipt and execution capture; the new --output directory (source, "
        "reports, audit, fingerprint, process.json); the market export, into a reused cache under the temporary "
        "directory; a runtime tag is pulled",
        "purpose, status (passed or invalid), problems, path, trial_id, image_ref, market, metrics (unverified), "
        "metrics_note, next_actions; exit 0 even when invalid"),
         LEDGER, MARKET, MARKET_DAY,
         option("--strategy-file", required=True, help="the draft strategy source file"),
         option("--strategy-class", required=True, help="its entry class name"),
         option("--line", required=True, help="the open research line whose development period the trading window "
                                               "lies in"),
         OUTPUT, RUNTIME, runner=True,
         epilog="Records an explore trial in the ledger; the replay counts as prior exposure of that source and is "
                "never economic evidence."),
    command(replay_analyze, "replay", "analyze", "run a Python script in an isolated container of the runtime", (
        "the new --output directory, which is the script's /reports (its own files, analysis.stdout.txt, "
        "analysis.stderr.txt); nothing in the ledger",
        "exit_code (null when stopped), output, image_ref, stdout_tail, stderr_tail, stopped; exit 1 unless the "
        "script exited 0"),
         option("--script", required=True, help="the Python file to run; it imports the runtime's engine and "
                                                 "Nautilus and the product's market and shared"),
         option("--inputs", help="a directory it reads at /work/inputs"),
         LEDGER, OUTPUT, RUNTIME, runner=True,
         epilog="The paired runtime image (in a product image), with no network, a read-only root and a stage's "
                "memory limit, for at most 4 hours; it waits for room among the replays running on the ledger's host, as "
                "a replay does. The script reads /work (a copy of itself, --inputs, and the "
                "product's market and shared packages) and writes /reports only; the arguments after -- are its "
                "own; write only regular files there (over MCP a link or special file refuses the copy back to the "
                "workspace). For native probes, the scenarios of research-round's assets, recovery checks and "
                "analysis of exported report tables."),
    command(replay_source, "replay", "source", "read the replay code inside a runtime image a run recorded", (
        "nothing (a runtime image is pulled by digest when absent)",
        "image_ref, path, line_count, offset, lines (a directory: entries)"),
         LEDGER,
         option("--image", required=True, help="the runtime image reference: the paired runtime's, or one a trial or "
                                                "registration of the ledger recorded (image_ref)"),
         option("--path", help="a file or directory below the image's code root (engine/run.py, uv.lock) or its "
                               "Nautilus package (nautilus_trader/…); default: the code root's entries"),
         option("--offset", type=int, default=1, help="the first line, from 1"),
         option("--limit", type=int, default=400, help="at most this many lines (up to 2000)"),
         epilog="Read inside that image by the isolated analysis container (replay analyze): no network, nothing of "
                "this host mounted. Any other image is refused IMAGE_NOT_RECORDED."),
    command(replay_precheck, "replay", "precheck", "the declared native precheck of a published candidate", (
        "a precheck trial with its start receipt and execution capture; the new --output directory, with "
        "its source reviewer's directory `review` in it when passed; the market exported fresh",
        "purpose, trial_id, source_sha256, image_ref, export_sha256, comparable_config_sha256, status (passed or "
        "failed), problems, path, technical (populations, activity and plan checks, order_funnel; no return, "
        "drawdown, ratio, win rate or cost measure), scope, exposure_exemption {trading_days, "
        "maximum_exempt_days, note}, and passed send_to_reviewer (the whole message to a fresh source reviewer, sent "
        "as it is; null when next_actions gives the call for it); exit 1 unless passed"),
         LEDGER, MARKET, market_day(required=True), CANDIDATE,
         RUNTIME,
         option("--line", help="the open research line whose development period the trading window lies in; without "
                               "it (a start candidate's precheck), the period a line opened today on its instruments "
                               "would get, before any open line's holdout, on instruments covered as a new line needs"),
         OUTPUT, runner=True,
         epilog=f"Exposure exemption permits at most {PRECHECK_MAX_DAYS} trading days (--trade-start, or --start, to "
                "--end; warm-up is excluded); a longer window is refused before anything runs, since it would expose "
                "the source and prevent its first research registration. Exemption also requires this precheck to be "
                "cited with matching execution identity, or to have failed its review on activity alone before the one "
                "more that is cited; other prior replays can still expose the source. A precheck "
                "that failed before any market data reached a strategy (in loading or reading inputs, or because no "
                "contract's warm-up or lifecycle gave it a strategy instance) is no exposure. The image's runtime contract "
                "must be this release's. A precheck also runs while a newer release is out; registration then asks for the "
                "update first (UPGRADE_REQUIRED), and a release with another runtime image needs a new precheck."),
    command(replay_run, "replay", "run", "a sealed research replay (runner arguments as registered)", (
        "the trial naming its research registration, its start receipt and execution capture, one "
        "run row and, when passed, its reading, daily returns and cycles; a "
        "working directory under the temporary directory (TMPDIR, else /tmp), removed once stored unless it is the new --output directory, kept as the "
        "run's native report cache (kept and named on stderr after a failure); the market exported fresh",
        "purpose, strategy, trial_id, status, failure_reasons, image_ref, ledger_commit, path (with --output); "
        "exit 1 unless passed"),
         LEDGER, MARKET, market_day(default="the research registration's market day, else head"),
         CANDIDATE,
         option("--runtime", help=RUNTIME_HELP + " (default: the research registration's image, else the main tag)"),
         option("--registration", required=True, type=int, help="research registration ID"),
         option("--output", help="new directory under the temporary root that keeps the run's native reports as a "
                                 "cache (read with `replay report --directory DIR`)"),
         runner=True,
         epilog="With --output the run's working directory stays as a cache of its native reports: `replay report "
                "--trial-id N --directory DIR` reads its orders, fills, account and order events after checking every "
                "report file against the run's sealed capture. Without it they come only from replay reproduce, which "
                "records an explore trial. In the service image it runs on the image's paired runtime. "
                "The runner arguments, image, configuration and inputs must be the registration's; --candidate is one "
                "of its grid, with a passed precheck, and each grid point runs once; the registration's line is open "
                "and its closing has not begun (no history trial)."),
    command(replay_report, "replay", "report", "a sealed result, precheck technical facts/cache, or unverified directory",
         (
        "nothing; --review: a new directory under the temporary root",
        "source (sealed, precheck, directory or review) and that report: sealed gives status, audit, populations, "
        "activity, order_funnel, plans, headline, annual_return_interval (the block-bootstrap interval of the "
        "registration's design, read now, no verdict; null without a design; absent without economic evidence), "
        "slices, closed_by_year, closed_by_instrument (closed cycles by instrument: closed_trades, win_rate, "
        "price_pnl_usdt, fill_commissions_usdt, reported_funding_usdt, net_pnl_usdt; derived on read), dev_years (the window cut at trade_start anniversaries, a last partial year when "
        "it ends between two: each year's return and its sealed bar-close MARK drawdown with peak_utc and trough_utc "
        "(the peak carried from earlier years), "
        "worst_year_return, return_without_best_year over the whole years; a slice of one continuous run, "
        "positions and the equity peak carry across years, not a fresh replay like the veto years; null for a "
        "window of one year or less), dev_quarters (a window under two years cut every three months from "
        "trade_start, a last partial quarter: each quarter's return, worst_quarter_return, return_without_best_quarter "
        "over the whole quarters; null for two years or more or one quarter or less), "
        "basket (the equal-weight basket's daily returns on the run's days, read now from its market: days, "
        "returns, null_reason, definition_note), drawdown, capital, "
        "cost_basis (account terms, observed fee rate by liquidity side, "
        "slippage_stress [{bps_per_side 2 and 5, extra_cost_usdt, annual_return, null_reason}]: "
        "the fills' notional times the extra bps taken from the final equity, a first-order read-time reading), "
        "limitations, availability (performance null without economic evidence), plus tables with --tables, "
        "--account, --exposures, --directory or --reproduction; precheck gives capture, stages, outcome, "
        "runtime_failures, audit, reports, reports_verified; directory is marked unverified; review gives "
        "trial_id, candidate, send_to_reviewer (the whole message to a fresh source reviewer, sent as it is), ledger_commit; a market failure only empties the market "
        "measures"), LEDGER,
         option("--trial-id", type=int, help="trial holding a sealed result or original precheck (not an explore "
                                             "trial)"),
         option("--directory", help="original cache with --trial-id (a precheck's, or the one `replay run` kept at its "
                                    "--output); otherwise an unverified directory"),
         AT, option("--tables", action="store_true",
                   help="add the drill-down tables (a passed run with economic evidence)"),
         option("--reproduction", help="the directory `replay reproduce` wrote"),
         option("--reproduction-trial", type=int, help="the reproduction_trial_id `replay reproduce` returned"),
         option("--account", action="store_true", help="add the native account table: each row's ts_event, total "
                                                              "and locked"),
         option("--exposures", action="store_true",
                help="add the capital exposures table: one row for each open position at each bar, hundreds of MiB "
                     "for a run of many contracts, so bound it with --exposures-from and --exposures-to"),
         option("--exposures-from", type=_instant,
                help="with --exposures: only the rows labelled at or after this time, UTC ISO-8601 with Z"),
         option("--exposures-to", type=_instant,
                help="with --exposures: only the rows labelled before this time, UTC ISO-8601 with Z"),
         option("--review", help="with a precheck's --trial-id and --directory (or its regenerated --reproduction): write the directory its source "
                                 "reviewer receives (brief.md, strategy.py, parent.py, source.diff, report.json, "
                                 "input-coverage.json; no return, fee or PnL) to this new temporary path and "
                                 "return the message to send that reviewer"),
         option("--first-precheck", help="with --review of a source's second precheck: the original cache of its first "
                                         "one, added as first-report.json and first-input-coverage.json"),
         epilog="For a precheck, --directory verifies its original cache; for a run, the directory `replay run` "
                "kept at its --output. When the cache is lost, run replay reproduce and pass its --reproduction "
                "directory and --reproduction-trial; a reproduction never replaces the original's failures. With "
                "--directory alone no ledger is read."),
    command(replay_reproduce, "replay", "reproduce", "regenerate a sealed result's or precheck's reports into /tmp, recording an explore "
         "trial", (
        "an explore trial with its start receipt and capture (committed before the fingerprint check); the new "
        "--output directory, kept on a mismatch (refused REPRODUCTION_MISMATCH with the trial written); a "
        "reproduction refused for a precheck on another image or another configuration writes nothing",
        "directory, trial_id, fingerprints_match (true), reproduction_trial_id, image_ref, tables_differing"), LEDGER, MARKET,
         option("--trial-id", required=True, type=int,
                help="original trial holding a result or precheck, which recorded its fingerprint"), OUTPUT,
         option("--image", help="replay on this CI image of main instead (a run after a product update; not for a "
                                "precheck; in the service image only the paired replay runtime); default: the newest "
                                "image the run reached, else its own (in the service image: its own)"),
         option("--klines", nargs="+", default=[], choices=("3m", "5m"), help="count these klines in the recorded input identity too: "
                "for a control run whose source does not declare an interval imported on demand that a new grid candidate does"),
         epilog="Records an explore trial in the ledger. Hands over the directory only when its results equal the "
                "recorded ones: every table on the run's own image; on another image fills, positions, exposures and "
                "returns_series, with the other tables listed in tables_differing. A match lets the run count that "
                "image, configuration and inputs as its own too, and adds no exposure; so does identically "
                "reproducing the precheck a registration cites. Any other exploration of a source counts as its "
                "prior exposure. The runner arguments are rebuilt from the record and the market read at the "
                "recorded commit."),
]
