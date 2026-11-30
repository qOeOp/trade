- product-doctor: `doctor.py scan` no longer reports when records last examined each object, item or `@` name, nor a
  queue of what they left unexamined (no record wrote a table it could read); an evidence gap is an issue instead.
  Its `fixed_files` is the ten product files fixed most (three times at least), tests excluded. `probe --before` and
  the report's "At the last audit" column are gone; `run` and `unexamined` judge a subject against `--tree`
  (default `origin/main`), as the other commands do. Find stops when fixing outpaces findings or the last two `find`
  audits confirmed nothing above minor and no repair since recurred.
