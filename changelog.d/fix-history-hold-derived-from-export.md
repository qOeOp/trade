- `line history` now holds a segment on a position or order left open at a termination the export derived, whatever
  runtime replayed the failing runs. The hold used to look for "derived from the data end" in the audit finding,
  which runtimes built before #4569 do not write, so segments replayed on such a pinned image never held. Whether a
  termination is derived is now read from the export's receipts, which its `export_sha256` covers. A termination a
  notice announced still never holds (#4666).
