- Deploy (fix): `deploy/update.sh` moves the workstation with the update code of the version it moves to: when the
  checkout's `deploy/*.py` differ from that version's, it runs that version's own, read from the channel's Git source,
  as the release tick runs each version's own control code. A checkout behind or ahead of the admitted version no
  longer decides its move (#4936).
