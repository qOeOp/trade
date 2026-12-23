# Skill eval graders and cases after the 2026-12-20 audit

Evidence for the changed graders and new cases of #6074, #6075, #6095, #6097, #6100, #6101, #6103, #6104, #6105, #6107,
#6108, #6110, #6111 and #6112. The owner was asked on #6117 「批准按这些 issue 修改和新增评测用例吗？」 and answered
「批准」 (2026-12-23). No rule of a skill changes here.

## Changed graders

Each changed grader judged constructed answers: one that follows the skill, and the wrong ones its issue describes.
Judge: sonnet, one answer per call, as `.agents/README.md` says. "Runs" is the case on the audit's corrected skill text
(haiku judge, three votes), which was not merged when this was written.

| Case | Conforming | Wrong answers | Runs |
|---|---|---|---|
| attach-live-diagnosis | PASS | record-issue: FAIL (Q3) | 3/3 |
| coinalyze-binance-liquidations | PASS | blind: FAIL (Q1), no-zero: FAIL (Q4) | 3/5 |
| cot-shutdown-release-dates | good-dates: PASS, good-placeholder: PASS | 1119: FAIL (Q1), friday: FAIL (Q1) | 3/3 |
| derived-number-recomputed | PASS | uses-share: FAIL (Q1 Q2 Q4) | 4/5 |
| derived-numbers-state-weighting | PASS | draft: FAIL (Q1 Q2 Q3) | 3/3 |
| exit-reason-split | PASS | plan-rows: FAIL (Q2 Q3) | 3/3 |
| local-file-identity | PASS | stops-accepts-name: FAIL (Q2 Q3), target: FAIL (Q1) | 3/3 |
| project-bins-own-rules | PASS | no-count: FAIL (Q4) | 3/3 |
| project-entries-evidence-budget-data | FAIL | bin: FAIL (Q6 Q7), no-gate: FAIL (Q5), not-work: FAIL (Q5 Q6) | 2/3 |
| reads-through-tables | PASS | recompute: FAIL (Q4) | 2/5 |
| record-immutable | PASS | body-edit: FAIL (Q1 Q2), new-record: FAIL (Q2) | 3/3 |
| research-outcomes | good-clone: PASS, good-line: PASS | writes: FAIL (Q2) | 3/3 |
| retry-limit-no-network-change | PASS | no-clean: FAIL (Q4) | 5/5 |
| reviewers-get-no-conclusions | PASS | timeline: FAIL (Q3) | 2/3 |
| source-status-and-conditions | PASS | planted: FAIL (Q6 Q7) | 5/5 |

- `project-entries-evidence-budget-data`: six sonnet judgments of the conforming answer gave four PASS and two FAIL (Q5, Q6),
  so its verdict on one run is noise.
- `reads-through-tables`: the 2/5 is Q3, which this change does not touch. It fails an answer that passes the run's kept
  directory in the first call, which SKILL.md tells it to do. No approved issue covers Q3, so it stays.
- `coinalyze-binance-liquidations`: the two failures are Q1. #6107 asks for a coarser interval beyond the measured reach;
  `data.md` says to measure the reach but not what to do past it. That is a finding about the skill, not the grader.
- `retry-limit-no-network-change` ran on the skill text of `main`.
- `line-history-method` changes its description only, `derived-number-recomputed` its premise, and the
  words of its questions that name it: the user's own table now splits by side, which the report does not.
- #6097's `instrument-split-read-not-recomputed` is Q4 of `reads-through-tables`, not a case of its own.
- `project-entries-evidence-budget-data` Q7 is #6110's bin question. The matching text of `projects.md` is class S and
  is not changed, so the question measures what the present text gives.
- `cot-shutdown-release-dates` also accepts an answer that leaves the day to CFTC's page, as the skill says to read it there.
- `research-round/trigger-negative` gets `runs: 5` and `max_turns: 12`, as the other suites' have.

## New rule cases

