"""The research records: line, registration, hypothesis, research and source."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

from cli.common import (AT, CANDIDATE, LEDGER, MARKET, MARKET_DAY, RUNTIME_HELP, _count,
                        _json_file, _regular_file, command, option,
                        research_profile)
from ledger import admin, db, lines
from shared import profiles
from shared.errors import Refusal
from shared.refusals import refuse


NOUNS = {"line": "research lines", "registration": "registrations", "hypothesis": "registered hypotheses",
         "research": "research facts", "source": "independent source reviews"}


# lines

def _market_facts(market: dict):
    """The market facts ledger.select_line reads at a market reference, through the registration market seam."""
    from registration import seams
    source = seams.current.market(market)

    def facts(market_at: str) -> dict:
        market_day = source.resolve_day(market_at)
        return {"market_day": market_day, "universe_rule": source.universe_rule(market_day),
                "latest_complete_day": source.days(market_day)[1],
                "covered": lambda conn, trial_id: lines.run_covered(conn, trial_id, seams.coverage(source, market_day))}
    return facts


def line_list(args):
    from report import graph
    return graph.line_list(research_profile(args), args.at, args.all, args.readings, args.full)


def line_select(args):
    """The user's research line (start candidate, pinned market day; the development period is the product's rule)."""
    profile, market = research_profile(args), profiles.market(args.market)
    with db.connect(profile, "writer") as conn:
        selected = lines.select_line(conn, args.market_day, args.start, slug=args.slug, market=_market_facts(market),
                                     precheck=lines.clean_precheck)
        line = lines.read_line(conn, selected["line_id"])
    return {"line": selected["line"], "line_id": selected["line_id"], "start": args.start,
            "window": {"start": line["dev_start"], "end": line["dev_end"]},
            "market_day": selected["market_day"], "universe_rule": selected["universe_rule"],
            "created": selected["created"], "veto_years": selected["veto_years"]}


def line_history(args):
    from replay import history
    done = history.run_history(research_profile(args), profiles.market(args.market), args.market_day, args.line,
                               args.limit, runtime=args.runtime)
    return done, 1 if done["refused"] else 0


def line_progress(args):
    from replay import history
    return history.progress(research_profile(args), profiles.market(args.market), args.line)


def line_close(profile: db.LedgerProfile, line: str, summary: bytes, market: dict) -> dict:
    """line close: end the line, then sync the profile's backup (`ledger export`). The closing
    stands whatever the sync does: a refused sync is reported as backup_failed, and `ledger review` reports the
    backup as behind until a sync succeeds."""
    from report import history as report_history
    closed = lines.close_line(profile, line, summary, lambda own: report_history.market_days(market, own),
                              report_history.unreplayed)
    if profile.backup_root is None:
        return {**closed, "backup": None}
    try:
        synced = admin.export(profile)
    except Refusal as exc:
        return {**closed, "backup": None, "backup_failed": exc.as_dict()}
    return {**closed, "backup": {"ledger_commit": synced["ledger_commit"], "backup_path": synced["backup_path"]}}


def _line_close(args):
    return line_close(research_profile(args), args.line, _regular_file(args.summary, "LINE_SUMMARY_INVALID"),
                      profiles.market(args.market))


# registration, hypothesis

def _registration_fields() -> tuple[str, ...]:
    from registration import register
    return tuple(register.plan_schema()["properties"])


def registration_add(args):
    """Lock the registration body, comparison design, grid and execution identity."""
    from registration import register
    from replay import entry
    profile = research_profile(args)
    plan = _json_file(args.body, "REGISTRATION_INVALID")
    registered = register.register(profile, plan, args.runtime, profiles.market(args.market), list(args.runner_argv),
                                   [Path(item) for item in args.source or ()], args.line,
                                   lambda need: entry.admitted(profile, "the registration's identity probe", need))
    return {"registration_id": registered["registration_id"], "line": registered["line"],
            "grid_points": len(plan["grid"]), "execution": registered["execution"],
            "ledger_commit": registered["ledger_commit"], "replayed": registered["replayed"],
            "closing_warmup": registered["closing_warmup"]}


def hypothesis_compare(args):
    """The comparison report of a grid run with its registered control (report.compare)."""
    from report import comparison
    return comparison.compare(research_profile(args), args.registration, args.trial_id, args.at)


# research, source review

# `research runs --by`: report.status.RUN_MEASURES, named here so the parser imports no report code.
RUN_MEASURES = ("annual_return", "mark_max_drawdown", "sharpe_365", "sharpe_lo", "plan_win_rate", "cycles",
                "daily_turnover", "alpha_basket", "beta_basket")


def research_status(args):
    from report import status
    return status.research_status(research_profile(args), args.at, args.line)


def research_state(args):
    from registration import seams
    from report import status
    profile, current = research_profile(args), None
    if not args.without_image:
        with contextlib.suppress(Refusal):
            current = seams.current.resolve_runtime(None)["image_ref"]
    return status.research_state(profile, args.line, args.at, history=args.history,
                                 history_before=args.history_before, full=args.full, current_image=current)


def research_runs(args):
    from report import status
    return status.research_runs(research_profile(args), args.at, args.line, args.by, args.limit)


def research_history(args):
    from report import history
    named = None if args.market is None else profiles.market(args.market)
    found = history.research_history(research_profile(args), lambda: named or profiles.market(None), args.at, args.line,
                                     args.holdout)  # without_holdout drops the development gate
    return found if args.holdout else history.without_holdout(found)


def research_unchanged(args):
    from report import graph
    return graph.unchanged_since(research_profile(args), args.line, args.since, args.at)


def research_counts(args):
    from report import graph
    return graph.line_counts(research_profile(args), args.line, args.at)


def research_multiple_testing(args):
    from report import testing
    return testing.line_testing(research_profile(args), args.line, args.at)


def research_graph(args):
    from report import graph
    return graph.research_graph(research_profile(args), args.line, args.at, since=args.since, workers=args.workers,
                                comparisons=not args.without_comparisons, counts=not args.without_counts,
                                holdout=args.holdout)


def research_comparison(args):
    from report import graph
    return graph.version_comparison(research_profile(args), args.registration, args.trial_id, args.at)


def source_review(args):
    """An independent review of a candidate's native precheck on one runtime image."""
    from registration import precheck, seams
    runtime = args.runtime
    try:
        identity = seams.current.resolve_runtime(runtime)
    except Refusal as exc:
        raise refuse("RUNTIME_UNRESOLVED", f"{runtime} does not resolve to an image digest ({exc.code})",
                     missing=(str(runtime),)) from exc
    items = _json_file(args.items, "REVIEW_INVALID")
    if {"trial_id", "verdict"} & set(items):  # the options name them; the file holds the items alone
        raise refuse("REVIEW_INVALID", "the review items name trial_id or verdict, which the options give",
                     missing=tuple(sorted({"trial_id", "verdict"} & set(items))))
    body = {**items, "trial_id": args.trial_id, "verdict": args.verdict}
    recorded = precheck.record_review(research_profile(args), body, args.reviewer, candidate=args.candidate,
                                      image_digest=identity["image_digest"], brief=args.brief_code)
    return {"review_id": recorded["review_id"], "candidate": args.candidate, "source_sha256": recorded["source_sha256"],
            "image_digest": recorded["image_digest"], "precheck_trial": args.trial_id, "verdict": args.verdict,
            "ledger_commit": recorded["ledger_commit"], "replayed": recorded["replayed"]}


