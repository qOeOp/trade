- The Live launch page reads a candidate's replay evidence at the leverage typed in its Leverage row
  (`GET /api/live/candidates/<id>/<rev>/evidence/<SYMBOLS>/<leverage>`), as preparation does: a replay at another
  leverage no longer shows the evidence met while Start is then refused `LIVE_EVIDENCE_MISSING` (#3892).
