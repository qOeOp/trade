- Registration (fix): `source review` checks that the trial is a precheck of the named candidate on the named image
  inside `precheck.record_review`'s one writer connection, after resolving the image with no connection open; the
  command no longer repeats the review body check or reads the trial with its own SQL. `evidence add` refuses an
  empty bundle before it connects (#4972).
