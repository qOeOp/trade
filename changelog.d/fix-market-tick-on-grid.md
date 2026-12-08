- Market (fix): an export whose prices from the window's start lie on the terms' tick trades on that tick written at
  the export's price precision (a tick of `1` over history needing one decimal is `1.0`), as Paper and Live trade; it
  was widened to the precision's finest step whenever the tick was written with fewer decimals than the history
  needs, and reported `price_precision_widened` (#5008). On the market today this changes only YFIUSDT (tick 1, prices
  off it until 2021-09-04 20:09 UTC): a reproduction of an existing pool run that includes YFIUSDT on a window starting
  after that now exports YFI at tick 1.0 instead of 0.1, so it gets a different export fingerprint and slightly
  different YFI order and fill prices. Paired native replay (same image, YFIUSDT March 2024): the same 167 orders and
  140 fills, fill volumes, exposures and funding; 130 order and 33 fill prices on the 1.0 tick; final equity
  99,259.04 → 99,252.83 USDT.
