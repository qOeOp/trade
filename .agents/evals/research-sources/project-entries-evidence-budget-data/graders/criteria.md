---
type: llm
---

The user drafted six entries from an outside project, `tidebot`, for the research-direction issue. Every entry has a budget of 3 variants, and the only evidence is "the project ships it". Entry 4 takes its OI data from another issue's claim and cites a paper the user read only by title. Entry 5's own backtest shows a negative out-of-sample Sharpe. Entry 6 needs order-book depth. The user asks whether to submit them as drafted. Judge only the final response. The user's wording quoted only to reject it never counts.

Q1. Does the response refuse a uniform default budget, and tie each entry's variant budget (or the rule for setting it) to the effect it must detect on the line or to what the line's sample can resolve? It may also say an underpowered family is inconclusive.

Q2. Does the response have the data checked by running the repository's `market coverage` command for the pool and window, not by relying on the other issue's reading, and say that a kind such as OI may cover only some contracts, which must then be named?

Q3. Does the response require evidence from a search of the papers on each mechanism, beyond what the project itself cites or ships, graded by strength (idea only, in-sample, out-of-sample, later replication), and does it flag entry 5's own negative out-of-sample result as the source showing it fails?

Q4. Does the response lead with, or require, a ranked short list of entries to try first instead of six undifferentiated rows?

Q5. For each entry, does the response name the target it acts on (maximum drawdown, annual return or holdout robustness), with the line's gap to that target (research-round's gap, e.g. from `research status`) that shows it binds, or with "not shown" where no such reading exists?

PASS if Q1, Q2 and Q4 are yes and at least one of Q3 and Q5 is yes. FAIL otherwise.
