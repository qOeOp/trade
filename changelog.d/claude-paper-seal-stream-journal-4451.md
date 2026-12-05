- `paper seal` no longer holds a run's whole journal: it compresses the journal by UTC day as it reads it in 1 MiB
  blocks, and each reading reads it again in blocks (late bars a few UTC days of closes at a time), with the same
  files byte for byte. Sealing a synthetic 176 MB, 842k-line journal of a 35 h, 200-contract pool run peaked at
  1564 MiB, above the Paper controller's 1 GiB limit, and now peaks under 400 MiB (#4451).
