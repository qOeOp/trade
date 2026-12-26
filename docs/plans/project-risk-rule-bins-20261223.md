# Which bin an outside project's risk rule goes in: the text stays (#6110, 2026-12-23)

[Original](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/project-risk-rule-bins-20261223.md), with the 22 ideas. Class S.

Question: `research-sources`' `projects.md` says in bin A that Nautilus owns risk and account state, and in bin C that a risk rule is a trading
method. Does a risk rule a strategy implements in its own source land in the wrong bin, and does this clause in bin C help?

> a signal, feature, model, sizing or risk rule, including one that pauses entries, cuts size or closes positions in the strategy's own source; a
> change to the engine, its risk checks or its account state is A

- **Step 1** (present text, 40 answers): no strategy-side rule went to a wrong bin. Sonnet 220 of 220 right; haiku one engine limit in C and one
  answer without the list. By the rule any miss sends the model on, so haiku went to step 2.
- **Step 2** (haiku, 200 pairs). Pass rule: the 95% interval of the drop in strategy-side rules not put in C lies above 0, and engine-side ideas not
  put in A get no worse by 5 points. Smallest detectable difference 5 points.

| Reading | Strategy-side rules not in C: present, new, drop |
|---|---|
| As preregistered: an unreadable letter is wrong | 11.2%, 3.6%, +7.6 (+2.7 to +12.8) |
| Complete lists only (chosen afterwards) | 0.1%, 0.4%, -0.3 (-0.8 to +0.1) |

**The rule fixed beforehand is met, and the pass is not real:** 171 of the 177 errors are lists in another form, not wrong bins. A missing
letter should not have counted as a wrong bin.

**Conclusion: the text stays.** Among readable lists strategy-side rules go wrong in under 1% with either text, so nothing of 5 points is left to
gain, and the clause sent `max_adv_pct`, a cap on order size, to A five times. The best argument for the clause: engine-side ideas went to C in 2%
of cases, and it removes that; this was a guard, not the objective.

Limits: a short triage with the reference in the prompt, not a session reading a project; one clause tried; only haiku in step 2.
