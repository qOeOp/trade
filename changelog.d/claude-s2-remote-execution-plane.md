- IDE (change): `ide.py serve --execution-plane` serves Paper, Live, the line list and each line's recommendation only;
  the research graph and every read behind it (`/api/view`, `/api/events`, `/api/history`, `/api/trial`,
  `/api/comparison`, `/api/state`, `/api/testing`, `/api/bars`, `/api/research/sync`) answer 409
  `RESEARCH_ON_WORKSTATION`. Its page opens on Runs; the toolbar's Version lists each open line's versions (the
  recommended one first) for Run paper and Live's launch, which shows a recommended version's research reading from
  the line list. It has no Line-close history page, Sync DoltHub or phone Research tab.
- Deploy (change): the release host's Web runs with `--execution-plane`, so it draws no research graph (its view cache
  and the 450–768 MiB graph and history reads). A release no longer warms a line's graph (`/api/view` until ready, up
  to 30 minutes): the candidate and routed Web must answer `/api/lines` instead. Research is read in the workstation's
  IDE.
