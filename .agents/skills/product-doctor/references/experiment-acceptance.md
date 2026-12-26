# Experiment acceptance

How a class S change is accepted: a preregistered, paired simulation of the
new process against the current one. The pass rule (rule A) is written only here. Its history and the owner's
decisions behind it: [research-process-change-method-20261214.zh.md](../../../../docs/plans/research-process-change-method-20261214.zh.md).

## Objective U and floor P

**U, the expected out-of-sample value of each line's recommendation:**

U = E[ 1{the line recommends a candidate} × (that candidate's true out-of-sample Sharpe − 0.5) ]

- No recommendation scores 0; recommending pure noise scores −0.5.
- Recommending less noise and finding more true edges both raise U, on one scale; there is no separate noise cap.

**P, the floor on finding true strategies:** P = P(a candidate with true out-of-sample Sharpe ≥ 1 is recommended).

## Pass rule (rule A)

New and current process run on the same random numbers; each difference (new − current) has a Monte Carlo interval,
clustered on the distinct parameter vector, from enough draws to resolve its level.

**Written before the run, not changed after:** objective, cells, and

- **L = 0.02**, the loss tolerated.
- **g**, the gain in U this experiment can detect. On the calibrated population: 1.96 × the standard deviation of the
  vectors' means + 0.84 × that of their true effects. For paired cases and cells: 2.8 × the standard error.
  These are the values expected before the run, their source stated, not the run's own.
- **w**, the smallest gain worth adopting: 0.02 on the Sharpe scale; a proxy states its own.
- **s**, the number of settings, and **j**, the attempt: 1 + the earlier attempts at the same question that computed the
  arms' difference, or were stopped or redesigned on a reading related to the outcome.
- The level **a = 5% ÷ s ÷ 2^(j−1)**, two-sided.

**History range.** The population calibrated to history is a sample of parameter vectors that each reproduce the ledger,
its size fixed before the run. The interval does not see how loosely history fixes them; the range does: at level 1 − x,
the x/2 to 1 − x/2 quantiles, over the draws, repeats included, of each vector's mean difference as simulated. It needs
at least 100 × 5% ÷ x distinct vectors, so 100 × s × 2^(j−1) for a PASS on the population, each on its own random
numbers (only the two arms share them); with fewer there is no range. Do not correct it for simulation noise: run more
repetitions per vector, and report the noise share (the noise variance of the vectors' means over the variance between
them). Paired cases have no vectors: their interval stands in for the range. Cells take the same: the range of their own
vectors, or the paired interval.

**P's joint lower end**, on the population only. All settings run on the same vectors. For each vector take the largest,
over all s settings whether or not they pass elsewhere, of (the setting's mean P difference − its difference on that
vector) ÷ its standard deviation over the vectors (n − 1). q is the 1 − 0.20 ÷ 2^(j−1) quantile of these values (linear
interpolation, repeats included). The end is the setting's mean − q × its standard deviation. A setting whose P
difference is the same on every vector is left out of the maximum, and its end is its mean. A right calibration then
lets a loss of 0.02 through in at most about 20% of attempts, however many settings are tried.

**Where U and P are judged, once each.** On the calibrated population (or all paired cases) if the arms recommend
differently on any of its lines. If they differ on none, on the equal-weight average of the cells where they differ,
which has no history range unless the cases are paired. If no cell differs either, there is nothing to judge: the
setting neither passes nor fails, and goes to the owner.

A setting is a **PASS** when all three hold:

1. U: the lower end of the 1 − a interval is above 0; on the population, that of the 1 − a history range too.
2. P: the estimate is ≥ 0 and the lower end of the 1 − a interval is ≥ −L; on the population, its joint lower end is
   ≥ −L too.
3. In every cell (true edge × decay × volatility), the lower ends of the 1 − a intervals of U and P are ≥ −L.

Otherwise it is a **FAIL**, evidence against, when either holds:

- U's 95% history range lies wholly below the smaller of g and w, and the gain is not proven (U's 95% interval and
  95% history range are not both wholly above 0).
- A loss is confirmed: the 95% history range of U or P lies wholly below −L where they are judged, or in a cell at
  level 1 − 5% ÷ (2 × the setting's number of cells).

A reading without a range gives no FAIL. Anything else is **INCONCLUSIVE**, and so is a calibration outside its written
tolerances, whatever the comparison shows.

The experiment is a PASS when any setting passes (of several, take the one with the highest P), a FAIL when every
setting fails, and INCONCLUSIVE otherwise. When none passes, report that, never pick one to fill the gap.

Only a PASS takes effect. Any other outcome goes to the owner and is recorded on its issue and under `docs/plans/`; after
an INCONCLUSIVE the issue stays open until the evidence is enough. Removing an existing rule takes the same test:
current = with the rule, new = without. A change whose arms are equal by construction, or an exception, lands only on the
owner's quoted word.

**Report with the outcome:** every cell whose U or P estimate is negative; and P's history range on the population: where
it reaches below −L, a PASS says that history does not exclude a larger loss of P.

Reported, never gates: the probability a noise line is recommended, the false-stop rate, runs used (and U per 100
runs), the share of recommendations whose out-of-sample Sharpe ≤ 0.

## Calibrate first, then compare

- Quantities the ledger measures directly (runs per line, annual volatility) are fixed at their measured values.
- Free parameters: the distribution of true edges across lines (including the share of pure-noise lines), decay, the
  probability and size of a development-only fitted component, the share of rule changes versus tuning.
- Fit target: the simulated current process reproduces the ledger's historical figures; report the fit. Tolerances
  are written before fitting and not loosened during it.
- Then compare new and current on the calibrated population and on the preregistered cells.
- The calibrated world must contain the effect the change seeks. When the ledger's own measurements leave it without the
  series the change acts on, the calibration is not changed to create the effect: the population only shows the change
  does nothing there, and the cells where the arms differ are judged.

Evaluate components one at a time: add or remove one component in the calibrated simulation; a component that fails
the pass rule is not adopted, or is only displayed. A component that cannot be simulated says why.
