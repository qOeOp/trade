- Engine (change): the replay venue's starting balance and an exported instrument's minimum notional are made with
  `Money.from_decimal` instead of passing through a float (the amounts are unchanged), and the replay's margin copy
  of an instrument keeps its native `tick_scheme` (#4919 items 3 and 10).
