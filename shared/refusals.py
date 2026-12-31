"""The refusal catalogue (`CATALOGUE`): the repair commands of each refusal code, one code per condition.

The repairs are the commands that supply what is missing; none is a way around a check; the raise site's
message says what was refused. Every code a product package raises is listed here; a test walks the literal
codes of the product packages' raise sites. Not refusals, so not listed: the HTTP error codes a service makes
itself, such as the running ledger page's CONNECT_FAILED, `paper serve`'s PAPER_FAILED, PAPER_UNAVAILABLE, PAPER_UPGRADING (deploy/paper_host.py sends it too),
FORBIDDEN and NOT_FOUND, and the codes the IDE's gateway (ide/research_graph) and page (ide/web) make for themselves,
such as AUTH_REQUIRED, SETUP_UNAVAILABLE, LIVE_RESPONSE_UNKNOWN and LIVE_UNAVAILABLE. Nor the LiveRefusal codes live/
raises (LIVE_CONFIG, LIVE_ACCOUNT_RESPONSE, ...): engine/live_errors.REFUSALS lists them. Each code listed is one a
product package can refuse with: a test walks both ways.
"""

from __future__ import annotations

from shared.errors import Refusal, WriteStatus


_RERUN = "Rerun the same command; writes are idempotent by operation ID."

