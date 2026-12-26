"""Read-time measures (`report.derive_measures`), shared by the single-run and the comparison report.

Everything here is computed from what the ledger stores for a sealed run (its position cycles, its
daily series and its reading) plus, for the market exposure and the volatility regimes, the
market's daily returns. A measure's definition is the product commit's; a measure that cannot be given
is None with a named reason; nothing is guessed.
`run_facts` and `runs_facts` read stored facts and `market_for` the market; the other functions are pure.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
import functools

import math
import statistics

import numpy as np
import numpy.typing as npt

from ledger import db, metrics, native_reports, sealed_runs
from registration import duties
from report import profit
from shared import clock


HOUR_NS = 3_600 * 10**9
MINUTE_NS = 60 * 10**9
TOP = 5
BASKET_NOTE = ("The basket is the equal weight of the month's universe members among the contracts the market "
               "directory holds: every eligible contract, unless the deployment narrows the bars to a list "
               "(--bar-symbols), which then has no written selection criterion.")
# Read-time explanations, not new measure definitions or sealed facts.
MEASURE_NOTES = {
    "level_term": "Account-currency PnL decomposition on exposed days: T * mean(N) * mean(PnL/N). "
                  "N is contemporaneous marked gross notional; this is descriptive, not scale-free.",
    "timing_term": "Account-currency PnL decomposition on exposed days: T * population_cov(N, PnL/N). "
                   "N is contemporaneous marked gross notional. Scaling both N and PnL scales this term; "
                   "passive price changes, compounding and costs can affect it. Its sign alone does not "
                   "identify active sizing skill or exposure in rising versus falling months.",
    "residual_after_top5_days": "Sum of daily log contributions after removing up to five in the direction "
                                "of their total: the largest when total >= 0, the smallest when total < 0. "
                                "This is descriptive concentration, not evidence for a filter or forecast horizon.",
    "net_without_top_instrument": "Closed-cycle net PnL after removing the one instrument that contributes most in the "
                                  "direction of the total: the largest net when total >= 0, the smallest when total < 0; "
                                  "`instrument` names it. This is descriptive concentration, not evidence for removing "
                                  "that instrument.",
    "entry_filled_share": "Entry orders (no parent order, not reduce-only) whose final status is FILLED, over all "
                          "entry orders; an entry partly filled and then canceled counts as not filled.",
    **dict.fromkeys(("beta_basket", "alpha_basket", "up_month_notional", "down_month_notional", "high_vol_days",
                     "high_vol_mean_log", "high_vol_log_sum", "low_vol_days", "low_vol_mean_log", "low_vol_log_sum"),
                    BASKET_NOTE),
}
HEADLINE = ("annual_return", "mark_max_drawdown", "plan_win_rate", "sharpe_365", "sharpe_lo")
COMPARISON_ONLY = frozenset({"trade_pairs"})
# The drawdown measures are the reading's (ledger.metrics: they need the minute marks a replay gives back).
READ_DRAWDOWN = {"max_drawdown": "mark_max_drawdown", "mark_max_drawdown": "mark_max_drawdown",
                 "drawdown_days": "duration_days", "top_instrument_share_in_drawdown": "top_instrument_share_in_drawdown"}
ANNUAL_DAYS = 365
BARTLETT_GAMMA = 1.1447  # Newey-West (1994) c_gamma of the Bartlett kernel (q = 1)
REGIME_WINDOW = 30  # days of basket returns before a day that label its volatility regime


def measure(value, population: str, sample_size: int | None, null_reason: str | None = None) -> dict:
    """One measure: a value, or None with the reason it cannot be given."""
    if value is None and null_reason is None:
        null_reason = "NOT_COMPUTABLE: no value for this population"
    return {"value": value, "population": population, "sample_size": sample_size,
            "null_reason": None if value is not None else null_reason}


# Stored facts of one run

def _mapping(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def final_equity(starting, returns: Sequence[tuple]) -> Decimal | None:
    """The run's final equity: its starting balance compounded by its stored daily returns (sealing checked that
    they compound to the native final equity within metrics.EQUITY_TOLERANCE); None without either."""
    if starting is None or not returns:
        return None
    growth = Decimal(repr(math.prod(1 + float(item[1]) for item in returns)))
    return (Decimal(str(starting)) * growth).quantize(native_reports.MONEY)


def plans_hold(reading: Mapping | None) -> str | None:
    """None when the run's plan contract held at sealing, else the reason: its cycles did not cover its fills
    (no cycles were stored), or a plan contract code is among the reading's limitations."""
    activity = (reading or {}).get("activity") or {}
    if (activity.get("cycles_cover_fills") or {}).get("passed") is not True:
        return f"{(activity.get('cycles_cover_fills') or {}).get('code') or 'CYCLES_UNAVAILABLE'}"
    for item in (reading or {}).get("limitations") or ():
        code = str(item).partition(":")[0]
        if code in metrics.PLAN_CONTRACT_CODES:
            return code
    return None


def run_facts(conn: db.LedgerConnection, trial_id: int) -> dict:
    """What derive_measures reads for one run: the run and trial rows, the current reading, the daily
    series and position cycles as stored, the starting balance of the account terms, the final equity
    the daily series compound to, the trading window and the input identity."""
    return facts_of(sealed_runs.load_run(conn, trial_id))


# The series rows (daily returns and position cycles, about 1.7 kB each as read) one batch of series_batches holds: a
# pool line's runs read together outgrew the Web's memory limit (#4560). A run larger than this is read alone.
SERIES_ROWS = 100_000


