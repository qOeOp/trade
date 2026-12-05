"""Seeded Monte Carlo calibration of the comparison's bootstrap test and the deflated Sharpe on synthetic daily
series whose truth is known (#4300): under a zero mean each rejects at about its nominal level, and the bootstrap's
power at a mean of k standard errors follows the normal approximation. The deflated Sharpe stays nominal on serially
correlated series too (#4548); the bootstrap's cases are serially uncorrelated, since with 7-day blocks it rejects
somewhat more often than nominal under strong autocorrelation (#4548)."""

from __future__ import annotations

import math
from statistics import NormalDist
import unittest

import numpy as np

from report import comparison, measures


DAYS, REPLICATIONS, BLOCK, RESAMPLES, ALPHA = 730, 600, 7, 999, 0.05


def wilson(hits: int, n: int) -> tuple[float, float]:
    """The Wilson score 99.9% interval of a rate, wide enough that a seeded rerun never sits at its edge."""
    z, rate = NormalDist().inv_cdf(0.9995), hits / n
    centre = (rate + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def gaussian(rng: np.random.Generator) -> np.ndarray:
    return rng.standard_normal(DAYS) * 0.01


def garch(rng: np.random.Generator) -> np.ndarray:
    """GARCH(1, 1) with Student-t(4) innovations: clustered volatility and fat tails, no serial correlation."""
    shocks, variance, previous = rng.standard_t(4, DAYS + 200) / math.sqrt(2), 1.0, 0.0
    values = np.empty(len(shocks))
    for day, shock in enumerate(shocks):
        variance = 0.05 + 0.10 * previous ** 2 + 0.85 * variance
        values[day] = previous = math.sqrt(variance) * shock
    return values[200:] * 0.01


def autoregressive(phi: float):
    """AR(1) series of coefficient `phi` with Gaussian innovations, scaled to the unit variance of `gaussian`."""
    def series(rng: np.random.Generator) -> np.ndarray:
        shocks, values, previous = rng.standard_normal(DAYS + 200), np.empty(DAYS + 200), 0.0
        for day, shock in enumerate(shocks):
            values[day] = previous = phi * previous + shock
        return values[200:] * math.sqrt(1 - phi ** 2) * 0.01
    series.__name__ = f"AR(1) {phi}"
    return series


class BootstrapCalibrationTests(unittest.TestCase):
    def rejections(self, series, shift_in_se: float) -> int:
        """How many of the seeded replications the outer bootstrap behind `paired` and `single` rejects at ALPHA
        (p_one_sided <= ALPHA), each mean shifted by `shift_in_se` of the series' standard error of the mean."""
        rng, hits = np.random.default_rng(4300), 0
        for replication in range(REPLICATIONS):
            values = series(rng) + shift_in_se * 0.01 / math.sqrt(DAYS)
            p = comparison._outer(values, BLOCK, RESAMPLES, replication + 1, ALPHA)["p"]
            hits += p is not None and p <= ALPHA
        return hits

    def test_the_null_rejection_rate_is_the_nominal_alpha(self):
        for series in (gaussian, garch):
            low, high = wilson(self.rejections(series, 0.0), REPLICATIONS)
            self.assertTrue(low <= ALPHA <= high, f"{series.__name__}: [{low:.3f}, {high:.3f}]")

    def test_the_power_follows_the_normal_approximation(self):
        normal = NormalDist()
        for shift in (1.0, 2.0):
            expected = 1 - normal.cdf(normal.inv_cdf(1 - ALPHA) - shift)
            low, high = wilson(self.rejections(gaussian, shift), REPLICATIONS)
            self.assertTrue(low <= expected <= high, f"{shift} SE: {expected:.3f} outside [{low:.3f}, {high:.3f}]")


def mostly_flat(rng: np.random.Generator) -> np.ndarray:
    """180 days, zero on about 70% of them in clustered spells (a two-state Markov chain that stays active with
    probability 0.9), Student-t(4) on active days: serially uncorrelated, like a strategy mostly out of the market."""
    days, active, state = 180, 0.3, False
    values = np.empty(days + 200)
    for day in range(days + 200):
        state = rng.random() < (0.9 if state else 0.1 * active / (1 - active))
        values[day] = rng.standard_t(4) / math.sqrt(2) * 0.01 if state else 0.0
    return values[200:]


class StudentizedCalibrationTests(unittest.TestCase):
    def test_the_studentized_interval_excludes_zero_no_more_often_than_nominal_on_mostly_flat_days(self):
        """The nested interval of `paired` and `single` at the registration template's design (#4557): an equal-tailed
        one excluded zero about 9% of the time here; the symmetric one is conservative."""
        rng, hits, replications = np.random.default_rng(4557), 0, 1000
        for replication in range(replications):
            values = mostly_flat(rng)
            outer = comparison._outer(values, BLOCK, RESAMPLES, replication + 1, ALPHA)
            design = {"block_days": BLOCK, "inner_resamples": 99, "seed": replication + 1}
            interval, _ = comparison._studentized(values, outer, design, ALPHA, [])
            hits += interval is not None and not interval[0] <= 0 <= interval[1]
        low, high = wilson(hits, replications)
        self.assertLessEqual(low, ALPHA, f"{hits} of {replications}: [{low:.3f}, {high:.3f}]")


class DeflatedSharpeCalibrationTests(unittest.TestCase):
    def exceedances(self, trials: int, series=gaussian) -> int:
        """How many seeded families of `trials` zero-mean `series` give their best Sharpe ratio a deflated Sharpe of
        at least 1 - ALPHA, at the family's own variance of Sharpe ratios."""
        rng, hits = np.random.default_rng(4301), 0
        for _ in range(REPLICATIONS):
            family = [series(rng) for _ in range(trials)]
            sharpes = [float(series.mean() / series.std(ddof=1)) for series in family]
            variance = float(np.var(sharpes, ddof=1)) if trials > 1 else 0.0
            value = measures.deflated_sharpe(family[int(np.argmax(sharpes))].tolist(), trials, variance)
            hits += value is not None and value >= 1 - ALPHA
        return hits

    def test_one_trial_exceeds_one_minus_alpha_at_the_nominal_rate(self):
        low, high = wilson(self.exceedances(1), REPLICATIONS)
        self.assertTrue(low <= ALPHA <= high, f"[{low:.3f}, {high:.3f}]")

    def test_one_serially_correlated_trial_exceeds_one_minus_alpha_at_the_nominal_rate(self):
        for phi in (0.3, 0.5):
            low, high = wilson(self.exceedances(1, autoregressive(phi)), REPLICATIONS)
            self.assertTrue(low <= ALPHA <= high, f"AR(1) {phi}: [{low:.3f}, {high:.3f}]")

    def test_the_best_of_ten_null_trials_stays_below_the_nominal_rate(self):
        self.assertLess(wilson(self.exceedances(10), REPLICATIONS)[1], ALPHA)


if __name__ == "__main__":
    unittest.main()
