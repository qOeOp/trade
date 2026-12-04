- A Paper position closed by partial fills of a fractional-lot contract (BUY 51200.3, SELL 30100.1, SELL 21100.2)
  reads flat: its span and its chart trade box end at the last exit, In market stops counting and the next entry
  opens; an order filled by such parts reads Filled. The fills were summed in float64 and left a residual; they
  are now netted at the quantity's printed decimals (#4262).
