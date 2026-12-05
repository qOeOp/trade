- A strategy source that reaches a native `subscribe_*`, `unsubscribe_*` or `request_*` through `super()` or a
  strategy class (`Strategy.request_bars(self, ...)`) is refused at load as `SUBSCRIPTION_OUTSIDE_CONTRACT`, as an
  order command reached that way is `ORDER_RULE`. Such a call skipped the run's subscription contract, the warm-up
  and Paper's subscription journal with no breach recorded; a source calls them on the instance (#4500).
