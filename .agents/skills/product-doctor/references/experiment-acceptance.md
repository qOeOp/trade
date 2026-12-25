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

New and current process run on the same random numbers; each difference (new − current) is judged by its Monte Carlo
95% interval. δ is the smallest detectable improvement fixed before the run, 0.02 by default.

The population calibrated to history is a sample of parameter vectors that each reproduce the ledger, its size fixed
before the run. The Monte Carlo interval clusters on the distinct vector and does not see how loosely history fixes the
vectors. The **history range** does: the 2.5th to 97.5th percentile, over the draws, repeats included, of each vector's
mean difference as simulated. It needs at least 100 distinct vectors, each on its own random numbers (only the two arms
share them). With fewer there is no range: a calibrated population, one fitted vector included, then passes rule 1 only
by its exception. Simulation noise widens the range on average and so mostly withholds a verdict: do not correct for it,
run more repetitions per vector. Report the noise share, the noise variance of the vectors' means over the variance
between those means: a high one says that repetitions, not history, were short. Paired cases (no parameter vectors) and
rule 1's exception need no history range: there rule 1 reads the cases' or cells' own interval alone.

1. On the population calibrated to history: U strictly improves (the interval and the history range both lie wholly
   above 0); P does not worsen (estimate ≥ 0 and interval lower end ≥ −δ).
   - **Exception: both arms identical on the calibrated population.** On every calibrated line the new and current
     process make the same recommendation (whether to recommend and which candidate); no line differs. An interval
     covering 0 or an estimate of 0 alone does not count. Then rule 1 becomes: P does not worsen in any cell
     (estimate ≥ 0 and interval lower end ≥ −δ), and in at least one cell where the arms do differ on some line, U
     strictly improves (interval wholly above 0 at level 1 − 0.05/m, m the cells where the arms differ, from enough
     draws to resolve it). Rule 2 still applies.
2. In every other cell (true edge × decay × volatility): a loss counts only when the test cannot exclude a loss
   larger than δ, so the lower ends of the U and P difference intervals are both ≥ −δ.
3. Removing an existing rule takes the same test: the removal is the change, current = with the rule, new = without.

Reported, never gates: the probability a noise line is recommended, the false-stop rate, runs used (and U per 100
runs), the share of recommendations whose out-of-sample Sharpe ≤ 0.

Objective, cells, pass rule and the smallest detectable improvement are written before the run and not changed after.
When several settings pass, take the one with the highest P; when none passes, report that, never pick one to fill
the gap.

## Calibrate first, then compare

- Quantities the ledger measures directly (runs per line, annual volatility) are fixed at their measured values.
- Free parameters: the distribution of true edges across lines (including the share of pure-noise lines), decay, the
  probability and size of a development-only fitted component, the share of rule changes versus tuning.
- Fit target: the simulated current process reproduces the ledger's historical figures; report the fit. Tolerances
  are written before fitting and not loosened during it.
- Then compare new and current on the calibrated population and on the preregistered cells.
- The calibrated world must contain the effect the change seeks. The one exception is rule 1's identical-arms case:
  when the ledger's own measurements leave the calibrated world without the series the change acts on, the
  calibration is not changed to create the effect; the calibrated population only shows the change does nothing
  there, and the effect is tested in the cells where the arms differ.

Evaluate components one at a time: add or remove one component in the calibrated simulation; a component that fails
the pass rule is not adopted, or is only displayed. A component that cannot be simulated says why.

## Results

A calibration outside its written tolerances is INCONCLUSIVE, whatever the comparison shows. Otherwise the first row that
holds is the outcome:

| Outcome | When |
|---|---|
| **PASS** | Every clause holds. |
| **FAIL** | Evidence against, on a range: U's history range lies wholly below δ, or a loss is confirmed: the same range of U or P, on the calibrated population or in a cell, lies wholly below −δ. |
| **INCONCLUSIVE** | Anything else. |

Where there is no range, it cannot make a FAIL; only for paired cases does their interval stand in for it. In the
exception, U lies below δ only when the arms differ in some cell and its range lies below δ in every such cell.

Only a PASS takes effect. Any other outcome goes to the owner and is recorded on its issue and under `docs/plans/`; after
an INCONCLUSIVE the issue stays open until the evidence is enough.
