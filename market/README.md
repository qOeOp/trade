# Market data

Binance USD-M perpetual market data, from public sources only, in a market directory of plain Parquet
files. A replay cites one market day, the last day of market data it reads; the exporter turns that market day into the
Nautilus Catalogs the runner reads. The tables are on the site's database page
([`docs/rd/design-ledger.zh.mdx`](../docs/rd/design-ledger.zh.mdx), 市场目录); the decisions and measurements they rest on are below.

| Module | Holds |
|---|---|
| `schema.py` | the tables: `instrument` terms (with their classification), 1-minute LAST and MARK `bar`, `funding`, `universe_month`, complete `agg_trade` (and the raw trades `agg_trade_fill` that fill its exchange-level breaks), `metrics` (open interest and long/short ratios) and Binance's own `kline` with its `kline_flow`, `premium_index`, `index_price`, each with its key, time column, file layout and the row rules every file keeps |
| `files.py` | the market directory: its paths, market days, reads, atomic writes and the import lock |
| `sources.py` | data.binance.vision archives (each checked against its `.CHECKSUM`) and listings, public REST klines, funding and exchangeInfo, in the standard library alone (Paper and Live read funding and marks through it) |
| `series.py` | klines as Arrow tables, stitching one series of any interval (monthly, daily, REST), missing intervals, bars derived from minutes |
| `instrument.py` | the terms snapshot of a market day and the engine instrument built from it |
| `universe.py` | the rule `usdt-perp-listed30d-v2`: classification, monthly members, membership paths |
| `store.py` | `import_month` of bars, funding, terms and members (one month's files; after the latest month or just before the earliest), exact scaling |
| `importers.py` | what the importers share: the contracts named, a month's bounds, the import lock around one month (`import_contracts`), one file per contract written in a pool and placed in order (`contract_files`) |
| `history.py` | the reads of the stored one-minute bars (`bar_runs`, `read_series`), and what an export takes from each contract's whole stored history (price grid divisors, first and last bars, where its stored trades halt and stop), one read of each bar month file for all the exported contracts (`contract_history`, `trade_halts`) |
| `export.py` | per-contract Catalogs (one per lifecycle episode): the market reads they take, the export cache and its process pool |
| `tracks.py` | what a replay may stream besides bars, marks, funding and klines (`TRACKS`: quotes, trades, metrics, `kline_flow`, the index klines): the tables each reads; `engine/tracks.py` holds the runner argument that asks for it |
| `writers.py` | the Catalog writers of bars, marks, funding, quotes, trades and metrics, exactly at a contract's price precision |
| `lifecycle.py` | lifecycle manifests (`native-lifecycle-v1`) checked against a market day, their native events written into a Catalog, the native contract names and the episodes a contract's spans of trading split into |
| `notices.py` | a lifecycle manifest built from Binance's official announcements against the stored trades' halts, every clock by fixed rules (`market lifecycle`) |
| `coverage.py` | per-contract coverage facts at a market day (`coverage_facts`, `metrics_facts`, `diagnose_coverage`) |
| `read.py` | BTC and equal-weight daily returns of the universe members the directory holds, for the report (`daily_returns`); one contract's stored bars and funding at a market day for source reviewers (`stored_bars`); a market day's universe months and latest complete day (`freshness`) |
| `quotes.py` | best bid/ask inferred from the stored aggTrades under `RULE` when an export writes quotes (`states`), and the checks it applies (`derive`) |
| `aggtrades.py` | complete source aggTrades: bounded ZIP/CSV ingestion, exact integers at the trade scale, the days of a contract month and the breaks they accept |
| `tradeimport.py` | `import_month` of complete aggTrades: one file per contract month, several contracts of a month written at once, a day's break filled (`gapfill.py`) before its month is written |
| `gapfill.py` | a day's exchange-level aggTrades break filled from its raw trades archive (`day_fill`): the break's range, the fill rows, the coverage and quote identity checks |
| `klines.py`, `kline_flow.py` | Binance's own klines of the longer intervals, checked against the stored minutes; the trades, quote volume and taker buys it gives with each |
| `metrics.py` | open interest and three long/short ratios from the daily `metrics` archives, exact decimals, the days of a month not yet held appended per contract; the same rows from public REST for the last 30 days (`rest_metrics`) |
| `index_klines.py` | the closes of Binance's 5-minute premium index and index price klines, by contract month, from the monthly and daily archives, then REST |
| `follow.py` | unattended upkeep (`market follow`): what the configured range lacks on disk (bars, metrics, complete aggTrades by closed month), each imported by its existing importer once Binance publishes it, and each refusal sorted into retry, stop one kind or contract, skip a broken month, or stop |
| `archives.py` | the archive cache `market follow` downloads into: each archive whose data the market holds and no later import reads is dropped (`evict`) |

## The market directory

The market is a directory of plain Parquet files (`market/files.py`): financial data only. Its layout is on the
site's database page ([`docs/rd/design-ledger.zh.mdx`](../docs/rd/design-ledger.zh.mdx), 市场目录).

`market init --name <name> --kind active|isolated|temporary --root <directory>` makes an empty one and its profile
(`holds: market`, `kind: <kind>`, `root`) in the profile directory; an active market lies outside the checkout and
temporary directories, and making one needs the user's authority. Commands without `--market` use the active
market profile. What each deployment keeps, its contracts and first months, is its own configuration
(`market follow`), not a fact of the directory.

Every file is written beside its place, every row checked, and renamed into it; if another hand changed the file
since the import read it, the import is `CONCURRENT_IMPORT`. One import changing several files places them in the order
funding, terms, universe, bars, so a crash can only hold the market day back.
A rule (the trade codec, the quote rule, the universe rule) is a constant in the code: changing one means deleting the
derived files and importing them again, never mixing two rules in a table.

A **market day**, written YYYY-MM-DD, names the market data through that day. At market day D a table reads its
rows before the end of D, the universe its months through that of D + 1 (a month's members depend only on the days before it, so a month's eve covers its first day), and the terms observed before the end of D + 1 (a day's
data is imported the next day and its terms observed then). With no market day named, the latest is the earliest of the last
complete days of the bars, the followed metrics, the premium index and the index price. A month's last day
waits for the next month's members, so that market day's membership never changes. A market day after that is `MARKET_DAY_UNRESOLVED`. A contract counts as followed when it holds a metrics file in the table's newest month or the one before it, whatever
imported it, and has a LAST bar with volume after its last metrics day once the bars are more than `sources.SETTLE_DAYS` past it (a delisted contract's metrics end with its trades, while Binance goes on giving its minutes without volume); `market follow` keeps each such contract current, so a manual `market import-metrics` of another contract
holds the latest day back only until the follower's next round. Each of the last two holds it back for the days a contract it is kept for (a member of their month, or one with klines in it) lacks while still trading, for at most `SETTLE_DAYS`; a contract listed but no member is known by its klines, so while their import fails it is not waited for, and a replay trading it is refused (`PREMIUM_INDEX_MISSING`, `INDEX_PRICE_MISSING`). A late metrics day or late-imported aggTrades month changes what a pinned D reads, and `REPRODUCTION_MISMATCH`
shows it: the same inputs give the same rows, and any difference is visible rather than silently kept apart. That fingerprint
covers what a replay reads (`registration.export_fingerprint`): the data files' bytes, a receipt's assumed fees and
episodes and the membership in the window, not the market day, the terms' observation time or a receipt's wording; the
export cache key is under [Decisions and measurements](#decisions-and-measurements).

On this deployment the active market is `$TRADE_DATA/market`, a host directory compose mounts read-write into
market-import, its only writer, and read-only into paper and ide; the host's command line reads it directly
(`deploy/README.md`). The directory has no copy: its code fetches and rebuilds it, and terms are observed
anew. `deploy/README.md` has what
that costs.

- **Universe** (`usdt-perp-listed30d-v2`): USDT perpetuals of coins; index contracts
  (`underlyingType` INDEX, or by name once exchangeInfo has dropped them: ALL, BLUEBIRD, BTCDOM,
  DEFI, DOTECO, FOOTBALL), other contract types (TRADIFI perpetuals, delivery), non-coin underlyings and
  the stablecoin bases USDC, FDUSD, TUSD, USDP, DAI, BUSD are excluded with their reason. A contract
  is a member of month M when it traded (a LAST minute with volume) on the day before M and its
  unbroken run of trading days up to that day is at least 30 days. Not ranked, no top N; a contract
  delisted later stays in the months it qualified for. The first imported month has no members (no
  history before it is held). A contract is classified by its earliest stored observation: later
  terms rows (a delisting contract reported SETTLING without a contract type) are recorded and never
  reclassify it. A symbol Binance gives to another contract, one whose `onboardDate` is after that
  observation, is classified anew from the month it lists in (`universe.contract_in_month`); a month the two
  contracts share is imported only when both are eligible, and a month that is not imported has no member of that symbol. A premarket contract stays excluded when it graduates.
  The months before a non-coin's `onboardDate` (an equity with a coin's old symbol) are an earlier contract's,
  classified by name and imported where it has LAST minutes; replays of its bars use terms `inferred` from them
  (below).
  A change to what the rule admits raises its name, and only with a new version line: a directory's stored members
  keep the name they were computed under, and a deployment's cutover builds a directory of another rule anew
  (`deploy/generation.py`). v2 (0.6.0) took the earlier contracts of reused symbols and classifies each month by
  the contract that traded then (#3505, #3977).
- **Bars.** Only 1-minute LAST and MARK of eligible contracts; prices are integers x 10^8, volumes
  x 10^4 (`series.PRICE_SCALE`, `series.VOLUME_SCALE`). A strategy's longer periods come from Binance's own klines (below).
- **Binance's own klines.** LAST klines of 3m to 1d (`kline`, one file per contract month holding every interval
  imported for it, `market.klines`), as Binance gives them and as Paper and Live receive them; the export writes them as
  the declared histories (docs/plans/venue-klines-20261208.zh.md). `market import-klines --month
  YYYY-MM --intervals 15m 1h ...` imports a month's klines of the named intervals through each contract's stored
  minutes, from the same sources as the minutes. Each kline whose bucket holds every minute must have the open, high,
  low and close those minutes give; an archive kline that does not is public REST's, which Paper's and Live's
  warm-up reads (#5095: on incident days the longer archives hold the placeholders too, and REST's kline is sometimes
  built from part of the trades its own minutes hold; the import counts those as `unlike_minutes`), and
  `SOURCE_CONFLICT` when REST holds none. On incident days a stored kline can hold less volume than its
  minutes, over half of them with equal prices (#6231: 7,748 of 135 million klines over 1% short, all on 13 days from
  2020-01 to 2025-01; on every other day at most 0.31%). It is stored as given; the import counts it and coverage lists its day
  (`volume_short`), and a replay names those it reads in its limitations. `market follow` keeps 15m to 1d without being asked and every other interval once held.
- **Trades and taker buys of each kline** (`kline_flow.py`, docs/plans/kline-taker-flow-20261224.zh.md): the trade
  count, quote volume, and base and quote volume of the taker buys Binance gives with a stored kline, taken only from a
  source row that is that kline and holds no more taker buys than volume: the archives', then public REST's. A minute's
  are not stored. `market import-klines` writes them after the klines; a kline no source gives so stays without
  (`flow.refused`), itself untouched. `market follow` fills what stored klines lack at
  the end of each round, newest month first, for at most an hour. It moves no market day.
- **Sources, stitched invisibly.** Monthly and daily archives, then public REST for what no archive holds yet.
  A minute two sources both hold must agree on every field, except a minute the monthly and daily archives
  hold differently: it is public REST's when REST gives one of the two rows (`SOURCE_CONFLICT` when it gives
  neither or cannot answer). Minutes no source holds stay missing and are reported. A placeholder minute is public
  REST's too: a minute at which at least a fifth of the month's liquid contracts (flat in under 1% of their
  minutes) hold a flat zero-volume LAST row in the archives is an exchange incident's, and each contract flat there
  takes REST's row, whatever the archives agree on (#5096), as does every contract at the minute before and after a
  run of them, which the archives hold with part of its trades (#5095); a contract REST no longer knows keeps the
  archive's, counted in `placeholders_unsettled` (#5132). The cross-section is the 24 reference contracts eligible in the
  month (`series.REFERENCE`, the USDT perpetuals Binance listed first), whichever ones the import takes, and a minute
  fewer than 10 liquid contracts hold has no placeholder (#5131): a `--symbols` import stores what an import of every
  contract does, and for that it downloads the reference contracts' LAST minute archives of the month besides its
  own; its cross-section is whole once their archives of those days are out. On the months measured (#5874) they
  find the placeholder minutes every eligible contract finds.
- **Terms.** exchangeInfo's filters verbatim with the classification, a new row when they change, and nothing
  else. A coin exchangeInfo no longer lists (it left before its first import, or an equity took its symbol) trades on
  `inferred` increments computed at use from its first stored month of LAST minutes: the most decimals any price and
  volume needs (`instrument.inferred`; a later month could reflect a tick change, and a backfill of
  earlier months recomputes them). Its universe months count it from its minutes, and `universe_members_have_terms`
  accepts a member with stored terms or LAST minutes on a member month's eve. `max_quantity` is
  `LOT_SIZE`'s cap (limit orders), `max_market_quantity` `MARKET_LOT_SIZE`'s (market orders; the order rules hold
  every market-type order to it, entries and reduce-only exits). A nullable column a file predates reads as null, so rows observed before
  `max_market_quantity` existed hold no cap.

## Complete aggTrades

`agg_trade` retains the official seven USD-M aggTrade fields plus the archive's `symbol`, including
events which did not change a quote. Its primary key is `(symbol, transact_time, agg_trade_id)`;
there are no secondary indexes or derived columns. `price` and `quantity` are signed int64s exactly
multiplied by 100,000,000 (`schema.TRADE_SCALE`, which the quotes inferred from them keep) under
`binance-aggtrades-int64-scale8-v1`, independently of the bar scales.
Every value must fit exactly: loss of precision or integer overflow refuses the entire
month (`SCALE_LOSS`), with no rounding or alternative encoding.

```bash
uv run --frozen python -m cli.main market import-trades --month 2025-10 --symbols BTCUSDT ETHUSDT SOLUSDT
```

Each named contract month is one file, of a month that has ended (`MONTH_INVALID` otherwise). The call holds the
market directory's lock while the contracts are written several at once, a worker process each: as many as the
process has CPUs and its container's memory holds at 0.5 GiB a worker. A refused contract leaves the
others' files in place, and the refusal names them. It streams each checksum-verified daily ZIP/CSV with bounded
download and write buffers.
The eve is validated for source continuity and the same complete-field/codec checks, but is not inserted.
Missing, duplicate or non-contiguous
agg IDs, within a batch or across batches/days/eve, remain `SEQUENCE_GAP`, except that an ID Binance repeats
for a distinct later trade (a later time and raw trade IDs after the previous row's) is imported as both
rows, which the primary key already tells apart, except that a row equal in every field to the row before it is
dropped (Binance published ETHUSDT and SOLUSDT 2022-09-11 with every row twice), and except a break Binance's raw trades archive of that day fills
(`market/gapfill.py`, `market/tradeimport.py`, below). The first published day may start without an eve only when no earlier stored
complete trades exist. Current months stop at the last closed UTC day and cannot later be extended;
any stored row in the contract month is `MONTH_EXISTS`.

Binance's aggTrades archives break their id sequence on a few days, and no new download mends them (BTCUSDT and
ETHUSDT 2020-04, 2021-02, 2021-05, 2022-09; SOLUSDT the last three). At such a day the import fetches the day's raw
`trades` archive (checksum-verified) and fills the break from it. The break's range is set by the data: from the
break, the neighbouring aggregates whose trade-ID chain is broken (`first_trade_id` not the previous `last_trade_id`
plus one), between the last trade ID of the intact aggregate before them and the first of the intact one after. The
fill rows are the raw trades in that range no aggregate covers and, on such a day, those between any other two
neighbouring aggregates whose trade IDs leave room (Binance also omits trades without breaking the aggregate ids:
BTCUSDT 2021-02-24); a day without a break is not compared with the raw archive, so such omissions on it stay
unseen. No aggregate is made up (Binance aggregates by taker
order, which the raw trades do not carry). They are stored in `agg_trade_fill` (symbol, transact_time, trade_id,
price, quantity, is_buyer_maker; one file per contract and month, placed before the month's `agg_trade` file), and
`agg_trade` keeps the archive's rows. The fill is accepted only when both checks pass, else the month stays
`SEQUENCE_GAP` as before, the message naming the check: the longest run of consecutive trade IDs the raw archive
lacks inside the breaks' ranges is no longer than the longest it lacks elsewhere that day (none elsewhere admits none inside),
and the quotes inferred from the aggregates with the fill rows in their trade-ID place, less the single-trade
aggregates whose trade the raw archive lacks, equal those inferred from the raw trades alone over the whole day,
bid and ask change by change (the import result counts the timestamps that differ). A break against the day before,
or a run of chain-broken aggregates reaching the day's first or last aggregate, is not filled. Every accepted break
has fill rows between its two aggregates, and every fill row lies between two aggregates, inside none, on a day with a break; a read
refuses a day that breaks either. A filled month appears at every later market day, those of sealed runs included
(a market day filters rows by time, not by when they were imported), and warms the next month's quote inference
through its last day: a run whose window touches the filled month or the month after it may not reproduce.

A quote-execution export infers its quotes from this table (Quotes, below); it exports the rows themselves only on
request (`--trade-ticks`), one TradeTick per stored row and per fill row (its trade ID `t` and the raw trade ID, in
its trade-ID place); a bars export without that flag does not read it.
The independent review of its fields and encoding is in
[the phase-one record](../docs/plans/aggtrades-source-import.zh.md).

## Open interest and long/short ratios

`metrics` holds the daily `metrics` archives of Binance USD-M (data.binance.vision, published a day
late, one row every five minutes): `sum_open_interest` (a base-asset quantity) and the three ratios
`count_toptrader_long_short_ratio` (top traders' accounts), `sum_toptrader_long_short_ratio` (top traders'
positions) and `count_long_short_ratio` (all accounts), keyed by the archive's `create_time` and named as
the archive names them. Values are exact `decimal128(38,16)`. A ratio of more decimals (17, in about one contract-month
in thirteen of 2022-03 and 2023-01) is rounded half-up to 16: a strategy sees ratios at 4 decimals. A ratio the archive leaves empty (whole days in 2022) is
NULL. The archive's taker volume ratio is a trade aggregate (exact from `agg_trade` where trades are
imported) and its open interest value is open interest times an exchange price snapshot; neither is stored.

The import stores `create_time` as given. Binance has labelled a row with the end of its five minutes, as REST does (all
archives published since 2026-11-16 and nearly all older ones, which it rewrote by 2026-12-22), and with their start (files
imported before that rewrite, and a few still); the values are the same (#6272, binance/binance-public-data#491). One rule
serves both: a replay hands a row over 10 minutes after its label ([engine](../engine/README.md)).

```bash
uv run --frozen python -m cli.main market import-metrics --month 2025-10 --symbols BTCUSDT ETHUSDT SOLUSDT
```

Each call adds, for each contract (default: the month's universe members), the days of the month the file does not
hold, through the last closed UTC day, keeping the stored rows as they are (`MONTH_EXISTS` once every closed day is
held). The archive carries no sequence to check across an interruption, so a month may be completed by later calls. A
day closed within `SETTLE_DAYS` (3) without a usable archive holds the contract's later days back, `ARCHIVE_NOT_PUBLISHED` when
nothing lands; older than that it is a hole, listed in `unpublished`, the later days land and it still fills in if the
archive appears. Rows come unsorted; identical repeats of one `create_time` (every row of BTCUSDT from 2020-09 to at least 2021-05)
are merged and counted (`repeated_rows`). A row that cannot be used is left out alone (`dropped_rows`): different ones of one
`create_time`, a time off the five-minute grid of its day, a number the column cannot hold, and a row without open interest,
empty or 0: REST gives no row there (seven of seven in 2026-12), so Paper and Live see none. An export leaves out the 0 rows that
files imported before hold; `market coverage` counts them. An archive that is not its
checksum's, not metrics or without a usable row counts as absent. `market coverage` reports per contract each month's rows
and empty ratios, the five-minute rows the stored days lack and the days it does not hold. The decision and field review are in
[the plan](../docs/plans/binance-open-interest-input.zh.md).

`market follow` keeps them current unattended (Import and freshness, below).

## Premium index and index price

`premium_index` holds the close of each of Binance's 5-minute premium index klines, an integer × 10^8 of either sign (the most
decimals Binance has given), for every contract month the stored klines hold and every universe member (a replay may trade a contract in a month it was
no member). Only `market follow` imports it
(`market/index_klines.py`): a contract month from its monthly archive, the days that lacks (whole ones, 1,653
contract-days of 2020-02 to 2026-11) from the daily archives, and one no archive has a day after its own should be out from public REST, whose
values are the archives' (17,465 rows compared). A row Binance took no sample for (`count` 0, about 0.3 %: an outage, a
suspension, after a delisting) repeats the last value: it is dropped, and nothing is filled in. A row with a number that is none
is dropped alone; an archive that is not its checksum's counts as absent.

A day no source gives any row of holds the contract's later days back for `SETTLE_DAYS` while its bars show trades, so that a market day never reads a hole
that fills in later; then it is a hole. Of several missing days in a row the wait counts from the first: a later one that comes
within its own `SETTLE_DAYS` still fills in. A member's month nobody has anything of, while others hold rows of it, is a file without rows; no
file means not imported. `index_price` holds the closes of the 5-minute index price klines, which Binance computes from spot exchanges' prices, in the same
way, except that a close not above 0 is no number. The measurements and the decision are in [the plan](../docs/plans/premium-index-20261224.zh.md).

## Quotes

Binance no longer publishes best bid/ask archives (bookTicker ended in 2024-04), and the native backtest's
liquidation reads cached quotes only. A quote-execution export therefore writes best bid/ask **inferred** from the
stored complete `aggTrades` (the market stores no quotes: they are computed at use) under one declared rule, `quotes.RULE` (`binance-aggtrades-bbo-v3`, which reads a day's fill rows in their
trade-ID place among its aggregates): the rule
reads a trade whose buyer is the maker as a sell into the best bid and takes its price as the inferred
bid, and a buyer-taker trade as a lift of the best ask; each side is carried forward until it trades
again; a stale side that crosses the
fresh one is pushed one price increment off it. Every state
change is exported: thinning to each second's extremes was measured to move a liquidation to the second's
adverse extreme up to a second late (2025-10-01: 84 USDT worse, 0.9 s later), so there is no thinned form.
About 0.9M states a day for BTCUSDT. Sizes are not
observable; the exporter fills the instrument's `max_quantity` ("no depth modeled"), and refuses a quote of a
contract without one (inferred terms) `QUOTE_SIZE_UNKNOWN` rather than assume a size. This is a
declared approximate quote model: between two trades a side's true quote may have moved, and the error is
two-sided (a stale side can sit inside the true spread). It is an inference, not an observation: the latest
trade price need not be the best bid or ask an API order could have hit at that instant. Binance USD-M RPI
(retail price improvement) fills enter aggTrades without a tag, while RPI orders are absent from the API
order book and bookTicker and cannot be matched by API orders (Binance FAQ, published 2025-11-17); which
contracts and archive months this touches cannot be read from the archives and stays unknown.

`quotes.states` infers a contract's quotes for an export window month by month, each month from its first day on, the
day before the month carrying the inference into it when the market holds that day's aggTrades (else the month
starts cold), so a window that starts inside a month reads the month from its start; a month without an `agg_trade`
file exports no quotes. A stale side that crosses is pushed one increment off the fresh side, each day's
own (`quotes.increment`), since a contract's tick changes over its history (BTCUSDT 0.01 to 0.10): of the increment
of the terms at the market day and its tenths, hundredths and so on, the coarsest that all but a tenth of the day's
prices sit on, then the greatest common divisor of it and those prices. The tenth leaves out fills off the book's
grid: orders resting from before a change and prints off any grid. The `agg_trade_id` sequence must be contiguous
within the day and continue the day before
(`SEQUENCE_GAP`; an ID Binance repeats for a distinct later trade, one whose raw trade IDs follow the
previous trade's, is a trade of its own and feeds the inference; a break is accepted only where the day's fill rows
lie between its two aggregates, and they feed the inference in their trade-ID place), and times must not go backwards. A contract
with sparse trades may carry old inferred sides; trade gaps and activity are diagnostics, not an admission
threshold. Validate suitability for each contract,
period and intended liquidation use against observed BBO and matched native replay evidence;
report missing evidence without automatically dropping contracts or shortening the window. See
research-start's [`quotes.md`](../.agents/skills/research-start/references/quotes.md) for the boundary. `market coverage` gives each contract's
quote months: those of its stored aggTrades, and the parts of the interval no file covers.
The historical four-day probe reported inferred BTCUSDT mid deviations within 0.7 bps at p99;
its original reference files and contemporary hashes were not found. The subsequent
[twelve month-start native liquidation comparisons](../docs/plans/monthly-quote-liquidation-validation.zh.md)
completed as engineering runs, not full suitability acceptance: the May reference has a confirmed
collection disconnect, inferred T and observed E differ in time semantics, and historical byte identity
remains unverified. Neither result establishes complete reference continuity or other-contract suitability.

The [October/November 2025 post-hoc readings check](../docs/plans/quote-readings-posthoc-202510-11.zh.md)
recomputed 61 days and matched all 93,261,348 stored quote states at one fixed market day.
It does not close the observed-BBO,
liquidation-suitability or durable archive-retention gaps described in that record.

## Import and freshness

```bash
uv run --frozen python -m cli.main market import --month 2026-09 [--symbols BTCUSDT ...]
```

`market import --month` adds one UTC month (the current month through the last closed day), holding the market
directory's lock (an fcntl lock on `lock`, or in `TRADE_LOCKS` when set; a second import is `CONCURRENT_IMPORT`): the stitched bars and funding,
changed terms, and the universe of that month. Months extend at either end: the latest month completed, the month after
it, or the month just before the earliest (a backfill); any other month is `MONTH_INVALID`. A month's 30-day look-back
lies before it, so only the imported month's universe is computed; a month that already has members must give the
stored ones (`UNIVERSE_CHANGED`). A complete month is `MONTH_EXISTS`. On a month's first day, once the month before is complete, an
import (`market follow` too) writes its members alone: until then paper start refuses `UNIVERSE_NOT_COVERING_WINDOW`.

A backfill adds only the month's files. The month must hold no bar row of any contract yet (`MONTH_EXISTS`); funding rows
in it are what a crashed backfill left and must equal the rows it computes (`MONTH_EXISTS` otherwise);
it becomes the first month. A stored month whose look-back it completes (the month after a 31-day backfill) gets its
members now (`universe_filled` in the result) if it had none for want of history, and otherwise must give the stored
ones. Imported back month by month, the directory ends with the rows a forward import from that month gives; only the
terms' observation times differ. A replay moved to a later market day gets longer kline histories (the export reads them from a
contract's first stored kline). aggTrades (`market import-trades`) are imported per contract and month in any
order, but a replay of an earlier month needs its bars and members, so backfill the bars first.

The current month imported again is stitched whole: its stored part is reread from the sources and
compared with the stored rows (bars field by field, funding settlement by settlement), any difference
is `MONTH_EXISTS`, and the month's file is written again with the tail added. Placeholder settlement depends on the
minutes the tail adds (#5122): a LAST minute at a placeholder of the month now, or the minute on either side of one,
takes the reread row public REST gave (`restated` in the contract's log line), as an import of the whole month at once
stores it. One only an earlier import's placeholders settled (those an import through any stored day
finds, `series.placeholders_through`) stays as stored, REST's row, never the archive's placeholder again. Any other
difference is `MONTH_EXISTS`, among them an archive row where REST answers nothing (a delisted contract) and one with
trades at a minute REST settled as a placeholder's neighbour that the added days make a placeholder itself. A stored kline over a restated minute follows: one stored as the archive gives it
that public REST settles now (`check`) is replaced by REST's on the next `market import-klines`; any other
difference from a stored kline is `MONTH_EXISTS`. The data tests run once, before the bars
take their place (`files.data_tests`); a failure is `DATA_TESTS_FAILED` naming the tests.

Two sources' rows of one minute must agree at the stored scale (`1.50` and `1.5` agree). Funding is
one settlement per slot: a funding time belongs to its nearest whole UTC hour (Binance settles at most
hourly, with milliseconds of jitter), two sources in one slot must give one rate (the earlier source's
time is kept), and one source with two settlements in a slot is `SOURCE_SHAPE`. `market coverage` reports each contract's
settlement spacing in the interval (runs of equal spacing between settlements, a new run is a spacing
change) and the settlements missing inside a run, instead of the settlement times (`market bars` lists them). An archive row outside
its own month or day, or off the minute grid, is `SOURCE_SHAPE` before anything is trimmed. Archives are working copies under `--cache-root`.

`--symbols` narrows the contracts an import computes the universe over and reads, so a universe member
(`--universe pool`, `universe_rule`) is a contract this deployment chose to import that meets the rule, not
every listed contract that does.

### Unattended upkeep

`market follow --bars-from 2020-01 --symbols BTCUSDT ETHUSDT SOLUSDT --metrics-from 2021-12-01
--trades-from 2020-01` keeps the configured range current until stopped, through the
imports above and nothing else. Without `--symbols` it keeps bars only. With `--scope-file` the range is the one
that file holds once it exists (the MCP service's `market_follow` writes it), read again every 30 s between rounds, a
change starting a round at once; without `--bars-from` it waits for the file, its status saying so and healthy, and a
malformed file keeps the last range and is unhealthy. Each round's status names its range (`scope`). Each round, in
this order:
- **bars:** the `--bar-symbols` contracts (default every eligible one) from `--bars-from` through the last closed UTC
  day: month by month forward from an empty directory or the latest month, and back to `--bars-from` first when the
  directory starts later. The last closed day is imported only once its daily klines archive is out for every contract
  that has the day before's (or 3 days after it closed), so a finished month never ends on REST minutes alone. A month
  missing between stored ones is `MONTH_INVALID`, which stops the bars. On a month's first day, once the month before
  is complete, the round writes the new month's members alone;
- **klines:** every bar month, oldest first, each contract's intervals due: 15m to 1d and every other interval held
  anywhere, through its stored minutes as the round began. An interval whose import of a contract's month would be refused again (a
  source conflict, a stored kline the sources now contradict) is skipped for that month until the process restarts;
  the contract's other intervals are still imported;
- **metrics:** the named contracts' days from `--metrics-from` still missing, and those of every other followed
  contract (above) from the day after its last, so another import never pins the latest day. With `--metrics-pool`,
  also each member of the newest stored month that is neither named nor followed yet, from that month's first day;
  its earlier months are the last step's. A day closed more than `SETTLE_DAYS` (3)
  ago with no archive is not asked for again until the process restarts (`unpublished` in the status);
- **the premium index and the index price of the newest month** (and of the one before in the first days of a month): the closed days its contracts lack, before the
  aggTrades, since they hold the newest day back;
- **aggTrades:** the named contracts' closed months after their latest (from `--trades-from` for a contract with
  none), oldest first, the contracts due that month in one call, once every daily archive of it (and its eve) is out,
  downloaded into the cache outside the import lock. A month closed 40 days ago and still not out, or one whose next
  closed month is wholly out, is passed over (`skipped`) and stays a hole;
- **holes, in a month's first round:** each month between the first month and a contract's latest aggTrades
  that it does not hold, when its archives are new to the cache or Binance republished one, and only if
  reading them through outside the import lock finds no gap;
- **the archive cache, after each import and each round:** each archive whose data the market now holds and no later import reads is
  dropped with its `.CHECKSUM`: a held metrics day; an aggTrades day of a held month (its last day once the month
  after is held too, since that import reads it as the eve); bar, mark and funding archives of a month the bars hold
  through its end once the month after has begun. A hole's archives and its eve stay for its retry;
- **what stored klines lack in `kline_flow`**, then **the metrics pool's history**, then **the premium index and the index price of every earlier
  month**, each newest month first and for at most an hour a round, the rest left (`left`) as waiting to the next. The history (`--metrics-pool` with
  `--metrics-from`) is every earlier month's universe members from that day: archives are downloaded side by side
  before the import takes the lock (which asks once more for a day that had none) and dropped once read. A member's month without a usable
  archive, while another contract holds rows of it, is stored as a metrics file without
  rows, by any import. A replay runs through it and counts the days without rows in its limitations; a month with no
  file was not imported and refuses it (`METRICS_MISSING`).
- One contract's missing metrics hold the market's newest day back for `SETTLE_DAYS`. A day no contract has a usable
  archive of, or of any later day, stays missing (`lagging`) and the newest day stays before it: the cause is then Binance's
  format or this import.

It writes a status file (default `market-import/status.json` under the temporary directory), marked running
at the start of a round, and prints the same status as one JSON line. The first round starts 5 minutes
after start. A round comes an hour later while anything waits for an archive; otherwise it runs daily at
00:30 UTC. Each round runs in a process of its own that exits with it, so the memory a round used goes back to the
host while the command waits for the next one.

Refusals are sorted by what fixes them:
- **Next round:** an archive not out yet, a lock another import holds, a concurrent writer, an
  unreadable directory, an empty market, the network, a checksum out of step.
- **Skip the month:** an aggTrades sequence gap inside an aggTrades month that the raw trades archive does not
  fill, once the month has been downloaded again; the next month is imported. A gap on the eve stops the contract's kind instead.
- **Until the process restarts:** any refusal of bars stops bars; other content refusals and uncoded errors stop the
  contract's kind; a refusal about the whole directory stops everything.

Anything still missing `LAG_DAYS` (3) days after it closed is `lagging` and polled daily, except bars, whose import
waits for the newest closed day's archives however far behind it is, and the premium index and the index price, which are
filled for an hour a round: these are polled hourly. An index series lags by the first day no contract holds.
`market.health.check()` is the healthcheck: unhealthy while anything is stopped, lagging or unknown, or while
the status is older than 26 hours; skipped months are not.

## Export

The replay entry exports the pinned market day for the replay window: per contract a receipt
`export.json` (format `market-coverage-v1`, the coverage facts, terms source and approximation, and
the pieces) and one Catalog per piece with the stored 1-minute LAST bars, one MARK price update per
1-minute MARK bar, funding updates, Binance's own LAST klines of every interval the market holds that close by the
window's end (`{id}-{P}-LAST-EXTERNAL`: the warm-up histories, and the window's klines a replay streams for the periods a strategy declares; not counted), and the piece's lifecycle
events. Without a lifecycle the one piece is the contract
itself (`SYMBOL-PERP.BINANCE`, Catalog in the contract directory); with a lifecycle bundle each
episode is piece n (`SYMBOL-E<n>-PERP.BINANCE`, Catalog in `episode-<n>/`), holding only the minutes
complete inside it; a span of trading of a listed contract that its bundle leaves out (`notices.notice_episodes`: no notice gives its start or end) is piece n too, with a derived episode from its first traded minute up to its stop (`lifecycle.listed_spans`, from the same `history.trade_halts` that numbered the spans). A contract no bundle lists whose last traded minute (LAST volume above zero) of everything stored
through the market day closes before the window's end and at least 7 days before the market day's end stops there
(`history.trade_halts`, docs/rd W.3.2.2): its one piece stays the contract and carries a derived episode
(`lifecycle.derived_episode`: one InstrumentStatus CLOSE at that close, no price, `start_ns` 0, no `sources`), and
nothing after the stop is exported. The stops depend on data after the window, so the export cache key holds the whole
bar months after it through the market day too, and only a contract not in the cache has its stop derived. Of the month
the market day falls inside it holds nothing when the window ends before it: each day's import writes that file again
and refuses to change a row it held. Two stored trades at least 7 days apart (`history.trade_halts`; missing minutes
count as untraded) end one span of trading and start the next (`lifecycle.trading_spans`). A window that meets several
spans exports them as numbered pieces (`SYMBOL-E<n>-PERP.BINANCE`), each but the last ending with a derived CLOSE, each
starting its klines with its own span; a window that meets one keeps the contract's name. After such a halt
entries wait for the next UTC month (`engine.load.episode_membership`). `market bars` and the replay a Paper or Live
run is compared with (`split_halts=False`) keep stored bars unsplit, as the run traded them. A non-ASCII coin keeps its name in the native ID, as in Paper and Live (`engine.config.instrument_id`). MARK updates are
written at the precision their prices need (Binance mark prices carry 8 decimals). LAST bar and kline volumes are
written at the instrument's size precision, rounded half up: Nautilus's matching engine skips every bar whose
volume precision differs from its instrument's, so a contract whose history traded finer than today's size step (ICPUSDT's
first episode, to June 2022) could never fill (#5613).

Input preparation follows the declared execution environment: bars infers no quotes; quotes infers
best bid/ask from the stored aggTrades (Quotes, above). Every file actually exported still
enters the same content fingerprint. Reproduction judges by results: the reports' fingerprint must
equal the recorded one, whatever the export's hash is now, and a match lets the run count those
inputs as its own too.

Every replay trades on the latest terms observed at its market day (`historical_terms:
CURRENT_SNAPSHOT_APPROXIMATION` in the receipt). When that observation is later than the replay
window's end (a market imported after the fact), the runner adds the limitation
`CURRENT_SNAPSHOT_APPROXIMATION: <symbol> trades on terms observed at <time> (observed_at <ms>)` to
the run's summary, and so to its reports. `market coverage` returns that terms row per contract
(`terms`: observation time, source, price and size increments, quantity, notional and price limits).
The data test `universe_members_have_terms` checks only that every member has terms at the market day
(the user's decision); a live month-by-month import observes the terms during the month and so meets
the stricter form as well.

## Reading prices

`market bars --symbol S [--price-type LAST|MARK] [--timeframe 1m|1d] --start T --end T [--market-day C]
[--limit N | --output FILE]` gives a source reviewer the prices a replay of market day C reads, without a
trial or an exposure: the stored 1-minute LAST or MARK bars, or Binance's own LAST klines of a longer interval (on its grid only), and the funding settlements of the interval, each bar with the time
the Catalog delivers it (`ts_event_ms`, its close). It reads through the exporter's own functions
(`read_bars`, `klines.stored`, `read_funding`) at the exact market day, prints at most
`--limit` bar periods (default 1440) with `next_start` for the rest, or writes the whole interval to
a new JSON file under the temporary root. It writes nothing and never publishes. `ledger sql` stays
refused on a market profile (`LEDGER_UNKNOWN`); `--help` states the full contract.

## Decisions and measurements

- Both 1-minute archives are read for every day, and REST settles a minute they disagree on (#5091). Binance's
  monthly and daily archives disagree rarely and either one can be wrong; REST, which gives what Paper and Live
  receive, gave the right row each time. Measured on 2026-12-08 against the Mac's active market (2020-01 to
  2026-10): every stored LAST and MARK series on 15 exchange-incident days and 58 random days (33,000
  series-days) compared minute by minute with the daily archives; and all 44,081 stored series-months compared
  hour by hour with the 1h archives, the 15,281 series-days that flagged then compared minute by minute (an hour
  comparison misses a difference that leaves the hour unchanged, as 2023-11-14's). Only BTCUSDT and STEEMUSDT
  LAST disagreed: on 2023-11-10 the stored monthly archive was wrong in about 100 minutes of 08:00 to 17:00
  (BTCUSDT's day volume 263,429.955 instead of 299,373.892); on 2023-11-14 the daily archive held five flat
  zero-volume minutes from 11:38 that the monthly archive, the 1h archive and REST hold as trades. Rebuilding
  2023-10 and 2023-11 under this rule took 3 minutes a month for 241 contracts; 2023-10 came out byte-identical
  and 2023-11 differed in 198 rows, all of 2023-11-10. The v0.7 cutover builds every market anew (#5095). Klines of a
  longer interval keep the old order (monthly archive, daily archives only where it lacks a day): not measured.
- Placeholder minutes are found across contracts, before any contract is prepared (#5096). On some incident days
  both 1-minute archives hold minutes with trades as flat zero-volume rows, the same minutes in every contract,
  while REST holds the trades. Measured on 2026-12-08: of 3,357 LAST hours whose stored minutes differ from the 1h
  archive, 1,516 differ from REST (1,148 series-days, 378 contracts, 14,180 minutes of which 11,876 flat
  zero-volume), on 2025-01-29, 2025-01-14, 2024-10-28 and 2023-11-14. At those minutes all liquid contracts are
  flat; in 2024-06 and 2026-07 at most 8% are at any minute, so a normal month asks REST nothing. The 1h archive
  is no arbiter: in those hours it equals REST's only 875 times in 1,516. MARK has no volume to show a placeholder.
  Rebuilding 2025-01 under this rule (399 contracts, 8 minutes) found 21 placeholder minutes; the file differed
  from the stored one in 7,072 LAST rows, all of 2025-01-14 and 2025-01-29, and 131 of them sampled across 12
  contracts equal REST's.
- The minute on each side of a placeholder run and the longer klines of incident days are REST's (#5095). Rebuilding
  2023-11, 2024-10 and 2025-01 under #5091 and #5096 alone, `market import-klines` of 15m to 1d refused 18, 1,492 and
  990 contract-interval-months: the 1m archives hold the run's neighbours with part of their trades (212 of 231
  contracts at 2023-11-14 11:38 and 11:42), the longer archives hold the placeholders, and on 2024-10-28 Binance's REST
  15m to 4h klines are built from part of the trades its own REST minutes hold (1000BONKUSDT 20:15: volume 4,307,924
  against 26,146,625). With REST's klines stored, 7 stay refused, all of contracts REST no longer knows; 2,780 stored
  klines differ from the minutes (`unlike_minutes`). The v0.7 cutover builds every market anew.
- The market directory stores raw source data (Binance klines, funding, aggTrades) as Paper and Live
  receive it. Inputs our code computes are computed at use, or kept as a regenerable cache only when
  that is clearly cheaper. What only proves, describes or reports (receipts, versions, fingerprints,
  hashes) is never stored. Caches today: universe members. Inferred quotes were stored until 0.8 (23.65 GiB of
  states beside 56.92 GiB of aggTrades); inferring a month at export took 2 to 20 s a contract (BTCUSDT 2021-06,
  103M trades: 20 s, 0.95 GB resident), and a month's export of three contracts 32.5 s instead of 23.8 s, so they are
  computed at use (#5368).
- Binance's own higher-period klines are the declared histories a replay exports; no timeframe is derived from the
  minutes at export.
- Fees, margins, instrument IDs and listing dates are not stored: they are exporter assumptions
  recorded in the receipt or are derived.
- The pinned Nautilus has no Python writer for `FundingRateUpdate`: the exporter writes the Catalog's
  own layout for it, which `ParquetDataCatalog.query` reads; status and close events go through the
  Catalog's writers, and the runner's count check ([`engine/README.md`](../engine/README.md)) covers both. Recheck them
  on a Nautilus upgrade.
- What an export takes from a contract's whole history (the price grid, the first and last stored bars, its halts) comes from
  one read of each `bar` month file for all the exported contracts at once (`contract_history`): a file holds every
  contract. Read once per contract
  instead, a 259-contract pool export of 7 days at market day 2026-10-30 took 1065 s with 4 workers; read once per
  file, 80 s, byte for byte the same export (one contract: 21 s, 8 s). The same read keeps each contract's bars of
  the window in the export's work directory (`kept_series`), about the size of the export while it runs: read again
  per contract, a 199-contract export of six months read 97.8 GB for 1,231 CPU-s; kept, 64.0 GB for 1,088. The export
  cache key includes the exporter's source hash and the path, size and modification time of the files it reads.
  A cached contract is kept by its own files and episodes (the folder its export alone has): a set's folder holds
  hard links to them, so a contract is exported once for every set it is in. What each bar file gave
  (`history-x<exporter>-f/` at the market day, one file per bar file by its size and time) is kept as well, so a
  cached export of another window reads only the bar files its window reaches into; of those facts only
  `gcd_start` depends on the window, and outside the window it is the file's `gcd` or 0. A fresh export uses neither.
- Exports read a table's files row group by row group and write 250,000 rows per file.
