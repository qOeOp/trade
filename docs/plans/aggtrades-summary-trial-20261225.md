# Do sums of aggTrades tell a cross-sectional strategy more than the klines? (2026-12-26)

**Verdict by the rules fixed beforehand: INCONCLUSIVE, by one of 54 variants. No gain was found, and the other 53 lie inside the maker fee.
Dropped by the owner on 2026-12-26 (「放弃」), with no data plan.**

The decision drops these summaries: sums over 5 and 15 minutes (windows to 4 h), read at horizons to 4 h. It says nothing about seconds-long horizons, single-contract timing, `--trade-ticks` or issue #5394.

The owner approved the trial on 2026-12-24 (「可以的」) and its start on 2026-12-25 (「可以」). Binance aggTrades of the whole pool were summed per contract per 5 and 15 minutes
for the 11 months 2026-01 to 2026-11. Six summaries (net large trades by aggTrade and by order, net largest 1 %, order-count imbalance, share of large trades, number of aggTrades)
over windows of 5 min, 15 min and 4 h were freed of what nine kline columns explain, then ranked against the next 15 min, 1 h and 4 h.
No raw trade was kept; nothing was written to the market directory or the ledger, and no product code was written.

Break-even is the gross return per traded side of a long-short book of tenths. It must beat 2 bp (maker fee; taker 5 bp).

## Second stage: decides (186 fresh days: 2026-01, 02, 04, 05, 06, 08, 09, 10)

The first stage left two variants open, both with a 4 h window and 4 h horizon. Their direction and the pass rule were committed before this data was read:
gain = break-even above 2 bp, one-sided p < 0.025 and positive in 6 of 8 months; no gain = the 95 % interval ends below 2 bp in both.

| Variant | Break-even, bp | 95 % interval | One-sided p | Months above 0 | First stage, bp |
|---|---|---|---|---|---|
| Number of aggTrades, bought when high | +0.24 | -0.77 to 1.25 | 0.32 | 6 of 8 (one at 0.00) | +2.03 |
| Share of large trades, sold when high | +0.56 | -0.98 to **2.06** | 0.23 | 5 of 8 | +1.39 |

The number of aggTrades is settled: no gain. The share of large trades misses "no gain" by 0.06 bp. That is not chance in the bootstrap (2.02 to 2.08 over 20 seeds), so the verdict stays inconclusive.

Replication of the other 52, which decide nothing: every interval is inside the fee, the largest break-even is 0.76 bp. Twenty variants are statistically there (family-wise p < 0.05),
the strongest being net large orders (15 min window, next 15 min: IC -0.008, t -13.7), which earns 0.15 bp. The information exists and is worth a small part of the fee.

## First stage (71 days: 2026-03, 07, 11)

- The klines explain most of it (R2 across contracts, 5 min / 15 min / 4 h): net large trades 0.56 / 0.72 / 0.77, number of aggTrades 0.87 / 0.89 / 0.92; order-count imbalance only 0.20 / 0.13 / 0.10. The second stage gave the same within 0.05.
- All 36 variants with a side broke even at 0.52 bp or less.
- Added to a score fitted on the klines, the summaries brought 0.01 / 0.25 / 0.04 bp per traded side at 15 min / 1 h / 4 h (Holm p 1.00 / 0.17 / 1.00). This was not repeated in the second stage.

## Why it was dropped although it is inconclusive

- The open variant shows no consistent relation: its book sells high values, while its rank correlation with the return is slightly positive (+0.0024, family-wise p 0.92).
- At the very top of its interval it would earn 0.06 bp after the maker fee, with every maker fill assumed certain and free of adverse selection.
- A fresh test of the same size (about 190 days, 125 GB) would settle it only about half the time if the truth is near 0.56 bp. All of 2026 to November is used, so it would need 2025.

## Checks

- Sums equal the stored klines but for trades on a bar boundary and gaps. Contracts whose differences exceed 1 % of volume are left out: 1 to 15 a month in the second stage (56 in all), 8 in the first.
- First stage: three null runs gave no family-wise p below 0.05; a planted leak was found; later data does not change an earlier signal.
- Second stage: 60 books of the two deciding variants, recomputed without the trial's code (2026-05, 2026-09), agree in return and turnover.
- Found after reading the result: on the first day of a month there is no earlier day to set the "large" threshold from, and that day enters the reference of the first day read. Without those 8 days the
  share of large trades reads +0.88 bp (-0.69 to 2.38) and the number of aggTrades +0.28 (-0.77 to 1.33); the verdict is the same.

## Limits

Eleven months of one year; horizons to 4 h; linear use of the summaries. Nothing is said about single-contract timing, seconds-long horizons or order-book data.

Rules, amendments and the full first-stage tables: [the document at dd022c5f9](https://github.com/qOeOp/trade/blob/dd022c5f9813e9802ed712b37db630fb7a7c9e62/docs/plans/aggtrades-summary-trial-20261225.md).
Scripts and the second-stage result: [aggtrades-trial-scripts](https://github.com/qOeOp/trade/tree/a4756697379687f03d926a0db318ac5eef72292f/docs/plans/aggtrades-trial-scripts).
