- Breaking (deploy): the release plane no longer handles the Agent container of a version before 0.6.15: its release
  journal (`transaction.json`) holds exactly `candidate` and `previous`, so one carrying `agent_before` is refused as
  not in this control's format, and no release stops, restarts or prunes a `trade-release-agent-` container, nor names
  a running one when it compares the host with its version. The upgrade drops returning to a 0.6 version that ran an
  Agent; upgrade from 0.7.x only (#4933).
