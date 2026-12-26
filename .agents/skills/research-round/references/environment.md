# Execution environment

Choose the execution environment, the runner argument `--execution` (never the source), before a
line's first precheck. Pass the same runner arguments except the window to every precheck,
registration and replay; `registration_add` takes the cited prechecks' image, and `replay_run` with
`registration` inherits it. The environment is part of the effective
configuration: a control and its candidate share it.

`bars` models no liquidation, so decide from the source's designed distance to liquidation: the
adverse move at which its largest allowed position reaches maintenance margin (a short of entry
notional N on equity E at maintenance rate m needs (E/N - m)/(1 + m), about +99% at N = E).

- When the window's prices can travel that distance while a position is held, margin decides
  survival: use `quotes` with `--initial-margin`/`--maintenance-margin` from Binance's bracket for
  the largest position. The website's table answers without a key, for today's tiers only: `POST
  https://www.binance.com/bapi/futures/v1/friendly/future/common/brackets` with `{"symbol": "BTCUSDT"}`.
  `exchangeInfo`'s `maintMarginPercent` is not the bracket.
- When the distance lies far beyond such moves and beyond the inferred quotes' measured error,
  `bars` suffices: report liquidation as unmodelled together with that smallest distance. At lower
  exposure `quotes` may still be chosen when the pinned market day holds them for every month of
  the trading window and research-start's readiness check supports the use.
- Before prechecking a candidate that changes the largest allowed position, recompute that
  distance and report it. Where `bars` no longer suffices, the candidate does not run under
  `bars`: keep the position smaller, or follow [changes.md](changes.md) for `quotes`.
