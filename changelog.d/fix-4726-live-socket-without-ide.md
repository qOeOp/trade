- The Demo control's requests and the release host's Live health check reach the control's socket through
  `live.reconcile.UnixConnection` instead of the IDE's proxy, and the package-layer test now reads the Python code a
  `python -c` string runs (#4726).
