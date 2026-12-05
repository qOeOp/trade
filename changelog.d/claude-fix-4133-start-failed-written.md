- `paper start` whose run was declared answers `PAPER_START_FAILED` with `write_status: written` even when Docker
  stops answering while the failed start is sealed; it used to answer `RUNTIME_UNAVAILABLE` / `not_written`, telling
  the caller nothing was written (#4133).
