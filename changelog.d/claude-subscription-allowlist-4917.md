- Engine (fix): a strategy's subscriptions are refused unless the runtime contract serves them, judged against every
  native `subscribe_*` and `request_*` of the installed `Strategy` rather than a hand-kept list; `request_instrument(s)`,
  `subscribe_instrument(s)`, `subscribe_signal`, `subscribe_socket_state` and `subscribe_topic` now end the run with
  `SUBSCRIPTION_OUTSIDE_CONTRACT` (#4917).
