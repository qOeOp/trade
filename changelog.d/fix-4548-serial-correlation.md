- The deflated Sharpe (`research status`, `research history`) scales the variance of a run's daily Sharpe ratio by
  Lo (2002)'s serial-correlation factor 1 + 2 Σ ρ_k over the lags `sharpe_lo` reads; it assumed independent days, so
  a single serially correlated trial (AR(1) 0.3–0.5) read 0.95 or more 2.4–3.4 times as often as nominal. A series
  whose factor is not positive has no deflated Sharpe (#4548).
