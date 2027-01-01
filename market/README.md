# Market data

Binance USD-M perpetual market data, from public sources only, in a market directory of plain Parquet files. A replay
cites one market day, the last day of market data it reads; the exporter turns that market day into the Nautilus Catalogs
the runner reads. The tables and the directory's layout are on the site's database page
([`docs/rd/design-ledger.zh.mdx`](../docs/rd/design-ledger.zh.mdx), 市场目录). Each module's docstring holds its exact rules,
and `--help` each command's options, writes and refusals.

| Module | Holds |
|---|---|
| `schema.py` | the tables: columns, key, file layout and the row rules every file keeps |
| `files.py` | the market directory's files: paths, market days, reads, atomic writes, the import lock |
| `directory.py` | a new market directory, the checks after a bar import, what a cutover archives |
| `sources.py` | data.binance.vision archives (each checked against its `.CHECKSUM`) and public REST, in the standard library alone (Paper and Live read through it too) |
| `series.py` | klines as Arrow tables, one series stitched from its sources, placeholder minutes |
| `instrument.py`, `universe.py` | a market day's contract terms and the engine instrument; the universe rule and monthly members |
| `store.py`, `importers.py` | `import_month` of bars, funding, terms and members; what the importers share |
| `klines.py`, `kline_flow.py` | Binance's own longer klines; the trades and taker buys it gives with each |
| `aggtrades.py`, `tradeimport.py`, `gapfill.py` | complete aggTrades: reading, importing, filling a day's break |
| `metrics.py`, `index_klines.py` | open interest and long/short ratios; premium index and index price |
| `follow.py`, `archives.py` | unattended upkeep and its archive cache |
| `history.py`, `export.py`, `tracks.py`, `writers.py` | the stored bars' reads, the export and its cache, what a replay may stream, the Catalog writers |
| `lifecycle.py`, `notices.py` | lifecycle manifests, and building one from Binance's announcements (`market lifecycle`) |
| `quotes.py` | best bid/ask inferred from aggTrades |
| `coverage.py`, `read.py` | per-contract coverage facts; reads for the report and for source reviewers |

## The market directory

`market init --name <name> --kind active|isolated|temporary --root <directory>` makes an empty one and its profile
(`holds: market`, `kind: <kind>`, `root`) in the profile directory; an active market lies outside the checkout and
temporary directories, and making one needs the user's authority. Commands without `--market` use the active market
profile. What each deployment keeps (its contracts and first months) is its own configuration (`market follow`), not a fact
of the directory.

The directory holds raw source data as Paper and Live receive it. What our code computes is computed at use, or kept as a
regenerable cache only when that is clearly cheaper (today: universe members); receipts, versions and hashes are never
stored. A rule (the trade codec, the quote rule, the universe rule) is a constant in the code: changing one means deleting
the derived files and importing them again, never mixing two rules in a table.

Every file is written beside its place, every row checked, and renamed into it; if another hand changed the file since the
import read it, the import is `CONCURRENT_IMPORT`. An import changing several files places them in the order funding, terms,
universe, bars, so a crash can only hold the market day back.

A month is one file of every contract; only aggTrades keep one a contract. In `kline`, `kline_flow`, `premium_index`,
`index_price` and `metrics` each contract is a row group of its own, so one contract is read without the others'
([plan](../docs/plans/market-month-files-20261229.zh.md)). Their imports gather a month of all contracts first and write its
file once, under the lock: what is gathered of a contract another import changed meanwhile is gathered again.

