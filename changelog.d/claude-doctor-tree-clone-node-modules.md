- `doctor.py`'s audited tree gets a copy of a Next package's install (an APFS clone on macOS) instead of a link to
  another checkout's, which Turbopack refuses, so `docs-site` builds in it; Node reach drops a script URL's query and
  skips `.next/` build output (#4475).