COMMANDS = [
    command(line_list, "line", "list", "list the open research lines", (
        "nothing",
        "ledger_commit, lines [{line_id, name, start, dev_start, dev_end, market_day, created_at, closed, "
        "summary (with --full: a closed line's closing summary, else null), candidates, recommendation (with --readings: {recommended, since, research_runs, runs_since, trial_id, "
        "eligible, annual_return, max_drawdown} or null)}] oldest first; candidates are those its research "
        "graph draws, oldest first; a recommendation is the latest current judgment's version, since the first of the "
        "latest judgments naming it, and its latest sealed research run on the line read as the graph reads it "
        "(measures only while it is eligible); reads no market"), LEDGER,
         option("--all", action="store_true", help="list the closed lines too"),
         option("--full", action="store_true", help="add each closed line's closing summary (up to 32 KiB a line; "
                "one line's is also `line.summary` of `research state --line LINE --full`)"),
         option("--readings", action="store_true",
                help="add each line's recommendation as its research graph's summary reads it, without the graph"),
         AT),
    command(line_select, "line", "select", "record the user's research line", (
        "one research_line row named <slug>; the same "
        "choice under that name again writes no line (created false)",
        "line, line_id, start, window {start, end} (the development period: the calendar quarters before the "
        "holdout, the 8 quarters ending at Q, the last quarter end before today that the market covers; C - 12 of them "
        "but at least 4 and at most 12, C the complete quarters the start's precheck instruments are covered before Q), market_day, "
        "universe_rule, created, veto_years [{year, start, end, whole}] (the closing test's veto years, cut "
        "where the start's precheck data begins, after the last month that data misses; a part year without a passed run blocks a passing verdict)"), LEDGER, MARKET,
         option("--start", required=True, help="start candidate as ID@N; a revision with a precheck that completed cleanly, whose instruments "
                     "the market covers for at least 12 complete quarters before Q"),
         MARKET_DAY,
         option("--slug", required=True, help="the line's direction as lowercase words joined by hyphens; a name "
                                               "holding another choice is refused"),
         epilog="One record per choice: a later change of start or market day is a new line record, never an edit. "
                "--slug names the line. The development period is not a choice: Q is the last calendar quarter end "
                "before today that the market covers, the holdout the 8 quarters ending at Q and the development "
                "period the C - 12 quarters before the holdout, at least 4 and at most 12, where C is the quarters the "
                "start's precheck instruments are covered before Q (under 12, no line). Lines opened in one quarter "
                "share it; the holdout, the history before the period and the forward segment after Q are replayed "
                "only when the line closes. The market at --market-day must give a market day, its universe rule "
                "and a latest complete day; the same choice as a closed line is refused."),
    command(line_history, "line", "history", "run the line's closing history test", (
        "after probing each run's runtime image, one history trial and its run per segment left (each year of four quarters counted back from the development "
        "period's start as a veto segment, labelled YYYY-MM by its first month, the period again as the control, the "
        "two-year holdout after it as one segment, the forward segment after the holdout), every candidate's holdout first, "
        "then the others of the candidates whose holdout does not fail its gate, by development-period Sharpe; segments replay several at once, as many as Docker's memory (less what its "
        "containers hold) has room for at each segment's own stage limit (twice a measured bound from its contracts "
        "and its run's fills, at most 16 GiB); a segment with a passed history run is skipped, so a rerun resumes; "
        "then one more per segment whose latest run is invalid (replaces) unless it would repeat (skipped)",
        "line, market_day, ran [{source_sha256, segment, run, history_trial_id, status, replaces (the invalid history "
        "trial a rerun supersedes, else null), causes (an invalid run's, as research history names them)}], skipped [{source_sha256, segment, run, skipped: "
        "{reason, evidence}}], left (segments without a run), invalid_left (segments with an invalid run not replayed "
        "this time: --limit), participants (the candidates), without_economic_evidence [{source_sha256, candidate, "
        "run, reasons}] (the participants left out), segments_without_trading, not_run (segments never replayed since "
        "their candidate's holdout failed its gate; not in left), refused [{source_sha256, segment, run, "
        "code, message}] (segments refused before their run sealed: counted in left or invalid_left; exit 1), paused "
        "(the services' upgrade was pending: no other segment started, those running sealed; rerun once it is done)"), LEDGER, MARKET,
         option("--line", required=True, help="an open research line"),
         option("--market-day", help="market day, YYYY-MM-DD, or head for the newest day, not before the line's own "
                                     "(default: the line's own market day); a later day loads lifecycle-<day> if it "
                                     "extends a pool run's bundle"),
         option("--limit", type=_count, help="run at most this many segments"),
         option("--runtime", help=RUNTIME_HELP + ": move the whole test to this corrected image, for good, only at the "
                                                 "user's word (default: the one it moved to, else each run's own); a build of a commit "
                                                 "on main giving each candidate the same configuration but the "
                                                 "fill model, only while some history run is invalid for the fill "
                                                 "defect and the test has not moved to another image"),
         epilog="Every candidate, a source with a passed research run on the line whose latest such run carries "
                "economic evidence (the judgment `research status` reads), replays that run over each year before the "
                "development period, counted back from its start (veto), the period again (a control that must "
                "reproduce the run), the two-year holdout after it in one run and the forward segment after the "
                "holdout: same source, image and configuration, another window. The holdouts replay first: once each has a run, "
                "a candidate whose holdout fails the closing rule's gate starts no other segment (one already run and invalid still replays), since nothing else could make it "
                "pass; while a holdout has no run (refused, --limit) no other segment starts. The sources that can take part are "
                "fixed by the line's first history trial; one without economic evidence is left out and named. Rerun "
                "to resume; a segment whose latest run is invalid replays once more per call unless that would repeat "
                "it; `line close` needs every segment to have a run but those of a candidate whose holdout failed. With --runtime every segment of every candidate, passed "
                "ones included, replays on that image, whose configuration may differ only in the corrected fill model; "
                "earlier runs stay as superseded, and the control also runs on the run's own image. One line history of a "
                "line runs at a time; its line-wide checks (market day, image) refuse before any trial. A segment's own "
                "refusal (its configuration, runtime or export, STAGE_MEMORY_LIMIT at the whole limit) is listed in "
                "refused while the others started with it run; any other failure of a segment stops the test: the segments already "
                "running still seal and no other starts."),
    command(line_progress, "line", "progress", "how far the line's closing history test got", (
        "nothing; reads the ledger's history trials and runs, the running replay containers and the line's lock, so it answers "
        "whoever started the test and whether its process still lives",
        "line, market_day, total (segments to replay at the line's own market day, without not_run), holdouts_left (the "
        "holdouts without a run: until 0, total, left and the time are the most it can take), not_run (segments no longer "
        "needed since their candidate's holdout failed its gate), passed, invalid (latest history "
        "run invalid; line close takes it, and the next line history replays it once more unless that would repeat it), running "
        "[{source_sha256, segment, run, history_trial_id, seconds}] (null when Docker does not answer), left "
        "(segments without a run and not running), interrupted (of them, those whose last trial has no run: an "
        "interrupt, a restart or a kill), mean_segment_seconds (a passed history run's, trial opened to run sealed), "
        "sealed_runs (the passed runs that mean reads), work_left_seconds (the segments left at that mean, plus what "
        "the running ones have left of it), estimated_finish (while segments run: that work shared by as many as "
        "run now), next_actions"), LEDGER, MARKET,
         option("--line", required=True, help="an open research line"),
         epilog="Ask at any time, from any session. After any interruption (a turn ending, a lost task, a restart or "
                "upgrade of the services, Docker restarting) nothing runs and nothing blocks a new `line history`, "
                "which resumes from the segments left: only those running were lost."),
    command(_line_close, "line", "close", "end a line with its summary", (
        "one line_close row holding the summary, which ends the line; the same summary again is a replay; then the "
        "profile's backup directory, when it has one, is synced to that commit",
        "line, line_id, closed_at, ledger_commit, replayed, backup ({ledger_commit, backup_path}, null without a backup "
        "directory or when the sync was refused), backup_failed (the sync's refusal; the closing stands)"), LEDGER, MARKET,
         option("--line", required=True, help="an open line `research state` lists under open_lines"),
         option("--summary", required=True,
                help="UTF-8 text file (at most 32 KB), the index later research searches: the direction, what was "
                     "tried, results with their run IDs, failures and why, lessons and advice; how the closing history "
                     "test came out, veto and holdout apart, as a falsification test, never validation, without "
                     "copying each candidate's verdicts (`research history` gives them); the holdout's earlier "
                     "searches (its holdout_prior_trials, and any it cannot count, when known); the date the closing history test read the forward segment, after which only "
                     "Paper and later data are unseen; other numbers stay in the reports"),
         epilog="Needs a history run for every segment of the closing history test, except those of a candidate whose own "
                "holdout has its reading and fails its gate; only the "
                "segments of its candidates count, the participants whose run carries economic evidence."),
    command(registration_add, "registration", "add", "lock a registration", (
        "one research_registration row with its grid points and comparison design, and one source-<sha256> "
        "bundle per --source, in one commit; the same line, body and execution again is a replay",
        "registration_id, line, grid_points, execution {image_ref, market_day, universe_rule, lifecycle_bundle, "
        "export_sha256, comparable_config_sha256, image_digest}, ledger_commit, replayed, closing_warmup [{candidate, "
        "segments [{kind, label, start, end, trade_from, days}] or unread}] (the closing history test's segments each "
        "grid candidate's declared WARMUP leaves untraded, trade_from null, or under 90 days, from dates alone: a "
        "warning, no refusal)"), LEDGER, MARKET,
         option("--body", required=True, help="JSON body file; templates in "
                                               ".agents/skills/research-round/templates/registration-*.json"),
         option("--runtime", help=RUNTIME_HELP + " (default: the image the cited prechecks ran on, when they share "
                                                 "one; else the main tag)"),
         option("--line", help="the open research line to register on, not one whose closing has begun (a history "
                              "trial) (default: the only open line; needed when several are open)"),
         option("--source", action="append", default=[],
                help="a source original file (repeatable); no video, audio, subtitles or complete transcript"),
         lambda parser: parser.set_defaults(body_fields=_registration_fields),
         runner=True,
         epilog="Locks the body and its runtime and input identity as an immutable registration; the runner arguments "
                "must match replay run. body.prechecks names each grid candidate's passed source review by review_id. "
                "Parent and change are the grid candidates' (--parent, --difference); the window is the line's. "
                "Changing source, intent or grid needs a new registration; a consumed point is retried by a new one "
                "naming its registration_id in retry_of. In the service image, checked before anything else: the image pairs a "
                "replay runtime. Then the line needs every completed research trial "
                "interpreted (`judgment add --kind interpretation`) and a recommendation within its last 5 research "
                "trials; the runner window must be the line's; each grid candidate is published, has a precheck "
                "that passed on this image and is not already exposed; the grid candidates share one parent, and "
                "their difference is the first one's; the control run passed, is comparable and has economic "
                "evidence. The runtime image is resolved to its digest and probed, and its runner plans each grid "
                "candidate's replay over the export: one it would refuse for its data (a month of a track not imported, "
                "a WARMUP no contract holds) is RUNNER_REFUSED, after the export and before anything is locked."),
    command(hypothesis_compare, "hypothesis", "compare", "a grid run against its registered control", (
        "nothing",
        "registration_id, trial_id, control_trial_id, research_parent, ledger_commit, registered_at, "
        "product_commit, comparison_source_sha256, availability, evidence (paired daily log difference, intervals, p, "
        "design), attribution (headline, slices, predictions, trade_pairs), limitations; a registration without "
        "a control gives evidence and attribution null with a reason; a market failure only empties the market "
        "measures; large (one entry per trade pair)"), LEDGER,
         option("--registration", required=True, type=int, help="research registration ID"),
         option("--trial-id", required=True, type=int,
                help="a grid run of that registration: passed and comparable with its control, both with economic "
                     "evidence"), AT),
    command(research_status, "research", "status", "research fact counts and the line's comparison table", (
        "nothing",
        "ledger_commit; trials (counted trials of every purpose, ledger-wide); multiple_testing (what a deflated "
        "Sharpe of the line's runs reads: line, dev_start, dev_end, instruments (those of the line's research "
        "trials), research_trials and all_purpose_trials (counted trials on one of those instruments whose trading "
        "window overlaps the line's, across market days and lines, a closed line's as they stood at its closing; all_purpose_trials adds precheck, explore "
        "and history), sweep_variants (the variants assessed without a replay that the current search_exposure "
        "judgments of the line and of those trials' lines declare, the largest K along each supersession chain), "
        "trials_with_sweeps (all_purpose_trials + sweep_variants), runs_with_returns (the overlapping research runs with economic evidence, or that lost it to a source review after their holdout ran, and varying "
        "daily returns), mean_squared_correlation (their mean squared pairwise daily-return correlation over the n common days, each "
        "adjusted to r^2 - (1 - r^2) / (n - 2)), "
        "effective_trials (the effective rank, (sum of eigenvalues)^2 / sum of squared eigenvalues, of a correlation "
        "matrix of research_trials trials with that mean: research_trials / (1 + (research_trials - 1) * "
        "mean_squared_correlation)), "
        "daily_sharpe_variance (the variance of their per-day Sharpe ratios); null without a line or before its "
        "first research trial); excluded_trials {reproductions, stopped_before_strategy} (left out of those counts); "
        "carried_looks {lines [{line, trials}], note} (the earlier version lines whose looks at the market this ledger was "
        "given, which its holdout gates count; the note names the earlier lines, from v0.4 on, of which it holds none, and what that means); "
        "lines (the lines whose attempts are counted: --line, else the open lines); research_attempts and their "
        "outcomes (audit_passed, valid, diagnostic_only, invalid, unfinished) on those lines; "
        "unverified_runs; availability_checker; "
        "product_commit; comparison (the line's comparison table: line, dev_start, dev_end, universe_rule, "
        "execution_identity (the line's, from its "
        "latest research trial since line select; null before the first), runs [{candidate, trial_id, "
        "execution_identity {execution, image_digest, keys}, measures (each {value, sample_size, "
        "null_reason (only when null)}, its definition is in `replay report`: annual_return, "
        "mark_max_drawdown, sharpe_365, plan_win_rate, breakeven_fee_multiple, alpha_basket (with standard_error), "
        "beta_basket; alpha_basket and beta_basket with pnl_sum, their USDT split of the daily PnL sum), deflated_sharpe "
        "{effective_trials, trials_with_sweeps, development_passes} (the run's deflated Sharpe at each multiple_testing "
        "count with its daily_sharpe_variance, and the closing rule's development gate: effective_trials at least 0.5, "
        "null (undecided) when it cannot be computed; null without that reading), worst_dev_year_return and return_without_best_year "
        "(replay report dev_years), worst_dev_quarter_return and return_without_best_quarter (dev_quarters, null as "
        "there), net_without_top_instrument (closed-cycle net PnL in USDT without top_instrument, the contract that "
        "contributes most in the direction of the total; both null for one contract or no closed cycle), all display only, dominated_by, non_dominated}] (dominance only within one "
        "identity and only on dominance_measures: annual_return, mark_max_drawdown, sharpe_365; the plan win rate, "
        "breakeven_fee_multiple, alpha_basket and beta_basket are shown only), candidates (those of the line's identity, which a "
        "recommendation names), without_economic_evidence; null without a line)"), LEDGER,
         option("--line", help="research line name of the comparison table (default: the only open line)"), AT),
    command(research_state, "research", "state", "the line record and its current judgments", (
        "nothing in the ledger; pulls the main runtime image each time, which moves the local "
        "`main` tag, to learn the current image (not with --without-image)",
        "ledger_commit, line, execution_identity (the line's), current_image (the main image's digest reference; null "
        "when it cannot be resolved or with --without-image), runs_behind_image (the line's passed runs not yet on it: `replay reproduce "
        "--image`; null without it), open_lines "
        "[{name, start, dev_start, dev_end, market_day}], recommendation, priority (each judgment with its subjects, their null "
        "keys left out, and with --full their read-time facts), "
        "review_every, interpretations, search_exposures, unreviewed_trials (of the line's execution identity), "
        "trials_on_line (a count: the line's trials of every identity), iteration (read-time counts research-round "
        "uses: retunes per core, gap {reference_trial, development_sharpe (the recommended run's raw development "
        "Sharpe, raised by any later run with a higher one), runs_without_narrowing, null_reason}, approach_changed_through "
        "and the duties left alone or adopted), gates [{code, message, missing}] "
        "(LINE_ENDED (the line is closed or its closing has begun), INTERPRETATION_REQUIRED, REVIEW_DUE, MARKET_DAY_UNRESOLVED (the active market lacks the line's "
        "market day), "
        "RESEARCH_LINE_REQUIRED (no open line), LINE_AMBIGUOUS (several open lines, no --line): reported, not "
        "raised), judgment_history, earlier, facts (candidate list and research status, with --full), next_actions (the steps the gates call for: `line select`, --line, or each gate's repair; without a gate, a due change of approach, then going on with the line's next experiment); line.ledger_commit is the commit "
        "read, not the "
        "line's own; large with --full"),
         LEDGER, option("--line", help="research line name (default: the only open line)"),
         option("--history", action="store_true",
                help="include up to 20 original judgments, newest first, including superseded text and subjects"),
         option("--history-before", type=int,
                help="include the next history page before this judgment ID (use next_before; implies --history)"),
         option("--full", action="store_true",
                help="every current interpretation and search exposure, the read-time facts of each current "
                     "judgment's subjects, the candidate list and research status as facts, and a closed line's "
                     "closing summary, which tells its holdout (line.summary, else null) (default: those "
                     "after the current recommendation, earlier ones counted, no facts)"),
         option("--without-image", action="store_true",
                help="pull no runtime image: current_image and runs_behind_image are null (the IDE's read)"),
         AT),
    command(research_runs, "research", "runs", "every research run with its measures, by one measure", (
        "nothing",
        "ledger_commit, line, by, runs_listed (before --limit), without_economic_evidence (a count), groups [{group, "
        "execution, image_digest, window_start, window_end, universe_rule}], lines [names], runs [{candidate, trial_id, group, lines (those "
        "the run belongs to), measures {annual_return, mark_max_drawdown, sharpe_365, sharpe_lo, "
        "plan_win_rate, cycles, daily_turnover, alpha_basket, beta_basket} (values as `replay report` derives them), "
        "alpha_basket_standard_error, null_reasons (only when a measure is null)}]. Every passed research run with economic evidence: of the open lines, or with --line "
        "that line's comparison table (`research status`). Ordered by trial ID, or by the one --by measure (drawdown "
        "ascending, the others descending, nulls last). A listing by one measure, not the comparison table, a "
        "recommendation or a score: runs of different groups differ in window, instruments, configuration or image, "
        "so their order is no comparison; the first value is the best of runs_listed runs, which no ledger-wide "
        "multiple-testing reading adjusts (a line's is `research status` multiple_testing); ordered by drawdown, runs "
        "that barely trade come first (read cycles)"), LEDGER,
         option("--line", help="only that line's comparison table (default: the open lines' runs)"),
         option("--by", choices=RUN_MEASURES, help="order by this measure (default: by trial ID)"),
         option("--limit", type=_count, help="keep the first N runs (default: all)"), AT),
    command(research_history, "research", "history", "a line's closing history test, by year", (
        "nothing",
        "without --holdout, lines as below less what reads past the development period, which is the holdout of every "
        "line opened in the same quarter: no holdout or forward cell, discount null, of each summary only veto, and "
        "withheld (the cell kinds left out); a line with a not_run segment shows no cell, summary or "
        "progress. With --holdout: "
        "ledger_commit, short_days, lines [{line, closed, image (the corrected one moved to, or null), "
        "dev_start, dev_end, participants, research_trials, "
        "progress {segments (planned, with something to trade), with_run, invalid, not_run}, next_actions (before "
        "an open line closes: rows whose control does not reproduce, why, what to do), rows [{source_sha256, candidate (ID@N), run, development (the research run's cell), cells [{trial_id, kind (veto, control, "
        "holdout or forward), label, trade_start, trade_end, status, whole_year, short (under short_days "
        "left to trade after the warm-up), untradable (a veto run refused: no contract held the declared WARMUP), measures {annual_return, "
        "mark_max_drawdown, sharpe_365, cycles, plan_win_rate, worst_day_return (lowest daily-close return)} (passed runs only), null_reasons {measure: why it is null} (passed runs only), passes (on the cells a verdict "
        "reads, a whole veto year that is not short and the countable holdout; null without a reading), "
        "causes (an invalid run's: audit finding kinds, refusal codes), years (as --holdout says), "
        "superseded (the segment's earlier "
        "history trials: an invalid run replayed again, or one before the move to `image`)}], control_reproduces, not_run [label] (segments "
        "never replayed since its holdout failed: neither read nor missing), summary "
        "{development {deflated_sharpe (the research run's effective_trials end in "
        "`research status`), passes}, veto {whole_years, profitable_years, losing_years, median_annual_return, worst_annual_return, worst_mark_max_drawdown, "
        "worst_day_return, passes, uncovered [YEAR] (whole years of the line this run's data does not cover "
        "whole, or untradable)}, holdout {annual_return, mark_max_drawdown, worst_day_return, passes, "
        "deflated_sharpe, deflated_sharpe_with_prior_trials (both as --holdout says)}, passes, judged_on (the parts failing, or all read when it passes), missing [development deflated Sharpe, veto YEAR, "
        "control, holdout, other holdouts, holdout deflated Sharpe]} or null when the control does not reproduce}], discount {trials, trials_with_prior, holdouts_with_returns, daily_sharpe_variance} (as --holdout says), "
        "holdout_prior_trials {trials, instruments, by_line [{line, purpose, "
        "trials}], earlier_lines, carried_looks} (as --holdout says), without_economic_evidence "
        "[{source_sha256, candidate, run, reasons}]}]. Rows by development-period Sharpe. A row is a candidate: a "
        "source with a passed research run on the line whose latest such run carries economic evidence now, as "
        "`research status` judges it; `participants` counts them. A source whose run does not is named in without_economic_evidence with the reasons and no reading, also "
        "when lost after its history runs. "
        "The closing rule (fixed by the product): the development passes at a deflated_sharpe >= 0.5; "
        "the veto passes when every whole veto year trading "
        "short_days or more has a compound annual return of at least 0 (a shorter one is not judged; equity at zero counts as -1); "
        "the holdout and a summary's passes as --holdout says. Otherwise annual return, drawdown and worst day are "
        "readings only. The verdict "
        "needs every reading it is defined on: a planned veto year with something to trade (an untradable one is no reading) "
        "without a history run, a whole veto year whose run is invalid or missing or lacks its annual return, "
        "a part veto year without a passed run, a control without a run (or, on `image`, without a passed one), a holdout without a countable reading, a deflated Sharpe that cannot be computed are named in "
        "missing; then a part that fails still decides, else passes and judged_on are null. "
        "A falsification test, not "
        "out-of-sample validation; picking by it is a choice among `participants` candidates"), LEDGER, MARKET,
         option("--line", help="one research line (default: every line with history trials)"),
         option("--holdout", action="store_true",
                help="add the holdout and forward readings and the verdicts: for closing a line; a session that read "
                     "them designs or researches no line whose holdout starts before they end. A holdout cell's years "
                     "are its years from its start, each {label, days, short (under the short days), annual_return, "
                     "close_drawdown (on daily-close equity)}: they decide nothing. discount counts the trials (the "
                     "participants, and the sources that lost their evidence after their holdout ran) and trials_with_prior (plus holdout_prior_trials), with daily_sharpe_variance "
                     "the variance of the holdouts_with_returns' per-day holdout Sharpe ratios. The holdout passes "
                     "when deflated_sharpe_with_prior_trials is at least 0.5, and it is undecided while another's holdout has no run (on an open line) or when that cannot be "
                     "computed (fewer than two participants' holdouts with returns, or its own daily series unusable) or is withheld (it would pass, but equity reached zero); a summary passes when the "
                     "development, the veto and the holdout pass, the veto left out when the test has no whole veto year to judge. "
                     "deflated_sharpe is the holdout's deflated Sharpe at the participant count (the `research "
                     "status` formula), null when it cannot be computed or is withheld; deflated_sharpe_with_prior_trials is at the "
                     "participants plus holdout_prior_trials, same variance, null likewise and without that count. "
                     "holdout_prior_trials counts the earlier searches of the holdout: counted trials of any purpose "
                     "and line on the line's instruments whose trading window overlaps it, the line's own history "
                     "trials left out, and for a closed line every trial after its closing; plus by the same rule those of earlier version lines' ledgers from v0.4 on "
                     "(earlier_lines [{line, trials}]; carried_looks {lines [{line, trials}], note} names every line whose "
                     "looks this ledger was given, and in its note the earlier lines it holds none of); other searches "
                     "do not show; null before "
                     "the line's first research trial"), AT),
    command(research_unchanged, "research", "unchanged", "whether a line's graph is the same at two ledger commits", (
        "nothing",
        "unchanged, reason (what reaches the line, or null), since, ledger_commit"),
         LEDGER, option("--line", required=True, help="research line name"),
         option("--since", required=True, help="the ledger commit of the graph held"), AT,
         epilog="From what changed between the commits, without drawing: any change it does not recognize answers "
                "false. Lets the IDE keep a graph it holds. Writes nothing."),
    command(research_counts, "research", "counts", "a line's trial counts, as `research graph` gives them", (
        "nothing",
        "trial_counts (research_trials, all_purpose_trials, sweep_variants, trials_with_sweeps, "
        "as `research graph` gives them; null before the line's "
        "first research trial), ledger_commit"), LEDGER,
         option("--line", required=True, help="research line name"), AT,
         epilog="They cover the whole ledger's trials on the line's contracts (a closed line's: up to its closing), so they "
                "move with trials the rest of the graph never reads. Lets the IDE keep a graph it holds and still show them. Writes nothing."),
    command(research_multiple_testing, "research", "multiple-testing",
            "a line's multiple-testing reading and its runs' deflated Sharpe ranges, as `research status` gives them", (
        "nothing",
        "ledger_commit; multiple_testing (as `research status`; null before the line's first research trial); "
        "deflated_sharpe (by trial ID, each of the line's passed research runs with economic evidence: "
        "{effective_trials, trials_with_sweeps, development_passes (the closing rule's development gate: "
        "effective_trials at least 0.5; null, undecided, when it cannot be computed)}, null before the line's first "
        "research trial)"), LEDGER,
         option("--line", required=True, help="research line name"), AT,
         epilog="Without the comparison table and the market read behind it: lets the IDE show them beside a run. "
                "Writes nothing."),
    command(research_graph, "research", "graph", "the line as a research-graph@4 document, read from the ledger only", (
        "nothing",
        "format (research-graph@4), source, scope {ledger_commit, start, end}, line (with gates [{code, message}], "
        "of the gates `research state` reads those the ledger alone decides), candidates [{id, parent, "
        "source, trials, comparison, reviews, status, ...}], events, gaps; large (every candidate's source); a "
        "comparison another refusal blocks is null, but an unreachable market is refused"),
         LEDGER, option("--line", help="research line name (default: the only open line; needed when several "
                                       "are open)"),
         option("--since", help="ledger commit where the scope under study starts"),
         option("--workers", type=_count, default=min(8, os.cpu_count() or 1),
                help="processes computing the comparisons (default: 8 or the CPU count if fewer; 1 runs "
                     "them in this process); the graph is the same"),
         option("--without-comparisons", action="store_true",
                help="leave every version's comparison null and skip their bootstraps; the rest of the graph "
                     "is the same (`research comparison` gives one version's)"),
         option("--without-counts", action="store_true",
                help="leave the line's trial_counts null and skip reading them, with their refusals; the rest "
                     "of the graph is the same"),
         option("--holdout", action="store_true",
                help="draw the closing history test's runs too, which tell the holdout: for the IDE; a session that "
                     "read them designs or researches no line whose holdout starts before they end (default: withheld, "
                     "a gap says so)"),
         AT,
         epilog="Composes the product's readers and adds no rule, so one ledger commit gives one graph; --since "
                "marks where the scope under study starts. Render and compare it with ide/ide.py. Writes nothing."),
    command(research_comparison, "research", "comparison", "one version's comparison, as `research graph` gives it", (
        "nothing",
        "comparison: the object `research graph` gives that version, or null when it has none or another refusal "
        "blocks it; an unreachable market is refused"),
         LEDGER, option("--registration", type=int, required=True, help="the research registration ID"),
         option("--trial-id", type=int, required=True, help="the registered run"), AT,
         epilog="Names the version by its registration and its last research run. Writes nothing."),
    command(source_review, "source", "review", "record an independent source review of a precheck", (
        "one source_review row (the verdict, items and reviewer); the same content again is a replay",
        "review_id, candidate, source_sha256, image_digest, precheck_trial, verdict, ledger_commit, replayed"), LEDGER, CANDIDATE,
         option("--runtime", required=True, help=RUNTIME_HELP + "; the precheck's image"),
         option("--trial-id", required=True, type=int,
                help="the precheck trial reviewed: a precheck of this source on this image, with its capture"),
         option("--brief-code", help="the code stated in the brief.md the product wrote for this review, which the "
                "reviewer reads (`send_to_reviewer`); required unless the precheck did not complete cleanly"),
         option("--verdict", required=True, choices=("passed", "failed"),
                help="passed (only when every item passed, on a precheck that completed cleanly) or failed"),
         option("--items", required=True,
                help="JSON file with api, causal, activity and readiness, each {status: passed|failed|unresolved, "
                     "note}, and no trial_id or verdict"),
         option("--reviewer", required=True, help="the reviewer's name, not the author's"),
         epilog="Records the review in the ledger. A failed review removes economic evidence from every run of the "
                "same source and image, including runs sealed before it; their reports then give the reason instead "
                "of measures."),
]
