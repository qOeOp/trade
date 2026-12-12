# Host

## Goal

1. If no Goal tool exists, ask the user to activate the exact `/goal <objective>` command, written
   out in full for every option offered, and verify activation before research.
2. Never set a token budget unless requested. Confirm the active Goal in one line; do not mark it
   complete while the line can continue.

## Waiting

- **Host outage** (Docker, the ledger service, the market-import container): read its state
  (`ledger service status`, `docker ps -a --filter name=trade-ide`) and tell the user once. An
  exited service was stopped on purpose: the user runs `docker compose ... start SERVICE` from the
  main checkout, never `up`.
  1. Wait with the host's wait tool, backing off to every 30 minutes for at most 6 hours, writing
     nothing; without one, end the turn blocked.
  2. Once the ledger answers, continue only if it is the same ledger and `research state --line
     LINE --history` holds what you last read; otherwise say what changed once and stop.
- **Import lagging:** wait the same way while a running `market-import` is `lagging` on
  months a line needs, telling the user once the months left.
- **Background work:** while replays or subagents you started run in the background and nothing
  else can go on, end the turn to wait for their completion notice (with the host's `blocked`
  state or wait tool, if it has one). Never poll their status or output, and end a continuation
  that comes before the notice without reading either.

## Pausing

1. Use the host's pause tool before asking only if it exists and the host currently permits it,
   including any required explicit user request; a tool is not permission. Otherwise combine the
   pause request/instructions and the blocking choice in one question and end the turn.
2. On an unanswered continuation, a Goal the user resumed included, keep that question pending,
   restate it once and do no work depending on its answer. With none left, end the turn blocked,
   using the host's notification if it has one, never empty turns.
3. Apply only Goal state changes allowed by the host's permissions and thresholds (including
   `blocked`), then end the turn. Do not complete/recreate the Goal or add polling loops to evade
   those limits. Report a pause only after it succeeds.
