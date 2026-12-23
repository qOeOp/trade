# Capital use

Capital use is the context for drawdown and for the holding structure: read it first.

- The run report's `capital` section is sealed by the code and never recomputed: the peak notional,
  labelled as sampled per bar, not a tick extreme; the peak locked margin, from the account, resting
  orders included; time in market, the share of bars holding a position. Average notional,
  time-weighted with flat bars counting zero, is the report's `mean_notional`, the mean of the daily
  `mean_gross_notional` in the tables; its share of equity is not stored, so derive it from the same
  days' equity and say so. An exposure row labelled with
  bar time T holds what was open after every event before the next bar, valued at T's MARK; a bar
  without rows ended flat; a position opened and closed inside a bar has none. Never revalue
  positions or derive capital use from the account report alone. When the run has no exposure
  readings, it cannot answer capital questions: say so and put it in the limitations.
- Participation answers capacity questions, when size could be large against minute volume. Read
  the run report's `capital.participation`, sealed from the engine's per-fill minute volumes
  and never recomputed. It gives each fill's quantity, whatever its order type, over the LAST volume of
  the bar it met, weighted by count: the median, p95, p99 and maximum. It also gives `minute_max`, the
  most one contract filled in one minute over that minute's volume. Fills with no bar, on zero
  volume, and the engine's own settlement and liquidation fills are counted apart, outside these
  figures; those `above_volume` counts stay in them. Read the values under the run's execution environment. Each fill's row is in `reports/fill_volumes.csv`
  of the kept directory or of a reproduction.
- When the reading is null (`limitations` says why), compute it from that directory instead.
  Take the fills from the tables and divide each fill's quantity by the volume of that instrument's
  one-minute LAST bar at the run's market day (`market_bars` with `market_day`,
  continued from `next_start`). A fill at T belongs, under bars execution, to the last bar closed by
  T (`ts_open_ms` + 59,999 ≤ T), under quotes execution to the bar opening at T floored to the minute. Give the same
  figures (percentiles by nearest rank), and say whether fills are weighted by count or by quantity. Record what you computed as a
  `search_exposure` judgment (the research-round skill's next decision).
- Read it against the bars fill model. A resting limit order takes at most a quarter of a bar's
  volume at each of the bar's prices it crosses, so it fills in pieces over several bars; a low
  value means many bars were needed, not low impact. A market order's fill is not capped: a value
  above a quarter means the backtest filled more than the bar offered at that price, and above one
  more than the minute traded. Treat both as capacity warnings on modelled fills, never as measured
  execution quality.
