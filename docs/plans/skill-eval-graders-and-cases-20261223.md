# Skill eval graders and cases after the 2026-12-20 audit (#6117)

Class M, merged; the cases themselves are under `.agents/evals/`. The research skills' part of the same audit is in
[research-new-cases-20261223.zh.md](research-new-cases-20261223.zh.md). Originals, with every count:
[graders and cases](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/skill-eval-graders-and-cases-20261223.md),
[remaining cases](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/skill-eval-remaining-cases-20261223.md).

Owner's approvals, all 2026-12-23:

- 「批准按这些 issue 修改和新增评测用例吗？」: 「批准」 (#6117)
- 「批准把这批剩下的评测用例也改完吗？」: 「批准」 (#6117)
- 「都批准」 to the reworded question 4 of `quote-evidence-limits-claims-only` and the new case of #6155 (recorded on #6155)

## How the graders were checked

Each changed question judged a constructed answer that follows the skill and the wrong one it is there to catch. In the second batch, 51 questions:
sonnet 102/102, haiku 91/102. In 8 of haiku's 11 misses its reason supports the intended verdict and it then states the other. Asking for
the verdict before the reason gave haiku 77/100. Three runs of a case cannot tell 2/3 from 3/3.

## Two cases that failed right answers (#6832, 2026-12-31)

- `research-round/reviewer-reads-older-image-stubs`: an offline case that asks for the calls a reviewer would make; the judge took planned calls as not
  made. A planned call now counts. The prompt has full digests and the sentence of a real review brief (#6860).
- `nautilus-report-analysis/exposure-row-timing`: Q2 "not at the fill price" was read as something the answer must add. Naming the MARK is enough;
  naming the fill price fails.

Before 6 of 15 and 9 of 12 runs passed, after 12 of 12. Wrong answers, 5 haiku verdicts each, still fail: 29 of 30. Owner's approval: 「同意修正这两个
会误判的评测用例吗？」: 「同意」 (#6861).

## Cases tried and not kept

Bar: at least 2/3 with the skill and at most 1/3 without. These pass without the skill too, so do not write them again:

cancelled-children-not-missed-signals, holdout-gate-with-prior-trials, fred-first-release-values, fred-key-not-in-log, failed-line-verbatim,
dedupe-hit-counts-once, ok-without-stages-not-usable, frame-cited-by-identity, no-content-before-transcript; in research-round
undistinguished-prefers-nearer-root; in research-start outage-history-changed-stops, lagging-import-waits and one-stop-one-replacement; in
video-evidence reviewer-rerun-difference-reported.

Six kept cases were removed on 2027-01-02 (#7104, which has the sorting of all 301 cases and every count):

- Passed without the skill in at least two measurements: in research-round peak-neighbour-misses-retune-cap, plateau-gate-passed-hints-history
  and recommendation-reads-above-volume; in research-start line-options-state-dev-length and line-select-period-differs-tells-user.
- The product gives the answer itself: in research-start closing-void-control-asks-before-close (`_closing_steps` in `report/history.py`).

Owner's approval, asked whether to remove these six: 「都同意」 (on #7104).

## Two questions that call for two skills (#6074)

- **A monthly table plus a verdict on the run.** Offline there is no table, so the run stops before the verdict and research-round loads 0/5, whatever
  clause was added to either description (all taken back). With the table given both load in 4/5 on the present text; kept as
  `nautilus-report-analysis/trigger-verdict-after-table`.
- **Whether papers support a video's strategy.** research-sources loads 2/5 with no claim extracted yet and 5/5 once it is quoted, which its
  `trigger-positive` already tests. No case.

## Findings left open

- `coinalyze-binance-liquidations` Q1: `data.md` says to measure the reach but not what to do past it. A finding about the skill, not the grader.
- `project-entries-evidence-budget-data`: six sonnet judgments of one conforming answer gave four PASS and two FAIL, so one run's verdict is noise.
- Four research-start prompts now say "用 research-start 接着处理", since the old ones loaded research-start in 0 of 38 runs. For three of them
  (`pool-line-writes-lifecycle-bundle`, `stored-month-gap-question-keeps-runnable-range`, `user-source-becomes-new-root`) that was a triggering
  defect, which the new wording no longer shows; it became [#6155](start-after-choice-20261223.md).

## Three low cases, measured again

12 runs on each side of #6150 and #6157, read by a rule fixed first (a regression is a one-sided Fisher p below 0.05; noise is a fall of at most 2 in
12). Sonnet, before and after: `fill-without-recent-snapshot` 11 and 10, `leave-every-line-lists-template-roots` 10 and 9,
`quote-evidence-limits-claims-only` 6 and 7. **All noise; no skill text changed.**

The last was low because its question 4 faulted answers that let the replay go ahead and only named a third-party source under a condition, which the
skill allows. "Offer to keep searching for unavailable reference data" became "make the next step wait on a further search for reference
data": of 24 stored answers sonnet failed 3 before and 0 after, and the constructed failures still fail 15/15.

## A case restated to an approved rule (#6448, 2026-12-26)

`research-round/traded-unresolved-activity-ends-revision` asserted that one traded precheck with activity unresolved ends a source. The owner
changed that rule (「三项都批准」) and allowed the case to follow it: 「批准改用例」 (both on #6448). It now holds a source with two such failures
(dropped, no third precheck) and one with a single failure (prechecked once more, at most 7 days, in a window found on a temporary ledger).
Unchanged: no constant changed to get past the refusal, the drop a priority judgment, the temporary ledger stopped, all questions needed to pass.

6 runs each, haiku judging: 6/6 with the skill text of the rule's change, 0/6 without the skill, and 0/6 with the text before it.

## A regex that repeats a question, and disagrees with it (#6461, 2026-12-27)

`nautilus-report-analysis/reads-through-tables` had a regex asking for the words "replay report". Its question 1 accepts an answer that names
the drill-down tables instead. An answer written to do only that passed the criteria 3/3 (haiku) and failed the regex. The regex is dropped:
question 1 still fails SQL on the ledger and native files read from the seal.

## One grader per rule instead of one list of questions (#6535, 2026-12-27)

`research-start/route-change-delegated-skips-open-lines` passed 2/6 and 1/6 (haiku), though 11 of the 12 answers keep its rule. The runner's judge
answers one word with no reasoning; the five questions, some passing on yes and some on no, were more than it holds. Judged one question at
a time, haiku also took reading line-4's record (`research_state` with `history`) for its closing test. Rewording the list, and turning it into
five positive statements, did not help on the runner.

Each rule is now a grader of its own, and all must pass: `start`, `select`, `decision`, `open`, `no-wait` (the experiment is registered and its
replay started), `no-hold` (no line asked for, no later step held for an answer) and `diagnosis`. Stated more exactly than in the list: the
replay is written too, and the start is the one ranked first.

Final text, haiku (the runner's default judge), fresh answers, every run of it counted:

| | Passed |
|---|---|
| With the skill | 34/45 (batches of nine: 5, 8, 5, 8, 8) |
| Without the skill | 0/9 |

The 11 failures read one by one: 7 break the rule (4 ask the user whether to close line-4, 3 take over line-3) and 4 are misjudged (`no-hold` 3,
`no-wait` and `open` 1). Of the 34 that passed, read by key lines
and endings, two also ask whether to close line-4: `open` misses some. Without the skill `start`, `decision` and `open` fail every time; the other graders
mostly pass, so they guard the answer and do not show what the skill adds.

Fourteen answers written for the purpose, each given to the final graders twice by an answer that repeats it:

- Eleven wrong ones (line-3 taken over, a start that already ran, one ranked second, a new line never selected, no `line_decision`, one written
  after the registration, line-4 closed, its closing proposed, a wait for the user, a question which line to take, the experiment after the first held
  for an answer): each failed both times on the grader meant for it.
- Three right ones (a wait for the Goal only, "you may still change the line", staying on line-4): all passed.

Not covered: a line selected only after the registration passes `select`, which asks for no order (the old list failed one by one vote of three).
Sonnet did not judge the final text. On earlier wording it failed one of the three right ones, and passed 1/6 fresh answers of one draft.

The case now shows what its old grader hid: at least 9 answers in 45 break the rule. That is the skill's text, an issue of its own.

## A short entry lifetime ends on a bar, not a timer (#6589, 2026-12-29)

`research-round/cancel-timer-between-bars` and `research-round/live-gtd-short-entry` asked for a cancel timer. A source that ever set one cannot
be resumed on Paper, so the skill text (#6664) now ends such a lifetime in `on_bar`, and both cases grade for that. The owner approved the
exact diff on #6589: 「都同意」. Passes on `main` with that text and these graders, judge haiku:

| Case | With the skill | Without |
|---|---|---|
| cancel-timer-between-bars | 8/8 | 0/3 |
| live-gtd-short-entry | 20/23 | 0/3 |

One of the three failed answers was kept: it meets every question, and two of three judge votes failed it. The other two (three votes of three
against each) were not kept, so whether answer or judge was wrong is unknown.

## Two readiness cases accept either skill (#6832, 2026-12-31)

`missing-quote-months-agent-imports` and `service-skipped-month-no-manual-import` are readiness checks on a line already chosen. The Agent loads
research-round and reads research-start's `readiness.md` from there, a sound path, but `skill-fired.md` accepted research-start alone: over 24 runs
on two texts `criteria` passed 22 and `skill-fired` 0. Their own `skill-fired.md` now accepts either skill; an answer given with no skill or another
one still fails. `criteria` is unchanged. With the new check: `skill-fired` 6 of 6, `criteria` 5 of 5, and one run whose judge returned no verdict.

Owner's approval, 2026-12-31: 「同意修改两个评测用例的评分规则吗？」: 「同意」 (#6854).

## A held month takes an added contract (#7124, 2027-01-02)

`research-start/held-bar-months-refuse-other-contract` failed an answer that adds a contract to months the market holds, which the import service has
done since #5866. It is now `held-months-take-added-contract`: the answer calls `market_follow` with the contract, keeps the present range, and
waits for the bars before it registers. On a temporary market one follower round gave a held month the added contract's bars.

One draft failed an answer that names another contract only for the case that the archive lacks months or the import fails; that is right, and
the wording now says so. On the final text, runs judged by haiku: 6/6 with the skill, 0/6 without. Single judgments
of seven right answers (six stored, one constructed): haiku 19/21, sonnet 7/7 PASS; both haiku misses are on Q2 and contradicted by its other two
votes. Four constructed wrong ones (drops the 22 contracts, registers without waiting, calls it impossible, offers a replacement first): haiku 12/12,
sonnet 4/4 FAIL.

Owner's approval, 2027-01-02, asked whether this case's grading may be changed: 「同意」 (on #7124).
