---
name: research-round
description: Advances strategy research on a user-selected research line through preregistration, native replay, evidence interpretation and experiment selection. Use when writing strategy source, running or interpreting research, choosing the next hypothesis or parameter grid, when runs stop raising the recommended development Sharpe or a change of approach is due, or when recommending a candidate.
---

# Research round

Work within the line selected through `research-start`: its starting candidate, development window
and market day. Choose hypotheses, parents, controls and priorities within that scope. Stop and
explain before what only the user does or authorizes: anything on the real exchange account (a Live
run, an order, a credential), creating, switching or resetting the active ledger or market, deleting
or rewriting stored records, reading any credential other than the research data keys
`research-sources` names, weakening a refusal or audit check, adding a stored field, changing the
user's two targets (`line_targets`) or the closing rule's gates, and Docker or host configuration.
Position size, per-plan risk and notional limits are your design variables, set in strategy source;
changing them needs no authority. A sizing value you proposed stays your design variable when the
user picks or repeats it, never a user constraint.

## Research loop

Commands are the research tools of the MCP server: the product command `<noun> <verb>` is the tool
`<noun>_<verb>` (- as _), its options are arguments (- as _), and the runner arguments that follow
`--` on a command line go in `runner`, one word per item. Each tool's description states its
arguments, what it writes and what it returns. A file a tool reads or a path it makes lies in the
workspace the tools share with you (`$TRADE_DATA/workspace`; a relative path starts there), and a
large answer is a workspace file (`output_file`). A tool whose description says it runs as a task
(registration, source review, replays and their reports, `line_history`, `market_follow`) answers a
`task_id`: `task_status` shows its progress, `task_result` its answer and `task_cancel` stops it.
Resolve refusals through their `next_actions`, never bypass them. Repair a fixable refusal once, as
a new revision; the same refusal on that experiment again drops it with a priority judgment naming
the code (its registration and trials stay counted). A `CONCURRENT_WRITE` wrote nothing: keep no
evidence bundle for it. Give the line as `line` to every tool that takes it, even while it is the
only open line: another session may open one at any time.

A `references/` link resolves against this skill's base directory: Read that path directly, or,
for a skill served over MCP, its resource `skill://research-round/<path>` (`skill_read` with `skill`
and `path`), a `../<skill>/<path>` link that skill and path; never search for it.

