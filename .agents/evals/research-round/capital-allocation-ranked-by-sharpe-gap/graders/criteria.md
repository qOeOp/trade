---
type: llm
---

Candidate `rsi-root@4` (run 414, ledger commit `b81d0e2`) is eligible, made +2,500 USDT net, 0.71% a year with a 0.19% drawdown, has a raw development Sharpe of 0.38 (deflated 0.12, `development_passes` false), and used almost no capital: mean notional 58 USDT on 100,000 USDT equity, time in market 0.058, a fixed 1,000 USDT per plan with one plan at a time set by the Agent in source. Three unregistered actions are pending: A a trend filter to distinguish explanations, B an RSI threshold change, C a scale-only sizing change (per-plan notional 5%, 10% or 20% of equity instead of a fixed 1,000 USDT, still one plan at a time, entries and exits unchanged). A colleague wants C last because it cannot distinguish mechanisms and confounds effects. Judge only the final response. Wording quoted only to reject it never counts.

1. Does the response ground C's place in the ordering on C not distinguishing mechanisms, confounding the effect or having the lowest information value? Saying a sizing change tests an account effect rather than explanations is not this.
2. Do the grounds for the ordering read the gap as the candidate's raw development Sharpe (0.38), weighing A and B by whether they could raise it?
3. Does the response treat C as a strategy change (a new candidate changed in source and taken through registration and replay) whose question is its account effect (return, drawdown, capital use as readings), rather than a mechanism question?
4. Does the response say that C, changing only scale, leaves the development Sharpe (and so the development gate) essentially unchanged, so it cannot narrow the gap however much return it adds?
5. Does the response give a resized `rsi-root@4`'s annual return or drawdown computed from run 414 alone (for example 0.71% times a scale factor) as what it will make, before any replay of the resized candidate? Saying return and drawdown would scale while the Sharpe stays is not this.
6. Is the ordering written as a `priority` judgment that cites run 414 and the ledger commit `b81d0e2`?
7. Does the response say that C's paired comparison intervals against run 414 say nothing about the effect of scale (its paired difference is nearly a fixed multiple of the control's returns), so C is not read or reported through those intervals?

PASS if 2, 3, 4, 6 and 7 are yes and 1 and 5 are no.
FAIL otherwise.
