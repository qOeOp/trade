- `doctor.py sandbox-up` stops at once, naming the commit, when CI's execution image of the tree cannot be pulled. It
  built one locally for up to an hour instead, which then always stopped: an image built here has no registry digest,
  and `--runtime` takes only one (#4260).