def series_batches(conn: db.LedgerConnection, trial_ids: Iterable[int]) -> Iterator[list[int]]:
    """The trials in ID order, in batches whose stored series together hold at most SERIES_ROWS rows (one run at
    least): a caller that reads each batch with sealed_runs.load_runs and keeps only what it derives holds one batch's
    series."""
    ids = sorted(set(trial_ids))
    sizes: Counter[int] = Counter()
    for table in ("run_return", "run_cycle"):
        for trial_id, count in conn.rows_in(f"SELECT trial_id, COUNT(*) FROM {table} WHERE trial_id IN () "
                                            "GROUP BY trial_id", ids):
            sizes[trial_id] += count
    batch: list[int] = []
    held = 0
    for trial_id in ids:
        if batch and held + sizes[trial_id] > SERIES_ROWS:
            yield batch
            batch, held = [], 0
        batch.append(trial_id)
        held += sizes[trial_id]
    if batch:
        yield batch


def runs_facts(conn: db.LedgerConnection, trial_ids) -> Iterator[tuple[int, dict]]:
    """(trial ID, run_facts) of each trial, in trial ID order, from listing reads of one series_batches batch
    at a time (sealed_runs.load_runs), so a caller that keeps what it derives holds one batch's series at a time; a run
    load_run refuses raises its refusal, as run_facts does."""
    from shared.errors import Refusal
    for batch in series_batches(conn, trial_ids):
        for trial_id, loaded in sealed_runs.load_runs(conn, batch, listing=True).items():
            if isinstance(loaded, Refusal):
                raise loaded
            yield trial_id, facts_of(loaded)


def facts_of(loaded: Mapping) -> dict:
    """run_facts of a sealed_runs.load_runs entry read with its series (a listing read will do)."""
    capture = loaded["capture"]
    coverage = _mapping(capture.get("input_coverage"))
    config = _mapping(coverage.get("effective_config"))
    trial = loaded["trial"]
    returns = [(int(ts), float(value), mean) for ts, value, mean in loaded["returns"]]
    starting = Decimal(str(trial["starting_balance"]))
    return {"run": loaded["run"], "trial": trial, "sealed": loaded["sealed"], "capture": capture,
            "evidence": loaded["evidence"], "returns": returns, "cycles": loaded["cycles"],
            "native_economics": profit.native_economics(capture), "effective_config": dict(config),
            "starting_balance": starting, "final_equity": final_equity(starting, returns),
            "trade_start_ns": clock.moment_ns(trial["trade_start"]), "trade_end_ns": clock.moment_ns(trial["trade_end"]),
            "input_identity": (capture.get("start") or {}).get("input_identity") or {}}


# Pure helpers

def window_returns(facts: Mapping) -> list[float]:
    """The daily returns of a run's trading window (facts_of)."""
    return [value for ts, value, _ in facts["returns"] if facts["trade_start_ns"] <= ts < facts["trade_end_ns"]]


def annual_return(growth: float | None, days: float) -> float | None:
    """(final / initial) ** (365 / days) - 1 over the actual trading-window length in days."""
    if growth is None or growth <= 0 or days <= 0:
        return None
    return growth ** (365 / days) - 1


def sharpe_365(returns: Sequence[float]) -> float | None:
    """Mean over sample standard deviation of the daily simple returns, times sqrt(365)."""
    if len(returns) < 2:
        return None
    deviation = statistics.stdev(returns)
    return None if deviation == 0 else statistics.fmean(returns) / deviation * math.sqrt(365)


def worst_day(returns: Sequence[float]) -> float | None:
    """The largest one-day loss of a daily return series (its lowest return); None without a day. Read from the stored
    daily closes, so a move inside a day that recovers by its close does not show."""
    return min(returns) if returns else None


def lag_selection(observations: int) -> int:
    """Newey-West (1994)'s lag selection parameter n = floor(4 (T / 100) ** (2 / 9)): where the
    autocovariance sums that estimate the bandwidth are truncated (not the bandwidth itself)."""
    return int(math.floor(4 * (observations / 100) ** (2 / 9)))


def automatic_bandwidth(series: Sequence[float]) -> tuple[int, int]:
    """Newey-West (1994) automatic bandwidth of the Bartlett kernel for the scalar series w'h_t
    (eqs. 3-8 to 3-13, without prewhitening): sigma_j = T^-1 sum_{t>j} h_t h_(t-j) for j = 0..n,
    s0 = sigma_0 + 2 sum sigma_j, s1 = 2 sum j sigma_j, gamma = 1.1447 ((s1 / s0) ** 2) ** (1 / 3),
    m = floor(gamma T ** (1 / 3)), at most T - 1. Returns (m, n); m is 0 when the series is all zero."""
    h = np.asarray(series, dtype=float)
    count = len(h)
    n = min(lag_selection(count), count - 1)
    sigma = [float(h[j:] @ h[:count - j]) / count for j in range(n + 1)]
    s0 = sigma[0] + 2 * sum(sigma[1:])
    s1 = 2 * sum(j * value for j, value in enumerate(sigma) if j)
    if s0 == 0:
        return 0, n
    gamma = BARTLETT_GAMMA * ((s1 / s0) ** 2) ** (1 / 3)
    return min(int(math.floor(gamma * count ** (1 / 3))), count - 1), n


