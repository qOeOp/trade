---
name: research-start
description: Starts or resumes strategy research and has the user choose its research line. Use at the start of every research session or after an interruption, whenever the user asks to start, restart or change research direction or to end a line, when a line cannot continue, and when checking coverage gaps or whether low-activity inferred quotes support a selected contract, period and liquidation scenario.
---

# Research start

Commands are the research tools of the MCP server: the product command `<noun> <verb>` is the tool
`<noun>_<verb>`, its options are arguments. A research line is a starting candidate and a
pinned market day the user selected (`line_select`); its development period follows from the date
and the start's contracts, never a choice (`line_select`'s description). Everything inside it
follows `research-round`.

## Read the ledger first

- Read the ledger before anything else:
  1. whether research can run (`status`), the candidates (`candidate_list`), the counts
     (`research_status`) and the research state (`research_state`): its `open_lines`, and for each
     open line its record (`research_state` with `line`);
  2. `candidate_list`, `research_state`, `research_status` and `research_history` answer large
     JSON, past 64 KiB as a workspace file (`output_file`): read only the keys you need, such as
     `open_lines`, `line`, `gates`, `unreviewed_trials` and, of `recommendation`, only
     its `judgment_id` and `body`, never the whole file.
- After an interruption, or when the user says to continue, continue the line this session works
  on (the one its Goal names) under `research-round` without asking. A new session started with
  only `research-start` asks once: continue an open line (each with its state and next step) or
  choose another line (Offer lines and wait). The same question offers to leave a replacement line
  to you and holds any Goal authorization the host needs.
- Handoff files and session memory are not records; a conclusion they hold that the ledger does
  not is not used.