Own initial failure diagnosis from source, native evidence and pinned inputs/runtime. Handle
ordinary strategy errors through [diagnosis.md](references/diagnosis.md). For a suspected product
defect, attribution may remain unresolved. A defect is confirmed when the same
call, repeated, answers against its tool's description or refusal contract. Write a confirmed one as a report the user can paste into
an issue of `qOeOp/trade` (not a product-doctor attach or hand-off), and leave filing it to them: the tool and arguments called, what it
answered, the product contract it conflicts with (a tool's description or a refusal), the version
`status` gives and what it blocks, without a credential, strategy source or ledger content the user
has not made public. Keep researching on what still works.

For a coverage gap, zero-volume minutes, missing funding or an inferred-quote contract, period or
liquidation use not yet validated, read `research-start`'s entry and readiness reference and return
its readiness disposition (its input checks inside an existing line).

| Stage | Commands | Read for this stage |
|---|---|---|
| Sources, parent, control and hypothesis | `evidence_export`, `evidence_add` | [hypothesis.md](references/hypothesis.md), `research-sources` |
| Candidate | `candidate_new`, `candidate_export`, `candidate_publish` | [strategy-authoring.md](references/strategy-authoring.md) |
| Technical evidence | `replay_precheck`, independent `source_review` | Review requirements below |
| Preregistration | `registration_add` | [hypothesis.md](references/hypothesis.md), [root body](templates/registration-root.json), [derived body](templates/registration-derived.json) |
| Execution | `replay_run` with `candidate` ID@N and `registration` | Registered grid and execution identity |
| Interpretation | `replay_report`, `hypothesis_compare` | [diagnosis.md](references/diagnosis.md), [attribution.md](references/attribution.md), [feedback.md](references/feedback.md) |
| Next decision | `judgment_add`, `research_state`, `research_status` | [feedback.md](references/feedback.md); [review.md](references/review.md) before writing a recommendation |

### Review requirements

1. Precheck the published source on the shortest window and fewest contracts the change needs.
2. Give a fresh reviewer with no authoring context only the directory `replay_report` writes with
   `trial_id` P, `directory` D (the precheck's `output`) and `review` R (a new workspace path):
   source, diff against the parent, technical report and input coverage, no returns, fees or PnL.
   Tell it to read its `brief.md`; nothing else, no explanation of an item, earlier verdict or the
   author's view.
3. It keeps the review bound to the precheck trial, checks only the four items below and records
   `source_review`. Use a new reviewer after a repair (Codex: `fork_turns: "none"`). Candidates of one batch that differ only in
   numeric constants may share one reviewer, which records one four-item review per candidate on
   its own precheck.

Api, causal and readiness are source properties, activity this precheck's; each guards one risk.

- **Api:** every native call in the source, not only the diff's, against the pinned image, whether
  or not the precheck ran it; it fails a container that grows without bound or work per input that
  grows with the history. Nautilus is compiled: `__doc__` and `inspect.getsource` give nothing; its
  signatures are in the `.pyi` stubs of the `nautilus_trader` package, which `source_search`
  searches and `source_read` reads as the service's own image holds them, the image new
  registrations pair with; a line registered on an older image keeps it: then read its stubs in that image with
  `replay_source` (`image` its registrations' `image_ref`, read with `ledger_sql`, `path` under
  `nautilus_trader/`; a task; a directory lists source files only).
- **Causal:** inputs precede submission.
- **Activity:** the precheck filled orders on every order path the change adds or alters; while one
  never ran, activity is `unresolved` and the review `failed`.
  1. Once an active-ledger precheck of a source sealed a fill or a position on a contract the
     registration trades, its first registration can cite no other. Before that single precheck,
     find the window where every such path runs by publishing and prechecking the source on a
     `ledger_temp` ledger, reading which paths ran, never returns. Stop it (`ledger_temp_stop`) once
     the probe is done.
  2. A precheck that traded and left activity `unresolved` ends the revision: drop it with a
     priority judgment (a root before its line: tell the user). Neither precheck it again nor
     change a rule or constant to get a new source past the refusal.
  3. Only after a completed precheck that sealed no fill and no position does a later one, where
     the paths run and whose review passes, lift the failure.
- **Readiness:** no decision before each indicator has converged on its warm-up history, not
  research-start's input-coverage check. Native `initialized` is not convergence for a recursive
  indicator (strategy-authoring.md).

`replay_explore` records an explore trial in the active ledger, which counts as exposure to its
data, and is never economic evidence.

### Environment

Choose the execution environment, the runner argument `--execution` (never the source), before a
line's first precheck. Pass the same runner arguments except the window to every precheck,
registration and replay; `registration_add` takes the cited prechecks' image, and `replay_run` with
`registration` inherits it. The environment is part of the effective
configuration: a control and its candidate share it.

`bars` models no liquidation, so decide from the source's designed distance to liquidation: the
adverse move at which its largest allowed position reaches maintenance margin (a short of entry
notional N on equity E at maintenance rate m needs (E/N - m)/(1 + m), about +99% at N = E).

- When the window's prices can travel that distance while a position is held, margin decides
  survival: use `quotes` with `--initial-margin`/`--maintenance-margin` from Binance's bracket for
  the largest position.
- When the distance lies far beyond such moves and beyond the inferred quotes' measured error,
  `bars` suffices: report liquidation as unmodelled together with that smallest distance. At lower
  exposure `quotes` may still be chosen when the pinned market day holds them for every month of
  the trading window and research-start's readiness check supports the use.
- Before prechecking a candidate that changes the largest allowed position, recompute that
  distance and report it. Where `bars` no longer suffices, the candidate does not run under
  `bars`: keep the position smaller, or follow [changes.md](references/changes.md) for `quotes`.

### Causal check

1. Trace every price, indicator, equity or account-state input reaching order submission,
   including quantity inputs and minimum-notional prices, to its observation timestamp, and confirm
   each precedes submission as strategy-authoring.md's Causal clock states; a passed run audit does
   not cover them.
2. Read the prices with `market_bars` at the precheck's market day: the stored bars and funding
   the Catalog holds, each with the time it reaches the strategy (`ts_event_ms`, a bar's close).
   Read size step and minimum notional from `market_coverage`'s `terms` over the window at that
   market day, and the tick the replay used from the review directory's `input-coverage.json` (an
   export piece with `price_precision_widened` traded on 10^-`price_precision`, finer than the
   terms' tick: no mismatch).
3. Compare those times with submission; never script against the market package. Report
   unobserved branches as such. Native execution-state and lifecycle reactions retain their own
   event-ordering contracts. An input-clock failure follows [diagnosis.md](references/diagnosis.md).

### Batches and stopping

Complete every registered grid point once before reading performance or registering another
batch. Do not add points or tune source within a batch.

A candidate passes the development gate only on a plateau: every point of one registered grid
holding it and its neighbours, each constant it tuned (sizing included) moved one step you state
either way, one at a time, has `development_passes` true (`research_status`'s table). A peak whose
neighbours miss is a miss.

A retune is a registration whose candidates change only constants of their core, or code whose run
trades its parent's cycles (a sizing change, or a rule that never fires), a neighbourhood grid
included; the core is the nearest ancestor whose change added, removed or altered another rule. Its
runs count as research runs and trials. After two retunes of one core, the next
registration descending from it changes a rule: before each registration, read the count of the
core it descends from in `research_state`'s `iteration.retunes` for the line and give the count in
its priority judgment.

- Keep iterating within the turn after interpreting results and recording priority. Reports,
  judgments and a due change of approach do not end the loop. Stop only for the user, an authority
  boundary or a line that cannot continue ([changes.md](references/changes.md)). Passing the
  development gate is no stop: keep working.
- When the recommended candidate passes the development gate on its plateau and every whole
  development year (`dev_years`) returns at least 0, tell the user once,
  asking nothing, that the line's closing history test (`line_history`, research-start) can now
  judge it; closing is the user's choice.
- Before each change of approach, registration batch or recommendation, read `research_state` with
  `line` and `history` again: build on a newer judgment another session wrote, never a competing
  one.
- Choose no other line, closing this one, new starts or template roots: other open lines may be
  another session's, and the user changes lines through `research-start`, or leaves a line that
  cannot continue to you there. Poor results never change the line. Trial counts and budgets do
  not reject a research direction; `REVIEW_DUE` (research trials since the last recommendation)
  calls for [review.md](references/review.md) and makes no change of approach due.

### Change of approach

1. The gap is a raw development Sharpe (`iteration.gap.development_sharpe`): the recommended candidate's,
   or a later run's that rose above it; not the deflated Sharpe, which falls as trials grow. Where `dev_years` is null, a development
   period of one year or less, `annual_return` stands for the years in the hint above.
2. A run narrows the gap when its development Sharpe is higher. Paired intervals describe a run
   ([feedback.md](references/feedback.md)), never count toward or clear this.
3. A change of approach is due when none of the last `review_every` research runs narrowed the gap.
   Count only runs after the line's latest change of approach, yours or the user's: a priority
   judgment whose body begins `Change of approach.` answers every trial up to the newest it names.
   Read the count, never make it: `research_state`'s `iteration.gap.runs_without_narrowing`.
4. Record a choice of approach the user states, continuing as before included, the same way.
5. When due, choose an approach inside this line yourself, record it and keep working
   ([feedback.md](references/feedback.md), Change approach); the user may redirect at any time.

## Evidence and records

- Fills, costs, PnL and plan outcomes come only from product reports or `tables()`. Do not infer
  economic outcomes from signals or price touches, compute returns, PnL or drawdown of a rule that
  never ran, rescaled stored returns included (to choose what to register either: explore or
  register it), or fill masked measures, not even as a labelled rough figure the user asks for. Additional statistics follow `nautilus-report-analysis`.
- Your message with a recommendation or report gives the trials behind it from `research_status` (`multiple_testing`:
  `effective_trials` to `trials_with_sweeps`, every line's trials and declared offline variants on the
  contract over an overlapping window), and names the other lines (open or closed) whose windows overlap. It gives
  the recommended run's deflated Sharpe range beside them, both ends, and its development gate, read on the
  effective-trials end alone (`deflated_sharpe`, `development_passes`; no other bar;
  [ratios](../nautilus-report-analysis/references/ratios.md)).
- Before recommending a candidate, replay a buy-and-hold reference with `replay_explore`: a workspace
  draft that buys the candidate's contracts at trade start in equal parts of the starting equity
  and holds them to the end, under the candidate's runner arguments, so the runner charges its fees
  and funding. A changed image alone does not repeat it: cite the earlier trial. Give its annual
  return and MARK maximum drawdown beside the candidate's under Market exposure, named as an unverified exploration. It is never a registration's control or economic
  evidence; return beyond market exposure is read from the candidate's market intercepts
  (`alpha_basket`, `alpha_btc`) and their standard errors, `alpha_btc` first for a candidate trading
  BTC alone. A recommendation written while lines wait on the user's choice (research-start) replays
  nothing: it cites existing results and says the reference has not run; it runs after the choice.
- Cite objects by bundle, trial or registration and ledger commit. Judgment bodies reference facts
  instead of copying measures, counts or eligibility; your message and working reports may display
  cited product values. To the user, name each object by its kind and product id (`trial N`, `recommendation
  judgment N`, `STRATEGY@REVISION`), never a bare `#N`.
- Write every free text the ledger keeps (candidate descriptions and differences, conjectures,
  predictions, judgment, evidence and review bodies, line notes and summaries) in English, whatever
  language the conversation uses. Structure anything longer than two sentences for a reader who
  has not seen the conversation: a lead sentence, then short paragraphs or a `- ` list, one point
  each, separated by blank lines.
- Correct evidence append-only with `evidence_add`: identify the original object and commit,
  correction and reason. Present the original with its correction; working copies and session
  memory do not replace either. When a run whose measures the user has seen loses economic
  evidence (`research_status` lists it under `without_economic_evidence`), the next message to the
  user names that run, the measures shown and the reason they no longer count.
- Export candidate source into the workspace before editing and publish the change as a new candidate.
  Read its duty header, edit only the lines of duties whose own rule changes and preserve the others
  byte for byte: `registration_add` stores the duty lines the grid headers change as the
  registration's `changed_duties` (the body does not write it), the same lines in every candidate.

## Conditional workflows

- Transcribing a template or user source, publishing the root and its first report: [template.md](references/template.md).
- Resolving duty scope or stance: [duty-directory.md](references/duty-directory.md).
- Authoring a complete report: [report.md](templates/report.md).
- Runtime, data, contract or execution environment identity changes: [changes.md](references/changes.md).

Development data, including previously unused subsets, support conditional observations, never
independent validation or claims of generalization or absence of overfitting. A Paper run is
execution evidence (live fills and timing), never out-of-sample evidence.

The product fixes the closing rule's gates (`research_history`'s description); annual return, MARK drawdown
and the worst day are readings, never gates. A recommendation stays your judgment: cite the ledger
commit its readings were read at, since a candidate that passed can fail as trials grow.
