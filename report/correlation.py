"""Mean pairwise correlation of daily return series and the independent trials it leaves (multiple testing)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import statistics

import numpy as np


CANCELLATION = 1e-4  # a centred sum of squares under this share of its raw sum has lost over 4 digits
BLOCK = 256  # series whose pairs one set of matrix products reads (memory grows with it times the series)


def mean_correlation(series: Sequence[Mapping[int, float]]) -> float | None:
    """The mean Pearson correlation of every pair of daily return series, each pair over the days both
    hold; a pair with fewer than two common days, or constant on them, is left out. None without a pair.
    Each pair's common-day sums come from matrix products over BLOCK series at a time; a pair where
    centring cancels nearly all of a side's sum of squares (a side close to constant) is centred again
    on its own common-day means."""
    days = sorted(set().union(*series))
    column = {day: index for index, day in enumerate(days)}
    values = np.zeros((len(series), len(days)))
    held = np.zeros((len(series), len(days)))
    for row, found in enumerate(series):
        columns = [column[day] for day in found]
        values[row, columns] = list(found.values())
        held[row, columns] = 1.0
    squared = values * values
    correlations: list[np.ndarray] = []
    for start in range(0, len(series), BLOCK):
        rows = slice(start, start + BLOCK)
        count = held[rows] @ held.T
        later = (np.arange(len(series))[None, :] > np.arange(start, start + count.shape[0])[:, None]) & (count >= 2)
        first, second = np.nonzero(later)
        count = count[later]
        x, y = (values[rows] @ held.T)[later], (held[rows] @ values.T)[later]  # each side summed over the common days
        xx, yy = (squared[rows] @ held.T)[later], (held[rows] @ squared.T)[later]
        sxy = (values[rows] @ values.T)[later] - x * y / count
        sxx, syy = xx - x * x / count, yy - y * y / count
        for at in np.flatnonzero((sxx <= CANCELLATION * xx) | (syy <= CANCELLATION * yy)):
            common = (held[start + first[at]] * held[second[at]]).astype(bool)
            a, b = values[start + first[at]][common], values[second[at]][common]
            centred_a, centred_b = a - a.sum() / count[at], b - b.sum() / count[at]
            sxy[at] = (centred_a * centred_b).sum()  # a constant side is left out, whatever residue centring leaves
            sxx[at] = (centred_a * centred_a).sum() if a.min() != a.max() else 0.0
            syy[at] = (centred_b * centred_b).sum() if b.min() != b.max() else 0.0
        kept = (sxx > 0) & (syy > 0)
        correlations.append(sxy[kept] / np.sqrt(sxx[kept] * syy[kept]))
    pairs = np.concatenate(correlations).tolist() if correlations else []
    return statistics.fmean(pairs) if pairs else None


def effective_trials(correlation: float | None, trials: int) -> float | None:
    """Bailey & López de Prado (2014, eq. 9)'s number of independent trials among `trials` correlated
    ones of mean correlation ρ: ρ + (1 − ρ)·trials. A negative mean is taken as zero (independent
    trials), so the number never exceeds `trials`. None without a correlation."""
    if correlation is None or trials < 1:
        return None
    rho = min(max(correlation, 0.0), 1.0)
    return rho + (1 - rho) * trials
