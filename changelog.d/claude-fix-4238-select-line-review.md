- `source review` refuses a passed verdict on a precheck that did not complete cleanly (native or audit stage not
  exited 0, an outcome other than completed, or a runtime failure) with `REVIEW_INVALID`; such a review used to let
  `research line select` open a line from a start whose only precheck crashed. `research line select` also counts a
  passed review only of the start's own source: a same-code twin's no longer admits an unreviewed start
  (`START_REVIEW_REQUIRED`) (#4238).
