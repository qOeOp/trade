- `doctor.py scan` no longer lists, under every object of an earlier audit, a scenario that audit missed once a later
  audit ran it on any object (a missed scenario is the whole scope's, as `report` counts it), and counts an audit that
  only showed claims under an item in that item's `audits` (#4259).
