- Breaking (deploy): the one-time move of the v0.5 ledger from the research repository's branch `v0.5` onto `main`
  (0.5.4) is removed, now that the v0.6 cutover has run on the workstation and the release host. A ledger or mirror
  that still tracks any branch but `main` is refused by `deploy/update.sh` and the release tick, with nothing changed;
  a mirror's start no longer drops other tracking branches or fetches a missing line tag.
- Breaking (deploy): the release host's data generation journal (`generation.json`) drops its `kind` key and always
  holds `archive`; a journal an earlier version left is refused, as every earlier format is before 1.0.
