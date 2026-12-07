- Deploy (change): the release host runs no Agent (about 85 MiB, and one 1 GiB candidate fewer at each handoff):
  no release creates one and the Web has no `/api/agent/`. The release that leaves a version that ran one stops
  it and starts it again only on rollback; the stopped container goes when that version's Web does. The release's
  `/api/agent/health` and `/api/agent/agents` probes and the tick's Agent health notice go with it; the public
  authentication probe reads `/api/paper/health`, `/api/lines` and `/api/live`; the settled comparison names a running
  Agent instead of requiring one; a return by hand names an Agent only for a version before this one
  (`deploy/remote/README.md`). The `trade-ide-agent` volume stays untouched.
