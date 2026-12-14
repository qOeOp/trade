# Changelog

The version is `pyproject.toml`'s; `python -m cli.main --version` and the IDE's About name it beside the commit.
A version is what releases to the author's host ([`deploy/remote/README.md`](deploy/remote/README.md)): CI admits
the commit of the highest version tag on `main` to the `deploy-ready` channel the host reads.
A merge only reaches `main-ready`, the staging channel every checked `main` build goes to. Shipping a version is the
user's call each time.

To release a version, start the `release` workflow with it (Actions, release, Run workflow, or
`gh workflow run release.yml -f version=X.Y.Z`); starting it is the owner's release decision, and everything after is
automatic. The version must be above the newest released one. The workflow opens the bump pull request, which raises
the version in `pyproject.toml`, follows it in `uv.lock` and runs `python .github/scripts/changelog-release.py X.Y.Z`
(every `changelog.d/` entry moves under the version with today's date, breaking entries first, and the files are
deleted; when `pyproject.toml` already carries the version, the entries join its section), and sets it to merge once
its checks pass. It then waits until `main-ready` admits the commit carrying that version, or until that commit's
push runs have ended and its checks and tested artifacts admit it as `main-ready` would, and creates the GitHub
release `vX.Y.Z` on it, with the version's section as notes, which creates the tag. The workflow releases at most one
version per UTC day, patches included: it refuses before the bump, and again before the release, while a version
released that UTC day exists. Only the owner may waive that, in an emergency, by starting it with `emergency` set to
the reason (`-f emergency=...`), which the release notes then carry. The bump pull request needs the
`RELEASE_TOKEN` secret ([`release.yml`](.github/workflows/release.yml) says why and which token).

