- A Live entry that joins the run's own positions is measured as replay measures it: its 3-times limit is 3 times the
  USDT wallet plus its unrealized result, and its cash floor (85% of the wallet at the first arming) is read against
  the wallet alone. Binance's available balance subtracts the run's own initial margin, so at leverage 3 every entry
  after the run's open notional passed about 0.45 times the wallet was refused `LIVE_FUNDS` and ended the run, and at
  any leverage the limit shrank with that margin. A flat start still needs wallet and available balance each covering
  the floor (#4211).
