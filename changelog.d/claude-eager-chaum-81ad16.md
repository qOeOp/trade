- `market lifecycle` reads every clock of a UTC list joined with a serial comma ("D1 T1, D2 T2, and D3 T3 (UTC)");
  it kept only the last one, leaving the contracts settled at the earlier clocks uncovered (#4097).
