- Registration (fix): `source review` checks that the trial is a precheck of the named candidate on the named image
  inside `precheck.record_review`'s one writer connection, after resolving the image with no connection open; the
  command no longer repeats the review body check, and a review items file that names `trial_id` or `verdict` is
  refused instead of overridden. `evidence add` refuses an empty bundle before it connects (#4972).
