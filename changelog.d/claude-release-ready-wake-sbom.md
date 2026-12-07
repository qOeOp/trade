- Release (fix): `release-ready` also decides again when `runtime-image-sbom` or the `release` run ends. Their checks
  land on main's head, and one still running when a version's commit was decided withheld it with nothing to wake the
  decision again but the schedule, which GitHub runs hours apart (#4934).
