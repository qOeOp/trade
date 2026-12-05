- A SIGTERM or SIGINT pause of a Paper run that cannot publish its checkpoint (a source timer, an entry waiting for
  its terms read, an order no checkpoint can restore, or a run that had not started its sources yet) now journals why
  as a `PAPER_RECOVERY_UNAVAILABLE` refusal, so its seal carries `REFUSED:PAPER_RECOVERY_UNAVAILABLE` with the reason.
  Such a run used to be sealed as an ordinary SIGTERM end, the reason only in the runner log (#4161).
