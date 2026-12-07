- `live compare` and the daily Live comparison read the evidence pack's market rows from its file on each pass instead
  of holding them, and keep of its bars for funding only each contract's latest close before each position event: a
  60-contract, three-day pack peaked at 949 MiB and now at 192 MiB, with the same comparison.json (#4826)
