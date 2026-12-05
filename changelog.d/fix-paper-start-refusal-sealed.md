- A Paper runner refused before its node runs now journals the refusal wherever it is raised (the universe, the
  recovery binding, the native cache, `plan`, `build_node`), not only at load, so the seal carries `REFUSED:<code>`.
  The daemon seals such a run (its journal ends in the refusal, with no summary and no clean checkpoint) and an orphan
  (a declared run whose containers never ran) instead of resuming it on every pass; `resume` refused both forever
  (#4163).
