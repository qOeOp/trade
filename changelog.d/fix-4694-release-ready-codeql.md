- `release-ready` also wakes when a main commit's CodeQL run starts or ends, so a commit whose scan finishes last, or
  is rerun after a failure, reaches `main-ready` without waiting for the 15-minute schedule (#4694).
