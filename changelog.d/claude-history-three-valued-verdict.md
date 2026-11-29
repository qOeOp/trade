- The closing history test combines the veto years and the holdout as a three-valued `and`: with a reading missing
  (and a control run present, since one that does not reproduce voids the row), a part already short of the targets
  decides the verdict (`meets_targets` false, `judged_on` `veto`, `holdout` or both),
  so validation registration and Live refuse such a candidate `CANDIDATE_FALSIFIED` instead of `HISTORY_UNDECIDED`;
  it stays undecided only when no part it read falls short. `judged_on` gains the value `veto`. The Live page's
  `LIVE_HISTORY_UNDECIDED` text names what is missing instead of "Close its line first" (#3895).
