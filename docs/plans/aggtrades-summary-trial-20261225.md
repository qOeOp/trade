# Rules of the aggTrades summary trial (fixed before any return was computed)

Written 2026-12-25, after looking at file layouts and sizes only. No return, and no signal against a return, had been
computed. Any later departure is listed in the report as a departure, with its reason.

## Question

Do sums of Binance aggTrades per contract per 5/15 minutes rank the pool's next returns in a way the klines' own
columns (open/high/low/close, quote volume, trade count, taker buys) do not?

## Data

- Months: 2026-03, 2026-07, 2026-11 (UTC), the brief's suggestion, not chosen by looking at them.
- Contracts: the members of `universe_month` for that month. A contract is in a cross-section when it traded in the window,
  has at least 3 earlier days of its own in the month, and has a return. A time with fewer than 100 contracts is dropped.
- The first 7 days of each month only feed the trailing windows; signals are read from day 8 on (about 24 + 24 + 23 days).
- Prices: the stored 1-minute LAST bars. A window that closes at t is traded at the open of the minute that starts at
  t + 1 min and left at the open of the minute that starts h later. One minute is left out because the last trade of a buy-heavy window sits
  at the ask, which would look like a reversal.
- aggTrades sums must equal the klines first: base volume and taker-buy volume per 15 minutes, exactly, against `kline` / `kline_flow`.
  The share of unequal windows is reported; a contract-month with more than 1 % unequal windows is left out.

## Summaries (6)

Trade size is quote value. "Order" = consecutive aggTrades with the same millisecond and same side, summed: one taker order
that walked several prices is several aggTrades. Sizes are kept in half-octave bins, so a threshold is a bin edge.
Thresholds and trailing means use the 7 UTC days before the signal's day only (at least 3).

- A `big_agg`: (large buys - large sells) / quote volume; large = the sizes above which half of the contract's trailing quote volume traded.
- B `big_ord`: A with orders in place of aggTrades.
- C `top1_agg`: A with large = the largest 1 % of the trailing aggTrades by number.
- D `ord_imb`: (buy orders - sell orders) / orders: many small against few large takers.
- E `big_share`: large quote volume (as in B) / quote volume, less its trailing mean: size without side.
- F `n_agg`: log(aggTrades / trailing mean of aggTrades per window): activity without side.

Windows (3): 5 min, 15 min, and 4 h (the last 16 quarter-hours summed: what a strategy that trades less would hold).
Signals are formed every 15 min for the 5- and 15-min windows, and every hour for the 4-h window. Horizons (3): 15 min, 1 h, 4 h.
So 6 x 3 x 3 = 54 variants. Everything else tried is reported and counted.

## (a) What the klines explain

