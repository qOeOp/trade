- `line history` exports a segment's inputs once for every participant replaying it with the same selection, lifecycle
  bundle and input flags, and removes the export once the last of them has sealed; those segments start one after
  another, so an export stays on disk only while its segments run. Before, each (participant, segment) pair exported
  and hashed the same inputs again (three exports of one input on three participants; ~1.9 h of export waits in a
  16 h closing test). Runs, inputs, their `export_sha256` and the order `ran` is returned in are unchanged (#4552).
