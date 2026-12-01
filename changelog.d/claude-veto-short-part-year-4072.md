- Fixed (research): a closing history test whose whole veto years already miss a target now falsifies the candidate
  (judged on the veto) when only a part veto year has no passed run; before, it stayed undecided and
  `validation registration` looped on `HISTORY_UNDECIDED` → `line history`. Such a part year still blocks a passing
  verdict, and the History page's veto tip says which. `line select --help` and the `veto_years` docstring no longer
  say a part year is read in no verdict.
