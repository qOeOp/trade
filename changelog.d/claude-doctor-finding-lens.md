- product-doctor: `doctor.py probe --item` keeps the audit item a claim came from (a refutation takes its claim's),
  `report` shows it and keeps the shown claims' items in the record; findings name who found them with one line,
  `Source / lens: SOURCE (ITEM)`, and `scan` counts per item the audits that examined it and the claims it showed
  (`lenses`) and the window's findings by source (`sources`), so the `self` perspective can count them (#4145).
