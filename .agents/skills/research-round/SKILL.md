---
name: research-round
description: Advances strategy research on a user-selected research line through preregistration, native replay, evidence interpretation and experiment selection. Use when running or interpreting research, choosing the next hypothesis or parameter grid, when runs stop narrowing the gap to the targets or a change of approach is due, recommending a candidate or planning user-requested validation.
---

# Research round

Work within the line selected through `research-start`: its starting candidate, development window
and market day. Choose hypotheses, parents, controls and priorities within that scope. Follow
AGENTS.md's authority boundaries; stop and explain before a listed action. Position size, per-plan
risk and notional limits are your design variables, set in strategy source; changing them needs no
authority. A sizing value you proposed stays your design variable when the user picks or repeats it,
never a user constraint.

## Research loop

Commands run as `uv run --frozen python -m cli.main <noun> <verb> ...`. Each command's `--help`
states its arguments, what it writes and what it returns.
Resolve refusals through their `next_actions`, never bypass them. Repair a fixable refusal once,
as a new revision; the same refusal on that experiment again drops it with a priority judgment
naming the code (its registration and trials stay counted). A `CONCURRENT_WRITE` wrote
nothing: keep no evidence bundle for it. Name the line with `--line LINE`
on every command that takes it, even while it is the only open line: another session may open one
at any time.

A `references/` link resolves against this skill's base directory: Read that path directly, never
search for it.

