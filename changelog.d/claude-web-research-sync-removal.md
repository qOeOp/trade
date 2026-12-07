- IDE (change): the page's research sync (Sync DoltHub in the ledger menu, its status-bar item and the phone
  Research tab's sync line), the `trade-research-sync` meta, `ide.py serve`'s `/api/research/` forward and the
  research mirror's POST are removed: no deployment showed them (the only mirror is the release host's, whose
  execution-plane Web refused the sync). The mirror still syncs itself every 60 s, and `--research` still gives the
  page the mirror's head. The release host's `/api/research/sync` answers 404 instead of 409.
