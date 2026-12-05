- A Paper runner refusal is now journalled wherever the runner raises it (the universe, the recovery binding, the
  native cache, `plan`, `build_node`), not only at load, so the seal carries `REFUSED:<code>`. The daemon seals a run
  whose journal ends in such a refusal (no summary, no clean checkpoint) and an orphan (a declared run with no runner
  container, which `resume` needs) instead of sending `resume` on every pass, which refused both forever (#4163).
