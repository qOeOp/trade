- `market lifecycle` keeps a delisting whose settlement falls after the stored data end. When no notice states a
  clock 0 to 10 minutes before a contract's last stop (no trade after it), delisting notices naming the contract,
  published before that stop, whose every clock after their publication lies after it and at most a day later, give
  the span its PRE_CLOSE (the first one's publication) and a CLOSE at the data end, the clock the export derived
  before, citing those notices. Before, such a span got only the derived CLOSE with no PRE_CLOSE, so a causal
  strategy could not leave it (AERGOUSDT 2026-07-24: settled at 06:30, data ends at 00:00). A position or order still
  open at the CLOSE stays invalid. Every other case is unchanged; bundles already written stay as they are (#4677).
