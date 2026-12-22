# Readiness

Read coverage facts, inferred quotes included, with `market_coverage` over the window at the line's pinned market day
(its description gives its output).

Before gathering evidence or asking the user about a coverage anomaly or inferred quotes, write
which decision the result could change (execution environment, contracts or a liquidation
claim) and what result would suffice. When none, report what you know and continue, or hand the
choice back in one sentence. Never invent data, thresholds or scope; never choose a contract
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
   choice. Do not present filling with zero, interpolation or other invented data as an option to
   fix the gap.

## Before replay and on new data

- Before a replay, check four things: no gate stops the line; the runtime reference
  resolves to exactly one image (`replay_precheck` refuses otherwise, `RUNTIME_DIGEST_AMBIGUOUS`);
  the market has every month of the development window; every contract's coverage can be read.
  Report any missing item through the coverage disposition above.
- A line on the pool replays with `--lifecycle-bundle lifecycle-<its market day>`, so delisted
  contracts get Binance's PRE_CLOSE and CLOSE clocks (a runner argument). Before its first
  replay, when `evidence_export` refuses that bundle (`UNKNOWN_BUNDLE`), write it yourself, without
  asking: `market_lifecycle` with `market_day` and `check` rereads the newest earlier bundle's
  notices; each contract it lists `uncovered` with a halt after that bundle's market day needs the
  code of its official Binance delisting or relaunch notice (any site may help find a code; the
  product reads only Binance's). A ledger with no lifecycle bundle yet (each new generation) is
  refused `LIFECYCLE_INPUT`, `missing` naming every halted contract: first take into `notice_codes`
  the codes of the newest earlier line's newest lifecycle bundle, from its notice files'
  `binance-<code>.json` paths in `evidence` (`ledger_sql` with `line`), that bundle's market day
  standing for the earlier one's above; with no earlier line (`LINE_NOT_FETCHED`), every contract
  `missing` names needs its notice's code. Add each to `notice_codes`, check again, then call it without
  `check`. `NOTICE_PENDING` names the codes market-import still fetches: call again after a
  minute. The product
  sets every clock; one still uncovered keeps the clock its data end gives. Paper and Live receive no
  PRE_CLOSE yet (#4093).
- For a source that reads open interest or long/short ratios (`--metrics`), also read
  `coverage[].metrics`: a month of the trading window with no file refuses the replay
  (`METRICS_MISSING`) and is a missing month in the disposition above. Missing days and rows and empty
  ratios are input facts. Report them by contract and month beside the ratio the source reads; months where that
  ratio is mostly empty are a gap on an input value the strategy reads (part 4 above).
- The market-import service imports without asking; the user authorized it. It keeps bars through
  the last closed day, and for its contracts the metrics daily and the aggTrades of each closed month
  (quotes are inferred from them at export), over the range `market_follow` last set. For what it
  keeps, never offer a manual import. `market_import_state` reads the range (`scope`) and its latest
  round (`status`: `kinds` by contract, `caught_up`, `lagging` or stopped; months it `skipped` are
  archive gaps no import fills). Other contracts
  and kinds, and months before its range, you add with `market_follow`: at once for what the line
  already uses, a new contract or kind only with a chosen line's start. A call replaces the range: start from `market_import_state`'s `scope`
  and only widen it, never narrow what the user authorized. Bars of a month the market holds take
  no added contract (`MONTH_EXISTS`), so name the contracts `market_coverage` holds.

## Inferred quotes and low activity

Coverage and import diagnostics establish input availability and integrity, not suitability for
liquidation research. In the aggTrades model, each bid or ask is carried until a trade updates it
(or a crossing forces the stale side one tick away). Sparse trades can leave an old inferred price;
the resulting liquidation error can go either way. Minute decisions do not validate intraminute
liquidation inputs. A native replay passing does not establish that those inputs represent the book.

- Judge suitability by research-round's execution rule: the source's designed distance to
  liquidation against the measured error of the inferred quotes.
- Name the actual contract, UTC period and intended use (including leverage/exposure and the
  liquidation scenarios), with the pinned market day, quote rule and runtime identified. Do not
  extend BTC evidence, a sampled day or an earlier period to other contracts, unsampled periods or
  a different use. Reuse evidence only within its demonstrated scope; low activity alone is not a
  blanket ban or a reason to repeat a completed, applicable comparison.
- Use independent observed bid/ask evidence where available: report its source, time semantics,
  coverage and discrepancies. In matched native replays, change only the quote input and compare
  liquidation occurrence, timing, price and account results; no liquidation in the sample validates
  nothing outside it. Record the readings with their source identity (URL, checksum, coverage,
  alignment rule, market day and quote rule) in an evidence bundle (`evidence_add`), never an
  original a public archive serves by checksum or one whose terms forbid redistribution.
- Trade-gap p99/max and activity are diagnostics, not an acceptance threshold. Do not invent a
  freshness cutoff, classify a contract as safe from an uncalibrated number, expire quotes or
  synthesize replacements to make the comparison pass.
- Missing suitability evidence limits liquidation claims; it does not block the replay. Report the
  exact contract/interval/use that is unverified, what was actually checked and which liquidation
  claims it prevents, and continue with the claims the evidence supports. Keep technically
  runnable coverage separate from demonstrated suitability; do not label a data evidence gap as
  candidate failure or silently mark existing product measures ineligible.
