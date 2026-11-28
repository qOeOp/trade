- Live: each repeated mechanism has one place (#3870 B1–B5): dropping the outstanding account read
  (`drop_observation`) and starting the next entry's read (`next_entry`, which now also checks that entries are open
  at both `dispatch_entry` sites); the denied-entries count reads the journal through `live_records.journal`; one
  give-back decision (`Session.give_back` returns whether the start ends as an interruption); one native-event
  recorder for the source and the Closer (`record_native`); one per-contract, per-side sum of Binance's position rows
  (`venue_legs`). Stricter in states normal use does not reach: a damaged journal counts no earlier denial; a STOP or
  source failure that arrives before an unread connected read ends the run instead of handing it back; a non-zero
  position row on a side other than LONG or SHORT, or any position row without a side, is not judged.
