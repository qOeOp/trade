- A Paper run's readings, running or from a sealed run's stream, count the bars its runner took more than 2 s after
  receiving them (`handled_late_bars`), and the Runs listing shows them as "N bars handled late": a many-contract run
  whose decisions lag its bars no longer reads healthy. Late bars keep their meaning, received late (#4214).
