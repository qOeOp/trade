- Live (change): the Live pages mark the positions of a run not yet ended (unrealised P&L, stop distance) at its own venue's mark
  price, which Live control reads from Binance's public `premiumIndex` (`live/marks.py`; Demo runs at Demo's prices)
  while its listing is read and serves in `/api/live`, instead of the Market overview's prices.
- Deploy (change): the release host's Web no longer starts the Market overview (`TRADE_IDE_OVERVIEW=0`, about
  145–210 MiB): its Market page and phone Market tab are on the workstation only. The release probe of
  `/api/overview/health` is gone (the routed `/api/live` probe covers the Live pages' prices) and the tick's Web
  health notice probes `/api/live` in the overview's place.
