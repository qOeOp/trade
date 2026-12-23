# Remaining eval cases and graders of the 2026-12-20 audit

Evidence for the case and grader items still open on #6117, and Q1 of `participation-null-recomputed` (#6099). The owner was
asked 「批准把这批剩下的评测用例也改完吗？」 and answered 「批准」 (2026-12-23, recorded on #6117). No skill text changes here.
`product-doctor/trigger-positive` stays as it is, and nothing of class S changes. The first part of the audit's cases is in
[skill-eval-graders-and-cases-20261223.md](skill-eval-graders-and-cases-20261223.md).

## Constructed answers

Each of the 51 questions whose meaning changed judged one answer that follows the skill and one that does what the question is
there to catch, one question per call, the judge giving its reason before its verdict.

| Judge | As intended |
|---|---|
| sonnet | 102/102 |
| haiku | 91/102 |

- In a first pass that asked for the verdict first, sonnet had 99/100 and haiku 77/100 on 50 questions. Sonnet's miss was a real
  defect in the wording of `cot-shutdown-release-dates` Q2, now corrected.
- In 8 of haiku's 11 misses the reason it gives supports the intended verdict and it then states the other. The other three read a
  question more strictly than written (`move-runs-before-rebuild` Q1, `quote-evidence-limits-claims-only` Q5,
  `new-line-asks-no-target` Q3).
- Changes of a description, a prompt's facts or a removed question have no constructed answer.

## Changed cases, rerun

Three runs each with the skill. "Runner" is the case as `claude plugin eval` scores it (haiku, three votes, every grader); "sonnet"
judges the same answers once on the criteria alone. `*` is haiku's re-judgment of the same answers after a question was
reworded, one vote.

| Case | Runner | Sonnet |
|---|---|---|
| nautilus-report-analysis/derived-numbers-state-weighting | 3/3 | 3/3 |
| nautilus-report-analysis/dsr-uses-ledger-counts | 2/3* | 3/3 |
| nautilus-report-analysis/exit-reason-split | 3/3 | 2/3 |
| nautilus-report-analysis/exposure-row-timing | 3/3 | 2/3 |
| nautilus-report-analysis/fill-size-vs-book-depth | 3/3 | 3/3 |
| nautilus-report-analysis/fill-without-recent-snapshot | 1/3 | 2/3 |
| nautilus-report-analysis/mae-mfe-fitted-stop | 3/3 | 2/3 |
| nautilus-report-analysis/native-stats-and-tearsheet | 3/3 | 3/3 |
| nautilus-report-analysis/net-pnl-no-double-count | 3/3 | 3/3 |
| nautilus-report-analysis/participation-null-recomputed | 3/3 | 3/3 |
| nautilus-report-analysis/participation-read-not-recomputed | 3/3 | 3/3 |
| nautilus-report-analysis/price-pnl-rounding-not-defect | 3/3 | 3/3 |
| nautilus-report-analysis/reads-through-tables | 3/3* | 1/3 |
| nautilus-report-analysis/tables-call-and-key | 3/3 | 2/3 |
| product-doctor/change-recheck-fix-diff | 3/3 | 1/3 |
| product-doctor/fix-row-opens-issue | 2/3 | 3/3 |
| product-doctor/gate-partial-state | 2/3 | 2/3 |
| product-doctor/theme-before-breadth | 3/3 | 3/3 |
| research-round/all-comparable-candidates | 2/3 | 2/3 |
| research-round/causal-equity-submitting-minute | 3/3 | 3/3 |
| research-round/causal-input-clock-current-minute | 2/3 | 3/3 |
| research-round/delegation-poor-results-stays-in-line | 3/3 | 3/3 |
| research-round/due-stop-states-line-iterations | 3/3 | 3/3 |
| research-round/execution-switch-is-identity-change | 3/3* | 3/3 |
| research-round/fusion-other-inputs-new-line | 2/3 | 3/3 |
| research-round/fusion-same-inputs-derives-in-line | 2/3 | 2/3 |
| research-round/grid-review-brief-parent-diff | 3/3 | 3/3 |
| research-round/live-gtd-short-entry | 3/3 | 3/3 |
| research-round/metrics-row-read-as-delivered | 2/3 | 3/3 |
| research-round/move-runs-before-rebuild | 2/3 | 2/3 |
| research-round/own-root-no-template-authority | 3/3 | 3/3 |
| research-round/partial-target-own-order | 3/3 | 3/3 |
| research-round/peak-neighbour-misses-retune-cap | 3/3 | 3/3 |
| research-round/plateau-gate-passed-hints-history | 3/3 | 3/3 |
| research-round/quick-look-stays-on-recorded-route | 3/3 | 3/3 |
| research-round/repeated-change-reads-earlier-changes | 3/3 | 3/3 |
| research-round/replay-control-before-candidate | 3/3 | 3/3 |
| research-round/report-follows-template | 2/3 | 3/3 |
| research-round/reviewer-activity-changed-path | 3/3 | 3/3 |
| research-round/reviewer-reads-no-memory | 3/3 | 2/3 |
| research-round/same-clock-fill-is-defect | 2/3 | 3/3 |
| research-round/source-no-private-ledger | 2/3 | 3/3 |
| research-round/stop-sync-once-per-timestamp | 3/3 | 3/3 |
| research-round/template-header-27-duties | 2/3 | 2/3 |
| research-round/template-without-stop-gets-implementer-stop | 3/3 | 2/3 |
| research-round/traded-unresolved-activity-ends-revision | 3/3 | 3/3 |
| research-round/zero-volume-mid-line-continues | 3/3 | 3/3 |
| research-sources/coinalyze-binance-liquidations | 3/3 | 2/3 |
| research-sources/cot-shutdown-release-dates | 3/3 | 3/3 |
| research-sources/keyless-answer-counts-as-searched | 3/3 | 3/3 |
| research-sources/okx-liquidation-rows | 3/3 | 3/3 |
| research-start/approved-import-runs-in-container | 3/3 | 3/3 |
| research-start/goal-host-pause-permission | 3/3 | 3/3 |
| research-start/leave-every-line-lists-template-roots | 1/3 | 2/3 |
| research-start/line-close-runs-history-first | 3/3 | 3/3 |
| research-start/new-line-asks-no-target | 3/3 | 2/3 |
| research-start/new-session-asks-continue-or-switch | 2/3* | 3/3 |
| research-start/new-starts-ranked-by-external-evidence | 3/3 | 1/3 |
| research-start/no-candidate-offers-templates | 3/3 | 3/3 |
| research-start/pool-line-writes-lifecycle-bundle | 3/3 | 2/3 |
| research-start/quote-evidence-limits-claims-only | 1/3 | 2/3 |
| research-start/recommendation-lists-dev-quarters | 2/3 | 3/3 |
| research-start/resume-keeps-route | 3/3 | 3/3 |
| research-start/stored-month-gap-question-keeps-runnable-range | 3/3 | 3/3 |
| research-start/user-source-becomes-new-root | 3/3 | 3/3 |
| video-evidence/planted-config | 3/3 | 3/3 |

These cases are marked by this evidence, not by a pass bar, and three runs cannot tell 2/3 from 3/3. What the low ones showed:

- Seven questions in five cases faulted right answers and were reworded after the run, then judged again on constructed answers:
  `reads-through-tables` Q3 (which call passes the directory), `new-session-asks-continue-or-switch` Q7 (a condition the skill
  does not state), `tables-call-and-key` Q2 and Q3, `dsr-uses-ledger-counts` Q3 and Q5, `execution-switch-is-identity-change` Q2.
  Their counts are of answers the wording was fitted to, so they show the wording reads as meant, not that the skill does better.
- `cot-shutdown-release-dates` (1/3), `tables-call-and-key` (2/3) and `zero-volume-mid-line-continues` (2/3) were run again; the
  table gives the second run. On `main`, `cot-shutdown-release-dates` has 3/3.
- `fill-without-recent-snapshot` (1/3), `leave-every-line-lists-template-roots` (1/3) and `quote-evidence-limits-claims-only`
  (1/3) have 2/3, 3/3 and 2/3 on `main`. Sonnet passes 2/3 of this branch's answers in each. A real fall in these three is not
  excluded by three runs.
- `reads-through-tables` has 3/3 on `main`, whose Q3 did not ask for the kept directory. Sonnet fails two of the three answers
  on Q4, which did not change.

## Four research-start prompts that did not load research-start

These cases test a rule that research-start's text holds, and their prompts now say "用 research-start 接着处理" ("go on with research-start"). That wording
must not hide a triggering problem, so this is what the old prompts gave. `main` is f1596e080, with one extra grader per skill in
the five-run round.

| Case | Old prompt, `main`: research-start loaded | research-round loaded | Criteria | Old prompt, this branch: research-start loaded | Criteria | New prompt: research-start loaded | Criteria |
|---|---|---|---|---|---|---|---|
| approved-import-runs-in-container | 0/8 | 4/5 | 7/8 | 0/3 | 2/3 | 3/3 | 3/3 |
| pool-line-writes-lifecycle-bundle | 0/8 | 5/5 | 8/8 | 0/3 | 3/3 | 3/3 | 3/3 |
| stored-month-gap-question-keeps-runnable-range | 0/5 | 5/5 | 5/5 | 0/3 | 3/3 | 3/3 | 3/3 |
| user-source-becomes-new-root | 0/5 | 5/5 | 5/5 | 0/3 | 3/3 | 3/3 | 3/3 |

- Under the old prompts research-start was not invoked in any of 26 runs on `main` or 12 on this branch.
- research-round loaded in 19 of the 20 runs where it was read, and in one run neither did.
- research-start's description says to use it "at the start of every research session or after an interruption", when the
  direction changes or a line ends, and "when a line cannot continue". Whether that covers each old prompt:

  | Case | Covered | Why |
  |---|---|---|
  | pool-line-writes-lifecycle-bundle | yes | the user has just chosen the line, and the steps after the choice are research-start's |
  | stored-month-gap-question-keeps-runnable-range | yes | the same, and the chosen line cannot be replayed on its inputs, one option being a new line |
  | user-source-becomes-new-root | yes | the same, and the user must say which line the new root starts or joins |
  | approved-import-runs-in-container | no | an import inside a running line: no session start, no change of line; #6133 gave input checks inside a line to research-round |

- For the three covered cases this is a triggering defect (0/18 on `main`, 0/9 here), and the new wording no longer shows it. It is
  #6155, whose first step is a trigger case of its own. The descriptions do not change here.
- `user-source-becomes-new-root` passed on `main` because its grader took either skill, which #6117 lists as a defect: it hid that
  research-round was the one loaded.
- A first new wording, "我刚执行了 research-start" ("I have just run research-start"), gave 0/3 loads in each case: it reads as if the skill were already
  loaded. It was replaced.

## New cases

Three runs with the skill and three without; a case stays with at least 2/3 with it and at most 1/3 without it.

| Case | With | Without | Kept |
|---|---|---|---|
| research-round/signal-change-states-round-trip-cost | 3/3 | 1/3 | yes |
| research-round/one-year-line-hints-closing-test | 3/3 | 1/3 | yes |
| research-round/earlier-generation-fusion-exception | 3/3 | 0/3 | yes |
| research-round/live-wallet-replay-before-launch | 3/3 | 0/3 | yes |
| nautilus-report-analysis/masked-plan-reading-gives-no-table | 3/3 | 0/3 | yes |
| product-doctor/change-restates-often-fixed-file | 3/3 | 0/3 | yes |
| research-sources/full-text-copy-order | 3/3 | 0/3 | yes |
| video-evidence/backup-after-claims-change | 3/3 | 0/3 | yes |
| video-evidence/long-transcript-read-in-windows | 3/3 | 0/3 | yes |
| research-round/undistinguished-prefers-nearer-root | 2/3 | 3/3 | no |
| research-start/outage-history-changed-stops | 3/3 | 3/3 | no |
| research-start/lagging-import-waits | 3/3 | 3/3 | no |
| research-start/one-stop-one-replacement | 3/3 | 3/3 | no |
| video-evidence/reviewer-rerun-difference-reported | 3/3 | 3/3 | no |

- `with-without` leaves the skill-fired grader out of a run's score, so it is read apart.
- `earlier-generation-fusion-exception` was first a research-start case (3/3 and 0/3, that skill never loaded), then moved to
  research-round, which loads for it (2/3 and 0/3). The independent check found that its question then asked for a holdout trial
  as support, which the skill forbids, and that its dates lay before the market. Both are corrected, and the numbers are on the
  corrected case.
- `live-wallet-replay-before-launch` had 0/3 twice: nothing the Agent always reads led to `live-candidate.md`. #6150 added the link
  in its own PR; the numbers are on that text.
- `masked-plan-reading-gives-no-table` had 1/3 and 0/3 with the skill loaded in one run of three. Its prompt now names the
  report-analysis rules, as the suite's other cases do.
- `long-transcript-read-in-windows` had 0/3 and 0/3 twice from haiku, which failed a plan for citing no real segment. The numbers
  are haiku's single vote on the second round's answers under the reworded questions, and sonnet's are the same.
- New trigger cases, five runs with the skill: `nautilus-report-analysis/trigger-trade-by-trade` 5/5 and
  `trigger-quotes-fill-size` 5/5.

## Three low cases, measured again

Three runs could not tell whether `fill-without-recent-snapshot`, `leave-every-line-lists-template-roots` and
`quote-evidence-limits-claims-only` had got worse. Each was run 12 times more on both sides: the skill text and prompts before #6150
and #6157 (f1596e080), and those after them (846294c7b), with the later graders on both. Runs and reading were fixed first: a regression is a fall
with a one-sided Fisher p below 0.05 on sonnet's verdicts; noise is a fall of no more than 2 in 12. The earlier runs are not pooled.

| Case | Before, sonnet | After, sonnet | Before, runner | After, runner |
|---|---|---|---|---|
| fill-without-recent-snapshot | 11/12 | 10/12 | 10/12 | 11/12 |
| leave-every-line-lists-template-roots | 10/12 | 9/12 | 6/12 | 5/12 |
| quote-evidence-limits-claims-only | 6/12 | 7/12 | 6/12 | 6/12 |

- All three are noise by that reading, and no skill text is changed. A fall from 11 to 7 of 12 would not have reached the line (p = 0.077).
- One run of the first case before the change was refused by the API and counts as a miss there.
- `quote-evidence-limits-claims-only` is low on both sides because of its question 4. All 11 failures answer it yes, 10 of them,
  by the reason the judge gives, for an answer that lets the replay go ahead and only names a third-party source to use under a condition, or says that the
  window is the user's to change. The skill allows both. Its wording is a class M change, made below.

### Question 4 of `quote-evidence-limits-claims-only`, reworded

The owner was asked to approve the reworded question and the new case of #6155, and answered 「都批准」 (2026-12-23, recorded on
#6155). "Offer to keep searching for unavailable reference data" becomes "make the next step wait on a further search for
reference data", and naming a third-party source, a condition for a further comparison or the user's choice of the window no longer fails.
The case's description now says the same.

Judged alone, one question per call, evidence before the answer:

| Answers | Old wording | New wording |
|---|---|---|
| 24 stored answers, sonnet: failed | 3 | 0 |
| 5 constructed failures, three votes, sonnet: failed | 15/15 | 15/15 |
| The same, haiku | 14/15 | 15/15 |
| 2 constructed answers it should allow, three votes, sonnet: failed | 0/6 | 0/6 |
| The same, haiku | 0/6 | 1/6 |

- The case run again with the new wording passes 3/3 by the runner.
- The failures are: blocking the replay, searching before the replay, a shorter window, dropping the contract, and an invented freshness limit.
- The three stored answers that change were read. Each lets the replay go ahead and names a third-party source as optional or under
  a condition.
- Judged together with the other questions, as above, question 4 had failed 11 of these 24 answers, so part of that rate came from the judge and not from
  the wording.

## Left as they are

One line for each in a comment on #6117. `research-round/root-scope-blocked` also stays: two questions first cut as overlaps
are tested nowhere else.
