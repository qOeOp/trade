# Report template

The fixed sections of a report you write on one run or on a comparison of two runs, in this order.
Values come from `replay_report` with `trial_id` and `hypothesis_compare` with `registration` and
`trial_id`, the development gate from `research_status`; detail tables you compute (`nautilus-report-analysis`) go under their section.

Open the report with one line, before the sections: the development gate (deflated Sharpe at the
effective trial count, `development_passes`) and the raw development Sharpe (in a comparison, the
candidate's) and its main reason; only a plateau passes the gate.

| Section | Single run | Comparison |
|---|---|---|
| Identity and eligibility | Run identity, economic-evidence eligibility and its reasons, the trials behind it | Both identities, comparability, the trials behind it |
| Test result | — | Effect, interval, p (not grid-adjusted) and the test conditions |
| Performance | Annual return, MARK maximum drawdown, plan win rate, Sharpe | Both sides and the difference |
| Profit sources | Price, commissions, funding, unrealized at the end | Difference of the four |
| Size and sizing timing | Average exposure, return per unit of exposure, level and timing terms, exposure in rising and falling months (labels of the basket's list, no BTC version), annual return over drawdown | Difference of each |
| Costs | Breakeven fee multiple, daily turnover | Difference of the same |
| Instruments and direction | Top five contracts' share of absolute PnL, long and short apart | Difference of the same |
| Market exposure | Slope and intercept against the equal-weight basket (the list its `definition_note` names) and the BTC perpetual; a candidate trading BTC alone reads `alpha_btc` first | Slope difference and intercept difference, read in the same order |
| Periods | Share of profitable months, remainder after removing up to five daily log contributions in the total's direction (largest for nonnegative total, smallest for negative total) | Share of months won, same trimming applied to paired daily log differences |
| Volatility regimes | High- and low-volatility days (labels of the basket's list, no BTC version): count, mean and summed log return | Difference of the same |
| Trade structure | Cycles, win rate, average win and loss, expectancy per trade, holding time, exit categories | Difference of the same and the split of the expectancy difference |
| Entry orders | Entry orders, share of them filled | Difference of the same |
| Trade pairing | — | Coverage, removed and added trades, difference on the same opportunity |
| Drawdown | Maximum drawdown, duration in days, dominant contract in the drawdown interval | Difference of the same |
| Prediction check | — | Whether each registered prediction has the same sign |
| Limitations | Deduplicated list of limitations | Both sides' limitations, merged and deduplicated |

Write every run or comparison report with all the sections of its column, in this order; — marks
a section that column does not have: write no heading for it. Keep an empty section and write why it is empty; never drop one.