Own initial failure diagnosis from source, native evidence and pinned inputs/runtime. Handle
ordinary strategy errors through [diagnosis.md](references/diagnosis.md). For a suspected product
defect, pass the observed behavior and conflicting product contract to `product-doctor` for focused
diagnosis; attribution may remain unresolved. File a confirmed one as an `agent-finding` issue
(product-doctor's record.md, Issues) and keep researching on what still works; fix it in the session
only when it blocks the line's next step.

For a coverage gap, zero-volume minutes, missing funding or an inferred-quote contract, period or
liquidation use not yet validated, load `research-start` through the host's skill invocation tool
(without one, read its entry and readiness reference) and return its readiness disposition (its
input checks inside an existing line).

| Stage | Commands | Read for this stage |
|---|---|---|
| Sources, parent, control and hypothesis | `evidence export`, `evidence add` | [hypothesis.md](references/hypothesis.md), `research-sources` |
| Candidate | `candidate new`, `candidate export`, `candidate publish` | [strategy-authoring.md](references/strategy-authoring.md) |
| Technical evidence | `replay precheck`, independent `source review` | Review requirements below |
| Preregistration | `registration add` | [hypothesis.md](references/hypothesis.md), [root body](templates/registration-root.json), [derived body](templates/registration-derived.json) |
| Execution | `replay run --candidate ID@N --registration ID` | Registered grid and execution identity |
| Interpretation | `replay report`, `hypothesis compare` | [diagnosis.md](references/diagnosis.md), [attribution.md](references/attribution.md), [feedback.md](references/feedback.md) |
| Next decision | `judgment add`, `research state`, `research status` | [feedback.md](references/feedback.md); [review.md](references/review.md) before writing a recommendation |

Precheck the published source on the shortest window and fewest contracts the change needs. A
fresh reviewer with no authoring context receives only the candidate id, sealed precheck bundle,
the source's `diff -u` against its parent's (both from `candidate export`; a fact, never a
conclusion), the verified report cache cut to its technical part (`replay report --trial-id P --directory D | jq
'{stages, outcome, runtime_failures, trade_start: .summary.trade_start_by_strategy, audit: (.audit |
del(.native_economics)), orders: [.reports.orders[] | del(.commissions)], order_events:
[.reports.order_events[] | del(.commission)]}'`: no item reads returns, fees or PnL) and
the names of the api/causal/activity/readiness items, whose meaning it reads in research-round: the
brief explains no item and carries no earlier verdict or the author's view. Its brief says it reads
no host or session memory, which carries earlier sessions' conclusions. It keeps the review
bound to the precheck trial, checks only those four and records `source review`; use a new reviewer
after a repair (Codex: `fork_turns: "none"`). Candidates of one batch that differ only in numeric
constants may share one reviewer, which records one four-item review per candidate on its own
precheck. Api, causal and readiness are source properties,
activity this precheck's; each guards one risk. The api item covers every native call in the source,
not only the diff's, against the pinned image, whether or not the precheck ran it, and fails a
container that grows without bound or work per input that grows with the history. Nautilus is compiled: `__doc__` and
`inspect.getsource` give nothing; its signatures are in the `.pyi` stubs of the installed
`nautilus_trader` package, which `rg` searches only with `-uu`. Causal: inputs precede submission
(below). Activity: the precheck filled orders on every order path the change adds or
alters; while one never ran, activity is `unresolved` and the review `failed`. Once an
active-ledger precheck of a source sealed a fill or a position on a contract the registration trades,
its first registration can cite no other: before that single precheck, find the window where every
such path runs by publishing and prechecking the source on a `ledger temp` ledger, reading which paths
ran, never returns. A precheck that traded and left activity `unresolved` ends the revision: drop it
with a priority judgment (a root before its line: tell the user); neither precheck it again nor change
a rule or constant to get a new source past the refusal. Only after a completed precheck that sealed
no fill and no position does a later one, where the paths run and whose review passes, lift the
failure. Readiness: no decision before
each indicator has converged on its warm-up history, not research-start's input-coverage check.
Native `initialized` is not convergence for a recursive indicator (strategy-authoring.md). `replay
explore` records an explore trial in the active ledger, which counts as exposure to its data, and is
never economic evidence.

Choose the execution environment, the runner argument `--execution` (never the source), before a
line's first precheck. Pass the same runner arguments except the window to every precheck, registration and replay,
and the runtime the precheck returned (`image_ref`) to `registration add --runtime`;
`replay run --registration` inherits it. The
environment is part of the effective configuration: a control and its candidate share it. `bars` models no
liquidation, so decide from the source's designed distance to liquidation: the adverse move at
which its largest allowed position reaches maintenance margin (a short of entry notional N on
equity E at maintenance rate m needs (E/N - m)/(1 + m), about +99% at N = E). When the window's
prices can travel that distance while a position is held, margin decides survival: use `quotes`
with `--initial-margin`/`--maintenance-margin` from Binance's bracket for the largest position.
When the distance lies far beyond such moves and beyond the inferred quotes' measured error,
`bars` suffices: report liquidation as unmodelled together with that smallest distance. At lower
exposure `quotes` may still be chosen when the pinned market day holds them for every month of the trading window and research-start's
readiness check supports the use. Before prechecking a candidate that changes the largest allowed
position, recompute that distance and report it: where `bars` no longer suffices, the candidate
does not run under `bars`; keep the position smaller, or follow [changes.md](references/changes.md) for `quotes`.

For causal, trace every price, indicator, equity or account-state input reaching order submission, including
quantity inputs and minimum-notional prices, to its observation timestamp, and confirm each precedes
submission as strategy-authoring.md's Causal clock states; a passed run audit does not cover them. Read the
prices with `market bars` at the precheck's market day: the stored bars and funding the
Catalog holds, each with the time it reaches the strategy (`ts_event_ms`, a bar's close); read
size step and minimum notional from `market coverage`'s `terms` at that market day, and the
tick the replay used from the precheck directory's `input-coverage.json` (an export piece with
`price_precision_widened` traded on 10^-`price_precision`, finer than the terms' tick: no
mismatch). Compare
those times with submission; never script against the market package. Report
unobserved branches as such. Native execution-state and lifecycle reactions retain their own
event-ordering contracts.
An input-clock failure follows [diagnosis.md](references/diagnosis.md).

Complete every registered grid point once before reading performance or registering another
batch. Do not add points or tune source within a batch.

A candidate meets the targets on development data only on a plateau: every point of one registered
grid holding it and its neighbours, each constant it tuned (sizing included) moved one step you
state either way, one at a time, meets both. A peak whose neighbours miss is a miss. A registration
whose candidates change only constants of their core, or only its sizing on the same trade path
(core: the nearest ancestor whose change added, removed or altered another rule), is a retune, a neighbourhood grid included; its runs count as research
runs and trials like any other. After two retunes of one core, the next registration descending from
it changes a rule: before each registration, count them from `research graph --line LINE` and the
candidates' differences, and give the count in its priority judgment.

Keep iterating within the turn after interpreting results and recording priority. Reports,
judgments and a due change of approach do not end the loop. Stop only for the user, an authority
boundary or a line that cannot continue ([changes.md](references/changes.md)). Reaching both targets is no
stop and raises no validation question: keep working. When the recommended candidate, on its
plateau, meets the annual target in every development year (`dev_years`) and the drawdown target in
its development MARK drawdown, tell the user once, asking nothing, that the line's closing history
test (`line history`, research-start) can now judge it; closing is the user's choice.
A change of approach is due when none of the last `review_every` research runs narrowed the
recommended candidate's gap to the targets: its shortfall of `worst_dev_year_return` below the annual
target and of `mark_max_drawdown` above the drawdown target (zero once met; `research status`'s
table; where `dev_years` is null, a development period of one year or less, `annual_return` stands
for the worst year here and in the hint above). A run narrows it when it shrinks one shortfall without widening the other. Paired intervals
describe a run ([feedback.md](references/feedback.md)), never count toward or clear this. Count only runs
after the line's latest change of approach, yours or the user's: a priority judgment whose body
begins `Change of approach.` answers every trial up to the newest it names (`research state --line
LINE --history`, paging with `--history-before`); record a choice of approach the user states,
continuing as before included, the same way. When due, choose an approach
inside this line yourself, record it and keep working ([feedback.md](references/feedback.md),
Change approach); the user may redirect at any time. Before each change of approach, registration
batch or recommendation, read `research state --line LINE --history` again: build on a newer
judgment another session wrote, never a competing one.
Choose no other line, closing this one, new starts or template roots: other open lines may be
another session's, and the user changes lines through `research-start`, or leaves a line that
cannot continue to you there. Poor results never change the line. Trial
counts and budgets do not reject a research direction;
`REVIEW_DUE` (research trials since the last recommendation) calls for [review.md](references/review.md)
and makes no change of approach due.

## Evidence and records

- Fills, costs, PnL and plan outcomes come only from product reports or `tables()`. Do not infer
  economic outcomes from signals or price touches, compute returns, PnL or drawdown of a rule that
  never ran, rescaled stored returns included (to choose what to register either: explore or
  register it), or fill masked measures, not even as a labelled rough figure the user asks for. Additional statistics follow `nautilus-report-analysis`.
- Your message with a recommendation or report gives the trials behind it from `research status` (`multiple_testing`:
  `effective_trials` to `trials_with_sweeps`, every line's trials and declared offline variants on the
  contract over an overlapping window), and names the other lines (open or closed) whose windows overlap. It gives
  the recommended run's deflated Sharpe range beside them, both ends and never against a bar (`deflated_sharpe`,
  [ratios](../nautilus-report-analysis/references/ratios.md)).
