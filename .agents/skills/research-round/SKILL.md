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
closing rule's thresholds, and Docker or host configuration.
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
| Technical evidence | `replay_precheck`, independent `source_review` | [source-review.md](references/source-review.md) |
| Preregistration | `registration_add` | [hypothesis.md](references/hypothesis.md), [root body](templates/registration-root.json), [derived body](templates/registration-derived.json) |
| Execution | `replay_run` with `candidate` ID@N and `registration` | Registered grid and execution identity |
| Interpretation | `replay_report`, `hypothesis_compare` | [diagnosis.md](references/diagnosis.md), [attribution.md](references/attribution.md), [feedback.md](references/feedback.md) |
| Next decision | `judgment_add`, `research_state`, `research_status` | [feedback.md](references/feedback.md); [review.md](references/review.md) before writing a recommendation |

`replay_explore` records an explore trial in the active ledger, which counts as exposure to its
data, and is never economic evidence.

### Environment

Choose the execution environment before a line's first precheck, and recompute it before
prechecking a candidate that changes the largest allowed position: [environment.md](references/environment.md).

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
   judgment with `--decision approach_change` answers every trial up to the newest it names.
   Read the count, never make it: `research_state`'s `iteration.gap.runs_without_narrowing`.
4. Record a choice of approach the user states, continuing as before included, the same way.
5. When due, open your message with one line: the line's research runs on its development window
   (`research_status`), how many changes of approach it has recorded (`approach_change` judgments;
   this one is the next), whether the recommended version changed since the last one, the changed
   duties of recent registrations (`iteration.recent_changed_duties`) and the gap before and after
   the counted runs; a reading for the user, not an option to close the line. Then choose an approach
   inside this line yourself, record it and keep working ([feedback.md](references/feedback.md),
   Change approach); the user may redirect at any time.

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
- Before recommending a candidate, replay its buy-and-hold reference ([review.md](references/review.md)).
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