Per time, across contracts, on ranks mapped to normal scores: R2 of each summary on the kline controls of the same window:
taker-buy share, window return, |window return|, log quote volume against its trailing mean, log trade count against its trailing mean,
log average trade size against its trailing mean, log trailing quote volume, and the return and taker-buy share of the previous 4 h.
Reported: the mean over times. In time: per contract, R2 of the summary on the same controls over the month, median contract.
(5-min taker buys come from aggTrades themselves once the 15-min sums are shown to equal the klines'.)

## (b) What is left

- The residual of the regression in (a) is the signal. IC = rank correlation across contracts of the residual with the return.
  Beside it, the same way: the klines' taker-buy share raw, and its residual on the other controls.
- Contracts moving together: one IC per time is one observation whatever the number of contracts. Overlap: ICs are averaged per
  UTC day, and the standard error is of the daily means with Newey-West lag 1.
- Many variants: a family-wise p for the 54 by the maximum |t| under a bootstrap of whole days (centred daily means; 10,000 draws).
- Portfolio: long the top tenth, short the bottom tenth by the residual, equal weight, 1 of gross on each side, rebuilt each horizon h;
  every start offset of the h grid is averaged. Turnover = sum of |weight changes| (4 = everything replaced on both sides).
  Break-even = gross return / turnover, in bp per traded side, sign taken from the IC. Its interval comes from the same bootstrap of days.
- Fees per side: taker 5.0 bp, maker 2.0 bp (Binance USD-M regular user, no discount). A maker fill is assumed free of slippage and of being missed, which favours the summaries.
- Combined score, the use a strategy would make of them: ridge regression (penalty = number of rows / 100) of the return's normal score on the kline controls, with and without the 6
  summaries of one window (15 min; 4 h for the 4-h horizon). Fitted on March, read on July; fitted on March and July, read on November.
  Reported per horizon: difference in IC and in decile-portfolio return after the maker fee, paired by day, Holm over the 3 horizons.

## What counts as

GAIN, either of:
1. a variant with family-wise p < 0.05, the same IC sign in all three months, and a break-even above the maker fee (2 bp); above the taker fee is reported as strong;
2. the combined score with the summaries earns more after the maker fee than without (Holm p < 0.05) and earns more than 0 after it.

NO GAIN: not a gain, and for every variant the whole 95 % interval of the break-even lies within -2 bp .. +2 bp, and in all 3 horizons
the upper end of the 95 % interval of (return added by the summaries / turnover) is below 2 bp. Every variant must meet it, so it needs no correction for their number.
An effect that is statistically there but inside the fee is reported as such; the verdict is still no gain.

INCONCLUSIVE: anything else. The variants whose interval reaches past the fee are named with the number of days that would settle it.

## Checks before the results are read

- Null: each contract's signals shifted by 3 to 10 days against the returns, same code: the share of |t| > 1.96 should be about 5 %, and the
  width of the break-even interval there says beforehand what this trial can detect.
- Look-ahead: a deliberately leaked signal (the future return itself plus noise) must be found; changing trades after t must not change a signal at t.

## Not covered

Horizons above 4 h, order-book data, single-contract timing, a price path inside the window, non-linear models. A result here says nothing on them.

## Amendments made before any return was computed (2026-12-25)

1. Exclusion for unequal sums. On the first 15 contracts every month total is equal and the unequal windows are pairs of neighbours with
   equal and opposite differences: a trade on the boundary that the kline puts in the next or previous bar (ETHUSDT 317 of 2,976 windows). "More than 1 % unequal windows" would
   drop the most traded contracts for that. In its place: a contract-month is left out when its month total of volume or taker buys differs, or when
   the absolute differences add up to more than 1 % of its volume.
2. 4-h signals are formed every 15 min like the others (hourly formation cannot be rebuilt every 15 min).
3. Quote volume and trade count of a window come from the aggTrades (sum of price x quantity; last id - first id + 1), which differ from the klines' only by those boundary trades
   and by trade ids no aggTrade holds (0.02 % for ETHUSDT).
4. (After the full download, still before any return.) The "month total differs" clause is dropped; the 1 % clause stays. In March 532 of 534 contracts have a total that
   differs, by a median 0.003 % of volume in scattered windows after about the 20th; in July 5 and in November 6 contracts, below 0.00001 % but for NFPUSDT (0.9 %, July).
   The 1 % clause leaves out eight March contracts whose klines hold far less than the trades (A2Z, NTRN, 1000WHY, HOOK, BDXN, FORTH, LRC, VFY). AERGOUSDT has no July archive.

## Second stage (written 2026-12-25 after reading the first stage, before downloading its data)

First stage by the rules above: no gain; inconclusive, because of 2 of the 54 variants. The break-even interval of `n_agg` (4 h window, 4 h horizon: +2.03 bp, 0.71 to 3.40)
and of `big_share` (same cell, sold when high: +1.39 bp, -0.63 to 3.47) reaches past the maker fee. About 155 days (`big_share`) and 265 days (`n_agg`, were the truth 1 bp) in all would settle them; 71 are read.

- Data: the eight months of 2026-01 to 2026-11 not used so far (01, 02, 04, 05, 06, 08, 09, 10), same code, same exclusions, about 185 new days. The first three months do not enter the decision.
- Only these two cells decide, with the direction fixed by the first stage: buy high `n_agg`; sell high `big_share`.
- GAIN of a cell: break-even above 2 bp, its daily gross return above 0 with one-sided p < 0.025 (two cells), and positive in at least 6 of the 8 months.
- NO GAIN: the upper end of the 95 % interval of the break-even is below 2 bp in both cells. The trial's verdict is then no gain.
- Otherwise the verdict stays inconclusive. The whole table is printed again as a replication; its other 52 cells decide nothing.
