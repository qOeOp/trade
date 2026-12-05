- `research state`'s `iteration.retunes` counts a registration whose candidates change only a number spelled as a
  call's string argument (`Decimal("0.07")` to `Decimal("0.06")`, `Price.from_str("0.10")`) as a retune; before, it
  read such a change as a rule change, so research-round's cap of two retunes per core never fired for strategies
  that write their sizing constants as `Decimal("…")` (#4554). A number string outside a call stays a string.
