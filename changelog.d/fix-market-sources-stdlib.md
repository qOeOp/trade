- Market (change): `market.sources` imports only the standard library; the Arrow kline tables it built
  (`archive_table`, `rows_table`, `KLINE_SCHEMA`) moved to `market.series`. Reading published funding and marks
  through it (`run_journal.published_settlements`) no longer loads pyarrow and numpy into a Paper or Live controller
  (45 MiB resident, measured); a Paper seal still loads them through `engine.audit` (#5009).
