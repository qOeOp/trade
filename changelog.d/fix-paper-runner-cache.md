- Paper and Live (fix): the native cache keeps only the newest quote, trade, mark price, index price and funding
  update of each contract (`tick_capacity` 1) instead of Nautilus's default 10,000. The one-second mark and funding
  streams no longer grow a runner's memory for 2.8 hours (#4915).
  Measured on a 200-contract Paper pool over 3.5 hours: the runner levels at 503 MiB instead of 884.
- Paper (fix): checkpoint cuts, pauses and the stop sequence look only at the unclosed orders (the native open,
  in-flight and emulated indexes) instead of building every order of the run, and read the Sandbox account's
  calculation mode directly instead of serializing the account with all its events (#4918).
- Paper (fix): a disk error writing the recovery's dirty marker on the stop timer stops the run as a journal failure
  (`PAPER_JOURNAL_WRITE_FAILED`) instead of escaping the node's timer callback (#4926).
