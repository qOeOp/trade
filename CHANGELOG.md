# Changelog

The version is `pyproject.toml`'s; `python -m cli.main --version` and the IDE's About name it beside the commit.
A version is what releases to the author's host ([`deploy/remote/README.md`](deploy/remote/README.md)): CI admits
the commit of the highest version tag on `main` to the `deploy-ready` channel the host reads.
A merge only reaches `main-ready`, the staging channel every checked `main` build goes to. Shipping a version is the
user's call each time.

How a version is released, and what it starts, is in [`deploy/remote/README.md`](deploy/remote/README.md#releasing-a-version).

## Unreleased

Each change not yet released is its own file in `changelog.d/`, so pull requests never edit the same
lines here. A pull request that changes behavior or an interface adds one file named after its branch
(`fix/paper-order-list` writes `changelog.d/fix-paper-order-list.md`) holding its list entries; a breaking entry
starts with `- Breaking`, and one that changes Paper names Paper in it: it then ships only on a new line
(`.github/scripts/release-generation.py`).

## 0.8.6 (2026-12-19)

- Breaking — Research (statistic): `multiple_testing`'s `effective_trials`, the lower end of every deflated Sharpe range in `research status` and `research multiple-testing`, is now the effective rank (participation ratio, (Σλ)² / Σλ²) of the line's trial correlation matrix, `research_trials / (1 + (research_trials − 1) · mean_squared_correlation)`, in place of Bailey & López de Prado's `ρ + (1 − ρ)·research_trials`. A line of a few families of near-identical variants now counts about one trial per family instead of nearly all of them, so its deflated Sharpe is less penalized; `research_trials` stays beside it. `mean_correlation` is dropped for `mean_squared_correlation`, each pair's r² adjusted for its n common days (r² − (1 − r²)/(n − 2), so independent trials sharing few days are not read as correlated; a pair needs three common days), so earlier readings do not compare (#5393, owner 2026-12-19).
- Breaking — Ledger: `replay reseal` is removed, and a new research ledger's writer account no longer has UPDATE on `run_reading`: a run's reading is a commitment like every other business table, and `ledger review` reports any changed or removed reading as `ROW_CHANGED` (the `READING_REPLACED_OUTSIDE_RESEAL` finding is gone). A reading made by older metrics code stays; reproduce the run (`replay reproduce`) and read the reproduction with the current code for a new value. The upgrade drops the reseal command and its finding; the ledger and its schema generation are unchanged (`run_reading.op_id`, always NULL, and the inert `run_reading_recomputed` trigger go with the next schema generation). An existing ledger service keeps the old grant until its accounts are made again; `ledger review` reports any use of it. To close it now, the owner can run, as the service's root, `REVOKE UPDATE ON <database>.run_reading FROM '<writer>'@'%'` (#5523, owner 2026-12-19: 「做 #5523」).
- Breaking (code layout): `ledger.run_journal` is now `crosscheck.run_journal`, beside the run comparisons that read it; the ledger package no longer imports the market package. No alias is kept. A run journal's format is unchanged.
- Paper: `POST /api/paper/runs` with a JSON body that is not an object answers `400 USAGE_ERROR` instead of `404`.
- Market: a lifecycle manifest in which two symbols claim one instrument ID is refused (`LIFECYCLE_INPUT`).
- Live: a daily comparison whose trading start has no replayed equity change shows the day's replay and difference as unknown instead of a run total that disagreed with them.
- Research lines: a target given as `true` or `false` is refused (`TARGETS_INVALID`).
- Deploy (feature): a release tick that fails without sending its own notice (a 75-minute timeout, a kill, or a
  failure at the launcher, lock or env file) sends one Telegram notice through `trade-release-failed.service`, the
  tick unit's `OnFailure=`; the tick unit now wants Docker instead of requiring it, so a Docker that does not start
  fails the tick and is noticed. Reinstall the units after this version is routed (`install-release.sh control`).
- Ledger and deploy (messages): each `docker compose` command a refusal or the update gives names the deployment's project (`docker compose -p trade-ide ...`), and the update's ledger start names the current definition and env file, so each works as printed from any directory; an update refused for open Paper runs says to stop them on the Paper page, since a run with no end never ends by itself.
- CI (release-plane): deploy/ and its tests are compiled, and the installed controller's tests run, with Python 3.12, the oldest version deploy/ supports; before, only the runner's newer system Python ran them.
- product-doctor: a worktree a doctor killed inside `git worktree add` (git's own lock on it, its directory gone) and
  the empty `doctor-tree-PID-*` folder of a doctor killed after its removal are now removed by the next doctor, and
  doctors add, sweep and remove their worktrees one at a time under a lock in the repository's git folder.
- IDE (Details): By contract lists the five best contracts after fees with Show more for the rest. Profit and loss lists each side's five largest contracts before fees and sums the rest in one row until Show all; their bars run from one edge to the largest of them, and the gross, costs and net keep their own bridge scale.
- Research: `registration add` reports `closing_warmup`, the segments of the line's closing history test (veto years, control, holdout, forward) each grid candidate's declared `WARMUP` leaves untraded or under 90 days because its history starts before the market's data, read from dates alone before any run (#5437). A warning only; nothing is refused.
- Audit (fix): fills of one position in the same nanosecond are summed before the position is judged, so an entry and its stop filling together no longer refuse a sound run with `REPORT_PAYLOAD_INVALID` when the stop's order ID sorts first; no uncovered interval changes (#5477).
- Paper and Live comparisons: an order that is not reduce-only counts as an entry whatever its tags, for unfilled-entry counts and unbooked funding. Trailing stops differ by their activation price and offset where both sides record them (Paper's journal records neither). An exit that never filled is matched to its position by the run's own clock, without a rescan per exit. A cut inside a minute, or a segment's order that filled after its last bar, no longer adds fills the replay cannot have.
- Deploy (security fix): the Docker API proxy now checks what the engine reads and forwards only what it checked. A pull carries no body; a create's name is one the proxy later lets act, and its restart policy, log settings, mounts and a network's IPAM are forwarded as checked (the engine reads a field's name in any case); the swap limit must equal the memory limit, so the runtime's probe containers set `--memory-swap`; `/tmp` must be nosuid, noexec and sized. It takes effect with this version: compose pins the proxy built from it.
- MCP service: option descriptions read as `--help` prints them (`15%`, not `15%%`), and `replay_report` requires `trial_id`, its only selector.
- IDE chat service: a partial `PUT /api/agent/agents/:id` keeps the models and default model it does not name, and a key shorter than 8 characters is refused.
- IDE Market data: a null WebSocket frame or answer no longer stops `ide/overview`.
- IDE with `--dev-assets`: an unknown path outside `/api/` is a 404, not the page without its token.
- IDE Live: Run in Paper waits, saying why, while a Paper start could only be refused, and Reconcile account… is off, saying why, while the run's process runs or once it ended.
- MCP service: a path more than 64 directories deep in the workspace is refused before any directory is made, a walk holds two descriptors at most, and the parent directories an output makes count against the call's file limit. Tool descriptions state the command's contract once.
- `market bars --output` makes the output's parent directory, as `candidate export` does.
- IDE chat: `research_state` passes `--without-image`, so a read pulls no runtime image.
- Release: the release workflow no longer refuses a second version on one UTC day, and its `emergency` input is gone; the 24-hour watch after each release is unchanged (the owner, 2026-12-19).
- Market (follow): a contract whose minutes stop before its month's end (a delisted contract) is no longer asked again at each restart for klines its minutes never reach; the conflicts a month's klines met are still asked again once per restart.
- IDE: a tooltip on plain text opens from the keyboard as well as the pointer; history line rows show the focus ring; calendar days are signed, open with Space as with Enter and draw their dates at full contrast; the scatter's selected mark keeps 3:1 on white; the History header wraps its controls in a narrow pane and phone tables scroll sideways instead of clipping.
- Docs site: the dark theme's primary buttons draw their text in the page's dark, not white, on the light link blue.
- IDE (Live settings): Save credentials and Remove local copy wait, naming the run, while a run of that environment is still running or unresolved; a refusal such as `LIVE_CREDENTIAL_BUSY` is shown in the dialog, and the typed key and secret stay until Live has answered without refusing.
- IDE (Paper Compare): an equity minute that differs from the replay for no known cause now shows in red with its first minute, even when every order matches; the counts also show the metrics missing, late or unlike the archive and the longer klines that reached the source late.
- Paper: `paper compare` returns `until` on stdout, as its help says; `comparison.json` is put in place whole, and the IDE's comparison view reads an unreadable one as no comparison (it can be run again) instead of refusing it.
- Paper and Live comparisons: a trailing stop's terms now include its offset type, so 100 basis points and a price offset of 100 no longer match. `paper compare` reads a Paper run's trailing-stop terms from its sealed native order events. Where a side has none (a Paper run sealed without native reports, or a running run's `--preliminary --until` comparison), the order shows `trail: unknown`, the pair `trail_unknown`, and the summary counts `trail_unknown`, instead of treating the terms as equal.
- Report (fix): the deflated Sharpe ratio of a strongly negatively autocorrelated series is no longer missing; when `1 + 2 sum rho_k` is not positive, `serial_factor()` takes the Bartlett-weighted sum, and every series with a positive factor keeps exactly its current value (#5521).
- Service image: a main build records the replay runtime it pairs with in `/etc/trade/replay-runtime`, a `trade-runtime@sha256:` reference decided before the build once the replay build of the same replay inputs has published, or empty for none. Release records keep their four fields.
- Report (fix): Lo's adjusted Sharpe (`sharpe_lo`) of a strongly negatively autocorrelated series is no longer missing; when its bracket `q + 2 sum (q - k) rho_k` is not positive, `sharpe_lo()` Bartlett-weights each `rho_k` by `1 - k/(L+1)` as `serial_factor()` does, and every series with a positive bracket keeps exactly its current value. A `by_period.sharpe_lo` prediction on such a run is now held or failed instead of unchecked (#5592).

## 0.8.5 (2026-12-18)

- IDE (History page): each tile shows the annual return over the drawdown; the holdout gets a column per year (`research history` adds each holdout year's return and daily-close drawdown); an invalid tile names its cause (`causes`); the verdict says where a part falls short; each line shows its verdict counts and how many planned segments have run (`progress`); rows sort closest to the targets first.
- IDE (History page): one box answers, per line, whether any participant meets the targets. Each line is a collapsible row with its answer, closest participant, that participant's veto and holdout return and drawdown each against its target, a dot line chart of that participant's segments and the replays; opening it shows the line's table under one head row, its rows in verdict order with no group rows between them, with each veto and holdout reading as a labelled value tinted by whether it holds its target (the gap on hover). The line closest to the targets opens first. Drops the separate overview table, the legend, the "All columns" toggle, the five-row fold, the scatter and the header sort buttons.
- MCP (feature): compose has an `mcp` service, off unless `--profile mcp` is named, that serves the read-only research tools on an internal `mcp` network with the readers' ledger profile; it reaches ledger on a `research` network only the two share. `python -m mcp_service` takes `--ledger` and `--market`, the profiles it gives every command that takes them. On a workstation the ledger joins that network, so the next update recreates it.
- MCP (feature): `python -m mcp_service` serves the read-only research commands as MCP tools over Streamable HTTP, each with its command's own options and its JSON result or refusal; only the service image carries the `mcp` library.
- MCP (feature): the mcp service also serves the writes that need neither Docker nor a product checkout (`line select`, `line targets`, `line close`, `candidate new`, `candidate publish`, `candidate export`, `evidence add`, `evidence export`, `judgment add`), with the research writer's service file the ledger now writes for it (`--researchers`, volume `trade-ledger-researchers`, mounted only by mcp); a file or directory a tool reads or a path it makes must lie in the workspace; a write reads copies the service makes, runs with a private `TMPDIR`, and its output is copied into the workspace afterwards, never through a link or over an existing file; the read-only tools take no path. A tool's description now says what its command writes.
- Research (skill): the code that closes a position whose STOP_LIMIT the price ran past is now a template, `.agents/skills/research-round/templates/passed_stop.py`, which a source with STOP_LIMIT stops copies instead of writing it from the description; the native and loopback tests run that file (#5475).

## 0.8.4 (2026-12-17)

- Breaking — Replay (fix): in bars execution, a limit sent in a minute that traded under four size steps, or stayed flat at the previous close, filled from the liquidity an earlier minute had left, and the audit then refused the whole run (`FILL_ABOVE_BAR_VOLUME`). It now meets only its own minute: the close quarter of a flat one, if sent at its close, and nothing in the thinner one, where it rests until the next bar that trades enough (an IOC or FOK limit is cancelled) (#5317, owner 2026-12-16). Market orders are unchanged. The account contract's `fill_model` reads `MinuteFillModel` in bars execution, so new runs do not compare with earlier ones and the runtime identity changes.
- Breaking: `research history` and `research state` (fix): lines opened in one quarter share their holdout, so both now leave out what tells it unless asked. `research history` gives the veto and control cells and the veto summary, and names the cells left out in `withheld`; `--holdout` adds the holdout and forward cells, the verdicts and the `discount`, as closing a line needs. `research state --line` gives a closed line's `line.summary` only with `--full`, as `line list` does. The IDE's History page still shows everything (#5454).
- Research rounds: at `REVIEW_DUE`, a recommendation whose recommended candidate stands, with no changed candidate overtaking it, may be one sentence (`Unchanged since judgment N:`, why, and any candidate that lost its evidence; N is the last recommendation that is not such a sentence). The `REVIEW_DUE` remedy no longer asks to name every candidate of the table (ceremony audit B2, #5446).
- Ledger: `ledger service run --researchers <dir>` writes, at every start, `<dir>/service.json` holding only the port and the research ledger's writer and reader, so a service that writes research on the user's behalf need not see the service's own `service.json`, Paper's accounts or the administrator. `ledger service run` now refuses two of `--readers`, `--controllers` and `--researchers` that name one directory or one inside the other, since whoever mounts it could read both sets of accounts.
- Research (feature): `line history --runtime IMAGE` moves a line's whole closing history test to an image that corrects the fill defect of #5317, once and for good, when a history run is invalid for it: every segment of every candidate is replayed there, and its configuration may differ from the research run's only in the fill model (owner 2026-12-17). `research history` names that image in `image`. Without `--runtime` nothing changes.
- Paper keeps its fill model and its run records through the replay fill change of #5317 (Nautilus 2.0.0rc7's Sandbox takes built-in fill models only): a limit can still fill there on what an earlier minute left.
- Replay, Paper, Live (fix): a triggered stop that still holds the whole position counts as protection while it fills every minute; a minute without a fill is still a gap (owner 2026-12-17, #5474). Closing over several thin minutes no longer fails a replay's audit (`UNPROTECTED_POSITION`), journals a Paper `protection_gap` or invalidates its seal, or stops a Live run. With several positions on one side of a contract, or a new one opened as the stop closes the old, the audit judges as before.
- Research (skill): a source closes a position when the price has run past its STOP_LIMIT's limit and left the stop open, in Replay, Paper and Live, instead of taking that stop for protection (#5475).
- Live (fix): a `STOP_LIMIT` that triggered but did not fill no longer counts as protection. The Binance adapter keeps such a stop `ACCEPTED`, so a run whose price ran past the limit held its position without protection and without a word; it now ends as `protection_missing` and closes the position 90 seconds after Live learns of the trigger: at once from the user stream or, when the stream lost it, normally at the next five-minute account comparison (#5482).
- `research graph` (fix): a line started from another line's candidate also showed that line's closing history runs, their holdout readings included. A line's graph now shows its own history runs only (#5454).
- `paper compare`, the running-run comparison and `live compare` (fix): a host clock running more than 2 s ahead of Binance's made every bar late, and a late bar is a known cause, so an entry only the replay had lost its look-ahead suspicion and the run read as agreeing. What the clock was ahead, read from the side connection's `kline_events` rows (already in the journal and the evidence pack), is now left out of a bar's delay; a source whose own connection is late stays late. A delay the run's proxy gives both connections for an hour cannot be told from a fast clock and is left out too, and in the half hour before a fast clock is set right bars still read late. A comparison of a run on such a host may now report a divergence it hid. The late-bar count on a run's page and in its sealed reading still compares the two clocks as they are (#5460).
- Live (fix): a run's directory is now also checked to lie inside `runs/`, beside the run ID's own pattern, so code scanning no longer reports the files the Live service opens for a run.
- Live (fix): four states that leave a run without its strategy now send one Telegram notice each once they last: the run's records cannot be read while it may hold the account (a journal cut short by a full disk; after a minute), Docker does not show its container, it was interrupted and the control's start is refused every pass (the notice names the refusal), and it is up but writes no minute result (these after ten minutes). Before, all four were silent. A damaged journal is still refused everywhere it was (#5455, #5456).
- `live compare` and Live's weekly message (fix): the mean adverse slippage also averaged orders the two sides had sent at different times, so an exit Live sent five hours earlier counted the market's move in between as slippage. `fills_paired` and `adverse_slippage_bps` now read only orders both sides filled that were of one type and sent within a minute of each other; the others stay listed in `comparison.json`. The message names how many fills the mean covers (#5461).
- Live (fix): the weekly comparison says how many orders filled on both sides its mean slippage leaves out because the two sides sent them at different times or as different types (#5461).
- Live (fix): a run whose journal ends in a line cut short (a full disk, a power loss) is now `unresolved`, says so on the Live page and by Telegram, and can be reconciled: the cut line is moved to `out/events.jsonl.cut-<observed_ns>` and kept, and a flat account releases the slot. Before, the journal was refused for good and no other run could take the account. Such a run never starts again by itself, and a damaged line anywhere else is still refused. The runner writes nothing behind a line it left cut short, and a failed write of the control's own journals is taken back, so it leaves no cut line (#5455).
- Market (fix): the quote inference no longer computes a day's trade gaps, active minutes and stale-side adjustments, which no command gave since `market import-quotes` was removed; the inferred quotes are unchanged. The replay environment page now says how a minute the monthly and daily archives hold differently is settled (#5462).
- Notices (fix): a full disk no longer repeats Telegram messages. The host's release tick sends one message saying it cannot save what it sent, with what is new, and only logs until it can; the Live control remembers what it sent, so each message goes out once and later ones are no longer held behind the first (#5458).
- Notices: two slow failures on a deployment host are now told by Telegram: less than 10 GiB free on the disk of `TRADE_DATA` or of the release state, and a Paper database whose backup has failed for 30 minutes. `ledger service check` prints that delay as `paper_backup_behind_seconds` (#5459).
- Replay: an execution capture keeps the head and tail of an output log over 1 MiB and the first 1000 findings of an audit result with more, with the total and the original's length and hash, so a replay's capture stays inside its limit (ceremony audit C2). The working directory then holds the bounded file, with the original beside it as `<name>.full`. A research or history capture still over the limit is stored as an invalid run (`EXECUTION_CAPTURE_LIMIT`) as before, but without the `trial-<id>-recovery` bundle; recovery bundles written before stay as they are (#5448).
- Research: `registration add` derives a derived registration's changed duties from the header lines its grid candidates change and stores them as before; the body no longer writes `changed_duties` (a body naming it is refused as an unknown field), and `DUTY_UNKNOWN` is gone. `DUTY_HEADER_MISMATCH` now refuses grid candidates that change different header lines, or none. A derived registration still writes at least one prediction on known duties, but no longer one for every changed duty, and a prediction on counting measures alone is accepted (#5439).
- Remote release (refactor): the Web is replaced in place: a release stops the previous Web before it starts the new one, so the remote pages are out until it answers, and there is no longer a parallel candidate, an observation window or a sign-in probe. The Paper controller moves in one route change right after the Web commit, under the same Live account lock and the release's one journal; a journal whose Web route was committed now rolls forward. A `paper-transaction.json` an earlier version left stops every tick for the operator (#5483).
- Ingest: a sealed run's lifecycle events are no longer rebuilt and checked again on the host (ceremony audit C3). The auditor still rebuilds and checks them natively in the run's own image, and ingest reads only a run whose audit passed, so ingest now reads just the window's settlement closes that the metrics use from the sealed coverage receipt. The host's Nautilus version no longer matters, and the six `LIFECYCLE_*` codes are no longer run failure reasons; they stay audit findings (#5450).
- Ledger: `ledger sql` now checks only that the statement starts with a read keyword and takes no GET_LOCK. A second statement, a `/*!` or `/*+` comment after the first word, `INTO OUTFILE`, `INTO DUMPFILE`, `LOAD_FILE`, and `WITH … DELETE`, `EXPLAIN ANALYZE` and `FOR UPDATE` (refused by the command since #5380) are left to the server. There the reader account on a pinned revision is refused any write, the Dolt procedures that change a branch, tag, remote, backup or storage, SET GLOBAL and SET PERSIST, and server files, and a second statement does not run (measured on the pinned Dolt). GET_LOCK is now refused anywhere in the text, also in a string, a quoted name or a comment (ceremony audit D4, #5485).
- Research lines: `line select` asks only for a precheck of the start that completed cleanly (`SOURCE_PRECHECK_REQUIRED`); the source review is checked once, by the first registration's precheck requirement, and `START_REVIEW_REQUIRED` is gone. A line's coverage is read from its start's latest clean precheck sealed by the commit that opened the line, not from the precheck of its latest passed review, so a line already open whose start has a newer clean precheck sealed before the line opened, whatever its review, reads that precheck's coverage from now on (ceremony audit B4, #5445).
- Replay: the capture seal no longer refuses its own receipts (ceremony audit C4). The stages, outcome and process record that the replay entry writes are asserted instead of refused with `EXECUTION_IDENTITY`, and the replay entry seals what its process record holds, as the watchdog does: an interrupt before the first record seals nothing and reaches the caller as the interrupt, and an interrupt or a failed write while a stage's exit is recorded seals that stage as started, with no exit code (interrupted or host failure), so the trial can be retried, where before it was left unsealed and could not be. `candidate export` no longer rereads the file it has just written, since the ledger read before it already checked the source against its hash (#5449).
- Replay: a sealed replay without `--output` now works in a new directory under the temporary directory (`TMPDIR`, else `/tmp`), the one its market exports are cached in, instead of always under `/tmp`. On macOS that is the per-user `/var/folders` directory, which Docker Desktop shares by default as it does `/tmp`.
- Audit: a research replay no longer reconciles Nautilus's own order, fill, position and account reports with each other, or checks their identities and links (ceremony audit C1); Paper's seal audit, on a live clock, still does. Research trusts those reports: the other audit checks read them as they are and hold as before (order event history, commission rates, fill prices, open equity, stop coverage, delisting, trade start, denied and rejected orders), and the audit still records the account economics that ingest reconciles position cycles against. The replay image changes, so new research runs get a new runtime digest (#5452).

## 0.8.3 (2026-12-16)

- Market: `market import-trades` and `market follow` drop an aggTrades row equal in every field to the row before it (Binance published ETHUSDT and SOLUSDT 2022-09-11 with every row twice); any other repeated id refuses `SEQUENCE_GAP` as before. On a day whose break is filled from the raw `trades` archive, the fill also takes the raw trades Binance omitted between aggregates of contiguous ids (BTCUSDT 2021-02-24), counted as `omitted_rows` in the import result; both acceptance checks are unchanged. BTCUSDT 2021-02 and ETHUSDT and SOLUSDT 2022-09 can then be imported with `market import-trades`. A month already imported keeps its rows (#5434).
- `research history`, `line close` and Live admission (fix): the closing history test counts a source's declared `WARMUP` as it counts the window's. A whole veto year left under 90 days is read on its drawdown alone, and a veto segment the engine refused `WARMUP_INSUFFICIENT` (no contract held the whole history at any time in the segment: the market starts too late or lacks klines) is no longer missing: its cell is `untradable`, and a whole year of it is named in `veto.uncovered`. Runs already sealed are read this way; none is replayed or rewritten (#5437).
- IDE (fix): the run page's Trade stats follow the report's `trade_structure`: a trade that breaks even counts as a loss in the average loss and the losing streak, and the hold is the closed trades' median ("Median hold"), a backtest's taken from the report's `median_holding_hours`. Before, a break-even trade was left out and the hold was the mean over every trade (#5420).
- Research: `registration add` and research `replay run` no longer count untracked files as a dirty checkout. `STALE_CHECKOUT` now refuses only when `HEAD` is not the fetched `origin/main` or a tracked file has an uncommitted change, so build output such as an untracked `bun.lock` no longer stops a replay (#5426).
- Runtime: the six container-argument refusals (`MODULE_NOT_IN_LAYOUT`, `MOUNT_HOST_PATH_INVALID`, `MOUNT_TARGET_INVALID`, `MOUNT_WRITABLE_NOT_REPORTS`, `REPORTS_MOUNT_MISSING`, `ARGV_INVALID`) are gone from the refusal catalogue. Every mount, module, name, network and limit they checked is a product constant or derived from one, so a wrong one is now a program error (`ValueError`), not a refusal for an agent to repair. The container's read-only root, dropped capabilities and read-only mounts are unchanged (#5427).
- Research (fix): a new working copy's path (`--output` of replay, precheck, report and the others, and `ledger temp --root`) that holds a comma, double quote or line break is refused `NOT_TEMPORARY_PATH` before anything starts, since a container mount cannot carry it (#5427).
- Deploy: the release host, a workstation's `deploy/update.sh` and the Paper and Live release steps no longer compare the admitted runtime's build inputs with the service's revision before using it (ceremony audit A3). They pull the runtime as they pull the IDE and service images: by the release record's digest, with its source, platform and revision label checked and its build commit on `main`. The CI release publisher still admits a runtime only when its complete build inputs match the service's, so a mismatched pair still never reaches a channel; a hand-edited channel record is no longer caught on the host (#5432).
- Research: a native report that cannot be read is `REPORT_UNREADABLE` everywhere: `replay report --directory` no longer refuses `REPORT_PARSE_FAILED`, and a run sealed from now on records `REPORT_UNREADABLE` where it recorded `NATIVE_REPORT_UNREADABLE` (runs stored before keep their reason). Evidence availability no longer adds `CAPTURE_FAILED` beside `RUN_INVALID`: a failed stage, runtime failures or an outcome other than completed already made the run invalid when it was sealed, and `execution_capture` still names them (ceremony audit C5, #5435).
- Research: `registration add` without `--runtime` registers on the image its cited prechecks ran on, when they share one (before: the main tag). A judgment subject's role may be omitted for a candidate too: on a recommendation that names no recommended subject its one candidate without a role is the recommended one (several are refused as ambiguous), any other subject is `about`. A priority judgment opening `Change of approach.` no longer has to say who chose it (`APPROACH_CHOOSER_MISSING` is gone), and a missing control run is refused `UNKNOWN_RUN` like any other missing run (`NO_CONTROL` is gone) (ceremony audit B5, #5433).
- Deploy, Ledger (cleanup): a release waits for host memory once, on the Paper side before any image of the release changes anything, also when Paper already serves the revision; the Web side no longer repeats the same check, and stale Webs are stopped before that wait. `ledger review` and `ledger export` accept the connection when it is the reader account, which the ledger grants SELECT only, without also listing its privileges (ceremony audit D5, #5436).
- Replay: three checks that repeated earlier ones are gone (ceremony audit A5). Precheck and sealed replays no longer test the image's contract in the replay entry, since `runtime.resolve` already refuses another contract (`RUNTIME_UNSUPPORTED`, which the help now names) and the ledger still refuses it before any trial (`RUNTIME_CONTRACT_MISMATCH`). A sealed replay no longer hashes its whole export twice before execution, so `EXPORT_CHANGED_BEFORE_EXECUTION` is gone: the export's every-byte hash is now taken once, as it is exported in the same pass as its identity, and after execution a sealed replay compares the export with it, so a change at any time after the export (also while a history test holds a shared export between segments) makes the run invalid (`INPUTS_CHANGED`). The identity probe no longer validates the identity again or checks the digest and platform `runtime.resolve` has just read from the same image (#5430).
- Runtime: exploration and precheck no longer clone or fetch the product repository or hash the image's runner, auditor and lockfile against the build revision's files (ceremony audit A1): a research image is accepted when it is digest-pinned in the product registry with a build revision label. `replay reproduce --image` still reads origin's main history to require the revision on `origin/main`, but no longer hashes the image's files. Only Live still compares the image's runner, auditor, lockfile and every `engine/*.py` byte for byte with the revision, refusing `RUNTIME_NOT_MAIN` as before. An image the owner pushes to the registry by hand is no longer told apart by its code (#5429).

## 0.8.2 (2026-12-15)

- Market: a day whose aggTrades break their id sequence at the exchange (`SEQUENCE_GAP`, which no new download mends: BTCUSDT and ETHUSDT 2020-04, 2021-02, 2021-05, 2022-09; SOLUSDT the last three) no longer leaves its whole contract month unimported. The import fetches that day's raw `trades` archive and fills the break with the raw trades no aggregate covers, stored in the new table `agg_trade_fill` (one file per contract and month, placed before the month's `agg_trade` file, which keeps the archive as it is), when the raw archive lacks no longer a run of trade ids inside the fill than elsewhere that day and the quotes inferred with the fill equal, change by change, those inferred from the raw trades alone; otherwise the month stays `SEQUENCE_GAP` as before, the message naming the check. Quote inference reads the fill rows in their trade-id place (rule `binance-aggtrades-bbo-v3`; a day without fill rows infers the same states as under v2) and `--trade-ticks` exports them as trade ticks whose trade ID is `t` and the raw trade ID. A filled month appears at every later market day, those of sealed runs included, and warms the next month's quote inference: a sealed run whose window touches a filled month or the month after it may not reproduce. `market follow` retries a hole month only when its archives are new to the cache or republished, so the months skipped before need an explicit `market import-trades` (#5423).
- IDE: a version without evidence (ineligible, failed review or interrupted) that a later revision of the same strategy supersedes, with no child and off the recommendation trail, no longer takes a lineage row, folded or expanded. The version tree marks the superseding version "+N failed" and the lineage's summary counts the failed attempts; the version table still lists each one, and selecting one shows it again (#5405).
- Research lines: a line's coverage (`line select`, the precheck window, veto years and the history plan) now starts after the last month a required contract table (`agg_trade` for quotes or trade ticks, `metrics`) misses between months it holds, not at the first held month. Before, a quotes line on BTCUSDT, ETHUSDT or SOLUSDT could be given a development period or veto year containing 2022-09, which every replay across refuses (`QUOTES_MISSING`), leaving the closing verdict undecided. Until those months are filled (`agg_trade_fill`, `market import-trades`), such a line's coverage starts 2022-10. A pool's coverage likewise starts after the last month some member misses the table. Months after a table's latest held month are not holes. Lines already open keep their periods (#5423).
- Research (fix): a derived registration can predict that its change leaves the run `unchanged` (every `prediction.mechanism` item direction `unchanged`, slice and measure null, a reason, and a control run). The comparison judges it held exactly when the candidate's stored position cycles equal the control's, failed otherwise, and the IDE marks it like any held or failed prediction. Before, every changed duty needed an `up` or `down` prediction, so a behavior-preserving change such as a Paper recovery retrofit was registered with a direction that could not hold and showed a false failed mark. Registrations already stored keep their predictions and marks (#5399).
- IDE (fix): a version whose latest research replay was sealed interrupted or as a host failure (a stage over its memory limit, a kill the watch sealed) and has no run is now `interrupted` in the research graph and the IDE, with the trial's `ended` kind and detail in its replay table, instead of "Not run" as if it had never started. The graph derives it from the stored execution capture; nothing new is stored (#5405).
- IDE: the research graph judges a version on the targets as the closing history test judges a segment, on both readings against both targets: a line without both targets, or a run without its drawdown, is now `undecided` instead of meeting the targets on what it has or falling below them. The History page's star now marks only the segments a verdict reads (a whole veto year of its full length, the countable holdout), from each such cell's new `meets_targets` in `research history`; the development run, the forward part and part years no longer take one (#5412).

## 0.8.1 (2026-12-13)

- Research (fix): `candidate publish` refuses a source that never names `PAPER_RECOVERY`, `on_save` and `on_load` (`PAPER_RECOVERY_UNDECLARED`, before any ledger write), and the scaffold `candidate new` writes declares `PAPER_RECOVERY = 1` with `on_save` and `on_load` skeletons. Before, only `paper start` checked it, so a candidate without the protocol was found at Start, and adding the protocol then made a new version without research replays. `paper start` keeps the refusal for candidates published earlier; they are unchanged (#5397).
- Paper (fix): `paper start`'s recovery check names its stage containers `trade-paper-recovery-check-*`, which the docker-api proxy admits. Before, they were named `paper-recovery-check-*`, so on a deployment behind the proxy the proxy refused attaching to the runner. Every start of a source declaring recovery was then refused with `PAPER_RECOVERY_UNCHECKED` (native runner exit 1), and each attempt left a created container behind (#5401).
- Paper (fix): when `paper start`'s recovery check ends without a verdict, `PAPER_RECOVERY_UNCHECKED` now carries the last 1500 characters (whole lines) of the native stage's stderr, and the audit stage's when it wrote any. The IDE's start dialog and refusal notice keep the line breaks and scroll past a fixed height. Before, the refusal named only problem codes and the scratch directory holding the stderr was deleted, so the cause was lost (#5400).

## 0.8.0 (2026-12-13)

- Breaking — Paper (fix): Paper writes its account report while the run goes, to `account.spool` in the run directory. Every hour (`ACCOUNT_PURGE_MINUTES`) its cache drops account states older than a day (`ACCOUNT_LOOKBACK_MINUTES`), as Live's node and the replay do. The native Redis list is trimmed at the same point, so each checkpoint's readback still compares the whole account. Before, the node and Redis kept every state, and each carries a margin for every contract that holds one, so a long many-contract run's memory grew every day. A checkpoint now binds the account report's bytes (`paper-native-checkpoint-v2`), and a recovery cuts the report back to them. The report is byte-identical to one built from every state. A strategy now reads back the last day of account states in Paper, as in Live and the replay. The upgrade drops recovery of a run paused before it: its v1 checkpoint is refused (#5271).
- Breaking (replay, Paper, Live): all three share one native submit rate, Binance USD-M's own per-account order limit of 300 orders in 10 seconds (`engine.config.MAX_ORDER_SUBMIT_RATE`), instead of 200 a second in replay and Paper and 10 a second in Live (owner: 「三条链路统一用 Binance 限额」, #5168). A burst of up to 300 orders at one bar close now passes everywhere; Live used to deny the 11th in a second, which failed the run. Past 300 in 10 seconds all three deny alike (`RATE_LIMIT_EXCEEDED`); Binance's 1200 a minute is held in Live by Nautilus's Binance adapter, which waits instead of refusing. The upgrade drops: the rate is part of every run's effective configuration, so a research run sealed before it can no longer be validated (`CONFIG_MISMATCH`) and runs sealed before it are not comparable with later runs (`comparable_config_sha256` differs), so this ships only with a new version line and its new ledger, never in a patch release. Replay orders and fills change only for runs that sent more than 200 orders in one second or more than 300 in ten.
- Breaking (market): the market stores no quotes. A quote-execution export infers each contract's best bid/ask from the stored aggTrades when it writes the Catalog (`market.quotes.states`, under the same rule, `quotes.RULE`, month by month), so `market import-quotes`, `market follow --quotes-from` and the follower's `quotes` kind are gone; `market coverage` reports a contract's quote months as its aggTrades months, with the rule. The upgrade drops the stored `quote/` table (23.65 GiB on the author's workstation): the 0.8.0 cutover moves it, with anything else in the market directory the version does not store, into the generation archive's `market-retired/` (deleted with that archive at the next line's cutover); a deployment that stays on 0.7 leaves it unread. Remove `--quotes-from` from `TRADE_MARKET_ARGS` before upgrading: market-import refuses the unknown option and keeps restarting. Every quote-execution export now carries `binance-aggtrades-bbo-v2` states: the stored months were imported under `binance-aggtrades-bbo-v1` and differ from them on the days #5202 and #5357 changed (BTCUSDT and SOLUSDT; ETHUSDT none), so a replay over such a day can fill or liquidate differently than one on the stored table did (#5202 needs no re-import); a contract's first held aggTrades month, whose day before the market does not hold, starts the inference cold, so it lacks the first few states of that month's first milliseconds that the import read from Binance's archive of the day before (#5368).
- Breaking — Paper, Live (fix): Binance's send time for each closed one-minute kline is journalled as one `kline_events` row per close, holding a `[symbol, ms after the close]` pair per contract, instead of one 164-byte `kline_event` row per contract and minute. A 209-contract run's journal (and Live's `market.jsonl`) shrinks from about 127 to 83 MB a day: kline rows go from about 49 to 6 MB. Every reader (the page's late bars, the seal, `paper compare`, Gate B and `live compare`) gets the same times back, so their results do not change. The `bar` rows stay as they are, because each of their fields has a reader. The upgrade drops the `kline_event` rows of runs journalled before it: a sealed run compared after the upgrade, or a paused run resumed across it, counts those minutes' bars as unknown rather than on time or late (#5172).
- Breaking (deploy): the release plane no longer handles the Agent container of a version before 0.6.15: its release
  journal (`transaction.json`) holds exactly `candidate` and `previous`, so one carrying `agent_before` is refused as
  not in this control's format, and no release stops, restarts or prunes a `trade-release-agent-` container, nor names
  a running one when it compares the host with its version. The upgrade drops returning to a 0.6 version that ran an
  Agent; upgrade from 0.7.x only (#4933).
- Breaking (research): `line history` no longer holds a participant's segment on inputs two other sources' runs failed on; every participant segment is replayed and its result sealed, an invalid run counting as a result as before, so `line close` and `HISTORY_INCOMPLETE` are unchanged. A held segment never lifted, since a past window's export is content-hashed and a later market day gives the same export, so such a line could never close (#5297). The owner chose the plan of `docs/plans/line-close-replan-20261212.zh.md` verbatim: 「按主方案实现」; this replaces the 2026-12-05 hold rule of #4552 (「都授权」). The upgrade drops: the `held` key of `line history`'s output and its `held` progress lines; a segment whose shared inputs fail now costs each participant one replay, after which it is skipped as `RERUN_UNCHANGED` until the export changes.
- Breaking (research): the one-shot out-of-sample validation registration is removed with the RFC 3161 time witness
  that served only it: the `validation registration`, `validation report` and `ledger witness` commands, `replay run
  --validation`, the `validation_registration` and `witness` tables, `trial.validation_registration_id`, the
  `validation` trial purpose, `research status`'s `validation` counts, `ledger review`'s witness findings, the Live
  review's registration list and the History page's Validate… ask. Forward confirmation replaces it in a later change.
  The research ledger's schema version rises to 4: the upgrade drops reading a ledger of an earlier schema, so research
  restarts on the next ledger generation (#5177).
- Breaking — Replay, Paper: bars execution turns on Nautilus's consumed liquidity (`liquidity_consumption`, owner 2026-12-12, #5209). A resting order is no longer matched again against the same bar after every command the source sends at a timestamp, so fills no longer grow with the source's own order traffic; a level's taken size returns only when its size changes, so a bar repeating a price with the same quarter fills less there, and market orders sent at one stamp share the bar's close quarter: one finding it all taken is REJECTED, which fails the run (close and reverse with one order, or send the second on the next bar). Bars runs' fills differ from earlier versions; the runtime identity changes. Quotes execution keeps it off.
- Breaking: `python -m engine.compare_reports` drops `--receipt`, which nothing passed; it prints its result, which a caller redirects (#5344).
- Skills: research-round and research-start are restructured into steps, with no paragraph over 12 lines and no rule changed. research-start's host-tool mechanics (no Goal tool, waiting on outages, lagging imports and background work, pausing) move to its new `references/host.md` (#5190).
- Replay (fix): a replay's native cache keeps one quote, trade, mark, index price and funding update per contract, like Paper's and Live's (`engine.history.cache_config`). A source that reads `cache.mark_prices(...)` or similar tick history now sees only the newest, as it does in Paper and Live, where before it saw up to 10,000. Reports of sources that read no tick history are unchanged, and a 209-contract replay's peak memory falls by about 300 MiB (#5269).
- Skills: research-round's attribution reference asks, before a filter or gate is proposed from a losing slice, for the condition's hits among the diagnosed run's winning and losing trades with each group's summed PnL. A preregistered paired experiment on 7 historical filter cases supported the rule. A forward-citation (`cites:`) step for research-sources failed its experiment and is not added (#5328).
- Release (fix): the `release` workflow refuses a patch version (until 1.0; from 1.0, a minor one) whose changelog holds a breaking Paper entry, that is a `- Breaking` entry that names Paper anywhere on its line, in any case, and names the next line's version instead. A version of the same line keeps open Paper runs going on their old runtime image beside the new controller (#5290), so a runner whose journal format the new controller no longer reads must not ship inside a line (#5332).
- Replay (feat): a run with denied or rejected orders now names their distinct native reasons with a count each, both in the runner's `ORDERS_DENIED_OR_REJECTED` integrity finding and in the audit's `INTEGRITY_REPORTED_FAILED` finding (for example `denied RATE_LIMIT_EXCEEDED x14`); order IDs and numbers in a reason are masked so one kind counts once. Display only: no verdict changes (#5168).
- Deploy (fix): a release that changes only the project version no longer rebuilds or re-pulls the ~460 MB dependency layer of the service, IDE and runtime images, nor the ~110 MB stdlib/environment bytecode layer of the service and IDE images; the service and IDE images no longer carry Dolt's 41 MB release archive as a dead layer. The release host allows an image pull 800 s (was 600 s), which keeps a tick's three pulls, candidate warm-up and observation within its 75-minute systemd limit, a timed-out pull's notice names the image, and any other timed-out external command names its call site and limit instead of "external operation timed out" (#5176).
- Market, Live (cleanup): a market file lacking a column of its table is refused `CHECK_FAILED` instead of reading that column as null; every market in use was rebuilt at the v0.7 cutover, and the writer already refuses differing columns. The upgrade drops reading a market file written before 0.6.0's `max_market_quantity` column. Live's flat-event lookup no longer accepts a `ts_ns` stamp in place of `observed_ns`, which no runner wrote (#5213).
- Paper, Live (fix): a comparison finds the orders of each equity minute that differs from an index of the fills, instead of reading every order row for each minute. The old scan grew with the square of the run's age: 11 s for 21 contracts over 30 days, 23 s for 209 contracts over 8 days. Indexed, it takes under 0.4 s at 209 contracts over 30 days, with the same result. Part of #5082.
- Replay (fix): in bars execution, `fill_volumes.csv` gives a fill between two bar stamps (an order sent from a timer) the open and volume of the bar it met, the last one stamped at or before it, which is also the bar its `price_low`/`price_high` come from. Before, it gave the next bar's, which the engine had not yet seen. This moves `capital.participation` for such fills. Fills on a bar stamp and quotes execution are unchanged (follow-up to #5182).
- Live (fix): a held start asks Binance natively every 10 s for the SUBMITTED entries it inherited, and a hold that finds the account flat with one still SUBMITTED asks for it before it ends, so an entry Binance filled while no process heard it settles at its fill during the hold instead of being cancelled every 5 s (`-2011`) for the whole hold and settled by the next trading start, where its late position failed the warming source (`source_failure`); a held start closes no entry gate and applies no 120 s bound for them. A run that ends `venue_flat` journals `venue_closed` (venue `0`) for each of its positions the native cache still holds open (#5248).
- Live (fix): a held start journals its instances' native order and position events (`order`, `position`) as a trading start does, so an inherited stop that fills during the hold closes the position in the run's journal, live views and `live compare` instead of leaving it open; the finishing start's recorder `Closer` is renamed `Keeper` and serves both; as in a finishing start, a native rejection or denial of an inherited order now fails a held run, which ends `unresolved` (#5250).
- Live (fix): the Live control's Telegram notice log lines are plain sentences instead of an ISO stamp, an internal message key and a JSON string: the time in labelled UTC, the failure in words (HTTP status, Telegram not reached), when a failed notice is tried again, and the notice's own text on one line; a funding settlement read that fails names its time in UTC instead of a nanosecond integer (#5167, phase 2).
- Skills (fix): research-start's no-look-ahead rule covers what a session already saw: a session that ran or read an old line's closing history, research history or summary opens no line whose holdout starts before those results end, and tells the user a fresh session opens it; if the user keeps the line in that session, its `Earlier generations.` judgment names the old lines and segments seen (#5210).
- Paper (fix): the Paper controller's memory limit now covers Gate B's comparison, which runs inside it. Measured on Linux at the controller's CPU, the comparison's process tree peaked at 921 to 1372 MiB, which alone is above the old 1024 MiB limit, so a comparison could be killed and take `paper serve` with it. The limit is now 3136 MiB: `paper serve`'s measured peak and the comparison of a run 90 days past its warm-up, each times 1.5, with the comparison sized by the model Live's daily comparison already uses. Gate B waits for that comparison memory, by the run's age, as well as its stages', and the comparison is the kernel's first choice to stop when the controller runs out, so `paper serve` keeps running (#5241). A controller takes the new limit when a release creates it.
- Paper (fix): Gate B keeps a boundary left failed or waiting (its reason and failures in a row) beside its comparison, so a Paper controller restart no longer forgets it (it read back as "none", or as an earlier boundary's "agrees" whose directory a failed try left behind), and a failed try outweighs a comparison it wrote before failing; every try now keeps only its own boundary (#5294).
- IDE (fix): a running Paper run whose Gate B comparison with its replay failed twice in a row, or passed a day boundary waiting for memory, is marked "Not compared with replay" on its row and in its issues, by the release host notice's own rule; a workstation sends no notice, so it showed nothing (#5289).
- IDE (fix): the Paper run Logs panel renders Nautilus's ANSI colour codes (bold, red, yellow, green, reset) with the theme's text tones, leaves blue, magenta and cyan in the text colour, and strips every other escape sequence, so no raw `[1m`/`[1;33m` fragments are shown (#5164).
- Paper, Live (fix): the warm-up pre-read, `Warm-up phases` and `Warm-up event-loop lag` runner log lines and Paper's checkpoint deferral lines are plain sentences instead of Python dicts, JSON and nanosecond integers: times in labelled UTC, units on every number, min / median / p90 / max labelled, an unrestorable order named by its contract, and a running deferral said to be normal while an order or callback is in progress (#5167, phase 1).
- Deploy (docs): a workstation running Paper must stay awake: in sleep every running run misses those minutes and nothing backfills them (#5291).
- The release workflow refuses a second version on one UTC day, patches included; only the owner may waive it, starting the workflow with `emergency` set to the reason, which the release notes carry (#5300).
- Research, Paper, Live (fix): a replay writes its account report while it runs, and its account's events older than a day leave the native cache after each chunk, as Live's do. Every account event carries a margin for each contract holding one, and the cache kept them all, so a replay's memory grew with contracts squared times days, and the report built at the end from all of them took more again. At 209 contracts over 8 days the stage peaked at 4.3 GiB, and over 30 days it could not finish. It now peaks at 1.5 GiB over 8 days and 1.7 GiB over 30 days, with byte-identical reports. A strategy reads back the same last day of account events as in Live. Part of #5082.
- Skills: research-round's report template opens every run or comparison report with one line giving the gap to each target and its main reason, before the sections.
- Skills: research-sources' projects reference also covers a post, thread or video about research method (X, a blog, a forum): a post is read as a secondary account, the code or paper it links read first and an unreadable post's text asked for; a video goes through video-evidence from the source table. Duplicated lines on third-party data, asking for a PDF and citing by DOI are each kept in one place.
- Skills (fix): research-start puts a research session's worktree at `~/.cache/trade/research-<session id>` instead of under `/tmp`, since macOS deletes files there that go unread for days and so removed source files under a running `line history` (#5211).
- Paper (fix): `engine.signals.supervise` blocks SIGINT and SIGTERM across its fork until the parent's forwarding handlers exist, so a stop that reaches a just-started Paper container is passed on to the runner instead of killing PID 1 and leaving the runner behind (#5316).
- Replay, Live (fix): every instance warming at the same T now receives its warm-up history before any instance's `on_start` runs, and the `on_start` calls follow the contracts' order, as a Paper start does (`engine.history.begin`). Before, replay and Live ran each instance's `on_start` as soon as its own warm-up completed, so a source whose instances share state initialized it in a different order than in Paper (#5323).
- Research (fix): strategy-authoring replaces a position's stop at most once per timestamp, leaving a shortfall to its next bar; it never counts a stop whose cancel was sent as protection, and it closes with a reduce-only order when a replacement is denied. In a bars replay, each order sent re-matches a resting entry against the same bar (#5209). A stop replaced on every fill therefore fed itself until the 200/s submit rate denied one, which invalidated all 10 `cs_funding_carry_v07` participants on two history segments (#5146, #5168).
- Deploy (fix): `deploy/update.sh` now also refuses while a Paper operation is in progress (a run starting, stopping, or ended or unsealed and about to be resumed or sealed) when no Paper runner runs, instead of recreating the Paper controller in the middle of it. A new data generation still ends the runs itself (#5312).
- Paper (feature): `paper start` checks that the source's recovery reproduces its decisions. It replays the source over the run's contracts for the market day's last day, then again with a simulated Paper recovery at its close (every instance saved, rebuilt from the source executed again in a fresh module, warmed, loaded, then started together). It refuses a source whose orders differ (`PAPER_RECOVERY_DIVERGES`) or whose replay ends without that verdict (`PAPER_RECOVERY_UNCHECKED`). The runner's `--recovery-check` does the two replays (`engine.recovery`, #5268).
- Paper, Live (fix): a funding settlement whose first estimate comes a minute or more late (a feed gap under an hour included) takes the rate Binance published, read in one funding-rate sweep for all contracts a reconnect brings, else the last estimate before it, instead of the next window's estimate; Paper's `funding_settlement` row carries the MARK at or before the settlement, and its rows, state and summary write each position's exact signed quantity instead of the float `signed_qty` (#5171).
- Deploy (fix): docker-api admits container calls only on the containers paper names (`trade-paper-*`, `runtime-*`; an ID only when its container is one; Live runners `trade-live-*` only inspected and measured), network reads and removals only on `trade-paper-*` networks, `POST /networks/bridge/connect` only for a paper run's egress proxy with no endpoint settings, and refuses a container create without a positive memory limit; the image probes now run with `STAGE_MEMORY` (#5179). Takes effect when the follow-up pull request moves the docker-api digest in `deploy/compose.yaml`.
- IDE (fix): writes under `/api/agent/` need the page's same-origin request and token, as Paper's do (the page now carries the token whenever an agent service is configured, and the chat sends it); the chat service also refuses `same-site` requests and a `PUT`/`PATCH` body that is not JSON (#5180).
- Research (fix): the independent audit now refuses a replay fill better than the bar or quote in force (`FILL_BEYOND_MARKET`; `fill_volumes.csv` gains `price_low` and `price_high`, written by the runner), a working stop whose loss to its trigger exceeds the account balance (`STOP_BEYOND_ACCOUNT`), and, when positions stay open at the end, a final equity that differs from the balance plus their last valuation (`OPEN_EQUITY_MISMATCH`); the commission check moves with them to `engine/audit_prices.py`. These can fail runs the audit passed before; none of 80 replay working copies measured would change verdict (#5182).
- Live (fix): `live serve` logs a run whose maintenance pass or next-month membership write fails (the run, the step, the exception, that the next pass retries) once per failure, and when it passes again, instead of dropping the exception silently (#5183).
- Research (fix): `research state`'s `iteration.retunes` also counts a candidate whose source changes code but whose passed research run trades the same cycles (contract, side, opened, closed) as its parent's on the same inputs, window and configuration as a retune: a sizing change written as code no longer reads as a rule change. research-round drops the prose asking the Agent to add these by hand, and reads research-start from the research worktree instead of through the host's skill tool, as research-start says (#5185).
- Market (fix): the quote inference (`market.quotes`) pushes a stale side by each day's own price increment instead of the increment observed at import, which was 10x too coarse for BTCUSDT before 2024-06 and SOLUSDT before its tick changes (#5202). That increment is, of the newest stored terms' increment and its tenths, the coarsest all but a tenth of the day's trade prices sit on, then the greatest common divisor of the prices on it (rule `binance-aggtrades-bbo-v2`): an exact divisor of every price let a few fills off the book's grid (orders resting from before a tick change, prints off any grid) take the day to a 10x finer increment, on 740 of 2,407 held BTCUSDT days (2022-02 to 2024-09) and 583 of 2,163 SOLUSDT days (#5357). Quotes are inferred at export from this version on (#5368), so every quote-execution replay reads the new rule; none is stored to re-import.
- Replay (audit): in bars execution the native audit refuses a run in which a limit-priced order's fills at one timestamp exceed four quarters of its one-minute bar's volume (`FILL_ABOVE_BAR_VOLUME`). With consumed liquidity on (#5209) no such fill is expected; the check catches fills that come from the source's own order traffic re-matching the bar rather than from the market.
- Paper (fix): Gate B's in-run comparison has one stage memory limit, sized by the run's contracts, window months and fills as a replay of that size, for its first attempt and any retry: a stage killed at it is refused `STAGE_MEMORY_LIMIT` instead of being replayed again at a smaller 1536 MiB that always failed; the comparison exports with one worker, and Gate B waits for that limit of free Paper memory instead of a fixed 2048 MiB, failing at once (retried hourly) when Paper could not give it even with every run stopped (#5236).
- Paper: Gate B compares a running Paper run with its replay on run days 1, 2, 4, 8, 16, … (the UTC day boundaries after its input start, the first being day 1) instead of after every UTC day. Each comparison still replays from the run's start, so the cumulative replay over a run's life grows with its age rather than its square (90 days: 127 replay-days instead of 4,095); a divergence is found up to that many days later, as the owner chose (#5367). Between two comparison days the listing, the IDE and the release host's notices show the last comparison and its boundary.
- Research (fix): `line history` no longer stops at one segment's refusal before its seal (`REPRODUCTION_CONFIG_DIFFERS`, `RUNTIME_CONTRACT_MISMATCH`, an export or lifecycle refusal, `STAGE_MEMORY_LIMIT` at the whole stage limit): the other segments still replay, each refusal is reported in the new `refused` list (counted in `left` or `invalid_left`), and the command exits 1. Any other failure still stops the test, and `line close` still refuses `HISTORY_INCOMPLETE` (#5311).
- IDE: the status bar names a lagging month of quotes or trades before a lagging day of klines, and the market import table lists klines (#5363).
- IDE: its log no longer records the page's read of the first-start port after that port closed for good; other failed requests are still logged (#5370).
- Ledger (fix): `ledger sql` refuses a statement that a read word leads but that holds DELETE, INSERT or UPDATE, such as `WITH x AS (SELECT 1) DELETE FROM candidate` and `EXPLAIN ANALYZE UPDATE ...`, which runs it (`WRITE_VIA_SQL`; `SELECT ... FOR UPDATE` with them), as its check says; before, only the first word was checked and the reader account alone stopped the write (#5370).
- Ledger (fix): `ledger service run` and `ledger mirror` stop the Dolt server they launched when SIGTERM or SIGINT comes while they start (before they serve), and exit 0; before, SIGTERM in that window ended them at once and left the server running, holding its port and lock (#5362).
- Ledger (fix): a run's seal (research or history) refuses `LINE_ENDED` in its own write once its line has been closed, so a `line history` rerun or a research run still in flight when `line close` lands no longer stores a run on the closed line and changes its verdict afterwards (#5299).
- Live (fix): a `live` command refusal now prints the shared refusal shape (`code`, `message`, `missing`, `expected`, `write_status`, `operation_id`, `next_actions`) instead of only `code` and `message`; `write_status` is `not_written`, since every `live` command refuses before it writes (#5235).
- Market (fix): an import checks the files it places by their ctime, mtime and size, not their inode number. Docker Desktop bind mounts renumber an unchanged file, so a market-import on a macOS workstation refused every month that appended terms with `CONCURRENT_IMPORT` "instrument.parquet changed under this import". A writer outside the lock is still refused: a replacement keeping the same bytes, size and mtime has a new ctime (#5337).
- Paper (fix): deleting a Paper run also removes its daily in-run comparisons (`trade-paper-compare-<key>/in-run/<id>-*` in the temporary directory) and the controller's memory of them; before, they stayed on disk after the run was gone. `paper.parity` now owns the comparison root and the comparison timeout `paper serve` shares (#5338).
- Paper (fix): a lifecycle operation (seal, resume, stop) checks that it still holds the Paper lifecycle lock before each step it cannot undo, and refuses `PAPER_LIFECYCLE_BUSY` when a ledger service restart released the lock with its session; before, it went on unguarded while another operation could take the lock (#5183).
- Paper (fix): the runner now starts under a small parent process, its container's PID 1, which outlives a kill at the memory limit, reads the cgroup's `oom_kill` count and exits 4. The seal and recovery read that status as well as Docker's `OOMKilled`, which some hosts leave false. Such a run now seals `OUT_OF_MEMORY` and is refused for resume, instead of reading as a kill from outside and resuming into the same limit. A kill from outside (`paper stop`'s fallback, a Docker or host restart) still ends in 137 (#5107).
- Paper (fix): `paper start`'s recovery check exports the history the source's WARMUP declares before its trading start (its one-minute bars, and 8 hours per declared funding settlement), so a source warming on a day or more of one-minute bars, or on funding settlements, starts at the trading start and is checked at the day's close; before, such a source started too late for the cut and was refused `PAPER_RECOVERY_UNCHECKED` (#5358). The image's WARMUP probe (`runtime.image.declared_warmup`) now returns the declaration with its counts.
- Market (fix): a quote of a contract without exchangeInfo's `max_quantity`, each quote's size (a contract exchangeInfo no longer lists trades on inferred terms), is refused `QUOTE_SIZE_UNKNOWN` at export naming the contract, instead of being dropped without a word so that the replay refused `QUOTES_MISSING` as if the market held none; no size is assumed, and such a contract with no quote in the export window still exports (#5183).
- Engine (fix): the recovery check (`--recovery-check`, `paper start`) warms a recovered pool as Paper does: every instance gets its declared history before any `on_load`, and every `on_load` runs before any `on_start`; before, each instance loaded right after its own history (#5359). A cut before which no instance had started no longer counts as a recovery, so the check refuses `RECOVERY_UNCHECKED` instead of passing (#5360). A test now fails when the recovered instances receive no history (#5361).
- Paper (fix): the recovery check at `paper start` no longer refuses a source that saves its shared state whole when a contract lists after the check's cut: the simulated recovery now builds every instance on the fresh module, as a new process does, not only those started by the cut (#5331).
- Registration (fix): `registration add` refuses a body that declares a comparison design without a control run (REGISTRATION_INVALID), a prediction without a slice that names a measure, and a prediction without a slice for a duty a catalogue slice measures (PREDICTION_INVALID); both are checked when a registration is written, not when a stored one is bound to a replay (#5183).
- Ledger (fix): `ledger export` and the Paper backup accept a backup whose head is newer than the head read before the sync when that head is in its history, and `ledger export` reports the backup's head as `ledger_commit`; a commit landing during the sync no longer refuses a valid backup with DOLT_BACKUP. A backup whose history lacks the head read is still refused (#5183).
- Deploy (fix): `deploy/update.sh` no longer refuses while Paper runs are open. Within the ledger's line it moves the Paper controller, Web, market import, ledger and docker-api while the runs' runner and egress containers keep running, as the release host's service moves do (the owner, 2026-12-12: 「同线内升级不停运行」). It still refuses during a `paper compare`, when new runs would start on another runtime image than the running Paper controller's, or while a Paper operation is in progress (it pulls the images first, then takes and releases Paper's lifecycle lock and reads the run list right before the move). It fails if `up -d` restarted or replaced a run container. A version of a later line still ends the runs with its new data generation (#5290).
- Replay (fix): the watch that seals a killed replay (`replay.watchdog`) writes its stderr to `watchdog.stderr.txt` in the trial's working directory (removed when empty) instead of discarding it, so a seal it could not make (ledger unreachable, capture refused) leaves its reason; a research or validation capture it seals that is refused for size (`EXECUTION_CAPTURE_LIMIT`) is stored as an invalid run with its recovery material, as the replay's own seal already does (#5183).
- Ledger (fix): `ledger sql` also refuses `GET_LOCK`, so a reader cannot hold the named lock `ledger publish` and `ledger sync` wait on, and a refused function called through a quoted name (`` `LOAD_FILE`(...) ``, `` `GET_LOCK`(...) ``), which Dolt 2.7.2 calls as the built-in. The read guard, `ledger init`'s read-back, `ledger service start | stop | status` and `ledger temp` move from `cli/` to `ledger/sql.py` and `ledger/control.py`; `ledger service status` and `ledger temp` each open one ledger connection (#4972).
- Skills (feat): research-round's strategy authoring tags each stop, target and later reducing order with `exit:stop`, `exit:target`, `exit:time`, `exit:signal` or `exit:universe` as its first tag beside `plan:ID`, the one tag a stored cycle keeps (`closing_order_tag`); nautilus-report-analysis's exit split reads that tag, else the closing order type, so a time exit, a signal exit and leaving the universe no longer collapse into one MARKET column (#5186).
- Skills (feat): nautilus-report-analysis gains a descriptive MAE/MFE recipe for a run's closed cycles (entry price from the plan's entry fills, path from one-minute `market bars`), which judges a stop from winners' MAE and the path after a stopped exit rather than from MFE alone, and counts a stop or target set from these distributions as a fitted parameter in the search_exposure judgment's `Evaluated variants: K` (#5191).

## 0.7.3 (2026-12-11)

- Paper (fix): `engine.audit.venue_updates_before_cancel` accepts interleaved `OrderPendingCancel` and earlier-stamped `OrderUpdated` events from a single Sandbox partial-fill burst on a `reduce_only` order ending in `OrderCanceled`, preventing false `EVENT_OUT_OF_ORDER` seal failures (#5170).
- Market, Paper (fix): `market.sources.rest_funding` stops when a `/fapi/v1/fundingRate` page returns fewer than 1,000 rows instead of sending a redundant empty second page, `replay.preliminary._funding` sweeps all contracts in one symbol-less `rest_funding_all` call instead of per-symbol requests, and in-run `paper compare --until` doubles `FUNDING_INTERVAL` alongside `REST_INTERVAL` (#5169).

## 0.7.2 (2026-12-10)

- Paper, Live (fix): a contract with no one-minute warm-up bar to prime before `T - 1 min` (no `1-MINUTE` warm-up declaration, `("1-MINUTE", 1)`, or a 1-minute recovery `since`) subscribes the first live minute check at `T - 45 s` (`_warming_prime`) instead of waiting until `T + 3 s` (`_warming_follow`). With ~200 contracts subscribed 300 ms apart by Nautilus rc7, starting at `T + 3 s` left the last contracts subscribing past `T + 60 s`, missing the first live minute and failing with `WARMUP_NOT_ADJACENT`.

## 0.7.1 (2026-12-08)

- Paper (feature): after each UTC day boundary `paper serve` compares every running run with its replay up to ten
  minutes past the boundary (`paper compare --preliminary --until`, a running run's journal cut at that moment, the
  replay stage held to 1.5 GiB and one CPU, at a lower priority than the runners, only while that much Paper memory is
  free). `paper list`, the IDE run row and a release notice name a run that decides unlike its replay for no known
  cause (`parity`), and a run that could not be compared at two boundaries in a row (Gate B, #4825).
- Paper, Live (fix): a run's equity counts a funding settlement stamped on a minute's end from the next minute, as the
  replay's account does. Binance stamps its 00:00 settlements on the whole second, so every comparison over a
  midnight with a position open had one unexplained equity minute.
- Live gates each bar, funding settlement, metrics row and source timer as the close ordering hands it to the source: a
  close's later bar is decided on as its own type and an event due with it on no bar, not as the bar that brought them,
  and a minute's alert hands nothing once a stop was asked for, nor a bar of the type a held entry was decided on (#5117). Paper holds a metrics row the Feed hands over
  while a bar is still held until a dispatch after that bar's callback ran, so it sees the fills the bar's orders caused,
  as in a replay (#5123). `paper compare --preliminary` links the market's klines and reads, past each contract's last
  stored kline, those of the periods whose histories the run received from public REST, so such a source compares
  instead of refusing `KLINE_INTERVAL_NOT_HELD` (#5119).
- Paper and Live hold a close until its longer periods come from the first close after a subscription on, since a
  subscription counts its close at or before it as come (#5118); a close handed before its minute's alert cancels that
  alert, so a Paper checkpoint or stop no longer refuses on the leftover `boundary-` timer (#5116); and a declared kline
  period with a warm-up count of 0 is checked for `KLINE_INTERVAL_NOT_HELD` like the others (#5120).
- Fix (market): `market import-klines` takes a window no kline archive holds yet from public REST instead of storing
  nothing (#5121); a kline REST settles is counted under `rest` only, and `checked` leaves out `unlike_minutes`, as
  `--help` says (#5126).
- Fix (market): `market bars --timeframe <interval> --limit N` returns an empty page with `next_start` for a page
  before the contract's first stored kline instead of refusing `KLINE_INTERVAL_NOT_HELD` (#5124).
- Fix (market): `market follow` keeps a longer interval's kline archives in the cache until the kline table holds
  them (#5126).
- Fix (deploy): the v0.7 cutover rebuilds a market holding bars but no universe members yet (#5125).
- Fix (market): extending the open month restates a stored LAST minute at a placeholder of the month now, or the minute
  on either side of one, where public REST gives it, as an import of the whole month at once stores it,
  and keeps as stored a minute only an earlier import's placeholders settled. A placeholder at a new day's first
  minute, or a stored placeholder the added days no longer count as one, no longer refuses `MONTH_EXISTS` and halts
  bars in `market follow`; any other difference still refuses (#5122).
- Fix (market): `market import-klines` replaces a stored archive kline that public REST settles now because the minutes
  under it were restated, instead of refusing `MONTH_EXISTS` (#5122).
- Fix (market): a bar import finds placeholder minutes across every contract eligible in the month, whichever ones
  `--symbols` names, and none where fewer than 10 liquid contracts hold the minute, so a subset import stores the rows
  an import of every contract does; a `--symbols` import now downloads every eligible contract's LAST minute archives
  of the month (#5131). The import reports `placeholders_unsettled`: new placeholder minutes that keep the archive's flat
  row because public REST answers nothing of them (#5132).
- `paper compare --preliminary` reads the periods the run's source declares in WARMUP on the run's image, with the image's
  own loader, as its replay reads them, and fetches the klines of each from public REST past the market's last. A period
  declared with no history, which the run's warm-up record does not hold, now has its klines too, as the replay
  streams them (#5128).

## 0.7.0 (2026-12-08)

- Breaking (market): the market stores exchangeInfo's terms only. A coin exchangeInfo no longer lists trades on
  `inferred` increments computed at use from its first stored month of LAST minutes (the same rule the import used, so
  the values are the same), observed at its first minute; a bar import no longer reports `inferred_terms`, and a
  universe month's candidates include every contract traded in its look-back. A backfill of a delisted coin's earlier months
  recomputes its terms from the new first month. A stored `inferred` terms row now fails the terms file's row rules,
  and reading one refuses `CHECK_FAILED` (the import, an export or coverage of that contract, the quote import). Upgrade: the 0.7.0 cutover rebuilds the market or rewrites `instrument.parquet` without its `inferred` rows (30 rows in today's market, #5095)
  (docs/plans/venue-klines-20261208.zh.md, step 6).
- Breaking (replay, Paper, Live): a source's bars of a period its `WARMUP` declares are Binance's own klines,
  `{instrument_id}-{period}-LAST-EXTERNAL`, the warm-up history's type, stamped 1 ms before the bucket ends
  (`ts_event // period` is the bucket); subscribing to a native `-LAST-INTERNAL@1-MINUTE-EXTERNAL` aggregation is
  `SUBSCRIPTION_OUTSIDE_CONTRACT`. The replay streams the export's klines; Paper and Live subscribe to Binance's. The
  native aggregation, its 5 s build delay (`history.BUILD_DELAY_US`), the warm-up of the minutes of T's bucket and
  the wait for that bucket's start in the export are gone, so an instance's T and the first bar it sees change, and
  `paper compare` and `live compare` replay from T rather than from T's UTC day. At a bucket's close the replay hands a
  contract's minute bar, then its klines closing with it (the shorter period first), then the timers, funding and
  metrics due then; Paper and Live hold a kline and those events until what precedes them has come, at most until the
  contract's next minute (`engine.boundary`). A Paper recovery back-fills Binance's klines of the buckets it missed.
  The upgrade drops: sources subscribing to `INTERNAL` aggregations (rewrite them to the `EXTERNAL` type), Paper
  checkpoints whose sources did, and the research done on aggregated bars; it restarts on the new ledger. This
  supersedes #5083's bucket rule `(ts_event - 60 s) // period`.
- Breaking: four stored columns nothing read are dropped, with their insert triggers. Research ledger schema
  generation 3 drops `trial_capture.created_at` (#4690). Paper database schema generation 2 drops `paper_file.sha256`,
  `paper_seal.created_at` and `paper_source.created_at` (#4201, #4690). A generation 2 research ledger or a
  generation 1 Paper database is refused with `SCHEMA_MISMATCH`; the upgrade starts the new line's ledger and Paper
  database, and no migration carries old data over. A seal's file hashes are still computed from the content when it is
  written, and a capture's time is still its trial's and its evidence bundle's `created_at`.
- CI (fix): the four slow modules the test order left out (`test_delisting`, `test_own_margin`, `test_history`,
  `test_calibration`) start first and alternate between the two parts, and a Live loopback module the order does
  not name still starts before the rest (#4943). A test the `quality` run skips fails it unless another workflow
  runs that module's skipped tests; `quality` pulls the published replay image, so the real stage-container
  memory-limit test runs there instead of skipping (#4944).
- CLI (fix): `replay report --directory` without `--trial-id` refuses `--review`, `--reproduction`,
  `--reproduction-trial`, `--tables`, `--exposures` and `--at` (`USAGE_ERROR`) instead of ignoring them (#4969).
- CLI (fix): `ledger service` refuses an option its action does not read (`USAGE_ERROR`): the run options on start,
  stop, status and check, `--controllers` on start, stop and status, `--ledger` on run (#4970).
- CLI (fix): `paper defaults` no longer takes `--ledger`, which it never read; `paper serve` stops passing it (#4971).
- CLI (fix): a non-finite number prints as `null`, so every result is JSON (RFC 8259) (#4973).
- Registration (fix): `source review` checks that the trial is a precheck of the named candidate on the named image
  inside `precheck.record_review`'s one writer connection, after resolving the image with no connection open; the
  command no longer repeats the review body check or reads the trial with its own SQL. `evidence add` refuses an
  empty bundle before it connects (#4972).
- Deploy (cleanup): the IDE image no longer declares `/data/agent` a volume, and the release host no longer mounts a
  tmpfs there to keep Docker from leaving an anonymous volume per Web; the workstation mounts its named volume
  explicitly and the release host's Web runs no chat service (#4932).
- Deploy (fix): the release host's Web no longer mounts the market directory or gets a market profile, and answers
  `/api/market/local` (the Market page's held contracts, which that Web never shows) 409 `RESEARCH_ON_WORKSTATION`
  rather than starting a `market coverage` process; Paper and Live keep their own market mounts (#4931).
- Replay (feature): a declared WARMUP history of a longer period is Binance's own klines of that period, which the
  export writes for every interval the market holds (`{id}-{P}-LAST-EXTERNAL`) from the contract's start, instead of
  daily bars the export derived from the minutes and other periods the runner derived from the window's minutes. A
  history of a longer period no longer waits for `--start`, so an instance may start earlier than before, and a daily
  history's volume is Binance's own. A declared period the market does not hold is `KLINE_INTERVAL_NOT_HELD`, naming
  the `market import-klines` to run. The export receipt no longer counts `daily` bars. `market bars --timeframe`
  reads any stored kline interval (3m to 1d) instead of derived daily bars. Inside the window the subscription is
  unchanged: the engine still aggregates the minutes (docs/plans/venue-klines-20261208.zh.md, step 3). A contract
  whose export holds no kline of a declared period (listed or resumed less than a period before the end) gets a
  limitation as before. Upgrade: a market holds no klines until `market follow` imports the prepared intervals (15m
  to 1d) for every bar month, oldest first (measured about 4 to 5 hours for a full market); until then the IDE's
  daily chart and a replay declaring one of those periods refuse `KLINE_INTERVAL_NOT_HELD`.
- IDE (fix): `ide.py serve` without npm on PATH no longer advises building the page by hand, which wrote no stamp and
  so never satisfied the next start; it says to put npm on PATH. The IDE README's dev steps install the page's
  dependencies first, name what makes serve rebuild, and point to `--help` for serve's options (#4940).
- CI (fix): a pull request that changes only the tests `check-native-runtime.py` runs in the built service image
  (Live, Paper's controller, the research mirror) or a test module they import now runs `ide-image`, so those tests
  run on both architectures before the merge (#4936).
- IDE (fix): a Paper or setup action whose token header is not ASCII is refused 403 instead of dropping the
  connection; with no live graph page (a phone, the release host's Web) `/api/lines` and `/api/readings` read the
  ledger head once a poll interval instead of on every request; a read under way when a replaced history drops the
  kept reads is no longer kept; an agent deleted while its test runs answers 404 `AGENT_UNKNOWN` instead of 500
  (#4986).
- CI (fix): the IDE image's native check starts its chat service and Market overview as the entrypoint does and waits
  until each listens, so an image whose service cannot load is refused before it is admitted (#4939).
- Market (fix): `market follow` skips only the kline interval a contract's month refuses with a source conflict, and
  still imports its other intervals. BTCUSDT's stored minutes of 2023-11-10 16:00 UTC differ in price from Binance's
  hourly kline (#5091), which skipped every interval of BTCUSDT 2023-11, daily klines included.
- Paper and Live (change): the shared node builder no longer makes a builder it throws away nor sets the data engine
  twice when a Catalog is given; Live drops `with_reconciliation(True)`, which its execution engine configuration
  replaced (it already sets `reconciliation=True`) (#4919 items 1 and 2).
- Live (change): the Live control (`live serve`) no longer loads Nautilus, at start or when it prepares a launch: the
  drawdown brake's ceiling moved to the control's own module, the universe file reader (`read_universe`) to
  `engine.config`, and the entry limit is read where the runner admits an entry. Measured in the release image, the
  control's import fell from 94 to 31 MiB RSS (#4920). The replay closure's files changed, so the runtime image is
  rebuilt; replays are unchanged.
- Market (feature): a `kline` table holds Binance's own LAST klines of 3m to 1d, one file per contract month, imported
  through each contract's stored minutes by `market import-klines --month --intervals` from the same archives and REST
  as the minutes. A kline whose bucket holds every minute must have the open, high, low and close those minutes give
  (`SOURCE_CONFLICT`); volume is not compared. `market follow` keeps 15m to 1d current without being asked, and any
  other interval once the market holds it. Nothing reads the table yet (docs/plans/venue-klines-20261208.zh.md, step 2).
  `market import` no longer reads the exchange's daily klines to report derived-vs-exchange findings: its
  `derived_findings` key is gone.
- CI (cleanup): a main build of `trade-ide`, `trade-service` and `trade-docker-api` no longer moves a `main` tag that
  nothing reads; releases pin digests, and each main build keeps its `sha-REV` index (#4941).
- Engine (change): the replay venue's starting balance and an exported instrument's minimum notional are made with
  `Money.from_decimal` instead of passing through a float (the amounts are unchanged), and the replay's margin copy
  of an instrument keeps its native `tick_scheme` (#4919 items 3 and 10).
- Paper (fix): the runner logs a running checkpoint deferral only once it has lasted 60 s without a published
  checkpoint, then once per reason, and says when publishing resumes; a deferral the next attempt clears no longer
  fills the Paper page's runner log with one identical line a minute (#5037).
- IDE (fix): closing the phone's Run paper sheet no longer stops the Research tab's readings poll, and on the desktop
  the toolbar's version and line menus no longer stop each other's: the poll stops only when nothing follows it
  (#4985).
- Release (fix): `release-ready` also decides again when `runtime-image-sbom` or the `release` run ends. Their checks
  land on main's head, and one still running when a version's commit was decided withheld it with nothing to wake the
  decision again but the schedule, which GitHub runs hours apart (#4934).
- Release (fix): a release-host tick that keeps its version now says why ("Nothing to release from deploy-ready (its
  newest version is running, withheld, not ahead of it, or failed here before)") instead of "No newer successful main
  image", which named neither the channel nor the cases it covers (#4941).
- Runtime (change): Paper's and Live's side of the warm-up (the prime, the read at T and its wait, the first live
  minute's check, the warm-up log and the REST read threads) moved from `engine/history.py` to the new
  `engine/warmup_venue.py`, the contract-terms checks from `engine/config.py` to the new `engine/contract_terms.py`,
  and the cache reports Paper and Live write to `engine/realtime.py`; `engine/warmup_log.py` left the replay image.
  A Paper or Live fix there no longer rebuilds the replay image or moves research's runtime identity. This change
  rebuilds it once; replays are unchanged (#4921).
- Replay (fix): `replay run` reports the commit that sealed its run (`ledger_commit`), including the invalid run of
  a capture refused for size, instead of the head it read afterwards, which a concurrent ledger write could have
  moved (#4968).
- Report (fix): `research unchanged` answers changed when a failed source review lands on a source with the same code
  (a comment or layout twin) as one of the line's sources, which masks the line's runs (#4949).
- Report (fix): `validation report` lists the bound run's sealed and availability limitations (#4950).
- Report (fix): `research state --line L --full` counts the line named in `facts.counts`, so its comparison table and
  multiple-testing reading are those of that line when several lines are open (#4951).
- Report (fix): `replay report` (with its annual-return interval and `--tables`), `research compare` and `validation
  report` read each run from the ledger once instead of two to four times: each runs inside
  `db.reusing_pinned_reads`, which an inner block now joins instead of starting afresh (#4952).
- Runtime (change): `runtime` sits below `market` and `ledger` in the package layers; the runtime identity's fields and
  its digest-pinned shape check (`runtime.identity.IDENTITY_FIELDS`, `pinned_identity`) live there once instead of a
  copy in `ledger/execution.py` (#4957).
- Runtime (fix): Paper and Live refuse a runtime image that is not the execution image (`RUNTIME_NOT_EXECUTION`,
  read from its `org.opencontainers.image.title` label) before a run row or a Live manifest is written, and Live's
  main-build check also compares every `engine/*.py` file of the image with its build revision, the execution code
  the replay probe leaves out (#4954).
- Runtime (fix): a digest reference resolves to that digest when the local image carries several manifest digests
  (a manifest list's and its own), as `RUNTIME_DIGEST_AMBIGUOUS`'s next action says; a tag still needs exactly one
  (#4955).
- Runtime (fix): the runtime's docker client calls (inspect, pull, the identity probe) get only the docker client's
  own environment variables, as Paper's and Live's do (#4956).
- Runtime (fix): a container name Docker would not accept (one read as an option among them) and a stage memory limit
  that is not a positive number of bytes (Docker reads 0 as no limit) are refused `ARGV_INVALID` (#4958).
- Services (fix): the IDE, Paper and first-run services refuse a POST whose body is framed by `Transfer-Encoding` or
  by more than one `Content-Length` (400, and the connection closes) instead of reading a chunked body as empty and
  leaving it on a kept-alive connection; a request with a second `Host` or `Sec-Fetch-Site` header is refused as
  untrusted instead of being judged by its first (#4963).
- Profiles (fix): a command that names no market refuses `LEDGER_UNKNOWN` when the profile directory holds more than
  one active market profile instead of taking the first by name, and `ledger init`/`market init` refuse
  `PROFILE_EXISTS` over a dangling link of the profile's name (#4965).
- Engine (fix): a strategy's subscriptions are refused unless the runtime contract serves them, judged against every
  native `subscribe_*` and `request_*` of the installed `Strategy` rather than a hand-kept list; `request_instrument(s)`,
  `subscribe_instrument(s)`, `subscribe_signal`, `subscribe_socket_state` and `subscribe_topic` now end the run with
  `SUBSCRIPTION_OUTSIDE_CONTRACT` (#4917).
- Deploy (fix): `deploy/update.sh` holds, as the release host does, while the channel withholds the version the
  workstation runs; it moved back to the version before (#4935). `--revision` still names a version, and a pending
  data generation cutover still goes on.
- Deploy (fix): `deploy/update.sh` moves the workstation with the update code of the version it moves to: when the
  checkout's `deploy/*.py` differ from that version's, it runs that version's own, read from the channel's Git source,
  as the release tick runs each version's own control code. A checkout behind or ahead of the admitted version no
  longer decides its move (#4936).
- IDE (change): `ide/web` no longer installs `@huggingface/transformers`, which it used only for types (the page loads
  the runtime from a CDN); the translation worker declares the few types it uses. An install of the page's
  dependencies drops from about 737 MB to 266 MB (`onnxruntime-node` and `onnxruntime-web` are gone); the built page
  is byte-identical (#4938).
- IDE (change): the page's research sync (Sync DoltHub in the ledger menu, its status-bar item and the phone
  Research tab's sync line), the `trade-research-sync` meta, `ide.py serve`'s `/api/research/` forward and the
  research mirror's POST are removed: no deployment showed them (the only mirror is the release host's, whose
  execution-plane Web refused the sync). The mirror still syncs itself every 60 s, and `--research` still gives the
  page the mirror's head. The release host's `/api/research/sync` answers 404 instead of 409.
- Deploy (change): the IDE image's entrypoint chooses its services from `--execution-plane` alone: with it (the
  release host's Web) it starts neither the chat service nor the Market overview. The `TRADE_IDE_CHAT` and
  `TRADE_IDE_OVERVIEW` switches are gone; the release host no longer sets three switches that must agree.
- Paper (change): a Paper start is admitted by what the host it runs on has, not by a fixed 3584m budget. The new
  run's limits must fit in the host's available memory, less what a release handoff takes, what a Live daily comparison
  takes while a Live run runs (its child counted at its 2 GiB limit until measured), and how much the Paper and Live containers already running may still grow (each one's
  limit less its use now, read through `docker-api`'s new stats call, whose pin moves here). `TRADE_PAPER_MEMORY`, when
  set, only caps this ledger's reservations further; where the host cannot be read (a macOS shell) it or the 3584m
  default still applies alone. `PAPER_MEMORY_FULL` names the derived numbers. A runner's CPU limit is its share of the
  host's cores less one among the Paper and Live runners running with it, never under 2.
- Deploy (change): a release's handoff headroom is the measured peak of the containers a handoff runs side by side
  (candidate Web, Paper control and Live control, 1 051 MiB on v0.6.15) times 1.5 plus the Live idle inspection's
  256 MiB, 1 856 MiB, instead of 2 048; the release's wait names it.
- Deploy (change): the Paper controller's Docker API proxy (`docker-api`) also passes `GET /containers/<name>/stats`,
  read-only (POST stays refused). The deployed proxy runs the digest pinned in `deploy/compose.yaml`; the pull request
  that moves that pin also adds its one caller, Paper's admission reading the memory containers use now.
- Replay (fix): the stages of a comparison's replay (Live's daily comparison and `live compare`, Paper's comparison)
  and of Live's replay at a wallet are limited as a research replay of the same contracts, months and fills is
  (`replay.history.reservation`: twice the measured stage model; 209 contracts over two months get about 4.3 GiB),
  not the workstation's 16 GiB. A stage killed at that limit is replayed once more at the whole limit, as a research
  history test's segment is, so a replay that fills far more than its run is never refused for the sized limit
  alone (#4929).
- Live (fix): a comparison of a restarted run reads the orders of a process that began after the newest native
  reports (still running, or killed before it wrote its own) from the journal; it read only those reports, so that
  trading start had no Live orders and each of its replay decisions showed as unexplained (#4997).
- Live (fix): a wallet replay names its stage containers after its Live root (`trade-live-wallet-<root key>-…`) and,
  under the root's `wallet-replay.lock`, force-removes the two containers of exactly those names before it starts, so
  a stage a killed attempt left (still running or not) no longer fails the next replay. The daily pass and
  `live compare` name their stages `trade-live-compare-<root key>-…`, and the daily pass removes only its own root's
  leftovers (#4998).
- Live (fix): a daily comparison that waits for the market's import (`COMPARE_UNCOVERED`) between two failed days
  keeps the failure count, so the second day still sends the repeated-failure alert; it restarted the count at 1
  (#4999).
- Live (fix): the daily comparison, the replay at a wallet and Live's Paper comparison hand the replay the named
  market profile Live's admission uses; without its name the replay's export raised `KeyError: 'name'`, so every
  daily comparison ended `failed` / `error` before its replay started (#5026).
- Market (fix): an export reads with no more processes than the CPUs its container may use (its cgroup's CPU quota),
  at most four as before. Each process keeps about 0.5 GiB after reading a bar file, so Live's daily comparison
  container (one CPU, 2 GiB) was killed on a 209-contract pool; a workstation's export keeps its four (#5028).
- Live (fix): the daily comparison container's memory limit grows with the span it replays, from the earliest
  warm-up of a trading start reaching into the week (`runtime.container.compare_child_mib`; measured: 951 MiB at 8
  days, 1149 MiB at 30, about 9 MiB a day). When the host cannot give that much, no container starts: each run's day
  fails `LIVE_COMPARE_MEMORY` instead of being killed. Live runner containers carry `trade.live.since` and
  `trade.live.created` labels, from which Paper's admission reserves the same limit (a runner without them counts a
  year) (#5028).
- Paper and Live (fix): a comparison group whose first input defect is a late aggregated bar names it as its `first`
  evidence (#4964).
- Paper and Live (fix): `paper compare` and `live compare` read each contract's archived minutes once (the coverage
  check reads only the last minute), and the archived MARK bars and the run bars' price precision only when a minute's
  equity difference is otherwise unexplained (#4966).
- Release host (fix): a control handoff keeps every older `control/<revision>` directory that a container, running or
  stopped, still bind mounts a file from. Edge's Caddyfile and OAuth2 Proxy's settings come from the version that last
  moved those services, which may be two handoffs back while Live or Paper keeps the move waiting; deleting it left a
  restart or reboot unable to mount them (#5017).
- Deploy (fix): the cutover into v0.7 archives every deployment's market directory (but its lock) and market import
  builds it anew from the deployment's range, whatever its universe rule (#5095). v0.7 stores months already held
  differently: 1-minute klines from both archives with REST settling them (#5091, #5096), which corrects 2023-11,
  2024-10 and 2025-01. A later line rebuilds again only when its own import does the same (`market/files.py`
  `REBUILT_LINE`). Upgrading drops the old market from use: it stays in the archive until the next generation.
- Market (fix): on Binance incident days the minute just before and just after a run of placeholder minutes is public
  REST's for every contract (the archives hold it with part of its trades), and a kline of a longer interval whose
  price differs from the stored minutes is REST's, which Paper's and Live's warm-up reads; `SOURCE_CONFLICT` only when
  REST holds none. `market import-klines` reports `unlike_minutes`, the REST klines stored that still differ from the
  minutes (#5095).
- Release host and workstation (fix): a version whose schema differs from the ledger's waits for the mirror to fetch
  `main` (`wait:generation:<revision>:mirror`) instead of saying it changes the schema within the host's line and
  cannot be deployed; `deploy/update.sh --check` on a ledger that has not published says the check comes once it has,
  instead of refusing (#5018). Whether a schema change needs a new line is judged once the ledger's line is known.
- Research (fix): `judgment add` refuses `SUBJECT_UNKNOWN` for a trial or registration of another line (a trial of no
  line, such as an explore or precheck, stays a subject of any line's judgment), so a judgment filed on one line no
  longer lifts another line's `INTERPRETATION_REQUIRED` (#4982).
- CI (fix): rerunning an image workflow on a commit whose images a channel already admitted leaves that commit's
  `sha-REV` platform index alone instead of republishing it with the rerun's digests, so workstation updates to that
  version keep finding their CPU's image of the admitted amd64 digest (#5029). A publish that cannot read the
  `deploy-ready` and `main-ready` channels fails instead of overwriting.
- Paper (fix): a run whose equity reached zero seals: the daily return of each day after it is 0 instead of a
  division by zero that stopped the seal and the live readings (#4983).
- Paper (fix): `missing_bars` counts each contract's missing bars on their own; one contract's off-grid bars no longer
  offset another's missing ones (#4984).
- Paper (fix): the Paper database's writer may DELETE only from `paper_file`, `paper_seal` and `paper_run`, the tables
  `paper delete` removes a run from; a database created before keeps its grants (#4984).
- Ledger (fix): a replayed `seal_capture` with other table hashes than the stored capture refuses `BUNDLE_EXISTS`, and
  a replayed reseal names the commit that wrote it (#4984).
- Live (fix): a socket's second and later outages of a minute or more send `connection_lost` again; only its
  first one did, because a reconnect never cleared the earlier notice.
- Live (fix): the periodic venue comparison reads a run's orders for the orphan check only after a missing bar
  with no position open, and then only the unclosed ones, instead of every order the run ever sent, every 300 s.
- Live (fix): a running run's hourly key check reads Binance with no account lock held and takes the lock only to
  journal what it found: on a stalled network that read (up to minutes) held the lock that STOP, the Live page's
  reads and the release's health probe wait for (#4995).
- Live (fix): the launch page's reads of a whole-pool candidate answer (#4911). The closing history test check (Live's
  history read, preparation and a validation registration) reads only the decided source's runs of its line instead of
  every participant's, with the same decision: on the workstation's ledger `cs_funding_carry_pool@20` took 1.2 s and
  319 MiB peak instead of 10.3 s and 673 MiB (6 runs loaded instead of 223). The control's history read waits and
  runs at most 60 s, then answers 503 `LIVE_RECORD_UNAVAILABLE` and the page asks again. A read's refusal answers
  400 with its code (404 `LIVE_SOURCE_MISSING`, 503 only while Live cannot read), not 503. The evidence and Paper
  reads take any number of contracts, as a preparation does (the path admitted 100). The page offers the contracts of
  the last research replay that the current month's universe holds and names the rest, as Paper offers them.
- Live (fix): a preparation reads the ledger, Docker and the control's wallet replays before the account lock is
  taken, and holds the lock only to check the request again and publish the staged run, so STOP and the Live page no
  longer wait behind a preparation (up to minutes). A refusal met while staging is still reported after the request's
  own checks, as before (#4995).
- Live (fix): the Live page's Paper reconciliation answers the candidate just asked about before comparing again the
  up to 31 candidates asked before it, instead of after them (#5000).
- Live (fix): during a release handover on a host without the Agent (since v0.6.15), the previous version's Live
  control keeps its maintenance (restarting an interrupted run, key checks, recycling) and notification settings: it
  read a release transaction that names no Agent as unknown and refused them `LIVE_RELEASE_UNAVAILABLE` (#4991).
- Live (fix): an egress whose creation was cut short before it joined Docker's bridge no longer makes every Live
  action and release check refuse `LIVE_ACCOUNT_OWNED` until it is removed by hand: the account inventory reads it as
  the run's own, which its next start finishes (#4992).
- Live (fix): a run's containers are verified against the network created since its last removal, as its start
  reads it, instead of refusing `LIVE_IDENTITY_CHANGED` against the removed network (#4993).
- Live (fix): a preflight of a run that was already started (interrupted or unresolved, possibly holding the account
  and exposure) is refused `LIVE_RUN_MISSING`; it took the run's latest launch, ending its automatic restart and hiding its
  unresolved notice (#4994).
- Live (fix): a long run's page and daily summary keep each working order and open position, however many order and
  position events came after it, and no longer show the run's first order or position as still open once its end
  left the rows read: the journal reader keeps the rows of each order and position not ended, not the first of all
  of them (#4996).
- Live (fix): the daily summary's `Fills` counts every fill of the day in the run's journal, not only those among the
  latest 200 order rows the page shows, and the "entries are open" notice follows a long closed spell whose held
  entries outnumbered those rows (#5001).
- Market (fix): a bar import reads both Binance 1-minute archives, monthly and daily, for every day. A minute
  the two hold differently is taken from public REST, which must give one of the two rows (`SOURCE_CONFLICT`
  otherwise). Before, a month with a monthly archive never read its daily ones, so BTCUSDT and STEEMUSDT
  2023-11-10 stored the monthly archive's wrong minutes (#5091). A bar import now downloads about 30 times as
  many archives. Months already stored are unchanged; the stored 2023-11 is corrected at the 0.7.0 cutover (#5095).
- Market (fix): the export cache key covers the universe months a market day reads, whose member months the export
  writes into `export.json`; a membership file changed alone no longer serves a cached export with the old months
  (#5010 item 1).
- Market (fix): `market follow` asks for a bar month's daily archives only when its last day closed within `LAG_DAYS`;
  a month closed longer ago is imported without listing them (#5006). A contract's later metrics months wait while an
  earlier month still waits: for a day closed within `SETTLE_DAYS` and not yet published, or for an import or
  download that is retried next round. Before, only the later days of the same month waited, so the newest market day
  could pass a month-end hole that fills in later (#5007).
- Market (fix): a bar import places the month's funding and terms before its universe members and the bars last, so a
  crash between two renames can no longer name a month's last market day before the terms it reads (#5004). The
  import lock removes every file the import and its quote or aggTrades workers wrote and did not place, also when the
  import is refused or interrupted, and releases the lock only after the workers have stopped (#5005).
- Market (fix): a bar import finds a month's placeholder minutes first: minutes at which at least a fifth of the
  liquid contracts' LAST archives hold flat zero-volume rows, as on Binance incident days, where both archives agree
  and public REST holds the trades. Each contract flat at such a minute stores REST's row (#5096). A normal month asks
  REST nothing. Months already stored are rebuilt at the 0.7.0 cutover (#5095).
- Market (change): `market.sources` imports only the standard library; the Arrow kline tables it built
  (`archive_table`, `rows_table`, `KLINE_SCHEMA`) moved to `market.series`. Reading published funding and marks
  through it (`run_journal.published_settlements`) no longer loads pyarrow and numpy into a Paper or Live controller
  (45 MiB resident, measured); a Paper seal still loads them through `engine.audit` (#5009).
- Market (fix): an export whose prices from the window's start lie on the terms' tick trades on that tick written at
  the export's price precision (a tick of `1` over history needing one decimal is `1.0`), as Paper and Live trade; it
  was widened to the precision's finest step whenever the tick was written with fewer decimals than the history
  needs, and reported `price_precision_widened` (#5008). On the market today this changes only YFIUSDT (tick 1, prices
  off it until 2021-09-04 20:09 UTC): a reproduction of an existing pool run that includes YFIUSDT on a window starting
  after that now exports YFI at tick 1.0 instead of 0.1, so it gets a different export fingerprint and slightly
  different YFI order and fill prices. Paired native replay (same image, YFIUSDT March 2024): the same 167 orders and
  140 fills, fill volumes, exposures and funding; 130 order and 33 fill prices on the 1.0 tick; final equity
  99,259.04 → 99,252.83 USDT.
- Release host (fix): a failure notice Telegram refuses for the bot token or chat (HTTP 401, 403 or 404: a revoked
  token, a blocked bot) waits with every later one and is sent once a new token or chat is saved on the Live page,
  instead of being marked sent and dropped; only a refusal of the message itself is final (#5021). A settled tick's
  image cleanup asks GHCR for one anonymous token instead of one per unused runtime image (#5022).
- Paper (fix): a comparison of a run (`paper compare`, the controller's compare, Live's reconcile) holds the run's own
  lock (`paper-compare-<id>`, the ledger's advisory lock, as `paper seal` does) and first removes the two stage
  containers of exactly its run's names: two comparisons of one run killed each other's stages, and a killed one's
  leftovers failed the next (#5081). A second comparison of the run waits up to 120 s, then is refused
  `PAPER_LIFECYCLE_BUSY`.
- Paper (fix): the recorder's timer checks the native cache, the recovery deadline and contract breaches before it
  releases the entries whose terms read is done, so an entry read on the tick the cache died or a contract was
  breached is journalled as not sent instead of reaching the Sandbox (#5014).
- Paper (fix): `paper resume`'s per-source limit of three recovery launches an hour counts a sealed run's launches
  from its stored `launches.jsonl`; sealing removes the run's directory, so a source's earlier sealed run counted
  none and a crash-looping source could be resumed again within the hour (#5013).
- Release (fix): a Paper controller rollback holds the lifecycle lock with the previous controller's image, not the
  failed candidate's: a candidate image that could not run the barrier left the Paper API frozen and the release
  journal open at every tick. After a generation cutover the candidate's image still holds it, as the previous one
  cannot read the new ledger (#5011).
- Paper and Live (fix): the native cache keeps only the newest quote, trade, mark price, index price and funding
  update of each contract (`tick_capacity` 1) instead of Nautilus's default 10,000. The one-second mark and funding
  streams no longer grow a runner's memory for 2.8 hours (#4915).
  Measured on a 200-contract Paper pool over 3.5 hours: the runner levels at 503 MiB instead of 884.
- Paper (fix): checkpoint cuts, pauses and the stop sequence look only at the unclosed orders (the native open,
  in-flight and emulated indexes) instead of building every order of the run, and read the Sandbox account's
  calculation mode directly instead of serializing the account with all its events (#4918).
- Paper (fix): a disk error writing the recovery's dirty marker on the stop timer stops the run as a journal failure
  (`PAPER_JOURNAL_WRITE_FAILED`) instead of escaping the node's timer callback (#4926).
- Paper (fix): the controller's stop request (`paper stop --request-only`, up to 900 s on a slow ledger) runs under
  its run's own lock, not the controller's: every other run's start, stop, delete and comparison went on waiting for
  it (#5012). A second stop of the same run still waits for the first's answer.
- Research (fix): `registration add` refuses a wrong control run, a missing or failed cited source review and a source
  with failed reviews before the market export and the image probe, not minutes later; a missing source bundle refuses
  `SOURCES_REQUIRED` on every path (it was `REGISTRATION_INVALID` when binding) (#4962).
- Paper (fix): a sealed run's stream derives its readings once per controller (the last eight sealed runs are kept)
  and later streams of it parse only the lines they send, as a running run's do, instead of every contract's bars
  again: on the release host's 0.75 CPU a 209-contract run's stream took 97 s at each page load and coin switch (#4910).
- IDE (fix): the Runs page draws a run that continues earlier ones once its own readings arrive, and its chain's
  earlier runs join it when they are read, instead of a skeleton until all are; a failed read of an earlier run is
  asked again 15 s later rather than never (#4910).
- IDE (fix): the Paper toolbar's elapsed time is the shown run's own, not counted from its chain's first run (#4912).
- IDE (fix): an execution-plane page asks for no Agent or Market service (no `/api/agent/health` or
  `/api/overview/health` 404s), shows no "Locate in graph", and says in Details that a version's research record is
  read in the workstation IDE. Its desktop opens the run the address names (a phone's Copy link), else the newest
  paper run still going, else asks for a version or run in the toolbar (#4913).
- IDE (fix): a paper run opens on the contract its listing says it holds rather than its first one and then the held
  one, and its own journal is read only by the stream the page follows, not a second time for the chart's stretches:
  opening a continued pool run asked for 8 streams, 5 of them dropped at once; now one per run of its chain (#4910).
- Research (fix): a validation replay (`replay run --validation`) hands the image's build revision to its main-build
  check; it refused `RUNTIME_NOT_MAIN` on every real image (#4959).
- Research (fix): `registration add` and every replay refuse a reserved runner option (`RUNNER_OPTION_RESERVED`) and a
  window out of order (`WINDOW_INVALID`, `--start <= --trade-start < --end`) before the market export (#4961).
- Research (fix): `replay explore`, `replay precheck` and `replay reproduce` remove their new `--output` directory
  when the trial's write is refused, so the same `--output` can be given again (#4967).
- Replay: a stage container that the kernel kills at its memory limit is refused `STAGE_MEMORY_LIMIT` even when Docker
  leaves `OOMKilled` false. An exited stage container with exit code 137 now counts as such a kill. Docker missed the
  flag on 18 of 120 such kills on a hosted runner, which also made the real stage-container test fail at random
  (#5105).
- Workstation (fix): `deploy/update.sh`, `python3 -m deploy.images --env` and `python3 -m deploy.live_demo` read
  `deploy/.env` as Compose reads it: an `export ` prefix and an unquoted value's ` #` comment are dropped, and an
  image pin written as `export KEY=...` is replaced instead of left beside the new line (#5019).
- Live Demo (fix): `live_demo up` removes the running control before it rewrites the control's snapshot, so a retry
  after an interrupted update no longer keeps a control that refuses every effect against the new snapshot (#5020).
- Release (refactor): the compose-service follow's Paper check answers only whether a Paper operation is in progress;
  the set of runs with a recovery failure it also returned was always empty, since only an ended or unsealed run, which
  it waits for, carries one (#5016). No behaviour changes.

## Earlier versions

Versions 0.6.15 and earlier are in the
[changelog as of 74073c2c1](https://github.com/qOeOp/trade/blob/74073c2c176f541117345b86e1c69727d074479c/CHANGELOG.md#0615-2026-12-07) and in each
version's [GitHub release](https://github.com/qOeOp/trade/releases) notes.
