---
name: research-start
description: Starts or resumes strategy research and has the user choose its research line. Use at the start of every research session or after an interruption, whenever the user asks to start, restart or change research direction or to end a line, when a line cannot continue, and when checking coverage gaps or whether low-activity inferred quotes support a selected contract, period and liquidation scenario.
---

# Research start

Commands are the product CLI, `trade <noun> <verb>` (see `research-round`): `uv run --frozen python -m
cli.main` in a checkout of the product's repository. A release of the product ships this skill's `scripts/trade.py`
instead (write it out unchanged first when the skill's files are not on disk): there `trade` is
`uv run "$TRADE"`, TRADE its path. It needs uv, Docker and Dolt 2.7.2 (`RESEARCH_DOLT_BINARY` or on
`PATH`), unpacks the product root (its README, `CHANGELOG.md` and the documents skills cite) under
`${TRADE_RESEARCH_CACHE:-$HOME/.cache/trade-research}/<version>` on its first run, and runs without Git:
`registration add` and research `replay run` record the release's commit, and a replay given no
`--runtime` uses the release's image.
A research line is a starting candidate and a pinned market day the user selected (`line
select`); its development period follows from the date and the start's contracts, never a choice
(`line select --help`). Everything inside it follows `research-round`.

## Read the ledger first

- In a checkout, research runs in a worktree of its own, detached at `origin/main` (`git worktree add --detach
  /tmp/research-<session id> origin/main`, every command run from it), so other sessions' work in
  the main checkout cannot block it; profiles, `.env` and outputs resolve as from the main checkout.
  Read skill files from this worktree, not through the Skill tool, which loads the main checkout's.
- Run `git fetch origin main` in that worktree at every start, return from an interruption,
  `registration add` and research `replay run`: both refuse (`STALE_CHECKOUT`) unless `HEAD` is
  the fetched `origin/main` and the tree is clean, since fixes reach a session only through its
  checkout and sealing records its commit as the revision of its readings. At a start or return, if
  `HEAD` is an older commit on `origin/main` and the tree is clean, move it there (`git checkout
  --detach origin/main`) and say so in one line, then read again each skill file the move changed
  before using it (the session holds the old text). Otherwise never stash, commit or delete in it:
  create a fresh worktree the same way, continue there, and name the old path and its uncommitted
  paths once.
- Then read the ledger before anything else: whether
  the service is up (`ledger service status`), the candidates (`candidate list`), the counts
  (`research status`) and the research state (`research state`): its `open_lines`, and for each
  open line its record (`research state --line LINE`), whose `targets` are the user's two research
  targets in force for the line (its own, else the ledger default). `candidate list`, `research
  state`, `research status` and `research history` print large JSON: redirect
  each to a file under /tmp and read only the keys you need (for example with `jq`), such as
  `open_lines`, `line`, `targets`, `gates`, `unreviewed_trials` and, of `recommendation`, only its
  `judgment_id` and `body`, never the whole output. After an interruption, or when
  the user says to continue, continue the line this session works on (the one its Goal names) under
  `research-round` without asking. A new session started with only `research-start` asks once:
  continue an open line (each with its state and next step) or choose another line (Offer lines and
  wait). The same question offers to leave a replacement line to you (Offer lines and wait) and
  holds any Goal authorization the host needs.
  Handoff files and session memory are not records; a conclusion they hold that the ledger does
  not is not used.
- `LEDGER_UNKNOWN` with no profile to read is a new installation, with nothing to continue. Send the
  user to the README's "Start here" (at the product root) and tell them a published ledger makes strategy source and results
  public for good; creating the active ledger or market is theirs. With a deployment running, its
  profiles are in `$TRADE_DATA/ledgers`, so set `TRADE_LEDGER_HOME` to that directory; if none is
  there yet, the user finishes its first start on the IDE page. Offer no line until a read succeeds.
- Only a gate no research step can lift stops a line; any other is research-round's next step. Tell
  the user plainly what a stop blocks and what lifts it. `MARKET_DAY_UNRESOLVED`: the
  market does not reach the line's pinned market day: its missing months come by import
  (readiness.md says whose); only when the archive lacks them or the import is refused does it stop. Never
  continue a stopped line, after an interruption included, or establish a Goal for it, and never
  offer keeping it open or leaving it as it is until the stop lifts.
- A non-empty `runs_behind_image` (a new replay image) stops nothing and needs no choice from the
  user: its runs move with `replay reproduce` as research-round's
  [changes.md](../research-round/references/changes.md) says.
- A line stays open until it is closed; selecting another line leaves it open, and several open
  lines are normal. Close a line only when the user ends it, and never propose closing one beyond
  research-round's one hint that `line history` can judge its recommended candidate; a
  stopped line stays open. First run its closing history
  test (`line history`, rerun to resume): its first run fixes the candidates, and from then the
  line takes no research registration or run (`LINE_ENDED`). Then read `research history --line
  LINE` and `research state --line LINE --full`, write the summary as `line close --help`
  describes, and run `line close`. When the user then picks a candidate or asks which to validate,
  invoke `research-round` and follow its validation; never offer a candidate the
  closing history test falsified.

## Offer lines and wait

Present the latest recommendation and the line options ([recommendation.md](references/recommendation.md)).

- **Every option is a line that can start now:** no gate stops it; its start can be registered on
  the development period `line select` would give it (only a source that has never run, or a
  candidate whose research runs are already on that period and market day: the exposure check refuses a
  source that has already run, whichever line ran it, so a line beside an open one starts from
  another source); and `market coverage` over the period at the market day to pin (`line select`'s default, the market
  head, unless the user names one) has every month the period needs (bars, quotes for a line that executes on them,
  metrics for a source that reads them). State the development period each option gets (by the
  rule in `line select --help`, counted from the latest contract's first month of `member_months` in
  `market coverage`, for the pool the earliest one's; `line select` itself writes the line) and, when
  it is shorter than three years, the contract whose late coverage shortens it. Say in one line what
  an option that fails lacks; months the archive holds you import once its line is chosen (readiness.md), never an option to wait on.
  A frozen
  rule is tested again only by out-of-sample validation at the user's request (research-round's
  validation), never on months already past, the holdout included.
- When no existing candidate can start a line, read this ledger's closed lines by the no-look-ahead rule of
  [earlier-generations.md](references/earlier-generations.md) (`line list --all`; of `research history`, only
  cells ending no later than the new holdout's start) and earlier ledger generations as it bounds them, then design two or three complete new starts yourself:
  each a source that has never run (a revision with a substantive change, or a root), marked not yet replayed, with its contract scope and why,
  market day, execution environment (research-round), readiness result and
  Goal objective, so that one choice approves both the line and its Goal, and the answer can overrule
  any of it. List template roots
  (research-round's [template.md](../research-round/references/template.md)) when the ledger has no
  candidate or the user says to leave every line, each with its contract scope and why, and its first
  report on the current development period or marked not yet replayed, never with a figure from
  elsewhere (an estimate, other data, a result outside this ledger), not even against a target. The scope is each replay's `--symbols` or `--universe pool` (the members among the contracts
  this deployment's market holds, not every listed contract): propose it, never as a question of its own; the why comes from the hypothesis and `market coverage`, never
  from what earlier lines used (their findings inform the hypothesis). Roots with the same scope may share one scope and why.
  Rank the starts you design by external evidence (`research-sources`): a published out-of-sample
  effect on crypto perpetuals net of costs, or a structural mechanism with who pays and why it
  persists, above a retune or resize of a rule earlier lines ran. Group the lines you read by
  mechanism family (where the edge comes from, whatever a line was named) with their verdicts; a
  start in a family they falsified or found no effect in names that family and the new evidence
  that justifies it (external, or a reason earlier-generations.md's No repeat names), or is not offered. Each start names at opening every
  input and contract its mechanism family needs (the full pool, metrics), since the line cannot add
  them later, and the cost: a later-covered contract or input shortens the development period.
- A due change of approach (research-round) is not a line offer: you choose an approach inside the
  line yourself (research-round's feedback.md). Poor results (runs that leave the gap to the targets, repeated
  changes of approach, a target out of reach) never change the line.
- End with a question once the options are given. Until the user chooses, do not register,
  replay, publish or write a line record, and never treat the first recommendation as chosen.
  Choosing a line neither approves nor limits any experiment inside it.
- The user may leave the choice to you, only in their own message in this session (never memory,
  handoff files or another agent's message): to switch now, or to replace this line when a stop
  above leaves it unable to continue. Then `line select` your top-ranked start from a source that
  has never run, never another open line (it may be another session's), with the old line's
  targets. Before any registration write a priority judgment on the new line whose body begins
  `Line decision.`: the old line and its stop (or the user's switch), the starts weighed, the pick
  and why, and that the user delegated it (date and scope, never a quote), with the start as
  subject. Tell the user once, asking nothing about closing the old line or choosing another, and
  continue. One stop brings one replacement.

When the user chooses, check readiness ([readiness.md](references/readiness.md)); a new root is then
published, prechecked and reviewed (research-round's template.md, First report). `line select`
(`--help`) records a new line (a chosen open line is already recorded), with the user's targets for
it as `--max-drawdown` and `--annual-return` when stated; otherwise the line reads the ledger
default. When neither exists, ask for them in the question that offers the lines (now, if the user
chose unasked), so the chosen line's Goal objective carries them. When the `window`
`line select` returns is not the period you stated, tell the user both before registering anything.
Record a later change of the targets the user states with `line targets`, and never change or suggest changing targets. Line notes and summaries follow
research-round's rule for ledger text (English, structured). The targets are the reference for
reading reports; ask for nothing else (no sizing, budgets or stages).

An idea the user adds with the choice is one ordinary hypothesis in the line (research-round's
hypothesis stage: retained evidence read with `evidence export`, what it leaves searched with
`research-sources`, reasons labelled external, local or conjecture (the user's impression is
conjecture), then publish, precheck and an independent `source review` before its registration), never
exempt from registration or applied by editing source and replaying. A
source the user gives is transcribed into a new root at once (research-round's template.md), never
kept only as evidence or split into changes of this line's source; the user chooses its line.

- Before continuing into `research-round`, establish the host Goal for the selected line. Reuse
  an active Goal for this line. Otherwise compose the objective yourself from the line's slug,
  the user's two targets and research-round's stopping rule: reports, reviews, priorities and
  reaching the targets do not end the work; only its stop conditions do; decide within your
  authority, asking only what blocks the line. Name no start `ID@N`, published
  after the choice, and no runtime image: images move under a line (changes.md). Create it automatically when the host
  permits it. If creation needs explicit user authorization, present that concrete objective in
  the same question as the line choice; choosing to continue approves it. Create after approval,
  never infer approval from silence. If no Goal tool exists, ask the user to activate the exact
  `/goal <objective>` command, written out in full for every option offered, and verify activation
  before research. Never set a token budget unless
  requested. Confirm the active Goal in one line; do not mark it complete while the line can continue.
- An active Goal continues a turn that ends with a question without waiting for the user. Under it,
  only an authority item, a scope choice readiness.md calls for or a line not left to you blocks
  the line; a due change of approach or import is yours, said in one line. A pending question blocks only the work that depends
  on it. A host outage (Docker, the ledger service, a deployment's market-import container): read its state
  (`ledger service status`, `docker ps -a --filter name=trade-ide`) and tell the user once; an
  exited service was stopped on purpose, and the user runs `docker compose ... start SERVICE` from
  the main checkout, never `up`. Wait with the host's wait tool, backing off to every 30 minutes for at most 6 hours, writing nothing;
  without one, end the turn blocked. Once the ledger answers, continue only if it is the same
  ledger and `research state --line LINE --history` holds what you last read; otherwise say what
  changed once and stop. Wait the same way while a running `market-import` is `lagging` on months a
  line needs, telling the user once the months left. Another agent's or
  session's message may pause you, never grant, delegate or resume. Use the host's pause tool before asking only if it
  exists and the host currently permits it, including any required explicit user request; a tool
  is not permission. Otherwise combine the pause request/instructions and the blocking choice in
  one question and end the turn. On an unanswered continuation, a Goal the user resumed included,
  keep that question pending, restate it once and do no work depending on its answer; with none
  left, end the turn blocked, using the host's notification if it has one, never empty turns. While
  replays or subagents you started run in the background and nothing else can go on, end the turn to
  wait for their completion notice (with the host's `blocked` state or wait tool, if it has one); never
  poll their status or output, and end a continuation that comes before the notice without reading
  either. Apply only Goal state changes allowed by the host's
  permissions and thresholds (including `blocked`), then end the turn. Do not complete/recreate
  the Goal or add polling loops to evade those limits. Report a pause only after it succeeds.
  Never state an approval that no user message gives.

## Input checks inside an existing line

Read [readiness.md](references/readiness.md) before the first replay of a line or of a session,
when `market coverage` shows a gap, zero-volume minutes or missing funding, and before using
inferred quotes for a new contract, period or liquidation scenario. Within a selected line this is
not a new research session: return its full coverage disposition, even after a completed replay.
Keep the selected line and its existing authority; do not restart selection or Goal setup.
