- IDE (fix): `ide.py serve` without npm on PATH no longer advises building the page by hand, which wrote no stamp and
  so never satisfied the next start; it says to put npm on PATH. The IDE README's dev steps install the page's
  dependencies first, name what makes serve rebuild, and point to `--help` for serve's options (#4940).
