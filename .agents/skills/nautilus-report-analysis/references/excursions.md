# Excursions (MAE/MFE)

The maximum adverse and favourable excursion of a closed cycle answers whether a loss came from a
signal that never moved or from a stop that cut a move short. It is descriptive only.

- Population: closed cycles with a `plan_tag` of an eligible run, from `tables()` with the run's
  kept or reproduced directory. Entry price: the quantity-weighted `last_px` of the fills of the
  plan's entry order (the order carrying that plan tag that is not reduce-only). Path: that
  instrument's one-minute LAST bars at the run's market day from the minute of `ts_opened_ns` through
  the minute of `ts_closed_ns` (`market bars`, as in [capital.md](capital.md)).
- MAE is the worst low (long) or high (short) against the entry price, MFE the best, both in bps of
  the entry price, counted by cycle. The first and last bars also hold prices from before the entry
  and after the exit: say so, or drop those bars and say that.
- Split by exit category ([exit-reasons.md](exit-reasons.md)): stopped cycles with large MFE point
  to the stop; losers whose MFE stayed small point to the signal. Record the analysis as
  `search_exposure`.
- A stop, target or threshold set or changed from these distributions is a fitted parameter: count
  it in that judgment's `Evaluated variants: K`, and test it only on a window it was not read from.
