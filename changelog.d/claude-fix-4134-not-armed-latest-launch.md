- A Live run whose first Start failed before launching (its slot released `never_armed`) and whose later Start armed
  no longer reads `not_armed` once that runner is killed or fails: it reads `interrupted` (started again by the
  Live service) or `unresolved` (the reconcile cue). Only a `never_armed` release of the latest launch counts (#4134).
