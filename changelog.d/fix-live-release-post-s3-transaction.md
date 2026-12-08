- Live (fix): during a release handover on a host without the Agent (since v0.6.15), the previous version's Live
  control keeps its maintenance (restarting an interrupted run, key checks, recycling) and notification settings: it
  read a release transaction that names no Agent as unknown and refused them `LIVE_RELEASE_UNAVAILABLE` (#4991).
