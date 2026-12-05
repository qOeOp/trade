- Paper and Live now hand a source `PRE_CLOSE` for a perpetual Binance has scheduled for delisting, as a replay's
  lifecycle bundle does. Binance keeps such a contract at `TRADING` and moves its `deliveryDate` to the delisting time;
  the pinned Nautilus 2.0.0rc7 adapter only sent `CLOSE` once it had settled. The runner maps it as rc10's adapter does
  (nautechsystems/nautilus_trader#5691): one `PRE_CLOSE` per following source and process, from Paper's exchangeInfo
  read every 5 minutes and Live's account reads (#4093).