A version's line is `v0.<minor>` before 1.0 and `v<major>` from 1.0; the line is raised exactly when the previous
version's ledger can no longer be used, and patch versions share their line. A version of a new line starts a new
data generation, even when its schema did not change: each deployment archives its ledger and starts the line's new
ledger, published as `main` of the one research repository after the old line's ledger is kept there as the branch
of its line's name, when it reaches that version
([`deploy/README.md`](deploy/README.md#updating), [`deploy/remote/README.md`](deploy/remote/README.md#a-version-that-starts-a-new-data-generation)).
So a version whose ledger schema generation (`SCHEMA_VERSION` or `PAPER_SCHEMA_VERSION` in `ledger/db.py`) or market
universe rule (`RULE` in `market/universe.py`, which the market directory records) differs from the newest release's
must raise the line: the workflow refuses a patch version that changes either
(`.github/scripts/release-generation.py`). It refuses one, too, whose entries hold a breaking Paper change (a `- Breaking` entry that names Paper): a version of the same line keeps open Paper runs going on their old runtime beside the new controller. Starting the workflow for a new line is also the owner's authority for its
new ledger.

A commit that changes only documentation builds no image and is never admitted, so its tag never reaches the host:
when the version was raised earlier and the bump changes only this file, the workflow releases the newest commit at
or before it that built the product images, which carries the same product.

The workflow then wakes `release-ready`, which admits the version once every check of its commit has passed and records
a GitHub deployment to `production`; the host switches on its next release tick. A version on a commit behind the
one the host runs is ignored. Its images are the digests `deploy-ready` records for it: the IDE, the service and the
execution runtime `trade-runtime:exec-sha-<commit>` ([Image versions](deploy/README.md#image-versions)); going back to
one is [Rolling back](deploy/remote/README.md#rolling-back).

## Unreleased

Each change not yet released is its own file in `changelog.d/`, so pull requests never edit the same
lines here. A pull request that changes behavior or an interface adds one file named after its branch
(`fix/paper-order-list` writes `changelog.d/fix-paper-order-list.md`) holding its list entries; a breaking entry
starts with `- Breaking`, and one that changes Paper names Paper on its line: it then ships only on a new line
(`.github/scripts/release-generation.py`).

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

## 0.6.15 (2026-12-07)

- IDE (change): the research graph service imports the product's standard-library `shared` HTTP helpers (its quiet
  server, the strict Content-Length read and the Unix-socket client Live's reconciliation also uses) instead of
  keeping its own copies; `ide` may import `shared.http` and nothing else, and no product package imports `ide`.
- Live (fix): a first start needs its reconciled Paper run to cross two UTC day boundaries, each with ten minutes
  after it; a shorter run refuses `LIVE_PAPER_UNRECONCILED` with the count (Gate A, #4825).
- Deploy (change): the Paper controller runs with `MALLOC_ARENA_MAX=2` on the release host and in the Mac compose.
  Each request thread no longer takes its own glibc arena and keeps that arena's peak. Measured in the release image
  after four waves of a page's concurrent streams: 134 MiB RSS instead of 477.
- Paper (change): the Paper controller (`paper serve`) no longer reads the market itself. A page's start defaults
  come from the new `paper defaults` command, and a running run's month files from the new `paper months` command.
  The controller runs either in a child, and runs `paper months` only once the market directory has a month the run
  lacks. So the controller never loads pyarrow, numpy or pandas. Measured in the release image: 39 MiB RSS instead
  of 205 after its months pass, and 267 MiB instead of 435 after a page's concurrent requests.
- Paper (change): the Paper controller (`paper serve`) no longer loads Nautilus: the run comparison loads it only
  where a comparison runs. Measured in the release image, the controller's import fell from 133 to 71 MiB RSS.
- Live (change): the Live pages mark the positions of a run not yet ended (unrealised P&L, stop distance) at its own
  venue's mark price, and its chart draws its own venue's one-minute candles, both read by Live control from
  Binance's public `premiumIndex` and `klines` (`live/prices.py`; a Demo run at Demo's prices) and served under
  `/api/live`, instead of the Market overview's prices and `/api/overview/minutes`.
- Deploy (change): the release host's Web no longer starts the Market overview (`TRADE_IDE_OVERVIEW=0`, about
  145–210 MiB): its Market page and phone Market tab are on the workstation only. The release probe of
  `/api/overview/health` is gone (the routed `/api/live` probe covers the Live pages' prices) and the tick's Web
  health notice probes `/api/live` in the overview's place.
- IDE (change): `ide.py serve --execution-plane` serves Paper, Live, the line list and each line's recommendation only;
  the research graph and every read behind it (`/api/view`, `/api/events`, `/api/history`, `/api/trial`,
  `/api/comparison`, `/api/state`, `/api/testing`, `/api/bars`, `/api/research/sync`) answer 409
  `RESEARCH_ON_WORKSTATION`. Its page opens on Runs; the toolbar's Version lists each open line's versions (the
  recommended one first) for Run paper and Live's launch, which shows a recommended version's research reading from
  the line list. It has no Line-close history page, Sync DoltHub or phone Research tab.
- Deploy (change): the release host's Web runs with `--execution-plane`, so it draws no research graph (its view cache
  and the 450–768 MiB graph and history reads). A release no longer warms a line's graph (`/api/view` until ready, up
  to 30 minutes): the candidate and routed Web must answer `/api/lines` instead. Research is read in the workstation's
  IDE.
- Deploy (change): the release host runs no Agent (about 85 MiB, and one 1 GiB candidate fewer at each handoff):
  no release creates one and the Web has no `/api/agent/`. The release that leaves a version that ran one stops
  it and starts it again only on rollback; the stopped container goes when that version's Web does. The release's
  `/api/agent/health` and `/api/agent/agents` probes and the tick's Agent health notice go with it; the public
  authentication probe reads `/api/paper/health`, `/api/lines` and `/api/live`; the settled comparison names a running
  Agent instead of requiring one; a return by hand names an Agent only for a version before this one
  (`deploy/remote/README.md`). The `trade-ide-agent` volume stays untouched.
- `release-ready` decides the newest version's commit on every run, whichever callback woke it: a newer main build's
  callbacks, or a non-push run's (CodeQL's schedule, a runtime-image dispatch), that replaced the release workflow's
  dispatch in the one pending slot no longer leave a version whose checks passed off `deploy-ready` until a manual
  dispatch (#4900).

## 0.6.14 (2026-12-07)

- Breaking: the release-bundle run mode of 0.6.10 is removed; the product runs only from its Git checkout. The upgrade
  drops `TRADE_RELEASE_COMMIT` and `TRADE_RELEASE_RUNTIME`: a root without `.git` is refused `STALE_CHECKOUT` again
  whatever they say, research and validation gates always check the checkout against `origin/main`, the default
  runtime is always the main tag, and the research build checks always read origin's history.
- `line history` prints flushed progress lines on stderr: the segments it will replay, and each segment's start and
  end with its outcome and how many are running and queued; its JSON on stdout is unchanged (#4691).
- CI's skill name check (`skill-names.py`) now refuses a relative Markdown link whose `#fragment` names no heading of
  the file it points to, in skills and in the package and governance docs, whose relative links it now also checks
  for a missing file.
- IDE (fix): `ide.py serve` imports the graph contract (jsonschema) only for `ide.py check`, so serving keeps to the
  standard library as documented.
- The Live control's 10 s passes no longer grow with the runs it keeps: an ended run whose resources are removed is
  read without asking Docker until its lifecycle journal gains a row, and its stop reason is read again only when its
  journal grows (#4778). The Telegram notifier writes `notify/state.json` only when it changed, and a run that never
  ends keeps only the sent keys of the fills among its latest 200 order rows (#4779). A Live runner's held and warm-up
  timers and an entry's account comparison read the open-order indexes instead of building every order the run ever
  sent (#4780). The Paper reconciliation probes each image's replay code once, whatever contracts are asked (#4781).
- Paper (fix): a running checkpoint cut takes at most a tenth of the runner's loop (a cut that took d seconds waits
  9d before the next; a cheap cut still comes every second, the pause's final cut is never put off); a data dispatch
  reads only the sources that hold a callback; the stop and a recovery parse only the journal lines that can be
  `resumed` or `bar` lines.
- `paper compare` and `live compare` keep a run's bars and kline events in compressed pieces on disk and compare one
  contract at a time, reading its archived minutes when they reach it: a 209-contract, three-day comparison peaked at
  1083 MiB and now at 33 MiB, with the same comparison.json (#4783)
- Sealing or deleting a Paper run keeps its directory, and says why, while Docker will not remove its network, so the
  next round retries it instead of leaving a bridge network behind for good (#4788). A running run's readings read its
  journal lines once and no longer count missing and late bars they then discard (#4786). `paper compare` and
  `live paper-compare` read a sealed run's journal from its compressed files on each pass instead of holding it whole;
  the comparison still holds the run's bars and kline events (#4783).
- A Paper or Live seal reads the MARK minutes of a contract's held funding settlements in one request per 1500 minutes
  instead of two per settlement (a kline read no longer asks for the empty page past its range), so a long
  multi-contract seal holds the Paper lifecycle lock for less time, with the same settlements (#4787)
- A replay seal reads its exposure report twice instead of five times and builds the equity path once instead of
  twice, with the same report, daily and cycle rows (#4794)
- `paper seal` and `paper stop` read the funding settlements Binance published for a run before they take the Paper
  lifecycle lock, and the capture under the lock reuses those answers, so a long multi-contract seal no longer holds
  the lock through its MARK requests; the sealed files are the same. `paper stop` writes the run's STOP file even when
  its runner had already ended, so the run is not resumed between the stop and the seal (#4787)
- A replay's capital observation finds the positions closed since the last label from those open at it, reading every
  closed position ID only when a position opened and closed between two labels; it read them at every close, so its
  time grew with the square of the run's positions (#4789). A replay's completed warm-up drops its histories and
  settlements as Paper's and Live's do instead of holding them for the whole run (#4790), and the replay no longer
  holds the history timestamps and funding settlements it planned with while it streams; `first_start` returns the
  earliest minute when it qualifies without gathering every later candidate first (#4792).
- Replay (fix): SIGTERM on `line history` now stops its running stages and removes its shared `/tmp` exports as
  SIGINT does, and an interrupted runtime probe (`runtime-probe-*`, `runtime-layout-*`) is killed by name, not left
  running (#4791).
- Replay (fix): `line history` reads each research run's coverage receipt once, not twice per segment, and
  `line close` / `line history` plan the test with one trial query and one coverage computation per distinct
  selection and required data; the plan is unchanged (#4793).
- On the phone, a second finger on the Live Stop hold button now cancels the hold, as the button says; before, the
  1.5 s countdown kept running and could still stop the run (#4796).
- A Dolt server that `ledger service run` or `ledger mirror` starts while `TRADE_LEDGER_SERVICE_OWNER` names a process
  now stops once that process is gone, as one `ledger service start` starts already did (#4804); without it, as on
  a host or under compose, nothing changes. `ledger temp`'s help says its service runs until `ledger service stop
  --ledger <profile>`, and research-round says to stop a temporary ledger once its probe is done.
- `market follow` runs each round in a process of its own that exits with the round, so the import service gives
  the round's memory back while it waits for the next one (#4822).
- The remote deployment's ledger runs its Dolt server with `GOMEMLIMIT=768MiB`, so it no longer keeps a heap near its
  2 GiB cap for a ledger of a few hundred MiB (#4823).
- Replay (fix): a replay builds aggregated time bars (`…-LAST-INTERNAL@1-MINUTE-EXTERNAL`) with Paper's and Live's
  5 s build delay, so all three stamp such a bar at its bucket's end plus 5 s; a replay used to stamp it at the end,
  and a source that took the bucket or day from `ts_event - 1` decided differently in Paper and Live. Its decisions on
  those bars, and the orders they send, are now stamped 5 s later than in an earlier version's replay (#4825).
- `live compare` and the daily Live comparison read the evidence pack's market rows from its file on each pass instead
  of holding them, and keep of its bars for funding only each contract's latest close before each position event: a
  60-contract, three-day pack peaked at 949 MiB and now at 192 MiB, with the same comparison.json (#4826)
- The IDE agent's provider requests check the addresses a host resolves to in the connection's own lookup, so a
  host whose DNS answers a public address to the check and a local one to the connection (DNS rebinding) no longer
  reaches this machine (#4834).
- The Live page's closing history test read (`GET /api/live/candidates/<id>/<rev>/history`) runs in a `live
  web-command` child (action `history`) that marks itself first for the kernel's OOM killer, one at a time, instead
  of in the `live serve` control: a heavy read no longer OOM-kills the 768 MiB Live controller and its maintenance,
  notification and comparison threads (#4840).
- Ledger (fix): an operation ID reused with another request is refused `OP_ID_CONFLICT` instead of replayed:
  `paper start` now compares `--duration-seconds`, `candidate publish` the description and difference (a republish
  of the same source with another description is now refused `SOURCE_EXISTS` rather than replayed), and
  `market lifecycle` the bundle and its content.
- Ledger (fix): `ledger init --service-root` takes an existing empty directory and refuses `PATH_EXISTS` for one
  that holds files but no service, instead of crashing with `FileExistsError`.
- Replay (fix): a run comparison finds the position an unfilled exit could close, and the bar inputs within each
  differing group's span, by sorted lookups instead of a scan of every group and every bar; a candidate comparison
  report's split or merged trades are set apart without a list scan. Outputs are unchanged.
- The phone's Market tab, and the desktop's Market page opened during startup, read the snapshot at once instead of
  showing empty tiles until the next half-minute poll (#4850).
- The IDE's Run again, Continue, Resume, Open Recovery and Sign in with GitHub actions are drawn in the link blue,
  which holds 4.5:1 on their surfaces in both themes, and `check-rules.mjs` refuses `text-primary` as a text colour (#4849).
- The research-chain site's build refuses a change that leaves PP Supply Mono, as the IDE's checks do (#4853).
- The `release-ready` and `release` workflows retry a GitHub API request that fails with a transient server error.
- product-doctor's `doctor.py scan` now counts a finding's item when its `Source / lens` line names `ITEM/SCENARIO`, and
  `lenses.md`'s full-audit scenarios also name trades, validation, ledger, ide, deploy, live and export paths.
- Market (fix): `market init` refuses a `--root` that is, or lies under, a broken symbolic link or a file as
  `MARKET_EXISTS` instead of crashing with an unhandled `FileExistsError` or `NotADirectoryError`.
- `market lifecycle` keeps a delisting whose settlement falls after the stored data end. When no notice states a
  clock 0 to 10 minutes before a contract's last stop (no trade after it), delisting notices naming the contract,
  published before that stop, whose every clock after their publication lies after it and at most a day later, give
  the span its PRE_CLOSE (the first one's publication) and a CLOSE at the data end, the clock the export derived
  before, citing those notices. Before, such a span got only the derived CLOSE with no PRE_CLOSE, so a causal
  strategy could not leave it (AERGOUSDT 2026-07-24: settled at 06:30, data ends at 00:00). A position or order still
  open at the CLOSE stays invalid. Every other case is unchanged; bundles already written stay as they are (#4677).
- The IDE's rule check refuses a font family token that does not start with PP Supply Mono, a missing Supply face
  or font file, and a font family written anywhere else (a `font-family`, a `font` shorthand, a canvas font string,
  a `font-[…]` class); the repository name check now also reads AGENTS.md, CONTRIBUTING.md, SECURITY.md and
  `.agents/README.md`; CONTRIBUTING.md and CHANGELOG.md no longer link `changelog.d/`, which a release empties (#4704).
- `line history --market-day` at a day later than the line's own loads `lifecycle-<that day>` for a run whose
  recorded bundle it extends (it cites every notice of the recorded one), so notices recorded after the line's day
  reach its closing test; the history trial's `lifecycle_bundle` and export name the bundle it loaded. A later day
  whose bundle does not extend the run's is still refused `LIFECYCLE_INPUT` (#4676).
- The quote import derives a contract's month one stored row group at a time instead of mapping the month's aggTrades
  file and holding each day whole: BTCUSDT 2021-06 (103M trades) peaked at 0.93 GB resident instead of 3.35 GB, under
  `market-import`'s 3 GB cap, with byte-identical quote files. A day's refusal is still the first of sequence gap,
  time reversal, non-positive price and scale loss, whichever row group holds it (#4680).
- Live's account observations weigh the same for any number of contracts: each reads every contract's settings
  (`symbolConfig`) and mark (`premiumIndex`) in one request instead of one per contract, so an entry's, a comparison's
  or a connected start's observation weighs 117 of Binance's 2 400 a minute. Each contract's commission rate is read
  once a process, at its start's read and before that read's account, and later observations record it again (#4682).
- An account observation's 30 s (`LIVE_OBSERVATION_STALE`) count from its first read: the wait for room in Binance's
  minute before it, at most 60 s, no longer counts (the owner, 2026-12-07: "授权"). `require_account_mode`'s 30 s on
  the observation's own age is unchanged. Before, a burst of entries in the minute a warm-up spent its half, or past
  2 400 a minute, ended the run with `LIVE_OBSERVATION_STALE` (#4713).
- A market export or archive rerun meeting a stored account long/short ratio above 19999, whose short share rounds to
  0.0000 at the 4 decimals REST shows, refuses `SOURCE_SHAPE` instead of failing with an uncaught `DivisionByZero`;
  every other ratio exports as before (#4684).
- The quote import refuses a day with `INCREMENT_TOO_COARSE` when a buyer-taker trade crosses a stale bid at a price no
  more than one price increment (the contract's newest), where the rule would have pushed the bid to zero or below; it
  used to fail later as a generic `CHECK_FAILED` when the file was written, or carry the bad bid silently out of the
  month before. No stored price is near this case, and every stored quote file derives byte-identically (#4685).
- `research status` and `research history` no longer stop with a ZeroDivisionError when a run's daily returns are
  constant and non-zero (such as 0.1 every day): its deflated Sharpe is `null`, as for any constant series. The mean
  pairwise correlation behind `effective_trials` now leaves out a pair whose side is constant on their common days
  (two equal constant series read as 1.0 before) (#4686).
- A Paper start that needs more memory than both the `TRADE_PAPER_MEMORY` budget and the host's room now says to
  raise `TRADE_PAPER_MEMORY` and free host memory, instead of only freeing host memory, after which the start was
  still refused (#4687).
- A refused Paper action in the IDE now shows the steps its refusal names (`next_actions`), commands set as code, under
  its message: over the page, inside Run paper and in a failed comparison; the Paper service and the page had dropped
  them, leaving only the code (#4688).
- `line history --help` gives `--market-day`'s default as the line's own market day, as the command runs, instead of
  the head (#4692).
- The release workflow decides about a version's commit main-ready has not admitted once every push run and check of
  that commit has ended, as main-ready would. It no longer gives up while a late check (the runtime image's `sbom`)
  is still going after main-ready moved past the commit, nor on a failed `docs-pages` run or a failed run a later run
  of its workflow superseded; on the commit the run itself started on, it leaves out only its own running check,
  which before kept it from ever admitting that commit. A commit whose ended checks do not admit it now fails the
  run at once instead of waiting out the three hours (#4693).
- `release-ready` also wakes when a main commit's CodeQL run starts or ends, so a commit whose scan finishes last, or
  is rerun after a failure, reaches `main-ready` without waiting for the 15-minute schedule (#4694).
- The phone keeps its tab bar when one tab's render throws. Runs, Market and Research each say in their own place
  that they stopped drawing, with the error and a Retry, and draw again on another tab or another run; before, the
  error replaced the whole phone with the crash screen (#4695).
- Run paper keeps Start disabled while the paper memory has no room and says why in the dialog, and a Paper refusal
  that comes while the dialog is open (its start's or another action's) is shown inside it instead of behind the
  modal, where it could not be read or closed until the dialog was (#4696).
- While Paper does not answer, the Runs page keeps a version's stage tabs and draws its ledger backtest, noting
  "Paper not answering" in its legend; the Paper stage shows the offline notice under the tabs instead of replacing
  the whole page (#4697).
- The phone's Stop sheet starts at Hold to stop each time it opens, so after a refused stop the operator can hold again
  instead of seeing the earlier attempt's progress with no way to retry; a stop still on its way or without a reply
  keeps its progress (and Send again), and a stop Live has already recorded is not offered again (#4698).
- In the IDE, the arrow keys, Home and End move between tabs and between the options of a segmented control, as the
  WAI-ARIA tabs and radio group patterns say, with one Tab stop per row; the equity and candle charts show the
  keyboard focus ring instead of hiding it, and a tab's ring is no longer clipped by its row (#4701).
- In the dark theme, faint text (such as a version's `@1` suffix) on a selected row now holds WCAG AA 4.5:1 on both
  the active and the inactive selection: dark `--fg-faint` is a step lighter (#4702).
- product-doctor: `net` counts a skill's text as product code; `scan` no longer counts an audit record as a finding
  of unread source; `report` records a regressed `recheck` as a shown claim of `fixed`; `slim` no longer reads a
  command line with options as an enumeration. `lenses.md` adds quote execution and metrics to `flow`, Paper and
  Live readers to `consumers`, a market import to `soak`, and Paper and the IDE to `cost` (#4705).
- Minor fixes from the 2026-12-06 audit (#4706): a Paper stream resumed before the run wrote its journal no longer
  ends after `resumed`; a superscript digit in an egress CONNECT port, an IDE trial or comparison query, a candidate
  reference or a `--subject` ID is refused instead of raising; `write_metrics` refuses rows out of time order like the
  other writers; the Paper trade strip says "1 trade"; About shows a market import's refusal message beside its code;
  the remote Caddyfile is in `caddy fmt` form (no start-up warning) and CI keeps it so.
- `ledger witness --tsa-url` with an endpoint that is neither https nor DigiCert's http address now prints the usual
  `USAGE_ERROR` JSON refusal and exits 1 instead of a Python traceback; the endpoint rule is unchanged, and a
  validation registration still records such an endpoint as a failed witness (#4709).
- The Demo control's requests and the release host's Live health check reach the control's socket with standard-library
  code alone instead of importing the IDE's proxy, and the package-layer test now reads the Python code a `python -c`
  string runs (#4726).
- Paper actions that could only wait on the lifecycle lock and be refused are no longer offered: while a run is stopping
  and sealing, ended and being sealed or resumed, being resumed, or another version is being started, Run paper's
  Start and the "Delete run?" dialog's Delete are disabled and name that operation, and a run's Run again, Resume and
  Delete (on its tile and in its right-click menu) are off; each comes back by itself once the operation is done. A
  start from the Live page meanwhile is refused at once (`PAPER_LIFECYCLE_BUSY`) instead of waiting up to two minutes
  on the lock (#4733, #4738, #4753).
- A Paper seal reads its journal once instead of once per reading: the settlements, equity, audit inputs and bar
  counts all come from the one pass that writes the journal by UTC day. A synthetic 394 MB, 1.55M-line journal with 89
  contracts sealed in 35 s instead of 61 s on a workstation, with byte-identical files, and `paper stop` holds the
  lifecycle lock for that much less time. Missing bars take a second pass only when the runner left no stop time in
  its summary or a bar came before the started line, and late bars only when there are more than 1M bar closes (#4734).
- In the dark theme, a highlighted row in a menu, picker or other popup now selects with a deeper blue of the same hue,
  so its faint and muted text (a menu hint, the research-line picker's dates) holds WCAG AA 4.5:1 (#4736).
- Text actions (`--link`) are a step darker in light and lighter in dark, so they hold 4.5:1 on the frame too, and
  `npm run check` now computes the text tokens' contrast on their surfaces from `tokens.css`.
- The Market page's data service refuses `GET /api/overview/minutes` with a missing, empty or blank `from` or `to` (400
  `BAD_REQUEST`) instead of reading it as 0, 1970-01-01; each is decimal digits only (#4759).
- `research history` (the History page) holds less memory: the market's newest day is found by decoding only the bar
  file's two columns it reads, not the whole newest month file, and the participants' economic evidence is assessed
  20 runs at a time. The Web container admits one `research history` at a time, priced at the 767 MiB it was seen to
  hold (768 MiB), so two no longer run together and get OOM-killed (#4821).
- research-start reads earlier ledger generations through `dolt sql -q` only: a `dolt log` on the scratch clone
  waited in a pager with no one to press a key and held a research session for six hours.
- Live counts a GTD entry's 605-second lead (order rule 5) from when the source submitted it, as replay and Paper do,
  again when the entry is sent after its account check: an entry with between 600 and 605 seconds left at send is
  sent rather than refused `ORDER_RULE`, which stopped the run (#4681).

## 0.6.13 (2026-12-06)

- The IDE's ⌘K palette finds the Market snapshot's contracts by symbol, base or coin name once something is typed,
  above the versions, and picking one opens its details on the Market page, reopening Details if it was closed
  (#4295). The palette reads only the snapshot the page already holds: before the Market page has read one, it
  lists no contracts.
- The IDE keeps drawing when one region's render throws. Each tool window, each editor page (lineage, source,
  Market, Runs, History) and the Live run canvas says in its own place that it stopped drawing, with the error and a
  Retry, and draws again when it shows another view, version, run or symbol; the rest of the window keeps working.
  Before, any such error replaced the whole page with the crash screen (#4291).
- `line history` now holds a segment on a position or order left open at a termination the export derived, whatever
  runtime replayed the failing runs. The hold used to look for "derived from the data end" in the audit finding,
  which runtimes built before #4569 do not write, so segments replayed on such a pinned image never held. Whether a
  termination is derived is now read from the export's receipts, which its `export_sha256` covers. A termination a
  notice announced still never holds (#4666).
- `line select --help` counts C, the coverage that sets a line's development period, before Q (the last quarter end
  the holdout ends at) in its returns and `LINE_HISTORY_SHORT` text too, as its closing paragraph and the code do. "Before
  it" read as before the holdout, which gave BTCUSDT 6 quarters instead of the 12 `line select` writes.

## 0.6.12 (2026-12-06)

- Breaking: `paper start` stores how it chose its contracts (`scope`: `symbols` for `--symbols`, `pool` for
  `--universe pool`, `last` for the contracts of the candidate's last research replay) in its run's `config`, and a
  retry with the same `op_id` replays only a start declared with the same scope (and, for `symbols`, the same
  contracts). A retry whose scope differs from the stored one is `OP_ID_CONFLICT`, even when the contracts it would
  choose are equal, where the retry used to rebuild the earlier start's pool or read the research replays and replayed
  whenever it could not tell. The upgrade drops retries of starts declared before it: a run without a stored scope
  conflicts on retry; start a new operation instead (#4637).
- Paper: the paper listing's `memory` carries `full`, why not even the smallest run fits and what frees room, as
  `PAPER_MEMORY_FULL` says it (or null). The IDE shows it instead of deriving its own cause, which could name the
  paper budget where the server named the host's memory (paused runs reserving beyond a lowered budget) (#4636).
- The ten chart series primitives (equity layers, fills, closes and notes; levels, event flags, cycle band, span
  mark, trade marks, stretch captions) share one base for what they are attached with and one pane-view helper,
  instead of each repeating them; a test now checks every primitive's attach, detach and drawing layers. Charts
  draw as before (#4627).
- Dollar amounts in the IDE (market cap, volume, open interest) just below a unit no longer read as 1000 of the
  smaller one: 999,996,000 shows as $1B, not $1000M.
- The IDE's market-import status no longer reports `IDE_UNREACHABLE` ("Market: no status" in the status bar) when
  the page's own server does not answer before the status was ever read, as on a page loaded during an IDE restart
  or a release switch-over, or on an IDE started without `--market-import`; it stays unknown, as the Agent, Market
  and Paper services do, until the server answers. A status already read still turns `IDE_UNREACHABLE`. The four
  services now derive their presence from one function.
- Research Details' Alpha and beta and Periods and regimes cards colour a figure by the text it prints: a figure
  that reads zero (a close-year price P&L of +0.3 shown as `0`, a return shown as `+0.0%`) takes the zero's colour,
  not the gain or loss colour, as every other widget does (#4628).
- Picking another contract of a running Paper run draws its candles within about half a second instead of after a
  read of the whole journal (about 12 s on a two-day 209-contract pool run). The Paper daemon now notes where each
  contract's bars sit in the journal as it follows it (about 6 MB for 775,000 bars), and a contract switch reads
  that contract's bars by those places and the rest of the journal only from the page's last mark on (#4662).
- The Runs page's Paper chart reads a contract's bars while that contract's stream has not answered, instead of saying
  "Waiting for the first <contract> bar". Picking another contract of a running run resumes the stream from the lines
  the page holds, and a long journal's first batch comes only once the daemon has read it whole (about 12 s for a
  209-contract pool after 2.5 days), so a run with thousands of bars read as if it had none (#4654).
- A Paper stream resumed on a contract switch no longer reads on after the page has closed it. Switching through
  several contracts of a long pool run used to leave one full journal read running per switch (about 12 s each on a
  two-day 209-contract run). A running run's resumed stream now checks the page's last line from the nearest
  journal mark first, then sends its first batch in parts, as a whole stream does. A sealed run's stream marks
  each block it reads while it resumes. A page that holds the run takes in a first batch once all of it has
  arrived, so its trades, bars and the Account view's closes no longer shrink to a first part meanwhile (#4659).

## 0.6.11 (2026-12-05)

- `line history` no longer replays an invalid segment when the rerun would only repeat it. That is when its export
  (`export_sha256`), image digest and comparable configuration all equal those of its invalid run, and that run ran
  to its end and judged the strategy (audit findings, a recorded runtime failure, a runner refusal). Replays are
  deterministic, so it would fail the same way. The segment is listed under `skipped` with the reason
  `RERUN_UNCHANGED`, the invalid trial and the three values. It keeps its invalid run, so `line close` accepts it as
  before. A rerun still happens when any of the three differs, or when the invalid run did not settle (interrupted,
  a host failure, a capture refused for size, inputs changed during the replay) or never judged the strategy (a
  Docker client that did not start, a stage killed without reports). So environment and transient failures still
  recover. This narrows the 11-20 rerun rule (20261120-03). Before, every call replayed each invalid segment again.
  `line history --help` now names the `held` and `skipped` outputs (#4552).
- The `release` workflow no longer waits indefinitely on a bump commit `main-ready` withheld. Once that commit's push
  runs have ended, it decides as `main-ready` would, from the same checks and tested artifacts, and releases it when
  they admit it. Its last check (`runtime-image-sbom`'s `sbom`) ends after release-ready's last callback, and GitHub
  may skip release-ready's 15-minute schedule for hours, so `main-ready` kept withholding v0.6.7 and v0.6.9 until the
  release was created by hand (#4621).
- The runtime probe checks an image's hashed source paths against the `RUNTIME_SOURCE_PATHS` the image's own
  `engine/config.py` declares, read by a second isolated command in the image, and a main or CI build against the
  declaration at its own revision, instead of against the checkout's. An image built before a source-closure change of
  the same contract (such as the v8 images built before #4598) passes again, so `line history` and `replay reproduce`
  can replay the runs sealed on it; hashed paths that differ from the image's declaration are still refused
  `RUNTIME_MISMATCH` (#4620).

## 0.6.10 (2026-12-05)

- The product also runs from a release bundle: a root without `.git` whose environment states the release's commit
  in `TRADE_RELEASE_COMMIT` (40 hex) and its replay image digest in `TRADE_RELEASE_RUNTIME`, as the generated release
  script sets them. Its runs record the stated commit as `product_commit`; research and validation gates pass without
  git; without `--runtime` it replays on the stated image (`RUNTIME_UNAVAILABLE` when none is stated); runtime build
  checks keep their local checks and skip origin's history. Nothing is verified against GitHub: edited unpacked
  files or a stale bundle are not detected. A checkout ignores both variables and keeps every rule.
- Paper: opening a long sealed run no longer reads its whole journal into the paper controller's memory. A sealed
  run's stream now decompresses and parses its capture a block at a time and sends its first batch in parts, as a
  running run's does. On a 1.2M-line capture the peak fell from 2.2 GiB to under 200 MiB, under the controller's
  1 GiB limit (#4614).

## 0.6.9 (2026-12-05)

- CodeQL code scanning runs as the `CodeQL` workflow instead of default setup, with the same languages, default query
  suite and weekly schedule. A newer push to main no longer cancels an earlier commit's scan, which had left that
  commit unreleasable: release-ready admits a commit only when every check of it passed (#4542).
- Paper and Live now hand a source `PRE_CLOSE` for a perpetual Binance has scheduled for delisting, as a replay's
  lifecycle bundle does. Binance keeps such a contract at `TRADING` and moves its `deliveryDate` to the delisting time;
  the pinned Nautilus 2.0.0rc7 adapter only sent `CLOSE` once it had settled. The runner maps it as rc10's adapter does
  (nautechsystems/nautilus_trader#5691): one `PRE_CLOSE` per following source and process, from Paper's exchangeInfo
  read every 5 minutes and Live's account reads (#4093).
- A Paper run stopped before any bar was due (after its start time T but before its first one-minute bar closed and
  was due) is now sealed with `AUDIT_NOT_RUN`, as a run stopped before T already was. It used to be sealed with
  `AUDIT_FINDINGS` (`DATA_ENDS_WITHOUT_TERMINATION`) from an audit window that held no bar. A run with at least one
  bar due is audited as before (#4544).
- `market lifecycle` judges each span of a contract's trading on its own: a span is listed when the notices give
  its start (a launch clock after a halt) and its end (a delisting's CLOSE, or still trading). Before, a contract
  with any halt the notices did not cover was dropped whole, so its noticed delistings were lost, e.g. AERGOUSDT's
  2025-03-27 delisting. The export now gives a listed contract's left-out spans derived episodes from the stored
  trades, numbered as `trade_halts` numbers them. A lifecycle bundle written from now on lists such contracts' noticed
  episodes (PRE_CLOSE and CLOSE) that earlier bundles left out. Bundles already written stay as they are, and replays
  on them do not change. The market directory and its universe rule do not change and need no rebuild (#4550).
- `line history` gives each segment's stages a memory limit of their own and runs as many segments at once as those
  limits fit in Docker's memory. Before, every segment counted at the 16 GiB stage limit, so on a 24 GiB Docker
  engine a pool line's segments ran one at a time (225 replays, ~140 h on `cs-funding-carry-pool`). A segment's limit
  is twice the native stage peak measured on replays for its contracts, their months in its window and its research
  run's fills, at least 512 MiB and at most 16 GiB (`docs/plans/history-width-20261205.zh.md`): one-year veto
  segments now run three at a time. A quote or trade replay, and a segment replayed again after an invalid run, get
  the whole 16 GiB; a segment killed at its lower limit is replayed again in the same call at the whole 16 GiB
  (#4551).
- `line history` holds a segment for the remaining participants once two sources' latest runs of it on the same
  export (`export_sha256`) are invalid on the same audit finding the inputs made. That covers bars ending without a
  termination, lifecycle receipts, counts or events that do not reconcile, and a position or order left open at (or
  an order after) a termination that no notice announced and the replay derived from where the data ends. A
  termination that was announced is the strategy's to meet, so its findings hold nothing. A held pair is not
  replayed and is listed under `held` with that finding, its contract, the export and the two history trials. It has
  no run, so `line close` still refuses the line. Another export, or a passing rerun of a failing source there, lifts
  the hold. Before, a holdout that failed on the shared inputs was replayed for every participant: 5 of 5 holdouts
  were invalid on one lifecycle defect, ~80 min each, ~65-75 h for 45 participants (#4552).
- `line history` exports a segment's inputs once for every participant replaying it with the same selection, lifecycle
  bundle and input flags, and removes the export once the last of them has sealed; those segments start one after
  another, so an export stays on disk only while its segments run. Before, each (participant, segment) pair exported
  and hashed the same inputs again (three exports of one input on three participants; ~1.9 h of export waits in a
  16 h closing test). Runs, inputs, their `export_sha256` and the order `ran` is returned in are unchanged (#4552).
- research-start: on a host without a goal tool, every line option the Agent offers now carries its own `/goal`
  command written out in full, instead of the first one in full and "the same, with the line name changed" for the
  rest (#4565).
- research-start: after the user leaves a line switch to the Agent, the Agent tells them once what it picked and asks
  nothing about closing the old line or choosing another, instead of handing the choice back (#4567).
- A release no longer asks a candidate's image whether it publishes its ledger on `main` and no longer refuses one
  before 0.5.4: no host holds a v0.5 ledger since the v0.6 cutover, and a candidate of an earlier line is still
  refused for going back a line (#4577).
- The replay image no longer holds Paper's and Live's Binance warm-up reads: the pre-read, prime, fetch and funding
  settlements move from `engine/history.py` to `engine/warmup_read.py`, outside the replay closure, and the reads'
  thread pool into `engine.history`, so `engine/klines.py`, `engine/rest_pace.py` and `engine/binance_ban.py` leave
  the replay image and a fix to them no longer rebuilds it or moves research's runtime identity (#4581).
- Live's held-run verdict refuses an order row that names no hedge side (`LIVE_ACCOUNT_RESPONSE`), as its position
  reading already did; it no longer judges one-way rows, which a Live account (hedge mode only) never returns.
- A `product-doctor` run started by a test runner under another doctor run now notes what its own command reached;
  it inherited the outer runner's mark and noted nothing, so the doctor's own tests failed under `doctor.py run`.
- Paper: a long-running run's chart loads again. A stream no longer parses the kline events and the other contracts'
  bars it never sends. Its first batch now arrives in parts as the journal is read, the first after about a second's
  read, instead of after the whole journal. On a two-day, ~200-contract pool run the whole journal took more than a
  minute (#4609).

## 0.6.8 (2026-12-05)

- The deflated Sharpe (`research status`, `research history`) scales the variance of a run's daily Sharpe ratio by
  Lo (2002)'s serial-correlation factor 1 + 2 Σ ρ_k over the lags `sharpe_lo` reads; it assumed independent days, so
  a single serially correlated trial (AR(1) 0.3–0.5) read 0.95 or more 2.4–3.4 times as often as nominal. A series
  whose factor is not positive has no deflated Sharpe (#4548).
- `line history` without `--market-day` runs at the line's own market day instead of the market's newest, and
  `line close` plans the closing history test at that day too: a pool line's runs fix the lifecycle bundle of that
  day, which no other day loads, so the default was refused `LIFECYCLE_INPUT` for every line whose market had moved
  on. The `LIFECYCLE_INPUT` repair names that case (#4549).
- A termination finding (`POSITION_OPEN_AT_TERMINATION`, `ORDER_OPEN_AT_TERMINATION`, `LATE_ORDER_EVENT`) names the
  termination's source after its time: the notices of its lifecycle episode, or "derived from the data end" for a
  contract whose stored trades stopped; before, both read alike, so an input defect could pass for a
  real delisting (#4553).
- research-start: the Goal objective the Agent writes now also says it decides what its authority covers and asks
  only what blocks the line. The host keeps the Goal when it compacts context and drops skill text, so the rule is still
  there in long sessions (#4555).
- The comparison's studentized interval (`mean_log_studentized_interval` of `hypothesis compare` and the out-of-sample
  report) is symmetric about the observed mean, its half-width the 1 − alpha quantile of the absolute studentized
  resample means; the equal-tailed one excluded zero about 9% of the time instead of 5% on zero-edge differences that
  are flat on most days, as most real candidate–control differences are (#4557).
- A release rollback finishes when the previous Paper controller cannot stay up on its own image. That means it does
  not answer within its warm window, and Docker's restart policy has restarted it since it was last started. The
  Paper rollback ends on its route, container and protected checks. The Web rollback leaves out its two Paper reads
  (`/api/paper/runs` and `/api/paper/health`) and warms the newest line, and the version is marked failed. Before,
  such a rollback never cleared its journal, so every tick failed on the same probe and no newer version, including
  the one that fixes the controller, was released (#4575).
- `research state`'s `iteration.retunes` counts a registration whose candidates change only a number spelled as a
  call's string argument (`Decimal("0.07")` to `Decimal("0.06")`, `Price.from_str("0.10")`) as a retune; before, it
  read such a change as a rule change, so research-round's cap of two retunes per core never fired for strategies
  that write their sizing constants as `Decimal("…")` (#4554). A number string outside a call stays a string.

## 0.6.7 (2026-12-05)

- `doctor.py run` runs its command in a detached worktree of `--tree`, the working directory and first on the import
  path, as `probe` does, and its row and the report name that tree; before, it ran in the caller's checkout, which
  could be another revision than the audited tree it was credited to. A relative `--artifact` is the tree's (#4208).
- `doctor.py`'s audited tree gets a copy of a Next package's install (an APFS clone on macOS) instead of a link to
  another checkout's, which Turbopack refuses, so `docs-site` builds in it; Node reach drops a script URL's query and
  skips `.next/` build output (#4475).
- The IDE History page shows what `research history` already returned and the page dropped: the Veto verdict's hover
  names the whole years of the line a participant's data does not cover whole (`uncovered`, read in no verdict), and a
  cell's hover names its segment's other history trials (`superseded`: an invalid run replayed again, or a rerun that
  never ran) (#4179).
- A strategy source that reaches a native `subscribe_*`, `unsubscribe_*` or `request_*` through `super()` or a
  strategy class (`Strategy.request_bars(self, ...)`) is refused at load as `SUBSCRIPTION_OUTSIDE_CONTRACT`, as an
  order command reached that way is `ORDER_RULE`. Such a call skipped the run's subscription contract, the warm-up
  and Paper's subscription journal with no breach recorded; a source calls them on the instance (#4500).
- Paper and Live give the source one funding update per settlement after a live feed gap spanning several (#4532).
  The feed's first estimate after the gap carries only the latest settlement's rate; each settlement the gap passed
  now reaches `on_funding_rate` (and Paper's journal) with the rate Binance published, as a replay streams them, read
  only when that first estimate comes an hour or more after the settlement named before the gap. One Binance has not
  listed yet keeps the stream's rate.
- A Paper run stopped before its start time T is now sealed with `AUDIT_NOT_RUN`. It used to be sealed with
  `AUDIT_FINDINGS` (`DATA_ENDS_WITHOUT_TERMINATION`) from an audit window after a T it never reached. A run that
  reached T is audited as before (#4533).
- A replay whose process is killed outright (SIGKILL, which Antigravity's Stop sends to the whole process group, or
  any signal `line history`'s worker threads cannot catch) no longer leaves its stage containers running and its
  trial with neither a capture nor a run. Each replay starts a small watch in a session of its own; when the replay's
  process ends without sealing, the watch stops the trial's containers by name and seals the capture as interrupted,
  so a research registration can be retried with `retry_of` and a closing history test reruns the segment without
  an orphaned container (#4559). A trial killed before its first process record is written stays as before.
- `research graph`, and every report that derives the measures of a line's runs (`research multiple-testing` and
  `research runs` among them), read those runs in batches of at most 100,000 series rows (daily returns and position
  cycles) instead of all at once or 100 runs at a time, so the graph of a large pool line builds within the Web's
  memory limit; what they show is unchanged. A synthetic 60-run line of 10,000 cycles each held 1027 MiB of rows in
  the graph's read, now 170 MiB, which no longer grows with the number of runs (#4560).

## 0.6.6 (2026-12-05)

- A Paper or Live run no longer holds its warm-up's reads for its whole life: once an instance has warmed up, its
  histories, settlements and read answer are dropped, and once every instance has, the pre-read kline rows, the primed
  minutes and the funding table; the warm minutes a recovery's back-fill checks stay. A synthetic 100-contract warm-up
  (1440 one-minute and 200 one-hour bars each) held 83.8 MiB after it, now 0.4 MiB (#4267).
- The IDE chat's `candidate_show` tool takes exactly the candidate names the ledger takes: a strategy ID of up to 100
  characters starting with a letter or digit, and a revision from 1 without leading zeros. IDs of 81 to 100 characters
  used to be refused before the command ran (#4261).
- The IDE page is built as `index.html` plus hashed files under `/assets/`, which `ide.py serve` sends with
  `Cache-Control: private, max-age=31536000, immutable`; a service restart or token change re-sends only the
  360-byte page instead of the whole 1.1 MB self-contained one. The remote Caddyfile's `script-src` drops
  `'unsafe-inline'` and allows by its hash only the inline script of OAuth2 Proxy's error page. Fonts stay inside the
  stylesheet as before (#4253).
- A Paper or Live container's checks read each mount as Docker will. A mount source or target holding a comma, quote or
  line break (one that ends a field of Docker's `--mount` value and could drop `,readonly`) is refused, including a
  symlinked source whose real path holds one. The Live egress proxy is refused any mount that holds the exchange
  credential's path (`/run/secrets//binance.json` or the `/run/secrets` directory used to pass). A CPU limit of `0.0`
  or `0.00`, which Docker reads as no limit, is refused like `0` (#4261).
- A Live preflight or reconciliation of a run that has ended (clean stop, flat, not armed) is refused
  `LIVE_RUN_MISSING` before the run's resources are removed too; it launched and turned the ended run's state into
  `preflight_complete` (#4235).
- `market lifecycle` reads every clock of a UTC list joined with a serial comma ("D1 T1, D2 T2, and D3 T3 (UTC)");
  it kept only the last one, leaving the contracts settled at the earlier clocks uncovered (#4097).
- IDE tables sort and open rows from the keyboard: a sortable header is a button that says its order (`aria-sort`),
  and a clickable row takes focus and opens on Enter or Space; both answered only to the mouse (#4255).
- Paper reads Binance's contract terms for its waiting entries on one thread, and the entries queued while a read runs
  share the next one: a bar on which a pool run submits fifty entries costs one or two exchangeInfo answers (about
  1.5 MB each through the run's egress proxy) instead of fifty threads and fifty answers. Each entry is still admitted
  only on a read begun after it was submitted (#4266).
- The Paper Events list shows every kind of line a Paper run journals: the Binance send-time stream's state, entries
  not sent, late fills, repeated and late bars, metrics no longer followed, a resumed run, unwritten native reports
  and monthly universe membership were dropped from it (#4252). Membership and bar lines show their contract.
- A backup directory that cannot be created or read (an unmounted volume's mount point, a directory the user cannot
  write or read) is refused as `EXPORT_PATH_INVALID`. `ledger export` used to end in a `PermissionError` traceback,
  and `line close` did so after the closing had committed; it now reports the closing with `backup_failed` (#4207).
- `ledger temp` stopped by SIGTERM after its Dolt service started now stops that service and removes its temporary
  root, as it already did on SIGINT or a failure, instead of leaving a running service no profile names (#4209).
- A cached market export is keyed by the lifecycle episodes it was asked for as well as their files, so an export of
  other episodes over the same window is no longer served the cached one (only a direct `market.export_catalogs`
  call could ask for that; registrations always pass episodes with their files). Cached lifecycle exports are made
  again once (#4261).
- IDE: closing the command palette (Escape or ⌘K) gives keyboard focus back to the control that had it, and hiding
  a tool window that holds focus (its header's Hide, ⇧Esc, its shortcut or the side's) moves focus to that window's
  stripe button; both used to leave it on the page body, where the next Tab started at the top of the page (#4116).
- IDE: each panel resizer, a keyboard Tab stop, is named for the split it resizes ("Resize left tool window",
  "Resize bottom tool window", "Resize right tool window", "Resize Details and Agent") instead of a blank separator;
  `ide/web` check-rules refuses a `<Separator>` without an `aria-label` (#4117).
- IDE: a page served without Live stops asking `/api/live` every 15 s, and the Live launch page stops re-reading the
  selected candidate every 30 s, once the server answers `LIVE_NOT_CONFIGURED`, a fixed answer of how the IDE was
  started; reloading the page asks again (#4119).
- The chat's thread list no longer goes empty when one thread file cannot be read or parsed or does not hold a thread: that file is left out
  and named in the agent service's log, and the other threads still list (#4125).
- The Paper daemon answers a refused resume (`PAPER_RECOVERY_UNAVAILABLE`: a sealed or user-stopped run, another run
  of the source running) with HTTP 409 instead of 503; 503 is kept for a ledger or Docker that does not answer
  (`LEDGER_UNAVAILABLE`, `RUNTIME_UNAVAILABLE`), so a client no longer retries a refusal that will never pass (#4135).
- IDE: a version the Paper daemon lists as starting (a start from another tab or device) shows "Starting paper…" and its
  Run paper is off on every page, instead of offering a start the daemon refuses `PAPER_RUN_ACTIVE` (#4166).
- IDE: a Paper start whose answer was lost is asked of the daemon each time it answers again, not only when it answered
  the page's first poll, so a tab loaded while the daemon was down still says whether that start happened (#4167).
- A resume refused at the native checkpoint check says its code once: the run's recovery message, the page's "Cannot
  resume" and the command line no longer read "PAPER_RECOVERY_UNAVAILABLE: PAPER_RECOVERY_UNAVAILABLE: ..." (#4169).
- A Paper stop of a run that is already sealed is answered 200 with state `sealed`: the daemon no longer answers 202
  "stopping", starts a background stop that re-seals nothing, or refuses Delete of that run while it runs; the page
  says the run is already sealed (#4170).
- The Paper toolbar shows a running run's missing bars and protection gaps as two counts, protection gaps in the fail
  tone. It used to add the two and name the sum "missing bars" whenever any bar was missing, hiding the protection
  gaps (#4196).
- A research registration ID with no row (in `hypothesis compare`, a research replay, a bound trial or a body's
  `retry_of`) is refused `REGISTRATION_UNKNOWN`, whose repair names the `research_registration` table to list the
  registrations; it was `REGISTRATION_INVALID`, whose repair said to run `registration add` again (#4210).
- `candidate new` refuses an `--entry-class` that its scaffold would not declare as that class, a Python keyword
  (`class`, `None`, ...) or a spelling Python reads as another name (a fullwidth letter), with `ENTRY_CLASS_INVALID`
  instead of writing a scaffold that does not compile or does not load (#4218).
- Live admission names the reason each abnormal account answer has: a mark price that is not positive and a balance
  that is not a finite number (available or wallet, of any asset) are `LIVE_ACCOUNT_RESPONSE` (read again), USDT not
  usable as margin is `LIVE_ACCOUNT_MODE`; `LIVE_MINIMUM_SIZE` and `LIVE_FUNDS` ("add USDT") are left to a minimum or
  cash that is really too large or too small (#4218).
- Live: a native cache that never becomes ready is refused `LIVE_CACHE_UNAVAILABLE`, as its text says, instead of
  `LIVE_CACHE_HEALTH` ("native persistence is unavailable ...; execution remains unresolved") from the cleanup that
  stops the child (#4218).
- Paper: a lifecycle command (start, resume, stop, seal, delete) that waited 120 s behind another one is refused
  `PAPER_LIFECYCLE_BUSY`, whose repair is to rerun it once that operation ends, instead of `PAPER_RECOVERY_UNAVAILABLE`
  with its advice to keep the run for diagnosis; the daemon answers it 409, and the release host sends no "could not
  resume" Telegram notice for a resume that only waited and is tried again (#4218).
- Paper: an entry that breaks the order rules is their breach (`ORDER_RULE`) also while its contract is outside
  membership, as in Live and a replay, instead of being journalled `entry_not_sent` with the run going on (#4218).
- A replay whose source calls `shutdown_system(reason)` is refused `SOURCE_SHUTDOWN` naming that reason, instead of
  `DATA_COUNT_MISMATCH` for the events it left unread (#4218).
- Live's account reads are paced within Binance's 2 400 request weight a minute, at the weights Binance publishes (an
  unfiltered open-orders read weighs 40, a commission read 20), in the budget its kline reads already use; the klines
  keep to half of it, so a warm-up never holds an account read back, and an observation waits before its first read,
  so its reads still answer together. Only a start's and a connected start's observations read each contract's
  commission, the one the comparison uses: an entry's, a comparison's or a stop's observation no longer holds it. A
  burst of entry reads on six contracts used to send 2 860 weight at once (#4225).
- Paper and Live read metrics within Binance's 1 000 `futures/data` requests in 5 minutes per IP (4 a row and contract:
  the rows of 250 contracts a period), and so does a Paper recovery's back-fill, which waits for them. A Feed read past
  the limit waits for a later tick without holding one of the reads' shared threads, and a row it cannot read by the
  time the next is due is skipped with a warning, never handed over late. A run following 300 contracts' metrics used
  to send 1 200 requests at once, and a recovery's back-fill as many (#4226).
- The Live control's notification settings (save the Telegram token, send a test, remove) pass the release admission
  first: a standby or retired control refuses them with `LIVE_RELEASE_UNAVAILABLE` (HTTP 503) and leaves
  `LIVE_ROOT/notify` unchanged, as it refuses every other write; it used to change them (#4236).
- `source review` refuses a passed verdict on a precheck that did not complete cleanly (native or audit stage not
  exited 0, an outcome other than completed, or a runtime failure) with `REVIEW_INVALID`, and `research line select`
  counts a passed review only on such a clean precheck of the start's own source: a review of a crashed precheck, or a
  same-code twin's passed review, no longer opens a line from an unreviewed start (`START_REVIEW_REQUIRED`) (#4238).
- The market universe excludes DOTECOUSDT, Binance's delisted Polkadot ecosystem index perpetual (January to February
  2021), by name as it does the other index contracts exchangeInfo no longer lists; an import used to take its bars,
  funding and inferred terms as a coin's. It was never a member of a month, so memberships do not change (#4243).
- `market follow` drops each raw Binance archive from its cache once the market holds its data and no later import
  reads it (#4247); the cache had kept every closed month's download (140 GiB on the workstation). The first round
  after upgrading drops the archives already spent.
- `doctor.py sandbox-up` stops at once, naming the commit, when CI's execution image of the tree cannot be pulled. It
  built one locally for up to an hour instead, which then always stopped: an image built here has no registry digest,
  and `--runtime` takes only one (#4260).
- A settled release tick that releases nothing reads the `deploy-ready` channel once instead of five times, and the
  settled and drift checks reuse the compose services and definition its follow step already read: per tick 1 git
  fetch (was 5), 2 `docker compose config` (was 4) and 7 container inspections (was 21). The decisions and notices
  are unchanged; a release's preparation still reads the channel again before it commits (#4270).
- Opening the chat or its History no longer reads and parses every stored thread with all its messages: the agent
  service reads the thread files once when it starts and answers the thread list from their titles, status and
  times kept in memory (#4275).
- A followed Paper run's page no longer copies its whole journal on every minute bar, nor its bars on every other
  event, so a run without earlier runs no longer derives its trades list again each minute (#4276; continued runs: #4380).
- A Paper pool run's held-sides timeline (time in market, the equity chart's side track) splits the fills by contract
  once instead of rescanning every fill per contract, so its cost no longer grows with the number of contracts (#4277).
- A continued Paper run's page (a run with earlier runs in its chain) no longer rebuilds its joined journal and bars
  on every minute bar, so it too no longer derives its trades list again each minute (#4380).
- Paper checks an order against the order rules before a recovery's back-filled bar, as Live and a replay do: a
  rule-breaking entry or exit submitted there is now an `ORDER_RULE` breach instead of a refused recovery (#4403).
- `candidate new` refuses (`ENTRY_CLASS_INVALID`) an entry class named like a name the scaffold's own code reads
  (`Position`, `Decimal`, `BarType`, `Strategy`, `MINUTE_NS`, `str`, `reversed`, `super`); such a class used to
  rebind it, and the first replay refused `ORDER_RULE` or ran with the stub's globals rebound (#4416).
- `paper compare` and `live compare-daily` compare the first of a minute's bars, the one the strategy decided on, when
  Binance re-pushed a revised closed kline; the journalled repeat used to replace it, hiding its difference from the
  archive (`bar_mismatch`) and timing the minute by the repeat's receipt (#4223).
- A replay of a source declaring an aggregation (`WARMUP {"1-HOUR": 0}` and the like) whose bucket at T started at
  or before the window's start or the contract's listing gave that aggregation no bar for the whole run, with no
  refusal or limitation: its warm-up asked for a span the export does not cover, which rc7 sends to a venue client a
  replay lacks. A warm-up request now starts at its bucket's first minute's close, so a window opening on the bucket
  warms it whole; an instance whose bucket at T starts before the export's first minute, the window or the listing starts at the next bucket,
  said as a limitation (`WARMUP_INSUFFICIENT` when none fits). `paper compare` and `live compare` replay from the
  start of T's UTC day, so their replay warms on the minutes Paper and Live did (#4217).
- The daily GHCR retention deletes the image versions of a pull request's earlier pushes after 30 days. A later push
  moved their `pr-N` tags on, leaving only a `sha-` tag of GitHub's merge commit, and the job kept them for good
  (about 1,000 per package). A `sha-` tag of a commit any branch or tag holds still keeps its version (#4249).
- The research graph schema admits a history-test trial (`purpose` `history`): `ide/ide.py check` used to reject the
  graph of every line that had run its history test (#4261).
- An IDE agent's base URL must name a public host. A loopback, private, link-local (cloud metadata) or reserved
  address, or a name only a local resolver knows (a Compose service such as `paper` or `ledger`, `localhost`,
  `*.internal`, `*.local`), is refused when the agent is saved, and every provider request checks the addresses its
  host resolves to and follows no redirect; a model list used to be fetched from any such URL and its answer shown
  (#4203).
- The Market page's news no longer loses a whole RSS feed to one numeric character reference past U+10FFFF
  (such as `&#99999999;`): it reads as U+FFFD and the feed's other headlines stay (#4199).
- The lineage canvas pans at once instead of animating while its page is hidden. An animated pan of a hidden (zero-size)
  canvas became NaN, so reloading on the Runs, Market or History page, or a focus request from those pages after the
  canvas had been shown, logged SVG errors from the trial ruler (#4261).
- Live's launch page checks each setting as Live is sent it. Check account stays shut, saying why, while the selected
  key's copy on the server is gone, or the leverage, drawdown brake or duration is one Live refuses. A brake such as
  `.5` that Live takes is no longer marked invalid. A run with no duration is sent as none, where the page used to send
  0 seconds, which Live refused. Save credentials stays shut until both the API key and the secret are typed with no
  space or line break at either end (#4261).
- Live's listing names each environment's keys (`{"live": [], "demo": []}`) before Live's private root exists, as it
  does after; it used to send an empty list there, which the page reads as no environments at all (#4261).
- Live's Paper reconciliation says `failed`, naming Live's runtime image, when that image's replay code cannot be
  read; it said `unreconciled` ("no sealed, complete Paper run ... runs Live's replay code") and sent the operator to
  run Paper again (#4233).
- A research recommendation reads each year's costs (fill commissions less funding) as a share of gross price P&L, and
  among candidates its comparisons leave undistinguished prefers the lower cost share and the one fewer revisions from
  the line's root, giving each recommended candidate's depth (#4205).
- The Live page shows entries Closed while the gate stays closed past 200 gate events; the closing fell out of the
  run's last rows and the page read entries as Open (#4237).
- A research run whose annual return's shortfall below the annual target widens no longer narrows the recommended
  candidate's gap (`research state`'s `runs_without_narrowing`, research-round): a de-leveraged run that shrinks a
  losing worst development year while its annual return falls below the target reset the count toward a change of
  approach. Its `iteration.gap` key `annual_shortfall` is renamed `worst_year_shortfall`, the shortfall it
  holds (#4264).
- `replay reproduce` of a run with no recorded semantic fingerprint (an invalid run), or of a precheck without one,
  is refused `TRIAL_NOT_FINGERPRINTED` before it replays; it wrote an explore trial that exposed the run's source,
  so its registration's `retry_of` was refused `SOURCE_ALREADY_EXPOSED` for good (#4239).
- A research line link (`?line=`) followed from outside the IDE opens the research view even when the browser last
  showed History, Market or Runs, so the named line, or its `LINE_UNKNOWN` refusal, is on the page; it used to draw
  the stored page and hide both. A reload, a history step or the IDE's own line switch still keeps the page (#4254).
- The Paper controller reads a running run's journal in 4 MiB chunks, keeping only what its readings need from each,
  instead of parsing everything after its offset at once: a controller (re)start no longer needs memory that grows with
  a run's length and pool size, which had a 35 h, ~200-contract pool run's 183 MB journal kill it at its 1 GiB limit on
  every start (#4445).
- When another Paper run does not fit the paper memory, the IDE offers to stop a run only when stopping every run would
  make room for one, as the Paper daemon's own refusal says. Otherwise it says stopping runs cannot free that much and
  names what can: freeing memory on the host, or raising the paper budget (`TRADE_PAPER_MEMORY`) (#4261).
- `judgment add` refuses `DECISION_OPENING_INVALID` for a priority judgment whose first line names `change of
  approach` or `line decision` anywhere without being that exact opening (`Next priority (change of approach):
  ...`); it was accepted without its chooser and `research graph` did not show it as a decision (#4265).
- The Overview page's 24-hour liquidation record expires events incrementally (a heap on arrival time) instead of
  rebuilding its list and key set on every pushed message once the window rolls; with 30,000 events in the window,
  1,000 messages took 1.2 s and now take under 1 ms. What it holds and sums is unchanged (#4273).
- Paper and Live of a source declaring a one-minute history (`{"1-MINUTE": n}`) get its first bar at the warm-up;
  it was never read, and the run waited for it until `WARMUP_TIMEOUT` (#4222).
- `replay reproduce` and `replay reseal` reproduce a history run as the other sealed runs; they replayed it and
  always refused `REPRODUCTION_MISMATCH` (#4241).
- `research state` gives `iteration`: read from the ledger at the commit read, the retunes of each core, the runs since
  the recommended candidate's gap to the targets last narrowed, the duties no registration of the line changed and
  the recommended header's `default` ones, the changed duties of recent registrations and the duties turned `adopted`
  and back. research-round now reads these counts instead of counting by hand (#4286, #4314, #4315).
- The IDE names the annual return "Annual return" in the version table, the replay table, the recommendation toolbar,
  the progress chart's tip and the scatter panel's title ("Annual return vs drawdown"); "Return" there was the annual
  return while "Return" in Details is the account's return over the run (#4127).
- The research progress chart names a gain "Gain" on a line without a minimum annual return target; it said "Gain
  below target" while no target was set or drawn (#4128).
- The IDE's "Delete run?" dialog for a Paper run says the run leaves the Paper database and that its earlier versions
  and backup keep it; it said the ledger, its backup and the public DoltHub copy keep it, which the Paper database
  never reaches (#4164).
- "Run paper": Cmd/Ctrl+Enter while a start is in flight is ignored, as the disabled Start button is, so the dialog
  keeps saying Starting… until that start settles instead of re-enabling Start mid-flight (#4197).
- First start's Copy button for the DoltHub key copies through the IDE's clipboard helper, so on a page served off a
  secure origin (a LAN `http://` address) it copies by the fallback instead of throwing, and says Copied only once the
  key was copied (#4200).
- A Paper recovery of a source with the recovery protocol whose earlier recovery was held is held from its start, so
  `PAPER_RECOVERY_UNAVAILABLE` follows its `resumed` and `paper compare` finds when the run was held; the refusal was
  never journalled, and a run whose first held recovery paused before a bar was compared as unheld (#4228).
- A comment-only copy of a source whose review failed no longer keeps economic evidence: run availability (research status, history, replay report) counts the failed reviews of a source with the same code, as registration does, and never a twin's passed review (#4240).
- A quote import lets go of the month before's aggTrade file once it has read that month's last day; it used to
  keep the whole file mapped and resident beside the month's own while every day was derived. On synthetic
  3M-trade days the import's peak resident memory fell from 2.39 GiB to 1.83 GiB, the quotes unchanged (#4245).
- The IDE Market page's Storage sub-sector asks CoinGecko for its real `storage` category; the nonexistent `data-storage` left it empty (#4251).
- Deployment containers cannot swap or exhaust the host's PIDs: `docker-api` gets a 128 MiB memory limit with no swap
  and a 128-PID cap, the remote `oauth2`, `edge`, `ide-router` and `paper-router` no longer default to twice their
  memory in swap, and the release host's Web, Agent, Paper and Live containers and their helpers are created with
  `--pids-limit 512`. A host takes them at its next release (#4272).
- Stopping a chat reply now stops its product commands: a running one is ended (it used to run on for up to 180 s,
  holding one of the Agent's two command slots) and a queued one never starts (#4274).
- The IDE reads a pinned commit's hash once per ledger history instead of starting a `ledger sql` process on every
  page request that names it (view, events, lines, history, readings); a replaced history reads it again (#4278).
- The quote derivation turns a day's trades into Python values 65,536 at a time and keeps each state change as
  int64s; it used to hold the whole day as Python ints plus a tuple per change (about 200 bytes a trade, over 1 GB
  on a 5M-trade day). On synthetic 3M-trade days an import's peak resident memory fell from 2.39 GiB to 1.60 GiB,
  the quotes byte-identical and the time unchanged (#4280).
- The reproduction matcher behind research graph, research state and line counts reads trial captures as listings: it
  reads the bytes of the start receipt, the audit result and the runtime failures only, and no other captured file
  (two trials with a 2 MiB log each read 4,196,242 bytes, now 1,610). It no longer refuses a corrupt stored copy of
  any other captured file, including the fingerprint result, whose stored hash it compares; a command that reads that
  capture's content still refuses it (#4281).
- `line list --readings` (and the IDE's readings) reads each line's own research trials instead of every research
  trial in the ledger once per line with a recommendation, and the research graph reads each grid registration once
  instead of once per version in its grid. The output is unchanged; on a temp ledger of 12 runs and 5 lines with a
  recommendation, the readings read 214 rows instead of 262 and the graph 15 registrations instead of 24 (#4283).
- The phone's hold-to-stop button cancels a key hold when focus leaves it or it becomes disabled; the Live stop used to
  fire anyway. Screen readers hear the action (Hold to stop) before the hint (#4256).
- A Live runner killed while finishing a stop that ends the run (`requested`, `drawdown` or any other) starts again and
  finishes it, under a STOP file too, waiting out a Binance ban if one is on; the STOP file refused that start and the
  run ended `unresolved` (#4213).
- Live follows its submitted orders each second from Nautilus' in-flight index instead of building every order the run
  ever sent: with 10,000 orders in the cache the check took 7.2 ms a second and now takes 0.003 ms, and its time no
  longer grows with a run's history. What it journals is unchanged (#4269).
- Live sends a GTD entry that rule 5 admitted (expiring at least 605 s after submission) once its account check is done,
  held entries included: the send-time check and a held entry's deadline asked for 605 s still left, where Binance
  requires only more than 600 s, so an entry at rule 5's minimum lead was refused (#4212).
- A Live run's STOP or lapsed duration seen after arming but before its connected start is verified (Stop pressed right
  after Start, or a start again after a release or restart that outlasted the duration) no longer ends a run that sent
  nothing `unresolved`: the start builds no source if it had not yet, verifies the connected account read and ends
  through the STOP path, `clean_stop` when the account is flat (#4136).
- A restarted market import keeps when its last round finished and, if the last process died inside a round less than
  26 hours ago, when that round began: a crash loop now turns the healthcheck and the IDE's Market status stale after
  26 hours without a finished round instead of reading as a fresh first round for ever. A restart still lifts every
  stop, and a service back from a longer outage starts its round afresh (#4244).
- Binance Square, Bybit and OKX headlines whose link is not an http(s) URL are dropped, as the RSS and Bithumb ones already were; a feed could hand the Market news window a `data:` or same-origin link (#4250).
- `paper delete` removes a sealed run's leftover containers and network before its records, and keeps the run when
  they cannot be removed; they used to be left on the host for good (#4231).
- The Paper Events list and contract chart flags leave out a funding settlement no position was held at; on a
  pool run those lines (one per contract and funding hour, still in the journal) filled the list and pushed
  orders and fills past its 2,000 rows (#4263).
- A Paper position closed by partial fills of a fractional-lot contract (BUY 51200.3, SELL 30100.1, SELL 21100.2)
  reads flat: its span and its chart trade box end at the last exit, In market stops counting and the next entry
  opens; an order filled by such parts reads Filled. The fills were summed in float64 and left a residual; they
  are now netted at the quantity's printed decimals (#4262).
- `PAPER_MEMORY_FULL` no longer asks a one-contract run to "name fewer contracts"; when stopping runs cannot free enough,
  it names the repairs that can work (fewer contracts, a larger `TRADE_PAPER_MEMORY`, more free host memory) (#4230).
- A Paper run whose runner Docker killed at its memory limit is sealed `OUT_OF_MEMORY` by the daemon instead of resumed
  into the same limit (or retried on every pass when its checkpoint was dirty), and `paper resume` refuses it
  `PAPER_RECOVERY_UNAVAILABLE` (#4215).
- The Paper daemon's runs listing no longer grows in memory and CPU with a run's age (#4268). It kept every `metrics`
  journal line, which no reading uses, and every bar or kline event whose other half never came (all bars while the
  side connection was down), and derived each running run's readings from its whole journal every 2 s. It now keeps
  neither the metrics nor a close more than an hour behind the newest, and derives the readings again only when the
  journal gained a kept line. On a synthetic 14-day run of 50 contracts with metrics every 5 minutes, a listing poll
  took 372 ms and held 145 MB before, 0 ms (117 ms once per new line) and 15 MB after; the readings are unchanged.
- `registration add` (and a binding's check of its registration) reads and parses the sources with a failed review
  once for the whole grid instead of once per grid source. Refusals are unchanged; on a temp ledger with 150 failed
  candidates of 12 KB, registering a 5-source grid went from 2.8 s, 755 parses and 9.1 MB of source read to 0.8 s,
  155 parses and 1.9 MB (#4282).
- `registration add` refuses a retry the ledger does not allow (`RETRY_NOT_ALLOWED` on an attempt without a capture or
  one with economic evidence on the same image), cited work without its source bundles (`SOURCES_REQUIRED`), a grid
  candidate without a cited source review (`SOURCE_PRECHECK_REQUIRED`) and a window other than the line's
  (`WINDOW_MISMATCH`) before it exports the market window and probes the image. On a 298-contract pool line each of
  these refusals used to wait four minutes for the export first (#4220).
- The release host's IDE shows market-import's status in its status bar, as the workstation's does; it answered 404
  and showed nothing (#4248).
- A replay that receives SIGTERM (a host or IDE restart, `kill`) stops its running container and seals its capture as
  interrupted, as Ctrl-C does, and exits 143. It used to die at once, leaving the container running and its trial
  with neither a capture nor a run, so the registration could neither run again nor be retried with `retry_of`. A
  comparison's replay (`paper compare`, `live compare`) also stops its running container on SIGTERM (#4219).
- `research state --full` reads the runs its judgments name together, each once, instead of loading each run twice
  for every judgment that names it; its runs behind the current image read the trials they compare in one batch
  instead of several reads per explore; and `research status` reads every validation registration's witness in two
  queries. The output is unchanged; on a temp ledger of 12 runs named by 24 judgments with 36 explores on a new image,
  `research state --full` went from 2,573 queries and 96 run loads to 279 queries and none (#4284).
- `ledger witness` reports a registration commit whose token is refused under `failed`, with its refusal code, and
  goes on to witness the registrations after it; one refused commit used to stop all of them (#4122).
- A timestamp token's genTime may fall up to the clock tolerance (300 s) before the registration's `created_at`, as it
  already could after the local clock: a Dolt host a second fast had an honest token refused `WITNESS_INVALID`
  (#4122).
- `ledger witness` gives each timestamp authority 30 seconds in all before it passes to the next; a stalled
  authority held a call for 30 seconds per address and operation (90 seconds for a three-address host) (#4246).
- `market.daily_returns` (research graph, report compare and review, the IDE) reads only the symbol, price type, open
  time and close columns of the bar files, about a third of their bytes: a year of daily returns read 2.2 GB instead
  of 6.8 GB and took about half the time, with the same result (#4279).
- IDE: when the Paper daemon answers but cannot read its runs (its database or Docker not answering:
  `LEDGER_UNAVAILABLE`, `RUNTIME_UNAVAILABLE`), the page calls Paper offline after a second refusal, on desktop and
  phone, and keeps the last listing as its last facts instead of showing it as current with a notice every poll; the
  Runs page and toolbar say "Paper not answering" rather than that the daemon is offline (#4165).
- IDE: a lost Paper start the daemon has no record of, for a version it is not starting, is said once ("no run was
  recorded") and then forgotten, instead of "Paper start not confirmed" on every reload of the tab; a version still
  starting keeps its start, unannounced, until the daemon answers for it (#4168).
- The release workflow now releases a version whose commit main-ready withheld while its builds ran and then moved past:
  once every push run of that commit has ended, it decides about the commit itself from the same checks and tested
  artifacts main-ready uses, instead of waiting until it gives up (#4184).
- IDE: a pool backtest's buy and hold on the Equity chart reads its contracts' daily bars at most two at a time, and
  drops the reads not yet sent once the chart closes; it no longer starts one product process per contract at once,
  which left the page's other reads waiting for minutes (#4195).
- IDE: the Paper Trades, Cycles, Orders, Events, Exceptions and Compare rows take keyboard focus and pick (or fold and
  unfold) on Enter or Space as on a click; `npm run check` refuses a clickable row without keyboard access (#4198).
- IDE: when the page's own server does not answer, an IDE served without a Market (overview) or chat service no longer
  shows a Market button saying "Market data offline" or an offline Agent service; only a server that answers that the
  service is down, or a service seen before, is called offline, and the page keeps asking meanwhile (#4441).
- The workstation's `ledger`, `paper` and `ide` compose services (and the release host's `ledger`) now drop every Linux
  capability and set `no-new-privileges`, as `market-import`, `docker-api` and the release plane already did. `ide`,
  which runs as root, keeps only `DAC_READ_SEARCH`, to read the reader `service.json` (0600 under `TRADE_UID`).
  Takes effect when `deploy/update.sh` recreates the services (#4202).
- A Paper runner's per-second checkpoint hashes only the journal bytes appended since the previous cut instead of the
  whole `events.jsonl` (300 MiB: 144 ms to 0.08 ms per cut on the node thread), and its native cache logs at the
  warning level, so a SAVE every second no longer adds a line to the runner log (#4191).
- The IDE page opened with a link to a research line the ledger does not have (`?line=`) or to an unknown or
  malformed commit (`?at=`) no longer tells its reader to run CLI commands (one of them `line select`, a ledger
  write): it offers the ledger's lines to draw (the page without a line while none are read, or on a ledger with
  none), or a link to the ledger's head (#4120).
- IDE text: the desktop Runs page says "Paper runs are not served by this IDE" once (the Trades window beside it shows
  "No paper run"; on the History page it still says why); the recommendation readout and the toolbar's Recommended
  menu say "1 run", not "1 runs"; a run whose trades won and none lost reads "Profit factor No losses" instead of the
  not-available mark; with no versions in the view, the Runs page and Details say "No versions to show" instead of
  pointing to a lineage, table or scatter that is not there (#4121).
- A Paper contract chart with several price levels outside the visible range on the same side (several positions'
  stops after zooming in or scrolling back) stacks their chips and axis tags inside the pane, from its edge; all but
  one used to be pushed past the pane's foot (or top) and hidden (#4123).
- The Profit and loss bridge of a backtest counts only closed cycles as a contract's winning or losing trades: what
  the partial exits of a cycle still open at the window's end realized falls to Other, as it does for a paper run's
  still-open position (#4124).
- A Paper run's `missing_bars` reading now counts, per contract, every one-minute bar due between the run's input
  start and its stop that the run did not receive: a feed that comes up late or drops before the stop, and a contract
  that never gets a bar, used to read 0, since only gaps between two received bars were summed (#4216).
- The phone layout starts Paper runs (#4188). Runs' Paper section has `Run paper…`: a sheet lists each open line's
  versions, its recommended one first and then the newest (six shown, the rest behind `Older versions`; a version
  running or starting is shown, not offered), and a tap opens the desktop's Run paper dialog, which asks the contracts
  or the whole universe before anything starts. An opened line on the Research tab has `Run paper…` at the end of its
  recommended version's row. After a start the phone opens the run's page. The dialog no longer focuses the contracts
  on a phone, so the keyboard comes up only for a tap on them. Stopping Paper stays on the desktop.
- A data generation cutover's archive checks every folder it moves before it moves the first: a source on another
  file system, a `dolt`, `dolt/paper`, `ledgers`, `dolt-backups` or `market` that is a symbolic link, or a file whose
  archived copy already exists is refused with nothing moved. A `dolt-backups` on another disk used to be refused only
  after the ledger's folders had moved; a symlinked one was skipped, leaving the old Paper backup where the new ledger
  backs up, and a symlinked market was kept whatever its universe rule; a resumed pass replaced an archived file of
  the same name (#4180).
- `doctor.py scan` no longer lists, under every object of an earlier audit, a scenario that audit missed once a later
  audit ran it on any object (a missed scenario is the whole scope's, as `report` counts it), and counts an audit that
  only showed claims under an item in that item's `audits` (#4259).
- After a missing bar a flat Live run's source no longer sees bars while an order of the run is still open (an entry
  whose cancel is pending, or a reduce-only order left at Binance). An entry it decided on such a bar was refused
  `LIVE_CONNECTION_UNVERIFIED` and ended the run; a flat source now decides on nothing until the next start warms it
  up again, as when nothing is open (#4099).
- A Live STOP, a source failure or the lapsed duration seen after SIGTERM, while the interruption still waits for its
  working entries' cancels (up to 30 seconds), now ends the run through the STOP path, which closes its positions.
  The run used to exit as interrupted with the positions left open, and read `unresolved` (#4100).
- A held Live start (resumed around an open position) withdraws the entry orders it inherited when its connected
  account read is refused, it gives the account back, or its observer fails on the first tick. Its native commands
  had no instance in a held start, so the withdrawal asked for no cancel and the entries kept working at Binance
  (#4101).
- Saving or removing a Live credential is no longer refused `LIVE_CREDENTIAL_BUSY` after a prepared run's finished
  preflight was recycled and the run was preflighted again: the check inspected the runner the recycling had
  already removed. It now reads only the launches since the last removal, as the account's idle check does (#4102).
- `paper start` judges the universe from its own clock reading to the runner's input start (at most 150 s later), as
  the runner does: a start in a month's last minutes used to pass and then be refused `PAPER_NOT_IN_UNIVERSE` by its
  own runner after the run was declared; it is now refused before anything is written (`PAPER_NOT_IN_UNIVERSE`, or
  `UNIVERSE_NOT_COVERING_WINDOW` while the market does not hold the next month) (#4115).
- IDE: when the page's own server does not answer, the page no longer says "Paper daemon offline" on an IDE served
  without paper; only a server that answers that its daemon is down, or a daemon seen before, is called offline (#4118).
- The Paper page and the release tick's notices mark a run of a source declaring the recovery protocol as held once
  its recovery crossed a funding settlement, and name its positions without a working stop; the daemon's listing
  never saw the bar that marks the hold, so such a run was never shown as held or notified (#4131).
- A paused Paper run (unsealed, its runner exited, awaiting the daemon's resume) keeps its source and its memory:
  `paper start` refuses `PAPER_RUN_ACTIVE` for another run of the same source, as while one runs, and memory
  admission reserves the paused run's containers. A second run used to be admitted, and the paused run's resume was
  then refused (another run of the source running, or `PAPER_MEMORY_FULL`) for as long as the new run ran (#4132,
  #4497).
- `paper start` whose run was declared answers `PAPER_START_FAILED` with `write_status: written` even when Docker
  stops answering while the failed start is sealed; it used to answer `RUNTIME_UNAVAILABLE` / `not_written`, telling
  the caller nothing was written (#4133).
- A Live run whose first Start failed before launching (its slot released `never_armed`) and whose later Start armed
  no longer reads `not_armed` once that runner is killed or fails: it reads `interrupted` (started again by the
  Live service) or `unresolved` (the reconcile cue). Only a `never_armed` release of the latest launch counts (#4134).
- The History page no longer stars a holdout the market cut short (`cut`), which the closing verdict does not count:
  the cell is drawn muted, its hover says it counts in no verdict, and the holdout Sharpe order passes over a cut or
  short holdout as the other holdout orders already did (#4171).
- The IDE keeps its History page read (`/api/history`) by the ledger commit and the market's state, so a market
  import that cuts a holdout, backfills a month or changes the planned segments shows on the page without a ledger
  commit or a restart. The state comes from the new light read `market state` (the newest market day and a digest
  of the data files' paths, sizes and modification times), read for up to 30 seconds (#4172).
- The History page no longer offers Validate… for a candidate whose source another line's closing history test judged
  short of that line's targets, which `validation registration` refuses as `CANDIDATE_FALSIFIED` (#4173).
- A Live entry that joins the run's own positions is measured as replay measures it: its 3-times limit is 3 times the
  USDT wallet plus its unrealized result, and its cash floor (85% of the wallet at the first arming) is read against
  the wallet alone. Binance's available balance subtracts the run's own initial margin, so at leverage 3 every entry
  after the run's open notional passed about 0.45 times the wallet was refused `LIVE_FUNDS` and ended the run, and at
  any leverage the limit shrank with that margin. A flat start still needs wallet and available balance each covering
  the floor (#4211).
- A History page cell whose trial has no run reads "No run", as its hover says, instead of "Running": a `line history`
  interrupted before its run left the trial without a status, and the cell read "Running" for good (#4179).
- Every command that reads at `--at` lists `INVALID_REF, UNKNOWN_REF (--at)` among its refusals, as `ledger sql` and
  `ledger review` do: `research history`, `replay report`, `hypothesis compare`, `candidate export` and `evidence
  export` named neither, the others only `UNKNOWN_REF`. `ide.py serve --market` says the IDE also reads the Market
  page's held contracts and plans the History page's tests on that market, not only the Runs page's daily bars (#4179).
- When `research history` refuses, the IDE History page shows the refusal's next actions under its message (for an
  empty market directory: import two months with `market import`) instead of the message alone. The page's reads keep a
  refusal's `next_actions` (#4179).
- A data generation cutover journal whose `market` value this version does not write is refused as not in the
  control's format: on the release host anything but `running` or `stopped` (which used to leave market import
  stopped without a word), on a workstation anything but `market.json`'s text or none (#4180).
- `paper start --duration-seconds` below 1 is refused USAGE_ERROR before the ledger, the runtime image or Docker is
  asked, so a stopped Docker no longer answers RUNTIME_UNAVAILABLE for a usage mistake (#4178).
- A Paper run's `--duration-seconds` counts from the run's start, which a resumed runner keeps; each resumed process
  used to count it again from its own start, so a resumed run outlived its set duration (#4177 item 4).
- `python -m engine.paper --help` answers in a shell that holds a variable named like a credential (a research data
  key such as `FRED_API_KEY`). The runner reads its arguments first, so a malformed command line now gets argparse's
  usage error before the credential check; every run is still refused with one in its environment
  (`PAPER_CREDENTIALS_PRESENT`) (#4177 item 2).
- `paper resume` of a run whose egress proxy container was removed while its runner is kept is refused
  `PAPER_RECOVERY_UNAVAILABLE` ("the run's egress proxy container is missing"), not `RUNTIME_UNAVAILABLE` from a
  failed `docker inspect`, which told the user Docker was down (#4206).
- `paper seal` no longer holds a run's whole journal: it compresses the journal by UTC day as it reads it in 1 MiB
  blocks, and each reading reads it again in blocks (late bars a few UTC days of closes at a time), with the same
  files byte for byte. Sealing a synthetic 176 MB, 842k-line journal of a 35 h, 200-contract pool run peaked at
  1564 MiB, above the Paper controller's 1 GiB limit, and now peaks under 400 MiB (#4451).
- A running Paper run's stream no longer reads and parses the whole `events.jsonl` on every reconnect or contract
  switch: the daemon's followed journal keeps a mark about every 4 MiB, a resumed stream starts reading at the last
  mark the page holds, and the first batch is filtered a chunk at a time (a 110 MiB, 200-contract journal: reconnect
  1.5 s and 514 MiB peak to 68 ms and 32 MiB) (#4194).
- A trade export (`include_trades`) whose stored aggregate trades go backwards in time, which only a damaged
  `agg_trade` file can hold, is refused `SERIES_UNSORTED` naming the contract, as bars, marks and funding are,
  instead of failing with Nautilus's uncatalogued `OSError` (#4152).
- The closing history test no longer passes a whole veto year that the warm-up left short and that has no drawdown
  reading: that year is now named missing and leaves the verdict undecided, as any whole year without its reading does
  (#4096).
- The phone view no longer asks the service for a research graph it never draws: it holds no `/api/view` or
  `/api/events`, so a phone open (a Telegram run link included) no longer starts a graph draw that desktop pages wait
  behind. Its line index follows the head its readings name; `/api/lines`, `/api/history` and `/api/readings` read the
  head themselves when no live page keeps it fresh, without drawing (#4126).
- The forget a completed Paper or Live warm-up queues on the read pool no longer drops the primed minutes, pre-read
  and funding table of a warm-up set up after it in the same process; when it ran late it left that warm-up without
  its primed minutes and it never completed (the intermittent `test_paper_warms_its_source_at_t...` failure, #4153).
- A Paper or Live runner log now shows where a warm-up spent its time: a `warm-up phases` line when every contract's
  warm-up is over and one at the first WARMUP_TIMEOUT, with how many contracts reached each phase (prime read,
  requested and answered, read at T, requested, complete) and when, how many are in each phase now, and the lag of a
  one-second timer on the node (a second line gives it for the minute after); the pre-read line gives its duration,
  and a WARMUP_TIMEOUT names the phase its contract was in (#4186).
- A Paper recovery refused at the start of its sources because a funding settlement fell due since the process started,
  or because the native account came back without Sandbox calculation mode, now journals that reason in its
  `PAPER_RECOVERY_UNAVAILABLE` refusal at once. Both refusals used to be raised out of the start callback, so the run
  waited for the restore deadline and journalled "native initialization did not complete" instead (#4160).
- A Paper run's readings, running or from a sealed run's stream, settle each funding settlement on the positions held
  at it, as its seal does, instead of on those held at the journal's end; its funding, equity, return and drawdown
  no longer differ from the seal's when a position opens or closes after a settlement (#4192).
- A Paper run's readings, running or from a sealed run's stream, count the bars its runner took more than 2 s after
  receiving them (`handled_late_bars`), and the Runs listing shows them as "N bars handled late": a many-contract run
  whose decisions lag its bars no longer reads healthy. Late bars keep their meaning, received late (#4214).
- A SIGTERM or SIGINT pause of a Paper run that cannot publish its checkpoint (a source timer, an entry waiting for
  its terms read, an order no checkpoint can restore, or a run that had not started its sources yet) now journals why
  as a `PAPER_RECOVERY_UNAVAILABLE` refusal, so its seal carries `REFUSED:PAPER_RECOVERY_UNAVAILABLE` with the reason.
  Such a run used to be sealed as an ordinary SIGTERM end, the reason only in the runner log (#4161).
- A sealed Paper run's stream reads its journal as a running run's does, so its readings carry the late bars its seal
  counts instead of 0 (#4193).
- The release tick's Telegram notices now name a running Paper run whose last bar, or before its first bar its
  scheduled start, is half an hour old: its runner was up while its data stopped or never started, and only the
  Paper page showed it (#4288).
- A Paper runner refusal is now journalled wherever the runner raises it (the universe, the recovery binding, the
  native cache, `plan`, `build_node`), not only at load, so the seal carries `REFUSED:<code>`. The daemon seals a run
  whose journal ends in such a refusal (no summary, no clean checkpoint) and an orphan (a declared run with no runner
  container, which `resume` needs) instead of sending `resume` on every pass, which refused both forever (#4163).
- A replay writes its exposure table at zlib level 6 instead of level 9: a replay holding many positions spent about a
  quarter of its time compressing it, and level 6 writes real precheck tables about 6 times faster for 4-7% more bytes,
  also in a precheck capture the ledger keeps. The table's rows and the run's semantic fingerprint are unchanged (#4129).

## 0.6.5 (2026-12-03)

- A research ledger whose origin is ahead of it, with every local commit already in origin, is neither diverged nor
  unpublished. The release host's mirror between its fetch and its fast-forward used to read as diverged, and its
  tick sent the Telegram notice "origin history changed elsewhere" although nothing had changed.
- Paper and Live warm up a pool of hundreds of contracts on a slow host: on the release host the warm-up of a
  209-contract pool finished no contract within 45 s of T and the run was refused `WARMUP_TIMEOUT` (#4143). Fixed:
  - Each contract's prime is requested once. A slow node delivered the timer events it had queued before the timer
    was cancelled, and each requested the prime again (about 70 times a contract); the first live minute's check
    waited for every answer.
  - Binance REST reads share one opener per proxy, instead of loading the CA certificates into a new TLS context for
    every read (a quarter of the warm-up's CPU).
  - At T the one-minute klines prime already made into bars are not made again; only the minutes read since are.
  - An answer is compared with the bars written without `to_dict`, which decodes JSON (40 % of a slow node's event
    loop).
  - A Paper runner's CPU limit is 2, not 0.5. It is a limit, not a reservation; CPU is not admitted.

## 0.6.4 (2026-12-03)

- product-doctor: `doctor.py report` ends with a `doctor-coverage` block the audit record keeps, and `doctor.py scan`
  reads those blocks from earlier records: each object's lens groups with the day last taken, the scenarios reported
  not exercised or not examined that no later audit exercised, and the Python files no audit ran. Find takes the
  group an object has gone longest without instead of one the last two records did not take (#4140).
- product-doctor: `doctor.py run` and `probe` note which product Python files had a function run, outside test
  runners, and `doctor.py report` names each declared object's files of which none did: a coverage table no longer
  reads complete while whole modules were never opened (#4138).
- product-doctor: `doctor.py probe --item` keeps the audit item a claim came from (a refutation takes its claim's),
  `report` shows it and keeps the shown claims' items in the record; findings name who found them with one line,
  `Source / lens: SOURCE (ITEM)`, and `scan` counts per item the audits that examined it and the claims it showed
  (`lenses`) and the window's findings by source (`sources`), so the `self` perspective can count them (#4145).
- product-doctor: `doctor.py mutate DIR PATH TESTS...` measures whether a product Python file's tests fail for wrong
  versions of it: up to `--most` mutants spread over the file, each changing one comparison, boolean operator, `not`,
  `if` condition, constant or returned value on a scratch tree; a mutant survives when every test that passed still
  passes. `report` lists each file's killed count and survivors, which the `checks` perspective judges.
- product-doctor: `doctor.py run` and `probe` also note which JavaScript and TypeScript files had a function run in a
  Node process (its V8 coverage, outside test runs), and `report` and `scan`'s `never_ran` name those files too: the
  IDE and other non-Python objects no longer read as reached while no audit opened them (#4144).
- product-doctor: `doctor.py scan` and `report` say which doctor ran (its checkout's commit, changes in the skill) and
  whether its skill is the one the judged tree holds, and the record's coverage block keeps it: an audit no longer
  runs an older method unnoticed (#4146).
- product-doctor: every worktree `doctor.py` makes links each package's installed `node_modules`, from a checkout of
  this repository (the one it runs in first) whose versions match the tree's lock, so a probe can load and render the IDE's TypeScript and React modules
  (`ide/web/scripts/load.mjs`) as a recheck's node tests already could; before, a probe's tree had no packages.
- product-doctor: `doctor.py scan` gives each object its `quiet` files, the five product code files of 50 lines or
  more the `--days` window left alone, changed longest ago, with the day of their last change, and a Find audit reads its object's quiet files with
  its changes: a file no change or fix touched no longer stays out of sight.
- product-doctor: `doctor.py scan`'s `fixed_files` is again at most the ten product files fixed most (ten times at
  least in the window): over 28 days it listed every file fixed ten times, 39 files, each then under the change check's
  restatement rule. A changed path no object of the tree holds counts for no object, not for `.`: the `changelog.d/`
  entries a release consumed made `.` look fixed in nearly every fix.
- product-doctor: `doctor.py slim` counts the keys of `{key: value}` rows beside literals when it tells a table from a
  mechanism, so JavaScript and TypeScript `KEY: "text"` catalogs and `key: value` maps no longer rank as copies or
  similar definitions, nor does one short row repeated. Similar definitions must also share half their names, so
  bodies only shaped alike no longer join; a rewrite under other names is left to `copies`, which ignores names. A name
  mentioned only in a comment no longer keeps a definition off the `dead` list.
- product-doctor: a worktree `doctor.py` makes for a probe or recheck is named for its process id, and the next one
  first removes those whose process is gone, so a doctor killed outright (a timeout's `SIGKILL`) no longer leaves its
  worktree registered in the repository; `git worktree prune` still drops one whose directory was cleared.
- `research history` resolves the market profile only when a line has history trials to plan: the IDE's line-close
  history page of a ledger with none no longer refuses `LEDGER_UNKNOWN` where no active market profile exists. A
  market the command names is still checked.
- A Paper runner now reserves 512 MiB plus 8 MiB a contract, not 256 MiB plus 16 MiB. Measured on pools of 209 and
  518 contracts, memory levels off at about 250 MiB plus 2.7 MiB a contract once the native cache holds its last
  10 000 marks and funding updates a contract. Up to 28 contracts a run reserves more than before, from 37 on less:
  518 contracts reserve 4 672 MiB instead of 8 576, which still needs a `TRADE_PAPER_MEMORY` above the default
  3.5 GiB (#4143).
- Paper and Live warm up hundreds of contracts: before T they pre-read every contract's klines that have closed
  already, and the declared funding history of all contracts in a few requests (`fapi/v1/fundingRate` without a
  symbol). Their reads run on a few shared threads, never one per contract, at half of Binance's per-IP limits.
  At T + 15 s only the minutes that closed since are read. Kline requests ask for at most 499 rows (weight 2, not
  10), and the funding interval is read once for all contracts. A start is slower by the pre-read: about 3 minutes
  for 518 contracts. The warm-up's refusals and deadline are unchanged (#4143).
- The one-minute streams of a pool are subscribed from T − 45 s, after the minutes up to T − 1 min are in the native
  cache: made at T + 3 s, a contract past about the 190th of a Binance connection missed the minute closing at
  T + 1 min and the run was refused `WARMUP_NOT_ADJACENT` (#4143).
- `paper start` refuses `PAPER_NOT_IN_UNIVERSE` before it declares a run when a contract, named or taken from the
  last research replay, is not in the current month's universe, instead of the runner refusing it after the run was
  declared. The Run paper dialog fills in only the replay's current members and names the ones it left out (#4143).
- `PAPER_MEMORY_FULL` says when stopping runs cannot free enough (a run larger than the budget or the host's headroom)
  and asks for fewer contracts or a larger `TRADE_PAPER_MEMORY` instead of "stop a run first" (#4143).
- A Paper or Live node that starts less than 45 s before T reads its warm-up at T + 15 s only after the same
  contract's prime has written its minutes, instead of failing the Catalog write and reading again 2 s later (#4143).

## 0.6.3 (2026-12-02)

- Breaking: `market lifecycle` builds the lifecycle bundle itself from Binance's official announcements: it takes
  announcement codes (`--notice-code`), rereads every announcement of the newest earlier lifecycle bundle, matches
  them against the halts of the market day's stored trades and sets every PRE_CLOSE, CLOSE and relaunch clock by fixed
  rules (`market/notices.py`); a contract whose clocks the notices do not give is reported `uncovered` and left out.
  `--check` builds and validates without writing. `--manifest` and `--notice` are removed: no lifecycle clock is
  written by hand.

## 0.6.2 (2026-12-01)

- Breaking (deploy): the one-time move of the v0.5 ledger from the research repository's branch `v0.5` onto `main`
  (0.5.4) is removed, now that the v0.6 cutover has run on the workstation and the release host. A ledger or mirror
  that still tracks any branch but `main` is refused by `deploy/update.sh` and the release tick, with nothing changed;
  a mirror's start no longer drops other tracking branches or fetches a missing line tag.
- Breaking (deploy): the release host's data generation journal (`generation.json`) drops its `kind` key and always
  holds `archive`; a journal an earlier version left is refused, as every earlier format is before 1.0.
- `hypothesis compare`: the limitations say the intervals use the predeclared alpha divided by the grid's points while
  `p_one_sided` is not grid-adjusted.
- research-start: a line's Goal objective names the line, the targets and the stopping rule but no start `ID@N`, so
  each line option carries its exact Goal when the user chooses.
- research-start: while a running `market-import` is `lagging` on months a line needs, the Agent tells the user the
  months left and waits with the host's wait tool, as for an outage.
- research-round: a registration changing only its core's sizing (position size or a notional limit) on the same trade
  path is a retune of that core, so the retune cap does not reset on it.
- Added (replay): `replay report --trial-id P --directory D --review R` writes the directory a precheck's fresh source
  reviewer receives (its brief, the source, the parent and diff, the technical report and the input coverage, with no
  return, fee or PnL); research-round hands the reviewer that directory instead of a hand-composed brief.
- Fixed (registration): a failed source review now also refuses starting a line from, or registering, any published
  source whose code is the same once comments and layout are set aside (`START_REVIEW_REQUIRED`,
  `SOURCE_PRECHECK_FAILED`); a comment-only rewrite no longer escapes a failed causal, api or readiness review.
- Fixed (research): a closing history test whose whole veto years already miss a target now falsifies the candidate
  (judged on the veto) when only a part veto year has no passed run; before, it stayed undecided and
  `validation registration` looped on `HISTORY_UNDECIDED` → `line history`. Such a part year still blocks a passing
  verdict, and the History page's veto tip says which. `line select --help` and the `veto_years` docstring no longer
  say a part year is read in no verdict.
- `line close --help` no longer states one fixed count of the earlier ledger generations' holdout searches, which
  left out v0.5's: it says to count each generation from v0.4 on its branch and keeps only the figure of those
  before v0.4, which no branch holds.
- `research state` reports `LINE_ENDED` as the gate of a closed line or one whose closing has begun, before its record
  gates, as registration refuses. `HISTORY_UNDECIDED` and the Live launch page's history row no longer send a
  candidate without a history trial to `line history` unconditionally: only a participant of an open line's test can
  be decided.
- `LINE_ENDED`'s repair names how a line whose closing has begun ends: `line history --line LINE` (it resumes), then
  `line close`.
- `line select` with a closed line's name and choice is refused `LINE_ENDED` instead of returning the closed line
  unchanged and dropping new targets.

## 0.6.1 (2026-12-01)

- Breaking (research): `research state` no longer returns `undistinguished_runs`, and the IDE's line menu no longer
  shows undistinguished runs in a row. research-round makes a change of approach due when the last `review_every`
  research runs did not narrow the recommended candidate's gap to the targets (worst development year, development
  MARK drawdown), read from `research status`; paired intervals describe a run and no longer count. A candidate meets
  the targets on development data only when every point of its neighbourhood grid does, two constant-only
  registrations of one core are followed by a rule change, and once the recommended candidate meets both targets in
  every development year the Agent says once that `line history` can judge it.
- A version line's cutover ends the old generation's Paper runs itself instead of waiting for the owner to stop them:
  once everything else is ready, the release host's tick and the workstation's `deploy/update.sh` stop every run the
  Paper controller has not sealed (working orders cancelled, then sealed with its journal and runner log into the Paper
  database the generation's archive keeps), with one Telegram notice per run on the host, and archive once each is
  sealed. Live still only waits; a patch version still leaves Paper runs alone. While a version of a new line waits for
  its new data generation (for Live too), the "origin history changed elsewhere" notice no longer fires, and while a
  cutover's archive steps have `ledger` and `market-import` stopped, their unhealthy, out-of-memory and restart notices
  wait until the tick that starts them again.
- Paper: a stop is acknowledged at once even while another run is being stopped or sealed. Its request used to wait
  for the Paper lifecycle lock, which another run's stop holds for up to about a minute and a half plus its seal, and
  failed after two minutes. On the page, every way to stop a run (the run's Stop, its menu, the version's menu and ▶/■,
  the command palette) shows Stopping… from the click and sends no second stop; Delete shows Deleting…, and Live's
  Request stop… is off and says Stopping… once Live has recorded the stop.
- Research CLI: refusals show the correct form. A usage error of a command that takes runner arguments ends with
  their shape after `--`; `registration add --retry-of` (or any other body field given as an option) says the field
  goes in the `--body` JSON; an empty `--subject` value is refused with the subject form. `candidate export`'s
  `PATH_EXISTS` names a free `--output` in `expected`, and `SOURCE_PRECHECK_REQUIRED` says the prechecks map takes the
  `source review` review_id, not the precheck's trial_id.
- `line select` states the line's veto years (`veto_years`: each year from the development period's start back to
  where the start's precheck data begins, `whole` or part), so a line whose data leaves it no whole veto year is
  told at opening that its closing test judges the holdout alone. In `line history` and `research history`, a
  participant whose run required data or named contracts the start did not, and so cannot replay a whole veto year
  of the line, has that year named in its summary's `veto.uncovered` instead of
  dropping it silently.

## 0.6.0 (2026-12-01)

- Breaking (market): the universe rule is `usdt-perp-listed30d-v2`, and a version line's cutover builds the market
  directory anew when its members were recorded under another rule. The upgrade to 0.6.0 moves the whole market
  directory (bars, funding, terms, members, metrics, aggTrades, quotes; its lock stays) into the generation's archive,
  next to the old ledger, and market import rebuilds it from `TRADE_MARKET_ARGS`: from 2020-01 it then holds the coins
  that traded under NU, ANT and MDT before Binance gave those symbols to equities, and member months computed on
  that. Until the rebuild reaches a month, Paper and replays refuse windows in it. The release workflow refuses a
  version that changes `universe.RULE` without raising the line (#3505).
- Breaking (research): runner arguments must choose the contracts, `--symbols S ...` or `--universe pool`; omitting
  both no longer selects the whole pool (#3816). An abbreviated runner option (`--univ`, `--sym`), which the runner
  refuses, is refused at registration and replay too (#3791). A line's history replay of a pool run names
  `--universe pool` itself. A command that left out the scope has to add it.
- Breaking (Paper): a Paper run started before this version cannot be resumed after it (`PAPER_RECOVERY_UNAVAILABLE`): its `inputs/terms.json` lacks the market orders' cap that the contract terms now carry.
- Breaking (deployment): every release replaces the standalone Agent; the branch that kept it when no Agent path
  changed is gone, since each version's `pyproject.toml` bump already counted as an Agent change. The release journal
  always names `agent_before`, and a journal without it is refused. An Agent replaced by someone else while a release
  waits now leaves the journal for the operator instead of being rolled back. The cleanup of `paper-failed/`, which no
  version since 0.3.1 writes, is removed.
- Breaking (report): the validation report's single-series reading gives the headline's Sharpe ratio
  (`sharpe_365`, on daily simple returns) with its bootstrap interval, instead of a second Sharpe ratio on log
  returns (`sharpe_annualised`) that disagreed with the headline for the same run. `annual_return_interval` gives
  only the interval; its point is the headline's `annual_return`.
- Breaking (replay): a runtime image's `--describe` probe, the inspection each trial stores in its runtime record, a
  replay's `summary.json` identity and Paper's identity give the runtime source hashes as one `source_files_sha256`
  map keyed by file path (`engine/run.py`) instead of one named field per file (`runner_source_sha256`), and no
  longer carry `source_file_paths`. `RUNTIME_SOURCE_PATHS` in `engine/config.py` is a literal tuple of paths. The
  upgrade drops the earlier shape: an image built before this version is refused as `RUNTIME_MISMATCH`, and an image
  of this version is refused by an earlier CLI (`RUNTIME_PROBE_INVALID`).
- Breaking (replay, Paper, Live): a source's `market_exit()` before its warm-up has ended and its `on_start` has run
  breaks the order rules (`ORDER_RULE`, rule 8) and is not begun, as an order then already is: the native exit sent its
  MARKET closes past the rule. A Paper recovery's source can no longer start an exit from its history callbacks or
  `on_load` that would go on closing after the recovery is refused (#3650).
- Breaking: `line list` leaves out the closing summaries (`--full` adds them), `research state` without `--full` leaves
  out the read-time facts of each judgment's subjects and the null keys of every subject, and the runs of `research
  status` keep of each measure its `value`, `sample_size`, `null_reason` when null, `standard_error` and `pnl_sum`. On
  a ledger of three closed lines `line list --all` falls from 99 to 7 KB. The definitions are in `replay report`.
- Breaking: `python -m engine.compare_reports` drops `--account-tolerance` and its `INVALID_TOLERANCE` refusal; account metrics always compare within the fixed one hundred-millionth, which no caller changed.
- Breaking: `ledger export` only syncs the profile's full-history backup and takes no `--kind`, `--output` or `--at`; `--kind reproduce`, the `reproduce/` manifest every export and `line close` wrote (no product code read it), its `EXPORT_MISMATCH` refusal and `ledger-export-v3` are gone, and `line close` no longer re-reads every run. An existing backup directory must hold this ledger's `backup` (its history is checked, `BACKUP_DIVERGED`) instead of the manifest, or it is `EXPORT_PATH_INVALID` as before. Rebuilding the active ledger archives the profile file and the backup directory (README) (#4007).
- Breaking: the Live page drops "Retry local cleanup" and Live control its `maintain` run action (`live web-command --action maintain`, `POST /api/live/runs/<id>/maintain`) and the listing's `maintenance_enabled`; the 10 s background cleanup does the same for every run that is not running (#4006).
- Breaking: the `execution recover` command is gone, and with it the precheck-only `trial-N-recovery` bundle it wrote; nothing read that bundle. A research or validation replay refused for size still stores its recovery material with its invalid run (#4008).
- Breaking (replay): a contract whose stored trades halt for at least 7 days and resume is replayed as separate contracts, one
  per span of trading, instead of one spliced price series (BNXUSDT went from 119.93 to 1.579 across its halt). A
  window that meets several spans names them `SYMBOL-E<n>`; entries after a halt wait for the next UTC month. Runs whose
  window or warm-up spans a halt of a contract they trade do not reproduce (`REPRODUCTION_MISMATCH`). Paper and Live, and the replays compared with them, keep the contract whole.
- Live: a STOP after the run's exchange stop filled while no event reached the native cache (the user stream open but
  silent) ends `venue_flat` when the STOP path's read of Binance finds the whole account flat, instead of cancelling
  the stop the cache still holds, which Binance rejected as unknown until the run ended `unresolved` (#3508).
- Live: an entry is not sent while Binance works an order on the run's contracts that the native cache does not hold
  as working, such as a stop whose cancel rc7 judged done on its own after about 30 seconds while Binance still worked
  it. The entry reads once more, and a second such read refuses it (`LIVE_CONNECTION_UNVERIFIED`), as for differing
  positions (#3509).
- A workstation's Demo-only Live control can ask Binance Demo Trading which order rules it applies to reduce-only
  exits above a contract's market cap (#3869): `python3 -m deploy.live_demo probe <symbol> <quantity>` (`live
  demo-probe`) places a fixed list of orders of at most 100 USDT each with the control's selected Demo key (a limit
  entry above the cap, a reduce-only MARKET close, a reduce-only STOP_MARKET and then a TRAILING_STOP_MARKET of the whole position, a reduce-only limit
  close of what is left) and prints each request and Binance's answer at placement and at trigger. It refuses any
  environment but `demo` (`LIVE_DEMO_ONLY`), runs no strategy and writes nothing to a ledger or the control's root.
- Deploy: an update's image cleanup no longer stops with a `TypeError` on Docker Engine before 28, whose classic image
  store reports `RepoTags` / `RepoDigests` as `null` for an image with no tag or no digest (#3978).
- Market overview: a request whose target does not parse as a URL (such as `//[x`) is answered 400 instead of
  ending the overview service (#3979).
- IDE: a desktop link to a paper run opens the Runs page over the page remembered; on a phone the run's link stays
  in the address. A phone shows a Paper service that never answered as not connected, not as having no runs, and a
  run's page says so instead of loading forever. A sealed paper run's phone page takes its start, stop, drawdown and
  starting balance from the seal (#3979).
- Live: the drawdown brake's 15 s read takes the account alone, no longer every open order and each contract's
  configuration and commission. A run's request weight falls from about 1,000 to about 525 a minute with one contract,
  and each further contract adds about 6 instead of about 104, so many-contract runs stay well inside Binance's
  2,400 limit (#3982).
- Live and Paper: after Binance bans the IP (a 418, or a 429 with a Retry-After), the product sends no read of that host
  before the end Binance gave, where the drawdown brake used to read every 15 s and lengthen the ban. A run with a
  position open still stops once its equity is a minute unread, and is not released until the account can be read
  again (#3995).
- IDE: Live's Confirm stop button draws a stop sign (a square in a ring) instead of a square that read as a
  checkbox, and the note under the armed stop panel saying it waits 10 seconds is muted rather than faint, with
  room under it (#4015).
- IDE: the phone Live page's Request stop… button draws the same stop sign (a square in a ring) as the desktop's
  Confirm stop, instead of a square that read as a checkbox (#4023).
- Live: a held start whose inherited stop filled at Binance (its fill dropped by rc7's reconciliation) asks Binance
  natively for the run's open orders before it ends `held_flat`, so the stop's fill closes the native cache's position
  and the next start trades instead of ending `venue_flat` at once (#4025).
- Live: a run started again during a Binance ban, whose first read meets the ban, now waits for the ban's end (or a
  stop) before it hands the start back, so the control's next start no longer sends a read during the ban (#4030).
- Live: a run holding no position and no order, whose process meets a Binance ban, now ends that start as an
  interruption does (the run goes on) instead of letting Nautilus reconcile every 10 s through the ban, about
  14 requests a minute that lengthen it; its next start waits for the ban's end (#4039).
- Paper denies an entry a source submits during its market exit at once (`MARKET_EXIT_IN_PROGRESS`), as a replay does.
  Before, it waited for its terms read and was sent when that ended after the exit.
- IDE research graph: a fold bar with no shown parent (such as the bar of a line's first, unpassed versions) sits at
  its own versions' first trial instead of trial 1, and fold bars count in the canvas's bounds, so the bar and its
  toggle can be panned to and clicked instead of being drawn off the canvas (#3864).
- product-doctor: after a `shown` finding the extra pass walks every other path into the same state (cancel, market
  exit, close, warm-up, restart). One `soak` lens (deployed-shape strategies, several contracts, accelerated hours on
  the loopback venue or a temporary Paper run; upgrade from the last tag and a line bump on a scratch host) replaces
  `faults`, `interrupt`, `operation` and `lifecycle`; `results` is a read-only invariant scan over the active
  market. Binance Demo is named reachable for exchange behaviour; only the real account and the release host itself
  stay outside. A full audit no longer reruns open findings' proofs; the fixer's reproduction is the only check after
  the refuter. The `fixed` lens rechecks only code repairs whose test fails without them. Every issue names the lens
  that found it, and the skill's own text changes only for a defect found outside it that its method could not reach.
- product-doctor's change check measures a change's lines with `doctor.py net BASE --tree BRANCH` (product code, tests
  and the rest apart, from where the change left its base). A `fix` or `refactor` whose product code grows is a `shown`
  finding, fixed before the merge by a removal in the mechanism it touches, unless its description names why no smaller
  change holds.
- product-doctor's `recheck` also runs a repair's JavaScript and TypeScript tests (`x.test.mjs`, `.cjs`, `.ts` beside
  their code) with `node:test`, so an IDE or Node-service fix is confirmed or refuted instead of reading "no test". Only
  an assertion failure counts as `fail`; an import or other error says nothing. A tree reads each package's installed
  packages from the main checkout, and a test whose packages are not installed there reads `error`.
  A probe's or test run's child is stopped with everything it started (node:test's process per file) at its timeout
  or when the audit stops.
- product-doctor tells the user its report without the coverage rows read `examined`, which the record keeps. Its
  slimming rules say a refusal's tests, like the refusal, are slimmed only as an `authority` item.
- product-doctor's `report` marks a claim `overturned` when a refuter's own probe reads the property holding, and
  counts it apart, instead of printing it as `shown` and counting it among the shown findings.
- product-doctor: `doctor.py scan` no longer reports when records last examined each object, item or `@` name, nor a
  queue of what they left unexamined: only two November records fed it, and none since; an evidence gap is an
  issue instead, and Find reads the last two records for the lens group to take.
  Its `fixed_files` is the ten product files fixed most (three times at least), tests excluded. `probe --before` and
  the report's "At the last audit" column are gone; `run` and `unexamined` judge a subject against `--tree`
  (default `origin/main`), as the other commands do. Find stops when fixing outpaces findings or the last two `find`
  audits confirmed nothing above minor and no repair since recurred.
- product-doctor: growth in a change is a finding only when a smaller change on a scratch copy passes the same
  probes; a description no longer excuses it. A fix restates its mechanism when one of its product files has ten or
  more fixes in 28 days (`scan`'s `fixed_files` now lists all of them) or when findings closed in that window share
  its cause; a restatement that keeps every refusal's outcome and its tests is no authority item. A change check fixes
  base-shared readings of the cause it repairs in the same change and walks every other path into the same state;
  `recheck` takes the branch squashed onto its base. An audit's record (theme, signals, what it left out) is its
  minor-findings issue, with no `docs/plans/doctor/` file. Soak's upgrade stops and resumes each step. `slim` drops
  Next.js route-segment exports from `dead`; `scope`, `net`, `unexamined` and `report` no longer take `--timeout`.
- product-doctor's rules no longer contradict each other: a themed audit takes the theme the user names; it declares
  one to three objects and their tests, slimming included; a slimming test is kept by a few mutants of the lines it
  asserts, never a sweep; a slimming audit's non-removal findings take their own issues; adding a missing refusal needs
  no authority, as AGENTS.md says; a record file lands in its own docs-only PR. The
  journey lens compares a page's gates with the server's refusals, keeps duplication a `docs/plans/` decision chose,
  and lets a stand-in backend serve the walk.
- product-doctor's `run` starts its command in a process group of its own and stops what the command leaves in that
  group, also when the run itself is stopped (the row says so in `stopped_in_group`); it names the kept output file
  in its row and no longer waits until its timeout for a background process holding the output open. Its help says
  the command runs without a shell. The skill says a scratch copy is probed as a commit of a worktree, and a refuter
  answers a removal or count claim with a run of its own under the claim's subject.
- `doctor.py slim` lists whole mechanisms a slimming audit starts from, measured on the tree's product code: definitions
  nothing names (or only tests do), copies of 60 tokens or more (names and values aside, tables of values left out),
  definitions in different files whose bodies are mostly alike, and enumerations of three or more literals written in
  several places; each with the lines a removal or merge would save at most. product-doctor's slimming starts from
  them and proves a merge by the merged places' tests and a few mutants of the merged code, not a mutant sweep.
- A product-doctor probe or recheck stopped while it creates its worktree no longer leaves that worktree registered:
  the stop waits for `git worktree add` to finish, then the worktree is removed as on any other stop.
- product-doctor's probe and recheck trees are detached worktrees instead of `git archive` copies, so product code and
  tests that call git (source hygiene, the checkout checks) run there as in a checkout; a stopped command still
  removes them. A probe's verdict compares whole
  readings by digest, not the first 400 characters a row shows. `run` gives a `bash -c` or `zsh -c` script pipefail, so
  a pipe through `tail` no longer hides a failed command (a writer `head` or `grep -q` stops fails it too). `run`, `unexamined` and `probe --refutes` say in their help
  and refusal how identical output, not-examined rows and run-recorded claims are counted.
- Fixed: replay, Paper and Live hold reduce-only market-type exits to the contract's market orders' cap (`MARKET_LOT_SIZE` `maxQty`, `ORDER_RULE`, rule 9), as they already held `STOP_MARKET` entries: a reduce-only `MARKET`, `STOP_MARKET`, `MARKET_IF_TOUCHED` or `TRAILING_STOP_MARKET` order, a `close_position` and a `market_exit` above the cap are refused at placement. Binance Demo refused a reduce-only `MARKET` and `STOP_MARKET` above the cap with -4005 (#3869); before, a replay filled such an exit. `MARKET_IF_TOUCHED` and `TRAILING_STOP_MARKET` were not sent on Demo and are treated like `STOP_MARKET`. Limit-type exits stay unchecked (#3938).
- A replay's exposure row labelled with bar time T now holds each position as it stood at T (its fills and funding
  stamped at or before T), as the account row the mark-equity path reads at or before T does. A position closed or
  opened on a fill between two bars (resting limits and stops under `--execution quotes`) was valued after that fill,
  so a mark drawdown at T could vanish and a later entry leak into T; a HEDGING position ID closed and reopened is
  held in the cycle open at T. A funding settlement stamped just after a label now shows in the next row's
  `realized_pnl`, and the drawdown split counts a closed cycle from the first label at or after its close. Runs
  sealed before keep the numbers sealed with them (#3652).
- `live compare` attributes an equity difference that is exactly the one price-precision marks make as
  `mark_rounding`, as `paper compare` does, instead of `unexplained`; any other difference stays `unexplained`, and a
  Live minute's fills are still cut at the minute's end (#3660).
- Registration: `retry_of` must name a registration that consumed a grid source of the new one, or one testing the
  same change (the same published parent and difference; for a root, the same strategy_id) with a retryable trial;
  otherwise `RETRY_NOT_ALLOWED`, before the interpretation gate. An unrelated candidate can no longer name a failed
  registration to skip `INTERPRETATION_REQUIRED` for its invalid run (#3662).
- A Paper start that names both `symbols` and `universe` is refused (`USAGE_ERROR`); before, the pool started and the
  contracts were dropped. A pool start reusing an operation ID now replays only a start whose contracts equal the pool
  its market day held at its declaration, and is otherwise `OP_ID_CONFLICT`; before, it replayed a `--symbols` start.
- Fixed: every start of the compose ledger service refuses (`SERVICE_CHECK_FAILED`) a database its `service.json`
  records but no ledger profile in its profile directory (`TRADE_LEDGER_HOME`) names at that service directory: a
  data directory moved while the profiles still name the old one, or a database `ledger init` made on the service
  from a shell with another profile directory. Before, the service served such a database without checking its
  schema version. The refusal names the databases; putting each one's profile in that directory lets it start
  (#3695).
- `paper compare` attributes a group whose first difference is its entry's quantity, in the direction the funding
  Paper's Sandbox account did not book before it moves an equity-sized entry, to the new cause `unbooked_funding`
  instead of `unexplained`; its evidence lists that funding. comparison.json is `run-comparison@2026-11-29.1`. Live
  books funding at Binance and is unchanged (#3717).
- A line's coverage counts a month only when the tables its start's precheck required hold it too: metrics for
  `--metrics`, quotes for `--execution quotes`, aggregate trades for `--trade-ticks`. `line select` gives a
  `--metrics` or quote line its development period and veto reserve from where that data begins, and a pool line's
  coverage is its first universe month whose every member holds that data (before, the stored container arguments'
  resolved `--symbols` stood in for the pool). `line history`, `line close`, `research history` and
  `require_unfalsified` plan each participant's veto years only from its run's coverage start (the pool's first
  universe month, or for named contracts the first day each one traded,
  and the first month of each table the run required), so years the engine would refuse (`METRICS_MISSING`, `QUOTES_MISSING`) or
  that precede a selected contract's listing are no longer replayed or counted missing (#3759).
- The Paper runner turns transparent huge pages off for its process (and its Redis child) at start. On a host with
  THP `always` its heap was backed by 2 MiB pages and kept growing with no data held; a six-contract run's container
  used 279 MiB after its warm-up with THP and 182 MiB without, against a 384 MiB limit (#3782).
- A strategy source that reaches an order command through `super()` or a strategy class (`super().submit_order`, `Strategy.submit_order(self, ...)`, a kept or passed `super()`; likewise modify, cancel, close and market exit) is refused at load (`ORDER_RULE`); such a call skipped the order rules, Paper's checks and Live's custody (#3793).
- Paper and Live hold an unsent entry through one shared mechanism (`engine.unsent.Waiting`): a source's cancels and
  market exit reach a waiting entry the same way in both modes, with each mode giving only its store, its connection
  check and what a refused cancel does. Live ends a run after a stop's late flat read in the same block as a clean
  stop, without setting a flag nothing reads. No behavior change.
- A position close (`close_position`) during the strategy's warm-up is refused (`ORDER_RULE`, rule 8) in replay, Paper and Live, as a market exit is; it went past the warm-up check (#3820). A Paper entry is checked against the order rules before it waits for its terms read, as Live checks it before its account read: one submitted during the warm-up is refused at once, as in a replay, instead of being sent if the warm-up ended before its read was released (#3825).
- A Paper HTTP start that names no contracts and reuses an `op_id` replays the earlier run only when its contracts are
  those of a research replay of the candidate's source (or the research ledger holds none), and otherwise answers
  `OP_ID_CONFLICT`, as a pool retry does; it used to replay any earlier start (#3821).
- The release host's ledger answers healthy only once Paper's database answers with the Paper controller's accounts,
  so a new data generation's start step no longer reads Paper's database before the new mirror made it, which failed
  one tick with a release failure notice. `ledger service check --controllers DIR` reads both databases as that
  controller does.
- Fixed: `research register` and the replay entry refuse (`USAGE_ERROR`) an `--execution` value the runner refuses,
  before any market export or container start; before, registration accepted it and the runtime refused it later.
  Registration now reads `--start`, `--trade-start`, `--end`, `--execution` and `--metrics` with the runner's own
  declarations instead of restating them (#3872).
- IDE research graph: while the "N of M shown · Expand all" summary is shown, the canvas keeps a row free above its
  first row and the summary stays on one line (its count truncates in a narrow canvas), so it no longer covers row
  0's version or fold bar and they can be clicked (#3875).
- IDE Live views: a working order's side, type, quantity, price and trigger come from its latest native event that
  carries each, so a protective stop the venue accepted (OrderAccepted carries only ids and times) still shows as the
  position's stop on the phone Runs card, desktop holdings, stop sheet and chart (#3877).
- IDE desktop: an unresolved Live run is announced where the user arrives, with "Open Recovery" leading to the run's
  Recovery section (now first in its Details); the toolbar run menu files it under its own "Unresolved" phase, not
  "Not started", and opens on Live while one exists (#3878).
- A Live STOP, maintenance and the release barrier no longer wait behind the Live page's Paper reconciliation:
  `live paper-compare` checks the private root under the account lock and compares outside it, under its own
  paper-compare.lock, as the daily comparison does (#3915).
- The Live page asking again for replay evidence first answered `unknown` reads it again after five minutes, as
  promised; before, it stayed `unknown` until another candidate or contracts were asked (#3937).
- Registration and replay refuse runner arguments the runner's own parser refuses (`--help`/`-h`, a value no
  option takes such as `--leverage 3 4`) as `USAGE_ERROR` before any export, instead of passing them to the runner.
- The daily GHCR retention run now deletes pull request image versions of trade-ide, trade-service and
  trade-docker-api older than 30 days, under the script's existing rules, instead of only listing them.
- The closing history test combines the veto years and the holdout as a three-valued `and`: with a reading missing
  (and a control run present, since one that does not reproduce voids the row), a part already short of the targets
  decides the verdict (`meets_targets` false, `judged_on` `veto`, `holdout` or both), so validation registration and
  Live refuse such a candidate `CANDIDATE_FALSIFIED` instead of `HISTORY_UNDECIDED`; it stays undecided only when no
  part it read falls short. `judged_on` gains the value `veto` (#3895).
- Fixed: replay, Paper and Live refuse a `STOP_MARKET` entry (the one market-type entry the order rules allow) whose quantity exceeds the contract's market orders' cap, Binance's `MARKET_LOT_SIZE` `maxQty` (`ORDER_RULE`, rule 9). Before, Nautilus's one `max_quantity` held only `LOT_SIZE`'s cap for limit orders, so a replay could fill a stop entry that Binance refuses. The market directory stores the cap in a new nullable `max_market_quantity` column of its `instrument` table, verbatim from exchangeInfo. No rebuild is needed: instrument rows written before the upgrade hold no cap and read as null (no check), since public archives keep no past exchangeInfo, and the first follow after the upgrade appends each contract's current terms with it. Like every term, a replay applies the market day's snapshot to its whole window. Reduce-only exits are not checked until Binance is shown to apply the cap to them (#3552).
- The research page's graph service draws a graph an open page asks for before the open lines no page follows, so a
  line chosen right after the head moves waits only for the draw already running, not for every open line's.
- An interrupted Live run no longer ends for good when the first account read of its start again succeeds only after
  retries that together take over 30 seconds (`LIVE_OBSERVATION_STALE`): that read's age counts from its last answer.
  Every other account check is unchanged.
- research-round and the advice of `SOURCE_PRECHECK_FAILED` and `SOURCE_ALREADY_EXPOSED` no longer promise that a later
  review makes a source registrable after a precheck that traded with activity unresolved: that precheck ends the
  revision, and its window is found on a temporary ledger first (#3529).
- `line close --help` lists what a closing summary states: the history test as a falsification test with veto and
  holdout apart, the holdout's earlier searches and the forward read's date; research-start no longer repeats it.
- When the IDE cannot read a backtest or its daily bars, the chart, the trades window and the status bar say why
  (offline, the product's failure) instead of that this IDE does not serve them; only a missing route says that.
- The IDE's Copy link of a version always names its research line, and an address naming a version the line does not
  hold says so over the page instead of silently showing the recommended one.
- An interrupted Live run no longer ends for good when the connected account read of its start again fails
  (`LIVE_ACCOUNT_UNAVAILABLE`) or takes over 30 seconds: that start ends as an interruption and the run starts again
  within the hourly limit. A read that succeeds and is refused still ends the run, as does a first start's failed read.
- An interrupted Live run no longer ends for good when a socket disconnects during its start again, before the
  connected account read is verified: that start ends as an interruption and the run starts again within the hourly
  limit. A disconnect on a first start still ends the run; one after verification still only closes entries.
- A development window a day or two short of two years that starts on the 29th to 31st keeps its quarters (#3679).
- The IDE's Research page no longer shows a retracted recommendation as current: one that names no version ends the
  earlier one in the summary, the toolbar and on the trial axis, as `line list --readings` already reads it (#3680).
- A research trial still running, or killed, no longer empties its version's readings on the IDE's Research page, its
  comparison with its control or its tested predictions: they are its latest run's, and its registration the one that
  run was bound through (#3681).
- The IDE says its graph's update failed while the IDE service is down and the browser cannot reconnect its event
  stream, until the stream is served again; it showed the old graph with no warning (#3682).
- A backtest whose report could not be read is asked for again when its panel is shown again; it stayed failed until the ledger's next commit or a reload (#3683).
- A version focused with the keyboard on the IDE lineage shows the focus ring (#3685).
- Market heatmap labels and changed words of a comment in a dark source diff keep 4.5:1 contrast (#3686).
- A sidecar that answers the IDE something other than HTTP gives a 502 with its refusal; the connection was dropped (#3691).
- `replay report --directory` without `--trial-id` works where there is no ledger, as its help says (#3708).
- A veto year cut only by a candidate's warm-up is a whole year again, so `research history` and validation registration read the reserved veto year instead of judging on the holdout alone (#3760).
- `research history` no longer reads a control segment that an interrupted `line history` left without a run as a
  control that does not reproduce the research run: the row keeps its summary with `control` missing until the test
  resumes, instead of voiding it (#3761).
- A veto year the warm-up leaves under 90 days to trade is read on its drawdown alone, so a candidate that lost more than the drawdown target there is refused instead of being judged on the holdout alone (#3823).
- Live: the launch page's Strategy column says the closing history test first (passed, falsified, or undecided with
  what it lacks), read from the serving Live control (`GET /candidates/<id>/<rev>/history`), and Check account names it
  while it has not passed. The target rows say they are the development-period reading and that the history test
  decides. Replay evidence is read at the leverage typed on the page
  (`GET /candidates/<id>/<rev>/evidence/<leverage>/<symbols>`), as preparation reads it, and waits for a valid one. A
  found Candidate counts as met in Strategy's "N of M met", instead of leaving the count. The Paper reconciliation row
  offers to run the version in Paper on the typed contracts, or, while its Paper run is unsealed, opens that run and says
  what remains (stop it to seal it; the market must cover it).
- IDE: an IDE with no Live control (a workstation) now says so on the Live page ("This IDE has no Live: Live runs only
  from the release host's IDE") instead of "Live is not answering", and rows held back only because Live is absent or
  away are marked as waiting, not failed. The proxy answers such an IDE with `LIVE_NOT_CONFIGURED`.
- Live refuses `LIVE_PAPER_UNRECONCILED` at a run's first start, before any key or container, instead of at
  preparation, so the read-only account check reads the wallet (the one a replay must start near) while the Paper run
  is still being compared; the Live page opens Check account without a reconciled Paper run and keeps Start shut until
  the Paper row passes. An interrupted run started again as itself is not asked again (#3894).
- IDE: the stage chosen for a version (Backtest, Paper or Live) is kept through a reload of the browser tab, so the
  Live page no longer redraws the backtest first. The toolbar's run picker, with no Live run listed, offers New live
  run, which opens the launch page for the selected version.
- Live: the launch page's Replay at wallet row offers a replay from the wallet the account check read. The serving Live
  control replays the newest passed sealed run of the candidate on the run's contracts at its leverage by its own
  recorded identity, changing only the starting balance and the image (the execution image), in a child container
  (`live wallet-replay`); the row says while it runs, and whether its audit passed, with its headline. A passed one backs
  the run: preparation records it as an `evidence` entry naming that sealed run at the wallet's balance (nothing else is
  stored). Before, once a line was closed no wallet-scale replay could be made for its candidates.
- A Web release asks GitHub for `deploy-ready` eligibility once inside each Live barrier instead of also just before
  it (two fewer fetches per release). A withdrawal met while Live turns busy at the final admission now rolls back as
  a wait (no failed marker) instead of a failure; the next tick does not choose a withdrawn record.
- A strategy source that names one of the runner's own private names on its instance (those beginning `_live`, `_metrics`, `_paper`, `_replay`, `_runner`, `_source`, `_unsent` or `_warming`, such as Live's session `self._live`) is refused at load (`SOURCE_REACH`); the runner's other private names now carry one of these words, so a source's own private helper no longer shadows the runner's (`_foreign`, `_orders_allowed`, `_breach`) nor reaches its state (#3830, #3838).
- `engine.compare_reports` (paired acceptance and the cross-CPU runtime-image checks) also requires equal semantic
  fingerprints of `order_events`, `exposures` and `fill_volumes`, and refuses a report directory without them.
  Before, two replays differing only in those tables passed.
- `paper start` takes the contracts of the candidate's last research replay when it names neither `--symbols` nor
  `--universe`, and refuses `NO_LAST_REPLAY` when there is none, as the page's start did. The page's start now
  forwards every start to `paper start`, which alone decides an operation ID's retry: a retry declared at another
  leverage is `OP_ID_CONFLICT` from both; before, the page replayed it.
- Ledger: a local ledger service (`ledger init`, `ledger temp`) takes a free port at each start and records it in its
  service.json. A start used to reuse the port of its first start and failed with `LEDGER_START` when another process
  had taken it meanwhile (#3996).
- Live: each repeated mechanism has one place (#3870 B1–B5): dropping the outstanding account read
  (`drop_observation`) and starting the next entry's read (`next_entry`, which now also checks that entries are open
  at both `dispatch_entry` sites); the denied-entries count reads the journal through `live_records.journal`; one
  give-back decision (`Session.give_back` returns whether the start ends as an interruption); one native-event
  recorder for the source and the Closer (`record_native`); one per-contract, per-side sum of Binance's position rows
  (`venue_legs`). Stricter in states normal use does not reach: a damaged journal counts no earlier denial; a STOP or
  source failure that arrives before an unread connected read ends the run instead of handing it back; a non-zero
  position row on a side other than LONG or SHORT, or any position row without a side, is not judged.
- Paper: one session gate (`Session.command`) decides whether a source's cancel, position close or market exit is
  sent during a recovery, reached through the shared `unsent.Waiting` hook; the order-rule check that sends a refused
  entry at once is back in `submit_order`; `PaperInputs` keeps one start field, `input_start_ns`. No behavior change
  (#3870 A1–A3).
- A validation refused with `CONFIG_MISMATCH` no longer tells the Agent to publish a grid for a runtime contract
  (that check is gone), and the refusal catalogue drops `WITNESS_UNAVAILABLE`, which nothing raises: an unreachable
  timestamp authority stays a witness status reason.
- The `candidate new` scaffold's `equity(event_ns)` reads the account as of the minute before the deciding close instead
  of `portfolio.equity`, so Paper and replay size an entry alike while other positions are open, until a funding
  settlement with a position open (Paper's account books none). Published sources keep their own helper: copy the new one into a new revision.
- Live: `live web-command` no longer offers `--action resolve`, which no control handled (it was always refused
  `LIVE_CONFIG`); the never-raised `LIVE_CREDENTIAL_CONFLICT` code and repeated in-lock checks are removed (#3980).
- A source's market exit in Paper also cancels its entries that still wait for their terms read, as Live does and as a
  replay cancels a resting one. Before, such an entry was sent once the exit had ended, or denied while it ran
  (`MARKET_EXIT_IN_PROGRESS`), which failed the run's integrity.
- The first-start reset says to move the old Paper backup aside (a new Paper database's backup into it was refused in
  the service log only), and troubleshooting says that no product command restores a ledger from a local backup.
- product-doctor checks a change before it merges: a fresh session probes the states the changed code can meet
  against the base; what the change made is fixed in it, what the base shares becomes an issue. It states the
  change's net lines and the mechanisms and tests it adds and removes; growth a smaller change avoids is a finding,
  and the PR body carries it. AGENTS.md asks for it before a product-code PR is opened.
- Doctor findings live only in `agent-finding` issues, in English, authority items included (label `authority`, which
  grants nothing by itself). `docs/plans/doctor/index.zh.md` keeps only the shapes kept on purpose; its rows before
  2026-11-23 stay at their last commit (`docs/plans/doctor-issues-20261123.zh.md`).
- product-doctor gains a `journey` lens: each task the user names is walked in the IDE, on the audit's own server, as a tree of steps, finding longer paths than the data allows, deciding values that are not prominent, and what a task draws twice or never uses.
- product-doctor has a `logs` perspective: an audit reads each deployed service's own log since the last audit for
  restarts, kills and errors or warnings that repeat or grow, traces each to the code that wrote it, and keeps Live
  and Paper records out of its public findings.
- product-doctor: an overall audit first ranks signals and takes one theme (stop harm, slim, find, friction); the full
  list runs only when named or before a new version line. Slimming has its own proof rules.
- product-doctor keeps its evidence with `.agents/skills/product-doctor/assets/doctor.py`: audit commands, probes with
  a control, costs over sizes and rechecks of repairs, from which it writes the coverage and finding tables. An audit
  that left an item unexercised is a partial audit. It is advice: it gates nothing. A full audit's list gains
  interrupted operations, rechecks of `fixed` rows, a module outside recent work, and every other listed line
  (`docs/plans/doctor-product-20261123.zh.md`).
- product-doctor's `scan` lists in `fixed_files` the tenth of files fixed most often (at least three times), with no
  top-20 cut. A fix on such a file, or on an object with three open findings, is one restatement that closes them
  without growing the file; the change check tries that restatement first. A themed audit stops searching for new
  findings while the open backlog outruns closing, or once two searches found nothing above minor and no file is
  fixed again and again.
- `product-doctor`: `doctor.py scan` lists the objects of the tree with what changed and when each was last examined;
  `doctor.py scope` declares a themed audit before its evidence; a full audit needs every object. Subjects are
  `OBJECT:SCENARIO`, so evidence directories begun before cannot be continued.
- product-doctor keeps what an audit left unexamined: the report puts those rows in the coverage table the record
  keeps, `doctor.py scan` lists the ones no later record exercised, oldest first, and a Find audit takes them first.
- Details and Runs show, for a backtest, its annual return's bootstrap interval, its deflated Sharpe range, break-even
  fees, daily turnover, its fills' shares of their minute's volume and its net by closing order. `research
  multiple-testing` reads a line's multiple-testing reading with its runs' deflated Sharpe ranges on its own.
- Details and Runs show, for a backtest, its development quarters (windows under two years), its Lo-adjusted Sharpe and
  its net without the top contract; the recommendation's "Picked from" tip gives the independent trials.
- Live: a strategy source's own `owned_position` method is no longer shadowed by the runner's ownership check in
  Live, so Live calls the source's method as replay and Paper do; the runner keeps no public name beyond Nautilus's.
- The desktop research line menu reads "No recommendation" for a closed line without a recommendation, as the phone's
  Research tab does, instead of "No recommendation yet".
- IDE Live: before its first read of Live has answered, the desktop launch page, the Live dialogs and the phone Live run page say
  "Reading Live." instead of "Live is not answering", which now only a failed read shows (#3885).
- A Live run's view keeps, beyond its last 200 order and position events, the events a working order or an open
  position still needs: its latest event and the latest carrying each fact shown (side, type, quantity, price,
  trigger). A stop placed at entry no longer vanishes, or reads as "No protective stop", after about 50 other
  orders, and a long-held position no longer drops off the run (#3888).
- Live: a failed account check says which condition failed. The run view's `host.refusal` gives the refusal code of
  a failed check, read from the runner output the control keeps once the run has ended (as `live logs` reads it) and
  passed only when it is a known code. The launch page's Account check row and the run's account check card say it in
  plain words (cross margin and leverage, clock, minimum size, contract, terms, key binding, runtime and account read codes added; the cash floor refusal now says what it means), instead
  of a list of five possible causes and "Requests has the rest" (#3891).
- Live: a failed account check that refused a condition before replay evidence (the clock, margin mode, funds) names that
  condition on the launch page, instead of blaming the missing replay (#3908).
- Live: a Paper comparison that fails (its container refuses or crashes) shows on the launch page as failed, with the
  refusal or exit status that ended it, and is compared again within the hour (a timed-out one too); the Paper reconciliation no longer
  stays "checking" on a JSONDecodeError (#3912).
- The Live launch page's Account check no longer blames a missing replay when Live refused the check without naming a
  reason: it says Live refused for a reason it did not name, and states that no replay backs the candidate as a separate
  fact. Only a refusal Live names as the evidence (`LIVE_EVIDENCE_*`) is still worded as the missing replay.
- The Paper equity legend colours a return or open profit and loss that reads as zero (0.00, 0.00%) in the neutral
  colour, not as a loss or a gain.
- The Live chart's position level on a Hedge account names the same leg as the side capsule: the leg the latest check
  found without its stop, else the first, with No stop.
- The Live run canvas reads what a run holds one way: the side capsule and the default contract now come from the
  same reading as the Positions line and the chart's position level, so a Hedge-account run holding a long beside a
  closed short no longer shows a flat capsule, and the capsule warns No stop when either leg lacks its stop. An ended
  run (every ended state is flat at Binance) lists no position and no open order on the desktop or the phone, even
  when its records end with one open or a stop still accepted.
- The Paper equity legend's open profit and loss carries its sign: a loss takes the true minus (−1,179.88) as every
  other signed amount does, not an ASCII hyphen, and a gain a plus.
- The Equity switch's return reading (Paper and Live) colours a return that reads as 0.00% in the neutral colour, not
  as a loss or a gain.
- Signed figures across the IDE take their gain or loss colour from the figure as its text rounds it, so one that
  reads as zero (0.00, 0.00%, 0.0000% funding) is neutral. This covers trades, performance, cycles, the trade strip, the profit and loss card (its
  return's arrow too), Live holdings, the readings board, the runs list, the phone's pages and change capsule, the
  market tables and details, and the candle legend.
- Fixed: a delisted contract no longer holds the market's latest day back. A contract's metrics count toward that day
  only while it has a LAST bar after its last metrics day once the bars are more than 3 days (`sources.SETTLE_DAYS`) past it; before, a contract delisted
  in the metrics' newest month or the one before it pinned the day at its delisting until a later month rolled it out (#3977).
- Fixed: a month whose symbol Binance gave to another, ineligible contract (an equity listed that month, its bars not
  imported) no longer names the earlier coin as a member when the coin traded through the month's eve: members are
  drawn from the contracts the import classifies eligible in that month (#3977). Stored months do not change: a
  directory holds the corrected members once it is built anew, and importing such a stored month again refuses
  `UNIVERSE_CHANGED`.
- Fixed: an export refuses a contract name outside the market's symbol shape (`SYMBOL_SHAPE`), a `/` or `..` included,
  before it makes any directory: the name was joined to the cache path, so `../` created directories outside it (#3977).
- IDE: Validate… on the History page opens the Agent under Details in split layout, instead of hiding Details and showing
  nothing (#4003).
- A backtest's daily bars that could not be read are asked again when their chart is shown again; until now the
  contract chart kept its failure, and the equity chart its missing buy and hold, until the page was reloaded (#3575).
- In Paper and Live a source instance that follows several contracts' MARK prices or funding gets each contract's update
  of a minute and of a settlement, as in a replay; one contract's update no longer hides the others'.
- A release or a workstation data generation cutover no longer goes on past a ledger whose health check never
  passed, when compose's wait timed out and still exited 0.
- The IDE's forward, the Paper service and the first-run setup page answer 400 to a request whose `Content-Length` is
  not plain digits; a negative length no longer reads past the body limit and a non-numeric one no longer drops the
  connection (#3697).
- `market coverage` reads each `bar` month file once for all its contracts instead of several times per contract, so a
  call without `--symbols` no longer takes minutes to hours. The output is unchanged.
- A release host's data generation cutover packs the Paper database into the archive (`trade-dolt-data.tgz`) before it
  removes the ledger's volume; only the research mirror is left out. Before, only the Paper database's last backup
  stayed.
- A data generation cutover on a Linux workstation puts `market.json` back. Before, the archive the cutover makes as
  root could not be read by the user running the update, and the market profile was silently left out of `ledgers`. A
  cutover an earlier version left unfinished is finished by that version.
- A workstation update that resumes a data generation cutover starts a failed first ledger start again, instead of
  waiting 30 minutes for one that waited for the stopped IDE page.
- A workstation update that resumes a data generation cutover waits for a first ledger start under way before it
  starts another version's ledger, which could kill that first start midway. After 30 minutes it stops and says what to do.
- Reports, comparisons and `research status` read the day closes of the benchmark and basket about twice as fast: the
  bar opening at 23:59 UTC is selected before any contract name is compared.
- Details' Versus control no longer scrolls the panel sideways for a long control name or, in a narrow panel, an
  interval: the name takes its own line and is cut with the whole name on hover, and labels wrap before values get too narrow.
- The advice for a ledger write refused on a full disk says to free space and then restart the ledger service; rerunning
  the command alone never succeeded.
- product-doctor's transcript reference covers Antigravity sessions and their sub-agents.
- product-doctor audits fewer objects to the end: no cap on findings, a second pass where a finding is shown, and the
  objects no pass took are listed.
- `product-doctor`: `scan` divides the whole tree by size instead of listing top-level directories, outside objects are
  worked out afresh and compared with earlier records, and the listed scenarios are a floor.
- product-doctor: an audit naming an unreached path (`doctor.py unexamined`) is partial; a refuter runs a probe of its
  own (`doctor.py probe --refutes`); an issue carries its probes and how normal use reaches the defect; a security
  finding stays out of public records.
- product-doctor: a focused diagnosis again covers its remedy and issues, a finding names its perspective from
  `lenses.md`, and outside literature is read with the research keys.
- product-doctor's budget no longer cuts listed lines, refutations or second passes; `doctor.py report` calls an audit
  full only when every line was exercised, and an artifact the command did not write is no evidence.
- product-doctor states its budget first, keeps one evidence directory its sub-agents record in, rechecks issues on the
  audited objects, and refutes design challenges too.
- product-doctor runs at most four passes at once and one heavy load among them, counts its own tokens, starts no
  new pass past 70% of its budget, and challenges designs beside the first passes.
- A market import takes the months of a coin before Binance gave its symbol to an equity (NU, ANT, MDT): the months before
  the equity's onboard time are classified by name and imported on terms inferred from their own trades. Stored
  months do not change: a directory holds them once it is built anew.
- `replay run --registration` refuses an ended line, a source outside the grid and a consumed grid point, and
  `registration add` a missing interpretation and a due review, before the market export and the image probe. Hashing an
  export streams its files instead of holding each one in memory (#3458).
- The backtest equity chart's yearly rows are gone again, and its legend keeps to the equity, return, buy and hold,
  basket, replay, open profit, day return and drawdown below the peak (`vs pace`, `exposure`, `costs`, `held` and
  `worst` are gone from it). They were removed at the user's request in #3194 and #3198 and restored by #3211.
- Where this deployment's market lacks a backtest's days, the page says so: the legend keeps `hold` and `basket` as a
  missing value with the reason, and Details keeps the Alpha and beta card with the report's reason. Before, all three
  disappeared. A buy and hold that lacks a contract's bars is no longer drawn from the others alone.
- A cached market export no longer reads bar files to find where contracts stopped trading, and one not in the cache
  reads each contract's LAST and MARK bars together. The exported files are unchanged; cached exports are written once
  more. The cache key now covers the whole months after the window through the market day.
- A first Paper backup that is interrupted or fails (a full disk) is made again by the next sync; before, every later
  one was refused because the directory held no Dolt manifest. A failed backup sync says why Dolt failed.
- A new line's first ledger start that is killed while it publishes no longer leaves a ledger that starts but can never
  publish, and the container is not healthy before the new ledger is on `main`. Every killed first start is now
  `BOOTSTRAP_REFUSED` until the documented reset.
- A release interrupted after its Web commit no longer leaves the data generation journal at `done`, which made a later
  release's rollback skip its checks of the previous version: every tick ends it once a version that reads the new
  generation is routed.
- A release host's data generation cutover that failed while archiving (a full disk, a crash) goes on by itself. Before,
  the next ticks asked the ledger it had already stopped whether Paper was idle, and waited forever.
- `research unchanged` (and the Research page's redraw check) now answers changed when a registration of the line names another in `retry_of`, which can lift the line's `INTERPRETATION_REQUIRED` gate (#3790).
- The research graph takes a version's status from its latest research trial that has a run: a replay that still runs
  or was killed no longer shows the version as Superseded, nor lifts a masked one while its retry is open.
- `market follow`: a hole month with an archive not cached yet no longer keeps the old copy of a later day Binance
  republished (#3688).
- A line without a recommendation opens on the version of its latest research run instead of its first version, which
  was often never replayed; the toolbar no longer draws an empty recommendation readout (dashes and "Unchanged for 0
  runs") on such a line.
- IDE: the status bar no longer reports "no round for N h" while a long market-import round is in progress and the
  service is healthy: `/api/market-import` measures staleness from the running round, as the healthcheck does (#3692).
- The Market page and the phone Market tab say "Offline" with the age of the prices they still draw while the overview
  service is not answering. The phone Runs tab says Live is "Reading" until its first read of Live has answered,
  instead of "Not connected · No Live run", which now only a failed read shows.
- The phone Research tab's opened row no longer repeats the max drawdown and annual return its badge already shows; it
  keeps the drawdown track to the limit and whether the return meets the minimum. A closed line without a
  recommendation reads "No recommendation" instead of "No recommendation yet".
- The IDE reopens its event stream after a proxy answered it with an error (a 502 while the IDE restarts) and says
  the update failed until then; it stayed on the old graph with no warning before (#3553).
- `judgment add` refuses a body that is empty or only blank space (`JUDGMENT_BODY_EMPTY`), so an empty `--body` file
  can no longer satisfy the interpretation, recommendation or priority a line requires (#3663).
- A replay whose source cancels (or updates) an order before a contract's unpriced termination is no longer judged
  `ORDER_OPEN_AT_TERMINATION` when that order was cancelled, expired or filled in full before it.
- `market lifecycle` refuses a manifest whose episodes mix text and number `start_ns` (`LIFECYCLE_INPUT`) instead of
  failing with a traceback (#3701).
- `line close` run again with the same summary returns the closing `ledger_commit`, as its `--help` says.
- `research-round` recomputes and reports the distance to liquidation before prechecking a candidate that changes the
  largest allowed position; one for which `bars` no longer suffices stays smaller or needs `quotes` (#3534).
- Live: a run killed inside a stop that was to end it (the drawdown brake, a missing protective stop, any failure) no
  longer starts again to trade, or to hold with nothing closed: the next start finishes that stop (no source, its
  positions closed, its orders canceled) and the run is over (#3521).
- Live no longer ends the run and closes every position when the source cancels an entry, or exits, while an entry
  waits for its account check or is held: that entry is never sent, ends as `CANCELED`, and the run goes on.
- A Live start interrupted after Docker made its egress container and before the container joined the bridge network is
  finished by the next start. Before, every later start of that run ended in `LIVE_IDENTITY_CHANGED`.
- A sealed Paper run that stopped before its first bar is answered as unreconciled at once on the Live page; it stayed
  `checking`, with a new comparison each hour the page asked.
- A bars `replay explore` inside the window of a research trial run with quotes now counts as replay evidence, so
  a candidate researched with quotes no longer always refuses `LIVE_EVIDENCE_MISSING`; the replay that backs a run is
  still one in bars.
- A held Live start that fails (a connected account read refused, a lost connection, lost storage) exits 1 with
  `unresolved` as any failed run does, instead of `reconcile_stopped` and 0.
- A Live entry waiting for its account read when another contract of the run returns to TRADING is held and read again,
  as after a lost connection; it no longer ends the run with `LIVE_OBSERVATION_STALE`.
- IDE Live launch page: the line under Check account or Start names the row that holds it back, not only its column
  ("Needs a reconciled Paper run first (Strategy: Paper reconciliation)."), since that row can sit below the
  column's fold.
- IDE Live launch page: the Source row is shown only; the Candidate row alone holds the gate the two repeated, so a
  missing candidate is said once and counted once in Strategy's "met" count.
- Live denies an entry a source submits during its market exit at once (`entry_denied`, detail
  `entry_during_market_exit`), as a replay and Paper do, and the run goes on. Before, it waited for its account check,
  whose timing decided whether it was sent or denied and ended the run.
- In Live, a source's `market_exit()` that Nautilus ignores (it is exiting already, or not running) no longer cancels its
  entries that wait to be sent, as in a replay and Paper.
- Live needs a Paper run in which at least one order group agrees with its replay. Before, one explained difference on
  each contract, such as a late bar, made every later group its consequence whatever its size, so a Paper run whose
  orders all differed was reconciled.
- A Live run no longer cancels every order on a contract, protective stops included, because one of its own orders closed, was being changed or was not yet acknowledged when Binance's open orders were read; a closed order Binance still shows at the next read, and one the run does not know, are cancelled as before.
- A Live STOP that closes the part of a position Binance still holds waits for that close instead of ending `venue_flat`
  with it in flight, or cancelling it on the next tick.
- A Live STOP whose closes leave only what Binance no longer held in the native cache now ends `venue_flat` on an
  account read taken after the node stops, and refuses `LIVE_ACCOUNT_NOT_FLAT` (the account slot stays held) when
  Binance still holds a position or order; before, it kept the read taken before its first close (#3727).
- `live status`, the Live page and Telegram name a Live run's own stop reason after it was interrupted once or had ended
  a held start, instead of `interrupted` or `held_flat`.
- The type check covers `deploy`. Its Paper host's controller steps are `create_controller`, `controller_health` and
  `warm_controller`, no longer overrides of the Web host's `create`, `health` and `warm` with other signatures, and a
  container gone between a release's two inspects fails it with a `RuntimeError` (#3710).
- The Live daily summary no longer skips a day on which a run only recorded minute results: minute times from the run view (strings) now count as activity (#3788).
- `research-start` states an option's development period by the rule in `line select --help` and the contracts'
  `member_months`, not by the command that writes the line, and tells the user before registering when `line select`
  returns another period (#3557).
- Paper no longer sends, and fills, an entry that the source cancelled while it waited for its terms read: the entry
  ends as `CANCELED` and the source gets `OrderCanceled`.
- A Paper command that times out or cannot start is that run's failure, shown on it, and an unexpected failure of a
  pass no longer ends automatic sealing and resuming until `paper serve` restarts.
- A Paper comparison whose working directory cannot be made (a full disk) can be started again. Before, the run stayed
  "comparing" until `paper serve` restarted.
- Paper sends an entry only on an active USDT-margined perpetual (status `TRADING`, contract type `PERPETUAL`, margin
  asset `USDT`), from the same `exchangeInfo` read as its terms check, under one rule shared with Live's admission.
  An entry on another contract (a `SETTLING` one still streams bars) is not sent, is journalled as `entry_not_sent`
  with code `PAPER_INSTRUMENT`, and the run goes on; reduce-only orders are unchanged (#3674).
- A Paper source that begins a `market_exit` before its recovery's back-fill has ended (in `on_start`, for one) now has
  that recovery refused (`PAPER_RECOVERY_UNAVAILABLE`) instead of going on sending closes after a refused back-fill.
- In Paper, a source that cancels another instance's entry still waiting for its terms read is refused `ORDER_RULE`, as in
  a replay and Live, instead of a `RuntimeError`.
- Paper counts a waiting entry's GTD lead (605 seconds, order rule 5) from when its source submitted it, as a replay
  does, not from the end of its terms read: an entry on the boundary, sent or cancelled while it waits, no longer
  stops the run with `ORDER_RULE`. Every other order rule is still checked when the entry is sent or ended (#3658).
- A Paper run whose source is refused when the runner loads it seals `complete` with `REFUSED:<code>` instead of
  `invalid` without the code. A runner that leaves no journal still seals `invalid`.
- `paper compare` names `mark_rounding` for an equity minute whose difference is exactly the open positions' profit at
  Paper's price-precision mark less that at the archive's finer MARK close, so Live no longer refuses a faithful Paper
  run on a coarse tick; any other amount stays `unexplained`. Comparison format `run-comparison@2026-11-24.1`: cached
  results of the older format are compared again.
- A Paper source's `market_exit` is held back as its `close_position` is: after a refused recovery nothing is sent, and
  one on a back-filled bar refuses the recovery (`PAPER_RECOVERY_UNAVAILABLE`). An entry that was waiting for its terms
  read when the recovery was refused is no longer sent.
- Paper: a strategy that subscribes to `Metrics` in `on_start` and declares `PAPER_RECOVERY = 1` is checkpointed and
  recovers again; before, every checkpoint was deferred for the whole run. A recovery follows the contract's metrics
  from the checkpoint's cut and hands the rows it missed to `on_data` from Binance's REST, in time order with the
  back-filled aggregated bars; an order submitted on such a row is checked as one on a back-filled bar (refused without
  a declared aggregation's warm-up minutes). A cut waits while a followed row is due and not handed over, and
  following or unfollowing metrics once the run is under way still defers every checkpoint.
- `paper resume` refuses with `PAPER_RECOVERY_UNAVAILABLE` instead of crashing when the run's universe or strategy input is missing or unreadable (#3789).
- The Paper run listing reads its runs and their seals in one statement instead of one more per run.
- The advice of `EXPORT_PATH_INVALID` says how to recognise an interrupted first `ledger export` and that
  its directory may be removed.
- Registration refuses a precheck citation (`SOURCE_PRECHECK_FAILED`) while the source has a failed review of any
  precheck, on any runtime image, that a later traded precheck on that image has not resolved
  (`review_activity.resolved`); before, a second precheck with a passed review let a source that failed causal review
  register and replay (#3676), and a failure on another image did not count (#3815). A run's evidence reads the same
  way (`SOURCE_REVIEW_FAILED` for a failed review on any image; a passed review counts only on the run's image), and a
  rebuild retry on a new image is refused while a review on the old image failed. Line selection likewise
  resolves an activity failure only by a traded pass on its own image.
- A recommendation names the version it recommends and no longer every comparable one: `RECOMMENDATION_INCOMPLETE`
  is gone, and the comparison table is read from the commit the recommendation is based on (#3535).
- While a version waits on the release host, its images stay there, and one whose new data generation waits for the
  public ledger or for Paper runs pulls only its service image. Before, every tick pulled several GB and removed them again.
- `research-round` says that the precheck's image goes to `registration add --runtime` and that
  `replay run --registration` inherits it, instead of passing it to every replay (#3500).
- A replay whose stage log cannot be written is sealed as a host failure, no longer as the container's exit code 127.
- Details: in a panel too narrow for the six columns of Replays, each trial takes two lines, so its values no longer
  overlap (#3618).
- `replay reseal` is refused (`RETRY_NOT_ALLOWED`) when the new reading would make a validation attempt that was
  already retried count beside its retry; the old reading stays. Before, the reseal was written (#3626).
- `ledger service` and `ledger mirror` help say that `--research-origin`'s `main` is the ledger in use.
- A research retry on another runtime image is recognized as a rebuild when it lists the same grid in any order; a grid
  not listed by strategy and revision was refused as `RETRY_NOT_ALLOWED`.
- A research retry refused because the earlier attempt has neither a capture nor a run says so; it said the attempt
  had economic evidence.
- A market import no longer takes an equity contract for a coin when Binance gives it a coin's old symbol: a contract
  listed after the symbol's first stored observation is classified anew from the month it lists in. Stored months do
  not change.
- Runner arguments refuse a `--universe` other than `pool`, and `--universe` together with `--symbols`
  (`USAGE_ERROR`), instead of reading a mistyped value as the whole pool or dropping the pool for the symbols (#3669).
- A runner time that is not ISO-8601 UTC is refused as `WINDOW_INVALID` instead of ending with a traceback; a runner
  argument error no longer blames `--start` and `--end`, and every `USAGE_ERROR` of a command carries `expected`.
- IDE Runs page: a selected version's stage tabs (Backtest, Paper, Live) show while its backtest or Paper runs are
  read, and when it has nothing to draw, so Live is one click away on arrival and after a reload instead of after the
  backtest draws.
- The `candidate new` scaffold's `equity(event_ns)` no longer reads a balance of 0 when the latest account update lists
  another currency only (a Live one may); it returns None when the account holds none of the quote currency.
- A replay whose stage log cannot be written ends with that error instead of waiting for ever on the container's full
  output pipe.
- `research status`: the comparison table adds `worst_dev_quarter_return` and `return_without_best_quarter` for windows
  under two years, and `net_without_top_instrument` with `top_instrument` for runs of several contracts; all display only.
- nautilus-report-analysis states the `report.runs.tables` call, its `positions` key and the `replay report --tables`
  command.
- `validation registration --retry-of` is refused (`RETRY_NOT_ALLOWED`) when the original's retry chain already holds a
  registration that is unbound or whose attempt is not retryable. Before, a retry could follow one that passed and
  replace its result in the Holm family.
- A passed validation run is refused (`RETRY_NOT_ALLOWED`) when a retry of its registration was registered after its
  capture and before its run was stored. Before, both attempts passed and the report read the retry instead (#3580).
- `validation registration --retry-of` whose own time stamp failed no longer advises running `ledger witness` before
  the window starts: a retry binds by its original registration's witness.
- An Agent can run Binance Demo Trading on a workstation with no step from the user: `python3 -m deploy.live_demo up`
  starts a Demo-only Live control (the same `live serve`, its own root under `$TRADE_DATA/live-demo`, no release
  binding) and saves the Demo key named by `BINANCE_DEMO_API_KEY` and `BINANCE_DEMO_API_SECRET` in the main
  checkout's `.env` as the Live page saves one; `request` calls the Live page's API and `down` removes the control.
  That control saves, binds, prepares and launches only `demo` (`LIVE_DEMO_ONLY`); the release host's control never
  reads `.env`, and no production key is read from it.
- `research history` and the ledger review issue far fewer statements; every stored byte is checked as before.
- product-doctor is shorter: process, perspectives and evidence rules only. What the audit could not really exercise
  is reported as not examined, claims are refuted by a fresh agent before they become issues, and quiet design choices
  are challenged.
- The Live toolbar's "Review run…" dialog is gone; the run's Details show what only it had: a prepared or account-checking run's account check with Check account, and the key version bound to the run in its frozen plan (#4005).
- Paper: the runner (`python -m engine.paper`) always runs with its native recovery binding and refuses to start
  without `recovery.json` beside the strategy file (`PAPER_RECOVERY_UNAVAILABLE`), which `paper start` writes before
  every launch; the no-binding path no launch took is gone. Runs started by `paper start` or `paper resume` behave as
  before (#4000).

## 0.5.4 (2026-11-23)

- Breaking (deployment): `main` of the research repository (`TRADE_RESEARCH_ORIGIN`) is always the ledger in use;
  the local `main` is pushed as `main`, and bootstraps, publishes and mirror syncs fetch `main` alone. A ledger's
  version line is the tag `line/<line>` on its first commit, not a stored field; the first publication pushes it. A
  version of a later line keeps the old line's ledger as the branch of that line's name (pushed, never forced, and
  checked to hold `main`'s head) before its new ledger is force-pushed to `main`; the release host waits until `main`
  holds the new line and that branch its mirror's head. The first 0.5.4 update on a workstation moves the v0.5 ledger,
  which 0.5.3 published as the branch `v0.5`, onto `main`: the previous generation on `main` goes to the branch `v0.4`,
  the ledger is tagged `line/v0.5` and force-pushed to `main`, and `v0.5` is deleted once `main` holds its head. The
  first 0.5.4 release on the release host then moves its mirror onto `main`. Workstations and the release host refuse
  versions before 0.5.4 from then on, and 0.5.2's `-g2` repository is no longer recognised.

## 0.5.3 (2026-11-23)

- Breaking (deployment): the research ledger is one DoltHub repository (`TRADE_RESEARCH_ORIGIN`, never suffixed) with
  one branch per version line (`v0.<minor>` before 1.0, `v<major>` from 1.0): the local `main` is published as the
  line's branch, and bootstraps, publishes and mirror syncs fetch that branch alone, never another line's data. The
  repository per schema generation (`<TRADE_RESEARCH_ORIGIN>-g<N>`), the DoltHub API token (`TRADE_DOLTHUB_TOKEN_FILE`,
  `$TRADE_DATA/dolthub-token`) and repository creation are gone: a missing repository stops the update, to be created
  once on dolthub.com. A version of a new line starts a new data generation on every deployment even when its schema did
  not change; a schema change within a line is refused (the release workflow already refuses it in a patch version).
  The first 0.5.3 update on a workstation and the first 0.5.3 release on the release host move the v0.5 ledger from
  `<TRADE_RESEARCH_ORIGIN>-g2` to the branch `v0.5` (the ledger names the repository its origin at its next start; the
  release host waits until `v0.5` holds its mirror's head); `-g2` and the repository's `main` stay as they are. Run
  `deploy/update.sh` from a 0.5.3 or later checkout; it refuses to move a workstation to a version before 0.5.3. A
  cutover journal 0.5.2 left unfinished (`$TRADE_DATA/deploy/generation.json`, or the release host's `generation.json`)
  is not read: finish it with 0.5.2 first.
- A release host's data generation cutover pulls the version's admitted service image before it starts the new
  ledger: a settled tick's prune could have removed it since the handover, and the start (`--pull never`) failed.
- `replay run --registration N` without `--runtime` runs the image the registration pins, as it already reads the
  registration's market day; it resolved the main tag, so a tag that moved since registration was refused
  (`EXECUTION_MISMATCH`).

## 0.5.2 (2026-11-22)

- Breaking (deployment): `TRADE_RESEARCH_ORIGIN` (and the repository the IDE's first-start page is given) names the
  DoltHub repository each ledger generation is named after: a version of ledger schema generation N reads and
  publishes `<TRADE_RESEARCH_ORIGIN>-g<N>` (a trailing `-g<digits>` is dropped first), so no setting changes between
  generations. The upgrade drops the reading of the unsuffixed repository: this version (schema generation 2) starts
  generation 2 on every deployment still on generation 1, below.
- Release: a version whose ledger schema generation differs from the deployment's starts the new data generation by
  itself, replacing the manual "Starting a new data generation" steps. `deploy/update.sh` publishes the old ledger,
  creates the new DoltHub repository when it is missing (with a DoltHub API token in `TRADE_DOLTHUB_TOKEN_FILE`,
  default `$TRADE_DATA/dolthub-token`; without one it stops first and names the repository to create), archives the
  ledger's data into `$TRADE_DATA/archive/` and starts the new ledger, which publishes it; a failed publish of the old
  ledger stops it before anything changes. The release host waits, with one notice, until that ledger is published,
  no Paper runner runs and Live is idle, then archives the same way (its volume, a mirror of the old repository, is
  removed, not kept), and on the following ticks starts the ledger mirror and market import from the version's
  definition, removes older archives and releases the version, one step per tick.
  Only the newest archive is kept on either. Both finish an interrupted cutover from its step
  (deploy/README.md Updating; deploy/remote/README.md, A version that starts a new data generation).
- Release workflow: a version that changes `SCHEMA_VERSION` or `PAPER_SCHEMA_VERSION` since the newest release must
  raise the minor version before 1.0 and the major version from 1.0; the workflow refuses it otherwise, before the
  bump and again on the merged commit.

## 0.5.1 (2026-11-22)

- `ledger service check` reads a Paper database at its own schema instead of refusing it as `LEDGER_KIND`, so a
  release's schema pre-check no longer fails every tick on the host's Paper database.

## 0.5.0 (2026-11-22)

- Breaking (replay refusal, delegated decision, doctor 20261121-26): an unreadable universe file is refused as
  `SOURCE_UNREADABLE`, as the strategy source and execution binding are; `UNIVERSE_FILE_UNREADABLE` is gone. The
  engine writes its record files (failure receipts, Paper's `state.json`, Live's records) through one durable
  replace (synced file, rename, synced directory); `state.json` and Live's records were not synced before.
- Breaking (Paper): `paper start` (and the IDE's Paper start) refuses a candidate whose source never names one of
  `PAPER_RECOVERY`, `on_save` and `on_load` with `PAPER_RECOVERY_UNDECLARED`, before it copies the source or starts a
  container: such a source cannot declare Paper recovery, so a release, host restart or short stall ended or held its
  run (remote runs 2, 3 and 4). A source that names all three still starts, and the runner's own verdict
  (`recovery_declared`) marks it as before. Sources without recovery can no longer start Paper; publish a new version
  with the protocol (doctor 20261121-27, decided under the user's delegation of 2026-11-21).
- Breaking (ledger): research ledger schema generation 2 (doctor 20261114-11, approved 2026-11-14 for the next
  schema generation). `run_reading` no longer stores `computed_at` (its time is the Dolt commit's); its update trigger
  still keeps a reading with its run. `trial_instrument.instrument_id` is now `symbol`. `trial_capture.table_hashes`
  holds a cross-image reproduction's semantic fingerprint in `run.fingerprints`' shape (`{table: {rows, sha256}}`)
  instead of `{table: sha256}`. The upgrade drops the generation 1 ledger: every command refuses it with
  `SCHEMA_MISMATCH`, and research restarts on a new ledger.
- Breaking: the four market imports (`market import`, `import-trades`, `import-quotes`, `import-metrics`) return one
  shape: `month`, `per_symbol` (each contract's `rows` and its own readings), the kind's own fields, `rows` (all
  contracts), `market_day` and `seconds` (to a tenth). Dropped: `bar_rows`, `trade_rows`, `quote_rows` and
  `metrics_rows` (now `rows`), the trade and metrics `imports` lists (now `per_symbol`, with the trade `codec` once at
  the top) and the quote import's `symbols` (the keys of `per_symbol`). The stored files are unchanged.
- Breaking (line-close summary): `research-start` has the closing summary state that the three earlier ledger
  generations searched the holdout 2024-10 to 2026-10 about 3,100 times, which the new ledger does not count; only
  Paper and later data are unseen.
- Breaking (Live): preparing a Live run needs the candidate's closing history test, read at the research commit, to
  have decided that it meets its line's targets, the check validation registration makes (user 2026-11-21, doctor
  20261120-06): `LIVE_CANDIDATE_FALSIFIED` for a candidate the test judged short of them, `LIVE_HISTORY_UNDECIDED`
  for one it has not decided. The second condition the user named, a reconciled Paper run of the candidate, comes in
  its own change (docs/plans/live-paper-reconciliation-gate-review-20261121.zh.md).
- Breaking (Live): preparing a Live run also needs a reconciled Paper run of the candidate (user 2026-11-21, doctor
  20261120-06): a sealed, complete Paper run of the same source on the same contracts and replay code, not held,
  whose `paper compare` on the archive has at least one order group and nothing unexplained (no `unexplained` group,
  look-ahead suspect or equity minute). Otherwise it refuses `LIVE_PAPER_UNRECONCILED` with the reason. The serving
  control derives the answer in the background (`live paper-compare` in a child container) and stores nothing. Each
  release now writes `profiles/paper.json`, the Paper database's reader profile, beside the research reader; the
  control reads it from there. A candidate without such a run can no longer be prepared: run it in Paper first.
- Breaking (runtime): a `replay-contract@v8` image built before 2026-11-14, whose probe still reports
  `engine/live_errors.py` among its source files, is refused with `RUNTIME_MISMATCH` and is no main build:
  `runtime.image.EARLIER_SOURCE_PATHS` is gone (user 2026-11-21). Every trial in the active ledger ran on an image
  built after that split (doctor 20261113-113), and every release tag from v0.3.1 on contains it.
- Breaking (registrations): the registration body no longer takes `prediction.interaction`, and the comparison
  report no longer reads a declared two-by-two (`attribution.interaction`, its four-corner shape check and
  contributions, the `INTERACTION_UNATTESTED` refusal). A body that still declares one is refused with
  `REGISTRATION_INVALID`; none of the active ledger's 81 registrations declared one (user 2026-11-21).
- Breaking (validation): `validation registration` takes only a candidate its line's closing history test decided
  meets the targets (user 2026-11-21, doctor 20261120-05). A candidate the test judged not meeting them is refused
  `CANDIDATE_FALSIFIED`; one without a history test, or whose verdict lacks a reading (a veto year, the control, the
  holdout, the targets, or its economic evidence), is refused `HISTORY_UNDECIDED`, naming what is missing. The
  research-round skill asks about validation when the user picks a candidate after `line close`, no longer when a
  candidate is accepted during research.
- Breaking (research lines): a line's development period now grows with its start's coverage instead of stepping
  from 12 to 4 quarters below 24 quarters (user 2026-11-21, doctor 20261120-07). With C complete quarters of the
  start's precheck instruments before Q, the period is C - 12 quarters (the 8-quarter holdout and 4 quarters of veto
  history taken out), at least 4 and at most 12: unchanged for C >= 24 and C <= 16, and 5 to 11 quarters for C 17 to
  23 (23 quarters of coverage, such as a set with SOLUSDT, now gets 11 instead of 4). The holdout and the
  `LINE_HISTORY_SHORT` refusal under 12 quarters are unchanged. Open lines keep their stored period; a line opened
  after the upgrade on the same instruments in the same quarter may get a longer one, so a precheck without a line
  may now trade in those earlier quarters.
- Breaking (market scope, doctor 20261118-01): the deployment imports the bars of every eligible contract instead of
  a `--bar-symbols` list chosen today (`deploy/README.md` example `.env`, `README.md`). The cutover is a new market
  directory imported whole from 2020-01 with an empty bar list (about 26 GB, about 45 GB of archive cache, 10 to 15
  hours), then made the active one. After it, the monthly universe and so `--universe pool` runs and the report's
  basket (`beta_basket`, `alpha_basket`, regimes, up and down months) are computed over the full eligible set,
  delisted contracts included; earlier pool runs no longer replay on the new `market` (their universe input
  differs), and single-contract runs replay unchanged. The basket's definition note says so.
- Breaking: `hypothesis compare`'s `detectable_annual_return_difference_80pct_normal_approx` takes alpha two-sided,
  like the intervals that tell candidate and control apart, so it reads larger than before (about 2.80 standard
  errors instead of 2.49 at alpha 0.05); readings computed before are not comparable.
- Breaking: `candidate publish` refuses a source whose file header lacks one of the 27 duty lines, gives a stance
  other than `adopted`, `default` or `not applicable`, or marks a hard contract (E1, E4, F5, H2) `not applicable`
  (`DUTY_HEADER_INVALID`); the check shares its parser with `registration add`'s `DUTY_HEADER_MISMATCH`.
- Breaking: `registration add` refuses with `PREDICTION_INVALID` a changed duty whose mechanism predictions name only counting measures (`cycles`, `daily_turnover`, `entry_orders`), which a threshold or filter change moves mechanically; such a duty also needs a measure of quality, return, drawdown or exit structure (doctor 20261122-23). A body accepted before with only counting predictions for a duty is refused now; add such a measure and register again.
- Breaking: `research history` reads the market (`--market`, default the active one) and the closing history verdict counts every veto year the test plans on it: a planned year with something to trade but no history trial yet is named in `missing` (`veto YEAR`) and leaves the verdict undecided, so `validation registration` and Live preparation refuse the candidate (`HISTORY_UNDECIDED`) until `line history` has replayed it. Before, the years present (or the holdout alone) decided.
- Breaking: Paper's journal and Live's evidence pack record a `late_aggregate` row (`wall_ns`, `bar_type`,
  `ts_event`) for each aggregated time bar the source received more than 60 s after its bucket's end, also while
  Live's entry gate is closed; `paper compare` and `live compare` attribute a difference after one to the new cause
  `late_aggregate` (re-judge C-142, doctor 20261114-30). Comparison format `run-comparison@2026-11-21.1`: cached
  results of the older format are compared again. Live's `entries_closed` for a late aggregated bar records the bar's
  `received_ns` instead of `bucket_end_ns` and `late_ns`. Approved by the user on 2026-11-21 (「批准」).
- Breaking (Live, D-102): a Live run trades either the real Binance account or Binance Demo Trading, chosen by the
  Live page's Live/Demo switch and kept in its manifest (`config.environment`, manifest format `live-run-6`; runs of
  `live-run-5` are not read). A demo run uses the demo hosts for trading, account reads, klines, funding and its kline
  side connection, production's REST host for metrics, and an egress that admits those hosts alone; it skips the key
  permission check (demo serves none) and keeps every other gate, `TERMS_CHANGED` included. Saved keys are kept per
  environment under `credentials/<environment>/` (the old `credentials/` layout is not read; save the key again), and
  a run binds a key of its own environment only. Telegram, the daily summary, the Live page and `live compare` label
  demo runs, and a demo comparison says it is no evidence of consistency. Field approvals: the user, 2026-11-21,
  「同意」 and 「为什么只存一把 这是两个不同的环境吧 应该有按钮切换 demo 和 live都有各自的key才对吧」.
- Breaking (Live admission, re-judge C-083, doctor 20261121-50): a replay backs a Live run only at the run's
  leverage (the replay's effective configuration); otherwise the run records no evidence and its start refuses
  `LIVE_EVIDENCE_MISSING`. A replay at
  3x no longer admits a run at another leverage. Decided under the user's delegation of 2026-11-21.
- Breaking: Live no longer caps the cash floor at 100 USDT (`LIVE_BUDGET` on first arming, D-160). The floor stays
  85% of the USDT futures wallet at the first arming, so a run's size follows the wallet, as in replay and Paper; the
  3-times-equity entry limit (`LIVE_BUDGET`), `LIVE_FUNDS` and the drawdown brake are unchanged. The Live page's Cash
  floor row no longer fails above 100 USDT. Decided by the user on 2026-11-21.
- Breaking: refusal codes with one condition and one repair are one code (doctor 20261121-30):
  `PAPER_COMPARE_UNCOVERED` and `LIVE_COMPARE_UNCOVERED` are `COMPARE_UNCOVERED`; `INPUT_UNSORTED` is
  `GRID_MISALIGNED`; `BARS_UNSORTED`, `MARK_UNSORTED` and `FUNDING_UNSORTED` are `SERIES_UNSORTED`; `BAR_RAW_INEXACT`
  and `MARK_INEXACT` are `EXPORT_INEXACT`. Exports are unchanged byte for byte.
- Breaking (Paper and Live market evidence, delegated decision): Paper's journal and Live's evidence pack record
  their market data in one format (`engine.realtime.MarketRows`), and `paper compare` and `live compare` read it with
  one `replay.comparison.run_record`. Live's `evidence/market.jsonl` no longer holds `historical_bar` and
  `historical_funding` rows: it holds one `warmup` digest per contract and period, as Paper journals it. Its `bar`
  rows are the one-minute bars only, without `bar_type`. Neither side writes `fetched_ns` any more, and Live's
  journal `warmup` event keeps only `at_ns`. `live compare` does not read a Live run recorded before this version.
  Field review: the Live evidence pack rows of `docs/plans/stored-fields.zh.md`.
- Breaking: order rule 5 (replay, Paper and Live, `ORDER_RULE`) accepts only orders Nautilus's Binance USD-M client
  sends: no TRAILING_STOP_LIMIT or MARKET_TO_LIMIT; time in force GTC, IOC, FOK or GTD (also on `close_position`);
  trailing offsets in basis points; no post-only GTD. A trigger other than the default (MARK_PRICE, LAST_PRICE and
  the rest) is refused, and a GTD order expires at least 605 seconds after it is submitted, the floor Live sends an
  entry with, instead of 600. A source using any of these needs a new version.
- Breaking (Paper refusal, delegated decision, probe C-172): Paper reads Binance's `fapi/v1/exchangeInfo` for each
  entry and refuses it with `TERMS_CHANGED` when the contract's tick size, step size or minimum notional differ from
  the market's at the run's market day, or cannot be read: the entry is not sent and the run stops, as Live does.
  The read runs off the node's thread and the entry waits for it unsent; reduce-only orders are not checked. Before,
  Paper compared terms only at start and kept trading after a mid-run change.
- Breaking (replay inputs and outcomes): a contract that no lifecycle bundle lists and whose stored trades stopped
  now terminates where they stop. When its last traded minute (LAST volume above zero) of everything stored through
  the market day closes before the window's end and at least 7 days before the market day's end, the export gives
  that close as one native InstrumentStatus CLOSE (no settlement price) and leaves out what follows. Pool replays
  over a month in which a member was settled, such as MATICUSDT in 2024-09, are no longer invalid with
  `DATA_ENDS_WITHOUT_TERMINATION`. A run holding such a contract past its stop is now invalid
  (`POSITION_OPEN_AT_TERMINATION`, `ORDER_OPEN_AT_TERMINATION`), where before it went on at a frozen price. Exports
  and results of those windows change; contracts that never stopped export the same bytes. A contract terminated
  before the window's start no longer counts as data ending early. Delegated decision of 2026-11-22 (docs/rd
  W.3.2.2, doctor row 20261122-04).
- Breaking (registration): `registration add` reconciles a derived registration's `changed_duties` with its grid
  candidates' file headers and refuses with `DUTY_HEADER_MISMATCH` unless they equal, for every grid candidate, the
  duty lines its header changes from its parent's header (a removed or added line counts). A grid whose header edits
  other lines is published again with those lines as in the parent.
- Breaking, replay identity: `dependency_lock_sha256` hashes only what the images install from `uv.lock`
  (`uv sync --no-dev`: the packages the project's runtime dependencies reach, without the project's own version), so a
  ruff, mypy or type-stub pin no longer rebuilds the replay image or leaves earlier replays unable to back a Live run.
  Every image's value changes: a replay sealed before this version no longer matches a newer execution image for Live
  admission (`live/admission.py` REPLAY_CODE); 0.5.0 starts on a new ledger (doctor 20261121-30).
- Breaking: `research status` comparison table: dominance (`dominated_by`, `non_dominated`) compares only annual return, MARK drawdown and Sharpe (`dominance_measures`); the plan win rate is shown, no longer compared. The table also shows each run's `breakeven_fee_multiple`.
- Breaking: removed outputs nothing read: `hypothesis compare`'s `p_bonferroni` (the p times the grid points; the grid-adjusted intervals decide), `top_five_absolute_difference_share` and `block_sensitivity` (also from the single-series validation test), and `replay report`'s `cost_basis.taker_fill_share` (the fills by liquidity side give it).
- Breaking: `source review` no longer accepts the item status `no_opportunity` (research-round already forbade it, and code counted it as passed); an item is `passed`, `failed` or `unresolved`, and the verdict is `passed` only when all four passed.
- Breaking: `line history --market-day` before the line's own market day is refused (`HISTORY_MARKET_DAY_EARLY`), and a holdout history run ending before the planned holdout's end (or the market's latest complete day, when sooner) is marked `cut` in `research history`, read in no summary and named `holdout` in `missing`, so `validation registration` and Live preparation refuse the candidate (`HISTORY_UNDECIDED`) until `line history` replays the whole holdout. Before, a holdout of 90 days or more cut by an earlier market day decided the verdict (20261122-20).
- Breaking: the closing history test cuts its veto years back from the development period's start, four quarters each (labelled `YYYY-MM` by their first month, the earliest cut at the market's first day), instead of by calendar year. With the calendar cut a period that did not start in January had no whole veto year before it, and the first year was always cut by the warm-up, so on a market from 2020-01 the veto years never decided and the holdout alone did. Lines opened in different quarters no longer share veto columns.
- Breaking: `line list` names each line's candidates `candidates` (was `versions`), and the research graph view's summary counts them as `candidates` (was `versions`).
- Breaking (ledger schema generation 2, delegated decision, doctor 20261121-41): the ledger no longer stores
  `runtime_contract` on `candidate` or `trial` (a contract change starts a new ledger, so it was one constant per
  ledger). `RUNTIME_CONTRACT_MISMATCH` now compares the runtime image's contract with this release's, at the replay
  entry and when a trial is written (in place of the dropped foreign key); the grid contract comparison
  (`CONFIG_MISMATCH`) and Live prepare's contract comparison are gone, since resolving an image already refuses
  another contract (`RUNTIME_UNSUPPORTED`). `candidate publish/list/show`, `research status`'s `execution_identity`,
  `research runs`'s `groups` and `replay report`'s `runtime` drop the `runtime_contract` key. A run's input identity
  names its market profile as `market_name`, not `market_database`.
- Breaking: `research status` `multiple_testing`, `research history` and the graph's `trial_counts` drop
  `undeclared_sweeps`. Every stored `search_exposure` judgment declares `Evaluated variants: K` (`judgment add`
  refuses one without it), so the list was always empty on a 0.5 ledger.
- Breaking: `ide.py compare` is removed with product-doctor's ledger fidelity test, its only user.
- Host files (`shared.files.atomic_write`): the market-import status, profile and service files and the ledger's
  DoltHub key and Dolt config are replaced through one durable write (synced file, rename, synced directory). The
  market status and Dolt config were not synced before, and the DoltHub key was rewritten in place.
- Live: a run on a non-ASCII coin's contract (such as 币安人生USDT) is no longer refused by the runner's manifest
  check after the configuration accepted it, and the Live page no longer drops it from the run's contracts or a held
  start's unprotected positions; both take a contract as the market names it (`market.sources.SYMBOL`).
- Paper: a declared run's age before the daemon seals it as an orphan reads the ledger's `created_at` as UTC; on a
  host outside UTC it used the host's zone, so east of UTC a run just started could be sealed at once and west of it
  an orphan waited hours (doctor 20261108-02).
- Paper seal audit (live clock only, doctor 20261121-20): within one contract's burst of partial fills, the venue's
  OrderUpdated resizes of a reduce-only exit recorded after the strategy's cancel request, with earlier stamps, are no
  `EVENT_OUT_OF_ORDER` when the order ends canceled and each resize follows a fill at most a second before the request;
  and fills with no account change between them take the next as many account changes in order, one each, instead of
  only a lone fill matching its change, so a burst no longer reads as `FUNDING_BALANCE_MISMATCH`. Anything else stays
  a finding; the replay audit is unchanged. Paper run 3 (`pa-trend-second-entry@52`) failed its seal audit on these
  alone (12 and 14 findings).
- IDE: every poll of the page (About, market import, line readings, Agent, Market, Paper, Live, a run's comparison and
  logs, the DoltHub sync, a Live candidate and its evidence) runs on one `lib/polled.ts`: it reads again only after the
  last read finished, pauses while the page is hidden and reads once on showing again, and stops at the first 401 as
  before. A run's logs, its comparison and the Live launch page's reads now also pause while the page is hidden.
- market-import health (check change, delegated decision): a round in progress counts as fresh while its
  `running_since` is younger than 26 hours, so a long daily round no longer reports unhealthy; a round running
  longer is unhealthy as "a round running since ... is stuck", and a finished status older than 26 hours still is.
- Live notices: the daily Telegram summary is sent only for a UTC day on which a Live run was running, filled or
  ended (a minute's result, a fill, a start or its end that day; a running run whose minutes are unread counts).
  A day with none is marked done and never sent later.
- IDE service: graphs are asked for in one queue (one draw at a time; a question about a graph a browser kept still
  never waits behind a draw), and the two ways a draw is spared (the server's own older view of the line, the
  browser's kept one) are one `research unchanged` path. The product reads other than graphs (reports, comparisons,
  states, counts, bars, the line index, history, readings, ledger status) share one cache of at most 64 MiB of JSON,
  least recently used dropped first, in place of eight caches each capped at a count of entries.
- Release host evidence: every long-lived container (the release's Web, Agent, Paper controller and Live control; the
  ledger mirror, market-import and docker-api; the routers, OAuth2 Proxy and Caddy) logs to the host journal through
  Docker's `journald` driver, tagged with its container name, instead of a 30 MB `json-file` log that went with the
  container when a release recreated or pruned it (market-import's unhealthy spell on 2026-11-20 left no log after
  the v0.4.4 release). The release tick and the Live control print each Telegram notice's text, time, kind, key and
  outcome to their logs. A sealed Paper run that ended by itself (a runner refusal such as PAPER_CACHE_UNAVAILABLE, a
  runner exit, a stop the user did not ask for) within the last day is now a Telegram notice; the user's Stop and the
  run's own duration are not. The workstation compose keeps `json-file` (Docker Desktop has no journald);
  `deploy/remote/README.md`, Logs.
- Measure catalogue: every one of the 27 duties is linked to at least one report slice that can measure
  its rule (nine had none), and B2 moves from `by_period` to `trade_structure`; the links still locate policies and
  do not constrain which measure a prediction names. A new `entry_orders` slice gives `entry_orders` and
  `entry_filled_share` (entry orders whose final status is FILLED), derived from the sealed order funnel and never
  stored, so a change to entry placement or waiting (C1, G1, G2) can predict a measure instead of writing no slice
  (`docs/plans/duty-directory-recheck-20261121.zh.md`).
- **Breaking** (Live): the Live request log is gone. A page action's request ID now rides on the effect's own rows
  (the `prepared` and `launch_requested` lifecycle rows, a saved credential's version), so the same ID sent again does
  the effect at most once; a page that got no reply shows "No reply received", the run's or key's state, and **Send
  again**, which resends the same request. Gone: `GET /api/live/requests/<id>`, the resolve action, the page's
  Requests dialog, and the refusals `LIVE_REQUEST_COMMAND`, `LIVE_REQUEST_UNAVAILABLE`, `LIVE_REQUEST_MISSING`,
  `LIVE_REQUEST_UNRESOLVED`, `LIVE_REQUEST_CLOSED_UNCLAIMED` and `LIVE_CREDENTIAL_INCOMPLETE`; `LIVE_REQUEST_CONFLICT`
  now compares the effect rows. A run's `research_at` moves into its manifest (format `live-run-5`; earlier runs are
  skipped as before). Preparation writes under `staging/<run_id>` and renames the run into `runs/` whole; it no
  longer writes `universes/`. A save cut short finishes when sent again. While a run's latest launched container
  cannot be found and nothing recycled it, every new launch of it is refused (`LIVE_DOCKER_UNAVAILABLE`), the
  control's own restart included; STOP still works. Upgrade: Live must be idle; an old `requests/` (and
  `universes/`) directory is no longer read and is left on disk
  ([decision](docs/plans/live-request-log-removal-20261121.zh.md)).
- `research-round`: before weighing a change of approach, the Agent lists the duties no version of the line has
  changed (`research graph`'s `duties`) and the recommended header's `default` duties, and at least one approach
  changes one of them or says why none can act on the bottleneck (on the last ledger, 59 of 78 derivations changed
  C2, F3, A3 or B1 and none of 12 changes of approach named the 8 duties never tried). The duty directory places
  risk at a fixed fraction of current equity under E1, so E3 is `adopted` only when a rule changes that fraction
  after gains, losses or drawdown (all four roots of the last ledger marked E3 adopted for fixed-fraction sizing;
  `docs/plans/duty-directory-recheck-20261121.zh.md`).
- Release tick notices: a failed public git command names itself ("GitHub source unreachable (public git fetch
  failed)") instead of "unclassified runtime failure", and a failed fetch right after one that succeeded sends no
  Telegram notice; a second failure in a row does. A brief GitHub outage failed one tick on the release host
  (2026-11-19) and the next tick fetched again.
- Reports: the single-run report's `trade_structure` slice gives each exit class's closed-cycle net PnL beside
  `top_exit_share`, as its `exit_net` (`{closing order type: net}`, open cycles left out), derived on read and never
  stored (doctor 20261121-01). Read paths that need only a few measures (`research status`, `research runs`, the
  research graph, line history) now derive only those; their output is unchanged.
- market-import health: the check prints why it fails (`status is 27.4 h old, a round running since ...`,
  `metrics/BTCUSDT lagging`, a stopped scope's refusal code, an unreadable status), Docker keeps that in the
  container's health log, and the release host's Telegram notice quotes it. The same conditions stay unhealthy.
- Market refusals are the product's one refusal type (`shared.errors.Refusal`); `MarketError` is gone, and the
  codes, conditions and printed refusal JSON stay the same. A market refusal reaching the Paper controller's HTTP API
  is now answered as a refusal with its code, like any other, instead of failing the request.
- Documentation: Paper trading and Live execution moved out of `engine/README.md` into `paper/README.md` and
  `live/README.md`; the Live page's unresolved-run note and its Telegram message now name `live/README.md`.
- Ledger: the Dolt service (its directory, process, config.yaml, readiness wait and administrator connection) is
  `ledger/server.py`, split out of `ledger/db.py`, which keeps profiles, databases, connections and writes. One
  administrator connection serves backup, publish and sync: when the service does not accept it,
  `ledger export --kind backup` now refuses with `LEDGER_UNAVAILABLE` or `LEDGER_PERMISSION` (was `DOLT_BACKUP`), as
  publish and sync do. A service `ledger service run` starts that accepts but does not answer its first connection is
  `LEDGER_START` at once instead of being retried.
- IDE Line-close history: a hatched cell (part of a year) keeps its hatching when its colour or the too-short grey
  changes; it set the `background` shorthand beside `backgroundImage`, which React warned about and which could drop
  the hatching on rerender.
- `research-round` strategy authoring: a candidate meant for Paper or Live declares the recovery protocol
  (`PAPER_RECOVERY = 1`, `on_save` and `on_load` of its own state) when it is created, and its save/load round trip
  is checked before it is proposed for Paper. Paper runs 2 to 4 of candidates without it could not resume after a
  host reboot or a VM stall (`PAPER_RECOVERY_UNAVAILABLE`); nothing in `paper start` or the IDE refuses such a source.
- `research-round` strategy authoring: a source keeps its state bounded and updates it per input, never rescanning
  the whole history on each bar (doctor 20261121-02: a price-action root's replay time grew 37 times for a window
  3.3 times longer).
- **Breaking** (release host): a release stops the previous Live control with `docker stop` inside the account lock,
  right after it commits the new route while Live answered idle, instead of turning off its restart policy and
  signalling it to drain. A rollback stops the candidate's control the same way. The branches for a host whose
  routed Web has no paired Live control are gone: every release since 0.4.0 paired one, and the custody root is
  created only by a new host's install. Returning to the previous version by hand no longer needs
  `docker update --restart`.
- IDE phone, Paper and Live run pages: the Positions heading shows a mark only when one position is held; it showed
  the first position's mark whatever else was held. With several positions each row shows its mark under its entry
  (column Entry / Mark): a sixth column does not fit a phone's width.
- IDE Research page: clicking a bar in the Progress chart now selects that version in Details, as Enter on the
  chart and a click on the Scatter already did; before, it only moved the lineage to it.
- **Breaking** (release host): the release reads a version's compose definition (`deploy/compose.yaml`,
  `deploy/remote/*.yaml`, the `Caddyfile`, `oauth2-proxy.cfg`) from its service image, as the handoff reads its
  code, into `/var/lib/trade-release/control/<revision>/deploy/`, and recreates the ledger mirror, market import and
  the Docker API proxy from it. The checkout `/opt/trade-app` no longer has to follow the routed version: the release
  never reads it, its `composes()` check and the checkout drift notice are gone, and `install-release.sh` no longer
  installs overlays in `/opt/trade-release/deploy/remote/`. Upgrade: once 0.5.0 is routed, recreate OAuth2 Proxy and
  `edge` once from `control/current/deploy/` (`deploy/remote/README.md`, Upgrading a host to 0.5.0); nothing is
  needed before it.
- Command line: a reader that closes the pipe early (`python -m cli.main ... | head`) no longer prints a
  BrokenPipeError traceback. A JSON result cut short keeps the command's own exit code; output cut short before the
  result (`--help`, progress lines) ends with exit 1.
- IDE (fix, Breaking: `ide.py serve --reads` is gone): the research graph service starts a product read only while
  the container's memory has room for its peak, instead of up to 3 at once (doctor 20261116-01, recurred
  2026-11-19: the kernel killed 9 reads in the 1.5 GiB Web container, where 3 reads of 385-440 MB each, the server
  and the overview did not fit). The room is the cgroup's `memory.max` less what its processes hold when no read runs
  and a 64 MiB margin; a read of research data is priced at 450 MiB, a ledger head, status or line list at 96 MiB,
  so a light read no longer waits behind heavy ones (in that container: two heavy reads and a light one). Reads run
  the product's `.venv` Python directly (no `uv run`) and ask the kernel to kill them first (`oom_score_adj` 1000),
  so the server and the overview outlive a memory shortfall. A read the kernel kills answers `OUT_OF_MEMORY`
  ("open it again to retry") instead of `PRODUCT_FAILED`, which the page showed as data not served; the Runs page's
  backtest asks again when the trial is shown again. `/api/about` reads `ledger service status` once per head and
  30 s instead of once per open page per minute.
- IDE (fix): once the deployment's sign-in expires (OAuth2 Proxy answers every `/api` request 401), the page stops
  asking. Before, a page opened or restored with an expired session asked `/api/setup/` every 3 s forever and kept
  its 15-60 s polls (Live, Market, the Agent's health, About, market import) going: the production proxy logged
  about 2,000 denied requests an hour for three days. Now the first 401 stops every poll, the graph's place says
  "Sign in again to read the ledger." instead of a JSON parse error, and the existing session notice offers the
  GitHub sign-in, which reloads the page.
- `research-round`: a recommendation that first reaches both targets no longer tells the user validation is
  theirs to start; it raises no validation question, which comes only after the line's closing history test.
- Live: a source's runtime failure record now names its contract instead of `unconstructed`, and a Live start
  rewrites `runtime_failures.jsonl` with the final counts when it ends (it kept only the counts at the last power of
  two). Replay, Paper and Live begin a run through one reset (`engine.strategy.begin_run`), so each starts with every
  process registry empty; Paper's warm-up and held-start reads retry the network through one helper
  (`engine.history.read_until`).
- **Breaking:** a sealed Paper run's `seal.json` no longer carries the `readings` version stamp
  (`paper-readings@2026-11-15`), which nothing read. The unread `engine.config.INTEGRITY_CODES` catalogue and
  `engine.warmup.EXPORTED` are gone.
- IDE Runs page: clicking a row in the Trades, Cycles or Comparison table now moves the chart to that trade
  (doctor 20261121-10): the equity chart glides to its span with as much again either side, the candle chart shows
  it with at least twenty candles either side, and both mark the span with a band in the focus blue. The row stays
  highlighted; a Comparison click picks the whole order group.
- IDE, Line-close history: the picked replay's header links add Run paper…, which asks with the same Run paper start
  as ⌘K and the graph's ▶ (shown while the page reaches a paper daemon and the version has no run on paper), and, when
  the picked row's verdict meets the targets and the page has an Agent, Validate…, which opens a new Agent chat holding
  a message naming the line and the version and asking to register out-of-sample validation; the user sends it, and
  the page registers nothing itself.
- IDE: the Progress and Return vs drawdown charts follow the lineage fold. Runs of folded versions are not drawn, and
  a Pareto-frontier run is always drawn. Each chart's legend counts them ("N runs in folded versions", a click shows
  every version). They stay in the value ranges and in the frontier, so the fold no longer hides how many runs the
  line has tried.
- IDE ⌘K: the separate `Run paper: <version>` entry for every version not running paper is replaced by one
  `Run paper…` entry that opens a version picker, the selected version first (doctor 20261121-12). Backspace on an
  empty query goes back.
- IDE, Line-close history: clicking a cell shows that replay (a veto year, the development period, its replay, the
  holdout or the forward part) in Details with its version selected, with Source and Runs links in the page header; a
  row of another line opens that line's page with the replay picked (`trial=`). Trades can open at the bottom of the
  page. Each closed line's closing summary sits folded under its header. New orders: the holdout's annual return,
  Sharpe and max drawdown (lowest first). A Cause filter splits rows into sign flip (the development period made
  money, the veto years' median or the holdout lost it), positive outside development (the holdout and the veto years'
  median both made money) and other; it is derived on the page from the readings shown, nothing is stored. While a
  Cause is chosen, rows with no edge show too; the header's Hidden count names each reason.
- IDE: `ide.py serve --dev-assets=http://127.0.0.1:5173` with `npm run dev` in `ide/web` serves the page from Vite with
  hot updates through the IDE's own origin, which still puts the paper token in the page; both stay on loopback
  (`ide/README.md`, Developing the page).
- Paper: a host stall no longer ends a run with `PAPER_CACHE_UNAVAILABLE` (user 2026-11-21). The run ends when the
  native cache process has exited, or when PING has gone unanswered at least 5 times in a row over at least 30
  seconds; a shorter miss is written to the runner's log and an answered PING clears it. Before, one PING not
  answered within 2 seconds ended the run: release host runs 3 and 4 ended together on 2026-11-20 while the VM stalled.
- The research graph service, the paper daemon and the research mirror's sync now read a failed command's refusal
  as the last JSON object on its stderr, past any lines printed before it (doctor 20261121-09): with a `uv` warning
  first (such as a `VIRTUAL_ENV` that does not match the project), the page showed `PRODUCT_FAILED` and the raw text
  instead of the refusal's code and message. A failure whose stderr does not end in a refusal is still
  `PRODUCT_FAILED`, `PAPER_FAILED` or `REPLICA_SYNC_FAILED`.
- IDE, desktop Live (doctor 20261121-06, -07, -08): `Request stop…` no longer sends at once; the first click arms
  it inline (no dialog) and lists what the stop does now (entry orders cancelled, each position closed at market
  once, protective stops kept until flat), and `Confirm stop` (placed away from where the first click landed, and
  ignored within half a second of it) sends it within 10 seconds, as in the run canvas, Review run and the prepared
  run's review. A shown run lists its positions (with stop, `No stop` while one runs without, and estimated P&L) and
  its other working orders from its native events, as the phone does, and its Coins chart draws the position and its
  protective stops. `New run` beside `Request stop…` opens the launch page over a shown run (until now only the
  command palette did).
- `line history` now replays again a segment whose latest history run is invalid (doctor 20261120-03, user
  2026-11-21): once per call, after every segment without a run, so an environment or transient failure no longer
  leaves a candidate missing that segment for good; a failure of the strategy's own fails again. The new trial
  supersedes the invalid one, which stays in the ledger. The output's `ran` items carry `replaces` (the invalid
  trial a rerun supersedes) and `invalid_left` counts the invalid segments `--limit` left; `left` counts only
  segments without a run. `research history` gives one cell per segment, its latest trial with a run, and names the
  earlier ones in `superseded` (before, the IDE showed the first). Trial counts take such a rerun as a reproduction
  (same source, image, windows, instruments, export and configuration as an earlier counted history trial), so it
  is not counted twice.
- Replay report `dev_years`: a development period of any length over one year is cut into its whole years from
  the trade start and, when it ends between two anniversaries, a last part year (`partial`), shown in the IDE's
  development-year table. Whole years alone are read against the annual target and give `years_at_target` and
  `worst_year_return`; `return_without_best_year` annualizes the window's days without the best whole year, the
  part year's included. It was null for every window but three whole years, so lines with a 5–11 quarter
  development period had no per-year reading.
- Line close: a part veto year (the first year, cut by the market's first day plus warm-up, or the year cut by the
  development period's start) without a passed run, such as one sealed invalid by an audit failure
  (UNPROTECTED_POSITION), is now named in the closing history test's `missing` (`veto YEAR`), as a whole veto year
  without readings is, so `research history` and the IDE's Line-close history leave the candidate's verdict
  undecided instead of judging it on the other years or the holdout alone (doctor 20261120-01, user 2026-11-21). A
  passed part year is still read in no summary. Breaking: a line whose part veto year sealed invalid now reads
  undecided where it read a verdict before; `line close` is unchanged.
- Reports and IDE: a sealed `history` run (a `line history` segment) now carries economic evidence under the same
  criterion as a research or validation run (doctor 20261120-04, user 2026-11-21, 「我都授权」): `replay report` no
  longer masks its readings with `PURPOSE_NOT_COMPARABLE`, `replay report --tables` reads it, and the IDE's Runs and
  Details pages draw its equity, calendar and trades when picked. It still enters no comparison, ranking, research
  run count or line candidate selection; a precheck or explore trial keeps the reason.
- Reports: the `by_instrument` slice of `replay report` and `hypothesis compare` adds `net_without_top_instrument`,
  the closed-cycle net PnL left after removing the one instrument that contributes most in the direction of the total
  (it names that instrument). A comparison also gives it on the per-instrument differences as `pairwise`. Derived at
  read time from stored cycles; registrations may predict its direction (doctor 20261120-16).
- Live: the control's daily comparison record (`runs/<run>/compare.json`) and the monthly membership files it writes
  for a runner (`inputs/membership/<YYYY-MM>.json`) are now made durable before they count: the bytes are fsynced
  before the rename and the directory after it, as the other Live private files already were. A host crash right
  after a write no longer leaves one empty or missing. A temporary left by a write that died is now named
  `.<file>.partial` beside it and removed by the next write.
- Market overview: the snapshot no longer carries each coin's `oiByVenue` (open interest per exchange), which the
  Market page stopped drawing on 2026-11-18.
- `market import`: a contract's month that no source holds is no longer stitched. Before its onboard time, or after
  it stopped trading once the month's archives are out, a month with no stored minutes and none of the contract's
  monthly kline, mark-price or funding archives asks neither REST nor the daily archives (a relisted contract's
  earlier months keep their archives and are imported as before). The files a month writes are unchanged; a
  full-scope import from 2020 no longer waits hours on throttled REST requests for contracts not yet listed.
- `market follow --metrics-pool`: keeps the open interest and long/short ratios of the newest month's universe
  members, each from that month's first day, so a contract entering the monthly pool is followed from the month it
  enters without a backfill of earlier days. Off by default; the deployment's `TRADE_MARKET_ARGS` is unchanged
  (`deploy/README.md`).
- Live account reads (doctor 20261114-29, delegated decision): a read that fails with HTTP 429, a 5xx or a
  dropped connection is sent again, at most three times in all, after Binance's `Retry-After` on a 429 (refused at
  once when it asks for more than 5 s); a ban (418) or another 4xx is still refused at once.
- IDE: a paper run's page lists every order the run placed, filled or not. The Trades window has an Orders tab
  (placed, contract, side, type, price or trigger, quantity, state now — Filled, Partly filled, Canceled, Expired,
  Rejected, Denied, Working or Open at stop — and when that state came; a click shows the order on its contract's
  chart), the Trades tab of a run with no trades leads to it ("2 orders · 0 filled"), and a running run's phone page
  lists its latest 20 orders. The Trades window now lists every contract unless one is picked: a run whose equity has
  not moved opened on its first contract, which hid the orders and events of the others behind it, and "Show all" could
  not undo that.
- product-doctor opens an `agent-finding` GitHub issue for each verified finding someone has to fix (action `fix`, `remove` or `skill`; never `authority`); the doctor index stays the only status record (`open [#N](…)`), and any agent claims an issue by comment and the `claimed` label, reproducing it on current `origin/main` before fixing. The `from-bot` label is renamed `agent-finding`.
- The research-round review reads each development year's sealed MARK drawdown (`dev_years[].mark_max_drawdown`) against the drawdown target beside that year's return, never recomputed.
- `.github/scripts/eval-cases.py` lists the eval cases a skill change should also run: those citing a backticked name from a changed skill paragraph that at most `--max` (5) cases cite. `.agents/README.md` asks a skill change to run them.
- The Agent knows what the page shows: each question carries the page (research graph, Runs, Market or History), the stage and its paper or Live run on Runs, and the coin picked, besides the version, line and ledger commit.
- The Agent folds consecutive commands that answered into one line naming them; a running or failed command stays a card of its own.
- An agent's other chosen models show "make default" at all times, not only on hover.
- Paper and Live candle charts (re-judge C-009, doctor 20261121-11): the period in the chart's legend is a menu. Auto
  (the default) keeps picking the period for the span in view; a fixed period (1m to 1d) stays whatever the zoom and
  is remembered with the chart's version and contract; choosing Auto again re-picks at once.
- IDE: the per-year table of a run's periods shows each development year's sealed MARK drawdown beside its return.
- Market page: coins whose bars the local market directory holds (so a replay can run on them here) carry a small database mark on their heatmap tile and in a new Local column of the Coins window, its tooltip giving the days held; a sector tile counts its held coins. The IDE server reads it with `market coverage` once a UTC day (`/api/market/local`); nothing is stored.
- IDE Sources (re-judge A-73, doctor 20261121-19): a single click on a version's file previews its source in the
  editor, which then follows the selected version wherever it is chosen, so the editor and Details show the same
  version; a double-click, Enter, `Open source` or the editor's `Pin` keeps a file open. A version with a parent
  opens on its change from the parent by default (`Compare with parent` stays as last set across versions). The
  editor header's `Locate in graph` is now `Back to graph`, and the Details header has a `Diff` link to the
  version's change from its parent. Decided under the user's delegation of 2026-11-21.
- IDE Version table (re-judge G-31): the table follows the lineage's fold, so the unpassed versions the canvas folds
  are left out of it too; its header says `N hidden` with the canvas's `Expand all`, and `Fold unpassed` once they
  show. Decided under the user's delegation of 2026-11-21.
- IDE: `Versus control` shows the annual return difference and the daily-close drawdown difference with their paired intervals, and the basket alpha difference with its standard error; `trial N` of the control selects the version that ran it. The research graph's `comparison` gains `annual_return_difference`, `max_drawdown_difference` (each with its `_interval`), `alpha_basket_difference` and `alpha_basket_difference_se`.
- `research status` (comparison table) and `research runs` show each run's basket alpha (with its standard error) and beta; `research runs --by` orders by either. Both commands now read the market's daily returns over each run's window.
- The single-run report's `alpha_basket` and `beta_basket` carry `pnl_sum`: the daily PnL sum in USDT split into a beta part (each day's market part times the equity before it) and the rest, which add up to the daily PnL sum.
- `skill-names` rule 1 also refuses a skill command-line call that passes values but omits a required option of its verb (code spans, and fenced `python -m cli.main` lines with their continuations).
- A sealed reading's `drawdown` block gains `years`: each development year's bar-close MARK drawdown with its peak and trough, the peak carried across years. `replay report` `dev_years` shows it beside each year's return.
- Market: `market import-trades` (and `market follow`'s aggTrades months) checks and scales the archives a CSV block
  at a time instead of row by row: one month of ETHUSDT (31 M trades) imports in 19.5 s instead of 76.8 s from a warm
  cache, with byte-identical files. A day in any other spelling, or one a check refuses, is read row by row as before,
  with the same refusals (doctor 20261120-10).
- Command line (`USAGE_ERROR`): a command line the parser refuses now lists that command's usage line and options
  under `expected`, so the rerun needs no `--help` first. Unrecognized arguments on a command that takes runner
  arguments, without `--`, add "runner arguments go after --"; `--line` on a command whose registration binds the
  line (`replay run`, `hypothesis compare`, `research comparison`) says so. Both stay refused.
- `.agents/README.md` also asks a skill change to run the eval cases whose `description` states a rule it changes or removes: `eval-cases.py` matches backticked names only and missed 31 of the 41 existing cases recent skill PRs edited themselves.
- Market export: a contract whose prices lie off its tick's grid now exports at the decimals its prices need. Binance
  writes a tick at the contract's display precision (`0.0001000`), and those trailing zeros made the widened step finer
  than any price (币安人生USDT: 0.0000001 instead of 0.00001). Exports of such off-grid contracts change (their price
  precision and step); exports on the tick's grid are unchanged. `PRECISION_NARROWED` now compares with the tick's
  value decimals (`0.10` has one), not its written ones (doctor 20261121-28).
- Market follow: bars more than `LAG_DAYS` behind keep the rounds hourly. Their import waits for the newest closed
  day's daily archives, which Binance publishes hours after the metrics, so a follower whose bars fell behind ran
  only the 00:30 UTC round once the metrics were in and never imported the current month again.
- `research history`: each holdout also gives `deflated_sharpe_with_prior_trials`, its deflated Sharpe with the line's `holdout_prior_trials` added to the participants as trials (same variance), and `discount.trials_with_prior`. The IDE's Line-close history shows the DSR on every row with a reading, the prior-trials figure after a slash, not only on rows meeting the targets.
- `line history` (A-24): a line's closing history test replays several segments at once instead of one after
  another, as many as Docker's memory (its total less what its running containers hold and 1 GiB) has room for at a
  replay stage's 16 GiB limit, at least one (3 on a 62.7 GiB Docker VM). Each segment exports and seals as before;
  `ran` keeps the segment order, and a segment that fails lets the running ones seal and starts no other.
- `replay report` gives `basket`: the equal-weight basket's daily returns on the run's days, read from the market the report already reads for `beta_basket`/`alpha_basket` (never stored).
- IDE: the Runs page's backtest equity chart draws that basket, compounded from the starting balance, as a line with a `basket` toggle and its return in the readout.
- IDE (re-judge A-28 follow-up): each year's scorecard over the backtest equity chart has a `basket` line, the equal-weight basket's return that year, while the basket overlay is shown; read from the report's basket series when drawn, nothing stored. With the buy and hold and the basket both shown, a year's unit is three lines high.
- Paper page (re-judge C-014, doctor 20261121-17): the chart's Equity switch is no longer greyed while the run's equity
  has not moved; it shows the starting equity, a 0.00% return and the flat line, which is itself the reading.
- History page: cells colour by the measure Show picks (Max drawdown colours by drawdown, Sharpe by Sharpe), the Development, Holdout, Median and Meeting headers sort the rows, the Verdict and DSR columns stay in view while the table scrolls sideways, the colour and method notes moved behind an info tip, and a line's two targets read in one Targets field.
- Phone Paper run page: held positions' entry and mark (and the single position's mark in the heading) show at each
  contract's price decimals as the run's journal prints them, no longer at two places (1000PEPE 0.0123456, not 0.01).
  On the Runs tab a held line wraps its entry whole onto a second line instead of cutting it ("@ 0.…").
- IDE Paper (re-judge G-36): the desktop `Stop paper?` dialog lists the run's open positions with their unrealised P&L as the listing last has them, or says `Currently flat`.
- IDE: the candle period menu and other inline menus are as wide as their items, not a fixed 224 px.
- IDE look (design review of #3375, #3369, #3373): a scroll region whose content is wider than it (the Version table's
  columns) fades out at the side the content goes on past; a changed comment in a source diff keeps its contrast in
  light mode (paler word tint, darker grey); in an agent's model list the `default` label ends on the same edge as
  the `make default` buttons.
- IDE: the page in the editor (research view, Market, Runs, History) and the left tool window are now apart: ⌥1 on
  the Runs page opens the Versions drawer beside the page instead of replacing it, and "Locate in graph" in Details
  brings back the graph from Market or Runs instead of doing nothing. The saved tool window layout resets once.
- IDE: the Agent can dock under Details at the right (its header's "Dock under Details" or the palette), so both show
  at once, as IntelliJ's split mode; by default they still take turns in one slot.
- IDE: a backtest's cycles in Trades list Held and P&L before the times, and drop the opening time on a narrow page
  (beside a left tool window), so the table fits instead of cutting P&L off.
- Live entry gate (re-judge C-142, doctor 20261114-30): an aggregated time bar received more than 60 s after its
  bucket's end closes entries as a missing bar (`bars_missing` with the bar's `received_ns`), so a flat run restarts with fresh
  timers; rc7's aggregation timer runs on a monotonic clock that a host sleep or VM pause leaves behind. Decided under
  the user's delegation of 2026-11-21.
- Ledger connections (`ledger.db.connect`): a service that may be running but does not answer or accept a
  connection (no greeting, connection refused or lost, too many connections) is tried again after pauses of 5, 10,
  20, 25 and 30 s while the wait stays within about 90 s; only then is it `LEDGER_UNAVAILABLE`, whose message says
  how often and how long it tried. An account or branch error, and a socket service whose server this host does not
  run (a stopped one), are refused at once as before.
- Live STOP path (re-judge D-155, doctor 20261121-42): a close Binance certainly did not take (rc7's
  `submit-order-error:` rejection) is sent again on a later tick, at most three times per position, journalled as
  `close_resent`; the run still fails. A close whose outcome rc7 could not learn (`INFLIGHT_TIMEOUT`) is still not
  retried. Decided under the user's delegation of 2026-11-21.
- Live and Paper (re-judge C-067, doctor 20261121-40): an external bar stamped no later than the last of its type (a
  closed kline Binance pushes again, revised or not) is journalled as `bar_repeated` and no longer reaches the source,
  which decided twice on one bar. Replays never repeat a bar and are unchanged. Decided under the user's delegation of
  2026-11-21.
- Live page: a run's journals (`events.jsonl`, `lifecycle.jsonl`, `account.jsonl`) are read on from where the last
  read of the same file ended, when the bytes before that point are unchanged, instead of parsed and hashed whole on
  every request: a year of minute rows (72 MB) took about 1 s per read, twice per request; a read after one appended
  row now takes under 1 ms.
- IDE Live launch: Strategy shows a Paper reconciliation row, read from the serving Live control's existing
  `GET /api/live/candidates/<strategy>/<revision>/paper/<SYMBOLS>` (no new field): checking while it compares this
  source's Paper runs with their replay, the matching run once one reconciles, or None with the control's reasons.
  Check account and Start wait for it, as preparation would otherwise refuse `LIVE_PAPER_UNRECONCILED`, and the
  account check's line says it is waiting for the Paper reconciliation.
- Host files: the membership months a run's inputs hold (`market.universe.write_months`) are now written through
  `shared.files.atomic_write` (synced file, rename, synced directory); they were not synced before. The Paper host's
  recovery identity and STOP file use the same write in place of the engine's own.
- Live STOP path (re-judge C-140, doctor 20261114-25): before its first close it reads Binance once and closes each
  position only for what Binance still holds of its leg; a position closed outside the run (by hand, a liquidation)
  is journalled `venue_closed` instead of closed from the cache, its orphan stop is canceled, and the run ends
  `venue_flat` instead of `unresolved`. Decided under the user's delegation of 2026-11-21.
- Live stop coverage (re-judge B-90): a run's protection gap is timed by `engine.protection.Gaps`, as Paper's, and
  ends the run once it outlasts the 90 s allowance instead of when it reaches it; `protection_missing` is journalled
  once per gap.
- Live entries whose submission Binance's answer did not settle (doctor 20261114-29, delegated decision): rc7 keeps
  the order SUBMITTED (`RETAIN_UNRESOLVED`) instead of judging it rejected after about 30 s; the run asks Binance for it
  every 10 s and closes entries as `unverified` until it is settled, so an order Binance filled settles to its own fill
  and gets its stop. One still unsettled after 120 s fails the run through the STOP path (`submission_unresolved`) and
  the run ends `unresolved`. rc7 takes a 429 on an order as such an answer too: a run whose entry meets one now ends
  `unresolved` within about 150 s instead of a clean stop after about 30 s.
- Live: the account check no longer waits for replay evidence. Preparing a run records whatever evidence exists (possibly none); the check of a run with none reads the account, shows the USDT wallet a replay must start near and then fails `LIVE_EVIDENCE_MISSING`; Start of such a run is refused `LIVE_EVIDENCE_MISSING` by the control and the runner. The launch page says "Needs replay evidence first" under Start instead of Check account, and prepares a new run once evidence is found.
- The source hygiene test caps each module in `OVERSIZED` at its line count of 2026-11-21; a listed module that grows past its cap fails, and caps only go down.
- Paper and Live funding: a settlement at which a position was open and the published rate or MARK is unknown
  has an unknown funding (None) instead of 0; the seal's `limitations` names how many there were, and the equity
  leaves them out.
- Paper stream: a `readings` event carries the equity path only from `equity_from` on (the points the stream has not
  sent, or from the first one a late funding settlement changed) instead of the whole path every minute; a three-day
  run sent about 145 KB a minute, now under 100 bytes. The page keeps the path it holds before `equity_from`.
- IDE phone (re-judge G-38): the phone Live page lists a protective stop once, on its position, as the desktop does: `Open orders` leaves it out.
- IDE phone: tapping Runs again on an open run's page goes back to the run list, as on iOS.
- IDE phone: the Paper and Live run pages' Positions table fits a 393 px phone. Its columns keep the page's 12 px
  margin at the table's edges only, and a long contract name (`1000PEPEUSDT`) breaks before its quote asset when it
  must, so the P&L column is no longer cut off at the right.
- The audit's `DATA_ENDS_WITHOUT_TERMINATION` finding says a contract with no bar in the input window holds none, instead of "its last bar closes at no bar".
- A market export reads each bar month file once for all its contracts instead of once per contract: a 259-contract pool export of 7 days drops from 1065 s to 80 s with the same bytes.
- IDE: a version's prediction mark (check, minus, cross) says on hover and to screen readers whether its predictions held, and a partly held mark names the measures whose predictions failed.
- IDE (doctor 20261122-06): a position held under two or more working protective stops shows every trigger, nearest the mark first, instead of only the first: the desktop Live run's `SL 75,880 / 77,000`, the phone's `2 stops 75,880 / 77,000 · nearest 2.4% away`, and the Paper Trades table's open row (its targets too).
- Live: the serving control's Paper reconciliation answers a candidate asked while a check is running in that same check run, instead of waiting for the next request.
- `registration add` checks the body's comparison design, grid, changed duties, predictions and header lines before it exports the market and probes the image, so `PREDICTION_INVALID`, `DUTY_HEADER_MISMATCH` and the like arrive at once instead of after about half a minute.
- `PREDICTION_INVALID` for a slice or measure outside the measure catalogue lists the valid names in `expected` (the slice's measures, the catalogue's slices, or every measure for a prediction without a slice).
- The research-round registration templates name the value of each `prechecks` entry `REVIEW-ID`, the `review_id` of the grid candidate's passed source review, instead of a number that read like a trial ID.
- Replay, Paper and Live (doctor 20261121-02): the entry exposure rule reads only the strategy's unclosed orders on
  the contract instead of building every order the run ever sent, so a replay's time no longer grows with the square
  of its orders. A one-contract replay with about 1,400 plans a month took 525 s natively over ten months and 6.6 s
  over one; the rule's verdicts are unchanged.
- `replay report` gives `closed_by_instrument` (closed cycles by instrument: count, win rate, price PnL, commissions, funding, net) and, for a window under two years, `dev_quarters` (each quarter's return, the worst whole quarter, the annual return without the best one); both derived on read.
- research-round and research-start skill rules (doctor 20261121-22 and -25, delegated decisions): a source
  reviewer receives the source's diff against its parent as a fact, and candidates of one batch that differ only in
  numeric constants may share one reviewer, which still records one four-item review per candidate on its own
  precheck; the review reads the tick the replay used from the precheck's `input-coverage.json`, not the
  `market coverage` terms; a recommendation cites `capital.participation`'s `above_volume` when it is above zero and
  reruns under `quotes` or states those fills are not credible; a candidate with `breakeven_fee_multiple` below about
  1.5 or a non-positive 2 bp `slippage_stress` annual return gets a lower-turnover variant before it is recommended;
  fusions and new starts read a closed line's development and veto cells, never a holdout cell overlapping this
  line's holdout.
- Skills (delegated decision): `research-start` sends a candidate pick or a "which to validate" question after
  `line close` to `research-round`'s validation, and never offers a candidate the closing history test falsified.
- A failed source review whose only open item is activity `unresolved` (an order path the change adds never ran, even when the precheck traded) stops withdrawing the source's economic evidence once a later precheck of the same source traded and has a passed review, as an activity failure of a precheck without fills already did.
- `candidate new` writes the fillable header (the source line and one line per duty) as the strategy's module docstring, instead of the whole strategy-header.md with a nested docstring; the instructions stay in strategy-header.md beside it.
- research-round: a change of approach may remove a rule an earlier version added whose effect no comparison
  separated on its own, as one change.
- research-round: every next-experiment choice weighs removing a rule an earlier version added whose effect no
  comparison separated on its own, not only a change of approach, which now names that removal as an approach.
- research-start: each line option states the development period `line select` gives its contract scope and, when
  it is shorter than three years, the contract whose late coverage shortens it.
- research-start: while replays or subagents an Agent started run in the background and nothing else can go on,
  it ends the turn and waits for their completion notice, never polling their status or output, and ends a Goal
  continuation that comes before the notice without reading either.
- research-round: the source review's api item fails a container that grows without bound or work per input that grows with the history, the bounded-state rule `strategy-authoring.md` already gives authors.
- `research state` on a line gives `next_actions`, the repair steps its gates call for (for `INTERPRETATION_REQUIRED`, the `judgment add --kind interpretation` step; for `MARKET_DAY_UNRESOLVED`, importing the market up to the line's day), and an empty list without a gate; before, the key was there only without a line.
- research-round tells a source to check its stop again on the stop's `OrderAccepted` and on each later fill, and replace one smaller than the position: a stop sent on the first part of an entry that fills in parts at one timestamp is accepted after the last part and is not resized (`UNPROTECTED_POSITION`).
- IDE: a version link in an Agent answer or the command palette, followed on the Market, Runs or History page, goes
  back to the version graph with the version selected and in view. On the research page, clicking a replay in the
  Details Replays table shows its backtest on the Runs page, as the same click does there.
- product-doctor: a defect, cost or removal claim needs a probe on current main (a reproduction or file:line chain, two or more sizes for a cost, the measured shared span for a duplicate); a full audit exercises a fixed list (research flow end to end on a temporary ledger and market, gates in partial and missing states, cost at two sizes, fault fixtures, IDE pages in a browser, consumer agreement) and reads each line's history for method patterns (headline gains the worst sub-period does not share, only-growing complexity, gains inside the detectable difference); a stated "by design" reason is tested, not an exemption. A single small finding is an index row only; status lives only in the index and records carry no status column.
- Removed: product-doctor's ledger fidelity test (`references/fidelity.md`); `attach.md` shortened to evidence, diagnoses and handover.
- The research graph contract check (`research_graph check`, graph loads) validates with `jsonschema` Draft 2020-12; a schema problem reads as `path: jsonschema message` (a missing key is named at its parent).
- Removed: product-doctor's skill-usage heat map (`skill_heat.py`, its page, its test and `docs/plans/doctor/skill-heat.jsonl`); a full audit no longer runs it.
- `skill-names` rule 2 no longer follows five external host transcript fields (`EXTERNAL`: `session_meta`, `parent_thread_id`, `tool_use`, `custom_tool_call`, `function_call`) that skill text cites exactly.
- CI: a daily `ghcr-retention` workflow lists the pull request image versions (`pr-N` tags) of `trade-ide`,
  `trade-service` and `trade-docker-api` last tagged more than 30 days ago; a dispatch on main with `delete` deletes
  them. A version that also carries `main`, a version tag or the `sha-` of a main commit, or whose digest this
  repository pins, stays, as do untagged versions and every `trade-runtime` version.
- Release: a version is released by starting the `release` workflow with it (`gh workflow run release.yml -f
  version=X.Y.Z`). It opens and auto-merges the bump pull request (`pyproject.toml`, `uv.lock`, the changelog
  section), waits until `main-ready` admits the commit carrying the version and creates the GitHub release and tag on
  it, then wakes `release-ready`. The bump pull request needs a `RELEASE_TOKEN` secret (`release.yml` says which).
  `changelog-release.py` now folds pending entries into the newest section when its version is not released yet, and
  prints a version's notes with `--notes`.
- Release (host): every long-lived compose service (`ledger`, `market-import`, `docker-api`, `ide-router`,
  `paper-router`, `oauth2`, `edge`) is recreated on the first settled tick after a version commits when it differs
  from what that version's own compose definition creates: its image, compose's configuration hash, the host file
  of each file-based config or the content of each inline config. Before, only an image change moved `ledger`,
  `market-import` and `docker-api`, so a changed `Caddyfile`, `oauth2-proxy.cfg` or service definition needed the
  operator's `--force-recreate`; the 0.5.0 upgrade's manual OAuth2 Proxy and `edge` recreate is gone
  (doctor 20261122-32).
- Release (host): a release stopped by the host rather than by the version (a protected container — the ledger, the
  Docker API proxy or a Paper runner — that restarted or changed, host memory below what a candidate needs, a Live
  run that started during the release) is rolled back as before but writes no `failed/<revision>`: the version waits,
  one notice names the condition, and the next tick tries again. A product failure, or a transaction found pending at
  the start of a tick, still marks the version failed (doctor 20261122-31).
- Release: a version tag on a commit that built no product image (a documentation-only commit) now fails every
  `release-ready` run, naming the newest commit `main-ready` admitted at or before it to release instead; it used to
  log only a warning while `deploy-ready` stayed on the previous version. Before the tagged commit's push runs start,
  the run still only waits.
- Release (host): a settled tick keeps the routed version and the previous good one of each kind of release
  container (was three). A failed version older than the routed one loses its stopped containers and then its
  `failed/` marker, and `paper-failed/`, which no version writes, is removed; nothing a running container, a kept
  controller or a Live run names is touched. When the launcher, unit or timer `install-release.sh` installed differs
  from the routed version's own copy, one Telegram notice names it (the release service cannot write `/opt` or
  `/etc`); the service image now carries those copies (doctor 20261122-34).
- Release (host): before its journal, a release runs the candidate's own `ledger service check` on the host's
  research mirror and Paper database. A database it refuses with `SCHEMA_MISMATCH` makes the release wait: nothing
  changes, no `failed/<revision>` is written, one Telegram notice names the database and the owner's step
  (`deploy/remote/README.md`, A version that needs a new ledger generation), and every tick checks again. Before,
  such a version warmed for 30 minutes, rolled back and was blocked for good (doctor 20261122-30).
- Release (host): on each tick that releases nothing, the release compares the host with the routed version's
  admitted record (Web, Agent, Paper controller and Live control by revision label, image digest and route, and
  every running compose service by that version's definition) and sends one Telegram notice per version:
  `vX.Y.Z live: N/N services on <revision>` with the Web revisions kept, what the tick cleaned and the `failed/`
  markers, or a notice naming each part that differs. The drift notice now covers every compose service and its
  definition, not only the service and docker-api images (doctor 20261122-33).
- Deployment: `deploy/update.sh` keeps each admitted version's `compose.yaml` and images at
  `$TRADE_DATA/deploy/<revision>/` (`current` names the one in use) instead of a temporary directory, so later
  recreates have one definition. It refuses while a Paper run or comparison is under way, reports each service's
  revision and definition (flagging a build the admitted version does not contain) and what `up -d` recreates, checks
  every service took the definition, then removes stale replay containers, dangling anonymous volumes and images
  nothing uses or names. `--check` reports without changing anything. `deploy/images.py` no longer takes `--compose`.

## 0.4.4 (2026-11-21)

- Replay identity: `dependency_lock_sha256` now hashes `uv.lock` parsed, without the project's own version (its
  editable package), instead of the file's bytes (user decision 2026-11-21). A release, which bumps only that
  version, no longer rebuilds the replay image or leaves Live without replay evidence (`LIVE_EVIDENCE_MISSING`); a
  dependency pin still changes the value. Breaking, once: every image built before this change reports the old
  value, so its replays no longer back a Live run on a new execution image, and a main-build check of an old image
  against its revision (a reproduction on another image, a validation) refuses; replay again on the new `main`
  image.
- Paper: a resumed run's `account.csv` and `orders.csv` now equal an uninterrupted run's. `account.csv` keeps each
  account state once (rc7's Redis cache repeats the account's last state on every cache update) and leaves out the
  state the Sandbox restates when it connects again after a resume (the checkpoint's balance with nothing locked and
  no margins while positions are open); `orders.csv` writes an order without a fill as NO_LIQUIDITY_SIDE (rc7 marked
  every restored order MAKER, so a stop canceled unfilled read MAKER only after a resume, and marks a resting limit
  order MAKER in any run). Fills, positions, order events and replay and Live reports are unchanged.
- Paper: a MARKET_IF_TOUCHED, an order triggered by the mark price and a trailing stop not yet activated that has an
  activation price, submitted by a source on a back-filled aggregated bar, are now checked as restored ones are (user
  decision 2026-11-18) instead of refusing the recovery: the minutes from that bar's bucket end up to T must not have
  touched the order (a trailing stop: reached its activation price), and the close of the minute ending the bucket
  must not make it marketable (a trailing stop: a sell's close at or above its activation price, a buy's at or below,
  which in the uninterrupted run activated it at once). A trailing stop without an activation price still refuses.
- Paper: `paper compare`'s equity differences name a new cause `held` (user 2026-11-18, 「加」) for a minute a held run
  was down in (ending after a held interruption's pause, starting by its `resumed`) that no order difference or fill
  timing explains: the run values it at a mark from before its recovery went live. Such a minute no longer counts in
  `summary.equity_unexplained_minutes`; every other minute keeps its cause. Derived from the journal; nothing new is
  stored.
- Paper: `paper compare` no longer counts the bars a held run missed during its own interruption (from the pause to
  the held recovery's first live bar on the contract) as `missing_bar` evidence for a difference reaching past the
  held start, so such a difference can now be attributed to `held`; every resume misses at least one bar, so before
  `held` could never win. A live gap before the pause or after that first bar is still `missing_bar`, and the inputs
  still list every missing bar. Derived from the journal; nothing new is stored.
- Paper: a recovery now also restores a working MARKET_IF_TOUCHED, an order triggered by the mark price and a trailing
  stop not yet activated that has an activation price (user decision 2026-11-18), where each used to defer the
  checkpoint so that an interruption ended the run. A MARK trigger is checked on the same LAST one-minute klines (the
  Sandbox fires it on the bars' last prices), a MARKET_IF_TOUCHED as a LIMIT_IF_TOUCHED, and a trailing stop by its
  activation price: a downtime minute that reached it (a sell's high, a buy's low) refuses the recovery
  (`PAPER_RECOVERY_UNAVAILABLE`, stopped as a pause, without cancelling). An activated trailing stop, also one placed
  without an activation price, still defers the checkpoint: rc7 restores every trailing stop inactive.
  (`docs/plans/paper-recovery-open-orders-20261117.zh.md`.)
- Paper: whether a run's source declares recovery (the page's `recovery_declared`, and the held start `paper
  compare` and the runs listing derive) is now the runner's own verdict, journalled on a new run's `started` line as
  `recovery_declared` (user 2026-11-18, 「授权，走评审」; `docs/plans/paper-recovery-open-orders-20261117.zh.md`), not
  read from the source text, which a reassigned `PAPER_RECOVERY`, a computed value, hooks bound by assignment or an
  aliased base could misread. The upgrade drops this for runs started before it: their `started` line has no key, so
  for their whole life the page shows no mark, `held_since` is null, `unprotected` is empty, no Telegram notice is
  sent, and `paper compare` never names `held`.
- Paper: a recovery of a `PAPER_RECOVERY` source whose interruption crossed a funding settlement is now held instead
  of refused (user 2026-11-17, 「资金费结算被错过时转托管」): no source starts, the holder keeps the stops and targets
  working until flat. The runner journals `refusal` `PAPER_RECOVERY_UNAVAILABLE` right after `resumed`, so the seal
  carries `REFUSED:PAPER_RECOVERY_UNAVAILABLE`; later recoveries of the run are held too (a protocol checkpoint with
  the account and no source state, formerly refused as inconsistent, now means held). `paper compare` takes the held
  start from that `resumed`. Nothing new is stored.
- Paper: a `PAPER_RECOVERY` source may subscribe to the declared aggregations of the run's other contracts (user
  2026-11-17, 「允许」); a cut no longer defers for it, and a recovery's back-fill hands those contracts' missed bars
  to every subscriber, at one instant by the run's order of contracts (the live node has no fixed order there). An
  order sent on a back-filled bar is checked against its own contract's minutes and its minute closing the bucket; one
  on another contract than the source's refuses the recovery.
- Paper: a run held after an interruption with a position that no working stop protects stays held and is now flagged
  (user 2026-11-17). Its recovery journals that position's `protection_gap` again after `resumed`, which a restored
  gap state used to suppress. The runs listing derives `held_since` and `unprotected` from the journal, so nothing new
  is stored. The Paper page marks the run "Unprotected position" in red on desktop and phone, and the release tick
  sends a Telegram notice once per unprotected position.
- Late bars on Binance's own time (user 2026-11-18, 「按 Binance 发出时间算」; the field authorized after review,
  `docs/plans/late-bar-exchange-time-20261118.zh.md`): a bar is late when the run received it (`ts_init`) more than
  2 s after Binance sent it, so Binance's own delay after the close no longer counts as the run's. Nautilus drops
  the kline message's event time, so Paper and Live keep a second public websocket to the same kline streams
  (`engine.kline_events`, through the run's proxy; the egress allow-list is unchanged) and write a `kline_event`
  line per contract and minute (`instrument_id`, `ts_event`, `event_ns`) to Paper's `events.jsonl` and Live's
  `market.jsonl`. Paper no longer writes `late_bar` lines: the sealed and live `late_bars` reading is derived from
  `bar` and `kline_event` lines. `paper compare` and `live compare` add `unknown_bars` (bars with no
  `kline_event`, neither late nor on time) and `published_late_bars` (Binance sent them more than 2 s after the
  close; with each first difference's longest such delay, `publication_delay_ms`), both evidence, never a cause.
  Runs sealed before have no `kline_event`: their bars compare as unknown.
- Paper: a minute's snapshot now values the open positions at that minute's last mark. It is taken at the next
  minute's first mark, which it used for that contract, so the equity path stood one mark late against the replay's
  MARK close (audit runs 52 and 54: 0.02 USDT on 0.004 BTC). Runs sealed before keep their journals.
- `paper compare` explains each minute whose equity differs from the replay's (`equity.differences`, with
  `summary.equity_unexplained_minutes`): `orders_differ` when a differing group has filled by then, `fill_timing`
  when a fill both sides made counts in the minute on one side only (the replay fills at its bar's close, Paper once
  that bar reached it, after its snapshot: the 0.10 to 0.12 USDT of audit runs 52 to 54), else `unexplained`. Which
  groups differ and why is unchanged.
- `paper compare --preliminary` (user 2026-11-17, 「加初步对账」): a same-day comparison before Binance archives the
  run's day. The minutes, funding and metrics the market lacks are read from Binance's public REST into a working
  copy of the market under `--output` (files linked, only the extended months rewritten; nothing enters the market
  directory), paced, stopping at the first rate limit. The result carries `data_source: rest` and what REST added;
  the Paper page offers it when the market does not cover the run yet and labels its result preliminary. The archive
  comparison stays authoritative.
- Live: a minute's result (`minute_result`) is now stamped with the minute that ended, valued at the marks it ended
  with. It was stamped with the minute just begun, so `live compare` set the end of minute m against the replay's
  end of m+1, a minute out of step. Earlier evidence packs keep their stamps.
- Paper (doctor 20261117-01): the Run paper dialog named the account as "1× leverage"; a page start runs with the
  replay default, leverage 3. The dialog now shows the margin and leverage the Paper controller names
  (`/api/paper/defaults`, from `ACCOUNT_CONTRACT`).
- Deployment (doctor 20261117-03): a workstation follows released versions. `deploy/update.sh` names the newest
  admitted version's images in `.env`, takes that version's own `compose.yaml` (`deploy/images.py --compose`), pulls
  and runs `docker compose up -d`, which recreates what changed, docker-api included; the release host refuses it.
  `/api/about` names the newest released version (the latest GitHub release, read at most hourly), and the IDE's
  status bar and About panel say "Behind vX.Y.Z" while the deployment runs an older one. The README no longer
  updates services one by one by name.

## 0.4.3 (2026-11-17)

- Release (doctor 20261117-02): moving the ledger mirror, market-import and docker-api with a version no longer
  fails and undoes itself on a host that requires Live. The move holds the Live account lock, and its readers check
  asked the routed Web for `/api/live`, whose listing waits on that lock, so every probe timed out (0.4.1 and 0.4.2).
  The readers check after a move now leaves `/api/live` out; Paper, overview and Agent readers stay.

## 0.4.2 (2026-11-17)

- Paper: a run whose source does not declare `PAPER_RECOVERY` is now held after an interruption while it holds a
  position, as Live holds (user 2026-11-17). SIGTERM pauses it without cancelling, and it checkpoints the native cache
  alone while a position is open; its resume starts no source but a holder under the source's strategy ID, which checks
  the interruption's minutes as any resume does, withdraws the inherited entries and leaves the stops and targets
  working on live bars. Once flat it cancels the rest and ends with the new stop reason `HELD_FLAT`, a clean end for
  the seal (`CLEAN_STOPS`) that the page reads "Held until flat"; STOP ends it as any run, another SIGTERM pauses it
  again. A flat run of such a source still cancels and ends on SIGTERM. The source cannot start another run while one
  is held. `paper compare` attributes a difference reaching past such a run's first `resumed` to the new cause `held`
  where it was `unexplained` (and a look-ahead suspect when only the replay had it). The page's "Ends on restart" mark
  now reads "Held on restart". Nothing new is stored: a held checkpoint has empty `sources`, and held is derived from
  the source.

- Paper: a recovery that crossed a bucket boundary of a declared aggregation is no longer refused. It warms the
  aggregation from the bucket the checkpoint was cut in, its declared history ends just before that bucket, and the
  aggregated bars the native aggregator completed go to the source's `on_bar` after `on_start` and before any live
  data; T moves on by a minute while it would end a crossed bucket. An order the source submits on one of them must be
  untouched by the minutes from that bar up to T and not marketable at its close (no MARKET, no position close), or it
  is not sent, no later order, cancel or close of the source is, and the recovery is refused
  (`PAPER_RECOVERY_UNAVAILABLE`) and stops without cancelling. A checkpoint waits while a declared
  aggregation's bucket has ended and its bar has not reached the source, and a pause waits for that bar. A recovery
  across an unobserved funding settlement is still refused. (`docs/plans/paper-recovery-open-orders-20261117.zh.md`.)
- Paper (doctor 20261117-05): an ended run whose resume was refused now reads "Cannot resume" (red) or, when a retry
  can pass, "Recovery paused" (amber), with the refusal's code and message beside the charts. When it cannot pass
  (`PAPER_RECOVERY_UNAVAILABLE` for a missing, dirty or changed checkpoint or a changed input), Resume is greyed out
  with the reason as its tooltip and leaves the right-click menu; Stop and seal stays. A running run whose source
  does not declare Paper recovery (`PAPER_RECOVERY = 1` with `on_save` and `on_load`) is marked "Ends on restart"
  in amber: an interruption ends it. The run listing gains `recovery_declared`, read from
  the run's strategy input on each listing and never stored.
- Paper: a run of a `PAPER_RECOVERY` source now survives an interruption while it holds positions with working stops
  and targets. Its checkpoint holds the working orders the Sandbox restores as they were and a resume can check
  (accepted, a STOP_LIMIT also triggered; a LIMIT, STOP_MARKET, STOP_LIMIT or LIMIT_IF_TOUCHED on the last price; not
  in flight, emulated, contingent, linked or partly filled), where any unfinished order used to defer it; a pause waits
  up to ten seconds for the orders in flight to be answered. At the resume, before any source starts, the one-minute
  klines of each contract holding a restored order, from the journal's last bar up to T, must show that no restored
  order was touched and that no GTD expired; otherwise the recovery is refused
  (`PAPER_RECOVERY_UNAVAILABLE`, naming the order and the minute) and the run stops without cancelling the restored
  orders and is sealed. A recovery stopped before its sources started for any other reason but STOP and the duration
  also no longer cancels them. A source holding a trailing stop, a MARKET_IF_TOUCHED or a MARK trigger still ends at
  an interruption.
  (`docs/plans/paper-recovery-open-orders-20261117.zh.md`.)
- Paper and Live: a position's working stops and targets are found by the order's own link to its position
  (`Cache.position_id`) as well as `Cache.orders_for_position`. A cache loaded from its database (a Paper recovery,
  a Live restart) lists only a position's filled orders in `orders_for_position` (Nautilus 2.0.0rc7
  `Cache.build_index`, still so upstream; no upstream issue found), so after one the protection check reported a
  covered position as uncovered and order rule 3 did not see the stops already working. An uninterrupted run is
  unchanged: both lookups agree there.
- Paper (doctor 20261117-04): the daemon seals a run that SIGTERM or SIGINT ended without a clean recovery checkpoint
  (a source without `PAPER_RECOVERY`, which cancels its orders and cuts none) instead of trying `resume` every 15 s
  forever while it stayed ended and unsealed. A pause that published its checkpoint still resumes.
- Release (doctor 20261117-02): a release that cannot read the Web or the Paper controller now says which reader,
  which path and what it answered: an HTTP status, or the class of the error that stopped the read (`TimeoutError`,
  `URLError`, ...), never a response body. After a compose service move is undone, the journal names the reader
  that failed (`Compose service move failed: Paper controller unhealthy at /api/paper/runs: HTTP 500`); until now it
  said only `unclassified runtime failure (RuntimeError at deploy/release_host.py:239)`. A failed `docker` command
  is named by its subcommand, exit status and the product line that ran it, still without what it printed, and a
  service that did not start on its image is named. No refusal or admission changed.
- Release (doctor 20261117-02): a compose service move that was undone is tried again. The undo recreates the ledger
  mirror, market import or docker-api after the routed Web, which until now read as the operator's own recreation, so
  no later tick moved it (0.4.1 stayed on the 11-11 service image). A service created after the routed Web is now moved
  again under the same conditions once it is an hour old, while it was created within two hours of the routed Web: at
  most three moves per version, an hour apart. After the last, the tick's drift notice names each service left on
  another image, which stays until the next version. No state is stored; the containers' creation times are the
  count. An operator's own recreation within those two hours is moved again the same way.

## 0.4.1 (2026-11-17)

A fix release for the release path and the production runtime after 0.4.0: the Web and Agent bound their product
processes, the Market overview and chat service restart inside the Web container, each release tick watches the routed
Web and the compose services, the ledger mirror, market import and docker-api follow each version, Paper admission
keeps the memory a release needs, and a newer release control takes over before recovering (doctor 20261115-05,
20261115-06, 20261116-01 to -07, -09). No ledger, run or profile format changes. The memory limit for market import
and the docker-api image variable take effect on the host only once `/opt/trade-app` is updated to this version; until
then each tick sends a drift notice and docker-api stays where it is.

- Release (fix): a release stops the previous Web once the candidate commits, after its observation window. Until
  now it kept running beside the routed one until the next release's admission stopped it (388 MiB on the host
  2026-11-16), memory Paper admission counted as used. Nothing reads a Web the router left; a rollback, automatic
  or by hand, starts it again, as it already does the previous Paper controller and Agent. A failed stop is reported
  and leaves the next release's admission to stop it, as before.
- Paper (doctor 20261116-05): a Paper start now leaves the host 2 GiB available after the new run's limit, where
  it left 1 GiB. A release needs that much available before it starts a candidate, and both now read one constant
  (`deploy.release_host.RELEASE_MEMORY_MIB`), so starting Paper runs can no longer take the host below what a release
  needs and hold every release back. A start the host cannot fit is refused as before with `PAPER_MEMORY_FULL`,
  naming the 2 GiB it keeps; the Paper listing reports it as `memory.headroom`, which the page's "memory full"
  explanation now names instead of a fixed 1 GiB. On the 7.2 GiB host this admits about 1 GiB less of runs while the budget is not the
  limit. The user authorized changing the refusal (2026-11-16).
- Release (doctor 20261116-06, the user 2026-11-16): a release tick hands control to a newer admitted version first,
  before it prepares the host or recovers a pending transaction, so a control whose own preparation or recovery fails
  no longer keeps out the version that fixes it. The newer control then recovers the pending Web or Paper
  transaction an older one wrote; until now only the control that wrote a transaction recovered it, and the bootstrap
  copy refused one. A control reads a journal only in exactly its own format: one it did not write fails the tick as
  `pending journal not in this control's format` and stays for the operator, unread. The operator's way out
  ([deploy/remote/README.md](deploy/remote/README.md), When the running control fails before it hands over) is now
  needed only for a control that fails before or inside the handoff.
- Release (doctor 20261116-03): every release tick now watches what runs after a version commits, and sends what
  fails through the same Telegram chat as its other notices, once while it lasts. It probes `/api/overview/health`,
  `/api/agent/health` and `/api/paper/health` through the router; a routed Web that answers none of them is one
  notice of its own, where before a failed probe was dropped. It reads the `ledger` and `market-import` containers'
  health status, last-exit out-of-memory flag and restart count (a restart notice at 1, 2, 4, ... restarts). No
  release refusal or admission changed.
- Release (doctor 20261116-04): every release tick compares the host checkout `/opt/trade-app` with the routed
  version for `deploy/compose.yaml` and `deploy/remote/` (documentation aside), and the running docker-api with the
  digest that version's `deploy/compose.yaml` pins, and sends a Telegram notice while either differs, once per
  version or pin. The release does not change the checkout; the operator updates it.
- Release and deployment (doctor 20261116-05): a release tick refused for host memory (less than 2 GiB available
  for a standby Paper controller or a candidate Web) now says so in its journal line and Telegram notice instead of
  "unclassified runtime failure"; the threshold and Paper's admission headroom are unchanged. `market-import` gets a
  memory cap without swap, `TRADE_MARKET_IMPORT_MEMORY` (default `3g`, sized from the code, not measured at its
  peak). On the release host it takes effect once `/opt/trade-app` is updated and the service is recreated from it.
- Release (doctor 20261116-04, the user 2026-11-16): the release host's release now moves the Docker API proxy with
  each version, on the same settled tick and under the same conditions as the ledger mirror and market import (no
  Paper operation in progress, Paper writes paused, Live idle, undone with them on failure). It pulls the digest the
  routed version's `deploy/compose.yaml` pins and recreates `docker-api` with it in `TRADE_DOCKER_API_IMAGE`; the
  compose file now reads `${TRADE_DOCKER_API_IMAGE:-<pin>}`, so anything that does not set the variable still runs
  the pin. Until now the proxy moved only when the operator recreated it, so a version whose Paper controller used
  container options its proxy did not admit had its Paper starts refused. While the proxy is recreated the Paper
  page's list, starts, stops and seals fail for those seconds; running runs go on. The checkout must be at a version
  with the variable (this one or later) before the release moves the proxy; with an older one it keeps the proxy and
  says why. The docker-api drift notice now names only a proxy the release will not move until the next version.
- Agent (doctor 20261116-09): the IDE's chat Agent runs at most two product commands at once; further tool calls
  wait in order and start when one finishes. Each command is a Python process of its own and the Agent container has
  1 GiB, so a reply that called many tools together could run out of memory. A command's 180-second timeout counts
  from its own start, and answers are unchanged.
- IDE (fix, doctor 20261116-02): the IDE image's entrypoint keeps the Market overview and the chat service running.
  Each runs in a restart loop that logs its exit status and starts it again after a pause (1 s, doubling while it
  keeps dying within a minute, up to 60 s). Before, when the kernel killed the overview on the container's memory
  limit, nothing restarted it and `/api/overview/*` answered 502 until the container was restarted. `serve` stays
  the container's main process, so stopping the container is unchanged and the loops end with it.
- IDE (fix): the research graph service runs at most 3 product processes at once (`ide.py serve --reads=N` to
  change it); further reads wait their turn and get the same answer. A research line page's burst of reads used to
  start one process each (220-390 MB apiece), which pushed the Web container past its 1.5 GiB limit and also killed
  the Market page's overview service (doctor 20261116-01). A read's 600 s limit starts when its process starts.
- Release (doctor 20261115-06): the release host's ledger mirror and market import now follow each version. On the
  first tick after a version commits, while no Paper operation is in progress (running Paper runs are allowed) and
  Live is idle, the release recreates the compose
  services `ledger` and `market-import` (when it runs) on that version's admitted service digest, from the host's own
  compose files, passing the digest in the environment; `/etc/trade/remote.env` is not written. A failed move puts
  both back on their previous image and waits for the next version. Until now they stayed on the image of the host's
  install, so the mirror's per-minute DoltHub sync never ran there. The first tick after this version moves them.
  Before a whole-project `compose up`, name the routed version's images in the env file
  (`deploy/remote/README.md`, Ledger mirror and market import), or compose puts the older image back.
- IDE (fix): when the research ledger's history is replaced (a new ledger whose head does not descend from the old
  head), the research graph service drops the graphs, failures and reads it kept for the old ledger's commits, and a
  page drops the graph its browser kept for a line the ledger no longer has (`LINE_UNKNOWN`), instead of showing the
  old ledger's graph until the service restarts and the site data is cleared (doctor 20261115-05).

## 0.4.0 (2026-11-15)

A breaking release: Live works from the web IDE on every host after a release, as Paper does
(`docs/plans/doctor/2026-11-14-live-not-installed.zh.md`). The research ledger keeps schema generation 1. To upgrade
a host, nothing is done by hand: the next release tick hands control to this version, which installs Live. An
operator declaration from an earlier version is not read and can be deleted.
It was not tagged on 2026-11-14 and now also carries the changes merged since, the fixes of the pre-production
audit among them (`docs/plans/doctor/2026-11-14-pre-production-audit.zh.md`); each breaking entry below says what an
upgrade changes or drops. Candidates whose GTD expiry is not a whole second are refused on this version's replay
image until their line publishes a rounded revision; sealed runs still reproduce on their own image.

- Paper and Live (fix): the replay of `paper compare`, `live compare` and Live's daily comparison gives the source
  its contracts' membership to the end of the window's last month, as the run had, instead of cutting it at the
  window's end. A source that checks an entry's expiry against its membership skipped, in the replay only, every entry
  of the run's last order lifetime, and those groups read `unexplained`. The replay's audit is unchanged; the
  runtime image is unchanged.
- Refusals (breaking): a market day that does not resolve is `MARKET_DAY_UNRESOLVED` wherever it is read (doctor
  20261113-126). `MARKET_DAY_UNKNOWN` is gone: the market directory's reads (`market coverage`, `market bars`,
  exports) and the market measures of reports now name the same code `line select`, registration and `research
  state` already used.
- Paper and Live (fix): the metrics Feed reads each row from 60 s before it is due and hands it over on its first
  one-second tick at or after the due time, never before. It used to start the REST reads only at the due time and
  hand the row over a tick later, 1.0 to 2.0 s late (a 2026-11-15 Paper trial), so any stall of the node pushed rows
  past the 2 s late limit. A row REST has not published yet is read again 30 s later and at the due time, then as
  before. The change gives a new runtime image; the replay is unchanged.
- Paper (fix): a metrics row the Feed hands a source no longer runs the data callbacks Paper holds for their fills.
  The Feed hands a row over from its timer, which rc7's live runner takes before execution events, so a held
  `on_bar` could run before its own bar's fills reached the cache (a 2026-11-15 trial: an entry seen `ACCEPTED` with
  0 filled, then `release_late`). The row now only joins the held callbacks and runs with them, in the order they
  came, at the next data dispatch. Live holds no data callback and is unchanged; the replay is unchanged. The change
  gives a new runtime image.
- Paper seal (finding 20261114-38): `seal.json` no longer carries `positions_open_at_stop` (readings version
  `paper-readings@2026-11-15`). It counted the summary's open positions, so a run killed before it wrote a summary
  always read 0 whatever it held, while the final equity came from the journal's last snapshot. Nothing in the product
  read it; the open positions of a run that wrote a summary stay in `summary.json` (`positions_at_stop`), and a run
  killed with a position open still ends with the journal's last equity. Seals already stored keep their readings.
- Paper (journal): each metrics row the Feed hands a source is recorded in `events.jsonl` as `metrics`, whether or
  not the source defines `on_data`, and each unsubscribe from metrics it followed as `metrics_unsubscribed`, the
  same rows Live's evidence pack keeps. `paper compare` now checks them against the archive as `live compare` does
  (missing, late, differing rows and the cause `metrics`). A run sealed before this has no such rows and compares as
  before. The rows stay in the run's journal and the private Paper database. The change gives a new runtime image;
  the replay is unchanged.
- Breaking (replay inputs): an instance's `on_start` now runs after the data that arrives at its start T in every
  replay. An instance whose T is the window's start (`--trade-start` equal to `--start`, and no declared history
  moving T later) used to start before that data and receive through its subscriptions whatever arrived exactly at
  T, such as a funding settlement stamped on the hour (twice for a source declaring `FUNDING`: in its history and
  again as an update). It now receives none of it, as an instance starting later already did, so each settlement
  reaches a source once: in its history when stamped at or before T, otherwise after `on_start`. A replay whose
  window starts at T can therefore give a source different inputs and different orders than before; replays whose T
  lies after the window's start are unchanged. Paper and Live follow: at a start on a settlement hour they give a
  source only a settlement Binance stamped after the hour, no longer one stamped on it to a source without a funding
  or intraday bar history (the user 2026-11-15).
- Breaking (Paper end reason): a Paper run whose journal cannot be written (a full disk) now stops with
  `PAPER_JOURNAL_WRITE_FAILED` and the runner exits with status 3; the seal's reasons say
  `PAPER_JOURNAL_WRITE_FAILED` and `RUNNER_EXIT_NONZERO`, and `STOPPED:PAPER_JOURNAL_WRITE_FAILED` when the summary
  could be written. The journal ends at the first refused write, and the source still receives every order and
  position event, which a refused journal line used to skip (the run went on, its general `on_order_event` and
  `on_position_event` callbacks missed events, and the seal read `complete` with no reason). A script that matches
  seal reasons exactly sees a reason it did not know. Paper image only; the replay image is unchanged (doctor
  20261114-43, the user 2026-11-15).
- Paper and Live: after Binance changes a contract's funding interval, the next settlement is the one Binance makes,
  as a replay streams it. A start's warm-up waits for the settlement the contract's interval now
  (`fapi/v1/fundingInfo`) makes due at or before T; it used to predict it from the spacing of the last two, so a start
  after a shortening (8 to 1 hours) could miss that settlement and a start after a lengthening (1 to 4 hours) waited
  for one that never came, `WARMUP_TIMEOUT`. The live stream's estimate that moves the next funding time later before
  the named time has come is no longer taken for a settlement at the named time. The change gives a new replay image;
  replays are unchanged.
- `live compare` (metrics): a top-trader position ratio the archive holds exactly at the midpoint of the 4th
  decimal, about 1 row in 100, now also agrees when Live received its half-down rounding. REST rounds such a value
  either way (350 up, 300 down on 650 rows of 8 contracts over 29 days) and no rule from the archive reproduced it,
  so these rows were reported as `metrics` differences that were not real. Any other difference is reported as
  before; the replay's values and the comparison format are unchanged.
- Breaking (Paper end reason): a Paper run whose native cache process (the runner's Redis child) exits or stops
  answering now ends with `PAPER_CACHE_UNAVAILABLE`: its working orders are canceled, positions stay open, and the
  seal's reasons say `REFUSED:PAPER_CACHE_UNAVAILABLE` and `STOPPED:PAPER_CACHE_UNAVAILABLE`. Before, a run whose
  source declared the recovery protocol stopped processing data without a word (its journal and checkpoint stopped,
  STOP was ignored, `paper stop` ended in SIGKILL after 93 seconds and the seal had no reason), and any other run
  traded on without its cache and took 92 seconds to stop. The cache's connections also fail fast now, and a
  checkpoint that raises anything but a refusal is deferred instead of escaping its timer. A shell or script that
  matches seal reasons exactly sees a reason it did not know. Paper image only; the replay image is unchanged
  (doctor 20261114-34, the user 2026-11-15).
- Live (evidence pack): when a source unsubscribes from a contract's metrics, Live records `metrics_unsubscribed`
  in `evidence/market.jsonl`. `live compare` no longer counts the archive rows after it as missing; it expects rows
  again from the first one the source receives after resubscribing. Paper and Live hand no metrics row to a source
  after it unsubscribed, including one already read in the same tick. The change gives a new runtime image.
- Breaking (`research history`): a closing history test's combined verdict needs every reading it is defined on.
  A whole veto year whose run is invalid or missing, or lacks a reading, used to drop out of the veto's count, so
  the other years, or the holdout alone when every year was invalid, could read `meets_targets` true; a row without
  a control run was judged too. Now `meets_targets` and `judged_on` are null in those cases and the summary's new
  `missing` names what is lacking (`veto YEAR`, `control`, `holdout`, `targets`). `whole_years` counts every whole
  veto year replayed, invalid ones included. Nothing is stored and no history run changes; the History page shows
  such a row's verdict as a dash (doctor 20261114-12).
- Breaking (`line history`, `line close`, `research history`): the candidates of a line's closing history test are
  its sources whose latest passed research run carries economic evidence, the read-time judgment `research status`
  already applies. A source whose review failed, or whose run shows no real activity, used to be replayed, shown
  with its development readings and judged like any other. It is now left out: not replayed, not a row, not counted
  in `participants` or in the deflated Sharpe's trials, and `line close` no longer requires its segments. Both
  commands name it in the new `without_economic_evidence` with its reasons and no reading; a source that loses its
  evidence after its history runs moves there too. Nothing is stored and no history run changes (doctor
  20261114-13).
- Live (finding 20261114-29, the part about answers of the wrong shape): an answer from Binance with HTTP 200 that
  lacks what Live's own read-only client reads from it (the server time, the instrument list) is now the refusal
  `LIVE_ACCOUNT_RESPONSE`, where the client raised `KeyError` or `TypeError`. A periodic comparison or a held start's
  read that gets such an answer is read again, where the run ended `unresolved` (`observer_failure`) with the node
  stopped and its positions left open. An entry's read is refused under that code and ends the run on the STOP path
  (before: under the code `KeyError`); the brake's read is lost as before. The client still makes each request once.
- Breaking (precheck output): `replay precheck` returns `technical` (populations, the activity and plan checks, the
  order funnel) where it returned `metrics`, which carried annual return, drawdown, Sharpe, win rate and the cost
  slices to the author before the registration. Nothing stored changes; `replay report` and the run reports after
  registration are as before (doctor 20261114-14).
- Breaking (clock callbacks): a callback a source registers with `clock.set_timer_zoned` is guarded like those of
  `set_timer` and `set_time_alert`. When it raises, the failure is recorded (`runtime_failures.jsonl`) and the run
  fails, where the engine used to log one error line and the run passed. In Paper such a timer now counts as a user
  timer, outside the recovery protocol, and in Live its callback no longer runs once the run is stopping, as with
  the other timers. The change gives a new replay image; sources that do not use `set_timer_zoned` are unchanged
  (doctor 20261114-35).
- Live (finding 20261114-25, the part that needs no real-account reading): an entry is no longer sent while
  Binance's positions differ from the native cache's. Each entry's own account read is compared with its instance's
  positions; a first difference reads once more (`entry_reread`), a second refuses the entry
  (`LIVE_CONNECTION_UNVERIFIED`) and the run ends on the STOP path. When Binance holds nothing at all while the cache
  still holds a position of the run (a stop that triggered while the runner was down, a liquidation), the run now
  records `venue_flat`, sends nothing and ends with its slot released, instead of sending closes that can only be
  rejected and ending `unresolved`: at a start again on a flat account, at an entry's second disagreeing read, and
  after two comparisons 30 seconds apart. Confirmed against a local fake exchange only.
- Breaking (order rules): a GTD order whose expiry is not a whole second is refused as `ORDER_RULE` in replay,
  Paper and Live. Nautilus's Binance USD-M client denies such an order before sending it, so a source that passed a
  replay and Paper failed at its first GTD order in Live. A replay's bars are stamped 1 ms before the minute, so
  `self.clock.timestamp_ns() + lifetime` is never a whole second there: every candidate that writes its expiry that
  way is refused on the new replay image and needs a new version that rounds the expiry, for example up with
  `(self.clock.timestamp_ns() + 661 * 10**9 - 1) // 10**9 * 10**9` for 660 s. Runs sealed on earlier images are
  unaffected and still reproduce on their own image. The 600-second minimum and Live's 605 seconds at send time are
  unchanged (doctor 20261114-26).
- Live (finding 20261114-28): a source's own report of an entry the entry gate denied no longer ends the start
  `unresolved`. Authored sources report every denied order from `replay_integrity_findings`; Live now sets aside what
  an instance adds to its findings while it handles the gate's own `OrderDenied` (missing bar, contract not trading,
  clock, membership), so a start after such a denial ends `interrupted`, `rewarming` or `held_flat` and is started
  again as designed. `source_findings` journals every finding as before and counts the set-aside ones in
  `entry_gate_findings`. Other findings and other denials fail the start as before; replay and Paper are unchanged.
- Live, held start (finding 20261114-24): a start that holds around an inherited position now checks, when the hold
  begins and at each 30-second account read, that the stops at Binance cover each side of each contract, and cancels
  the entry orders it inherited. New journal events `held_covered` and `held_uncovered` (positions short of stops,
  entry orders still working, an answer that cannot be judged). The Telegram and Live-page texts no longer say an
  inherited position is protected by its stop before the check; they say what the latest check found, and a position
  with no stop gets its own message. The interruption and restart-limit notices say what the run did (closed nothing,
  cancelled no stop) instead of "open positions keep their exchange stops". A held start still places no stop,
  closes nothing and runs no drawdown brake.
- Live page, held start (finding 20261114-24, the page half): a held run whose latest check found a position without
  its stop, an inherited entry order Binance still holds, or an answer it could not read says so in its status word
  (`Holding, no stop`, `Holding, entry not cancelled`, `Holding, unverified`) in the red of an unresolved run, and a
  missing stop is marked on its own contract: the contract's capsule, a level at the position's entry on its chart,
  the position's line on the phone, and a `Stop check` fact (`BTCUSDT LONG 0.002 · stops 0`). The Runs button and
  tab dot turn red with it. While the run is still cancelling inherited entry orders it reads `Holding, cancelling
  entries` in amber. A hold whose stops are all in place looks as before. The page's long notes (the hold's
  explanation, the stop check's sentence, the events tables' reading notes) are the tooltip of an info icon instead
  of a block of text above the chart or table.
- Breaking (order rules): a GTD order of a type other than LIMIT, STOP_LIMIT or LIMIT_IF_TOUCHED is refused as
  `ORDER_RULE` in replay, Paper and Live: Nautilus's Binance USD-M client sends only those three GTD and denies any
  other. Before, rule 5 raised `AttributeError` on every GTD order but a LIMIT (a source failure, not a refusal), so
  no run with such an order passed. A GTD STOP_LIMIT or LIMIT_IF_TOUCHED exit now goes through rule 5's 600-second
  check and is sent. The change gives a new replay image; runs of sources that send no such order are unchanged
  (doctor 20261114-27).
- Breaking (Live restart rule, finding 20261114-23): a Live runner that ends by its own refusal or failure is no
  longer taken for an interruption and started again. Once armed, every such exit of a run records `unresolved`
  (the final account read after a completed native exit failing or not flat, a start again without its native cache
  or with changed account modes), and the control never restarts a runner that exited with status 1 or 2. A killed
  runner and SIGTERM start again as before. Only a start again whose first account read fails
  (`LIVE_ACCOUNT_UNAVAILABLE`), or shows this clock outside the limits (`LIVE_CLOCK`, the user 2026-11-15: a host
  clock that steps aside comes back by itself), is retried, within the existing four run launches an hour; the
  clock's limits are unchanged, and a first start over them is refused as before.
- Paper: a recovery no longer drops or reuses the position IDs of resting limit entries. The Sandbox now leaves
  position IDs to the execution engine (`use_position_ids=False`, as Live), so a recovered run's new fills cannot
  collide with a cached position of another contract (entry stuck at ACCEPTED, no stop, no re-entry) or of the same
  contract (an earlier position's record overwritten). Paper's position IDs are now `P-…` for every entry; replays are
  unchanged. Takes effect with the next execution image.
- Live's evidence pack records each metrics row its source receives (`metrics`), and `live compare` checks them
  against the archive's rows as a replay streams them: missing, late, differing and Live-only rows per contract, and
  a new difference cause `metrics` after the bar causes. `historical_funding` rows drop `ts_init`, always their
  `ts_event`. Comparison results are `run-comparison@2026-11-15`.
- Breaking (metrics replays): `--metrics` exports by the rule `binance-metrics-visible-v2`, which gives the values
  Binance's public REST shows: the long/short ratios at 4 decimals, each account ratio the quotient of its long and
  short shares rounded to 4 decimals first; open interest and the stamps are unchanged. Every replay that reads
  metrics gets other inputs than under v1, so earlier metrics research does not compare with new runs. Paper and Live
  now serve metrics of the run's contracts, read from that REST at the replay's stamps, where a subscription used to
  stop the run (`METRICS_NOT_SERVED`). A position ratio the archive holds at a tie of the 4th decimal (about 1 row in
  90) may differ from REST by 0.0001.
- Engine: a source may declare `"FUNDING": n` in `WARMUP`. Before `on_start`, `on_historical_funding_rates` receives
  the last n funding settlements at or before its start, the updates a replay streams for them: from the export in a
  replay, from Binance's public funding-rate history in Paper and Live. A source that reads funding no longer waits
  for n settlements (72 hours for nine) at every replay, Paper or Live start. Paper and Live comparisons check the
  received settlements against the market's.
- Paper and Live: a source that reads funding (`on_funding_rate`) and starts on a settlement hour receives that
  hour's settlement after `on_start` when a replay streams it then: one Binance stamped after the hour (some
  milliseconds later, about half of the settlements sampled), and one stamped on the hour unless the source declares
  a funding history or a bar history other than daily bars. A source with a warm-up used to miss it (the live stream
  passed it before the source subscribed); one without got the stream's update, stamped on the hour, whatever it
  declared. Such a start on a whole hour now reads Binance's funding-rate history in its warm-up, declared or not, so
  its `on_start` runs from T + 15 s and a due settlement not published by T + 45 s is `WARMUP_TIMEOUT`.
- Live: an entry refused when the Observer dispatches it (a failed or late account read, changed contract terms, the
  cash floor, the 3-times limit) ends the run on the STOP path, which closes the run's positions, as every other
  refused entry does (`stop_reason` `entry_admission_failed`, a failed run). It used to stop the node at once and
  leave the positions at Binance with their stops (`unresolved`, `observer_failure`).
- Live: a stop with more than ten positions open closes them all. The STOP path sent every close on one tick, the
  native submit rate (10 orders a second) denied those past it, and nothing sent them again: the run ended
  `unresolved` with those positions open. It now submits five closes a tick, and a close the rate denied is submitted
  again; such a denial still marks the run failed.

- Live: the daily comparison container starts only while some run has a day to compare; a host that never traded
  starts none (doctor 20261114-20).
- Live (breaking): the Live page chooses the run as Paper does. The candidate is the version selected in the
  research graph, read at the research ledger's head with Paper's check that its source loads; the contracts
  (default: its last research replay's) and the leverage (default 3) are typed on the page, and their membership is
  derived from the market directory. The upgrade drops the operator source catalog and its `purpose` label:
  `/api/live` no longer returns `sources`, a prepare request takes `candidate` and `symbols` instead of `source_id`,
  and a run's view has no `purpose`. Two read-only reads are new, `/api/live/candidates/<id>/<rev>` and
  `.../evidence/<SYM,SYM>`. Live's real-money checks are unchanged (finding 20261114-20,
  `docs/plans/live-run-choices-20261114.zh.md`).
- Paper: the default contracts of a version (its last research replay's) are read again; the query named a column
  the ledger does not have.
- Host release (breaking): every release installs Live on every host, with no operator step (doctor 20261114-20).
  Each release pairs a Live control with its Web; the first release on a host whose Web has none creates the custody
  root `/var/lib/trade-release/live-root` (0700) and its `account.lock` (0600), both owned by root, and pairs the
  first control once Live is idle. Controls run as root with every capability dropped but `DAC_READ_SEARCH`: they
  read the root-only release state, and Docker gives a non-root user none of the capabilities it adds. A root or
  lock that exists is only checked: another owner or mode, a symbolic link or a missing lock is refused and never
  repaired. Every release now waits for an idle Live on every host (a host with no runs answers idle). The upgrade
  drops the operator declaration `/var/lib/trade-release/live/configuration.json` (`live-deployment-v1`), which is
  no longer read: delete it; the `live-control-v1` snapshots; operator-chosen custody roots (a root kept elsewhere is
  not read: settle and back up its runs first); and the declaration's `sources` catalog, `purpose`, `research_at`
  pin, `universe_file`, `defaults` and `memory`. The run manifest `live-run-4` is unchanged.

## 0.3.1 (2026-11-14)

Fixes the release process that failed the 0.3.0 host upgrade (`docs/plans/doctor/2026-11-14-release-control-skew.zh.md`).
No product or data format changes; only the host's release control.

- Host release: a version moves Web (with its Agent and paired Live control) and the Paper controller together, or
  neither. The Paper controller switches inside the Web release, before the Web candidate warms, so the Web is
  warmed and observed against the Paper controller of its own version; a failure on either side before the Web
  commit rolls back both and marks the version failed, and a crash between the Web and the Paper commit finishes
  the Paper commit on recovery. Before, Web committed first and Paper followed, so a failed Paper switch left Web N
  with Paper N-1 (doctor 20261114-19). The upgrade drops the separate `paper-failed/` marker directory: one
  `failed/<revision>` now covers the version, and a `paper-failed/` entry left on a host is no longer read.
- Deployment (breaking): each version is released by its own control code. The host's tick runs through a fixed
  launcher, `/opt/trade-release/trade-release-tick`, in `/var/lib/trade-release/control/current`; when the admitted
  version differs from the running control's, the tick copies that version's `deploy/*.py` out of its digest-pinned
  service image without running it, checks it imports, switches `current` and ticks once more under it, before
  any release. Before, the control installed by hand released the next version, which failed whenever a version
  changed an interface the control calls (doctor 20261114-16). The upgrade drops the hand-installed control: on a
  host installed earlier, stop `trade-release.timer` before this version is tagged, then once it is admitted check
  out the tag in `/opt/trade-app` and run `sudo sh deploy/remote/install-release.sh control`; the next tick hands
  over ([Release control code](deploy/remote/README.md#release-control-code)).
- Host release: deleting a version's `failed/<revision>` marker retries it; the next tick removes the stopped
  candidate containers of that revision before creating them again. Before, the retained candidate refused the retry
  (doctor 20261114-17).
- Host release: a failed tick is logged as `Release tick failed` and its notice no longer claims Web stayed when Web
  had moved (doctor 20261114-18).

## 0.3.0 (2026-11-14)

A breaking release with no compatibility with 0.2.0: during 0.x a version reads no earlier format (AGENTS.md). The
research ledger keeps schema generation 1, so research continues on it. Live runs 0.2.0 made (manifest `live-run`)
are skipped and stay on disk; Paper runs and their comparison carry over. To upgrade: stop Live (a release switches
only while Live is idle). The hand-installed 0.2.0 control code cannot release this version, and `install-release.sh`
refuses an installed host: stop `trade-release.timer` before the version is admitted, replace
`/opt/trade-release/deploy/*.py` with this version's files as one complete set, then start the timer. If the 0.2.0
control already failed it, first remove its marker under `/var/lib/trade-release/failed/` or `paper-failed/` and
rename the retained failed candidate container (doctor 20261114-16 and -17). It lands the
whole-product slimming audit (`docs/plans/doctor/2026-11-13-whole-product-slimming-audit.zh.md`) and Live trading
several contracts per run.

- Live: an exit (reduce-only order) submitted with order parameters is now refused as `ORDER_RULE` and not sent,
  as in replay and Paper; before, Live sent it without the parameters. The run goes on and the position's stops
  stay (doctor 20261114-09).
- Replay: an export's content hash (`export_content_sha256`, a trial's `export_sha256`) covers only the selected
  contracts' directories, the lifecycle evidence and the membership file. A `replay explore` reads a shared cache
  directory that other selections also fill, so its hash no longer depends on which other contracts were cached
  there, and a repeated identical explore counts as a reproduction. Fresh exports hash as before.
- Paper (breaking): a sealed run's replay comparison is `paper compare` (was `paper reconcile`), the verb Live's
  `live compare` has; its HTTP path is `/api/paper/runs/<id>/compare`, its refusals `PAPER_COMPARE_EMPTY` and
  `PAPER_COMPARE_UNCOVERED`, and Paper's and Live's result file `comparison.json`. "Reconcile" now names only Live's
  account reconciliation. A comparison made before the release is replayed again when asked for.
- Deploy (breaking): during 0.x a version keeps no compatibility with earlier ones. `deploy.images` no longer
  names a runtime built before the replay/execution image split (its combined `sha-<commit>` index); an admitted
  runtime is always read at `exec-sha-<commit>`. Going back to an earlier version's images is no longer supported:
  `--revision` stays only to name the admitted revision the host routes, as Live on the host does.
- Research state (breaking): no `RUNTIME_UNSUPPORTED` gate for a line whose candidates were published under a
  runtime contract this product no longer has a layout for, and `replay report --tables` no longer names a run on such a
  contract. During 0.x a runtime contract change starts a new ledger generation instead of moving old lines
  across contracts (user decision 2026-11-14: no compatibility with earlier versions); records of an earlier
  generation stay where they are. Image moves within the current contract (`runs_behind_image`, `replay reproduce
  --image`) are unchanged, and an image or layout of an unknown contract is still refused `RUNTIME_UNSUPPORTED`.
- Ledger (breaking): no compatibility with services or runs of earlier ledger generations (0.x keeps none). A
  service start no longer checks for a commit verification group left by a pre-gen-1 product, and `ledger init`
  no longer clears one; a service that still has one fails its first commit. The single-run report reads
  `fill_volumes.csv` as a required report: a run without it gets a `FILL_VOLUME_MISSING` limitation instead of an
  empty participation reading. Nothing on disk is deleted or moved.
- Release (breaking): 0.x keeps no compatibility between versions (the user's decision of 2026-11-14). With Live
  installed every release pairs a new control and waits until Live is idle, Web-only ones included; a new control
  no longer takes over running runners, and no Web is served ahead of its control. Live runs under
  `LIVE_ROOT/runs` and Paper runs in an earlier format are no longer read; they stay on disk.
- IDE (breaking): the Live page reads only the control released with it. A source's replay evidence, a gate
  event's contract status and the notification status are required in its answers; the page no longer shows a
  start without evidence as allowed or a missing notification status as unreported. The Paper page takes a running
  run's warm-up end only from its readings' `input_start_ns`, no longer from its journal.
- Paper (breaking): a Paper controller release no longer checks that the candidate can read the checkpoint format
  and journal of unsealed runs an earlier version left; such runs are no longer read and stay on disk, and the
  checkpoint's own format check still refuses to recover them. `paper reconcile` and a replayed `paper start` read
  a run's declared leverage as required: a run declared before leverage was recorded is no longer reconciled at
  the default.
- Paper (breaking): the run listing (`GET /api/paper/runs`) names a run's readings so far `readings` instead of
  `live`, the name its stream's `readings` event already has. The release gate's probe reads the new name, so
  the host's control code must be this version's when it releases this version (see the upgrade note above).
- Command line (breaking): a market day is `--market-day` on every command (was `--at` on `replay explore`,
  `precheck` and `run`, `market`, `paper` and `live compare`, and `--market-at` on `line select`, `line history` and
  `validation registration`); `--at` is only a ledger commit. `source review` takes `--trial-id` (was `--precheck-trial`) and `validation report`
  `--validation` (was `--registration-id`). `ledger export --trial-id`, `paper start --memory` and `paper stop
  --wait-seconds` are gone: an export lists every run, and Paper sizes its runner and waits 60 s on stop.
- Refusals (breaking): one code per condition. A market reference is `head` or a day (`main` is refused); a
  bad or late market day is `MARKET_DAY_UNKNOWN` (was `UNKNOWN_REF` or `MARKET_DAY_INVALID`), a contract the market day
  lacks `UNKNOWN_SYMBOL` (was `NO_TERMS`), a bad contract list `EMPTY_SYMBOLS` (was `IMPORT_SCOPE`), and Paper with
  no current-month member `UNIVERSE_EMPTY`. A profile file without `holds` is no longer read as a research ledger.
- Live: each contract's membership grows month by month as Paper's. The control writes
  `inputs/membership/<YYYY-MM>.json` once a month after the run's market day has begun and the market holds it, and
  the runner denies an entry on a contract outside its membership natively (`entry_outside_membership`; the run goes
  on and the contract only reduces). Until a month's file is there, entries on the run's contracts are denied and
  `membership_stale` (`LIVE_MEMBERSHIP_STALE`) is journalled once.
- Live (breaking): each source in the Live declaration names its own contracts (`symbols`, those of its replay
  evidence, one strategy instance each) instead of one top-level `symbols`; the launch page shows the chosen source's,
  and the comparison replays and reconciles every contract of a run, each against its own commission.
  Before releasing, with no run holding the account, move the declaration's `symbols` into each `sources` row
  (`deploy/remote/README.md`).
- Live (breaking): a 15% drawdown-from-highest-equity brake (wallet plus unrealized, fees and funding counted, read
  over REST every 15 s; a run may set it tighter) replaces the per-run loss limit, and the cash floor is 85% of the
  wallet at the run's first start instead of a declared budget. Before releasing, with no run holding the account, replace
  the Live declaration's `defaults` with `{"duration_seconds": …, "leverage": …}` (`deploy/remote/README.md`).
- Live (breaking): every run needs an API key restricted to the host's IP (`LIVE_KEY_IP_UNRESTRICTED`), timed or
  not, and a run may have no duration. Each entry and comparison bounds the clock: an entry over the limit is denied
  natively and the run goes on. A contract Binance lists as not `TRADING` closes entries (new ones denied natively,
  positions keep their exchange stops) until it trades again. The control reads a running run's key permissions
  hourly and tells the user when they fail.
- Live (breaking): the runner trades several contracts, one instance of the source per contract as in a replay, each
  with its own strategy ID (`LIVE-<run>-<coin>`) and ordering only on its own contract; instances coordinate legs
  through state the source shares between them. Margin settings, terms, status, the 3-times limit, the comparison and
  mark prices are per contract; the brake, cash floor, account modes and entry queue per account. A contract not
  `TRADING` denies entries on it alone; a missing bar on any contract closes entries on all, and the run warms up
  again once flat. `LIVE_SYMBOL_SCOPE` is gone.

## 0.2.0 (2026-11-11)

A breaking release: a new research ledger (schema generation 1) that starts research from zero. The previous ledger
is not upgraded; read it with its matching old checkout (README.md). Everything below lands on a fresh host.

- Ledger: schema generation 1 (fewer tables and fields, `market_day` a `DATE`, readings computed at sealing), its
  public DoltHub copy started anew. `line close` syncs the backup, and `ledger review` reports one that is behind.
- Research windows follow a three-segment rule: a development period by quarters before the line's start, an
  8-quarter holdout run once as one segment, and earlier calendar years as veto years; a line with fewer than 12
  complete quarters is refused (`LINE_HISTORY_SHORT`). The line-close history test and its IDE heatmap report veto,
  holdout and their joint verdict, with the deflated Sharpe ratio.
- Replays run only on images this repository's CI built (any branch; validation still needs a `main` build), each
  stage capped at 16 GiB (`STAGE_MEMORY_LIMIT`). The audit is indexed per strategy, contract and side, and the
  fingerprint streams reports: a busy 3-year pool replay went from about 98 minutes with a 17.5 GiB peak to
  about 20 minutes with a 6.2 GiB peak.
- The market version is a day throughout: refusal codes `MARKET_DAY_*`, `UNIVERSE_EMPTY_AT_DAY`, and `market_day`
  in every JSON output and receipt. `replay report` adds slippage stress; `research status` adds the deflated Sharpe.
- Paper writes to its own `paper` database, never published; `paper resume` re-exports terms at the run's market day.
  `TRADE_PAPER_MEMORY` reaches the Paper controller on the host and the workstation.
- Only a version releases to the author's host: `deploy-ready` admits the commit of the highest version tag from
  `v0.2.0` on, and a merge reaches only the new `main-ready` staging channel (`deploy.images --channel main`).
- Profile files name `holds` and `kind` (`{"name", "holds": "market", "kind": "active", "root"}`); rewrite an old
  `market.json` by hand.

## 0.1.0 (2026-11-11)

The first named version: `main` as of this tag. Native Nautilus replays of single-file strategies in a digest-pinned
runtime image, the Dolt research ledger with its public DoltHub copy, the market directory of Binance public data,
the research IDE with its chat Agent, Paper trading on public data with Sandbox fills, the operator's Live trial,
and automatic release to the author's host.

- `python -m cli.main --version` and the IDE's About show the version.
