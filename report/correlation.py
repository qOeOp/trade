"""Mean squared pairwise correlation of daily return series and the independent trials it leaves (multiple testing)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import statistics

import numpy as np


CANCELLATION = 1e-4  # a centred sum of squares under this share of its raw sum has lost over 4 digits
BLOCK = 256  # series whose pairs one set of matrix products reads (memory grows with it times the series)


def mean_squared_correlation(series: Sequence[Mapping[int, float]]) -> float | None:
    """The mean squared Pearson correlation of every pair of daily return series, each pair over the n days both
    hold and its r² adjusted for them, r² − (1 − r²)/(n − 2): a raw r² of two independent series averages
    about 1/(n − 1), which would count trials sharing few days as correlated. A pair with fewer than three
    common days, or constant on them, is left out. None without a pair.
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
        later = (np.arange(len(series))[None, :] > np.arange(start, start + count.shape[0])[:, None]) & (count >= 3)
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
        squared = sxy[kept] ** 2 / (sxx[kept] * syy[kept])
        correlations.append(squared - (1 - squared) / (count[kept] - 2))
    pairs = np.concatenate(correlations).tolist() if correlations else []
    return statistics.fmean(pairs) if pairs else None


def effective_trials(squared: float | None, trials: int) -> float | None:
    """The effective rank (participation ratio) of the correlation matrix of `trials` trials whose pairs have
    mean squared correlation `squared` (a negative mean, left by the adjustment, taken as zero): (Σλ)² / Σλ² over its eigenvalues λ, which for a correlation matrix is
    trace² over the sum of its squared entries, trials / (1 + (trials − 1)·squared). Measured on every pair of
    the trials, it is their matrix's own participation ratio; it lies between 1 (all perfectly correlated) and
    `trials` (uncorrelated), and a line of a few families of near-identical variants counts about one trial per
    family. None without a mean."""
    if squared is None or trials < 1:
        return None
    return trials / (1 + (trials - 1) * min(max(squared, 0.0), 1.0))
