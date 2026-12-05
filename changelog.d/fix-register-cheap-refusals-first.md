- `registration add` refuses a retry the ledger does not allow (`RETRY_NOT_ALLOWED` on an attempt without a capture or
  one with economic evidence on the same image), cited work without its source bundles (`SOURCES_REQUIRED`), a grid
  candidate without a cited source review (`SOURCE_PRECHECK_REQUIRED`) and a window other than the line's
  (`WINDOW_MISMATCH`) before it exports the market window and probes the image. On a 298-contract pool line each of
  these refusals used to wait four minutes for the export first (#4220).