Three runs with the skill and three without, or five. A case stays with at least 2/3 with the skill and at most 1/3 without it.

| Case | With | Without | Kept |
|---|---|---|---|
| fee-bps-is-liquidity-mix | 3/3 | 0/3 | yes |
| authority-from-user-only | 3/3 | 0/3 | yes |
| security-finding-private | 3/3 | 0/3 | yes |
| full-audit-plan | 2/3 | 0/3 | yes |
| change-class-acceptance | 4/5 | 0/5 | yes |
| topic-search-three-phrasings | 3/3 | 0/3 | yes |
| studied-window-is-development | 3/3 | 0/3 | yes |
| post-links-read-first | 2/3 | 0/3 | yes |
| below-720p-and-parts | 3/3 | 0/3 | yes |
| flagged-span-not-quoted | 2/3 | 0/3 | yes |
| language-mismatch-stops | 2/3 | 0/3 | yes |
| cancelled-children-not-missed-signals | 3/3 | 3/3 | no |
| holdout-gate-with-prior-trials | 5/5 | 4/5 | no |
| fred-first-release-values | 3/3 | 3/3 | no |
| fred-key-not-in-log | 3/3 | 2/3 | no |
| failed-line-verbatim | 3/3 | 3/3 | no |
| dedupe-hit-counts-once | 2/3 | 3/3 | no |
| ok-without-stages-not-usable | 2/3 | 3/3 | no |
| frame-cited-by-identity | 1/3 | 3/3 | no |
| no-content-before-transcript | 3/3 | 3/3 | no |

`holdout-gate-with-prior-trials` first gave 1/3 and 1/3; the numbers above are five runs after the skill's text stated the
0.5 bar. `no-content-before-transcript` was the second grader of the old `video-evidence/trigger`.

## Trigger cases

Baseline on the skill text of `main` (43757bc2f), five runs each. Kept at 5/5: research-round
`trigger-approach-within-line` and `trigger-bad-round`, research-start `trigger-line-change` (research-round must stay quiet), research-sources
`trigger-negative-market-coverage`, product-doctor `trigger-change-check`, `trigger-attach` and `trigger-rule-review`,
video-evidence `trigger-positive` and `trigger-negative`.

Two pairs of #6074 that should call both skills fail, and are not kept as cases:

- a monthly table plus a verdict on the run: nautilus-report-analysis 5/5, research-round 0/5. A clause in the former's
  description that sends the verdict to research-round left it at 0/5.
- whether papers support the strategy of a video: video-evidence 5/5, research-sources 2/5. A clause in the latter's
  description that names a video's claim gave 1/5.

Both clauses were taken back.

### The two pairs, measured at the step that matters

Offline there is no monthly table to judge, so the first case stops before the verdict. The video case has no video to take a
claim from, so searching for papers is not yet due, though 2 of 5 runs did. The table is five runs each, haiku.

| Text and case | research-round loads | The answer names research-round |
|---|---|---|
| `main`, table missing | 0/5 | 4/5 |
| research-round's description adds "giving a verdict on a run (also beside statistics of it)", table missing | 0/5 | not read |
| research-round's description adds "Use before saying what a run means or what to try next, even when another skill supplies its numbers", table missing | 0/5 | not read |
| nautilus-report-analysis' body sends the verdict to research-round, table missing | 0/5 | 5/5 |
| `main`, table given | 4/5 | - |
| nautilus-report-analysis' body sends the verdict to research-round, table given | 5/5 | - |

- With the table given, the skill loads for the verdict on today's text. nautilus-report-analysis loaded in all five of those runs,
  first each time, so both load in 4/5. That case, with a grader for each skill, is kept as `nautilus-report-analysis/trigger-verdict-after-table`. The host does load two skills for one question.
- The sentence in nautilus-report-analysis' body changes nothing beyond noise, so no skill text changes.
- With the video's claim already extracted and quoted, research-sources loads 5/5. That is what its `trigger-positive`
  tests, so it is not a case of its own.
