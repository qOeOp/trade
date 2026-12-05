- `market lifecycle` judges each span of a contract's trading on its own: a span is listed when the notices give
  its start (a launch clock after a halt) and its end (a delisting's CLOSE, or still trading). Before, a contract
  with any halt the notices did not cover was dropped whole, so its noticed delistings were lost, e.g. AERGOUSDT's
  2025-03-27 delisting. The export now gives a listed contract's left-out spans derived episodes from the stored
  trades, numbered as `trade_halts` numbers them. A lifecycle bundle written from now on lists such contracts' noticed
  episodes (PRE_CLOSE and CLOSE) that earlier bundles left out. Bundles already written stay as they are, and replays
  on them do not change. The market directory and its universe rule do not change and need no rebuild (#4550).
