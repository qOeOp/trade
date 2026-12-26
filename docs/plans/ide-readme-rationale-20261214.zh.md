# ide/README.md 移出的设计理由

> 2026-12-26 精简；原文：[ide-readme-rationale-20261214.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/ide-readme-rationale-20261214.zh.md)

2026-12-14 从 `ide/README.md` 移出；2026-12-26 只留 README、代码和其它计划没有写的理由。不是现行规范。

## Following the ledger

- When the head moves, each open page's graph is fetched once at the new head, the latest only. Whatever did not change keeps
  its object, so a new head that changes nothing redraws nothing.
- Any completed graph of the same line and `since` can be shown while a newer head is computed, so a page gets a graph even if
  the ledger moves again during the calculation. An unnamed default does not borrow a graph from an older head, which may have
  selected a different line.
- Pending requests keep their place in the queue as their target head is coalesced, so a busy line cannot keep overtaking a
  newly selected one.
- When `research unchanged` says a head move cannot reach a named line's graph, the view is kept under the new commit and only
  the trial counts are read again: they cover the whole ledger, so they are the one part that moves. Any doubt draws.
- A page also keeps the last view in IndexedDB (32 lines) and shows it at once; the service answers `unchanged` only to the
  build that drew it.
- The Research line menu keeps its loaded choices while a newer index is fetched, so a refresh never replaces useful choices
  with an empty loading state. Concurrent reads of one commit are one product call.

## The page

- One monospace face for letters and digits alike, so a reading's digits, point and % share a height. Chinese falls back to the
  system face offline: its slices load from jsDelivr only for the characters on screen.
- The lineage canvas pans only as far as its content, so it never opens on empty trials; older prechecks stay in the version's
  Replays table instead of opening an empty span before the graph. Opening or closing a side leaves the canvas where it is.
- The recommendation is shown only by its version's mark; its history is in the Recommended menu.
- Charts: grey data, colour kept for what the chart is about; labels in text colours with a coloured mark beside them.

## Chinese translation in Details

Runs in the browser (TranslateGemma 4B, q4, about 3.1 GB from Hugging Face, WebGPU), loaded only on click. No text is sent to a
translation service or written to the ledger. The instruction states trading term meanings (long means 多头, short means 空头). The
original stays visible so the quality can be compared. The worker removes only its own obsolete model files from the cache.