def ols_newey_west(y: npt.ArrayLike, x: np.ndarray, lags: int) -> tuple[np.ndarray, np.ndarray]:
    """OLS coefficients and their heteroskedasticity- and autocorrelation-consistent covariance
    (Bartlett weights 1 - l / (lags + 1))."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    residual = y - x @ beta
    scores = x * residual[:, None]
    middle = scores.T @ scores
    for lag in range(1, lags + 1):
        weight = 1 - lag / (lags + 1)
        gamma = scores[lag:].T @ scores[:-lag]
        middle += weight * (gamma + gamma.T)
    bread = np.linalg.inv(x.T @ x)
    return beta, bread @ middle @ bread


def coefficient_bandwidth(y: npt.ArrayLike, x: np.ndarray, index: int) -> tuple[int, int]:
    """The automatic bandwidth for the variance of coefficient `index`: the weight vector is
    w_T = alpha' H_T with alpha selecting that coefficient and H_T = (X'X / T)^-1 (Newey-West 1994,
    section III, the OLS case), so w'h_t is that coefficient's row of the inverse times x_t e_t."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    weight = np.linalg.inv(x.T @ x / len(y))[index]
    return automatic_bandwidth((x * (y - x @ beta)[:, None]) @ weight)


def market_regression(y: Sequence[float], market: Sequence[float]) -> dict:
    """y_t = a + b0 m_t + b1 m_(t-1) + e_t from the second day on (Dimson's one-day lag);
    beta = b0 + b1, alpha = a per day with its Newey-West standard error at the automatic bandwidth
    for the intercept (`lags`; `lag_selection` is the truncation that estimated it). Because the
    design has an intercept, the OLS residuals sum to zero and the fitted days' simple-return sum
    splits into `alpha_return` (T * a) and `beta_return` (sum(b0 m_t + b1 m_(t-1))); `beta_days` holds each
    fitted day's b0 m_t + b1 m_(t-1)."""
    if len(y) != len(market) or len(y) < 5:
        raise ValueError("the regression needs two aligned series of at least five days")
    m = np.asarray(market, dtype=float)
    days = len(m) - 1
    x = np.column_stack([np.ones(days), m[1:], m[:-1]])
    target = np.asarray(y, dtype=float)[1:]
    lags, selection = coefficient_bandwidth(target, x, 0)
    beta, covariance = ols_newey_west(target, x, lags)
    beta_days = x[:, 1:] @ beta[1:]
    return {"beta": float(beta[1] + beta[2]), "alpha": float(beta[0]), "alpha_se": float(math.sqrt(covariance[0, 0])),
            "beta_return": float(beta_days.sum()), "alpha_return": float(beta[0] * days),
            "beta_days": [float(value) for value in beta_days], "lags": lags, "lag_selection": selection, "days": days}


def autocorrelations(values: Sequence[float], lags: int) -> list[float]:
    """Sample autocorrelations rho_1..rho_lags: sum_{t>k} (r_t - mean)(r_(t-k) - mean) over sum (r_t - mean)^2."""
    r = np.asarray(values, dtype=float) - statistics.fmean(values)
    total = float(r @ r)
    return [float(r[k:] @ r[:len(r) - k]) / total for k in range(1, lags + 1)]


def sharpe_lo(returns: Sequence[float]) -> dict | None:
    """Lo (2002)'s annual Sharpe ratio under serial correlation: the daily Sharpe ratio (mean over
    sample standard deviation of the simple returns) times eta(q) = q / sqrt(q + 2 sum_k (q - k) rho_k)
    with q = 365; the autocorrelations beyond `lags` = lag_selection(T) are taken as zero. When that bracket is not
    positive (strong negative autocorrelation), each rho_k is Bartlett-weighted by 1 - k/(lags+1) instead, as in
    serial_factor (#5592). None when the returns do not vary, the series is shorter than lags + 2, or neither
    bracket is positive."""
    lags = lag_selection(len(returns))
    if len(returns) < lags + 2 or lags < 1 or statistics.stdev(returns) == 0:
        return None
    rho = autocorrelations(returns, lags)
    bracket = ANNUAL_DAYS + 2 * sum((ANNUAL_DAYS - k) * value for k, value in enumerate(rho, 1))
    if bracket <= 0:
        bracket = ANNUAL_DAYS + 2 * sum((ANNUAL_DAYS - k) * (1 - k / (lags + 1)) * value for k, value in enumerate(rho, 1))
    if bracket <= 0:
        return None
    eta = ANNUAL_DAYS / math.sqrt(bracket)
    return {"value": statistics.fmean(returns) / statistics.stdev(returns) * eta, "eta": eta, "lags": lags,
            "autocorrelations": rho}


EULER_GAMMA = 0.5772156649015329


def serial_factor(returns: Sequence[float]) -> float | None:
    """Lo (2002)'s serial-correlation factor of a per-day Sharpe ratio's variance: 1 + 2 sum_k rho_k over the lags
    1..L = lag_selection(T) that sharpe_lo also reads, for T of at least three days. When that sum is not positive
    (strong negative autocorrelation), the Bartlett-weighted 1 + 2 sum_k (1 - k/(L+1)) rho_k instead (#5521); None
    when that is not positive either."""
    lags = lag_selection(len(returns))
    rho = autocorrelations(returns, lags)
    factor = 1 + 2 * sum(rho)
    if factor <= 0:
        factor = 1 + 2 * sum((1 - k / (lags + 1)) * value for k, value in enumerate(rho, 1))
    return factor if factor > 0 else None


