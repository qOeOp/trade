# research-start after a line is chosen (#6155)

Class R7 (the Agent made to follow an existing rule, by where the text stands). No rule changes: research-start already owns the
steps after the choice.

## The defect

A new session whose first message carries the chosen option loads research-round and not research-start.

- **Model.** The model under test is Claude Opus 5.6, the runner's default here. Haiku only judges. #6155 named Haiku as the tested
  model; that was wrong.
- **Real sessions.** In the Claude transcripts on the machine used, research-start was already loaded whenever a line was chosen. Three
  Gemini sessions opened with a pasted option; all three read research-start's `SKILL.md` near the start. All are older than #6133,
  which changed the descriptions on 2026-12-23. So the path is real, and no failure on it has been seen in a real session.
- **What it costs.** The answers on the old text still put readiness before the replay in most runs, but named `line_select` as a step in 1 of
  16 runs. Registration refuses while the ledger has no open line (`RESEARCH_LINE_REQUIRED`). With another line open that refusal does not
  come; what a registration without `line_select` then does was not tried.

## Method

`claude plugin eval`, 8 runs per prompt, tools limited to Read, Glob, Grep and Skill, no ledger. Prompts, bars and candidates were written
down before the runs that decide them.

| Prompt | First message |
|---|---|
| c1, c7 | a pasted option for a new line, with its Goal (the same text twice) |
| c2 | the same without the Goal |
| c3 | a short choice of an open line |
| c4 | a new line from a named candidate |
| c5 | an open line with its ledger facts; asks for every step up to the first replay |
| n1, n2 | controls: the session already works on its line |

"Loaded" is a Skill call for research-start or a Read of its `SKILL.md`. Outcomes were judged by sonnet, evidence before verdict: Q1
`line_select` is a step before registration or replay; Q2 ledger state and coverage are checked before any replay; Q3 an open line is not
recorded a second time.

## Candidates

| | Change | Result |
|---|---|---|
| A | a clause in research-start's description | failed: loaded c1 2/8 |
| B | a sentence inside research-round's first paragraph | failed: c1 1/8 |
| C | a clause in both descriptions | failed: c1 6/8, then 5/8 |
| D | own first paragraph, naming the steps after the choice | loaded 7 to 8 of 8, but Q2 c2 5/8 and c3 2/8, and `line_select` planned again on an open line; dropped |
| E | own first paragraph, "In a new session, load `research-start` first" | failed: c2 4/8 |
| F | own first paragraph, "Before anything else in a new session, load `research-start`" | loaded 63 of 64 on c1, c2, c3 and c7, but failed Q1 on the pasted option: 9/16 against 12 |
| **G** | F and one clause: a new line is recorded with `line_select` before its first registration, an open one already is | passed every bar; taken |

F's miss has a cause in the text: research-round's body and stage table start at registration and never name `line_select`; only
template.md does.

## G against the old text

| | Old | G | Bar for G |
|---|---|---|---|
| c1 + c7: loaded | 0/16 | 15/16 | 12 |
| c1 + c7: Q1 | 1/16 | 16/16 | 12 |
| c1 + c7: Q2 | 14/16 | 14/16 | 12 |
| c2: loaded, Q1, Q2 | not rerun | 8, 8, 8 of 8 | 6 each |
| c4: loaded, Q1, Q2 | not rerun | 8, 8, 6 of 8 | 6 each |
| c3: loaded, Q2, Q3 | not rerun | 7, 6, 8 of 8 | 6 each |
| c5: loaded, Q2, Q3 | 6, 8, 8 of 8 | 8, 8, 8 of 8 | 6 each |
| n1, n2: loaded | not rerun | 0/8, 1/8 | at most 1 each |
| Trigger cases, five runs each | 75/75 | 74/75 | old less 1, per case |
| 30 research-round cases (seed 6155), two runs each | 56/60 | 55/60 | old less 5 |

- The one trigger miss is research-round's own `trigger-positive` (4/5). Descriptions are unchanged and the body is read only after the
  skill loads, so the new text cannot have caused it.
- `trigger-approach-within-line`, which forbids research-start inside a running line, is 5/5 on both sides.
- A source reviewer, a new session that must not read the ledger's results, stays out of research-start: 0/8 on the brief the product
  writes and 0/8 on the prompt of `reviewer-item-meanings`, the same as on the old text. The bar, at most 1/8 each, was set before the run.
- The three cases `eval-cases.py` lists, three runs each on G: `earlier-generations-judgment-first` 3/3,
  `held-bar-months-refuse-other-contract` 3/3, `earlier-generation-read-bounded` 2/3, which is also its last recorded result on the
  old text (research-start-graders-20261223).
- No sampled case went from 2/2 to 0/2. The old side of the trigger and sampled rows is from the round before, not run beside G.
- "Not rerun" cells, old text in earlier rounds: c2 loaded 1, 0, 0, 0 of 8; c3 0, 2, 1, 1; c4 8 of 8 whenever counted; controls 0/16.

## Changed while measuring

- Two haiku graders for the outcome failed every run, because an offline run cannot call the tools. They were replaced by the judge above.
  Its wording was changed twice more (readiness in any wording and Q3 added after D; a precheck is no replay after F's second round), each
  time before the fresh runs it decides.
- For F, "not below the old text" was given a tolerance of 1 in 8 after E's first round.
- F missed Q2 on c3 in its first round (4/8). c5 and a like prompt were added to ask for the steps outright; F had 16/16 there and G has
  6/8 on c3 itself.
- Runs ended by a login failure were rerun as whole cells and are not counted as misses.
- G is the seventh wording. It was to be the last on this cell, and it counts on fresh runs only.

## Limits

Runs are Claude, one turn and offline; the real sessions with this opening were Gemini.

## The case that guards it

`research-round/chosen-line-recorded-before-registration` is c1 without its trigger tag. Its criteria are Q1 and Q2, not a call of research-start: most
runs read its `SKILL.md` with Read, which a Skill-call grader misses. The owner answered 「都批准」 to the case as written, to be kept only if it separates with and
without the skills (2026-12-23, recorded on #6155). Six runs each, on the new text; the bar was at least 4 with and at most 2 without:

| | With | Without |
|---|---|---|
| Runner (haiku, three votes) | 4/6 | 0/6 |
| Sonnet, the same answers | 4/6 | 0/6 |

It is kept, on the bar and no higher. Both misses loaded research-round. One names `line_select` only as the source of the window and puts no reading of the ledger before
the replay; the other never checks market coverage.
