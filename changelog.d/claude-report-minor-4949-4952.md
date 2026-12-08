- Report (fix): `research unchanged` answers changed when a failed source review lands on a source with the same code
  (a comment or layout twin) as one of the line's sources, which masks the line's runs (#4949).
- Report (fix): `validation report` lists the bound run's sealed and availability limitations (#4950).
- Report (fix): `research state --line L --full` counts the line named in `facts.counts`, so its comparison table and
  multiple-testing reading are those of that line when several lines are open (#4951).
- Report (fix): the single-run report, its tables, a comparison and `validation report` each read a run from the
  ledger once instead of two to four times (`research compare` 4 reads to 2 for its two runs; `replay report` keeps
  one more read for its annual-return interval, made on a connection of its own) (#4952).