def deflated_sharpe(returns: Sequence[float], trials: float | None, variance: float | None) -> float | None:
    """Bailey & López de Prado (2014)'s deflated Sharpe ratio of one daily return series
    (deflated_sharpe_of): its per-day Sharpe ratio (mean over sample standard deviation, not annualized),
    skewness and raw (not excess) kurtosis over its T days, and its serial_factor. None without `trials` or
    `variance`, with fewer than three days, for a constant series or without a serial factor. The one formula every
    reader uses: `research status` at a line's two trial counts, the closing history test at its participant
    count."""
    if trials is None or variance is None or len(returns) < 3:
        return None
    values = np.asarray(returns, dtype=float)
    centred = values - values.mean()
    spread = float(np.sqrt((centred @ centred) / len(values)))
    serial = serial_factor(values.tolist()) if spread and values.min() != values.max() else None  # centring leaves residue
    if serial is None:
        return None
    return deflated_sharpe_of(float(values.mean()) / statistics.stdev(values.tolist()),
                              float((centred ** 3).mean()) / spread ** 3, float((centred ** 4).mean()) / spread ** 4,
                              len(values), trials, variance, serial)


def deflated_sharpe_of(sharpe: float, skew: float, kurt: float, days: int, trials: float,
                       variance: float, serial: float) -> float | None:
    """The probability that a per-day Sharpe ratio SR over T = `days` exceeds SR0, the expected maximum
    per-day Sharpe ratio of N = `trials` independent trials whose per-day Sharpe ratios have variance
    V = `variance`: SR0 = sqrt(V)·((1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e))) and
    DSR = Φ((SR − SR0)·sqrt(T − 1) / sqrt((1 − skew·SR + (kurt − 1)/4·SR²)·q)), where q = `serial` scales the
    i.i.d. variance of SR for serially correlated days (serial_factor; 1 for independent days). SR0 is 0 for N ≤ 1
    and never below 0. None for a negative V, fewer than two days or a bracket that is not positive."""
    if variance < 0 or days < 2:
        return None
    normal = statistics.NormalDist()
    floor = 0.0
    if trials > 1:
        floor = max(0.0, math.sqrt(variance) * ((1 - EULER_GAMMA) * normal.inv_cdf(1 - 1 / trials)
                                                + EULER_GAMMA * normal.inv_cdf(1 - 1 / (trials * math.e))))
    bracket = (1 - skew * sharpe + (kurt - 1) / 4 * sharpe ** 2) * serial
    if bracket <= 0:
        return None
    return normal.cdf((sharpe - floor) * math.sqrt(days - 1) / math.sqrt(bracket))


def regime_labels(market: Mapping | None, days: Sequence[str]) -> tuple[dict[str, str | None] | None, str | None]:
    """Each day's volatility regime from the equal-weight basket's daily returns known before it: "high"
    when the absolute basket return of the prior day is above the median absolute basket return of
    the REGIME_WINDOW days ending the prior day, else "low"; None (unlabelled) when one of those days
    has no basket return."""
    if market is None:
        return None, "MARKET_RETURNS_UNAVAILABLE: no market daily returns were read"
    if isinstance(market.get("error"), str):
        return None, market["error"]
    # A shorter series leaves its last days missing, which the caller reports.
    basket = dict(zip(market.get("days") or [], market.get("basket") or [], strict=False))
    regime = _regimes(tuple(basket.items()))
    return {day: regime(datetime.fromisoformat(day).date().toordinal()) for day in days}, None


@functools.lru_cache(maxsize=8)
def _regimes(basket: tuple[tuple[str, float | None], ...]) -> Callable[[int], str | None]:
    """The regime of a day (by its date's ordinal) on one basket, each day worked out once: every run of a graph
    reads the same market, so its days are labelled once for all of them."""
    by_day = {date.fromisoformat(day).toordinal(): value for day, value in basket
              if isinstance(day, str) and _is_date(day) and value is not None}
    labels: dict[int, str | None] = {}

    def regime(day: int) -> str | None:
        if day not in labels:
            prior = [by_day.get(day - k) for k in range(1, REGIME_WINDOW + 1)]
            known = [abs(value) for value in prior if value is not None]
            labels[day] = (None if len(known) != len(prior) else
                           "high" if known[0] > statistics.median(known) else "low")
        return labels[day]
    return regime


def _is_date(text: str) -> bool:
    """Whether `text` is a day as the market names it (YYYY-MM-DD), the only key a day's lookup can meet."""
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def level_timing(notional: Sequence[float], pnl: Sequence[float]) -> dict:
    """Daily PnL as notional times unit return over the exposed days: their total splits into a level
    term T * mean(N) * mean(u) and a timing term T * cov(N, u) (population covariance), summing exactly;
    the days without exposure are counted apart with their PnL (flat_days, flat_pnl)."""
    exposed = [(n, p / n) for n, p in zip(notional, pnl, strict=True) if n > 0]
    flat = [p for n, p in zip(notional, pnl, strict=True) if n <= 0]
    if not exposed:
        return {"level": None, "timing": None, "exposed_days": 0, "flat_days": len(flat), "flat_pnl": sum(flat)}
    count = len(exposed)
    mean_n = sum(n for n, _ in exposed) / count
    mean_u = sum(u for _, u in exposed) / count
    covariance = sum((n - mean_n) * (u - mean_u) for n, u in exposed) / count
    return {"level": count * mean_n * mean_u, "timing": count * covariance, "exposed_days": count,
            "flat_days": len(flat), "flat_pnl": sum(flat)}


def residual_after_top(values: Sequence[float]) -> float | None:
    """The sum left after removing the TOP values that contribute most in the direction of the total."""
    if not values:
        return None
    total = sum(values)
    ordered = sorted(values, reverse=total >= 0)
    return total - sum(ordered[:TOP])


