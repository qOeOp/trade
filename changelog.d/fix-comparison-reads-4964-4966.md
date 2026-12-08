- Paper and Live (fix): a comparison group whose first input defect is a late aggregated bar names it as its `first`
  evidence (#4964).
- Paper and Live (fix): `paper compare` and `live compare` read each contract's archived minutes once (the coverage
  check reads only the last minute), and the archived MARK bars and the run bars' price precision only when a minute's
  equity difference is otherwise unexplained (#4966).