A **market day** (YYYY-MM-DD) names the market data through that day. At market day D a table reads its rows before the end
of D, the universe its months through that of D + 1 (a month's members depend only on the days before it), and the terms
observed before the end of D + 1 (a day's data is imported the next day).

- With no market day named, the latest is the earliest of the last complete days of the bars, the followed metrics, the
  premium index and the index price. A month's last day waits for the next month's members, so a market day's membership
  never changes. A later one is `MARKET_DAY_UNRESOLVED`.
- A contract's metrics are followed when it holds metrics rows in the table's newest month or the one before, whatever
  imported it, and still trades. `market follow` keeps every followed contract current, so a manual `market import-metrics`
  of another contract holds the latest day back only until its next round. A contract holds back no day before the eve of its
  first month in the universe, the first market day whose members it is among: until then, named or imported by hand too, it
  may get its rows of a market day after that day is named. A member that halted and trades again holds the day back as before.
- The premium index and index price hold the latest day back for at most `SETTLE_DAYS` (3) per contract. A listed contract
  that is no member is known by its klines: while their import fails it is not waited for, and a replay trading it is refused
  (`PREMIUM_INDEX_MISSING`, `INDEX_PRICE_MISSING`).
- A late metrics day or late-imported aggTrades month changes what a pinned D reads, and `REPRODUCTION_MISMATCH` shows it.
  The fingerprint covers what a replay reads (`registration.export_fingerprint`), not the market day, the terms' observation
  time or a receipt's wording.

On a deployment the active market is `$TRADE_DATA/market`, a host directory mounted read-write into market-import, its only
writer, and read-only into paper and ide. It has no copy: its code fetches and rebuilds it, and terms are observed anew
([`deploy/README.md`](../deploy/README.md) has what that costs).

- **Universe** (`usdt-perp-listed30d-v2`): USDT perpetuals of coins. Index contracts, other contract types (TRADIFI
  perpetuals, delivery), non-coin underlyings and stablecoin bases are excluded with their reason (`market/universe.py`). A
  contract is a member of month M when it traded on the day before M and its unbroken run of trading days up to that day is
  at least 30 days. Not ranked, no top N; a contract delisted later stays in the months it qualified for. The first imported
  month has no members (no history before it is held).
  A contract is classified by its earliest stored observation, and later terms never reclassify it. A symbol Binance gives to
  another contract is classified anew from the month that contract lists in (`universe.contract_in_month`); a month the two
  share is imported only when both are eligible. A premarket contract stays excluded when it graduates.
  A change to what the rule admits raises its name, only with a new version line: a deployment's cutover builds a directory
  of another rule anew (`deploy/generation.py`).
- **Bars.** Only 1-minute LAST and MARK of eligible contracts; prices are integers x 10^8, volumes x 10^4
  (`series.PRICE_SCALE`, `series.VOLUME_SCALE`). No longer period is derived from them.
- **Binance's own klines.** LAST klines of 3m to 1d (`kline`), as Binance gives them and as Paper and Live receive them; the
  export writes them as a strategy's declared histories
  ([plan](../docs/plans/venue-klines-20261208.zh.md)). `market import-klines --month YYYY-MM --intervals 15m 1h ...` imports a
  month's through each contract's stored minutes. A kline whose bucket holds every minute must have the prices those minutes
  give; an archive kline that does not is replaced by public REST's, which warm-up reads in Paper and Live
  (`SOURCE_CONFLICT` when REST holds none). On incident days REST's own kline may differ from its minutes
  (`unlike_minutes`): it is stored as given. An archive kline with the minutes' prices but over 1% less volume than they hold
  is REST's too when REST's has those prices and that volume (`volume_replaced`, #6231). Where REST is as short, it is stored
  as given, as Paper and Live read it (`volume_short`): coverage lists its day, and a replay names those it reads in its
  limitations. Importing a held month again replaces such klines and their trades and taker buys, and nothing else. Those of 3m and 5m,
  imported on demand, are in an export's input identity only when a replayed source declares them
  (`registration.inputs.market_inputs`).
- **Trades and taker buys of each kline** (`kline_flow.py`, [plan](../docs/plans/kline-taker-flow-20261224.zh.md)): the trade
  count, quote volume, and base and quote volume of the taker buys, taken only from a source row that is the stored kline. A
  kline no source gives so stays without (`flow.refused`). A minute's are not stored. They move no market day.
- **Sources, stitched.** Monthly and daily archives, then public REST for what no archive holds yet. Two sources of a minute
  must agree on every field at the stored scale; where the monthly and daily archives differ, the minute is REST's when REST
  gives one of the two rows, else `SOURCE_CONFLICT` (#5091). Minutes no source holds stay missing and are reported.
- **Placeholder minutes** (#5096). On some incident days both archives hold minutes with trades as flat zero-volume rows, the
  same minutes in every contract. A minute flat in at least a fifth of the month's liquid contracts takes REST's row, as do
  the minutes before and after a run of them, which the archives hold with part of their trades (#5095). A contract REST no
  longer knows keeps the archive's row (`placeholders_unsettled`). The cross-section is the reference contracts
  (`series.REFERENCE`), whatever the import takes, so a `--symbols` import also downloads their LAST minute archives and
  stores what an import of every contract does. MARK has no volume to show a placeholder.
- **Terms.** exchangeInfo's filters verbatim with the classification, a new row when they change. A coin exchangeInfo no
  longer lists trades on `inferred` increments computed at use from its first stored month (`instrument.inferred`; a backfill
  of earlier months recomputes them). `max_quantity` is `LOT_SIZE`'s cap (limit orders), `max_market_quantity`
  `MARKET_LOT_SIZE`'s (every market-type order, entries and reduce-only exits). Rows observed before a column existed read
  null, so they hold no such cap. The classification holds the listing time (`onboard_date`, exchangeInfo's `onboardDate` in
  ms, a relisted contract's latest); a row stored before it did is followed by one that has it at the next import. An export
  takes a contract that listed at or after the window's end as not yet listed (`lifecycle.listed_later`), not as missing
  data. Fees, margins and instrument IDs are not stored: they are exporter assumptions recorded in the receipt, or derived.

## Complete aggTrades

`agg_trade` keeps the archive's rows whole, those that changed no quote included. `price` and `quantity` are int64s exactly
multiplied by 100,000,000 (`schema.TRADE_SCALE`); a value that does not fit exactly refuses the month (`SCALE_LOSS`). Its
field review is in [the phase-one record](../docs/plans/aggtrades-source-import.zh.md).

```bash
uv run --frozen python -m cli.main market import-trades --month 2025-10 --symbols BTCUSDT ETHUSDT SOLUSDT
```

- Each contract month is one file, of a month that has ended (`MONTH_INVALID` otherwise) and holds no stored row
  (`MONTH_EXISTS`). The call holds the directory's lock and writes several contracts at once, one worker per CPU as far as the
  memory holds 0.5 GiB for each. A refused contract leaves the others' files in place, and the refusal names it.
- The day before the month is read for continuity and not stored; the first published day may start without it only when no
  earlier trades are stored. Missing, duplicate or non-contiguous aggregate IDs are `SEQUENCE_GAP`, except an ID Binance
  repeats for a distinct later trade (both rows kept), a row equal in every field to the one before it (dropped), and a break
  the day's raw trades archive fills.
- **Filling a break** (`market/gapfill.py`). Binance's archives break their ID sequence on a few days, and no new download
  mends them. The import takes the raw trades no aggregate covers from that day's `trades` archive into `agg_trade_fill`;
  `agg_trade` keeps the archive's rows, and no aggregate is made up. A fill is accepted only when the raw archive misses no
  longer run of trades inside the break than elsewhere that day, and the quotes inferred with the fill equal those of the raw
  trades alone over the whole day; else the month stays `SEQUENCE_GAP`, the message naming the check. A break against the day
  before is not filled. A day without a break is not compared with the raw archive, so trades Binance omitted there stay
  unseen.
- A filled month appears at every later market day, those of sealed runs included: a run whose window touches that month or
  the one after may not reproduce.

A quote-execution export infers its quotes from this table; the rows themselves are exported only with `--trade-ticks`, one
TradeTick per stored row and per fill row.

## Open interest and long/short ratios

`metrics` holds Binance's daily `metrics` archives (published a day late, one row every five minutes), named as the archive
names them: `sum_open_interest` (a base-asset quantity) and three ratios, `count_toptrader_long_short_ratio` (top traders'
accounts), `sum_toptrader_long_short_ratio` (top traders' positions) and `count_long_short_ratio` (all accounts). Values are
exact `decimal128(38,16)`; a ratio of more decimals is rounded half-up to 16, and one the archive leaves empty is NULL. The
archive's taker volume ratio and open interest value are not stored: both follow from other data.
[The plan](../docs/plans/binance-open-interest-input.zh.md) has the decision.

`create_time` is stored as given. Binance has labelled a row with the end of its five minutes in some archives and with the
start in others, with the same values (#6272). One rule serves both: a replay hands a row over 10 minutes after its label
([engine](../engine/README.md)).

```bash
uv run --frozen python -m cli.main market import-metrics --month 2025-10 --symbols BTCUSDT ETHUSDT SOLUSDT
```

Each call adds, for each contract (default: every contract due in the month, below), the closed days of the month its file does not
hold (`MONTH_EXISTS` once all are held, without `--symbols` by every contract). A day closed within `SETTLE_DAYS` (3) without a usable archive holds the contract's
later days back (`ARCHIVE_NOT_PUBLISHED` when nothing lands); older than that it is a hole, listed in `unpublished`, which
still fills in if the archive appears. Identical repeats of a row are merged (`repeated_rows`). A row that cannot be used,
one without open interest (empty or 0) included, is left out alone (`dropped_rows`); REST gives no row there either, so Paper
and Live see none. `market coverage` reports each month's rows, empty ratios and missing rows and days.

A month's contracts due are its universe members, from its first day, and every other contract whose stored klines have
volume in it, from the first such day: a replay of the pool trades a contract from its listing, or its resumption after a
halt, before it is a member. A delisted contract's klines without volume make none due, and while the import of a contract's klines fails, its
months as no member are not known to be due.

## Premium index and index price

`premium_index` holds the close of each of Binance's 5-minute premium index klines (an integer × 10^8 of either sign), and
`index_price` that of the index price klines, which Binance computes from spot exchanges' prices, for every contract month
the stored klines hold and every universe member. Only `market follow` imports them (`market/index_klines.py`): from the
monthly archive, then the daily ones, then public REST. A row Binance took no sample for repeats the last value: it is
dropped, and nothing is filled in.

A day no source gives any row of holds the contract's later days back for `SETTLE_DAYS` while its bars show trades, so that a
market day never reads a hole that fills in later; then it is a hole, asked for again until anyone holds a later day. A member's month nobody has anything of, while others
hold rows of it, is stored as such (`none` in the month file's footer), unlike one not imported. [The plan](../docs/plans/premium-index-20261224.zh.md)
has the measurements and the decision.

## Quotes

Binance no longer publishes best bid/ask archives (bookTicker ended in 2024-04), and the native backtest's liquidation reads
cached quotes only. A quote-execution export therefore **infers** best bid/ask from the stored aggTrades under one rule,
`quotes.RULE` (`binance-aggtrades-bbo-v3`); the market stores no quotes (#5368). A trade whose buyer is the maker is read as a
sell into the best bid, a buyer-taker trade as a lift of the best ask; each side is carried forward until it trades again, and
a stale side that crosses the fresh one is pushed one price increment off it, the day's own increment (`quotes.increment`).
Every state change is exported: thinning to a second's extremes moved a liquidation up to a second late, to its adverse
extreme.

What the inference does not give:

- **Sizes.** The exporter fills the instrument's `max_quantity` ("no depth modeled"), and refuses a contract without one
  (inferred terms) `QUOTE_SIZE_UNKNOWN` rather than assume a size.
- **The true book.** Between two trades a side's true quote may have moved, and the error is two-sided (a stale side can sit
  inside the true spread). The latest trade price need not be the best bid or ask an API order could have hit.
- **RPI fills.** Binance USD-M retail price improvement fills enter aggTrades without a tag, while RPI orders are absent from
  the API order book and cannot be matched by API orders. Which contracts and months this touches stays unknown.

`quotes.states` infers each month from its first day, carrying the day before in when the market holds it (else the month
starts cold), so a window that starts inside a month reads the month from its start; a month without an `agg_trade` file
exports no quotes. A break in the ID sequence without fill rows is `SEQUENCE_GAP`. Trade gaps and activity are diagnostics,
not an admission threshold.

Validate suitability for each contract, period and intended liquidation use against observed BBO and matched native replay
evidence, and report missing evidence without dropping contracts or shortening the window; the boundary is in
research-start's [`quotes.md`](../.agents/skills/research-start/references/quotes.md). `market coverage` gives each contract's
quote months and the parts of the interval no file covers. Two records exist, and neither establishes continuity against an
observed BBO or the suitability of other contracts: the
[twelve month-start liquidation comparisons](../docs/plans/monthly-quote-liquidation-validation.zh.md) and the
[October/November 2025 readings check](../docs/plans/quote-readings-posthoc-202510-11.zh.md).

## Import and freshness

```bash
uv run --frozen python -m cli.main market import --month 2026-09 [--symbols BTCUSDT ...]
```

`market import --month` adds one UTC month (the current one through the last closed day), holding the directory's lock (an
fcntl lock on `lock`, or in `TRADE_LOCKS` when set; a second import is `CONCURRENT_IMPORT`): the stitched bars and funding,
changed terms, and that month's universe. The data tests run before the bars take their place (`DATA_TESTS_FAILED` names
those that fail).

- **Which months.** The latest month completed, the month after it, or the month just before the earliest (a backfill); any
  other is `MONTH_INVALID`, a complete one `MONTH_EXISTS`. On a month's first day, once the month before is complete, an
  import (`market follow` too) writes its members alone. Until then, for the month's first three days, a Paper start and a
  Live preparation compute them by the same rule from the stored bars and Binance's daily klines. They refuse
  `UNIVERSE_NOT_COVERING_WINDOW` after that, or while a symbol the market holds now belongs to another contract or to none.
  A month that already has members must give the stored ones (`UNIVERSE_CHANGED`).
- **A backfill** becomes the first month. The month must hold no bar row yet, and funding rows a crashed backfill left must
  equal the computed ones (`MONTH_EXISTS` otherwise). A stored month whose 30-day look-back it completes gets its members now
  (`universe_filled`). A replay moved to a later market day then gets longer kline histories. aggTrades are imported per
  contract and month in any order, but a replay needs its month's bars and members, so backfill the bars first.
- **The current month again** is reread whole and compared with the stored rows; any difference is `MONTH_EXISTS`, and the
  file is written again with the tail added. Only minutes at or beside a placeholder take REST's row (`restated`, #5122), and
  a stored kline over one follows on the next `market import-klines`.
- **Funding** is one settlement per whole UTC hour: two sources in one slot must give one rate, and one source with two is
  `SOURCE_SHAPE`, as is an archive row outside its own month or day or off the minute grid. `market coverage` reports each
  contract's settlement spacing and the settlements missing inside a run; `market bars` lists the times.
- **`--symbols`** narrows the contracts an import reads and computes the universe over, so a universe member
  (`--universe pool`) is a contract this deployment chose to import that meets the rule, not every listed one that does.

Archives are working copies under `--cache-root`.

### Unattended upkeep

`market follow --bars-from 2020-01 --symbols BTCUSDT ETHUSDT SOLUSDT --metrics-from 2021-12-01
--trades-from 2020-01` keeps the configured range current until stopped, through the imports above and nothing else. Without
`--symbols` it keeps bars, their klines and the index series only. With `--scope-file` the range is the one that file holds
once it exists (the MCP service's `market_follow` writes it), read again every 30 s between rounds, a change starting a round
at once; without `--bars-from` it waits for the file, healthy, and a malformed file keeps the last range and is unhealthy.
Each round, in this order:

| Step | What it brings |
|---|---|
| bars | the `--bar-symbols` contracts (default every eligible one) from `--bars-from` through the last closed UTC day: first the stored months of a contract newly named, then back to `--bars-from`, then forward month by month. The last closed day waits until its daily archive is out for every contract that has the day before's (or 3 days), so a finished month never ends on REST minutes alone. A month missing between stored ones is `MONTH_INVALID`, which stops the bars |
| klines | every bar month, oldest first: 15m to 1d and every other interval already held. One whose import would be refused again is skipped for that month until the process restarts |
| metrics | the named contracts' days from `--metrics-from` still missing, and those of every other followed contract from the day after its last. With `--metrics-pool`, also every contract due in the newest stored month ("Open interest and long/short ratios"). A day closed more than 3 days ago with no archive is not asked for again until the process restarts (`unpublished`) |
| premium index, index price | the newest month's closed days, before the aggTrades, since they hold the newest day back |
| aggTrades | the named contracts' closed months after their latest (from `--trades-from`), once every daily archive is out. A month closed 40 days ago and still not out, or one whose next month is wholly out, is passed over (`skipped`) and stays a hole |
| holes, in a month's first round | aggTrades months not held, when their archives are new or republished and hold no gap |
| older history | what stored klines lack in `kline_flow`, then the metrics pool's earlier months, then the index series', each newest month first and for at most an hour a round (`left`). The index series' wait for a later round while either of the others uses up its hour |

After each import and round the archive cache drops what the market holds and no later import reads (`market/archives.py`). A
due contract's metrics month without a usable archive, while another contract holds rows of it, is stored as asked for and
absent (`none` in the month file's footer, as for the index series): a replay runs through it and counts those days in its
limitations, while a month not imported refuses it (`METRICS_MISSING`), unless the contract, no
member, did not trade in it or has no stored minute before its end (#6601). A day no
contract has a usable archive of, or of any later day, stays missing (`lagging`) and the newest market day stays before it:
the cause is then Binance's format or this import.

It writes a status file (default `market-import/status.json` under the temporary directory), marked running at the start of a
round, with the states written again as each step begins, and naming its range (`scope`), and prints the same status as one JSON line. The first round starts 5 minutes after
start. The next comes an hour later while anything waits for an archive, otherwise daily at 00:30 UTC. Each round runs in a
process of its own, so its memory goes back to the host.

| Refusal | What happens |
|---|---|
| an archive not out yet, a lock another import holds, a concurrent writer, an unreadable directory, an empty market, the network, a checksum out of step | tried again next round |
| an aggTrades gap inside a month that the raw trades archive does not fill, the month downloaded again | that month is skipped, the next imported |
| an aggTrades gap on the day before the month; other content refusals and uncoded errors | the contract's kind stops until the process restarts; between a kind's imports (a damaged file, a full disk), the whole kind |
| any refusal of bars | bars stop until the process restarts |
| a refusal about the whole directory | everything stops |

Anything still missing `LAG_DAYS` (3) days after it closed is `lagging` and polled daily, but not a contract's metrics after
its last trade, of which none come; bars, the index series and `kline_flow` are polled hourly however far behind.
`kline_flow` is late only where stored klines are newer than all of it: contracts, intervals or older months that keep
failing beside one that is current do not make it so. `market.health.check()` is the healthcheck: unhealthy while anything is stopped, lagging or
unknown, or while the status is older than 26 hours; skipped months are not.

## Export

The replay entry exports the pinned market day for the replay window: per contract a receipt `export.json` (format
`market-coverage-v1`: the coverage facts, terms source and approximation, and the pieces) and one Catalog per piece with the
1-minute LAST bars, one MARK price update per MARK bar, funding updates, Binance's own LAST klines of every interval held
(`{id}-{P}-LAST-EXTERNAL`) and the piece's lifecycle events.

**Pieces.** Without a lifecycle the one piece is the contract itself (`SYMBOL-PERP.BINANCE`). Each episode of a lifecycle
bundle, and each span of trading a listed contract's bundle leaves out, is piece n (`SYMBOL-E<n>-PERP.BINANCE`), holding only
the minutes complete inside it. For a contract no bundle lists (`history.trade_halts`, docs/rd W.3.2.2):

- one whose last traded minute closes before the window's end and at least 7 days before the market day's end stops there: a
  derived episode (`lifecycle.derived_episode`: one InstrumentStatus CLOSE, no price, no `sources`), and nothing after the stop
  is exported;
- two stored trades at least 7 days apart end one span and start the next. A window that meets several spans exports them as
  numbered pieces, each but the last ending with a derived CLOSE; one that meets one keeps the contract's name. After such a
  halt entries wait for the next UTC month (`engine.load.episode_membership`);
- the stops depend on data after the window, so the export cache key holds the later bar months through the market day too.

`market bars` and the replay a Paper or Live run is compared with (`split_halts=False`) keep stored bars unsplit, as the run
traded them.

**Precision.** MARK updates are written at the precision their prices need. LAST bar and kline volumes are written at the
instrument's size precision, rounded half up: Nautilus's matching engine skips every bar whose volume precision differs from
its instrument's, so a contract that once traded finer than today's size step could never fill (#5613).

**Fingerprint.** Every file exported enters the content fingerprint. Reproduction judges by results: the reports' fingerprint
must equal the recorded one, whatever the export's hash is now, and a match lets the run count those inputs as its own too.

**Terms.** Every replay trades on the latest terms observed at its market day (`historical_terms:
CURRENT_SNAPSHOT_APPROXIMATION` in the receipt). When that observation is later than the window's end, the runner adds the
limitation `CURRENT_SNAPSHOT_APPROXIMATION: <symbol> trades on terms observed at <time> (observed_at <ms>)` to the run's
summary and reports. `market coverage` returns that terms row per contract (`terms`). The data test
`universe_members_have_terms` checks only that every member has terms (or, for a coin no longer listed, LAST minutes) at the
market day (the user's decision).

**Cache.** Its key includes the exporter's source hash and the path, size and modification time of the files it reads. A
contract is cached by its own files and episodes, and a set's folder holds hard links, so it is exported once for every set it
is in. One read of each `bar` month file serves every exported contract, and a table is read row group by row group and
written at 250,000 rows a file: read once per contract, a pool export took thirteen times as long.

The pinned Nautilus has no Python writer for `FundingRateUpdate`: the exporter writes the Catalog's own layout for it, which
`ParquetDataCatalog.query` reads, and the runner's count check ([`engine/README.md`](../engine/README.md)) covers it. Recheck
this on a Nautilus upgrade.

## Reading prices

`market bars --symbol S [--price-type LAST|MARK] [--timeframe 1m|1d] --start T --end T [--market-day C]
[--limit N | --output FILE]` gives a source reviewer the prices a replay of market day C reads, without a trial or an
exposure: the stored minutes or Binance's own longer LAST klines, and the interval's funding settlements, each bar with the
time the Catalog delivers it (`ts_event_ms`, its close). It reads through the exporter's own functions, prints at most
`--limit` bars (default 1440) with `next_start` for the rest, or writes the whole interval to a new JSON file under the
temporary root. `ledger sql` stays refused on a market profile (`LEDGER_UNKNOWN`).

## Decisions and measurements

- **REST settles a minute the two archives disagree on** (#5091). Either archive can be wrong: against every stored series on
  15 incident days, 58 random days and all 1h archives, only BTCUSDT and STEEMUSDT LAST disagreed, on 2023-11-10 (the monthly
  archive wrong) and 2023-11-14 (the daily archive wrong), and REST gave the right row each time. Longer klines keep the order
  monthly archive, then daily where it lacks a day: not measured.
- **Placeholders are found across contracts** (#5096). At the incident minutes all liquid contracts are flat; in a normal month
  at most 8% are at any minute, so the one-fifth threshold asks REST nothing there. The 1h archive is no arbiter: in the
  affected hours it equals REST's only 875 times in 1,516.
- **Longer klines of incident days are REST's** (#5095). The longer archives hold the placeholders too, and importing them
  against settled minutes refused up to 1,492 contract-interval-months of one month; with REST's klines, 7 stay refused, all
  of contracts REST no longer knows.
- **Quotes are inferred at export, not stored** (#5368): 2 to 20 s for a contract month, against 23.65 GiB of stored states.