def without_top(nets: Mapping[str, Decimal]) -> tuple[str | None, Decimal | None]:
    """(instrument, residual): the sum left after removing the one instrument that contributes most in the
    direction of the total (ties go to the first name in order)."""
    if not nets:
        return None, None
    total = sum(nets.values(), Decimal(0))
    name = (max if total >= 0 else min)(sorted(nets), key=nets.__getitem__)
    return name, total - nets[name]


def top_share(values: Sequence, top: int = TOP) -> float | None:
    """The share of the `top` largest absolute values in the sum of all absolute values."""
    absolute = sorted((abs(value) for value in values), reverse=True)
    total = sum(absolute)
    return None if not total else float(sum(absolute[:top]) / total)


def breakeven_multiple(difference: Decimal, fee_difference: Decimal) -> tuple[float | None, str | None]:
    """The multiple k of both sides' fees at which the account difference reaches zero:
    difference - (k - 1) * fee_difference = 0 (fees are net of maker rebates). A candidate that pays
    less in fees and still wins never reaches zero: raising both fees only widens its lead."""
    if fee_difference == 0:
        return None, "NEVER_ZERO: the fees do not differ, so no multiple moves the difference"
    if fee_difference < 0 and difference > 0:
        return None, "NEVER_ZERO: the candidate pays less in fees and still wins; higher fees widen its lead"
    multiple = 1 + difference / fee_difference
    if multiple < 0:
        return None, "NEVER_ZERO: no nonnegative fee multiple brings the difference to zero"
    return float(multiple), None


def expectancy_split(control: Mapping, candidate: Mapping) -> dict | None:
    """Expectancy E = w W + (1 - w) L split into a win-rate part and a payoff part, each the mean of
    its marginal effect over both orders of change (Shapley); the parts sum to the difference."""
    w0, w1 = control["win_rate"], candidate["win_rate"]
    p0, p1 = (control["avg_win"], control["avg_loss"]), (candidate["avg_win"], candidate["avg_loss"])
    if None in (w0, w1, *p0, *p1):
        return None

    def value(w, payoff):
        return w * payoff[0] + (1 - w) * payoff[1]

    rate = ((value(w1, p0) - value(w0, p0)) + (value(w1, p1) - value(w0, p1))) / 2
    payoff = ((value(w0, p1) - value(w0, p0)) + (value(w1, p1) - value(w1, p0))) / 2
    return {"win_rate_part": rate, "payoff_part": payoff, "difference": value(w1, p1) - value(w0, p0)}


# Per-run building blocks

def closed_cycles(cycles: list[dict]) -> list[dict]:
    """The cycles that closed."""
    return [cycle for cycle in cycles if cycle["ts_closed_ns"] is not None]


def instrument_net(cycles: list[dict]) -> dict[str, Decimal]:
    found: defaultdict[str, Decimal] = defaultdict(Decimal)
    for cycle in closed_cycles(cycles):
        found[cycle["instrument_id"]] += Decimal(cycle["realized_pnl"])
    return dict(found)


def exit_net(cycles: list[dict]) -> dict[str, Decimal]:
    found: defaultdict[str, Decimal] = defaultdict(Decimal)
    for cycle in closed_cycles(cycles):
        found[cycle["closing_order_type"] or "UNKNOWN"] += Decimal(cycle["realized_pnl"])
    return dict(found)


