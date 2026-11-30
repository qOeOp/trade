- Fixed: a delisted contract no longer holds the market's latest day back. A contract's metrics count toward that day
  only while it has a LAST bar after its last metrics day once the bars are more than 3 days (`sources.SETTLE_DAYS`) past it; before, a contract delisted
  in the metrics' newest month or the one before it pinned the day at its delisting until a later month rolled it out (#3977).
- Fixed: a month whose symbol Binance gave to another, ineligible contract (an equity listed that month, its bars not
  imported) no longer names the earlier coin as a member when the coin traded through the month's eve: members are
  drawn from the contracts the import classifies eligible in that month (#3977). Stored months do not change: a
  directory holds the corrected members once it is built anew, and importing such a stored month again refuses
  `UNIVERSE_CHANGED`.
- Fixed: an export refuses a contract name outside the market's symbol shape (`SYMBOL_SHAPE`), a `/` or `..` included,
  before it makes any directory: the name was joined to the cache path, so `../` created directories outside it (#3977).
