- The Demo control's requests and the release host's Live health check reach the control's socket with standard-library
  code alone instead of importing the IDE's proxy, and the package-layer test now reads the Python code a `python -c`
  string runs (#4726).