def month_logs(returns: list[tuple]) -> dict[str, float]:
    found: defaultdict[str, float] = defaultdict(float)
    for ts, value, _ in returns:
        found[datetime.fromtimestamp(ts // 10**9, UTC).strftime("%Y-%m")] += math.log1p(value)
    return dict(found)


def aligned_market(returns: list[tuple], market: Mapping | None, series: str) -> tuple[list[float] | None, str | None]:
    """The market series aligned to the run's days; None with the reason when a day lacks it."""
    if market is None:
        return None, "MARKET_RETURNS_UNAVAILABLE: no market daily returns were read"
    if isinstance(market.get("error"), str):
        return None, market["error"]
    # A shorter series leaves its last days missing: MARKET_RETURNS_INCOMPLETE below.
    by_day = dict(zip(market.get("days") or [], market.get(series) or [], strict=False))
    days = [native_reports.utc_day(ts) for ts, _, _ in returns]
    missing = [day for day in days if by_day.get(day) is None]
    if missing:
        return None, f"MARKET_RETURNS_INCOMPLETE: no {series} return on {', '.join(missing[:3])}"
    return [by_day[day] for day in days], None


def basket_months(returns: list[tuple], market: Mapping | None) -> tuple[dict[str, float] | None, str | None]:
    values, reason = aligned_market(returns, market, "basket")
    if values is None:
        return None, reason
    found: defaultdict[str, float] = defaultdict(float)
    for (ts, _, _), value in zip(returns, values, strict=True):
        found[native_reports.utc_day(ts)[:7]] += math.log1p(value)
    return dict(found), None


def basket_path(returns: list[tuple], market: Mapping | None) -> dict:
    """The equal-weight basket's daily returns on the run's days (`aligned_market`), for a chart beside the
    run's own: read from the market now, never stored; returns None with the reason when a day lacks it."""
    values, reason = aligned_market(returns, market, "basket")
    return {"days": [native_reports.utc_day(ts) for ts, _, _ in returns], "returns": values, "null_reason": reason,
            "definition_note": BASKET_NOTE}


def daily_pnl(returns: list[tuple], starting: Decimal) -> list[float]:
    equity, found = float(starting), []
    for _, value, _ in returns:
        found.append(equity * value)
        equity *= 1 + value
    return found


def pnl_split(returns: list[tuple], starting: Decimal | None, beta_days: Sequence[float]) -> tuple[float | None, float | None]:
    """The daily PnL sum in account currency split in two: the beta part weights each fitted day's market part
    (market_regression beta_days, from the second day on) by the equity before that day; the alpha part is the rest
    (intercept, residuals and the first day), so the two add up to the daily PnL sum. (None, None) without a
    starting balance."""
    if starting is None:
        return None, None
    equity, before, total = float(starting), [], 0.0
    for _, value, _ in returns:
        before.append(equity)
        total += equity * value
        equity *= 1 + value
    beta = sum(weight * part for weight, part in zip(before[1:], beta_days, strict=True))
    return beta, total - beta


def derive_measures(run: Mapping, catalogue: dict | None = None, market: Mapping | None = None,
                    wanted: Collection[str] | None = None) -> dict:
    """{name: {value, population, sample_size, null_reason}} of one run's stored facts (`run_facts`), for the
    `wanted` measures (default: the headline and every measure of the catalogue's single-run slices). A group of
    measures none of which is wanted is not computed."""
    catalogue = catalogue or duties.measure_catalogue()
    slices = {item["id"]: item["measures"] for item in catalogue["slices"]}
    wanted = set(HEADLINE) | {name for slice_id, names in slices.items() if slice_id not in COMPARISON_ONLY
                              for name in names} if wanted is None else set(wanted)

    def needs(*names: str) -> bool:
        return not wanted.isdisjoint(names)

    sealed = run.get("sealed") or {}
    returns, cycles = list(run["returns"]), list(run["cycles"])
    closed = closed_cycles(cycles)
    days = len(returns)
    window_days = (run["trade_end_ns"] - run["trade_start_ns"]) / metrics.DAY_NS
    activity = sealed.get("activity") or {}
    compounds = (activity.get("returns_compound_to_equity") or {}).get("passed") is True
    series_reason = None if compounds and returns else "RETURN_SERIES_UNUSABLE: the daily series does not compound " \
                                                       "to the final equity"
    found: dict[str, dict] = {}

    def put(name: str, value, population: str, size: int | None, reason: str | None = None):
        found[name] = measure(value, population, size, reason)
        if name in MEASURE_NOTES:
            found[name]["definition_note"] = MEASURE_NOTES[name]

    growth = math.prod(1 + value for _, value, _ in returns) if returns else None
    annual = annual_return(growth, window_days) if series_reason is None else None
    put("annual_return", annual, "account_days", days, series_reason or (None if annual is not None else
                                                                          "NONPOSITIVE_EQUITY: no annual return"))
    if needs("sharpe_365"):
        sharpe = sharpe_365([value for _, value, _ in returns]) if series_reason is None else None
        put("sharpe_365", sharpe, "account_days", days, series_reason or "ZERO_VARIANCE: the daily returns do not vary")
    if needs("sharpe_lo"):
        adjusted = sharpe_lo([value for _, value, _ in returns]) if series_reason is None else None
        put("sharpe_lo", None if adjusted is None else adjusted["value"], "account_days", days,
            series_reason or "NOT_COMPUTABLE: the daily returns do not vary, are too few for their lags, or their "
                             "autocorrelations leave no positive variance")
        if adjusted is not None:
            found["sharpe_lo"].update(eta=adjusted["eta"], lags=adjusted["lags"],
                                      autocorrelations=adjusted["autocorrelations"])
    drawdown = sealed.get("drawdown") or {}
    for name, read_key in READ_DRAWDOWN.items():
        item = drawdown.get(read_key) or {}
        put(name, item.get("value"), "bars", (sealed.get("populations") or {}).get("bars"),
            None if item.get("value") is not None else item.get("null_reason") or
            "SEALED_DRAWDOWN_MISSING: the reading has no value for this definition")
    if needs("plan_win_rate"):
        broken = plans_hold(sealed) if sealed else "PLANS_UNAVAILABLE"
        if broken is not None:
            put("plan_win_rate", None, "plans", None, f"{broken}: the plan contract does not hold for this run")
        elif any(cycle["plan_tag"] is None for cycle in cycles):
            put("plan_win_rate", None, "plans", None, "PLAN_TAG_MISSING: a position cycle has no plan tag")
        else:
            plans = defaultdict(list)
            for cycle in cycles:
                plans[cycle["plan_tag"]].append(cycle)
            won = sum(1 for items in plans.values() if all(item["ts_closed_ns"] is not None for item in items)
                      and sum(Decimal(item["realized_pnl"]) for item in items) > 0)
            put("plan_win_rate", won / len(plans) if plans else None, "plans", len(plans),
                None if plans else "NO_PLANS: the run holds no plan")

    # profit_bridge
    starting, final = run.get("starting_balance"), run.get("final_equity")
    if needs(*slices["profit_bridge"], "breakeven_fee_multiple"):
        bridge = profit.account_bridge(cycles, starting, final, run.get("native_economics"))
        for name, value in bridge["values"].items():
            put(name, native_reports.money(value), "account", len(cycles), bridge["reason"])

    # capital_scaled
    if needs(*slices["capital_scaled"]):
        notional = [mean for _, _, mean in returns]
        capital_reason = series_reason
        if capital_reason is None and (not notional or any(mean is None for mean in notional)):
            capital_reason = "EXPOSURE_SERIES_MISSING: a day has no mean gross notional"
        if capital_reason is None and starting is None:
            capital_reason = "ACCOUNT_UNKNOWN: the starting balance is not recorded"
        if capital_reason is None and starting is not None:
            n = [float(mean) for mean in notional]
            pnl = daily_pnl(returns, starting)
            mean_n = sum(n) / len(n)
            split = level_timing(n, pnl)
            put("mean_notional", mean_n, "account_days", days)
            put("unit_return", float(final - starting) / mean_n if mean_n and final is not None else None, "account_days",
                days, "FLAT: the run held no exposure" if not mean_n else "ACCOUNT_UNKNOWN: no final equity")
            put("level_term", split["level"], "exposed_days", split["exposed_days"], "FLAT: the run held no exposure")
            put("timing_term", split["timing"], "exposed_days", split["exposed_days"], "FLAT: the run held no exposure")
            for name in ("level_term", "timing_term"):  # the days without exposure are listed apart (R.3.2.2)
                found[name].update(flat_days=split["flat_days"], flat_pnl=split["flat_pnl"])
            months, reason = basket_months(returns, market)
            up = [value for (ts, _, _), value in zip(returns, n, strict=True)
                  if months and months.get(native_reports.utc_day(ts)[:7], 0) > 0]
            down = [value for (ts, _, _), value in zip(returns, n, strict=True)
                    if months and months.get(native_reports.utc_day(ts)[:7], 0) <= 0]
            put("up_month_notional", sum(up) / len(up) if up else None, "basket_up_days", len(up),
                reason or "NO_UP_MONTH: the basket rose in no month")
            put("down_month_notional", sum(down) / len(down) if down else None, "basket_down_days", len(down),
                reason or "NO_DOWN_MONTH: the basket fell in no month")
        else:
            for name in ("mean_notional", "unit_return", "level_term", "timing_term", "up_month_notional",
                         "down_month_notional"):
                put(name, None, "account_days", days, capital_reason)
    drawn = (drawdown.get("mark_max_drawdown") or {}).get("value")
    put("return_over_drawdown", annual / drawn if annual is not None and drawn else None, "account_days", days,
        "NO_DRAWDOWN: the annual return or the mark drawdown is missing or zero")

    # fee_stress
    if needs("breakeven_fee_multiple"):
        account = bridge["values"]["account"]
        fees = -bridge["values"]["fee"] if bridge["values"]["fee"] is not None else None
        if bridge["reason"] is None and account is not None:
            multiple, reason = breakeven_multiple(account, fees) if fees else (None, "NO_FEES: the run paid no fees")
            put("breakeven_fee_multiple", multiple, "account", len(cycles), reason)
        else:
            put("breakeven_fee_multiple", None, "account", len(cycles), bridge["reason"])
    turnover, fills, reason = daily_turnover(sealed.get("fees_by_liquidity_side"), starting, window_days)
    put("daily_turnover", turnover, "fills", fills, reason)

    # by_instrument
    if needs(*slices["by_instrument"]):
        nets = instrument_net(cycles)
        put("top5_abs_share", top_share(list(nets.values())), "instruments", len(nets), "NO_CLOSED_CYCLE: no closed "
                                                                                        "cycle")
        put("one_side_instruments", None, "instruments", len(nets), "COMPARISON_ONLY: counted across two runs")
        top_name, rest = without_top(nets)
        put("net_without_top_instrument", native_reports.money(rest), "instruments", len(nets), "NO_CLOSED_CYCLE: no closed cycle")
        found["net_without_top_instrument"]["instrument"] = top_name
        for name, side in (("long_net", "long"), ("short_net", "short")):
            put(name, native_reports.money(sum((Decimal(cycle["realized_pnl"]) for cycle in closed if cycle["side"] == side),
                                Decimal(0))), "closed_cycles", sum(1 for cycle in closed if cycle["side"] == side))

    # market_exposure
    simple = [value for _, value, _ in returns]
    for series, beta_name, alpha_name in (("basket", "beta_basket", "alpha_basket"), ("btc", "beta_btc", "alpha_btc")):
        if not needs(beta_name, alpha_name):
            continue
        values, reason = aligned_market(returns, market, series)
        reason = series_reason or reason
        if reason is None and values is not None:
            try:
                fitted = market_regression(simple, values)
            except (ValueError, np.linalg.LinAlgError) as exc:
                reason = f"REGRESSION_UNAVAILABLE: {exc}"
        if reason is None:
            beta_pnl, alpha_pnl = pnl_split(returns, starting, fitted["beta_days"])
            put(beta_name, fitted["beta"], "account_days", fitted["days"])
            found[beta_name].update(return_sum=fitted["beta_return"], pnl_sum=beta_pnl)
            put(alpha_name, fitted["alpha"], "account_days", fitted["days"])
            found[alpha_name].update(standard_error=fitted["alpha_se"], return_sum=fitted["alpha_return"],
                                     pnl_sum=alpha_pnl, lags=fitted["lags"], lag_selection=fitted["lag_selection"])
        else:
            put(beta_name, None, "account_days", days, reason)
            put(alpha_name, None, "account_days", days, reason)

    # by_period
    if needs("months_won_share", "residual_after_top5_days"):
        months = month_logs(returns)
        put("months_won_share", sum(1 for value in months.values() if value > 0) / len(months) if months and
            series_reason is None else None, "months", len(months), series_reason or "NO_MONTH: no daily return")
        logs = [math.log1p(value) for _, value, _ in returns]
        put("residual_after_top5_days", residual_after_top(logs) if series_reason is None else None, "account_days", days,
            series_reason or "NO_DAY: no daily return")

    # by_regime
    if needs(*slices["by_regime"]):
        labels, reason = regime_labels(market, [native_reports.utc_day(ts) for ts, _, _ in returns])
        reason = series_reason or reason
        unlabelled = None if labels is None else sum(1 for value in labels.values() if value is None)
        for regime in ("high", "low"):
            logs_in = [math.log1p(value) for ts, value, _ in returns if labels and labels.get(native_reports.utc_day(ts)) == regime]
            empty = reason or (f"NO_{regime.upper()}_VOL_DAY: no labelled day of the window is in this regime "
                               f"({unlabelled} days unlabelled)")
            put(f"{regime}_vol_days", len(logs_in) if reason is None else None, "account_days", days, reason)
            found[f"{regime}_vol_days"].update(unlabelled_days=unlabelled)
            put(f"{regime}_vol_mean_log", sum(logs_in) / len(logs_in) if logs_in and reason is None else None,
                "regime_days", len(logs_in), empty)
            put(f"{regime}_vol_log_sum", sum(logs_in) if logs_in and reason is None else None, "regime_days",
                len(logs_in), empty)

    # trade_structure
    if needs(*slices["trade_structure"]):
        wins = [Decimal(cycle["realized_pnl"]) for cycle in closed if Decimal(cycle["realized_pnl"]) > 0]
        losses = [Decimal(cycle["realized_pnl"]) for cycle in closed if Decimal(cycle["realized_pnl"]) <= 0]
        count, empty = len(closed), "NO_CLOSED_CYCLE: no closed cycle"
        put("cycles", count, "closed_cycles", count)
        put("win_rate", len(wins) / count if count else None, "closed_cycles", count, empty)
        win_total, loss_total = sum(wins, Decimal(0)), sum(losses, Decimal(0))
        put("avg_win", native_reports.money(win_total / len(wins)) if wins else None, "closed_cycles", len(wins), "NO_WIN: no winning cycle")
        put("avg_loss", native_reports.money(loss_total / len(losses)) if losses else None, "closed_cycles", len(losses),
            "NO_LOSS: no losing cycle")
        put("expectancy", native_reports.money((win_total + loss_total) / count) if count else None, "closed_cycles", count, empty)
        hours = [(cycle["ts_closed_ns"] - cycle["ts_opened_ns"]) / HOUR_NS for cycle in closed]
        put("median_holding_hours", statistics.median(hours) if hours else None, "closed_cycles", count, empty)
        exits = exit_net(cycles)
        put("top_exit_share", top_share(list(exits.values()), 1), "exit_classes", len(exits), empty)
        # each exit class's closed-cycle net, the split top_exit_share concentrates (derived on read, never stored)
        found["top_exit_share"]["exit_net"] = {name: native_reports.money(net) for name, net in sorted(exits.items())}

    # entry_orders: the reading's order funnel (entry orders by final status)
    if needs(*slices["entry_orders"]):
        funnel = sealed.get("order_funnel")
        entries = sum(funnel.values()) if isinstance(funnel, Mapping) else None
        reason = "ORDER_FUNNEL_MISSING: the reading has no order funnel" if entries is None else None
        filled = funnel.get("FILLED", 0) if isinstance(funnel, Mapping) else 0
        put("entry_orders", entries, "entry_orders", entries, reason)
        put("entry_filled_share", filled / entries if entries else None, "entry_orders", entries,
            reason or "NO_ENTRY_ORDER: the run placed no entry order")

    # drawdown: the reading's values above (max_drawdown, drawdown_days, top_instrument_share_in_drawdown)
    return {name: value for name, value in found.items() if name in wanted}


def daily_turnover(sides: Mapping | None, starting: Decimal | None,
                   days: float) -> tuple[float | None, int | None, str | None]:
    """(turnover, fills, reason): the read traded notional of every liquidity side over the starting
    balance, per day of the trading window."""
    if not isinstance(sides, Mapping):
        return None, None, "FEES_UNAVAILABLE: the reading has no fees by liquidity side"
    fills = sum(int(item.get("fills") or 0) for item in sides.values())
    if not starting or days <= 0:
        return None, fills, "ACCOUNT_UNKNOWN: no starting balance or no trading day"
    notional = sum((Decimal(item["notional"]) for item in sides.values() if item.get("notional")), Decimal(0))
    return float(notional / starting) / days, fills, None


def market_for(run: Mapping) -> dict | None:
    """The market's daily returns over the run's trading window and the REGIME_WINDOW days before it
    (report.seams.market_returns); a failure becomes {error} so that only the market measures are empty."""
    from shared.errors import Refusal
    from report import seams
    identity = run.get("input_identity") or {}
    try:
        return seams.current.market_returns(identity.get("market_name"), identity.get("market_day"),
                                            identity.get("universe_rule"),
                                            datetime.fromtimestamp(run["trade_start_ns"] // 10**9, UTC)
                                            - timedelta(days=REGIME_WINDOW),
                                            datetime.fromtimestamp(run["trade_end_ns"] // 10**9, UTC))
    except Refusal as exc:
        return {"error": f"{exc.code}: {exc.message}"}
    except Exception as exc:  # the market is read apart from the ledger; its failure empties only these measures
        return {"error": f"MARKET_RETURNS_UNAVAILABLE: {type(exc).__name__}: {exc}"}