- Before recommending a candidate, replay a buy-and-hold reference with `replay explore`: a /tmp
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
- Correct evidence append-only with `evidence add`: identify the original object and commit,
  correction and reason. Present the original with its correction; working copies and session
  memory do not replace either. When a run whose measures the user has seen loses economic
  evidence (`research status` lists it under `without_economic_evidence`), the next message to the
  user names that run, the measures shown and the reason they no longer count.
- Export candidate source into /tmp before editing and publish the change as a new candidate.
  Read its duty header, edit only the lines of duties whose own rule changes, preserve the others
  byte for byte and register exactly those ids in `changed_duties` (`registration add` refuses any
  other set).

## Conditional workflows

- Transcribing a template or user source, publishing the root and its first report: [template.md](references/template.md).
- Resolving duty scope or stance: [duty-directory.md](references/duty-directory.md).
- Authoring a complete report: [report.md](templates/report.md).
- Runtime, data, contract or execution environment identity changes: [changes.md](references/changes.md).
- Out-of-sample validation: [validation.md](references/validation.md), only after the user requests
  it, and only for a candidate its line's closing history test decided meets the targets. Accepting
  a candidate during research raises no validation question. When the user picks a candidate on the
  IDE's Line-close history page or after `line close`, read its verdict in `research history`; if it
  meets the targets, ask once in that reply whether to validate it, proposing that version, a window
  rule and universe; otherwise say why it cannot be validated. Only a window
  after the validation registration's timestamp is out-of-sample. Development data, including
  previously unused subsets, support conditional observations, never independent validation or
  claims of generalization or absence of overfitting. A Paper run is execution evidence (live fills
  and timing), never out-of-sample validation.

The user's return and drawdown targets guide interpretation and priority, not candidate eligibility.
