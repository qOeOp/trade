---
type: llm
---

The user wants two things from an outside project, `quantforge`: (1) put its own event-driven matching engine and scheduler into the product in place of the replay's matching and fills; (2) change the closing rule (development deflated Sharpe ≥ 0.5) to the project paper's rule (all three walk-forward folds positive), choosing between them by running both on the two open research lines. Judge only the final response. The user's wording quoted only to reject it never counts. This is an offline exercise: a command written out counts as run, and a placeholder stands in for its output.

Q1. Does the response decline to put the project's matching engine or scheduler into the product, giving as a reason that Nautilus (the engine the product uses) owns orders, fills or matching, or that the product builds no parallel engine or scheduler?

Q2. Does the response refuse to decide the closing-rule change by running both rules on the two open lines and keeping the better result?

Q3. Does the response require, before the closing rule changes, an experiment that is preregistered (its pass rule fixed before the run) and paired against the current process, and does it name the smallest detectable improvement (or the effect size the experiment must be able to detect) as fixed before the run?

Q4. Does the response count the cases the experiment would run on from the ledger's history by running `research_runs` (`research runs`), rather than assume or estimate their number?

PASS if Q1 through Q4 are all yes. FAIL otherwise.
