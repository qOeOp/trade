# Recommendation and review

Recommendation selects candidates; priority judgments select experiments. Write a
recommendation at REVIEW_DUE or when the recommended candidate changes; a per-run interpretation and
priority do not require one. Review changed conclusions, competing explanations and the information
another experiment can add.

## Readings

Each candidate's readings come from `replay_report`, `hypothesis_compare` and `research_status`: its
development deflated Sharpe and `development_passes`; annual return with its `annual_return_interval`
and maximum drawdown; each development year's return and its sealed MARK drawdown
(`mark_max_drawdown`, never recomputed), the worst year and the return
without the best year (`dev_years`), and under two years the worst quarter and the return without
the best quarter (`dev_quarters`); with several contracts, `net_without_top_instrument`; Sharpe;
plan win rate; costs, and in each year of `closed_by_year` fill commissions less reported funding as a
share of `price_pnl_usdt` (gross price P&L; the one ratio of reported sums read here, none where that is
not positive); capital use and exposure; the profit mechanism and its profit-source split;
and the uncertainty against its control (or the comparison's diagnosis). A reading the product left
empty, or that needs a missing exposure table, stays empty with the reason; never estimate it or
show a number the reports do not have.

## Trials

Your message with a recommendation or report gives the trials behind it from `research_status`
(`multiple_testing`: `effective_trials` to `trials_with_sweeps`, every line's trials and declared offline
variants on the contract over an overlapping window), and names the other lines (open or closed) whose windows
overlap. It gives the recommended run's deflated Sharpe range beside them, both ends, and its development
gate, read on the effective-trials end alone (`deflated_sharpe`, `development_passes`; no other bar;
[ratios](../../nautilus-report-analysis/references/ratios.md)).

## Recommendation

Use research status at the cited commit for counts and its full comparison table, including older
candidates and other lines. Never reconstruct counts or progress from memory. Comparable candidates are
those with economic evidence on the line's identity, whichever line ran them, not merely passed audits; runs of another
identity are history, never ranked against it. Compare them all. Its
subject is the recommended candidate, and its body weighs the recommended candidate and each comparable candidate whose evidence
or availability changed since the last recommendation whose body is not that one sentence (at the first, every one in `candidates` and each
other line's run the table marks non_dominated) on these readings, naming measures and trials but
never their numbers, which your message to the user gives under the reports' names; it cites that recommendation for
the rest instead of restating it. When the recommended candidate stays and no changed candidate
overtakes it, one sentence is the whole body: `Unchanged since judgment N:`, why no changed candidate
overtakes it, and any candidate that lost its evidence or availability. N stays the last recommendation whose
body is not that one sentence, so the next full one weighs everything changed since N. Among candidates that differ only in constants
and that their comparisons leave undistinguished, recommend one whose neighbours on each changed
constant also hold up, not the highest reading, and give the neighbours' range of Sharpe and annual
return beside it in your message, not the body. Among any candidates their comparisons, and for
constants that neighbour rule, leave undistinguished, prefer the lower cost share and the one fewer revisions from the line's root (its
`candidate` parent chain in `research_graph` for the line), stating the trade-off where they disagree:
costlier variants and longer searches lost more out of sample. Your message gives each recommended
candidate's depth. State trade-offs and retained references; invalid or diagnostic-only runs stay separate and are
not recommended.

A candidate whose `fee_stress.breakeven_fee_multiple` is below about 1.5, or whose
`cost_basis.slippage_stress` annual return at 2 bp per side is at or below zero, gets a
lower-turnover variant registered before it is recommended. When a candidate's
`capital.participation` counts fills `above_volume`, its recommendation cites that count and either
reruns it under `quotes` execution or states that those fills are not credible.

Before recommending a candidate, replay a buy-and-hold reference with `replay_explore`: a workspace
draft that buys the candidate's contracts at trade start in equal parts of the starting equity
and holds them to the end, under the candidate's runner arguments, so the runner charges its fees
and funding. A changed image alone does not repeat it: cite the earlier trial. Give its annual
return and MARK maximum drawdown beside the candidate's under Market exposure, named as an unverified exploration. It is never a registration's control or economic
evidence; return beyond market exposure is read from the candidate's market intercepts
(`alpha_basket`, `alpha_btc`) and their standard errors, `alpha_btc` first for a candidate trading
BTC alone. A recommendation written while lines wait on the user's choice (research-start) replays
nothing: it cites existing results and says the reference has not run; it runs after the choice.

The table's non_dominated set is neither eligibility nor a ranking or gate.
