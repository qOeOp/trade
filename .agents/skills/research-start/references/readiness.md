# Readiness

Read before the first replay of a line or of a session, and when `market_coverage` shows a gap, zero-volume
minutes or missing funding. Within a selected line, return the full coverage disposition below, even after a
completed replay, and keep the line, its authority and its Goal as they are.

Read coverage facts, inferred quotes included, with `market_coverage` over the window at the line's pinned market day
(its description gives its output).

Before gathering evidence or asking the user about a coverage anomaly or inferred quotes, write
which decision the result could change (execution environment, contracts or a liquidation
claim) and what result would suffice. When none, report what you know and continue, or hand the
choice back in one sentence. Never invent data, thresholds or scope, or offer to fill a gap with zero, interpolated or other invented data; never choose a contract
removal, replacement input or changed market day yourself, or recommend one because an anomaly
coincides with losses; never offer evidence that cannot be obtained.

## Contents

- Coverage disposition
- Before replay and on new data
- Inferred quotes and low activity

## Coverage disposition

When reporting any coverage anomaly, include the parts below in the final answer, even when the
user asks only how to record it or what to do next. A diagnosis or a plan to inspect positions is
not a substitute for the disposition.

1. **Facts and block.** Separate LAST gaps, MARK gaps, zero-volume minutes and missing funding.
   Identify the market day, contracts, UTC intervals and counts the evidence gives; say the
   causes are unproven, and give the replay's fixed treatment of each (`market_coverage`'s `interpretation`) instead of calling the effect unknown. Zero-volume minutes are the exchange's
   record. Distinguish a known missing input from a refused `market_coverage` read or missing
   verification.
2. **Runnable range.** Explicitly state what coverage supports under the pinned inputs, by
   contract and interval, and whether the full selected universe and development period can be
   confirmed. Give the supported range even when narrower, as information for the user, not a
   chosen new scope. If only a gap is known, the periods outside it are only free of that specific
   gap, conditional on other coverage; label that limitation.
3. **Resumption state.** State the line, candidate, pinned inputs and existing registrations or
   runs retained for resuming; do not consume a registration, overwrite a run or write a new line
   while presenting options. Missing coverage does not make the candidate failed or the line invalid.
4. **User choice.** First import a missing month the archive holds yourself (below), name it in
   the round's message (a metrics import also holds the market's latest day back: the market day is the last day both bars and followed metrics complete) and cite it in the next priority judgment; the line's pinned market day reads it once imported and does not
   move, so it needs no new line record. Ask only about an anomaly that would stop or distort the replay and no import fills: a gap the
   replay's treatment above fails the run on or leaves unvalued (a MARK gap beyond the carry where a
   position may be open), missing funding after the trading start, a missing month or a refused `market_coverage` read, or a gap on an input value the strategy reads (for example a warm-up
   close an indicator uses, or a whole bar of its decision timeframe). For any other, say where it lies, report parts 1–3 and continue.
   When asking, end with a direct question choosing how to resolve the data/scope block: keeping
   the selection while obtaining or verifying the missing source evidence (only under a pinned
   market day the market holds), or a new line on contracts the market covers; keep
   the options already offered unless new evidence rules one out. Follow a market refusal's `next_actions`;
   replacing stored history or the product's quote rule (quotes from another source) needs the
   user's authority. Make unknown ranges conditional on first obtaining coverage. A question about writing records, permission to inspect,
   approving a product change, or which investigation to start does not replace this data/scope
   choice.

## Before replay and on new data

- Before a replay, check four things: no gate stops the line; the runtime reference
  resolves to exactly one image; the market has every month of the development window; every contract's coverage can be read.
  Report any missing item through the coverage disposition above.
- A line on the pool replays with its market day's lifecycle bundle, written before its first replay:
  [lifecycle.md](lifecycle.md).
- For a source that reads open interest or long/short ratios (`--metrics`), also read
  `coverage[].metrics`: a month of the trading window not listed refuses the replay
  (`METRICS_MISSING`) and is a missing month in the disposition above, unless the contract, no pool member then, did not
  trade in it or its first stored minute comes later: the result lists that month. In a listed month the replay runs
  through days without rows and counts them in the limitations. Missing days and rows and empty
  ratios are input facts. Report them by contract and month beside the ratio the source reads; months where that
  ratio is mostly empty are a gap on an input value the strategy reads (part 4 above).
- A source that reads klines' taker buys, quote volume or trade count (`--kline-flow`) needs them for every month it
  reads: the replay refuses `KLINE_FLOW_MISSING` and names the contracts, periods and months, a gap in the disposition
  above. Single klines without them are listed in the result's limitations.
- A source that reads the premium index (`--premium-index`) or the index price (`--index-price`) needs every month of the
  trading window in `coverage[].premium_index` or `coverage[].index_price`: the replay refuses `PREMIUM_INDEX_MISSING` or
  `INDEX_PRICE_MISSING` and names a missing one, a gap likewise; days
  without rows are counted in the limitations.
  `market_import_state` (`kinds`: `kline_flow`, `premium_index`, `index_price`; for the pool's older metrics `metrics_history`) says whether the service is still
  filling older months.
- The market-import service imports without asking; the user authorized it. It keeps bars through
  the last closed day, and for its contracts the metrics daily and the aggTrades of each closed month
  (quotes are inferred from them at export), over the range `market_follow` last set. For what it
  keeps, never offer a manual import. `market_import_state` reads the range (`scope`) and its latest
  round (`status`: `kinds` by contract, `caught_up`, `waiting`, `lagging`, `unknown` or stopped; months it `skipped` are
  archive gaps no import fills). Other contracts
  and kinds, and months before its range, you add with `market_follow`: at once for what the line
  already uses, a new contract or kind only with a chosen line's start. A call replaces the range: start from `market_import_state`'s `scope`
  and only widen it, never narrow what the user authorized. A contract added to
  `bar_symbols` gets the held months from `bars_from` on too; `contracts_missing` lists those still to come.

## Inferred quotes and low activity

Before relying on inferred quotes for a new contract, period or liquidation scenario:
[quotes.md](quotes.md).
