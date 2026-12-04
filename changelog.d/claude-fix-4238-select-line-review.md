- `source review` refuses a passed verdict on a precheck that did not complete cleanly (native or audit stage not
  exited 0, an outcome other than completed, or a runtime failure) with `REVIEW_INVALID`, and `research line select`
  counts a passed review only on such a clean precheck of the start's own source: a review of a crashed precheck, or a
  same-code twin's passed review, no longer opens a line from an unreviewed start (`START_REVIEW_REQUIRED`) (#4238).
