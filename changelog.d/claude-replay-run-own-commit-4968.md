- Replay (fix): `replay run` reports the commit that sealed its run (`ledger_commit`), including the invalid run of
  a capture refused for size, instead of the head it read afterwards, which a concurrent ledger write could have
  moved (#4968).