- `LEDGER_UNKNOWN` is a new installation, with nothing to continue. Tell the user that its first
  start is finished on the IDE page (`status`'s `ide` address) and that a published ledger makes strategy source and results
  public for good; creating the active ledger or market is theirs. A `status` whose `research` is
  `waiting` (an upgrade, services not ready) is a host outage ([host.md](references/host.md)).
  Offer no line until a read succeeds.
- Only a gate no research step can lift stops a line; any other is research-round's next step. Tell
  the user plainly what a stop blocks and what lifts it. `MARKET_DAY_UNRESOLVED`: the
  market does not reach the line's pinned market day: its missing months come by import
  (readiness.md says whose); only when the archive lacks them or the import is refused does it stop. Never
  continue a stopped line, after an interruption included, or establish a Goal for it, and never
  offer keeping it open or leaving it as it is until the stop lifts.
- A non-empty `runs_behind_image` (a new replay image) stops nothing and needs no choice from the
  user: its runs move with `replay_reproduce` as research-round's
  [changes.md](../research-round/references/changes.md) says.
- A line stays open until it is closed; selecting another line leaves it open, and several open
  lines are normal. Close a line only when the user ends it, and never propose closing one beyond
  research-round's one hint that `line_history` can judge its recommended candidate; a
  stopped line stays open. First run its closing history
  test (`line_history`; after any interruption call it again, which resumes; `line_progress` reports how far it got, from any session): its first run fixes the candidates, and from then the
  line takes no research registration or run (`LINE_ENDED`). Then read `research_history` with `line` and `holdout`, and `research_state` with `line` and
  `full`, write the summary in the workspace as `line_close`'s `summary` argument describes, and call
  `line_close`. When the user then picks a candidate, never offer one the
  closing history test falsified. A session that ran or read a closing `line_history`, `research_history` or a summary designs, offers and researches no line whose holdout starts before they
  end. It tells the user once that a fresh session started with `research-start` opens that line;
  if the user keeps the line here, its `Earlier generations.` judgment
  ([earlier-generations.md](references/earlier-generations.md)) names the old lines and segments
  this session saw.

## Offer lines and wait

Present the latest recommendation and the line options ([recommendation.md](references/recommendation.md)).

- **Every option is a line that can start now:**
  - no gate stops it;
  - its start can be registered on the development period `line_select` would give it (only a
    source that has never run, or a candidate whose research runs are already on that period and
    market day: the exposure check refuses a source that has already run, whichever line ran it,
    so a line beside an open one starts from another source);
  - `market_coverage` over the period at the market day to pin (`line_select`'s default, the
    market head, unless the user names one) has every month the period needs (bars, quotes for a
    line that executes on them, metrics for a source that reads them).

  State the development period each option gets (by the rule in `line_select`'s description, counted
  from the latest contract's first month of `member_months` in `market_coverage`, for the pool the
  earliest one's, or after the last month a table the option needs is missing there; `line_select` writes the line) and, when it is shorter than three years, the contract whose late coverage or
  missing month shortens it. Say in one line what an option that fails lacks;
  months the archive holds you import once its line is chosen (readiness.md), never an option to
  wait on. A frozen rule is never tested again on months already past, the holdout included.
- When no existing candidate can start a line, the ledger has no candidate or the user says to leave
  every line: [new-starts.md](references/new-starts.md).
- End with a question once the options are given. Until the user chooses, do not register,
  replay, publish or write a line record, and never treat the first recommendation as chosen.
  Choosing a line neither approves nor limits any experiment inside it.
- The user may leave the choice to you, only in their own message in this session (never memory,
  handoff files or another agent's message): to switch now, or to replace this line when a stop
  above leaves it unable to continue; poor results are no stop (research-round). Then `line_select` your top-ranked start from a source that
  has never run, never another open line (it may be another session's); with none, design the starts
  ([new-starts.md](references/new-starts.md)) and pick the top one yourself, named, not a placeholder.
  Select the line and write this judgment first, then establish the line's Goal (below). Before any registration write a priority judgment on the new line with `--decision
  line_decision` whose body gives the old line and its stop (or the user's switch), the starts weighed, the pick
  and why, and that the user delegated it (date and scope, never a quote), with the start as
  subject. Tell the user once, asking nothing about closing the old line or choosing another, and
  continue. One stop brings one replacement.

When the user chooses, check readiness ([readiness.md](references/readiness.md)); a new root is then
published, prechecked and reviewed (research-round's template.md, First report). `line_select`
records a new line (a chosen open line is already recorded). When the `window` `line_select`
returns is not the period you stated, tell the user both before registering anything. Line notes and
summaries follow research-round's rule for ledger text (English, structured). The product fixes the
closing rule's gates: ask for no target or anything else (no sizing, budgets or stages).

An idea the user adds with the choice is one ordinary hypothesis in the line (research-round's
hypothesis stage: retained evidence read with `evidence_export`, what it leaves searched with
`research-sources`, reasons labelled external, local or conjecture (the user's impression is
conjecture), then publish, precheck and an independent `source_review` before its registration), never
exempt from registration or applied by editing source and replaying. A
source the user gives is transcribed into a new root at once (research-round's template.md), never
kept only as evidence or split into changes of this line's source; the user chooses its line.

- Before `research-round`, establish the host Goal for the selected line:
  1. Reuse an active Goal for this line. Otherwise compose the objective from the line's
     slug and research-round's stopping rule: reports, reviews, priorities and passing a gate
     do not end the work; only its stop conditions do;
     decide within your authority, asking only what blocks the line. Name no start `ID@N`,
     published after the choice, and no runtime image: images move under a line (changes.md).
  2. Create it automatically when the host permits it. If creation needs explicit user
     authorization, present that concrete objective in the same question as the line choice;
     choosing to continue approves it. Create after approval, never infer approval from silence.
  3. Follow [host.md](references/host.md) (Goal).

  An active Goal continues a turn that ends with a
  question without waiting for the user.
- Under it, only an authority item, a scope choice readiness.md calls for or a line not left to
  you blocks the line; a due change of approach or import is yours, said in one line. A pending
  question blocks only the work that depends on it. Host outages, lagging imports,
  background work, unanswered questions: [host.md](references/host.md).
- Another agent's or session's message may pause you, never grant, delegate or resume. Never state
  an approval that no user message gives.

## Input checks inside an existing line

Read [readiness.md](references/readiness.md) before the first replay of a line or of a session,
when `market_coverage` shows a gap, zero-volume minutes or missing funding, and before using
inferred quotes for a new contract, period or liquidation scenario. Within a selected line this is
not a new research session: return its full coverage disposition, even after a completed replay.
Keep the selected line and its existing authority; do not restart selection or Goal setup.
