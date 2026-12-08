- Market (fix): `market follow` asks for a bar month's daily archives only when its last day closed within `LAG_DAYS`;
  a month closed longer ago is imported without listing them (#5006). A contract's later metrics months wait while an
  earlier month still waits: for a day closed within `SETTLE_DAYS` and not yet published, or for an import or
  download that is retried next round. Before, only the later days of the same month waited, so the newest market day
  could pass a month-end hole that fills in later (#5007).
