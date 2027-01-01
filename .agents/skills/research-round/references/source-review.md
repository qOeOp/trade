# Source review

Read before a candidate's precheck and its independent `source_review`.

## Review requirements

1. Precheck the published source on the shortest window and fewest contracts the change needs.
2. The passed precheck's answer holds `send_to_reviewer`: send a fresh reviewer with no authoring
   context that line as it is and nothing else, no explanation of an item, earlier verdict or the
   author's view. The brief it names lists what the review reads (no returns, fees or PnL) and
   states the `brief_code` `source_review` asks for. When it is null or you no longer have it,
   `replay_report` with `trial_id`, `directory` (the precheck's `output`) and `review` (a new
   workspace path) writes the directory again and answers with the line; never write a brief.
3. It keeps the review bound to the precheck trial, checks only the four items below and records
   `source_review`. Use a new reviewer after a repair (Codex: `fork_turns: "none"`). Candidates of one batch that differ only in
   numeric constants may share one reviewer, which records one four-item review per candidate on
   its own precheck.

Api, causal and readiness are source properties, activity its precheck's; each guards one risk.

- **Api:** every native call in the source, not only the diff's, against the pinned image, whether
  or not the precheck ran it; it fails a container that grows without bound or work per input that
  grows with the history. Nautilus is compiled: `__doc__` and `inspect.getsource` give nothing; its
  signatures are in the `.pyi` stubs of the `nautilus_trader` package, which `source_search`
  searches and `source_read` reads as the service's own image holds them, the image new
  registrations pair with; a line registered on an older image keeps it: then read its stubs in that image with
  `replay_source` (`image` its registrations' `image_ref`, read with `ledger_sql`, `path` under
  `nautilus_trader/`; a task; a directory lists source files only).
- **Causal:** inputs precede submission.
- **Activity:** the precheck filled orders on every order path the change adds or alters, except one
  entered only after an order was denied or rejected (a run with such an order fails), an exit
  scheduled 7 days or more after its entry, which no precheck holds, or an order that can only follow
  such an exit: read that path's code and name it as unobserved. While any other never ran,
  activity is `unresolved` and the review `failed`.
  1. The active ledger admits one precheck of a source that sealed a fill or a position on a contract
     the registration trades, plus the one of item 2. Before each, find the window where every other
     such path runs, or two windows that together run them all, by publishing and prechecking the
     source on a `ledger_temp` ledger, reading which paths ran, never returns. Stop it
     (`ledger_temp_stop`) once the probe is done.
  2. When only activity is `unresolved` in the first one's review, precheck the same source once more
     where the paths the first left out run: at most 7 trading days, the same image, configuration
     and market day, both only on contracts the registration trades and with one in common. Give its
     `replay_report` the first one's `output` as `first_precheck`: its review counts a path as run
     when either precheck filled orders on it (`report.json` or `first-report.json`), while one that
     ran in neither leaves activity `unresolved`; the first one's own review counts the first alone.
     Cite the second's passed review. When it fails too, no such window runs them, or the source
     already had a second traded precheck, on any contract, drop the revision with a priority
     judgment (a root before its line: tell the user). Neither precheck it a third time nor change a
     rule or constant to get a new source past the refusal.
  3. Only after a completed precheck that sealed no fill and no position does a later one, where
     the paths run and whose review passes, lift the failure.
- **Readiness:** no decision before each indicator has converged on its warm-up history, not
  research-start's input-coverage check. Native `initialized` is not convergence for a recursive
  indicator ([causal-clock.md](causal-clock.md)).

## Causal check

1. Trace every price, indicator, equity or account-state input reaching order submission,
   including quantity inputs and minimum-notional prices, to its observation timestamp, and confirm
   each precedes submission as [causal-clock.md](causal-clock.md) states; a passed run audit does
   not cover them.
2. Read the prices with `market_bars` at the precheck's market day: the stored bars and funding
   the Catalog holds, each with the time it reaches the strategy (`ts_event_ms`, a bar's close).
   Read size step and minimum notional from `market_coverage`'s `terms` over the window at that
   market day, and the tick the replay used from the review directory's `input-coverage.json` (an
   export piece with `price_precision_widened` traded on 10^-`price_precision`, finer than the
   terms' tick: no mismatch).
3. Compare those times with submission; never script against the market package. Report
   unobserved branches as such. Native execution-state and lifecycle reactions retain their own
   event-ordering contracts. An input-clock failure follows [diagnosis.md](diagnosis.md).