CATALOGUE: dict[str, tuple[str, ...]] = {
    "REPLICA_REQUIRED": ("Use the separate research mirror; keep the active research ledger unchanged.",),
    "REPLICA_BUSY": ("Wait for the current sync and read its result.",),
    "REPLICA_INVALID": ("Keep the displayed commit; inspect the published commit with its matching product version.",),
    "REPLICA_SYNC_FAILED": ("Keep the displayed commit, check origin connectivity and retry sync; never reset or force it.",),
    # Connections and service (ledger/db.py)
    "LINE_NOT_FETCHED": ("Name a line `expected` lists. A ledger kept on this computer has no archive branches; one "
                         "with a DoltHub copy has those its service fetched once DoltHub answered (its log says "
                         "which).",),
    "LEDGER_UNKNOWN": ("The profiles are the .json files in the profile directory (`~/.local/share/trade/ledgers`, or "
                       "`TRADE_LEDGER_HOME`). Make a ledger with `ledger init`, or start the compose service "
                       "(`deploy/README.md`); make a market with `market init`.",),
    "LEDGER_WRITE_OUTSIDE_IMAGE": ("Research writes the active ledger through the Atelier research tools, which run in "
                                   "the service image. To try a change from a checkout, make a ledger with `ledger temp`.",),
    "LEDGER_KIND": ("Pass a profile holding what the message names: Paper to a `paper` command's --ledger, a market to "
                    "--market, else a research ledger (`ledger sql` too). A Paper database is never active.",),
    "LEDGER_UNAVAILABLE": ("When the message says the service did not answer, it is running and starting it again "
                           "does not help. When it says the connection was tried for a minute or longer, the command already "
                           "waited the minute or two in which a stall from a long write clears by itself; otherwise "
                           "rerun the same command once after a minute or two. If it still does not answer, check "
                           "the host with `docker ps` (one that does not return means Docker itself is hung) and ask "
                           "the user to restart the ledger service (`docker compose -p atelier restart ledger`) or Docker, "
                           "saying that a restart rolls back a write in progress; then rerun the same command.",
                           "Otherwise start it with `ledger service start`, then rerun the same command."),
    "LEDGER_PERMISSION": ("Write only through the declared commands; they use the writer account.",),
    "SCHEMA_MISMATCH": ("Use the product version that matches the ledger's schema generation (README); never "
                        "rebuild or rewrite a ledger to pass this check.",),
    "INVALID_NAME": ("Use letters, digits, hyphens and underscores, and kind active, isolated or temporary.",),
    "PROFILE_EXISTS": ("Choose another profile name; an existing profile file is never replaced.",),
    "LEDGER_EXISTS": ("Choose another database name, or kind isolated or temporary when the active ledger exists; "
                      "existing ledgers are never replaced.",),
    "MARKET_EXISTS": ("Choose an empty directory, or kind isolated or temporary when the active market exists; "
                      "existing markets are never replaced.",),
    "ISOLATION_BREACH": ("Give an isolated ledger its own database name; keep the active service and backup "
                         "outside Git and temporary directories.",),
    "DOLT_BINARY": ("Set RESEARCH_DOLT_BINARY to a Dolt 2.7.2 executable "
                    "(https://github.com/dolthub/dolt/releases/tag/v2.7.2); another version is refused.",),
    "LEDGER_START": ("Inspect the service log printed on standard error, then rerun `ledger init`.",),
    "INVALID_REF": ("Pass a commit hash or branch name.",),
    "UNKNOWN_REF": ("List commits with `ledger sql \"SELECT * FROM dolt_log\"` and pass one of them.",),
    # The write protocol
    "READ_ONLY_CONNECTION": ("Run the declared write command; it opens the writer connection.",),
    "DIRTY_WORKING_SET": ("Have the ledger administrator inspect `dolt_status`; never commit them under another "
                          "operation.",),
    "CONCURRENT_WRITE": ("Reread the ledger, check the record still makes sense, then rerun the same command; it "
                         "is idempotent. A `replay` command may have left its --output directory: on PATH_EXISTS, "
                         "rerun with a new path.",),
    "DOLT_SQL_ERROR": ("If the message names a value the column refuses (a judgment body holds at most 65,535 "
                       "bytes), fix the input; `ledger sql \"DESCRIBE <table>\"` lists the columns. If it says no space is left, the ledger refuses every write until "
                       "the operator frees disk space and then restarts its service; freeing space alone does not help "
                       "(docs/operator/troubleshooting.md). Otherwise: " + _RERUN,),
    "SQL_STATEMENT_FAILED": ("Fix the statement and rerun; list tables with `ledger sql \"SHOW TABLES\"` and columns "
                             "with `ledger sql \"DESCRIBE <table>\"`.",),
    # Paths
    "NOT_TEMPORARY_PATH": ("Pass a new directory under /tmp (or the platform temporary directory), with no comma, "
                           "double quote or line break in its path.",),
    "PATH_EXISTS": ("Pass a path that does not exist yet.",),
    # Evidence
    "INVALID_BUNDLE_NAME": ("Rename the bundle within the allowed characters and length.",),
    "RESERVED_BUNDLE": ("Write those through their commands (replays, `market lifecycle`, a registration's sources); "
                        "name your own evidence otherwise, for example correction-*.",),
    "INVALID_EVIDENCE_PATH": ("Copy the files into a plain directory without links or duplicate names.",),
    "EMPTY_EVIDENCE": ("Remove empty files and pass at least one nonempty file.",),
    "MEDIA_NOT_KEPT": ("Keep media and the complete transcript in the local bundle; store the video's identity, hashes "
                       "and the quoted excerpts, as claims.json or text.",),
    "EVIDENCE_TOO_LARGE": ("Store a derived, smaller file instead of the original.",),
    "BUNDLE_EXISTS": ("Use a new bundle name (for a registration's source, rename its file); to correct a bundle, add a "
                      "correction-* bundle naming it.",),
    "UNKNOWN_BUNDLE": ("List bundles with `ledger sql \"SELECT bundle FROM evidence_bundle\"`.",),
    "LEDGER_CORRUPT": ("Report it with the bundle or candidate named; run `ledger review` and restore from the "
                       "backup with the administrator.",),
    # Candidates
    "SOURCE_SIZE": ("Publish one complete, nonempty UTF-8 strategy file within the limit.",),
    "ENTRY_CLASS_INVALID": ("Pass the name of the strategy's top-level class.",),
    "SOURCE_SYNTAX": ("Fix the syntax or encoding in the working copy, then publish again.",),
    "ENTRY_CLASS_NOT_UNIQUE": ("Define the entry class once at module top level.",),
    "DUTY_HEADER_INVALID": ("Write the module docstring's 27 duty lines from the header template `candidate new` "
                            "writes (strategy-header.md): `ID title: stance | reason | source label`, the stance "
                            "adopted, default or not applicable, E1, E4, F5 and H2 never not applicable.",),
    "INVALID_ID": ("Choose a strategy ID within the allowed characters and length.",),
    "NOTE_INVALID": ("Write a nonempty note of at most 2000 characters.",),
    "LINEAGE_INCOMPLETE": ("Give both --parent and --difference, or neither for a root.",),
    "BAD_REF": ("Write the reference as strategy_id@N.",),
    "UNKNOWN_CANDIDATE": ("List candidates with `candidate list`.",),
    "SOURCE_EXISTS": ("Use the existing candidate named in the message, or change the source.",),
    # Research lines
    "START_NOT_FOUND": ("Publish the start with `candidate publish`, then select the line again.",),
    "WINDOW_INVALID": ("Pass a window whose start precedes its end (and, for a replay, a whole-minute warm-up "
                       "start no later than the trading start).",),
    "WINDOW_OUTSIDE_DEVELOPMENT": ("Trade inside that period; the holdout, the history before the period and the "
                                   "forward segment are replayed only when a line closes.",),
    "PRECHECK_WINDOW_TOO_LONG": ("Precheck on a window of at most 7 trading days on which the change's order path "
                                 "runs; the full window belongs to the registered replay.",),
    "LINE_HISTORY_SHORT": ("Start the line from instruments the market has covered for at least three years before "
                           "the last quarter end, or from the pool.",),
    "LINE_CONFLICT": ("Name the direction more precisely with another `--slug`, then select again.",),
    "LINE_SLUG_INVALID": ("Name the line's direction in that form.",),
    "LINE_AMBIGUOUS": ("Name the line with --line (one of `research state` open_lines).",),
    "HISTORY_MARKET_DAY_EARLY": ("Run `line history` at the line's own market day or later; without --market-day "
                                 "it runs at the line's own.",),
    "HISTORY_IMAGE_FIXED": ("Run `line history` without --runtime: it resumes on the image the test moved to.",),
    "HISTORY_IMAGE_UNNEEDED": ("Run `line history` without --runtime: each candidate replays on its own image.",),
    "HISTORY_RUNNING": ("Wait for the line's running `line history` and read its result; a later call resumes what "
                        "it leaves.",),
    "HISTORY_INCOMPLETE": ("Run `line history` for the line (it resumes where it stopped), then close again; only a "
                           "candidate whose own holdout has its reading and fails needs no other segment.",),
    "LINE_CLOSED": ("Read its summary (`research state --line LINE --full`, or line_close with `ledger sql`); leave it as it is.",),
    "CLOSING_COMMIT_MISSING": ("Restore the ledger with its whole history, from its backup or DoltHub, with the "
                               "administrator: a closed line is judged on the trials at its closing commit.",),
    "LINE_SUMMARY_INVALID": ("Shorten the summary to the line's directions, results, failures and lessons, then "
                             "close again.",),
    "LINE_UNKNOWN": ("Name an existing line (`line list`), or omit --line to use the only open line; select a line "
                     "with `line select`.",),
    "LINE_ENDED": ("Work on an open line (`research state` lists open_lines) or select one (`line select`); one closing, not "
                   "yet closed, ends with `line history` (it resumes), then `line close`.",),
    # Trials
    "BINDING_NOT_ALLOWED": ("Run explorations and prechecks without a registration.",),
    "BINDING_REQUIRED": ("Register first (`registration add`), then replay.",),
    "SOURCE_NOT_PUBLISHED": ("Publish it with `candidate publish`, then replay.",),
    "RUNTIME_NOT_PINNED": ("Resolve the runtime image by digest and inspect it, then replay.",),
    "TRIAL_INPUT_INCOMPLETE": ("Export the market inputs for the window again, then replay.",),
    "TRIAL_NOT_FOUND": ("List trials with `ledger sql` on the `trial` table.",),
    "EXECUTION_IDENTITY": ("Replay through `replay run`, `replay precheck` or `replay explore`, which write both "
                           "together.",),
    "SOURCE_MISMATCH": ("Replay a source of the registered grid (or the registered candidate), or register "
                        "again.",),
    "LINEAGE_MISMATCH": ("Register only candidates published from the parent with one and the same "
                         "--difference.",),
    "EXECUTION_MISMATCH": ("Replay with the registered execution identity, or register again.",),
    "SOURCE_PRECHECK_REQUIRED": ("Run `replay precheck` and record `source review` for the source.",
                                 "For `line select`, a precheck of the start that completed cleanly is enough.",),
    "SOURCE_PRECHECK_FAILED": ("Fix a defect of the source, publish it and precheck it again.",
                               "When the review failed only on activity and its completed precheck sealed no fill and "
                               "no position, precheck the same source where its order paths run and cite that "
                               "precheck's passed review.",
                               "When the review failed only because activity is unresolved and its precheck sealed a "
                               "fill or a position, precheck the same source once more, at most 7 trading days on "
                               "contracts it registers, one of the first one's among them, with the same image, configuration "
                               "and market day, where the order paths the first left out run; write its review with "
                               "`replay report --review --first-precheck` and cite that review once passed. When that one "
                               "failed too, or the source already had a second traded precheck on any contract, drop the source: no third makes it "
                               "registrable on those contracts."),
    "GRID_ALREADY_ATTEMPTED": ("Register a new grid point; consumed attempts stay counted. One that was interrupted or is "
                               "invalid is tried again by a new registration naming its own in `retry_of`.",),
    # Execution captures (ledger/execution.py)
    "EXECUTION_START_MISSING": ("Replay through `replay run`, `replay precheck` or `replay explore`, which write the "
                                "trial and its start receipt before the container starts.",),
    "EXECUTION_CAPTURE_LIMIT": ("Rerun with a shorter window or fewer instruments.",),
    # Coverage at ingest (ledger/coverage.py)
    "CAPTURE_INCOMPLETE": ("The run cannot be stored from this trial; replay the grid point again under a "
                           "retry registration.",),
    "COVERAGE_RECEIPT_INVALID": ("Export the market inputs again and replay through the product entry.",),
    "COVERAGE_MISMATCH": ("Replay with the inputs the receipt names; report the runner if it read others.",),
    # Runs (ledger/trials.py, ledger/metrics.py, ledger/native_reports.py, ledger/sealed_runs.py)
    "TRIAL_PURPOSE_INVALID": ("Read the exploration or precheck from its directory; register to store a run.",),
    "TRIAL_ALREADY_REPLAYED": ("Pass an --output no earlier replay used, also when the earlier directory is deleted: "
                               "the path is part of what makes a replay a new trial.",),
    "RUN_ALREADY_INGESTED": ("Read it with `replay report --trial-id N`; a trial is stored once.",),
    "UNKNOWN_RUN": ("List runs with `research runs`, or with `ledger sql` on the `run` table.",),
    "REPORT_UNREADABLE": ("Replay again into a new directory with the runner of the runtime contract; reports are never "
                          "repaired.",),
    # Replays (replay/)
    "TRADE_TICKS_NEED_QUOTES": ("Add --execution quotes with its margin rates, or drop --trade-ticks.",),
    "RUNNER_OPTION_RESERVED": ("Pass only the window and the instrument scope; the entry adds the rest.",),
    "RUNTIME_NOT_CI_BUILT": ("Use a runtime image CI built from a pushed branch or main "
                             "(`--runtime ghcr.io/qoeop/trade-runtime:main`).",),
    "RUNTIME_CONTRACT_MISMATCH": ("Replay on a runtime image this release built; a contract change starts a new "
                                  "ledger.",),
    "REGISTRATION_REQUIRED": ("Pass the research registration with --registration <id>.",),
    "REPRODUCTION_IMAGE_DIFFERS": ("Reproduce it without --image, or precheck the source again on the new image.",),
    "REPRODUCTION_CONFIG_DIFFERS": ("The run cannot move to this image: keep it as history on the image it reached; "
                                    "a line that needs it there restarts under the new identity.",),
    "TRIAL_NOT_FINGERPRINTED": ("The trial cannot be reproduced. A run: read its failure_reasons with `ledger sql` on "
                                "the `run` table and register the repaired source with retry_of naming its "
                                "registration. A precheck: precheck the source again.",),
    "REPRODUCTION_MISMATCH": ("Diagnose the kept directory; reproduce the run (replay.reproduce) and read native detail with "
                              "the directory and the trial ID it returned.",),
    # Judgments
    "COMMIT_NOT_ANCESTOR": ("Pass the commit you read, as shown by `research state`.",),
    "COMMIT_BEFORE_LINE": ("Read the ledger after the line was selected and pass that commit.",),
    "SUBJECT_UNKNOWN": ("Reference existing records only; list candidates with `candidate list`, trials and "
                        "registrations with `ledger sql`.",),
    "SUBJECT_ROLE_MISMATCH": ("Give a candidate role recommended, parent, control or about, and a trial or "
                              "registration about; or omit it: on a recommendation naming no recommended "
                              "subject the one candidate without a role is then recommended (with several, name it), "
                              "any other subject about.",),
    "SUPERSEDES_INVALID": ("Supersede the current judgment of the same kind on the same line.",),
    "SEARCH_EXPOSURE_VARIANTS_MISSING": ("Give a search_exposure --variants K, K the number of rule or parameter "
                                         "variants the view assessed against the line's data without a replay "
                                         "(research-round feedback.md); 0 only when it touches no variant. No "
                                         "other kind takes --variants.",),
    "DECISION_OPENING_INVALID": ("Give the priority judgment that records a decision made for the user --decision "
                                 "approach_change or line_decision (research-round feedback.md, research-start); "
                                 "no other kind takes it. Reword a first line that records no such decision.",),
    "OP_ID_CONFLICT": ("Use a new operation ID, or omit it.",),
    "NO_LAST_REPLAY": ("Name the contracts (--symbols or --universe pool), or replay the candidate in research first.",),
    # Registration (registration/register.py)
    "REGISTRATION_INVALID": ("Fix the field the message names (its description is quoted), then run "
                             "`registration add` again.",),
    "RUNNER_REFUSED": ("Nothing was registered; the code in the message is the runner's own. For months the market lacks, read "
                       "`market coverage` of the contracts named and import them (`market import-metrics`, `import-trades`, "
                       "`import-klines`, or `market follow`), then register again; or register without those contracts, or a "
                       "source and runner arguments that do not need that data.",),
    "SOURCES_REQUIRED": ("Pass the originals with `registration add --source`, or add them with `evidence add` "
                         "and cite their bundle names.",),
    "RESEARCH_LINE_REQUIRED": ("Select a research line with `line select`, then register.",),
    "WINDOW_MISMATCH": ("Register the research line's window exactly (read it with `research state`).",),
    "SOURCE_ALREADY_EXPOSED": ("Preserve the exposure record. Use retry_of only for an earlier registration that "
                               "actually consumed this source; such a rebuild on another image cites a new precheck on "
                               "that image. Without retry_of only the cited precheck is exempt, with the same run on "
                               "an earlier image, once per image, and a first precheck whose review had failed on "
                               "activity alone before the next one ran, when the source had no other traded precheck, "
                               "on any contract. When one precheck alone sealed a result on these contracts and the "
                               "image changed since, precheck again on the new image with the same contracts, window "
                               "and market day, and cite its passed review. Otherwise drop the source: no later "
                               "precheck makes it registrable on these contracts. Register a new source for a new "
                               "research hypothesis, never to get past this refusal; a copy with other comments or "
                               "layout is the same source.",),
    "DUTY_HEADER_MISMATCH": ("Change the header lines of the duties the one change touches, the same lines in every "
                             "grid candidate. When a line changed whose own rule the change does not touch, publish "
                             "the source again with that line byte for byte as in the parent.",),
    "PREDICTION_INVALID": ("Write at least one prediction on a catalogue slice and measure (or an empty slice with a "
                           "reason), each naming a duty A1 to I2.",),
    "INTERPRETATION_REQUIRED": ("Add an interpretation with `judgment add --kind interpretation` about the trials "
                                "the message lists.",),
    "REVIEW_DUE": ("Run `research status` and read its `comparison` table.",
                   "Write a `recommendation` judgment naming the recommended candidate (`judgment add --kind "
                   "recommendation --based-on COMMIT`; when it stands, one sentence citing the last full "
                   "recommendation is enough; on a line with no recommendation, while none can be recommended, one "
                   "with no candidate subject), "
                   "and a `priority` judgment for the next steps; the recommendation clears the stop."),
    # Comparability (registration/comparability.py)
    "RUN_NOT_PASSED": ("Choose a passed research run as the control; for a reproduction, the trial it reproduced.",),
    "COMPARABILITY_MISMATCH": ("Choose a comparable control. One with the same contracts, window, market day and "
                               "configuration moves to a new image with `replay reproduce --trial-id TRIAL_ID --image "
                               "IMAGE --output DIR` (exactly the command the message gives, when it gives one); replay any "
                               "other under the new execution identity first.",),
    "IDENTITY_MALFORMED": ("Replay through the product entry points, which record complete identities.",),
    "ECONOMIC_EVIDENCE_UNAVAILABLE": ("Choose a control with economic evidence, or diagnose and fix the run "
                                      "first.",),
    # Inputs (registration/inputs.py)
    "SYMBOL_SELECTION_INVALID": ("Pass {\"universe\": true} or {\"symbols\": [...]} without repeats.",),
    "UNIVERSE_EMPTY": ("Pin a market day whose universe covers the window, or choose another window.",),
    "EXPORT_TIMEFRAME": ("Export the market inputs again with the product entry point.",),
    "EXPORT_CONTENT_INVALID": ("Export the market inputs again into a new directory.",),
    "LIFECYCLE_INPUT": ("Write the lifecycle bundle for this market day again with the market command; a stored run "
                        "bound to another day's bundle replays at that market day (`line history` without "
                        "--market-day), or at a later one whose bundle cites every notice of the run's.",
                        "With no earlier lifecycle bundle in this ledger, give as --notice-code the codes of the "
                        "binance-<code>.json files of an earlier line's newest one (`ledger sql --line v0.8` for v0.8), "
                        "then each remaining contract's official Binance notice code.",
                        "A contract exchangeInfo shows delisted: give the code of the official Binance notice that states "
                        "its delisting time (a spot delisting of its coin may).",),
    # Prechecks and source reviews (registration/precheck.py)
    "REVIEW_INVALID": ("Write only the four items api, causal, activity and readiness to the --items file, each "
                       "{status, note}; pass trial_id as --trial-id and verdict as --verdict.",),
    "REVIEW_BRIEF_UNREAD": ("Read the brief.md that `send_to_reviewer` names in the answer of `replay precheck`, or of "
                            "`replay report --review` with the precheck's --trial-id and --directory; review again by "
                            "it alone, whatever another brief said, and pass the code it states.",
                            "When the precheck's directory is lost, make it again with `replay reproduce` and give "
                            "`replay report --review` its --reproduction directory and --reproduction-trial."),
    "PRECHECK_CAPTURE_MISSING": ("Run `replay precheck` for the source and review that trial.",),
    # The closing history test's verdict (report/history.py), required by Live
    "CANDIDATE_FALSIFIED": ("Pick another candidate that its line's closing history test passed "
                            "(`research history --holdout`); a falsified candidate takes no Live run.",),
    "HISTORY_UNDECIDED": ("Supply what the message names: `line history` for the candidate's open line (it resumes "
                          "where it stopped) or the economic evidence of its research run; then "
                          "read `research history --holdout` and pick a candidate it decided. A candidate without a passed "
                          "research run before its line's first history trial is no participant: no test decides it, nor does a line "
                          "opened before the closing rule of 2026-12-20 (its verdicts are re-read for display only).",),
    "RETRY_NOT_ALLOWED": ("Retry only attempts whose replay was captured without a run, invalid or without "
                          "economic evidence. For a research runtime rebuild, keep the declarations, source grid, "
                          "configuration and inputs fixed, cite new matching reviews and rebuild the equivalent "
                          "control first. A poor result is no reason to retry.",),
    "REGISTRATION_UNKNOWN": ("List registrations with `ledger sql` on the `research_registration` table.",),
    "SOURCE_UNKNOWN": ("Run the product from a `git clone` of it or from its product image, not from a downloaded archive.",),
    "RUNTIME_NOT_MAIN": ("Merge first, then rerun with the main runtime image.",),
    # The service image (runtime/pairing.py)
    "RUNTIME_UNPAIRED": ("Upgrade to a release whose service image pairs a replay runtime (CI's main build writes it); "
                         "research from this image waits for one.",),
    "IMAGE_NOT_RECORDED": ("Name an image_ref a trial or registration recorded (`ledger sql \"SELECT DISTINCT image_ref "
                           "FROM trial\"`) or the paired runtime's.",),
    "RUNTIME_NOT_PAIRED": ("In the service image new research runs on the replay runtime this release pairs with: "
                           "rerun without --runtime (a reproduction: without --image, on the run's own image, or "
                           "with --image naming the pair). A registration whose prechecks ran on another runtime "
                           "needs prechecks on the pair; a registered line's runs and history keep its own image.",),
    "RUNTIME_NOT_EXECUTION": ("Pass the execution image (`ghcr.io/qoeop/trade-runtime:exec-main` or one of its "
                              "digests); the replay image holds no Paper or Live code.",),
    # Export and backup (ledger/admin.py)
    "EXPORT_PATH_INVALID": ("Declare a backup directory outside the service directory and any checkout, new or "
                            "holding this ledger's `backup`, on a mounted volume this user can write. A directory "
                            "holding `backup.partial` and no `backup` is a first backup that was interrupted: check that nothing else is in it, then the operator "
                            "may move or delete it and the export be rerun.",),
    "DOLT_BACKUP": ("Check the backup directory and the service, then rerun the export.",),
    "BACKUP_DIVERGED": ("Run `ledger review` and report the finding; a backup is replaced "
                        "only with the user's authority.",),
    # Publication (ledger/publish.py)
    "REMOTE_UNSET": ("Name its DoltHub repository once with `ledger publish --remote URL`.",
                     "A ledger kept on this computer (`--research-origin=local`) has none until the user chooses to "
                     "publish it: everything it records then becomes public for good, so only the user names one.",),
    "REMOTE_INVALID": ("Pass https://doltremoteapi.dolthub.com/<owner>/<repository>.",),
    "REMOTE_MISMATCH": ("Publish without --remote, or report it: changing the public copy needs the user's "
                        "authority.",),
    "PUBLISH_FORBIDDEN": ("Publish the active database, or give a file:// remote for an isolated one.",),
    "DOLTHUB_CREDENTIALS": ("Ask the user to run `dolt login`, then rerun the same command; a service compose runs reads the key from "
                            "`TRADE_DOLTHUB` (default `$TRADE_DATA/dolthub`), a copy of that `~/.dolt`, or on its first "
                            "start makes one in that empty directory and shows it on the IDE's page.",),
    "PUBLISH_REJECTED": ("Report it to the user: the public copy was changed elsewhere, and replacing it needs the "
                         "user's authority.",),
    "PUBLISH_FAILED": ("Check the network, the DoltHub key, that the repository exists and that the key's account can write "
                       "to it, then run `ledger publish`; a first `--remote` that fails is not kept, so name the "
                       "repository again.",
                       "When the message says the service started before its key was installed, restart the service "
                       "(`docker compose -p atelier restart ledger` under compose; otherwise `ledger service stop`, then "
                       "`ledger service start`) first."),
    # Reports (report/)
    "MARKET_RETURNS_UNAVAILABLE": ("When the message names MARKET_DAY_UNRESOLVED, the run's market day is not in the active "
                                   "market: its market measures cannot be read here and stay "
                                   "empty.",
                                   "Otherwise make the market profile available (read only), then read the "
                                   "report again."),
    "DIRECTORY_NOT_FOUND": ("Pass the output directory of an exploration or precheck.",),
    "NATIVE_SUMMARY_MISSING": ("Pass a directory the runner finished writing; a failed runner leaves its reason in "
                               "the capture.",),
    "RUN_NOT_IN_GRID": ("Compare the run under the registration whose grid point produced it.",),
    "COMPARISON_UNAVAILABLE": ("Use runs whose daily series reconcile and a window of at least two blocks; the series "
                               "are never repaired.",),
    "CLOCK_MISMATCH": ("Compare runs of the same trading window; days are never filled or resampled.",),
    # Replay stage containers (replay/seams.py, runtime.container_command)
    "STAGE_MEMORY_LIMIT": ("Reduce what the run holds in memory (a shorter window, fewer contracts or orders), or "
                           "report the stage and its measured peak so the limit can be retuned.",),
    "REPLAY_TIMEOUT": ("Rerun with a longer --timeout-seconds or a shorter interval.",),
    # Worker processes of an export, a halts scan or a research graph (shared/pools.py)
    "WORKERS_LOST": ("When the message names the process limit, memory is not short: rerun the same command once "
                     "another task has finished (task_status lists them), at most twice, then report the message.",
                     "When it names the memory limit, rerun it once no other task runs; if it fails again, give a "
                     "shorter window or fewer contracts, or ask the user to raise the service's memory "
                     "(TRADE_MCP_MEMORY).",
                     "When it names neither, rerun it once; if it fails again, report the message."),
    # Live's daily comparison held at each day's cut (replay/held.py): the next comparison replays from the start
    "HELD_REPLAY_FAILED": ("Read the message's Docker error; the next comparison starts the segment's held replay "
                           "again.",),
    "HELD_REPLAY_DIVERGED": ("Report the message: the held replay and the replay from the start disagree, an engine "
                             "defect (#5082); the next comparison replays the segment from its start again.",),
    # Runtime (runtime/image.py)
    "RUNTIME_UNAVAILABLE": ("Check the image reference and the container runtime, then rerun. A pull that never "
                            "finishes is often a Docker credential helper (credsStore or credHelpers in "
                            "~/.docker/config.json) that never answers; the public runtime image pulls "
                            "anonymously without it.",),
    "SOURCE_REFUSED": ("Correct what the message names in the source. A published candidate is corrected as a new "
                       "revision (`candidate publish`); use that one.",),
    "RUNTIME_PROBE_INVALID": ("Use a runtime image built by CI for a supported runtime contract.",),
    "RUNTIME_IDENTITY_INVALID": ("Resolve the image with `--runtime <image>:<tag>` or `<image>@sha256:<digest>`; "
                                 "never write an identity by hand.",),
    "RUNTIME_UNSUPPORTED": ("Use a CI image of a contract runtime.layout declares (`--runtime "
                            "ghcr.io/qoeop/trade-runtime:main`).",),
    "RUNTIME_DIGEST_AMBIGUOUS": ("Pass the image by digest (`<image>@sha256:<digest>`).",),
    "RUNTIME_MISMATCH": ("Pull the image by digest again; report the image if the probe still disagrees.",),
    # The MCP service (mcp_service/)
    "TOOL_TIMEOUT": ("Before repeating a write, read what it left with the matching read tool.",
                     "Call it again once: a busy machine is the usual cause, so when task_status lists running tasks, "
                     "after one has finished. If it times out again, tell the user.",
                     "Some can be asked for less: `ledger sql` (a narrower query), `market bars` and `market coverage` (a "
                     "shorter period, fewer contracts), `research state` (without --full or --history), `line list` "
                     "(without --full or --readings), source_search (a path).",
                     "A `ledger sql` query stopped here goes on in the ledger's server until it ends by itself (Dolt "
                     "ends one sooner only when the server stops), so never repeat it unchanged: narrow it first.",),
    "TOOL_FAILED": ("Report it to the user with the message; before repeating a write, read what it left with the "
                    "matching read tool (`research state` for a research replay: its unreviewed_trials; `ledger "
                    "sql` on `trial` for another). With an `answer`, the command finished and that is its result; reports "
                    "of a finished replay that did not reach the workspace are made again with `replay reproduce`, not by "
                    "repeating the replay.",),
    "TASK_UNKNOWN": ("The service restarted, which ends its tasks (a running replay is sealed as interrupted, soon "
                     "after the ledger is back), or forgot an old finished task: read what was recorded with "
                     "`research state` (unreviewed_trials holds a research replay without a run) or `ledger sql` on "
                     "`trial`, then submit again if needed; an interrupted research replay needs a new "
                     "registration naming its own in `retry_of`.",),
    "TASK_RUNNING": ("Call task_result again with wait_seconds, which answers as soon as it finishes; task_status "
                     "for its progress.",),
    "TASK_LIMIT": ("Wait for a running task to finish (task_status), then submit again.",),
    "MARKET_IMPORT_UNREADABLE": ("Read it again in a minute; if it stays, restart market-import, which rewrites it each round.",),
    "MARKET_IMPORT_UNSET": ("This deployment runs no market-import service beside this one; import with the `market` "
                            "commands on the command line instead.",),
    "TEMP_LEDGER_LIMIT": ("Stop a temporary ledger no longer needed (ledger_temp_stop), then make the new one.",),
    "TEMP_LEDGER_UNKNOWN": ("Make a new temporary ledger (ledger_temp) and redo on it what this one held: a temporary "
                            "ledger ends, with everything written to it, at its ledger_temp_stop or when the service "
                            "that made it restarts, an upgrade of the services included.",),
    "TASK_CANCELLED": ("Submit the call again if it is still wanted.",),
    "TASK_INTERRUPTED": ("Read what the command recorded before it stopped (`research state`: a research replay, "
                         "sealed as interrupted, is in unreviewed_trials; `ledger sql` on `trial` for another), then submit again if it is still wanted.",),
    # The command line (cli/)
    "USAGE_ERROR": ("Rerun with the declared options, which `expected` lists with its usage; its --help adds the "
                    "contract.",),
    "SOURCE_UNREADABLE": ("Pass the path of the single-file UTF-8 source itself.",),
    "WRITE_VIA_SQL": ("Write only through the declared commands; read with one SELECT.",),
    "PRECHECK_NOT_FOUND": ("Run `replay precheck` for the candidate on the image, then review that trial.",),
    "RUNTIME_UNRESOLVED": ("Pass the image the precheck ran on, by tag or digest.",),
    "BACKUP_TARGET_UNSET": ("Declare a backup directory for the profile when it is made (`ledger init --backup-root`).",),
    "LEDGER_NOT_INITIALIZED": ("Initialize it with `ledger init` (or `ledger temp` for a test ledger).",),
    "SERVICE_START_FAILED": ("Inspect the service log (in the service directory, or `docker compose -p atelier logs ledger`), "
                             "then rerun `ledger service start`.",),
    "BOOTSTRAP_REFUSED": ("Report it to the user with the named file or directory: TRADE_DATA may name the wrong one, "
                          "service.json was lost, or earlier-looks.json is another line's (deploy/README.md, First start).",),
    "BOOTSTRAP_FAILED": ("Inspect `docker compose -p atelier logs ledger`; the repository must exist (Dolt reports a missing one as "
                         "permission denied) and be empty for a new ledger or hold a research ledger; the next start "
                         "bootstraps again.",),
    "SERVICE_CHECK_FAILED": ("Report it to the user with the named item; nothing was changed.",),
    "SERVICE_MANAGED": ("Stop or restart it with `docker compose -p atelier stop ledger` or `docker compose -p atelier restart ledger`.",),
    "LEDGER_BUSY": ("Wait until the Paper runs the message names are stopped and sealed and no command writes, then "
                    "connect again from the IDE's page; nothing was changed.",),
    "BACKUP_LOCATION_INVALID": ("Ask the user for an existing directory they can write on a disk under the directory "
                                "the message names (plug the disk in first); with none shared, the deployment's "
                                "TRADE_BACKUP_MEDIA names it.",),
    "CUTOVER_NOT_LATER": ("Nothing to confirm: a version of this line or an earlier one updates without the user "
                          "(or is refused as older); report the version the link named.",),
    "JUDGMENT_BODY_UNREADABLE": ("Write the judgment text to a UTF-8 file and pass it with --body.",),
    "JUDGMENT_BODY_EMPTY": ("Write the judgment text to the --body file; it holds only blank space now.",),
    # The market directory (market/)
    "MARKET_UNREACHABLE": ("Pass the market profile with --market; create a market directory with `market init`.",),
    "MARKET_DAY_UNRESOLVED": ("Pass head or a market day (YYYY-MM-DD) of the market; `market coverage` without "
                              "--market-day prints the newest as market_day.",
                              "A market that is still empty (MARKET_EMPTY in the message) has no market day: import "
                              "two months with `market import` first (the first has no members).",
                              "A day later than this market holds does not resolve: nothing pinned to it registers, "
                              "replays or is read against this market until the market reaches it."),
    "MONTH_INVALID": ("Import the month after the latest or the month before the earliest, one `market import "
                      "--month YYYY-MM` each.",),
    "MONTH_EXISTS": ("Import the next month or the month before the earliest; a stored month is never rewritten.",),
    "RULE_VERSION_MISMATCH": ("Read the report at a market day of that rule; a new rule needs a new market directory.",),
    "KLINE_INTERVAL_NOT_HELD": ("Import the interval over the months named (`market import-klines --month YYYY-MM "
                                "--intervals <interval>` for each); once the market holds it anywhere, `market follow` "
                                "imports it for every bar month.",),
    "BARS_NOT_HELD": ("Import the month's bars first (`market import --month YYYY-MM`); klines are imported through the "
                      "stored minutes.",),
    "SEQUENCE_GAP": ("Re-download the day (`market import-trades --month YYYY-MM`) after clearing its cached archive; a "
                     "gap the exchange published stays a gap and the month stays unimported.",),
    "UNIVERSE_UNKNOWN": ("Import the month's bars first (`market import --month YYYY-MM`) or name --symbols.",),
    "UNIVERSE_CHANGED": ("Report the month and contracts named; stored months are never rewritten.",),
    "DATA_TESTS_FAILED": ("Report the failed test named; the import stops rather than write inconsistent data.",),
    "CONCURRENT_IMPORT": ("Wait for the running import to finish, then rerun the same command.",),
    # Lock files (shared/locks.py)
    "LOCK_UNSAFE": ("Set TRADE_LOCKS to a directory in the container's own file system or on a named volume, where "
                    "every writer of the lock runs (deploy/compose.yaml sets it for each service that takes one), "
                    "then rerun the same command.",),
    "CHECK_FAILED": ("Report the table, contract and row named; the source or the import code is wrong, the rule "
                     "stays.",),
    "MARKET_EMPTY": ("Import a month with `market import`.",),
    "ARCHIVE_NOT_PUBLISHED": ("Nothing to repair: a bar or quote import takes the daily archives or public REST "
                              "instead; a metrics import with no day published has nothing to import yet, so rerun it "
                              "after the exchange publishes the day.",),
    "CHECKSUM_MISMATCH": ("Rerun the import (the archive is downloaded again); report the archive if it persists.",),
    "SOURCE_CONFLICT": ("Report the contract, price type and time named; the import does not choose between sources.",),
    "SOURCE_SHAPE": ("Rerun the import after the cache is refreshed; report the archive if it persists.",),
    "SOURCE_UNREACHABLE": ("Rerun the same import later; nothing was committed.",),
    "NOTICE_PENDING": ("Run the same command again in a minute: market-import fetches what is named, "
                       "3 s apart, waiting out Binance's rate limits; nothing was written.",),
    "SOURCE_UNKNOWN_SYMBOL": ("Report the contract named; rerun the import once exchangeInfo and the endpoint "
                              "agree.",),
    "PRICE_TYPE_UNKNOWN": ("Stitch LAST or MARK series only.",),
    "SCALE_RANGE": ("Report the contract named; the scale is fixed.",),
    "SCALE_LOSS": ("Report the contract named; only a volume that is a binary-float rendering of a value at the "
                   "scale is rounded on import, and counted in rounded_volumes.",),
    "INCREMENT_TOO_COARSE": ("Report the contract and day named; the quote rule pushes a stale bid one price "
                             "increment below the ask, and the contract's price increment is not below that ask.",),
    "QUOTE_SIZE_UNKNOWN": ("Run with bars execution, or name --symbols without the contract named (a universe "
                           "selection cannot leave it out); a quote's size is its published LOT_SIZE maxQty, never an "
                           "assumed one.",),
    "QUOTE_INEXACT": ("Report the contract named; the inferred quotes and the instrument terms disagree.",),
    "TRADE_INEXACT": ("Report the contract named; the agg_trade table and the instrument terms disagree.",),
    "QUOTES_UNSORTED": ("Report the contract named; the exporter never reorders quotes.",),
    "GRID_MISALIGNED": ("Pass bars read from the market at one market day.",),
    "VOLUME_OVERFLOW": ("Report the contract and timeframe named; derivation never truncates.",),
    "EXCHANGE_INFO_MALFORMED": ("Rerun the import; report the contract if exchangeInfo keeps the shape.",),
    "MONTH_NOT_FIRST_DAY": ("Pass a month start.",),
    "UNIVERSE_EMPTY_AT_DAY": ("Import the next month with `market import`, then pin the new market day.",),
    "UNIVERSE_NOT_COVERING_WINDOW": ("Import the window's months, or end the window within the produced months.",),
    "TERMS_INVALID": ("Report the contract named; terms are stored as the exchange published them.",),
    "PRECISION_NARROWED": ("Export with at least the increment's decimals; precision is only widened.",),
    "UNSUPPORTED_QUOTE": ("Export USDT perpetuals only.",),
    "SYMBOL_SHAPE": ("Export USDT perpetuals by their public names.",),
    "EPISODE_INDEX": ("Number episodes 1, 2, ... in time order.",),
    "EPISODE_SHAPE": ("Report the lifecycle bundle named; write the market day's bundle again with `market lifecycle` "
                      "once fixed.",),
    "SERIES_UNSORTED": ("Report the contract named; the market is inconsistent.",),
    "EXPORT_INEXACT": ("Report the contract named; the exporter never rounds.",),
    "FUNDING_FILE_MISSING": ("Re-import the month named with `market import`; a funding file is never optional.",),
    "FUNDING_RATE_SHAPE": ("Report the contract named; the market is inconsistent.",),
    "INTERVAL_INVALID": ("Pass --start and --end as UTC times on whole minutes, start before end; daily bars take "
                         "whole UTC days of LAST prices.",),
    "EMPTY_SYMBOLS": ("Pass each contract once, as Binance names it, or none to take the universe.",),
    "UNKNOWN_SYMBOL": ("List the market day's contracts with `market coverage` over the universe.",),
    "MARKET_RETURNS_WINDOW": ("Report market measures only for runs with a whole trading day.",),
    # Paper runs (ledger/paper.py, paper/runs.py)
    "PAPER_RECOVERY_UNAVAILABLE": ("Keep the original run and checkpoint for diagnosis. A deliberate new Paper "
                                   "run is a new account, not a recovery.",),
    "PAPER_LIFECYCLE_BUSY": ("Rerun the same command once the other operation ends: a run's stop and seal, or a "
                             "release, holds its lock for a few minutes at most; a comparison of the run for as long "
                             "as its replay.",),
    "PAPER_RUN_UNKNOWN": ("List the runs with `paper list`.",),
    "PAPER_RUN_ACTIVE": ("Stop it with `paper stop --paper-id N`, which also seals it; compare it while it runs with "
                         "`paper compare --preliminary --until YYYY-MM-DDTHH:MM:SSZ`.",),
    "PAPER_MEMORY_FULL": ("Stop a running one with `paper stop --paper-id N`, then start again; a run larger than "
                          "the budget or the host's headroom needs fewer contracts or a larger TRADE_PAPER_MEMORY.",),
    "PAPER_NOT_IN_UNIVERSE": ("Name only current members with --symbols, or take them all with --universe pool.",),
    "PAPER_INSTRUMENT": ("Name contracts that trade on Binance with --symbols, or take every member of the current "
                         "month's universe with --universe pool.",),
    "PAPER_RECOVERY_UNDECLARED": ("Declare `PAPER_RECOVERY = 1` and implement `on_save` and `on_load` (research-round "
                                  "`references/strategy-authoring.md`), then publish it as a new candidate and give "
                                  "it its own research replays before `paper start`.",),
    "PAPER_RECOVERY_UNSUPPORTED": ("Change what the message names, publish it as a new candidate and give it its own "
                                   "research replays (research-round `references/strategy-authoring.md`), then start "
                                   "that one.",),
    "PAPER_RECOVERY_DIVERGES": ("Publish a new candidate whose on_save returns every state its decisions read, shared "
                                "state included, whose on_load sets it back whole, and which acts on shared state only "
                                "from the next bar, since several subscribers of one bar are called in random order "
                                "(research-round `references/strategy-authoring.md`), then start that one.",),
    "PAPER_RECOVERY_UNCHECKED": ("Read the problems: repair the source if the replay refused it, or the market or "
                                 "runtime it names, then start again.",),
    "PAPER_START_FAILED": ("Read the error, repair the runtime or Docker, then start a new run.",),
    # Paper on a remote machine (paper/remote_start.py)
    "EXEC_MACHINE_VERSION": ("Release the same version on this computer and on the machine, then start again.",),
    # Paper and Live comparison (paper/compare.py, live/compare.py)
    "PAPER_COMPARE_EMPTY": ("Compare a run that received at least one bar.",),
    "LIVE_COMPARE_EMPTY": ("Compare a run whose source started and received at least one minute.",),
    "PAPER_REMOTE_UNREAD": ("Compare a sealed run of the remote host again once it answers; a run that changed or "
                            "arrived cut short is read whole again from the start.",),
    "COMPARE_UNCOVERED": ("Import the run's month with `market import --month YYYY-MM` over the market's "
                          "contract scope once its days are archived, then compare at the new market day.",),
}


def refuse(code: str, message: str, *, missing: tuple[str, ...] = (), expected: str | None = None,
           write_status: WriteStatus = "not_written",
           operation_id: str | None = None) -> Refusal:
    """A refusal whose repair commands come from the catalogue (an unknown code is a KeyError)."""
    return Refusal(code, message, missing, write_status, operation_id, expected, CATALOGUE[code])
