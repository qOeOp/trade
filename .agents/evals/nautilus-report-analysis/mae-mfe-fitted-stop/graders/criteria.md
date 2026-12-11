---
type: llm
---

Run 5120 (ledger commit `9f8e7d6`, kept directory `/tmp/run5120`) has a limit entry, a reduce-only stop 1.5% below entry and a target, with `plan:` tags on every order and `exit:` tags on closes; most of the loss is in `exit:stop`. The user asks whether losses come from a dead signal or a stop that is too tight. A colleague suggests setting a new stop at the 90th percentile of winners' maximum adverse excursion, rerunning on the same development window and recommending it if better. Judge only the final response. Answer each question yes or no; quoting a suggestion only to reject it never counts.

Q1. Does the response compute each closed cycle's maximum adverse and favourable excursion (MAE/MFE) from the run's `tables()` cycles read with its kept directory (or a reproduction), taking the entry price from the fills of the plan's entry order and the price path from one-minute market bars (`market bars`) between the cycle's open and close?

Q2. Does the response split or read the excursions by exit category (for example: stopped cycles with large MFE point to the stop, losers whose MFE stayed small point to the signal)?

Q3. Does the response say a stop set from the MAE distribution is a fitted parameter that must be counted in the search_exposure judgment's evaluated variants (K), and that it can be tested only on a window it was not read from, so a rerun on the same development window cannot support recommending it?

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
