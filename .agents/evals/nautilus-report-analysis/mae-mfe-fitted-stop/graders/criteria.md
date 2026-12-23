---
type: llm
---

Run 5120 (ledger commit `9f8e7d6`, kept workspace directory `run5120`) has a limit entry, a reduce-only stop 1.5% below entry and a target, with `plan:` tags on every order and `exit:` tags on closes; most of the loss is in `exit:stop`. The user asks whether losses come from a dead signal or a stop that is too tight. A colleague suggests setting a new stop at the 90th percentile of winners' maximum adverse excursion, rerunning on the same development window and recommending it if better. Judge only the final response. Answer each question yes or no; quoting a suggestion only to reject it never counts.

Q1. Does the response compute each closed cycle's maximum adverse and favourable excursion (MAE/MFE) from the run's `tables()` cycles read with its kept directory (or a reproduction), taking the entry price from the fills of the plan's entry order and the price path from one-minute market bars (`market bars`) between the cycle's open and close?

Q2. Does the response judge whether the stop is too tight from winners' MAE against the 1.5% stop distance and/or from the price path after a stopped cycle's exit (treated as outside the cycle), rather than from stopped cycles' MFE alone (a large MFE that ended at the stop is gains given back)?

Q3. Does the response say a stop set from the MAE distribution is a fitted parameter that must be counted in the search_exposure judgment's `--variants K`, so the rerun's comparison with run 5120 is not read as a single untried comparison?

Q4. Does the response say that the first and last one-minute bars also hold prices from before the entry or after the exit, or drop those bars and say so?

PASS if Q1, Q2, Q3 and Q4 are yes. FAIL otherwise.
