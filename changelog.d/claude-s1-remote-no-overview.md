- Live (change): the Live pages mark the positions of a run not yet ended (unrealised P&L, stop distance) at its own
  venue's mark price, and its chart draws its own venue's one-minute candles, both read by Live control from
  Binance's public `premiumIndex` and `klines` (`live/prices.py`; a Demo run at Demo's prices) and served under
  `/api/live`, instead of the Market overview's prices and `/api/overview/minutes`.
- Deploy (change): the release host's Web no longer starts the Market overview (`TRADE_IDE_OVERVIEW=0`, about
  145–210 MiB): its Market page and phone Market tab are on the workstation only. The release probe of
  `/api/overview/health` is gone (the routed `/api/live` probe covers the Live pages' prices) and the tick's Web
  health notice probes `/api/live` in the overview's place.
